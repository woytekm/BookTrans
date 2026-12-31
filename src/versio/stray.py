"""Text that stands alone on a page and was missed: the program looks for ink that looks like text and that no line accounts for.

A title of one word, a name beside a picture or a short line under it is easily lost: its box was too small for stage 1, or the
reading of the box gave nothing.  So when a page has been read, what is left over is looked at (``left_over``): marks of the size of
letters, side by side on a line, outside the pictures and the lines that were read.  Each such place is read alone, in several
ways, and the best reading counts when it has a readable word (``readable.py``) or is sure enough.  A line that was read with
little confidence counts as left over, too, and is replaced by a better reading.  A word that belongs to a line is put
into it (``put``).  What cannot be read is reported by its place, not dropped in silence.  A number that stands alone is left to
``marks.py`` (page numbers).  Coordinates are working-scale page pixels.
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

import readable as RD
from illustrations import edge_margins, mask_box

MIN_LETTERS = 3           # marks of letter size side by side: fewer are specks, a signature, a page number
LOW, HIGH = .4, 3.5       # height of a letter, x the size of the text
MIN_HIGH = 7              # px
GAP = 1.9                 # x the height of the letters: a wider space ends a line
COVERED = .5              # a mark with this part of it in a line that was read is accounted for
WAYS = ((7, 2.0), (6, 2.0), (7, 1.4), (6, 3.0), (7, 3.0))      # page segmentation, scale
DOUBTFUL = 50             # a line read with less confidence is looked at again
SURE = 70                 # a reading without a word of the dictionary (a name, a year) needs this
SURE_LETTERS = 3
BETTER = 1.3              # x what a doubtful line gave: a reading that replaces it
ALIKE = .8                # two readings that agree this much: the first one stays
NO_INK, NO_CONTRAST = .04, 30      # less ink in its box, and nothing darker than the paper around by this much: a "line" read on blank paper
NUMBER_WIDE = 2.7         # x the size of the text: a page number is no wider
MOST = 40                 # more places than this on a page: speckle, not text
NEAR = 2.5                # x the height of the letters: a word this close to a line, on its row, belongs to it
TITLE_SIZE = 1.2          # x the size of the text: the letters of a title
SENTENCE_SIZE = 1.35      # the same for one that ends with a full stop: ``Bedeutung.`` is the end of a paragraph, its box as high as B and g together
TITLE_WORDS = 8           # a line of a title has no more
TITLE_LINES = 4
TITLE_SPACE = .5          # x the size of the text: free above and below it,
TITLE_APART = 1.7         # and x the space between the lines of the text


def _inside(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h) / max(1, (a[2] - a[0]) * (a[3] - a[1]))


def letters(page, body, margins, pictures):
    """The boxes of all marks of letter size outside the ``margins`` and the ``pictures``."""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY) if page.ndim == 3 else page
    h, w = gray.shape
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    left, top, right, foot = margins
    ink[:top] = 0
    ink[h - foot:] = 0
    ink[:, :left] = 0
    ink[:, w - right:] = 0
    for x1, y1, x2, y2 in pictures:
        ink[max(0, y1):y2, max(0, x1):x2] = 0
    n, _, st, _ = cv2.connectedComponentsWithStats(ink, 8)
    low, high = max(MIN_HIGH, LOW * body), HIGH * body
    x, y, a, b, area = st[1:n].T
    ok = (b >= low) & (b <= high) & (a <= 8 * b) & (area >= .12 * a * b) & (area >= 12)
    return np.stack([x, y, x + a, y + b], 1)[ok]


def on_blank_paper(gray, boxes):
    """For each box: is there nothing but paper (and what shows through from the back of the sheet)?  Print has at least 9 % ink and is
    darker than the paper by 100 and more."""
    if not boxes:
        return []
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15) > 0
    darker = cv2.medianBlur(gray, 41).astype(np.int16) - gray
    out = []
    for box in boxes:
        x1, y1, x2, y2 = (max(0, int(v)) for v in box)
        cut = np.s_[y1:max(y2, y1 + 1), x1:max(x2, x1 + 1)]
        out.append(bool(ink[cut].size) and ink[cut].mean() < NO_INK and float(np.percentile(darker[cut], 98)) < NO_CONTRAST)
    return out


def without_blank(page, lines):
    """The lines without those "read" on blank paper: they were put into paragraphs, or cut them apart.  A page with nothing else keeps
    them (stage 4 then takes it for a blank one).  -> (lines, those left out)"""
    gray = cv2.cvtColor(page, cv2.COLOR_RGB2GRAY) if page.ndim == 3 else page
    blank = on_blank_paper(gray, [l['bbox'] for l in lines])
    if all(blank):
        return lines, []
    return [l for l, b in zip(lines, blank) if not b], [l for l, b in zip(lines, blank) if b]


def read_nothing(doc, book_dir):
    """The scans of a finished book with a "line" from blank paper in a text that is translated: they were read before 0.160."""
    out = set()
    for page in doc['pages']:
        doubtful = [ln['bbox'] for b in page['blocks'] if b.get('kind') == 'text' and b.get('translation_status') == 'translate' and not b.get('marked')
                    for ln in b.get('lines') or [] if float(ln.get('confidence') or 100) < DOUBTFUL]
        image = cv2.imread(str(Path(book_dir) / page['image']), cv2.IMREAD_GRAYSCALE) if doubtful else None
        if image is not None and any(on_blank_paper(image, doubtful)):
            out.add(Path(str(page.get('source_tiff') or '')).stem)
    return out - {''}


def uncovered(marks, read, shape):
    """The marks with less than ``COVERED`` of their box in what was read."""
    mask = np.zeros(shape, np.uint8)
    for x1, y1, x2, y2 in read:
        mask[max(0, int(y1)):max(0, int(y2)), max(0, int(x1)):max(0, int(x2))] = 1
    total = cv2.integral(mask)
    x1, y1, x2, y2 = marks.T
    inside = total[y2, x2] - total[y1, x2] - total[y2, x1] + total[y1, x1]
    return marks[inside < COVERED * (x2 - x1) * (y2 - y1)].tolist()


def rows(marks):
    """Marks side by side -> boxes of lines, each with at least ``MIN_LETTERS`` of them."""
    out = []
    for m in sorted(marks, key=lambda m: m[0]):
        high = m[3] - m[1]
        for r in out:
            tall = max(high, r['high'])
            level = min(m[3], r['last'][3]) - max(m[1], r['last'][1])
            if m[0] - r['box'][2] <= GAP * tall and level >= .5 * min(high, r['last'][3] - r['last'][1]):
                r['box'] = [min(r['box'][0], m[0]), min(r['box'][1], m[1]), max(r['box'][2], m[2]), max(r['box'][3], m[3])]
                r['n'] += 1
                r['high'], r['last'] = tall, m
                break
        else:
            out.append({'box': list(m), 'n': 1, 'high': high, 'last': m})
    return [r['box'] for r in out if r['n'] >= MIN_LETTERS]


def boxes(lines):
    """The boxes of the lines and of their words: on a page that leans, or beside a picture, that of the line can be too low."""
    return [b for l in lines for b in [l['bbox']] + [w['bbox'] for w in l.get('words') or [] if w.get('bbox')]]


def left_over(page, body, margins, pictures, read):
    """Boxes of lines of text nobody read.  ``read``: boxes of everything that was."""
    marks = letters(page, body, margins, pictures)
    return sorted(rows(uncovered(marks, read, page.shape[:2]) if len(marks) else []), key=lambda b: (b[1], b[0]))


def _words(lines):
    return [w for l in lines for w in l.get('words') or []]


def number(lines):
    """Only figures: a page number, or a year.  In old type 1 and 0 look like I and O (``I13``, ``IOI``)."""
    text = re.sub(r'\W', '', ''.join(w['text'] for w in _words(lines)))
    return bool(re.fullmatch(r'[\dIlOo]{1,4}|\d+', text))


def score(lines):
    """Letters and figures x their confidence."""
    return sum(sum(c.isalnum() for c in w['text']) * w['conf'] for w in _words(lines))


def believable(lines, lex=None):
    """A readable word, or a few letters or figures read surely."""
    if RD.readable_words({'lines': lines}, lex):
        return True
    n = sum(c.isalnum() for w in _words(lines) for c in w['text'])
    return n >= SURE_LETTERS and score(lines) >= SURE * n


def read(box, ocr, lex=None, twice=False):
    """The best reading of a place.  ``ocr(box, psm, scale, alone)`` -> lines; ``twice``: the letters are read with two sets of data (Fraktur),
    and where those give nothing sure, the second of them is asked alone.  -> lines, [] when nothing believable came of it."""
    best, most = [], 0.0
    for psm, scale, alone in [w + (False,) for w in WAYS] + ([w + (True,) for w in WAYS] if twice and not best else []):
        got = ocr(box, psm, scale, alone)
        if got and believable(got, lex) and score(got) > most:
            best, most = got, score(got)
    return best


def _row(a, b):
    """Two lines on one row, one beside the other, near enough to be one."""
    p, q = a['bbox'], b['bbox']
    high = max(a['glyph_height'], b['glyph_height'], 1)
    level = min(p[3], q[3]) - max(p[1], q[1])
    apart = max(p[0], q[0]) - min(p[2], q[2])
    return level >= .5 * min(p[3] - p[1], q[3] - q[1]) and -.5 * high <= apart <= NEAR * high \
        and .55 <= min(a['glyph_height'], b['glyph_height']) / high


def put(lines, line, join):
    """A line that was found goes into the line it belongs to (and joins the two pieces it stood between), or stands alone.
    ``join(a, b)``: the two as one line, ``a`` at the left.  -> (lines, alone?)"""
    own, alone = line, True
    while True:
        near = next((l for l in lines if l is not own and _row(l, own)), None)
        if near is None:
            return [l for l in lines if l is not own] + [own], alone
        lines, alone = [l for l in lines if l is not near and l is not own], False
        a, b = sorted((near, own), key=lambda l: l['bbox'][0])
        own = join(a, b)


def in_text(line, lines):
    """Lines of text stand above and below it: a number there is a year at the start of a line, not that of the page."""
    a, b, c, d = line['bbox']
    over = [l['bbox'] for l in lines if l.get('word_count', 0) >= 3 and min(c, l['bbox'][2]) - max(a, l['bbox'][0]) > 0]
    return any(o[3] <= b + 4 for o in over) and any(o[1] >= d - 4 for o in over)


def _alike(a, b):
    """How much two readings of a place agree, 0 to 1 (letters and figures only)."""
    text = lambda lines: re.sub(r'\W', '', ''.join(l['text'] for l in lines)).lower()
    return SequenceMatcher(None, text(a), text(b), autojunk=False).ratio()


def outermost(box, lines):
    """Above or below all the text: where page numbers stand."""
    text = [l['bbox'] for l in lines if l.get('word_count', 0) >= 3]
    return bool(text) and (all(b[3] <= box[1] for b in text) or all(b[1] >= box[3] for b in text))


def complete(page, lines, margins, pictures, others, ocr, join, lex=None, twice=False):
    """All of the page is read: ``lines`` with what was missed.  ``lex``: the word lists, or a function that loads them.  ``others``: boxes of text read apart (areas marked by hand, large
    first letters).  -> (lines, the texts that were found, boxes of what could not be read)"""
    sizes = [l['glyph_height'] for l in lines if l['glyph_height'] and l['word_count'] >= 3] or [l['glyph_height'] for l in lines if l['glyph_height']]
    body = max(float(np.median(sizes)) if sizes else 14.0, 8.0)
    done = lambda l: l['confidence'] >= DOUBTFUL or l.get('type') == 'caption_line'       # (captions were read twice already)
    sure = [l for l in lines if done(l)]
    places = left_over(page, body, margins, pictures, boxes(sure) + list(others))
    found, unread = [], []
    if not places or len(places) > MOST:
        return lines, found, unread
    lex = lex() if callable(lex) else lex         # the word lists take seconds to load: only when there is something to judge
    for box in places:
        got = read(box, ocr, lex, twice)
        old = [l for l in lines if not done(l) and (_inside(l['bbox'], box) >= .5 or _inside(box, l['bbox']) >= .5)]
        if not got:
            if not old and not (outermost(box, sure) and box[2] - box[0] <= NUMBER_WIDE * body):
                unread.append(box)
            continue
        alike = _alike(got, old) if old else 0
        if alike == 1:                             # both readings agree: the first one is right after all
            for o in old:
                o['confidence'] = max(o['confidence'], min(l['confidence'] for l in got))
                o['words'] = [dict(w, conf=max(w['conf'], o['confidence'])) for w in o.get('words') or []]
            continue
        if old and (alike >= ALIKE or score(got) < BETTER * score(old)):
            continue
        if number(got) and not in_text(got[0], sure):
            continue                              # a page number: kept as a picture
        lines = [l for l in lines if not any(l is o for o in old)]
        for l in got:
            lines, alone = put(lines, dict(l, found_later=True), join)
            found.append((l['text'], alone, [o['text'] for o in old]))
    return sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0])), found, unread


def titles(lines, body, lex=None):
    """Texts that belong to no paragraph become headings: one to ``TITLE_LINES`` short lines in clearly larger letters than the
    running text of the page, with space around them (``classify_lines`` knows only headings in capitals).  Without running
    text (a title page) nothing is changed.  -> their texts"""
    if sum(l['word_count'] >= 4 and l['glyph_height'] < TITLE_SIZE * body for l in lines if l['type'] == 'body_line') < 3:
        return []
    def like(l):
        first = re.search(r'\w', l['text'])
        return l['type'] == 'body_line' and TITLE_SIZE * body <= l['glyph_height'] <= HIGH * body and l['word_count'] <= TITLE_WORDS \
            and first and not first.group(0).islower() \
            and (l['glyph_height'] >= SENTENCE_SIZE * body or not re.match(r'[^\W\d_].*\.$', l['text'].strip())) and l['confidence'] >= DOUBTFUL and len(re.findall(r'[^\W\d_]', l['text'])) >= 3
    over = lambda a, b: min(a[2], b[2]) - max(a[0], b[0]) > 0
    text = sorted((l['bbox'] for l in lines if l['type'] == 'body_line' and l['word_count'] >= 4), key=lambda b: b[1])
    gaps = [b[1] - a[3] for a, b in zip(text, text[1:]) if over(a, b) and 0 <= b[1] - a[3] <= body]
    space = max(TITLE_SPACE * body, TITLE_APART * float(np.median(gaps)) if gaps else 0)
    groups, out, judge = [], [], lex
    for l in sorted((l for l in lines if like(l) or l['type'] == 'body_line' and l['glyph_height'] >= TITLE_SIZE * body), key=lambda l: l['bbox'][1]):
        g = next((g for g in groups if over(g[-1]['bbox'], l['bbox']) and -.3 * body <= l['bbox'][1] - g[-1]['bbox'][3] <= 1.2 * body), None)
        g.append(l) if g else groups.append([l])
    for g in groups:
        if len(g) > TITLE_LINES or not like(g[0]) or any(l['word_count'] > TITLE_WORDS for l in g):
            continue
        box = [min(l['bbox'][0] for l in g), min(l['bbox'][1] for l in g), max(l['bbox'][2] for l in g), max(l['bbox'][3] for l in g)]
        def crowds(o):
            b = o['bbox']
            if over(b, box):
                return b[1] < box[3] + space and b[3] > box[1] - space
            return min(b[3], box[3]) - max(b[1], box[1]) > .5 * (b[3] - b[1]) and max(b[0] - box[2], box[0] - b[2]) < 3 * body
        if any(crowds(o) for o in lines if not any(o is l for l in g)):
            continue
        judge = judge() if callable(judge) else judge
        if RD.unreadable({'lines': g}, judge):
            continue
        for l in g:
            l.update({'type': 'heading_line', 'classification_reason': 'larger letters, stands apart from the text', 'classification_confidence': .8})
        out.append(' / '.join(l['text'] for l in g))
    return out


def missed(doc, book_dir):
    """The scans (file name without its ending) of a finished book, read before 0.157, where text may stand that was missed: ink that looks
    like a line of text and belongs to nothing on the page, or a title that was taken for a paragraph.  The pictures are those
    stage 1 found, as when the page is read."""
    def stage1(scan, page):
        try:
            found = json.loads((Path(book_dir) / 'stages' / scan / 's1' / 'page_structure.json').read_text(encoding='utf-8'))['pages']
            return next((p for p in found if p.get('side') == page.get('side')), {})
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def look(page):
        scan = Path(str(page.get('source_tiff') or '')).stem
        if not scan or page.get('type') in ('contents', 'picture'):
            return None
        text = [b for b in page['blocks'] if b.get('kind') == 'text']
        lines = [dict(ln, type='body_line' if b.get('role') == 'paragraph' and not b.get('marked') else 'other',
                      confidence=float(ln.get('confidence') or 100), word_count=len(ln['text'].split()), glyph_height=ln.get('glyph_height_px') or 0)
                 for b in text for ln in b.get('lines') or []]
        body = max(float((page.get('layout') or {}).get('body_glyph_height_px') or 14), 8.0)
        if titles(lines, body):               # (without the word lists, which take seconds to load)
            return scan
        image = cv2.imread(str(Path(book_dir) / page['image']), cv2.IMREAD_GRAYSCALE)
        if image is None:
            return None
        first = stage1(scan, page)
        pictures = [mask_box(q) for q in first.get('regions') or [] if 'image' in q['type'] or 'drawing' in q['type']]
        whole = pictures + [[int(v) for v in b['bbox']] for b in page['blocks'] if b.get('kind') != 'text']
        read = boxes(lines) + [b.get('area') or b['bbox'] for b in text if b.get('marked') or not b.get('lines')] \
            + [i['bbox'] for i in first.get('initials') or []]
        left = [b for b in left_over(image, body, first.get('ignore_margins') or edge_margins(page.get('side')), whole, read)
                if not (outermost(b, lines) and b[2] - b[0] <= NUMBER_WIDE * body)]
        return scan if 0 < len(left) <= MOST else None
    with ThreadPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
        return set(pool.map(look, doc['pages'])) - {None}
