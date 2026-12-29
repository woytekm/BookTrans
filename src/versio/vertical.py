"""Text that runs up or down the page: the caption beside a picture printed sideways, a title along the edge of a plate.

Such a text has a direction, ``turn``: ``up`` (from the foot of the page to its head: the head of the reader leans to the left) or
``down``.  Everything the program knows about text is about level lines, so a turned text is looked at on a turned copy of its page,
where it is level: ``turned_image`` for the reading, ``turned_page`` for the layout.  What is stored is in page coordinates, like
every other box; ``to_turned`` and ``to_page`` go from one to the other.

``find`` looks for turned lines on a page (stage 1): they are read alone, like an area marked by hand, and nothing else may see them,
or they are taken for a drawing, or join the picture beside them.
"""
import copy
import re

import numpy as np

TURNS = ('up', 'down')
MIN_LONG = 60                    # px of the working page: a shorter piece is a number or a word in a picture
MIN_LETTERS = 8                  # a text found by the program has at least this many letters
SURE = 70                        # ... read with this confidence
BAND = .5                        # x the height of a line: the blank band between two columns of a turned list
CLEAR = 3                        # px of paper on both sides of a turned text


# ---------------------------------------------------------------- coordinates
def to_turned(box, size, turn):
    """A box of a page of ``size`` (width, height) on the copy where the text is level."""
    W, H = size
    x1, y1, x2, y2 = box
    return [H - y2, x1, H - y1, x2] if turn == 'up' else [y1, W - x2, y2, W - x1]


def to_page(box, size, turn):
    """The opposite of ``to_turned``; ``size``: of the page."""
    W, H = size
    x1, y1, x2, y2 = box
    return [y1, H - x2, y2, H - x1] if turn == 'up' else [W - y2, x1, W - y1, x2]


def point_to_page(x, y, size, turn):
    return (y, size[1] - x) if turn == 'up' else (size[0] - y, x)


def turned_image(img, turn):
    """The pixels of a page turned so that the text is level."""
    return np.ascontiguousarray(np.rot90(img, -1 if turn == 'up' else 1))


def turned_picture(img, turn):
    """The same for a PIL picture."""
    from PIL import Image
    return img.transpose(Image.Transpose.ROTATE_270 if turn == 'up' else Image.Transpose.ROTATE_90)


def lines_to_page(lines, size, turn):
    """Lines read on the turned copy, with their boxes and those of their words on the page."""
    whole = lambda b: [int(round(v)) for v in to_page(b, size, turn)]
    return [dict(l, bbox=whole(l['bbox']), turn=turn, **({'words': [dict(w, bbox=whole(w['bbox'])) for w in l['words']]} if l.get('words') else {}))
            for l in lines]


def turned_region(region, size):
    """A copy of a region or block (``turn``) with its box and lines as they are on the turned copy of its page."""
    turn = region['turn']
    flat = lambda b: to_turned(b, size, turn)
    return dict(region, bbox=flat(region['bbox']),
                lines=[dict(l, bbox=flat(l['bbox']), **({'words': [dict(w, bbox=flat(w['bbox'])) for w in l['words']]} if l.get('words') else {}))
                       for l in region.get('lines') or []])


def turned_page(page, turn):
    """A page of the document as it is for a text that runs ``turn``: every box turned, the texts of that direction level.  Other text
    is only something in the way there: without lines, and without a unit of its own."""
    size = (page['width'], page['height'])
    flat = lambda b: to_turned(b, size, turn)
    blocks = []
    for b in page['blocks']:
        if b.get('turn') == turn:
            new = turned_region(b, size)
        else:
            new = {k: copy.copy(v) for k, v in b.items() if k not in ('lines', 'typography', 'unit_id')}
            new['bbox'] = flat(b['bbox'])
            if b['kind'] == 'text':
                new.update(role='other', line_count=1, typography={}, lines=[])
        for key in ('crop_bbox',):
            if b.get(key):
                new[key] = flat(b[key])
        for key in ('holes', 'solid'):
            if b.get(key):
                new[key] = [flat(v) for v in b[key]]
        blocks.append(new)
    return dict(page, width=size[1], height=size[0], blocks=blocks, layout=dict(page['layout'], columns=[], text_area=None, content_area=None))


def plan_lines(lines, size, turn):
    """Lines of the plan set on the turned copy, where they stand on the page: ``x`` / ``baseline`` is the point where the line starts,
    and with ``turn`` it runs up or down from there."""
    out = []
    for ln in lines:
        x, y = point_to_page(ln['x'], ln['baseline'], size, turn)
        out.append(dict(ln, x=round(x, 2), baseline=round(y, 2), turn=turn))
    return out


def line_box(ln, asc, desc):
    """The box of a turned line of the plan with that much above and below its baseline."""
    x, y, w = ln['x'], ln['baseline'], ln['width']
    return (x - asc, y - w, x + desc, y) if ln['turn'] == 'up' else (x - desc, y, x + asc, y + w)


# ---------------------------------------------------------------- finding
def _strips(page, margins):
    """(The ink of the page, that outside photographs, boxes of what looks like turned lines: rows of letters on the turned page, and no level text)."""
    import cv2
    from deskew import ink_mask
    from illustrations import detect_tonal_images, text_line_mask
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    ink = ink_mask(gray)
    ml, mt, mr, mb = margins
    ink[:mt] = 0; ink[h - mb:] = 0; ink[:, :ml] = 0; ink[:, w - mr:] = 0
    _, level = text_line_mask(ink)
    rest = ink.copy()                            # (to look for lines only: a pile of turned letters can pass for a level line)
    rest[cv2.dilate(level.astype(np.uint8), np.ones((5, 9), np.uint8)) > 0] = 0
    drawn = ink.copy()
    for x1, y1, x2, y2 in (r['bbox'] for r in detect_tonal_images(page, 'L', margins)):       # the grain of a photograph
        rest[max(0, y1):y2, max(0, x1):x2] = drawn[max(0, y1):y2, max(0, x1):x2] = 0
    _, blobs = text_line_mask(turned_image(rest, 'up'))
    n, _, st, _ = cv2.connectedComponentsWithStats(blobs.astype(np.uint8), 8)
    rows = [[int(x), int(y), int(x + ww), int(y + hh)] for x, y, ww, hh, _ in st[1:] if ww >= MIN_LONG and ww >= 3 * hh]
    side = turned_image(drawn, 'up')
    return ink, drawn, [to_page(part, (w, h), 'up') for b in _grouped(rows) for part in _to_ends(side, _columns(side, b, rows), rows)]


def _to_ends(side, parts, rows):
    """The boxes with the ends of their lines.  The first letters of lines that stand side by side are a pile that can pass for a short
    level line, and are then missing: ink that goes on without a wide space, and ends within a few letters, belongs to the text."""
    out = []
    for x1, y1, x2, y2 in parts:
        high = float(np.median([r[3] - r[1] for r in rows if r[0] < x2 and r[2] > x1 and r[1] < y2 and r[3] > y1] or [y2 - y1]))
        far, gap = int(5 * high), max(3, int(.8 * high))
        for before in (True, False):
            band = side[y1:y2, max(0, x1 - far):x1][:, ::-1] if before else side[y1:y2, x2:x2 + far]
            ink = [-1] + [int(v) for v in np.nonzero((band > 0).any(0))[0]]
            end = next(a for a, b in zip(ink, ink[1:] + [10 ** 6]) if b - a > gap) + 1
            if not end or end + gap > band.shape[1]:               # nothing there, or it goes on: something else
                continue
            a, b = (x1 - end, x1) if before else (x2, x2 + end)
            if any(o[0] < b and o[2] > a and o[1] < y2 and o[3] > y1 for o in parts if o != [x1, y1, x2, y2]):
                continue
            x1, x2 = min(x1, a), max(x2, b)
        out.append([x1, y1, x2, y2])
    return out


def _short_line(drawn, box, turn, high):
    """The box (on the page) with a last line of a word or two, which is too short to be taken for a line: one row of ink right after
    the others, ``high`` like them, with paper behind it."""
    h, w = drawn.shape
    x1, y1, x2, y2 = to_turned(box, (w, h), turn)
    band = turned_image(drawn, turn)[y2:y2 + int(3.5 * high), x1:x2] > 0
    ink = [int(v) for v in np.nonzero(band.sum(1) >= 2)[0]]
    if not ink or not 1 <= ink[0] <= 2 * high:
        return box
    end = next(a for a, b in zip(ink, ink[1:] + [10 ** 6]) if b - a > 2) + 1
    if .5 * high <= end - ink[0] <= 1.4 * high and end + CLEAR <= len(band):
        return to_page([x1, y1, x2, y2 + end], (w, h), turn)
    return box


def _columns(side, box, rows):
    """A turned list set in columns, as its columns: four rows or more with the same blank band between their pieces."""
    x1, y1, x2, y2 = box
    mine = [r for r in rows if r[0] >= x1 and r[1] >= y1 and r[2] <= x2 and r[3] <= y2]
    high = float(np.median([r[3] - r[1] for r in mine])) if mine else 0
    if not mine or y2 - y1 < 5 * high:
        return [box]
    part = side[y1:y2, x1:x2] > 0
    ink = part.any(0)
    out, start, blank = [], 0, 0
    for x in range(x2 - x1 + 1):
        if x < x2 - x1 and not ink[x]:
            blank += 1
            continue
        if blank >= BAND * high and x < x2 - x1 and x - blank - start >= MIN_LONG / 2:
            out.append((start, x - blank))
            start = x
        blank = 0
    out.append((start, x2 - x1))
    boxes = []
    for a, b in out:
        ys = np.nonzero(part[:, a:b].any(1))[0]
        boxes.append([x1 + a, y1 + int(ys[0]), x1 + b, y1 + int(ys[-1]) + 1])
    return boxes


def _grouped(rows):
    """Lines (level) that belong to one text: the next line under it, or the same line after a wide space."""
    rows = [list(r) for r in sorted(rows, key=lambda r: (r[1], r[0]))]
    heights = {id(r): r[3] - r[1] for r in rows}
    again = True
    while again:
        again = False
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                hi = max(heights[id(a)], heights[id(b)])
                dx, dy = max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])
                if dy <= 1.5 * hi and dx <= 0 or dy <= 0 and dx <= 3 * hi:
                    a[:] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    heights[id(a)] = min(heights[id(a)], heights[id(b)])
                    rows = [r for r in rows if r is not b]
                    again = True
                    break
            if again:
                break
    return rows


def _alone(ink, box):
    """Whether a strip has paper on both of its long sides: lettering in a drawing or the edge of a photograph has not."""
    x1, y1, x2, y2 = box
    beside = [ink[y1:y2, max(0, x1 - 2 - CLEAR):max(0, x1 - 2)], ink[y1:y2, x2 + 2:x2 + 2 + CLEAR]]
    return all(not s.size or (s > 0).mean() <= .05 for s in beside)


def outside(found, pictures):
    """The texts found that do not stand in one of the ``pictures``: lettering in a drawing stays with it."""
    def inside(a, p):
        x, y = (a['box'][0] + a['box'][2]) / 2, (a['box'][1] + a['box'][3]) / 2
        return p[0] <= x <= p[2] and p[1] <= y <= p[3]
    return [a for a in found if not any(inside(a, p['bbox']) for p in pictures)]


def clear_of(box, strips):
    """The box of a picture without the turned texts at its left or right side."""
    x1, y1, x2, y2 = box
    for a, b, c, d in strips:
        if min(x2, c) > max(x1, a) and min(y2, d) > max(y1, b):
            if (a + c) / 2 > (x1 + x2) / 2 and a > x1:
                x2 = a
            elif (a + c) / 2 <= (x1 + x2) / 2 and c < x2:
                x1 = c
    return [x1, y1, x2, y2]


def letters(lines):
    return sum(c.isalpha() for l in lines for c in l['text'])


def real_text(lines):
    """Whether lines read on a turned page are words: enough letters, read surely, most of them in words of three or more."""
    n = letters(lines)
    if n < MIN_LETTERS:
        return False
    sure = sum(l['confidence'] * len(l['text']) for l in lines) / sum(len(l['text']) for l in lines)
    words = re.findall(r'[^\W\d_]{3,}', ' '.join(l['text'] for l in lines))
    return sure >= SURE and sum(map(len, words)) >= .6 * n


def find(page, margins, lang, scale=2.0, hires=None, f=1.0):
    """Turned texts on a page (``hires``: a function giving the full-resolution page): areas like those marked by hand, with ``turn``."""
    import areas
    ink, drawn, boxes = _strips(page, margins)
    out = []
    for box in boxes:
        if not _alone(ink, box):
            continue
        # some room for the reading, less where the next column begins
        near = [b for b in boxes if b is not box and min(b[2], box[2]) > max(b[0], box[0])]
        up = min([4] + [(box[1] - b[3]) // 2 for b in near if b[3] <= box[1]])
        down = min([4] + [(b[1] - box[3]) // 2 for b in near if b[1] >= box[3]])
        box = [max(0, box[0] - 2), max(0, box[1] - up), min(page.shape[1], box[2] + 2), min(page.shape[0], box[3] + down)]
        big = hires() if hires else None
        turn, lines = areas.read_turned(page, box, lang, scale, big, f)
        if real_text(lines):
            high = float(np.median([l['bbox'][2] - l['bbox'][0] for l in lines]))
            more = _short_line(drawn, box, turn, high)
            if more != box and len(areas.read_turned(page, more, lang, scale, big, f, (turn,))[1]) > len(lines):
                box = more
            out.append({'kind': 'text', 'role': '', 'box': box, 'turn': turn, 'found': True})
    return out
