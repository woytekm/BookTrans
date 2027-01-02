#!/usr/bin/env python3
"""Pages with a layout of their own: tables of contents and lists, whose form matters more than the flow of their text.

``detect`` gives such a page a class and hands it to one path that reads it part by part (``contents.py``: entries, rows of
dots, page numbers); every other page goes the way of running text.

======================  ======================================================================
``contents-1``          a table of contents in one column: titles, usually dots, a column of page numbers
``contents-2``          the same in two columns side by side, each with its own numbers
======================  ======================================================================

Two columns are found by the empty strip between them; then each side has to prove itself, as a page of one column does.
What crosses the strip (the title of the page) and what is too large to be type (a library's stamp) belongs to neither.
``leftovers``: nothing on such a page is dropped in silence; print that no part accounts for is read again or reported.
All coordinates are working pixels of the deskewed page.
"""
import re
from pathlib import Path

import cv2
import numpy as np

import contents

GUTTER = (.3, .7)               # where the strip between two columns can be, as shares of the width of the print
GUTTER_WIDE = 1.2               # x the glyph height: the least width of the strip
CROSSING = .08                  # share of the rows that may cross it, or two (the title)
MANY = 20
LETTERS = ((.9, .3), (.75, .8))       # a "picture" with ``MANY`` pieces as small as letters, this share of bare paper and this share of its ink in
                                # them may be print that was taken for a drawing (a grey scan has less bare paper, but then all is letters)
LED_SHARE = .2                  # of the lines of a short page end in a number, when rows of dots lead up to the numbers (entries of several lines)
SLANTED = .025                  # slope of the lines (1.4 degrees) of a page that is not straight
LITTLE = 100                    # px: narrower than this, bare paper alone decides
SHORT = 10                      # a page with more numbers than this would be known without the one beside it
PIECES = 20                     # a page of running text has fewer pieces of text than this
SURE = 60                       # a word read this surely is text (Tesseract's confidence)
STAMP = 4.0                     # x the glyph height, both ways: one piece of ink as large as this is no letter


def _ink(gray, margins):
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    h, w = gray.shape
    ml, mt, mr, mb = margins
    bw[:mt] = 0; bw[h - mb:] = 0; bw[:, :ml] = 0; bw[:, w - mr:] = 0
    return bw


def stamps(gray, margins, gh):
    """Boxes of drawn things that stand over the print or beside it: one connected piece many times as high and as wide as a
    letter, and mostly paper inside (a ring, not a dark edge of the page)."""
    n, _, st, _ = cv2.connectedComponentsWithStats(_ink(gray, margins), 8)
    out = []
    for x, y, w, h, area in st[1:]:
        if min(w, h) >= STAMP * gh and max(w, h) <= 20 * gh and max(w, h) <= 2.5 * min(w, h) and area < .5 * w * h:
            out.append([int(x), int(y), int(x + w), int(y + h)])
    inside = lambda a, b: a is not b and b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3]
    return [a for a in out if not any(inside(a, b) for b in out)]


def gutters(pieces, gh):
    """The empty strips that may part two columns, the widest first -> ``[(x1, x2)]``."""
    if len(pieces) < 8:
        return []
    b = np.array([p['bbox'] for p in pieces])
    left, right = int(b[:, 0].min()), int(b[:, 2].max())
    cover = np.zeros(right + 2, int)
    for x1, _, x2, _ in b:
        cover[x1:x2 + 1] += 1
    rows = len({int(round(y / gh)) for y in (b[:, 1] + b[:, 3]) / 2})
    a, z = (int(left + s * (right - left)) for s in GUTTER)
    free = np.concatenate([[0], (cover[a:z] <= max(2, CROSSING * rows)).astype(int), [0]])
    edges = np.flatnonzero(np.diff(free))
    runs = [(a + int(s), a + int(e)) for s, e in zip(edges[::2], edges[1::2]) if e - s >= GUTTER_WIDE * gh]
    return sorted(runs, key=lambda r: r[0] - r[1])


def _blank(gray, boxes, pad=2):
    """A copy with paper over the boxes."""
    out, paper = gray.copy(), int(np.percentile(gray, 70))
    for x1, y1, x2, y2 in boxes:
        out[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad] = paper
    return out


def may_be_print(gray, box):
    """Whether what was taken for a picture may be part of a list: rows of letters on bare paper.  A drawing hangs together."""
    x1, y1, x2, y2 = (max(0, int(v)) for v in box)
    crop = gray[y1:y2, x1:x2]
    if min(crop.shape) < 20:
        return False
    bare = float((crop > .8 * np.percentile(gray, 80)).mean())
    if min(crop.shape) < LITTLE and bare >= LETTERS[0][0]:                            # too little to tell: a number with its dots, perhaps
        return True
    st = cv2.connectedComponentsWithStats(_ink(crop, (0, 0, 0, 0)), 8)[2][1:]
    small = (st[:, 3] >= 6) & (st[:, 3] <= 45) & (st[:, 2] <= 60)
    share = float(st[small, 4].sum()) / max(1.0, float(st[:, 4].sum()))
    return int(small.sum()) >= MANY and any(bare >= b and share >= s for b, s in LETTERS)


def without_pictures(page, pictures):
    """The page with paper over its pictures, so that no stroke of a drawing is taken for a letter or a number."""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    drawn = [b for b in pictures if not may_be_print(gray, b)]
    if not drawn:
        return page
    out, paper = page.copy(), np.percentile(page.reshape(-1, 3)[::17], 70, axis=0).astype(page.dtype)
    for x1, y1, x2, y2 in drawn:
        out[max(0, int(y1)):int(y2), max(0, int(x1)):int(x2)] = paper
    return out


def _print(gray, margins):
    """(pieces of type, glyph height) of a page, without its rows of dots."""
    glyphs, _ = contents._components(gray, margins)
    if not 40 <= len(glyphs) <= 9000:
        return [], 0.0
    pieces = [contents._piece(c) for c in contents._pieces(glyphs)]
    body = [p for p in pieces if len(p['glyphs']) >= 5 and p['h'] >= 7]
    if len(body) < 10:
        return [], 0.0
    gh = float(np.median([p['h'] for p in body]))
    return [p for p in pieces if p['h'] >= .5 * gh], gh


def _two_columns(page, side, margins, lang, full, f, groups):
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    if side == 'P':
        margins = (min(margins[0], contents.PAGE_MARGIN), margins[1], min(margins[2], contents.PAGE_MARGIN), margins[3])
    pieces, gh = _print(gray, margins)
    h, w = gray.shape
    for x1, x2 in gutters(pieces, gh)[:3]:
        drawn = stamps(gray, margins, gh)
        across = [p['bbox'] for p in pieces if p['bbox'][0] < x1 - gh and p['bbox'][2] > x2 + gh]
        sides = []
        for a, b in ((margins[0], x1), (x2, w - margins[2])):
            # the width of the strip stays with both: the widest number or title may reach into it
            strip = (a, margins[1], w - b, margins[3])
            own = [g for g in groups if a <= (g['box'][0] + g['box'][2]) / 2 <= b]
            found = contents.find(_blank(gray, across), strip, 'L', groups=own)
            if found is None:
                break
            sides.append((found, own))
        if len(sides) < 2:
            continue
        # side by side, not one below the other
        spans = [(min(p['y'] for p in s['numbers']), max(p['y'] for p in s['numbers'])) for s, _ in sides]
        if min(spans[0][1], spans[1][1]) - max(spans[0][0], spans[1][0]) < .5 * min(b - a for a, b in spans):
            continue
        big = full() if full else None
        if not all(contents.read_numbers(s, page, big, f, lang) for s, _ in sides):
            continue
        return _put_together(gray, sides, across, drawn, gh)
    return None


def _put_together(gray, sides, across, drawn, gh):
    """The two columns and what belongs to neither as one result, like ``contents.detect``."""
    out = {'entries': [], 'numbers': [], 'columns': [], 'class': 'contents-2', 'glyph_height': round(gh, 1), 'stamps': drawn}
    pitches = []
    for i, (found, own) in enumerate(sides):
        in_stamp = lambda p: any(contents._middle_in(p['bbox'], s) for s in drawn)
        found['pieces'] = [p for p in found['pieces'] if not in_stamp(p)]
        one = contents.result(found, contents.entries(found, own, gray))
        for e in one['entries']:
            e['column'] = i
        lines = [b for e in one['entries'] if e['number'] for b in e['lines']]
        right = max(n[2] for n in one['numbers'])
        out['columns'].append([min(b[0] for b in lines), min(n[0] for n in one['numbers']), right])
        out['entries'] += one['entries']
        out['numbers'] += one['numbers']
        if one['dot_pitch']:
            pitches.append(one['dot_pitch'])
    for row in _rows(across, gh):                           # the title of the page
        out['entries'].append({'kind': 'heading', 'lines': [row], 'number': None, 'leader': None, 'centred': True, 'right': False})
    out['entries'].sort(key=lambda e: (e.get('column', -1), e['lines'][0][1]))
    out['dot_pitch'] = float(np.median(pitches)) if pitches else None
    return out


def _rows(boxes, gh):
    rows = []
    for b in sorted(boxes, key=lambda b: b[1]):
        r = next((r for r in rows if min(r[3], b[3]) - max(r[1], b[1]) > .5 * min(r[3] - r[1], b[3] - b[1])), None)
        if r:
            r[:] = [min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3])]
        else:
            rows.append(list(b))
    return [[int(v) for v in r] for r in rows]


def detect(page, side, margins, lang='deu', full=None, f=1.0, sure=False, groups=(), pictures=()):
    """-> what ``contents.detect`` gives, with ``class``, and for two columns ``columns`` (``[[left edge, left edge of the
    numbers, right edge]]``) and ``stamps``; or ``None`` for an ordinary page.  ``sure``: a human says it is a contents page.
    ``pictures``: boxes of its pictures, left out of the search."""
    page = without_pictures(page, pictures)
    got = _two_columns(page, side, margins, lang, full, f, groups)
    if got and sum(e['number'] is not None for e in got['entries']) >= 2 * contents.MIN_NUMBERS:
        return got
    got = contents.detect(page, side, margins, lang, full, f, sure, groups)
    return got and dict(got, **{'class': 'contents-1'})


# ---------------------------------------------------------------- nothing is left out
def parts(cont):
    """The boxes of everything the analysis has given a place."""
    return [b for e in cont['entries'] for b in e['lines'] + [x for x in (e['leader'], e.get('ditto'), e['number'] and e['number']['bbox']) if x]] \
        + [list(n) for n in cont['numbers']]


def leftovers(page, cont, margins, pictures=()):
    """Print that belongs to no part of a page: ``[bbox]``, from the top down.  Specks and single dots are not print."""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    gh = cont['glyph_height']
    glyphs, _ = contents._components(gray, margins)
    taken = np.zeros(gray.shape, bool)
    for x1, y1, x2, y2 in parts(cont) + [list(p) for p in pictures]:
        taken[max(0, y1 - 3):y2 + 4, max(0, x1 - 4):x2 + 5] = True
    free = [g for g in glyphs.tolist() if g[3] - g[1] >= .5 * gh and not taken[(g[1] + g[3]) // 2, (g[0] + g[2]) // 2]]
    if not free:
        return []
    found = [contents._piece(c) for c in contents._pieces(np.array(free))]
    wide = lambda b: .25 * gh <= b[2] - b[0] and b[3] - b[1] <= 2.5 * gh                # (the edge of the sheet is a row of thin strokes)
    return sorted(([int(v) for v in p['bbox']] for p in found if (len(p['glyphs']) >= 2 or p['h'] >= .8 * gh) and wide(p['bbox'])), key=lambda b: (b[1], b[0]))


def read_left(boxes, ocr, glyph_height):
    """What the left-over pieces say: ``ocr(bbox, psm)`` as for ``contents.read_entries``.  -> (entries' lines that were read,
    boxes that look like text and could not be read).  A figure alone is the page number: kept as a picture (``docmodel``)."""
    found, unread = [], []
    for row in _rows(boxes, glyph_height):
        lines = ocr(row, 7)
        text = ' '.join(l['text'] for l in lines)
        sure = [w for l in lines for w in l['words'] if w['conf'] >= SURE and contents.WORDS.search(w['text'])]
        if sure:
            found.append((row, lines))
        elif not any(c.isdigit() for c in text) and row[2] - row[0] >= 3 * glyph_height:
            unread.append(row)
    return found, unread


# ---------------------------------------------------------------- pages that follow each other
def like_neighbour(page, side, margins, lang='deu', full=None, f=1.0, pictures=()):
    """Whether a page that stands beside a page of this kind is one itself, though it has too little on it to be known alone
    (the last entries of a table of contents)."""
    page = without_pictures(page, pictures)
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY)
    found = contents.find(gray, margins, side, True)
    if found is None or len(found['numbers']) > SHORT:       # (in a drawing many strokes look like figures, and reading them takes long)
        return False
    gh = found['glyph_height']
    slopes = [np.polyfit([g[0] for g in p['glyphs']], [g[3] for g in p['glyphs']], 1)[0] for p in found['pieces'] if len(p['glyphs']) >= 10]
    if slopes and abs(float(np.median(slopes))) > SLANTED:  # not straightened: its rows run into each other, as running text it reads better
        return False
    words = [p for p in found['pieces'] if len(p['glyphs']) >= 4 and p['h'] >= .5 * gh]
    rows = []                                             # all lines of the page: one of running text with a few numbers at its edge is no list
    for p in sorted(words, key=lambda p: p['y']):
        if not rows or p['y'] - rows[-1] > .8 * gh:
            rows.append(p['y'])
    named = lambda n: any(w['bbox'][2] <= n['bbox'][0] and abs(w['y'] - n['y']) <= gh for w in words)
    share = LED_SHARE if contents.led_to(found) else contents.MIN_SHARE
    enough = lambda some, part=1.0: len(some) >= part * max(2, share * len(rows))
    if not enough([p for p in found['numbers'] if named(p)], .5) or \
            not contents.read_numbers(found, page, full() if full else None, f, lang, True):       # (half: reading finds more)
        return False
    good = [p for p in found['numbers'] if p['value'] and not p.get('guessed') and named(p)]
    vals = [p['value'] for p in good]
    return enough(good) and len(good) >= contents.READ_OK * len(found['numbers']) \
        and (contents.led_to(found) or vals == sorted(vals) and len(vals) >= 3)


def runs(pages):
    """The blocks of neighbouring pages of this kind: ``[[page index, ...]]``."""
    out = []
    for pi, page in enumerate(pages):
        if page.get('type') != 'contents':
            continue
        if out and out[-1][-1] == pi - 1:
            out[-1].append(pi)
        else:
            out.append([pi])
    return out


TITLE = re.compile(r'^\W*(?:Inhalt\w*|\w*[Vv]erzeichnis|\w*[Rr]egister)\W*$')


def suspects(doc):
    """The scans of a finished book with a page that looks like a list, but was read as running text: a title that says so, or
    many lines that end in a number, and far more pieces of text than paragraphs make."""
    out = set()
    for page in doc['pages']:
        text = [b for b in page['blocks'] if b.get('kind') == 'text']
        if page.get('type') or len(text) < PIECES:
            continue
        lines = [ln.get('text') or '' for b in text for ln in b.get('lines') or []]
        ends = sum(bool(re.search(r'[^\W\d_].*\s\d{1,3}\W*$', t)) for t in lines)
        if any(TITLE.match(t) for t in lines) or ends >= .3 * len(lines):
            out.add(Path(str(page.get('source_tiff') or '')).stem)
    return out - {''}
