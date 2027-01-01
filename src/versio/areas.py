"""Areas of a scan marked by hand as text or as a picture (no GUI toolkit, testable alone).

The program finds text and pictures itself; where it fails (a subtitle, faint or tiny print, text on a drawing) a human
draws a rectangle in the *Scan settings* window.  The areas are stored with the scan's settings (``scan_settings.py``)::

    "areas": [{"kind": "text", "role": "heading", "box": [0.12, 0.40, 0.45, 0.43]}, {"kind": "picture", "box": [...]}]

``box`` is a fraction of the width and height of the *scan as it is*, before it is divided and straightened, so it stays
right when the tilt, the resolution of the analysis or the fold changes; ``role`` is missing for "decide yourself".

What an area does (the rest of the page is analysed as always):

* stage 1 paints the areas over in the colour of the paper around them before it looks for pictures and text, and adds them afterwards; a picture
  it still finds across a picture area gives way to it;
* a text area over a picture, found or marked, is a hole in it: the text is read, and ``docmodel`` blanks that part of the
  picture (``blank``).  A found picture with nothing drawn on that side of the text just ends at the text;
* stage 2 reads a text area alone and makes one region of it, whatever its lines look like;
* on a page whose type was set to ``contents`` a text area without a role, an ``entry`` or a ``heading`` is not read alone:
  it says which lines belong together (``contents.entries``), and the entry gets the page number on its line;
* a line with its letters far apart (*V e r l a g*) is read with the letters moved together (``closed_up``); stage 1 finds such
  lines by itself, too (``find_spaced``), and treats them like marked ones;
* stages 3 and 4 neither drop it as noise nor join it to a neighbour on the page.

An area with ``"invalid": true`` is something the book does without: a stamp, a stain read as text, a shadow taken for a picture.  Stage 1
does not look at it and saves the page without it (``erase``), so no later stage can find it again; where it lies on a picture or on another
marked area, that keeps its pixels (a picture is gone when it is the invalid thing itself).  ``"found": true``: the box is a block the program
found, only the tick was set; without the tick it is found again as before.

A block the program found becomes an area, too, once a human changes something about it (``from_found``).
"""
import difflib
import re

import cv2
import numpy as np

import vertical

KINDS = ('text', 'picture')
FACES = ('antiqua', 'fraktur')          # what the text of an area is printed in (typeface.TYPEFACES); not given: as the book
ROLES = ('heading', 'caption', 'paragraph', 'footnote')
PAGE_TYPES = {'text': ROLES, 'contents': ('entry', 'heading', 'paragraph')}      # a page's type decides what can be marked on it
ALL_ROLES = tuple(dict.fromkeys(r for roles in PAGE_TYPES.values() for r in roles))
TURNS = ('across',) + vertical.TURNS          # how the text of an area runs; not given: decided by the reading
LINE_TYPE = {'heading': 'heading_line', 'caption': 'caption_line', 'paragraph': 'body_line', 'footnote': 'footnote_or_footer'}
FAR = .4                   # letters this far apart (x the height of the row) are moved together to be read
FOUND_PAD = 4              # px of the working page: a found block that becomes an area gets this much paper around its letters
SAME = .6                  # a block with this part of it in an area is what the area is about
MIN_SIDE = 12              # px of the working page: what is left of a picture beside an area must be larger


# ---------------------------------------------------------------- boxes
def crosses(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def part_in(a, b):
    """The part of box ``a`` that lies in ``b``."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h) / max(1e-12, (a[2] - a[0]) * (a[3] - a[1]))


def split(areas):
    """(the areas that are read or kept, those that are invalid)."""
    return [a for a in areas if not a.get('invalid')], [a for a in areas if a.get('invalid')]


def set_apart(region, pictures):
    """A region marked by hand that is never running text: it lies on a picture, or a human said it is something else than a paragraph."""
    if not region.get('marked'):
        return False
    return bool(region.get('turn') or region.get('area') and any(crosses(region['area'], p['bbox']) for p in pictures) or
                region.get('role_by_hand') and region['type'] != 'paragraph')


def add(areas, new):
    """The areas with ``new``; those of its kind it crosses are gone.  Text and picture may overlap: the text is a hole."""
    return [a for a in areas if a['kind'] != new['kind'] or not crosses(a['box'], new['box'])] + [new]


def beside(box, hole):
    """The largest rectangle of ``box`` that leaves ``hole`` out, or None."""
    x1, y1, x2, y2 = box
    parts = [[x1, y1, x2, min(y2, hole[1])], [x1, max(y1, hole[3]), x2, y2],
             [x1, y1, min(x2, hole[0]), y2], [max(x1, hole[2]), y1, x2, y2]]
    size = lambda b: max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    best = max(parts, key=size)
    return best if min(best[2] - best[0], best[3] - best[1]) >= MIN_SIDE and size(best) >= .1 * size(box) else None


def without(box, holes):
    """``box`` without ``holes`` as rectangles that do not overlap: the full width above and below a hole, and its sides."""
    parts = [list(box)]
    for h in holes:
        out = []
        for x1, y1, x2, y2 in parts:
            if not crosses([x1, y1, x2, y2], h):
                out.append([x1, y1, x2, y2])
                continue
            a, b = max(y1, h[1]), min(y2, h[3])
            out += [p for p in ([x1, y1, x2, a], [x1, b, x2, y2], [x1, a, max(x1, h[0]), b], [min(x2, h[2]), a, x2, b])
                    if p[2] > p[0] and p[3] > p[1]]
        parts = out
    return parts


def ink_box(gray, box, paper):
    """The rectangle around what is printed inside ``box`` of a gray page, or None when it is (nearly) blank."""
    x1, y1, x2, y2 = (int(v) for v in box)
    dark = gray[max(0, y1):max(0, y2), max(0, x1):max(0, x2)] < .75 * paper
    if dark.sum() < max(8, .001 * dark.size):
        return None
    ys, xs = np.nonzero(dark)
    x1, y1 = max(0, x1), max(0, y1)
    return [int(x1 + xs.min()), int(y1 + ys.min()), int(x1 + xs.max() + 1), int(y1 + ys.max() + 1)]


def solid_parts(page, box, holes):
    """Where a picture with ``holes`` really has something: the parts beside the holes, each cut to its ink."""
    from imgutil import paper_color
    gray = page if page.ndim == 2 else page.mean(axis=2)
    paper = float(np.mean(paper_color(page)))
    return [b for b in (ink_box(gray, p, paper) for p in without(box, holes)) if b]


def blank(crop, holes, f=1.0):
    """A copy of a picture's pixels with the ``holes`` (its own pixels) in the paper tone found there, running with the shade
    of the paper around when there is only paper around."""
    out = crop.copy()
    H, W = out.shape[:2]
    for h in holes:
        x1, y1, x2, y2 = (int(round(v)) for v in h)
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, max(0, x2)), min(H, max(0, y2))
        part = out[y1:y2, x1:x2]
        if part.size:
            light = part.mean(axis=2)
            tone = np.median(part[light >= np.median(light)], axis=0)
            ground = _ground(crop, x1, y1, x2, y2, tone, f)
            even = abs(ground.mean(axis=2) - tone.mean()).max() <= .15 * tone.mean()
            part[:] = ground if even else tone
    return out


def move(box, matrix):
    """``box`` with its middle moved by the 2x3 ``matrix`` and its size kept (tilts are a degree or two)."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    x, y = np.asarray(matrix, float) @ [cx, cy, 1.0]
    return [box[0] + x - cx, box[1] + y - cy, box[2] + x - cx, box[3] + y - cy]


def inverse(matrix):
    import cv2
    return cv2.invertAffineTransform(np.asarray(matrix, float))


def on_page(areas, scan_size, offset, page_size, matrix):
    """The areas whose middle lies on a page: copies with ``box`` in pixels of the straightened page, cut at its edges.
    ``offset``: x of the page in the scan; ``matrix``: the page's straightening (``matrix_src_to_dst``)."""
    W, H = scan_size
    w, h = page_size
    out = []
    for a in areas:
        x1, y1, x2, y2 = (v * s for v, s in zip(a['box'], (W, H, W, H)))
        if not offset <= (x1 + x2) / 2 < offset + w:
            continue
        b = move([max(x1 - offset, 0), y1, min(x2 - offset, w), y2], matrix)
        b = [int(max(0, round(b[0]))), int(max(0, round(b[1]))), int(min(w, round(b[2]))), int(min(h, round(b[3])))]
        if b[2] - b[0] > 1 and b[3] - b[1] > 1:
            out.append(dict(a, box=b))
    return out


# ---------------------------------------------------------------- stage 1
def paint_over(img, areas, f=1.0):
    """A copy of ``img`` with the areas in the colour of the paper around each (``f``: its pixels per pixel of the areas)."""
    if not areas:
        return img
    from imgutil import paper_color
    out, paper = img.copy(), paper_color(img)
    for a in areas:
        x1, y1, x2, y2 = (int(round(v * f)) for v in a['box'])
        out[y1:y2, x1:x2] = _ground(img, max(0, x1), max(0, y1), min(img.shape[1], x2), min(img.shape[0], y2), paper, f)
    return out


def erase(img, invalid, keep=(), f=1.0):
    """A copy of a page without its ``invalid`` areas; the boxes ``keep`` (pictures, other marked areas) stay as they are."""
    out = paint_over(img, invalid, f)
    for a in invalid:
        for b in keep:
            if crosses(a['box'], b):
                x1, y1, x2, y2 = (int(round(v * f)) for v in b)
                cut = np.s_[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
                out[cut] = img[cut]
    return out


def put_back(img, before, areas):
    """``img`` with its ``areas`` as they were in ``before``."""
    if not areas:
        return img
    out = img.copy()
    for a in areas:
        x1, y1, x2, y2 = a['box']
        out[y1:y2, x1:x2] = before[y1:y2, x1:x2]
    return out


def _ground(img, x1, y1, x2, y2, paper, f):
    """Paper for a box, running from the shade at its left to the one at its right and from top to bottom: in one colour on a page
    that gets darker to one side, the edges of the box looked like ink.  Where no paper is beside it: ``paper``."""
    h, w = y2 - y1, x2 - x1
    if h <= 0 or w <= 0:
        return np.zeros((max(h, 0), max(w, 0), 3), img.dtype)
    n, paper = max(4, int(round(6 * f))), np.array(paper, np.float32)

    def shade(strip, along):
        """The paper along one side: light parts of the strip beside it, smoothed."""
        if not strip.size:
            return None
        line = np.percentile(strip, 75, axis=1 - along).astype(np.float32)
        k = min(len(line), max(3, int(round(40 * f)))) | 1
        line = cv2.blur(cv2.copyMakeBorder(line.reshape(-1, 1, 3), k // 2, k // 2, 0, 0, cv2.BORDER_REPLICATE), (1, k))[k // 2:len(line) + k // 2, 0]
        return line if line.mean(1).min() > .75 * paper.mean() else None
    a, b = shade(img[y1:y2, max(0, x1 - n):x1], 0), shade(img[y1:y2, x2:x2 + n], 0)
    c, d = shade(img[max(0, y1 - n):y1, x1:x2], 1), shade(img[y2:y2 + n, x1:x2], 1)
    a, b = (a if a is not None else b), (b if b is not None else a)
    c, d = (c if c is not None else d), (d if d is not None else c)
    u, v = np.linspace(0, 1, w, dtype=np.float32)[None, :, None], np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    across = a[:, None] * (1 - u) + b[:, None] * u if a is not None else None
    down = c[None] * (1 - v) + d[None] * v if c is not None else None
    if across is None and down is None:
        return np.broadcast_to(paper.astype(img.dtype), (h, w, 3))
    if across is None or down is None:
        return np.clip(down if across is None else across, 0, 255).astype(img.dtype)
    near_x, near_y = np.minimum(u * w, (1 - u) * w) + 1, np.minimum(v * h, (1 - v) * h) + 1      # each side counts most beside it
    return np.clip((across * near_y + down * near_x) / (near_x + near_y), 0, 255).astype(img.dtype)


def cut_pictures(pictures, areas, page):
    """Pictures found by the program on ``page`` (areas painted over).  One across a text area ends at the text when nothing
    is drawn beyond, else it keeps its box and gets a hole later; one that is hardly more than the text is dropped."""
    out = []
    for r in pictures:
        box = r['bbox']
        for a in areas:
            if box and crosses(box, a['box']):
                cut = beside(box, a['box']) if a['kind'] == 'text' else None
                box = box if cut and solid_parts(page, box, [cut, a['box']]) else cut
        if box:
            out.append(dict(r, bbox=[int(v) for v in box]))
    return out


def regions(areas):
    """Stage 1 regions of the areas."""
    return [{'bbox': list(a['box']), 'detector': 'marked', 'marked': True, 'type': 'image_or_drawing'} if a['kind'] == 'picture' else
            {'bbox': list(a['box']), 'detector': 'spaced' if a.get('spaced') else 'marked', 'marked': True, 'type': 'text', 'role': a.get('role') or '',
             'text': '', 'ocr_confidence': 0, 'ocr_line_height': 0,
             **{k: a[k] for k in ('turn', 'face') if a.get(k)}} for a in areas]


# ---------------------------------------------------------------- stage 2
def rows(lines):
    """The lines of one area, one per printed row: pieces side by side (a wide gap, spaced letters) are joined."""
    from stage2 import join_lines
    out = []
    for ln in sorted(lines, key=lambda l: (l['bbox'][1] + l['bbox'][3]) / 2):
        a, b = ln['bbox'], out[-1][-1]['bbox'] if out else None
        if b and min(a[3], b[3]) - max(a[1], b[1]) >= .5 * min(a[3] - a[1], b[3] - b[1]):
            out[-1].append(ln)
        else:
            out.append([ln])
    joined = []
    for row in out:
        row.sort(key=lambda l: l['bbox'][0])
        ln = row[0]
        for other in row[1:]:
            ln = join_lines(ln, other)
        joined.append(ln)
    return joined


def score(lines):
    """How much was read, and how surely: a reading that loses a word is worse, however sure of the others."""
    import captions
    return sum(max(captions.reading_score(l['text'], l['confidence']), 0) * len(l['text']) for l in lines)


def without_edges(lines):
    """The rows without a first or last one that is only the edge of a picture or of the next line, read as a letter or two."""
    def junk(l):
        return sum(c.isalnum() for c in l['text']) <= 3 and l['confidence'] < 70
    while len(lines) > 1 and junk(lines[-1]):
        lines = lines[:-1]
    while len(lines) > 1 and junk(lines[0]):
        lines = lines[1:]
    return lines


def closed_up(img):
    """The rows of an area whose letters stand far apart (*V e r l a g*), with the letters moved together: [(image, top of the row, places)];
    ``places``: (first column in the image, last, how far it was moved).  [] when no row is set like that.  Tesseract takes
    such letters for specks, or for words of their own."""
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if bw.mean() > .35 * 255:
        return []
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bw, 8)
    tall = sorted(s[3] for s in stats[1:])[-max(1, (n - 1) // 4):]
    high = float(np.median(tall)) if n > 1 else 0
    good = np.zeros(n, bool)
    for i in range(1, n):
        good[i] = stats[i][4] >= max(9, .003 * high * high)
    ink = good[labels]
    rows = [r for r in _runs(ink.any(1), .25 * high) if r[1] - r[0] >= .4 * high]
    out, spaced = [], False
    for y1, y2 in rows:
        tall = y2 - y1
        letters = _runs(ink[y1:y2].any(0), 0)
        gaps = [b[0] - a[1] for a, b in zip(letters, letters[1:])]
        wide = [g for g in gaps if g > .2 * tall]                       # (a letter in two pieces has a small gap inside)
        usual = float(np.median(wide)) if len(wide) >= 4 else 0
        if usual < FAR * tall or len(wide) < .6 * len(gaps):
            out.append((img[max(0, y1 - tall // 4):y2 + tall // 4], max(0, y1 - tall // 4), [(0, img.shape[1], 0)]))
            continue
        spaced = True
        top, foot, pad = max(0, y1 - tall // 4), min(img.shape[0], y2 + tall // 4), int(.1 * tall)
        paper = np.percentile(img[top:foot].reshape(-1, 3), 75, axis=0).astype(np.uint8)
        # pieces are cut in the middle of the gaps at most ``pad`` away from the letters
        parts, places, at = [], [], 0
        for k, (a, b) in enumerate(letters):
            gap = letters[k + 1][0] - b if k + 1 < len(letters) else 0
            new = gap if gap <= .2 * tall else int(.7 * tall) if gap > 1.35 * usual else int(.2 * tall)
            left = min(pad, (letters[k][0] - letters[k - 1][1]) // 2) if k else min(pad, a)
            right = min(pad, gap // 2) if gap else min(pad, img.shape[1] - b)
            parts.append(img[top:foot, a - left:b + right])
            places.append((at, at + b + right - a + left, a - left - at))
            at += b + right - a + left
            blank = new - right - min(pad, gap // 2) if gap else 0
            if blank > 0:
                parts.append(np.full((foot - top, blank, 3), paper, np.uint8))
                at += blank
        out.append((np.hstack(parts), top, places))
    return out if spaced else []


def _runs(on, join):
    """Stretches of a row of booleans that are on; gaps up to ``join`` do not part them."""
    e = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0])).reshape(-1, 2).tolist()
    out = []
    for a, b in e:
        if out and a - out[-1][1] <= join:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def read_turned(page, box, lang, scale=2.0, hires=None, f=1.0, turns=vertical.TURNS):
    """A text area read as text that runs up and as text that runs down the page: (the direction that gives more, its lines)."""
    h, w = page.shape[:2]
    best = (turns[0], [])
    for turn in turns:
        big = vertical.turned_image(hires, turn) if hires is not None else None
        got = read(vertical.turned_image(page, turn), vertical.to_turned(box, (w, h), turn), lang, scale, big, f, 'across')
        if score(got) > score(best[1]):
            best = (turn, got)
    return best[0], vertical.lines_to_page(best[1], (w, h), best[0])


def _spaced_lines(page, box, lang, scale, hires, f):
    """The lines of an area with widely spaced letters (``closed_up``), in page pixels."""
    from stage2 import ocr_lines
    img, f = (hires, f) if hires is not None and f > 1 else (page, 1.0)
    x0, y0 = max(0, int(round(box[0] * f))), max(0, int(round(box[1] * f)))
    out = []
    if img is None:
        return out
    for row, top, places in closed_up(img[y0:int(round(box[3] * f)), x0:int(round(box[2] * f))]):
        def back(b):
            move = [min(places, key=lambda p: max(p[0] - v * f, v * f - p[1], 0))[2] for v in (b[0], b[2])]
            return [int(round((b[0] * f + move[0] + x0) / f)), int(round(b[1] + (top + y0) / f)),
                    int(round((b[2] * f + move[1] + x0) / f)), int(round(b[3] + (top + y0) / f))]
        lines = ocr_lines(row, [0, 0, row.shape[1] / f, row.shape[0] / f], lang, context=0, scale=scale, hires=row if f > 1 else None, f=f, psm=7)
        out += [dict(l, bbox=back(l['bbox']), words=[dict(w, bbox=back(w['bbox'])) for w in l['words']],
                     **({'spaced': True} if len(places) > 1 else {})) for l in lines]
    return rows(out)


def find_spaced(page, margins, lang, scale=2.0, hires=None, f=1.0):
    """Lines printed with the letters far apart (*V e r l a g*), which the search for text takes for specks: areas like those marked
    by hand, with ``spaced``.  Such a line stands alone on clean paper, has one distance between its letters, and can be read once
    they are moved together, with about as many letters as there are pieces.  A line the usual reading gets as well is left to it."""
    from stage2 import ocr_lines
    out = []
    for box, n in _letter_rows(page, margins):
        got = _spaced_lines(page, box, lang, scale, hires() if hires else None, f)
        text = ''.join(c for l in got for c in l['text'] if c.isalnum())
        if len(got) == 1 and got[0].get('spaced') and got[0]['confidence'] >= 75 and .7 * n <= len(text) <= 1.5 * n:
            usual = ' '.join(l['text'] for l in ocr_lines(page, box, lang, psm=6, scale=scale) if l['confidence'] >= 60)
            if len(usual.split()) <= len(got[0]['text'].split()) and difflib.SequenceMatcher(None, usual, got[0]['text']).ratio() >= .85:
                continue
            out.append({'kind': 'text', 'role': '', 'box': box, 'spaced': True})
    return out


def _letter_rows(page, margins):
    """[(box, pieces)] of rows of at least six pieces as large as letters, evenly far apart, with nothing else near them."""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    stats = cv2.connectedComponentsWithStats(bw, 8)[2][1:]
    all_ = np.array([(x, y, x + w, y + h) for x, y, w, h, a in stats.tolist() if a >= 8] or [(0, 0, 0, 0)])
    big = all_[(all_[:, 3] - all_[:, 1] >= 9) & (all_[:, 3] - all_[:, 1] <= 60) & (all_[:, 2] - all_[:, 0] <= 70) &
               (all_[:, 1] >= margins[1]) & (all_[:, 3] <= H - margins[3])]
    big = big[np.argsort(big[:, 0])]
    used, out = np.zeros(len(big), bool), []
    for i in range(len(big)):
        if used[i]:
            continue
        row = [i]
        while True:
            x1, y1, x2, y2 = big[row[-1]]
            high = max(big[k][3] - big[k][1] for k in row)
            apart = [big[b][0] - big[a][2] for a, b in zip(row, row[1:])]
            reach = max(2.2 * high, 3 * np.median(apart) if len(apart) > 2 else 0)            # over the space between words
            on = ~used & (big[:, 0] > x1) & (big[:, 0] - x2 < reach) & \
                (np.minimum(big[:, 3], y2) - np.maximum(big[:, 1], y1) >= .6 * np.minimum(big[:, 3] - big[:, 1], y2 - y1))
            on[row] = False
            nxt = np.flatnonzero(on)
            if not len(nxt):
                break
            row.append(int(nxt[0]))
        if len(row) < 6:
            continue
        b = big[row]
        if ((b[:, 0] >= margins[0]) & (b[:, 2] <= W - margins[2])).mean() < .8:      # a letter may stand in the margin, not a row
            used[row] = True
            continue
        high = float(np.percentile(b[:, 3] - b[:, 1], 75))
        gaps = b[1:, 0] - np.maximum.accumulate(b[:, 2])[:-1]
        wide = gaps[gaps > .2 * high]
        if len(wide) < 5 or len(wide) < .8 * len(gaps) or np.median(wide) < FAR * high or \
                np.mean(abs(wide - np.median(wide)) <= max(3, .3 * np.median(wide))) < .65:
            continue
        x1, y1, x2, y2 = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
        slope = np.polyfit(b[:, 0], b[:, 3], 1)[0]                    # the page may be a little askew
        level = b[:, 3] - slope * b[:, 0]
        if abs(slope) > .05 or level.max() - level.min() > .9 * high:
            continue
        used[row] = True
        pad = int(.4 * high)
        box = [int(max(0, x1 - pad)), int(max(0, y1 - pad)), int(min(W, x2 + pad)), int(min(H, y2 + pad))]
        near = (all_[:, 0] < box[2]) & (all_[:, 2] > box[0]) & (all_[:, 1] < box[3]) & (all_[:, 3] > box[1])
        inside = near & (all_[:, 1] >= y1 - 2) & (all_[:, 3] <= y2 + 2)
        part, ink = gray[box[1]:box[3], box[0]:box[2]], bw[box[1]:box[3], box[0]:box[2]]
        ground = part[cv2.dilate(ink, np.ones((5, 5), np.uint8)) == 0]
        if (near & ~inside).sum() > 2 or ground.size < 50 or np.percentile(ground, 95) - np.percentile(ground, 5) > 60:
            continue
        out.append((box, len(row)))
    return out


TURNED_BOX = 2.0           # an area this many times higher than wide may hold text that runs up or down
TURNED_BETTER = 1.5        # ... which is believed when it gives this many times more than the level reading


def read(page, box, lang, scale=2.0, hires=None, f=1.0, turn=''):
    """The lines of a text area.  ``turn``: ``across``, ``up`` or ``down``; '': level, unless a high and narrow area makes much more
    sense turned (its lines then have ``turn``)."""
    if turn in vertical.TURNS:
        return read_turned(page, box, lang, scale, hires, f, (turn,))[1]
    level = _read_level(page, box, lang, scale, hires, f)
    if not turn and box[3] - box[1] >= TURNED_BOX * (box[2] - box[0]):
        _, turned = read_turned(page, box, lang, scale, hires, f)
        if vertical.real_text(turned) and score(turned) > TURNED_BETTER * score(level):
            return turned
    return level


def _read_level(page, box, lang, scale, hires, f):
    """The lines of a text area, read alone: as a block and, when that gives a single row or none, also as one line; one with
    widely spaced letters also with the letters moved together."""
    from stage2 import ocr_lines
    get = lambda psm: without_edges(rows(ocr_lines(page, box, lang, context=0, scale=scale, hires=hires, f=f, psm=psm)))
    best = get(6)
    if len(best) <= 1:
        one = get(7)
        if score(one) > score(best):
            best = one
    apart = _spaced_lines(page, box, lang, scale, hires, f)
    if not apart:
        return best
    letters = lambda ls: sum(c.isalnum() for l in ls for c in l['text'])
    sure = lambda ls: sum(l['confidence'] * len(l['text']) for l in ls) / max(1, sum(len(l['text']) for l in ls))
    if letters(apart) >= .8 * letters(best) and sure(apart) > sure(best):       # letters read as words of their own make a longer text
        return apart
    return apart if score(apart) > score(best) else best


def region(lines, role, others, images, page_h, page):
    """One stage 2 region of the lines of a text area.  Without a ``role`` its lines vote, judged among the ``others``."""
    import copy
    import stage2
    turn = lines[0].get('turn')
    typ = LINE_TYPE.get(role)
    if turn:                                      # nothing of its place on the page says what a level line would be there
        sizes = [l['glyph_height'] for l in others if l['glyph_height'] > 0] or [l['glyph_height'] for l in lines]
        for ln in lines:
            ln.update(relative_size=round(ln['glyph_height'] / max(1, float(np.median(sizes))), 2), style='unknown')
        typ = typ or ('caption_line' if images else 'body_line')
    else:
        stage2.classify_lines(copy.deepcopy(others) + lines, images, page_h, page)
    if not typ:
        types = [l['type'] for l in lines]
        typ = max(sorted(set(types)), key=types.count)
        if typ == 'footnote_or_footer' and all(l.get('spaced') for l in lines):       # the publisher at the foot of a title page
            typ = 'body_line'
    for i, ln in enumerate(lines):
        ln.update(type=typ, paragraph_break=i == 0, paragraph_break_reason='marked_by_hand' if i == 0 else None,
                  classification_reason='area marked by hand', classification_confidence=1.0)
    return dict(stage2.make_region(lines, 0, typ), marked=True, **({'turn': turn} if turn else {}))


def captions_beside(lines, marked, images, page_h, page, body):
    """A marked caption is a caption for the lines the program judges, too: a small line beside or under it goes with it
    (without this ``75 SCHLOSSTURM`` turned into a heading once the legend on its row was marked).  ``marked``:
    ``[(lines, role)]``; the types in ``lines`` change in place."""
    import copy
    import stage2
    known = []
    for own, role in marked:
        if own and not own[0].get('turn') and (role == 'caption' or not role and region(copy.deepcopy(own), '', lines, images, page_h, page)['type'] == 'caption'):
            known += [dict(l, type='caption_line') for l in own]
    if known:
        stage2.absorb_caption_continuations(lines + known, body)


# ---------------------------------------------------------------- stage 6
MARK = re.compile(r'\W*([^\W\d_]|\d{1,2})[\W_]+(?=\w)')          # ``a VERLIESS``, ``b) Küche``, ``3. Turm``


def list_breaks(rows, text):
    """``text`` (the translation of an area) with the line breaks of a printed list: when its ``rows`` start with marks that
    count on (a, b, c or 1, 2, 3; a row without one belongs to the entry above) and the translation has each mark once,
    in that order, every entry starts a line.  A title over a list of three or more keeps its line.  A number in brackets at the end of an
    entry, ``GEBURT (7)``, is no mark.  Anything else is returned as it is."""
    marks = [m.group(1) for m in map(MARK.match, rows) if m]
    code = [int(m) if m.isdigit() else ord(m) for m in marks]
    titled = bool(rows) and not MARK.match(rows[0])
    if len(marks) < (3 if titled else 2) or any(b - a != 1 for a, b in zip(code, code[1:])):
        return text
    at = []
    for m in marks:
        found = [x.start() for x in re.finditer(r'(?<!\S)\(?%s(?=[\s.):_])' % re.escape(m), text)]
        if len(found) > 1:
            found = [i for i in found if not re.match(r'\(%s\)' % re.escape(m), text[i:])]
        if len(found) != 1 or at and found[0] <= at[-1]:
            return text
        at.append(found[0])
    head = text[:at[0]].strip()
    if bool(head) != titled:
        return text
    return '\n'.join(([head] if head else []) + [text[a:b].strip() for a, b in zip(at, at[1:] + [len(text)])])


def marks_as_printed(rows, text):
    """The marks of a list set in capitals as they were printed: ``a LOCH``, like the ``a`` in the drawing, not ``A LOCH``."""
    marks = [m.group(1) for m in map(MARK.match, rows) if m]
    lines = text.split('\n')
    if len(lines) < 2 or len(lines) != len(marks):
        return text
    out = []
    for m, line in zip(marks, lines):
        own = MARK.match(line)
        same = own and own.group(1).lower() == m.lower()
        out.append(line[:own.start(1)] + m + line[own.end(1):] if same else line)
    return '\n'.join(out)


# ---------------------------------------------------------------- for the window
CLASSES = {'heading': 'heading', 'caption': 'caption', 'footnote_or_footer': 'footnote', 'contents_entry': 'entry', 'illustration': 'picture'}


def final_blocks(document):
    """{(scan, region id of the scan's stages): block} of a finished book, for ``block_class``."""
    import re
    return {(str(p.get('source_tiff') or '').rsplit('.', 1)[0], re.sub(r'^s\d+-', '', b['block_id'])): b
            for p in document.get('pages', []) for b in p['blocks']}


def block_class(area, block=None):
    """What a found block is, for the eye: 'picture', 'heading', 'caption', 'footnote', 'entry' (table of contents), 'text',
    or 'out' for a text that is not translated and stays as printed.  ``area``: one of ``found``; ``block``: the same in the
    finished document, which knows better (a paragraph can turn out to be a caption, a mark to be noise)."""
    if area['kind'] == 'picture':
        return 'picture'
    if block and block.get('kind') == 'text':
        return 'out' if block.get('translation_status') == 'exclude' else CLASSES.get(block.get('role'), 'text')
    return CLASSES.get(area.get('type'), 'text')


def _mean(values):
    return sum(values) / len(values) if values else None


def covered(block, areas):
    """Whether a human has said something about a found block already: an area of its kind, or an invalid one, lies on it."""
    return any((a.get('invalid') or a['kind'] == block['kind']) and part_in(block['box'], a['box']) >= SAME for a in areas)


def from_found(block, others=()):
    """The area a found block becomes when a human changes something about it.  A text gets a little paper around it, as far as the boxes
    ``others`` leave room (its box ends at the letters, and a text cut that close is read worse)."""
    box = [float(v) for v in block['box']]
    if block['kind'] == 'text' and block.get('size'):
        near = [o for o in others if not crosses(o, box)]
        for i, sign in enumerate((-1, -1, 1, 1)):
            new = list(box)
            new[i] = min(1.0, max(0.0, box[i] + sign * FOUND_PAD / block['size'][i % 2]))
            for o in near:
                if crosses(o, new):
                    new[i] = o[i - 2] if sign * (o[i - 2] - box[i]) >= 0 else box[i]
            box = new
    return {'kind': block['kind'], 'box': [round(float(min(1.0, max(0.0, v))), 5) for v in box]}


def found(stage_dir):
    """What the program made of a finished scan: [{'kind', 'type', 'id', 'marked', 'box', 'size', 'lines', 'confidence', 'turn'}], boxes
    as fractions of the scan, whose ``size`` is in px of the working page; ``lines``: the text as it was read."""
    import json
    from pathlib import Path
    try:
        scan = json.loads((Path(stage_dir) / 's1' / 'page_structure.json').read_text(encoding='utf-8'))
        read_pages = json.loads((Path(stage_dir) / 's2' / 'page_structure_stage2.json').read_text(encoding='utf-8'))['pages']
        W, H, out = scan['width'], scan['height'], []
        for n, (p1, p2) in enumerate(zip(scan['pages'], read_pages), 1):
            back = inverse(p1['deskew']['matrix_src_to_dst'])
            for r in p2['regions']:
                x1, y1, x2, y2 = move(r['bbox'], back)
                x1, x2 = x1 + p1['x_offset'], x2 + p1['x_offset']
                out.append({'kind': 'picture' if r['type'] == 'illustration' else 'text', 'marked': bool(r.get('marked')),
                            'type': r['type'], 'id': 'p%d-reg-%s' % (n, r.get('id')), 'size': (W, H), 'turn': r.get('turn') or '',
                            'lines': [ln.get('text') or '' for ln in r.get('lines') or []],
                            'confidence': _mean([ln['confidence'] for ln in r.get('lines') or [] if ln.get('confidence') is not None]),
                            'box': [x1 / W, y1 / H, x2 / W, y2 / H]})
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return []


def read_now(path, area, lang, tilt=None, stage_dir=None, scale=2.0):
    """The text of one area of a scan as the pipeline will read it: [line].  The straightening and the scale come from the
    finished stages (``stage_dir``) when there are any; ``tilt``: degrees set by hand."""
    import json
    from pathlib import Path
    import cv2
    from deskew import apply_correction, correction_matrix
    from scale import dpi_scale
    from stage1 import load_rgb, scan_dpi
    import typeface
    lang = typeface.lang_as(area.get('face'), lang)
    typeface.use(lang)
    full = load_rgb(path)
    H, W = full.shape[:2]
    page = []
    f, a, s = dpi_scale(H, scan_dpi(path)) or 1.0, 0.0, 0.0
    x1, y1, x2, y2 = (v * n for v, n in zip(area['box'], (W, H, W, H)))
    try:
        scan = json.loads((Path(stage_dir) / 's1' / 'page_structure.json').read_text(encoding='utf-8')) if stage_dir else {}
        f = scan.get('scale') or f
        page = [p for p in scan.get('pages', []) if p['x_offset'] * f <= (x1 + x2) / 2]
        if page:
            a, s = page[-1]['deskew']['baseline_slope'], page[-1]['deskew']['edge_slope']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    f = max(1.0, float(f))
    if page and (tilt is None or abs(page[-1]['deskew'].get('set_by_hand_deg', np.degrees(np.arctan(a))) - tilt) < .01):       # straightened like this already: the very pixels
        from PIL import Image
        try:
            p, s1 = page[-1], Path(stage_dir) / 's1'
            box = on_page([area], (scan['width'], scan['height']), p['x_offset'], (p['width'], p['height']),
                          p['deskew']['matrix_src_to_dst'])[0]['box']
            img = lambda name: np.asarray(Image.open(s1 / name).convert('RGB'))
            return read(img(p['page_image']), box, lang, scale, img(p['page_image_full']) if p.get('page_image_full') else None, f, area.get('turn') or '')
        except (OSError, KeyError, IndexError):
            pass
    if tilt is not None:
        a = float(np.tan(np.radians(tilt)))
        s = -a
    m = int(max(x2 - x1, y2 - y1) * .05 + 20 * f)                       # the area with some surroundings, turned about its middle
    ox, oy = max(0, int(x1) - m), max(0, int(y1) - m)
    crop = full[oy:int(y2) + m, ox:int(x2) + m]
    matrix = correction_matrix(a, s, crop.shape)
    box = move([x1 - ox, y1 - oy, x2 - ox, y2 - oy], matrix)
    crop = apply_correction(crop, matrix) if a or s else crop
    small = cv2.resize(crop, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA) if f > 1 else crop
    return read(small, [v / f for v in box], lang, scale, crop if f > 1 else None, f, area.get('turn') or '')
