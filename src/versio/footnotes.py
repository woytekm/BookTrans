"""Which lines at the foot of a column are footnotes, told by how they are set and not by the size of their letters.

Stage 2 knows notes by letters clearly smaller than the text.  In many books the difference is a point or two, less than the
OCR's heights vary from line to line; the closer leading, the space above and the note mark are printed all the same.
Used by stage 2 (a new reading) and by the layout (books read before)."""
import re
from pathlib import Path

import numpy as np

# 1)  (1)  ?) = a mark misread  l) = 1)  *  ¹  or a bare number before a capital.  Not a) b): those number lists
MARK = re.compile(r'\W{0,2}(?:\d{1,3}|[lIi])?\s?\)|\*{1,3}\)?\s*\w|[\u00b9\u00b2\u00b3\u2070-\u2079]|\d{1,2}\s+[A-ZÄÖÜ\u201e"]')
GAP = 1.25             # the first note stands this many body pitches below the last line of text, or more
CLOSER = 0.95          # the leading of the notes, at most this part of the body's
MIN_ABOVE = 4          # lines of text above, or the leading is not known
SPACE = 0.5            # the least space between the text and the notes under it, in body lines, on top of the normal leading
INDENT = 4.0             # x the height of its letters: a note that starts less than this from the edge is indented, not elsewhere
DIGITS = '\u00b9\u00b2\u00b3\u2070-\u2079'                    # raised digits, for a regular expression: for Python they are letters
RAISED = str.maketrans('\u00b9\u00b2\u00b3\u2070\u2074\u2075\u2076\u2077\u2078\u2079', '1230456789')
FOOT = 0.82             # below this part of the page's height a line of low letters is taken for a note
CLEAR = 0.3            # what notes that move down leave free above the page number or whatever stands under them


def raised(n):
    """A number in raised digits: 16 -> \u00b9\u2076."""
    return ''.join('\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079'[int(c)] for c in str(n))


def mark_of(text):
    """The mark a note starts with: a number or stars as a string, or None."""
    m = re.match(r'\W{0,2}?(?:([\u00b9\u00b2\u00b3\u2070-\u2079]+)|(\d{1,3})\s?\)|(\*{1,3})|(\d{1,2})\s+\W?[A-ZŁŚŻŹĆÓ])', _plain(text))
    if not m:
        return None
    return (m.group(1) or m.group(2) or m.group(3) or m.group(4)).translate(RAISED)


def marks_in(text):
    """The marks of notes in running text: raised digits after a word, 1) or stars -> list.  Not a number that ends a
    bracket: ``(Abb. 29)``."""
    text = _plain(text)
    return [(m.group(1) or m.group(2) or m.group(3)).translate(RAISED) for m in re.finditer(
        r'(?<=[^\W\d_][.,;:!?)\u201d"\u2019]|.[^\W\d_]|[.,;:!?)\u201d"\u2019]\s)(?:([\u00b9\u00b2\u00b3\u2070-\u2079]+)|(\d{1,2})\)|(\*{1,3}))', text)
            if not (m.group(2) and text.rfind('(', 0, m.start()) > text.rfind(')', 0, m.start()))]


def _plain(text):
    """Text without tags; raised digits (<sup>12</sup>) as raised characters."""
    up = {v: k for k, v in RAISED.items()}
    text = re.sub(r'<sup>\s*(\d+)\s*</sup>', lambda m: m.group(1).translate(up), text or '')
    return re.sub(r'<[^>]*>', '', text)


def overlap_x(a, b):
    """Do two boxes stand one above the other (30 % of the narrower one)?"""
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.3 * min(a[2] - a[0], b[2] - b[0])


def first_note(lines):
    """``lines``: the text lines of one column from top to bottom (``bbox``, ``text``).  -> the index of the first line of
    the notes that end the column, or None."""
    n = len(lines)
    while n and re.fullmatch(r'\W*\d{0,4}\W*', lines[n - 1]['text']):       # the page number, a stray mark
        n -= 1
    tops = [ln['bbox'][1] for ln in lines[:n]]
    high = [ln['bbox'][3] - ln['bbox'][1] for ln in lines[:n]]
    for i in range(MIN_ABOVE, n):
        if not MARK.match(lines[i]['text'].strip()):
            continue
        above = [d for d in np.diff(tops[:i]) if d > 5]          # (0 to 5: two pieces of one line)
        if len(above) < MIN_ABOVE - 1:
            continue
        pitch = float(np.median(above))
        if tops[i] - tops[i - 1] < GAP * pitch:
            continue
        run = [d for d in np.diff(tops[i:]) if d > 5]
        if run and (float(np.median(run)) > CLOSER * pitch or max(run) > 1.1 * pitch):
            continue
        if not run and high[i] > CLOSER * float(np.median(high[:i])):
            continue                                    # a single line: only its letters can tell
        return i
    return None


def close_under(tops, top):
    """Does a line follow those with these ``tops`` at their normal distance?  None when that distance is not known."""
    above = sorted(t for t in tops if t < top)
    steps = [d for d in np.diff(above) if d > 5]
    return top - above[-1] < GAP * float(np.median(steps)) if steps else None


def goes_on(page, note):
    """Is this the last line of the text, taken for a note?  It starts with a small letter and was printed at the normal
    distance from the line above (a note that goes on from the page before has the space above it)."""
    if not (note.get('lines') and note['lines'][0]['text'].strip()[:1].islower()):
        return False
    above = [ln['bbox'][1] for b in page['blocks'] if b.get('role') == 'paragraph' and overlap_x(b['bbox'], note['bbox'])
             for ln in b.get('lines') or [] if ln['bbox'][1] < note['bbox'][1]]
    return bool(close_under(above, note['lines'][0]['bbox'][1]))


def cut_off(doc):
    """The scans (file name without its ending) with a "footnote" that looks like the last line of the paragraph above it."""
    out = set()
    for page in doc['pages']:
        for b in page['blocks']:
            if b.get('role') != 'footnote_or_footer' or b['kind'] != 'text' or b.get('turn') or not b.get('lines') \
                    or b['bbox'][1] <= FOOT * page['height']:
                continue
            first = b['lines'][0]
            if MARK.match(first['text'].strip()) or sum(c.isalpha() for c in first['text']) < 3:
                continue
            above = [ln['bbox'][1] for o in page['blocks'] if o.get('role') == 'paragraph' and overlap_x(o['bbox'], b['bbox'])
                     for ln in o.get('lines') or []]
            if close_under(above, first['bbox'][1]):
                out.add(Path(str(page.get('source_tiff') or '')).stem)
    return out - {''}


def flush(page):
    """The notes of a page with one left edge: that of the text column, or of the note that starts furthest left.  In print
    every note has its first line indented, so the box of a note of one line starts further in than that of a longer one.
    ``page`` itself is left as it is.  -> page"""
    notes = [b for b in page['blocks'] if b.get('role') == 'footnote_or_footer' and b['kind'] == 'text' and b.get('lines') and not b.get('turn')
             and (b.get('note') or mark_of(b.get('text') or b['lines'][0]['text']))]         # (not a line at the foot of a title page)
    size = lambda b: (b.get('typography') or {}).get('glyph_height_px') or 12.0
    new = {}
    for b in notes:
        x1, reach = b['bbox'][0], INDENT * size(b)
        edge = min(o['bbox'][0] for o in notes if o is b or overlap_x(o['bbox'], b['bbox']) and abs(x1 - o['bbox'][0]) < reach)
        col = [c['left'] for c in page['layout'].get('columns') or [] if 0 <= edge - c['left'] and x1 - c['left'] < reach]
        edge = max(col) if col else edge
        # (also one that reaches the right edge: without this it is taken for a line set to the right)
        if x1 - edge < reach and not any(o is not b and o['kind'] == 'text' and edge - 1 <= o['bbox'][0] < x1 and o['bbox'][2] <= x1 + 1
                                         and min(o['bbox'][3], b['bbox'][3]) > max(o['bbox'][1], b['bbox'][1]) for o in page['blocks']):
            new[b['block_id']] = dict(b, bbox=[edge] + list(b['bbox'][1:]), anchor='left')
    return dict(page, blocks=[new.get(b['block_id'], b) for b in page['blocks']]) if new else page


def make_space(page, plan_page, held=()):
    """Between the last text of a column and the notes under it there is at least half a line (``SPACE``): notes that stand
    closer move down as far as the sheet is free, up to the page number.  Nothing else moves, so on a full page the space
    stays smaller.  ``held``: blocks placed by hand; their column is left alone, as are notes under a heading."""
    lines = [ln for ln in plan_page['lines'] if not ln.get('turn')]
    notes = {b['block_id']: b['bbox'] for b in page['blocks'] if b.get('role') == 'footnote_or_footer'
             and any(ln['block'] == b['block_id'] and ln['role'] == 'footnote_or_footer' for ln in lines)}
    span = lambda ln: (ln['x'], 0, ln['x'] + ln['width'], 0)
    while notes:
        top = min(notes, key=lambda i: notes[i][1])                          # the notes of one column
        box = notes[top]
        col = {i for i, b in notes.items() if overlap_x(b, box)}
        notes = {i: b for i, b in notes.items() if i not in col}
        mine = [ln for ln in lines if ln['block'] in col]
        first = min(ln['baseline'] for ln in mine)
        text = [ln for ln in lines if ln['role'] != 'footnote_or_footer' and overlap_x(span(ln), box)]
        rows = sorted({round(ln['baseline'], 1) for ln in text if ln['baseline'] < first})
        steps = [d for d in np.diff(rows) if d > 5]
        if not steps or col & set(held) or goes_on(page, next(b for b in page['blocks'] if b['block_id'] == top)) or any(ln['baseline'] >= first for ln in text):
            continue
        if any(ln['role'] == 'heading' for ln in text if abs(ln['baseline'] - rows[-1]) < 1):
            continue                                    # notes under a title of their own ("Literature")
        pitch = float(np.median(steps))
        want = (1 + SPACE) * pitch - (first - rows[-1])
        if want < 0.5:
            continue
        foot = max(ln['baseline'] + 0.25 * ln['size'] for ln in mine)
        # the rule above the notes, and pieces of them kept as they are printed, go with them
        with_them = [b['block_id'] for b in page['blocks'] if b['block_id'] not in col and b.get('role') != 'page_mark'
                     and (b['kind'] == 'graphic' or b['block_id'] in plan_page.get('keep', ())) and b['bbox'][3] - b['bbox'][1] < 2 * pitch
                     and rows[-1] < b['bbox'][1] and b['bbox'][3] <= foot + 1 and min(b['bbox'][2], box[2]) > max(b['bbox'][0], box[0])]
        under = [b['bbox'][1] for b in page['blocks'] if b['block_id'] not in col and b['block_id'] not in with_them and b['bbox'][3] > foot and b['bbox'][1] > first
                 and min(b['bbox'][2], box[2]) > max(b['bbox'][0], box[0])]
        dy = min(want, min(under + [0.97 * (page.get('height') or 1e9)]) - CLEAR * pitch - foot)
        if dy >= 0.5:
            for ln in mine:
                ln['baseline'] = round(ln['baseline'] + dy, 2)
            for i in with_them:
                plan_page.setdefault('auto', {})[i] = [0.0, round(dy, 2)]
