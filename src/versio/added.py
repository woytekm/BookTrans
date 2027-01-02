"""Pages added to the book for text that has no place on its own page.

``plan['added']`` is a list of sheets, in the order they are bound::

    {'after': 23, 'source': 22, 'page': 23, 'side': 'L', 'like': 20, 'lines': [...], 'number': {...}}

``after``: index of the page of the document the sheet follows.  ``source``: the page its text comes from; the sheet carries that page's number
(``page``; ``number``: the printed number, {'page': index, 'block': id, 'at': [x, y]}) with a plus sign after it.  ``like``: the page whose size, paper and margins
it has.  A book of spreads gets a whole spread, its text on the left page and the right one empty (setting ``added_pages``
'book'); a book of single pages, or the setting 'page', one page.  When the right page of the spread is empty in the original, the text
of the left one goes there first: that sheet has ``instead``, the index of the empty page, and is drawn and saved in its place.  The pages of the document keep their places in every list, so
settings and corrections do not move when a sheet is added or goes away."""
from pathlib import Path

import vertical

ADDED_PAGES = ('book', 'page', 'none')
FITTING = ('both', 'spacing', 'size', 'overflow')      # what a page may change to hold its text (layout.page_fits)
FULL = 0.6              # a page to copy the margins from has at least this part of the lines of a full one


def sides(page, wish):
    """The sides of the sheets added after ``page``."""
    side = page.get('side') or ''
    return ['L', 'R'] if wish == 'book' and side in ('L', 'R') else [side]


def last_of_spread(pages, pi):
    """Index of the last page of the spread of page ``pi``."""
    key = pages[pi].get('spread')
    while key is not None and pi + 1 < len(pages) and pages[pi + 1].get('spread') == key:
        pi += 1
    return pi


def empty_right(pages, plan_pages, pi):
    """Index of the right page beside the left page ``pi`` when nothing is printed on it, or None."""
    q = last_of_spread(pages, pi)
    if q != pi + 1 or pages[pi].get('side') != 'L' or pages[q].get('side') != 'R':
        return None
    return None if plan_pages[q]['lines'] or {b['block_id'] for b in pages[q]['blocks']} - set(plan_pages[q].get('dropped', ())) else q


def instead(plan, pi):
    """The sheet that takes the place of the empty page ``pi``, or None."""
    return next((s for s in (plan or {}).get('added', ()) if s.get('instead') == pi), None)


def model(flow_pages, pages, pi, side):
    """The page of running text whose margins a sheet of this side gets: the nearest well filled one."""
    of_side = [p for p in flow_pages.values() if (pages[p.pi].get('side') or '') == side]
    most = max((len(p.lines) for p in of_side), default=0)
    good = [p for p in of_side if len(p.lines) >= FULL * most]
    return min(good, key=lambda p: abs(p.pi - pi)) if good else flow_pages[pi]


def number(pages, pi, like, side):
    """The printed number of page ``pi`` and its place on a sheet like page ``like``."""
    mark = lambda k: next((b for b in pages[k]['blocks'] if b.get('role') == 'page_mark' and b['kind'] == 'graphic'), None)
    mine = mark(pi)
    if not mine:
        return None
    x1, y1, x2, _ = mine['bbox']
    other = (pages[pi].get('side') or '') != side
    if other or side in ('L', 'R') and like != pi:         # its place against the text is that on the model page
        there = mark(like)
        if there:
            x1, y1 = there['bbox'][0] if side == 'L' else there['bbox'][2] - (x2 - x1), there['bbox'][1]
        elif other:
            x1 = (pages[like].get('width') or x2) - x2
    return {'page': pi, 'block': mine['block_id'], 'at': [round(x1, 1), round(y1, 1)]}


def of(plan, pi, nth):
    """The ``nth`` sheet (from 1) with text of page ``pi``, the empty ones of its spread counted, or None."""
    mine = [s for s in (plan or {}).get('added', ()) if s['source'] == pi]
    return mine[nth - 1] if 0 < nth <= len(mine) else None


def in_order(plan, count):
    """[(page index, nth)] of a book of ``count`` pages as it is bound: nth 0 is the page itself, 1, 2 … its sheets (``of``).
    A sheet in the place of an empty page stands where that page was, which is not listed."""
    nth, seen = {}, {}
    for s in (plan or {}).get('added', ()):
        seen[s['source']] = nth[id(s)] = seen.get(s['source'], 0) + 1
    out = []
    for pi in range(count):
        taken = instead(plan, pi)
        out.append((taken['source'], nth[id(taken)]) if taken else (pi, 0))
        out += [(s['source'], nth[id(s)]) for s in bound_after(plan, pi)]
    return out


def shown_with(plan, pi):
    """The sheets with text from page ``pi``."""
    return [s for s in (plan or {}).get('added', ()) if s['source'] == pi and s['lines']]


def bound_after(plan, pi):
    """The sheets that follow page ``pi`` in the finished book."""
    return [s for s in (plan or {}).get('added', ()) if s['after'] == pi and 'instead' not in s]


def names(plan):
    """[(sheet, its file name)] in the order of the book, without those in the place of an empty page (they have that page's name)."""
    out, count = [], {}
    for s in (plan or {}).get('added', ()):
        if 'instead' in s:
            continue
        n = count[s['after']] = count.get(s['after'], 0) + 1
        out.append((s, 'page_%03d_%s_added%d.png' % (s['page'], s['side'], n)))
    return out


def line_extent(lines):
    """(left, top, right, bottom) of typeset lines, or None."""
    boxes = [vertical.line_box(ln, ln['size'], 0) if ln.get('turn') else
             (ln['x'], ln['baseline'] - ln['size'], ln['x'] + ln['width'], ln['baseline']) for ln in lines]
    return tuple(f(b[k] for b in boxes) for k, f in enumerate((min, min, max, max))) if boxes else None


def _plus(canvas, img, at, fonts):
    """A plus sign after the page number ``img`` drawn at ``at``: three quarters of the height of its digits, in their colour."""
    import numpy as np
    from PIL import ImageDraw
    rgb = np.asarray(img).astype(float)
    dark = 1.0 - rgb.mean(axis=2) / max(1.0, np.percentile(rgb.mean(axis=2), 90))
    ink = dark > 0.5 * dark.max() if dark.max() > 0.15 else np.zeros(dark.shape, bool)
    rows, cols = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
    if not len(rows):
        return
    top, foot, left, right = at[1] + rows[0], at[1] + rows[-1] + 1, at[0] + cols[0], at[0] + cols[-1] + 1
    wide = 0.75 * (foot - top)
    x1, _, x2, _ = fonts.get('regular', 100).getbbox('+')
    font = fonts.get('regular', 100 * wide / (x2 - x1))
    x1, y1, x2, y2 = font.getbbox('+')
    x = right + 0.25 * wide if right + 1.5 * wide < canvas.width else left - 0.25 * wide - (x2 - x1)      # before it where the sheet ends
    colour = tuple(int(v) for v in np.median(rgb[ink], axis=0))
    ImageDraw.Draw(canvas).text((x - x1, (top + foot - y1 - y2) / 2), '+', font=font, fill=colour)


def frame(doc, sheet, position='original'):
    """Where the sheet's content goes on the output page: ``render.page_frame`` for the page it is like."""
    import render as R
    return R.page_frame(doc, sheet['like'], position, extent=line_extent(sheet['lines']))


def draw_marks(canvas, doc, pp, S, dx=0.0, dy=0.0):
    """Numbers of a table of contents that came here from another page with their entry (``marks``, see ``listflow``)."""
    from PIL import Image
    import render as R
    for m in pp.get('marks', ()):
        b = next((b for b in doc['pages'][m['page']]['blocks'] if b['block_id'] == m['block']), None)
        if b and b.get('file'):
            x1, y1, x2, y2 = b.get('crop_bbox') or b['bbox']
            img = Image.open(Path(doc.get('_dir', '.')) / b['file']).convert('RGB')
            img = img.resize((max(1, int(round((x2 - x1) * S))), max(1, int(round((y2 - y1) * S)))), Image.LANCZOS)
            R._ink_only(canvas, img, (int(round((m['at'][0] + dx) * S)), int(round((m['at'][1] + dy) * S))))


def draw(doc, plan, sheet, fonts, ink, S, position='original'):
    """The sheet as a picture, ``S`` output pixels a working pixel."""
    import numpy as np
    from PIL import Image, ImageDraw
    import render as R
    page = doc['pages'][sheet['like']]
    base = Path(doc.get('_dir', '.'))
    paper = page['layout'].get('paper_color_rgb')
    if not paper:
        with Image.open(base / page['image']) as im:
            paper = np.percentile(np.asarray(im.convert('RGB')).reshape(-1, 3), 90, axis=0).astype(int).tolist()
    dx, dy, W, H = frame(doc, sheet, position)
    if not (W and H):
        with Image.open(base / page['image']) as im:
            W, H = im.size
    canvas = Image.new('RGB', (max(1, int(round(W * S))), max(1, int(round(H * S)))), tuple(paper))
    num = sheet.get('number')
    if num:
        b = next((b for b in doc['pages'][num['page']]['blocks'] if b['block_id'] == num['block']), None)
        if b and b.get('file'):
            img = Image.open(base / b['file']).convert('RGB')
            box = b.get('crop_bbox') or b['bbox']
            img = img.resize((max(1, int(round((box[2] - box[0]) * S))), max(1, int(round((box[3] - box[1]) * S)))), Image.LANCZOS)
            at = (num['at'][0] + box[0] - b['bbox'][0] + dx, num['at'][1] + box[1] - b['bbox'][1] + dy)
            at = tuple(int(round(v * S)) for v in at)
            R._ink_only(canvas, img, at)
            _plus(canvas, img, at, fonts)
    draw_marks(canvas, doc, sheet, S, dx, dy)
    pen = ImageDraw.Draw(canvas)
    R.draw_dots(pen, sheet, S, tuple(ink), dx, dy)
    for line in sheet['lines']:
        line = dict(line, x=line['x'] + dx, baseline=line['baseline'] + dy)
        R.draw_line(pen, line, fonts.get(line['style'], line['size'] * S), S, tuple(ink), fonts=fonts)
    return canvas
