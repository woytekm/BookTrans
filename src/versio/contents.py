#!/usr/bin/env python3
"""Contents pages (Inhalt): found by their geometry before any text is read, then divided into entries.

What makes a page a list of contents is a **column of page numbers**: short items that end on one edge at the right, each
alone there (blank paper or a row of dots between it and the text).  ``find`` looks for it among the connected components of the
page; only when it is there are the items read (``numbers_ok``) to see that they are page numbers and rise down the page.  A page
of running text, plates or captions has no such column, so nothing is read and nothing changes for it.

``find`` -> ``{'numbers': [...], 'pieces': [...]}`` -> ``entries``: the pieces of text joined into entries.  A piece is a stretch
of one printed line; the rows of dots belong to no piece.  All coordinates are working pixels of the deskewed page.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import typeface
from imgutil import crop_for_ocr, paper_color

MIN_NUMBERS = 4                 # fewer numbers do not make a column
MIN_SHARE = 0.3                 # ... and this share of the page's text lines must end in one
MIN_APART = 0.6                 # share of the numbers that must stand clear of the text before them
MIN_PAPER = 0.8                 # share of blank paper in the strip that holds the numbers
PAGE_MARGIN = 12                # px: side margin on a single page, whose edge is the picture's (numbers can be close to it)
ROW_PAD = 3                     # px: a number can stand a little higher or lower than the marked text of its row
EDGE_TOL = 7                    # px: the numbers' right ends lie on one (perhaps leaning) line
GAP = 1.15                      # x the glyph height: a wider gap divides a line into pieces
READ_OK = 0.6                   # share of the numbers that must read as numbers ...
RISE_OK = 0.6                   # ... and of those that must be in rising order
LED_OK = 0.6                    # ... unless rows of dots lead up to this share of them


def _components(gray, margins, groups=()):
    """(glyph boxes, dot boxes) as int arrays of x1, y1, x2, y2.  The margins hold dirt and are left out, except for areas
    marked by hand (``groups``) and the rest of their rows: the number stands beside the marked text."""
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    h, w = gray.shape
    ml, mt, mr, mb = margins
    seen = np.zeros((h, w), bool)
    seen[mt:h - mb, ml:w - mr] = True
    for x1, y1, x2, y2 in (g['box'] for g in groups):
        seen[y1:y2, x1:x2] = True
        seen[max(0, y1 - ROW_PAD):y2 + ROW_PAD, ml:w - mr] = True
    bw[~seen] = 0
    n, _, st, _ = cv2.connectedComponentsWithStats(bw, 8)
    st = st[1:]
    b = np.stack([st[:, 0], st[:, 1], st[:, 0] + st[:, 2], st[:, 1] + st[:, 3]], axis=1) if n > 1 else np.zeros((0, 4), int)
    ww, hh = b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]
    glyph = (hh >= 5) & (hh <= 60) & (ww <= 160) & (ww >= 1) & (st[:, 4] >= 6)
    dot = (hh <= 4) & (ww <= 5)
    return b[glyph], b[dot]


def _pieces(glyphs):
    """Glyphs chained into stretches of one line -> ``[[glyph boxes]]``, each from left to right."""
    done, live = [], []                                    # live: chains whose end is still near enough to be continued
    for g in sorted(map(tuple, glyphs.tolist())):
        near = []
        for c in live:
            (near if g[0] - c['x2'] <= 45 else done).append(c)
        live = near
        best = None
        for c in live:
            over = min(c['bot'], g[3]) - max(c['top'], g[1])
            gap = g[0] - c['x2']
            if over >= .5 * min(c['bot'] - c['top'], g[3] - g[1]) and gap <= GAP * max(c['h'], min(g[3] - g[1], 14)) \
                    and (best is None or gap < best[0]):
                best = (gap, c)
        if best:
            c = best[1]
            c['g'].append(g)
        else:
            c = {'g': [g]}
            live.append(c)
        tail = c['g'][-6:]
        c.update(x2=max(t[2] for t in tail), top=min(t[1] for t in tail[-3:]), bot=max(t[3] for t in tail[-3:]),
                 h=max(6.0, sorted(t[3] - t[1] for t in tail)[len(tail) // 2]))
    return [c['g'] for c in done + live]


def _box(c):
    a = np.array(c)
    return [int(a[:, 0].min()), int(a[:, 1].min()), int(a[:, 2].max()), int(a[:, 3].max())]


def _height(c):
    return float(np.percentile([g[3] - g[1] for g in c], 70))


def _piece(c):
    return {'bbox': _box(c), 'h': _height(c), 'glyphs': c}


def _column(cands):
    """The largest set of short items whose right ends lie on one line ``x = a + b*y`` (a photographed page leans)."""
    if not cands:
        return []
    x = np.array([c['bbox'][2] for c in cands], float)
    y = np.array([c['y'] for c in cands], float)
    best = np.zeros(len(x), bool)
    for i in range(len(x)):
        dy = y - y[i]
        far = np.abs(dy) >= 40
        slopes = np.concatenate([[0.0], (x[far] - x[i]) / dy[far]])
        slopes = slopes[np.abs(slopes) <= .06]
        on = np.abs(x[None, :] - (x[i] + slopes[:, None] * dy[None, :])) <= EDGE_TOL
        k = int(np.argmax(on.sum(axis=1)))
        if on[k].sum() > best.sum():
            best = on[k]
    return [c for c, o in zip(cands, best) if o]


def _dotted(dots, p, gh):
    """A row of dots leads up to the item ``p``: three or more specks at its height, just left of it."""
    x1, y1, _, y2 = p['bbox']
    near = (dots[:, 2] <= x1 + 1) & (dots[:, 0] >= x1 - 8 * gh) & (dots[:, 1] >= y1 - .3 * gh) & (dots[:, 3] <= y2 + .4 * gh)
    return int(near.sum()) >= 3


def find(gray, margins, side='L', sure=False, groups=()):
    """The number column and the pieces of text of a page, or ``None`` when the page has no such column.
    ``sure``: a human says it is a table of contents, so one number is enough and nothing has to prove it.
    ``groups``: areas marked by hand, read also where the page's margins are ignored."""
    least = 1 if sure else MIN_NUMBERS
    if side == 'P':
        margins = (min(margins[0], PAGE_MARGIN), margins[1], min(margins[2], PAGE_MARGIN), margins[3])
    glyphs, dots = _components(gray, margins, groups)
    if len(glyphs) < 20 or len(glyphs) > 6000:
        return None
    pieces = [_piece(c) for c in _pieces(glyphs)]
    for p in pieces:
        p['y'] = (p['bbox'][1] + p['bbox'][3]) / 2
    body = [p for p in pieces if len(p['glyphs']) >= 5 and p['h'] >= 7]
    if len(body) < (1 if sure else 3):
        return None
    gh = float(np.median([p['h'] for p in body]))
    specks = [p for p in pieces if p['h'] < .5 * gh]        # larger dots of the leaders, i-dots, commas
    if specks:
        dots = np.concatenate([dots, np.array([g for p in specks for g in p['glyphs']])])
        pieces = [p for p in pieces if p['h'] >= .5 * gh]
    width = lambda p: p['bbox'][2] - p['bbox'][0]
    left, right = min(p['bbox'][0] for p in body), max(p['bbox'][2] for p in pieces)
    short = [p for p in pieces if .5 * gh <= p['h'] <= 1.8 * gh and width(p) <= 6 * gh and len(p['glyphs']) <= 9
             and p['bbox'][0] > left + .5 * (right - left)]
    # alone: no text right of it on its line, and a gap (or dots) before it
    def alone(p):
        for q in pieces:
            if q['bbox'][0] > p['bbox'][0] and q is not p and min(p['bbox'][3], q['bbox'][3]) - max(p['bbox'][1], q['bbox'][1]) > .4 * p['h'] \
                    and q['h'] >= .5 * gh:
                return False
        return True
    def apart(p):
        """Clear of the text before it: a wide gap, or a row of dots."""
        gaps = [p['bbox'][0] - q['bbox'][2] for q in pieces if q is not p and q['bbox'][2] <= p['bbox'][0]
                and q['bbox'][1] < p['y'] < q['bbox'][3]]
        return not gaps or min(gaps) >= 2 * gh or _dotted(dots, p, gh)
    cands = [p for p in short if alone(p)]
    if len(cands) < least:
        return None
    # figures are about as tall as each other; the parts of a picture are not
    tall = np.array([p['h'] for p in cands])
    ref = max(tall, key=lambda t: (np.abs(tall - t) <= .18 * t + 1).sum())
    col = _column([p for p in cands if abs(p['h'] - ref) <= .18 * ref + 1 and (max(g[3] - g[1] for g in p['glyphs']) <= 1.5 * ref)])
    if len(col) < least or not sure and sum(map(apart, col)) < MIN_APART * len(col):
        return None
    # blank paper around them, not a photograph
    x1, y1 = min(p['bbox'][0] for p in col), min(p['bbox'][1] for p in col)
    x2, y2 = max(p['bbox'][2] for p in col), max(p['bbox'][3] for p in col)
    strip = gray[max(0, y1 - 4):y2 + 4, max(0, x1 - int(2 * gh)):x2 + 4]
    if not sure and float((strip > .82 * np.percentile(gray, 80)).mean()) < MIN_PAPER:
        return None
    ids = {id(p) for p in col}
    # justified text ends on one edge too: there whole lines do, not only short items
    xs, ys = np.array([p['bbox'][2] for p in col], float), np.array([p['y'] for p in col], float)
    b, a = np.polyfit(ys, xs, 1) if np.ptp(ys) > 40 else (0.0, float(np.median(xs)))
    if not sure and sum(abs(p['bbox'][2] - (a + b * p['y'])) <= 2 * EDGE_TOL for p in body if id(p) not in ids and width(p) > 6 * gh) > .34 * len(col):
        return None
    y1, y2 = min(p['bbox'][1] for p in col) - 3 * gh, max(p['bbox'][3] for p in col) + gh
    rows = []                                              # the text lines between the first and the last number
    for p in sorted((p for p in body if id(p) not in ids and y1 <= p['y'] <= y2), key=lambda p: p['y']):
        if not rows or p['y'] - rows[-1] > .8 * gh:
            rows.append(p['y'])
    if not sure and (not rows or len(col) < MIN_SHARE * len(rows)):
        return None
    return {'margins': margins, 'edge': (float(a), float(b)), 'numbers': sorted(col, key=lambda p: p['y']), 'pieces': [p for p in pieces if id(p) not in ids],
            'dots': dots, 'glyph_height': gh, 'rows': len(rows)}


# ---------------------------------------------------------------- the numbers
def _ocr(page, hires, f, box, lang, config, scale=2.5):
    """Tesseract's text of a small box (working px), cut from the full-resolution page when there is one."""
    import pytesseract
    src, k = (hires, f) if hires is not None and f > 1 else (page, 1.0)
    crop, _ = crop_for_ocr(src, [v * k for v in box], context=int(round(3 * k)), pad=int(round(12 * k)), color=paper_color(page))
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    if abs(scale / k - 1) > .05:
        gray = cv2.resize(gray, None, fx=scale / k, fy=scale / k, interpolation=cv2.INTER_AREA if scale < k else cv2.INTER_CUBIC)
    return ' '.join(typeface.clean(pytesseract.image_to_string(gray, lang=lang, config=config), lang).split())


NUMERIC = re.compile(r'^\d{1,4}(?:\s*[-\u2013\u2014 ]\s*\d{1,4})?$')
LOOKALIKE = str.maketrans({'O': '0', 'o': '0', 'l': '1', 'I': '1', '|': '1', 'i': '1', 'S': '5', 'B': '8', 'Z': '2', 'z': '2'})


WORDS = re.compile(r'[^\W\d_]{3}')
REFS = re.compile(r'^\d{1,4}(?:(?:[\s,.;\-\u2013\u2014]|\bff?\b|\bu(?:nd|\.)|\bbis\b|\beinsch\w*)+\d{1,4})*(?:\s*ff?)?$', re.I)


def as_number(text):
    """'23' / '11 15' / '49, 50' / '5 bis einschlie\u00dflich 19' as printed at the end of an entry -> its first number, or ``None``."""
    t = text.strip(' .,;:\'"\u201e\u201c\u2018\u2019_~*-\u2013\u2014')
    if any(c.isdigit() for c in t):
        t = t.translate(LOOKALIKE)
    if not NUMERIC.match(t):
        t = text.strip(' .,;:\'"')
        if not REFS.match(t):
            return None
    return int(re.match(r'\d+', t).group())


def _rising(values):
    """Length of the longest run of the values (not necessarily neighbours) that never falls."""
    best = []
    for i, v in enumerate(values):
        best.append(1 + max([best[j] for j in range(i) if values[j] <= v], default=0))
    return max(best, default=0)


def read_numbers(found, page, hires=None, f=1.0, lang='deu', sure=False):
    """Read the items of the column.  -> True when they are page numbers: most read as numbers, and those rise down the page.
    Every item gets ``text`` and ``value`` (``None``: not a number, such as the word *Seite* above the column)."""
    split_glued(found)
    number_groups(found, found['numbers'])
    nums = found['numbers']
    for i, p in enumerate(nums):
        _read_number(p, page, hires, f, lang)
        if p['value'] is None and p.get('alone') and WORDS.search(p['text']):
            _ungroup(found, p)
            _read_number(p, page, hires, f, lang)
        if p['value'] is None and not re.search(r'[^\W\d_]{3}', p['text']):      # a figure alone is often misread as a letter
            t = _ocr(page, hires, f, p['bbox'], lang, '--psm 7 -c tessedit_char_whitelist=0123456789')
            p['text'], p['value'] = (t, as_number(t)) if t else (p['text'], None)
            p['guessed'] = True
        if i == 9 and not sure and not any(q['value'] is not None and not q.get('guessed') for q in nums[:10]):
            return False                                    # ten items and not one number: no need to read the rest
    good = [p for p in nums if p['value'] is not None and not p.get('guessed')]
    vals = [p['value'] for p in nums if p['value'] is not None]
    if not vals or not sure and (len(vals) < MIN_NUMBERS or len(good) < .4 * len(nums) or len(vals) < READ_OK * len(nums) \
            or _rising(vals) < RISE_OK * len(vals) and not led_to(found)):
        return False
    early = {id(p) for p in nums}
    _late_numbers(found, page, hires, f, lang)
    for p in number_groups(found, [p for p in found['numbers'] if id(p) not in early and p['value'] is not None]):
        old = {k: p.get(k) for k in ('text', 'value')}
        _read_number(p, page, hires, f, lang)
        if p['value'] is None and WORDS.search(p['text']):
            _ungroup(found, p)
            p.update(old)
        elif p['value'] is None:
            p['value'] = old['value']
    return True


def led_to(found):
    """Rows of dots lead up to most of the items: page numbers, also when they do not rise (an alphabetical list of places)."""
    return sum(_dotted(found['dots'], p, found['glyph_height']) for p in found['numbers']) >= LED_OK * len(found['numbers'])


def _falls(text):
    """Whether several numbers of one entry do not rise: one of them is misread."""
    nums = [int(n) for n in re.findall(r'\d+', text)]
    return nums != sorted(nums)


def _read_number(p, page, hires, f, lang):
    """``text`` and ``value`` of one item of the column."""
    p['text'] = _ocr(page, hires, f, p['bbox'], lang, '--psm 7')
    p['value'] = as_number(p['text'])
    if p['value'] is not None and _falls(p['text']):
        t = _ocr(page, hires, f, p['bbox'], lang, '--psm 7 -c tessedit_char_whitelist=0123456789,-')
        if as_number(t) is not None and not _falls(t):
            p['text'], p['value'] = t, as_number(t)


def number_groups(found, nums):
    """Several page numbers of one entry (``49, 50``; ``146 bis einschlie\u00dflich 152``) are one item: what stands between the
    row of dots and the number of the column.  Without dots before it nothing is added.  -> the items that grew"""
    gh, dots, pieces, grown = found['glyph_height'], found['dots'], found['pieces'], []
    for n in nums:
        group = [n]
        while True:
            x, base = group[-1]['bbox'][0], _base(group[-1]['glyphs'])
            near = [p for p in pieces if p['bbox'][2] <= x + 1 and p['bbox'][0] < x and x - p['bbox'][2] <= 3.2 * gh and abs(_base(p['glyphs'][-5:]) - base) <= .5 * gh]
            if not near:
                break
            p = max(near, key=lambda p: p['bbox'][2])
            between = (dots[:, 0] >= p['bbox'][2] - 1) & (dots[:, 2] <= x + 1) & (np.abs(dots[:, 3] - base) <= .5 * gh)
            if int(between.sum()) >= 2:
                break
            group.append(p)
        if len(group) > 1 and _dotted(dots, group[-1], gh):
            gone = {id(p) for p in group[1:]}
            pieces = [p for p in pieces if id(p) not in gone]
            n['alone'] = [dict(n)] + group[1:]
            n['glyphs'] = sorted((g for p in group for g in p['glyphs']), key=lambda g: g[0])
            n['bbox'] = _box(n['glyphs'])
            grown.append(n)
    found['pieces'] = pieces
    return grown


def _ungroup(found, p):
    """What stood before the number is the end of a title, no number: apart again."""
    first, *rest = p.pop('alone')
    found['pieces'] += rest
    p.update(glyphs=first['glyphs'], bbox=first['bbox'])


def _off_edge(p, found):
    a, b = found['edge']
    return abs(p['bbox'][2] - (a + b * p['y']))


def split_glued(found):
    """A number set so close to its title that both came out as one piece (``ALT-WETTE 140``): cut at the last word gap."""
    gh, keep = found['glyph_height'], []
    for p in found['pieces']:
        gl = p['glyphs']
        cut = None
        if len(gl) > 6 and _off_edge(p, found) <= EDGE_TOL:
            for k in range(1, 5):
                if gl[-k][0] - max(g[2] for g in gl[:-k]) >= .45 * gh:
                    cut = k
                    break
        if cut:
            head, num = _piece(gl[:-cut]), _piece(gl[-cut:])
            for q in (head, num):
                q['y'] = (q['bbox'][1] + q['bbox'][3]) / 2
            keep.append(head)
            found['numbers'].append(num)
        else:
            keep.append(p)
    found['pieces'] = keep
    found['numbers'].sort(key=lambda p: p['y'])


def _late_numbers(found, page, hires, f, lang):
    """Once the column is certain: numbers in it that were too faint or too uneven to help finding it, and the first half of a
    range (``56 57``, ``58-59``)."""
    gh, nums = found['glyph_height'], found['numbers']
    for p in nums:                                          # in the column and not a word: a number too faint to be read
        if p['value'] is None and not re.search(r'[^\W\d_]{2}', p['text']):
            p['value'] = 0
    x_num = min(p['bbox'][0] for p in nums if p['value'] is not None)
    rest = []
    for p in found['pieces']:
        w = p['bbox'][2] - p['bbox'][0]
        few = len(p['glyphs']) <= 5 and w <= 4 * gh and p['bbox'][0] >= x_num - gh
        several = w <= 12 * gh and _dotted(found['dots'], p, gh)             # ``102, 103`` in one piece, led to by dots
        if (few or several) and _off_edge(p, found) <= 2.5 * EDGE_TOL:
            _read_number(p, page, hires, f, lang)
            if p['value'] is not None or few and p['h'] >= .7 * gh and not re.search(r'[^\W\d_]{3}', p['text']):
                near = next((q for q in nums if abs(q['y'] - p['y']) < .6 * gh), None)
                if near is None:
                    p['value'] = p['value'] if p['value'] is not None else 0       # in the column, unreadable: still a number
                    nums.append(p)
                else:
                    near['bbox'] = _box([near['bbox'], p['bbox']])
                continue
        rest.append(p)
    keep = []
    for p in rest:
        few = len(p['glyphs']) <= 3 and p['h'] >= .7 * gh
        if few and p['bbox'][0] >= x_num - 5 * gh and _dotted(found['dots'], p, gh) and not any(abs(q['y'] - p['y']) < .6 * gh for q in nums):
            p['text'] = _ocr(page, hires, f, p['bbox'], lang, '--psm 7')         # set under the first half of a range
            p['value'] = as_number(p['text'])
            if p['value'] is not None:
                nums.append(p)
                continue
        n = next((q for q in nums if q['value'] is not None and len(p['glyphs']) <= 3 and abs(q['y'] - p['y']) < .5 * gh
                  and 0 <= q['bbox'][0] - p['bbox'][2] <= 2.5 * gh), None)
        text = _ocr(page, hires, f, p['bbox'], lang, '--psm 7') if n else ''
        if n and (as_number(text) is not None or few and _dotted(found['dots'], p, gh)):        # dots lead up to it: a number, however it reads
            n.update(bbox=_box([p['bbox'], n['bbox']]), text='%s-%s' % (text, n['text']), value=as_number(text) or n['value'])
            n['glyphs'] = p['glyphs'] + n['glyphs']
        else:
            keep.append(p)
    found['pieces'] = keep
    nums.sort(key=lambda p: p['y'])


# ---------------------------------------------------------------- the entries
def _base(glyphs):
    return float(np.median([g[3] for g in glyphs]))


def _tall(p, share=80):
    return float(np.percentile([g[3] - g[1] for g in p['glyphs']], share))


def _same_size(p, q):
    """By the tall letters; a line may have few of them, then the tallest tenth decides."""
    return any(.8 <= _tall(p, s) / _tall(q, s) <= 1.25 for s in (80, 90))


def _tab_stop(lines, gh, x0, x1):
    """The left edge of a second column of text (authors | titles) or ``None``: many pieces begin there, and the lines that have
    text on both sides leave a gap before it."""
    starts = [p['bbox'][0] for ln in lines for p in ln if p['bbox'][0] > x0 + .15 * (x1 - x0)]
    if len(starts) < 5:
        return None
    s = np.array(starts)
    x = max(starts, key=lambda v: (np.abs(s - v) <= 4).sum())
    if (np.abs(s - x) <= 4).sum() < 5:
        return None
    x = float(np.median(s[np.abs(s - x) <= 4]))
    clean = both = 0
    for ln in lines:
        gl = [g for p in ln for g in p['glyphs']]
        lft, rgt = [g for g in gl if g[2] <= x - 1], [g for g in gl if g[0] >= x - 4]
        if lft and rgt:
            both += 1
            clean += min(g[0] for g in rgt) - max(g[2] for g in lft) >= .3 * gh and abs(min(g[0] for g in rgt) - x) <= 4 \
                and len(lft) + len(rgt) >= len(gl)
    return x if clean >= max(3, .7 * both) else None


def _lines(pieces, gh):
    """Pieces that stand on one printed line, from left to right -> ``[[piece]]``."""
    lines = []
    for p in sorted(pieces, key=lambda p: p['bbox'][0]):
        b0 = _base(p['glyphs'][:5])
        best = None
        for ln in lines:
            q = ln[-1]
            d = abs(_base(q['glyphs'][-5:]) - b0)
            if p['bbox'][0] >= q['bbox'][2] - 2 and d <= .45 * gh and (best is None or d < best[0]):
                best = (d, ln)
        if best:
            best[1].append(p)
        else:
            lines.append([p])
    return lines


def _join(ps):
    return _piece(sorted((g for p in ps for g in p['glyphs']), key=lambda g: g[0]))


def _stretches(line, gh, stop, group=lambda b: None):
    """The pieces of a line as the reader sees them: word gaps and letter-spaced capitals joined, columns kept apart."""
    if stop is not None:
        cut = []
        for p in line:
            a, b = [g for g in p['glyphs'] if g[0] < stop - 4], [g for g in p['glyphs'] if g[0] >= stop - 4]
            cut += [_piece(a), _piece(b)] if a and b and min(g[0] for g in b) - max(g[2] for g in a) >= .3 * gh else [p]
        line = cut
    out = []
    for p in line:
        gap = p['bbox'][0] - out[-1][-1]['bbox'][2] if out else 0
        spaced = out and len(p['glyphs']) <= 2 and len(out[-1][-1]['glyphs']) <= 2
        at_stop = stop is not None and abs(p['bbox'][0] - stop) <= 4
        if out and not at_stop and group(p['bbox']) == group(out[-1][-1]['bbox']) and gap <= (4 if spaced else 2.5) * gh:
            out[-1].append(p)
        else:
            out.append([p])
    return [_join(ps) for ps in out]


def _follow_dots(num, dots, gh, xs=None):
    """From a number to the left along its row of dots -> (x, baseline, number of dots)."""
    x, base, n = num['bbox'][0], _base(num['glyphs']), 0
    while True:
        near = dots[(dots[:, 0] < x) & (dots[:, 2] >= x - 4 * gh) & (np.abs(dots[:, 3] - base) <= .4 * gh)]
        if not len(near):
            return x, base, n
        d = near[np.argmax(near[:, 0])]
        x, base, n = int(d[0]), .6 * base + .4 * float(d[3]), n + 1
        if xs is not None:
            xs.append(x)


def _dittos(firsts, dots, gh):
    """Ditto marks (``\u201e`` for the word above) before the first piece of a line: ``{index: (box, its glyphs in the piece)}``.  A mark is one or two specks;
    what tells it from dirt is that at least three lines have one, all at the same distance from their first word."""
    found = []
    for i, p in enumerate(firsts):
        x1, y1, _, y2 = p['bbox']
        near = dots[(dots[:, 3] - dots[:, 1] >= .2 * gh) & (dots[:, 2] <= x1 - .4 * gh) & (dots[:, 0] >= x1 - 4 * gh) & (dots[:, 1] >= y1 - 2) & (dots[:, 3] <= y2 + .4 * gh)]
        sets = []
        for d in sorted(map(tuple, near.tolist())):
            b = next((b for b in sets if d[0] - b[2] <= .25 * gh and min(d[3], b[3]) - max(d[1], b[1]) >= -1), None)
            if b:
                b[:] = _box([b, d])
            else:
                sets.append(list(d))
        for k in (1, 2):                                   # large enough to be taken for the first letters of the piece
            gl = p['glyphs']
            if len(gl) > k + 2 and gl[k][0] - max(g[2] for g in gl[:k]) >= .4 * gh and max(g[3] - g[1] for g in gl[:k]) <= .65 * gh:
                found.append((i, gl[k][0] - gl[0][0], _box(gl[:k]), k))
                break
        found += [(i, x1 - b[0], b, 0) for b in sets if .4 * gh <= b[2] - b[0] <= gh and .3 * gh <= b[3] - b[1] <= .8 * gh]
    best = max(([f for f in found if abs(f[1] - g[1]) <= .3 * gh] for g in found), key=lambda c: len({f[0] for f in c}), default=[])
    return {i: ([int(v) for v in b], k) for i, _, b, k in best} if len({f[0] for f in best}) >= 3 else {}


def _middle_in(b, box):
    return box[0] <= (b[0] + b[2]) / 2 <= box[2] and box[1] <= (b[1] + b[3]) / 2 <= box[3]


def _ink_rows(gray, box):
    """The printed rows inside a box -> their boxes (for an area whose print the analysis did not take for text)."""
    x1, y1, x2, y2 = (int(v) for v in box)
    ink = gray[y1:y2, x1:x2] < .75 * np.percentile(gray, 80)
    on = ink.sum(axis=1) >= 2
    edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
    out = []
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a >= 5:
            xs = np.flatnonzero(ink[a:b].any(axis=0))
            out.append([int(x1 + xs[0]), int(y1 + a), int(x1 + xs[-1] + 1), int(y1 + b)])
    return out


def entries(found, groups=(), gray=None):
    """The page's text as entries in reading order: ``[{'kind': 'entry'|'heading', 'lines': [bbox], 'number': None or {'bbox',
    'text', 'value'}, 'leader': None or bbox, 'centred': bool}]``.

    A line without a number runs on into the next one when both have the same size and the next begins at the same left edge or
    further in; the entry ends with the line that has the number.  A line that begins further left starts something new.

    ``groups``: areas marked by hand (``areas.py``); what lies in one is one entry, whatever its lines look like, and nothing else joins it."""
    group = lambda b: next((i for i, a in enumerate(groups) if _middle_in(b, a['box'])), None)
    gh, dots = found['glyph_height'], found['dots']
    nums = [p for p in found['numbers'] if p['value'] is not None]
    rest = list(found['pieces']) + [p for p in found['numbers'] if p['value'] is None]
    lines = _lines(rest, gh)
    x0 = min(p['bbox'][0] for ln in lines for p in ln)
    xn = float(np.median([p['bbox'][0] for p in nums]))
    stop = _tab_stop(lines, gh, x0, xn)
    rows = [_stretches(ln, gh, stop, group) for ln in lines]
    rows = [row for row in rows if any(group(p['bbox']) is not None for p in row) or sum(len(p['glyphs']) for p in row) >= 3 or max(p['h'] for p in row) >= 1.35 * gh]    # specks
    if stop is not None:                                   # a name in the first column belongs to the title beside it
        for row in rows:
            if len(row) > 1 and row[0]['bbox'][0] < stop - 8 and any(abs(p['bbox'][0] - stop) <= 8 for p in row[1:]):
                row[0]['beside'] = True
    pairs, gaps = [], []
    for i, n in enumerate(nums):
        xs = []
        _x, base, k = _follow_dots(n, dots, gh, xs)
        gaps += [a - b for a, b in zip(xs, xs[1:])]
        for j, row in enumerate(rows):
            ends = [p for p in row if p['bbox'][2] <= n['bbox'][0] + 2 and (len(p['glyphs']) > 3 or p is row[0])]
            if ends:
                d = abs(_base(ends[-1]['glyphs'][-5:]) - base)
                if d <= .9 * gh:
                    pairs.append((d, i, j, k, ends[-1]))
    done_n, done_r = set(), set()
    for d, i, j, k, p in sorted(pairs, key=lambda t: t[:3]):         # the closest number and line first, each only once
        if i in done_n or j in done_r:
            continue
        done_n.add(i); done_r.add(j)
        n = nums[i]
        p['number'] = {'bbox': n['bbox'], 'text': n['text'], 'value': n['value']}
        if k >= 3:
            p['leader'] = [p['bbox'][2] + 2, int(min(p['bbox'][3], n['bbox'][3]) - .6 * gh), n['bbox'][0] - 2,
                           int(max(_base(p['glyphs'][-5:]), n['bbox'][3])) + 2]
            rows[j] = [q for q in rows[j] if q['bbox'][0] <= p['bbox'][0]]                       # dirt among the dots
    marks = _dittos([row[0] for row in rows], dots, gh)
    for i, row in enumerate(rows):                         # a mark before the line is too small for a glyph
        p = row[0]
        if i in marks:
            p['ditto'], k = marks[i]
            if k:
                p.update(_piece(p['glyphs'][k:]))
            continue
        x1, y1, _, y2 = p['bbox']
        near = dots[(dots[:, 2] < x1) & (dots[:, 0] > x1 - 4 * gh) & (dots[:, 1] >= y1 - 2) & (dots[:, 3] <= y2 + 4)
                    & (dots[:, 3] - dots[:, 1] >= 4)]
        if len(near) >= 2:
            p['bbox'] = _box([p['bbox']] + [tuple(d) for d in near])
    parts = [p for row in rows for p in row if len(p['glyphs']) >= 2 or p.get('number')]
    for p in parts:                                        # the full stop after the last word is no glyph either
        if not p.get('number'):
            x2, base = p['bbox'][2], _base(p['glyphs'][-5:])
            end = [tuple(d) for d in dots if x2 - 1 <= d[0] <= x2 + .7 * gh and abs(d[3] - base) <= .3 * gh]
            p['bbox'] = _box([p['bbox']] + end[:1])
    parts.sort(key=lambda p: (_base(p['glyphs'][:5]), p['bbox'][0]))
    tops = sorted(_base(row[0]['glyphs'][:5]) for row in rows if len(row[0]['glyphs']) >= 4)
    steps = [b - a for a, b in zip(tops, tops[1:]) if b - a >= .8 * gh]
    reach = max(2.6 * gh, 1.25 * float(np.median(steps))) if steps else 2.6 * gh
    mid, right = (x0 + max(n['bbox'][2] for n in nums)) / 2, max(n['bbox'][2] for n in nums)
    span = right - x0
    wide = lambda p: p['bbox'][2] - p['bbox'][0] >= .5 * span

    def between(q, p):
        """A line of something else stands between the two, above ``p``."""
        return any(.8 * gh <= _base(r['glyphs'][:5]) - _base(q['glyphs'][:5]) <= _base(p['glyphs'][:5]) - _base(q['glyphs'][:5]) - .8 * gh
                   and min(r['bbox'][2], p['bbox'][2]) > max(r['bbox'][0], p['bbox'][0]) for e in out[-3:] for r in e['parts'] if r is not q)

    def centred(p):
        x1, _, x2, _ = p['bbox']
        return abs((x1 + x2) / 2 - mid) <= 1.5 * gh and x2 - x1 <= .72 * span and (stop is None or abs(x1 - stop) > 8)

    out = []
    for p in parts:
        b, h = p['bbox'], p['h']
        own = group(b)
        joined = next((e for e in out if e['group'] == own), None) if own is not None else None
        for e in reversed(out[-3:]) if own is None else ():
            q = e['parts'][-1]
            if e['group'] is not None or q.get('number') or q.get('beside') or p.get('beside') or not _same_size(p, q) or between(q, p):
                continue
            step, dx = _base(p['glyphs'][:5]) - _base(q['glyphs'][:5]), b[0] - q['bbox'][0]
            left = min(r['bbox'][0] for r in e['parts'][:2])
            hanging = -5 <= b[0] - left <= 4 * gh and dx >= -5 and (stop is None or abs(dx) <= 8)
            first_indent = len(e['parts']) == 1 and -5 * gh <= dx < -5 and not p.get('number') and (
                q['bbox'][2] >= right - 6 * gh or wide(p) and wide(q) and abs(b[2] - q['bbox'][2]) <= 1.5 * gh)     # justified
            both_centred = h >= 1.35 * gh and abs((b[0] + b[2]) / 2 - (q['bbox'][0] + q['bbox'][2]) / 2) <= 1.5 * gh \
                and abs((b[0] + b[2]) / 2 - mid) <= 4 * gh
            if .8 * gh <= step <= max(reach, 1.6 * h) and (hanging or first_indent or both_centred):
                joined = e
                break
        if joined:
            joined['parts'].append(p)
            joined['para'] = joined.get('para') or own is None and first_indent and not hanging
        else:
            out.append({'parts': [p], 'group': own})
    # large type: by the tall letters (the median letter of a short word can be a tall one)
    tall = float(np.median([_tall(p) for p in parts])) if parts else gh
    res = []
    for e in out:
        ps = e['parts']
        box = _box([p['bbox'] for p in ps])
        mid_set = len(ps) <= 3 and not e.get('para') and all(centred(p) for p in ps) and box[0] - x0 > 2 * gh
        role = groups[e['group']].get('role') if e['group'] is not None else None
        last = ps[-1] if e['group'] is None else next((p for p in reversed(ps) if p.get('number')), ps[-1])
        num = last.get('number')
        big = max(_tall(p) for p in ps) >= 1.35 * tall
        res.append({'kind': role or ('heading' if big or (num is None and mid_set) else 'entry'), 'lines': [p['bbox'] for p in ps], 'number': num,
                    'leader': last.get('leader'), 'centred': bool(mid_set and (num is None or big)),
                    'right': bool(num is None and not mid_set and box[0] - x0 > .5 * span and right - box[2] <= gh),
                    **({'marked': True} if e['group'] is not None else {}), **({'ditto': ps[0]['ditto']} if ps[0].get('ditto') else {})})
    for i, a in enumerate(groups):                         # marked, but nothing in it was taken for text: its printed rows
        ink = _ink_rows(gray, a['box']) if gray is not None and not any(e['group'] == i for e in out) else []
        ink = [b for b in ink if not any(_middle_in(b, n['bbox']) for n in nums)]
        if ink:
            y = (ink[-1][1] + ink[-1][3]) / 2
            n = next((n for k, n in enumerate(nums) if k not in done_n and abs(n['y'] - y) <= .8 * gh), None)
            res.append({'kind': a.get('role') or 'entry', 'lines': ink, 'number': n and {k: n[k] for k in ('bbox', 'text', 'value')},
                        'leader': None, 'centred': False, 'right': False, 'marked': True})
    found['dot_pitch'] = float(np.median(gaps)) if gaps else None
    return res


# ---------------------------------------------------------------- for the pipeline
def detect(page, side, margins, lang='deu', full=None, f=1.0, sure=False, groups=()):
    """Stage 1's question: is this page a table of contents?  -> ``None`` or ``{'entries', 'numbers', 'dot_pitch',
    'glyph_height'}`` (``numbers``: the box of every page number, also of one that no entry was found for).

    ``full``: a function that gives the full-resolution page; it is called only for a page with a column of numbers.
    ``sure``: a human says it is one; ``groups``: the entries marked by hand."""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    found = find(gray, margins, side, sure, groups)
    if found is None:
        return None
    if not read_numbers(found, page, full() if full else None, f, lang, sure):
        return None
    ents = entries(found, groups, gray)
    if sum(e['number'] is not None for e in ents) < (1 if sure else MIN_NUMBERS):
        return None
    return result(found, ents)


def result(found, ents):
    """What ``find``, ``read_numbers`` and ``entries`` found, as it is stored.  A group of numbers with words in it is text to
    be translated: an entry of its own at the right edge, not a number that is kept as printed."""
    ints = lambda b: [int(v) for v in b]
    words = [n for n in found['numbers'] if n['value'] is not None and WORDS.search(n['text'])]
    for e in ents:
        e['lines'] = [ints(b) for b in e['lines']]
        e['leader'] = ints(e['leader']) if e['leader'] else None
        if e['number']:
            e['number'] = dict(e['number'], bbox=ints(e['number']['bbox']))
    ents = ents + [{'kind': 'entry', 'lines': [ints(n['bbox'])], 'number': None, 'leader': None, 'centred': False, 'right': True} for n in words]
    return {'entries': ents, 'numbers': [ints(n['bbox']) for n in found['numbers'] if n['value'] is not None and n not in words],
            'dot_pitch': found['dot_pitch'], 'glyph_height': round(found['glyph_height'], 1)}


def share_with_pictures(cont, images):
    """Text or picture?  A "picture" that holds numbered entries (or their rows of dots) is the contents itself and is dropped; an "entry"
    without a number inside any other picture is part of the picture (an ornament).  -> the pictures to keep."""
    def inside(b, im):
        return im[0] <= (b[0] + b[2]) / 2 <= im[2] and im[1] <= (b[1] + b[3]) / 2 <= im[3]
    keep = [im for im in images if not any((e['number'] or e.get('marked')) and any(inside(b, im['bbox']) for b in e['lines'] + ([e['number']['bbox']] if e['number'] else []) + ([e['leader']] if e['leader'] else []))
                                           for e in cont['entries'])]
    cont['entries'] = [e for e in cont['entries'] if e['number'] or e.get('marked') or not any(inside(_box(e['lines']), im['bbox']) for im in keep)]
    return keep


READERS = 4                     # lines read at the same time
LONE_DOTS = re.compile(r'(?:\s+[^\w\s]{1,3}|[.\u00b7\u2022]{2,}|\s+[.,\u00b7 ]+)+$')


def clean_line(text, leader):
    """OCR text of an entry's line: letter-spacing closed (``I N H A L T``), the first dots of the leader removed."""
    t = ' '.join(text.split())
    if leader:
        t = LONE_DOTS.sub('', t)
    w = t.split(' ')
    if len(w) >= 4 and all(len(x) == 1 and x.isalpha() for x in w):
        t = ''.join(w)
    return t


def tighten(gray, limit=.45):
    """A letter-spaced line of capitals (``I N H A L T``) with the gaps closed, so that it is read as a word; ``None`` when the
    line is not letter-spaced.  ``gray``: the line's crop."""
    ink = gray < .7 * np.percentile(gray, 80)
    rows, cols = np.nonzero(ink.sum(axis=1) > 1)[0], ink.any(axis=0)
    if not len(rows) or not cols.any():
        return None
    limit = max(2, int(round(limit * (rows[-1] - rows[0] + 1))))
    edges = np.flatnonzero(np.diff(np.concatenate([[0], cols.astype(int), [0]])))
    runs = list(zip(edges[::2], edges[1::2]))
    wide = [b[0] - a[1] > limit for a, b in zip(runs, runs[1:])]
    if len(runs) < 4 or sum(wide) < .8 * len(wide):
        return None
    keep = []
    for (a1, a2), (b1, _b2) in zip(runs, runs[1:]):
        keep += list(range(a1, a2)) + list(range(a2, min(b1, a2 + limit // 2)))
    return gray[:, keep + list(range(*runs[-1]))]


def read_spaced(page, hires, f, box, lang):
    """(text, confidence) of a letter-spaced line, or ``None`` when it is not one (``tighten``)."""
    src, k = (hires, f) if hires is not None and f > 1 else (page, 1.0)
    x1, y1, x2, y2 = [int(round(v * k)) for v in (box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2)]
    line = tighten(cv2.cvtColor(src[max(0, y1):y2, max(0, x1):x2], cv2.COLOR_RGB2GRAY))
    if line is None:
        return None
    line = cv2.copyMakeBorder(line, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=int(np.percentile(line, 80)))
    k = 60 / max(1, y2 - y1)
    line = cv2.resize(line, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    d = typeface.image_data(line, lang, '--psm 7')
    got = [(typeface.clean(t.strip(), lang), float(c)) for t, c in zip(d['text'], d['conf']) if t.strip()]
    text = ''.join(t for t, _ in got)
    return (text, round(float(np.mean([c for _, c in got])), 1)) if len(text) >= 4 and text.isalpha() else None


def read_entries(cont, ocr, spaced=lambda b: None):
    """Stage 2's regions of a contents page.  ``ocr(bbox, psm)`` -> the line objects read in that box (``stage2.ocr_lines``);
    ``spaced(bbox)``: ``read_spaced``."""
    def read(b):
        mid = (b[1] + b[3]) / 2
        room = [b[0] - 6, b[1] - 3, b[2] + 6, b[3] + 3]                # some lines cut closely give nothing at all
        return next((g for g in ([g for g in ocr(box, psm) if g['bbox'][1] < mid < g['bbox'][3]]
                                 for box, psm in ((b, 7), (b, 6), (room, 7), (room, 6))) if g), [])
    regs, sizes = [], []
    with ThreadPoolExecutor(READERS) as pool:                          # every line is a run of Tesseract of its own
        texts = iter(list(pool.map(read, [b for e in cont['entries'] for b in e['lines']])))
    for e in cont['entries']:
        lines = []
        for i, b in enumerate(e['lines']):
            got = next(texts)
            tall = b[3] - b[1]
            words = sorted((w for g in got for w in g['words']), key=lambda w: w['bbox'][0])
            text = clean_line(' '.join(w['text'] for w in words), e['leader'] is not None and i == len(e['lines']) - 1)
            closed = spaced(b) if text and max(map(len, text.split())) <= 4 else None
            text = closed[0] if closed else text
            if not text and not e['number']:
                continue                                              # nothing legible, and no entry: dirt
            k = len(text.split(' '))
            if len(words) > k and ' ' not in text:                    # letter-spaced: one word
                words = [{'text': text, 'bbox': [int(v) for v in _box([w['bbox'] for w in words])],
                          'conf': closed[1] if closed else round(float(np.mean([w['conf'] for w in words])), 1)}]
            words = words[:k] if text else []
            if i == 0 and text and e.get('ditto'):
                text = '\u201e ' + text
                words = [{'text': '\u201e', 'bbox': list(e['ditto']), 'conf': words[0]['conf']}] + words
                b = [int(v) for v in _box([e['ditto'], b])]
            letters = [c for c in text if c.isalpha()]
            lines.append({'bbox': list(b), 'text': text, 'glyph_height': round(min(max(float(np.median([g['glyph_height'] for g in got] or [.8 * tall])), .8 * tall), 1.15 * tall), 1),
                          'confidence': round(float(np.mean([w['conf'] for w in words] or [0])), 1),
                          'uppercase_ratio': round(sum(c.isupper() for c in letters) / max(1, len(letters)), 2),
                          'word_count': len(words), 'words': words, 'type': 'contents_line', 'style': 'unknown',
                          'classification_reason': 'entry of a table of contents', 'classification_confidence': .9,
                          'paragraph_break': i == 0})
        if not lines:
            continue
        sizes += [ln['glyph_height'] for ln in lines]
        box = [int(v) for v in _box([ln['bbox'] for ln in lines])]
        r = {'type': 'heading' if e['kind'] == 'heading' else 'contents_entry', 'bbox': box,
             'text': '\n'.join(ln['text'] for ln in lines), 'line_count': len(lines), 'lines': lines,
             'anchor': 'center' if e['centred'] else 'right' if e['right'] else 'left'}
        if 'column' in e:
            r['column'] = e['column']
        if e['number']:
            r['page_ref'] = e['number']
        if e['leader']:
            r['leader'] = {'bbox': e['leader'], 'pitch': cont.get('dot_pitch')}
        regs.append(r)
    body = float(np.median(sizes)) if sizes else 0.0
    for r in regs:
        for ln in r['lines']:
            ln['relative_size'] = round(ln['glyph_height'] / max(body, 1), 2)
        r['median_relative_size'] = round(float(np.median([ln['relative_size'] for ln in r['lines']])), 2)
    return regs, body
