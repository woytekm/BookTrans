"""Areas of a scan marked by hand as text or as a picture (no GUI toolkit, testable alone).

The program finds text and pictures itself; where it fails (a subtitle, faint or tiny print, text on a drawing) a human
draws a rectangle in the *Scan settings* window.  The areas are stored with the scan's settings (``scan_settings.py``)::

    "areas": [{"kind": "text", "role": "heading", "box": [0.12, 0.40, 0.45, 0.43]}, {"kind": "picture", "box": [...]}]

``box`` is a fraction of the width and height of the *scan as it is*, before it is divided and straightened, so it stays
right when the tilt, the resolution of the analysis or the fold changes; ``role`` is missing for "decide yourself".

What an area does (the rest of the page is analysed as always):

* stage 1 paints the areas over in paper colour before it looks for pictures and text, and adds them afterwards; a picture
  it still finds across a picture area gives way to it;
* a text area over a picture, found or marked, is a hole in it: the text is read, and ``docmodel`` blanks that part of the
  picture (``blank``).  A found picture with nothing drawn on that side of the text just ends at the text;
* stage 2 reads a text area alone and makes one region of it, whatever its lines look like;
* on a page whose type was set to ``contents`` a text area without a role, an ``entry`` or a ``heading`` is not read alone:
  it says which lines belong together (``contents.entries``), and the entry gets the page number on its line;
* stages 3 and 4 neither drop it as noise nor join it to a neighbour on the page.
"""
import re

import numpy as np

KINDS = ('text', 'picture')
ROLES = ('heading', 'caption', 'paragraph', 'footnote')
PAGE_TYPES = {'text': ROLES, 'contents': ('entry', 'heading', 'paragraph')}      # a page's type decides what can be marked on it
ALL_ROLES = tuple(dict.fromkeys(r for roles in PAGE_TYPES.values() for r in roles))
LINE_TYPE = {'heading': 'heading_line', 'caption': 'caption_line', 'paragraph': 'body_line', 'footnote': 'footnote_or_footer'}
MIN_SIDE = 12              # px of the working page: what is left of a picture beside an area must be larger


# ---------------------------------------------------------------- boxes
def crosses(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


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


def blank(crop, holes):
    """A copy of a picture's pixels with the ``holes`` (its own pixels) in the paper tone found there."""
    out = crop.copy()
    H, W = out.shape[:2]
    for h in holes:
        x1, y1, x2, y2 = (int(round(v)) for v in h)
        part = out[max(0, y1):min(H, max(0, y2)), max(0, x1):min(W, max(0, x2))]
        if part.size:
            light = part.mean(axis=2)
            part[:] = np.median(part[light >= np.median(light)], axis=0)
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
    """A copy of ``img`` with the areas in paper colour (``f``: its pixels per pixel of the areas)."""
    if not areas:
        return img
    from imgutil import paper_color
    out, paper = img.copy(), paper_color(img)
    for a in areas:
        x1, y1, x2, y2 = (int(round(v * f)) for v in a['box'])
        out[y1:y2, x1:x2] = paper
    return out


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
            {'bbox': list(a['box']), 'detector': 'marked', 'marked': True, 'type': 'text', 'role': a.get('role') or '',
             'text': '', 'ocr_confidence': 0, 'ocr_line_height': 0} for a in areas]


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


def read(page, box, lang, scale=2.0, hires=None, f=1.0):
    """The lines of a text area, read alone: as a block and, when that gives a single row or none, also as one line."""
    from stage2 import ocr_lines
    get = lambda psm: without_edges(rows(ocr_lines(page, box, lang, context=0, scale=scale, hires=hires, f=f, psm=psm)))
    best = get(6)
    if len(best) <= 1:
        one = get(7)
        if score(one) > score(best):
            best = one
    return best


def region(lines, role, others, images, page_h, page):
    """One stage 2 region of the lines of a text area.  Without a ``role`` its lines vote, judged among the ``others``."""
    import copy
    import stage2
    judged, _ = stage2.classify_lines(copy.deepcopy(others) + lines, images, page_h, page)
    typ = LINE_TYPE.get(role)
    if not typ:
        types = [l['type'] for l in lines]
        typ = max(sorted(set(types)), key=types.count)
    for i, ln in enumerate(lines):
        ln.update(type=typ, paragraph_break=i == 0, paragraph_break_reason='marked_by_hand' if i == 0 else None,
                  classification_reason='area marked by hand', classification_confidence=1.0)
    return dict(stage2.make_region(lines, 0, typ), marked=True)


def captions_beside(lines, marked, images, page_h, page, body):
    """A marked caption is a caption for the lines the program judges, too: a small line beside or under it goes with it
    (without this ``75 SCHLOSSTURM`` turned into a heading once the legend on its row was marked).  ``marked``:
    ``[(lines, role)]``; the types in ``lines`` change in place."""
    import copy
    import stage2
    known = []
    for own, role in marked:
        if own and (role == 'caption' or not role and region(copy.deepcopy(own), '', lines, images, page_h, page)['type'] == 'caption'):
            known += [dict(l, type='caption_line') for l in own]
    if known:
        stage2.absorb_caption_continuations(lines + known, body)


# ---------------------------------------------------------------- stage 6
MARK = re.compile(r'\W*([^\W\d_]|\d{1,2})[\W_]+(?=\w)')          # ``a VERLIESS``, ``b) Küche``, ``3. Turm``


def list_breaks(rows, text):
    """``text`` (the translation of an area) with the line breaks of a printed list: when its ``rows`` start with marks that
    count on (a, b, c or 1, 2, 3; a row without one belongs to the entry above) and the translation has each mark once,
    in that order, every entry starts a line.  Anything else is returned as it is."""
    marks = [m.group(1) for m in map(MARK.match, rows) if m]
    code = [int(m) if m.isdigit() else ord(m) for m in marks]
    if len(marks) < 2 or not MARK.match(rows[0]) or any(b - a != 1 for a, b in zip(code, code[1:])):
        return text
    at = []
    for m in marks:
        found = [x.start() for x in re.finditer(r'(?<!\S)\(?%s(?=[\s.):_])' % re.escape(m), text)]
        if len(found) != 1 or at and found[0] <= at[-1]:
            return text
        at.append(found[0])
    if text[:at[0]].strip():
        return text
    return '\n'.join(text[a:b].strip() for a, b in zip(at, at[1:] + [len(text)]))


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
def found(stage_dir):
    """What the program made of a finished scan: [{'kind', 'marked', 'box'}], boxes as fractions of the scan."""
    import json
    from pathlib import Path
    try:
        scan = json.loads((Path(stage_dir) / 's1' / 'page_structure.json').read_text(encoding='utf-8'))
        read_pages = json.loads((Path(stage_dir) / 's2' / 'page_structure_stage2.json').read_text(encoding='utf-8'))['pages']
        W, H, out = scan['width'], scan['height'], []
        for p1, p2 in zip(scan['pages'], read_pages):
            back = inverse(p1['deskew']['matrix_src_to_dst'])
            for r in p2['regions']:
                x1, y1, x2, y2 = move(r['bbox'], back)
                x1, x2 = x1 + p1['x_offset'], x2 + p1['x_offset']
                out.append({'kind': 'picture' if r['type'] == 'illustration' else 'text', 'marked': bool(r.get('marked')),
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
            return read(img(p['page_image']), box, lang, scale, img(p['page_image_full']) if p.get('page_image_full') else None, f)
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
    return read(small, [v / f for v in box], lang, scale, crop if f > 1 else None, f)
