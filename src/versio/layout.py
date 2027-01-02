#!/usr/bin/env python3
"""Layout plan: where every line of the translated text goes on which page (no drawing).

    plan = layout.make_plan(doc, translations, fonts, settings)

The plan is plain JSON.  For every page it holds the lines to draw (words with their widths, font
style and size, letter-spacing, x, baseline, the justification gap), the blocks whose original pixels
are kept, and the body-text fit of the page; plus per-unit measurements and warnings for
``report.json``.  ``render.py`` draws any page from it, so one page can be redrawn (or shown in the GUI)
without drawing the whole book.  All coordinates and sizes are working pixels of the page image.

Body text (paragraphs) is placed by ``flow.py``: every column is gone down once, paragraphs and the headings between them follow
each other at the printed distance, and the lines go round pictures, captions and notes, which stay.  A paragraph never starts
before the page it started on in the original; size and letter-spacing are fitted per page (within narrow limits, around one size
for the whole book) so that the page holds what it held in print.

Headings, captions, bylines and footnotes are set in their original block ("fixed frames").
"""
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

import areas
import first_letter
import flow
import footnotes
import listflow
import moves
import nonstandard
import note_match
import picture_numbers
import vertical
from captions import begins
from typeset import typeset, text_width, line_words, note_digits, text_of, upper_keep_tags, heading_level, keep_spaces, \
    keep_blank_lines, drop_end_blanks, is_blank

SCHEMA = 'booktrans.layout/1'
M = 8                            # text is measured at M x the working size (sub-pixel precision)
FIT_UP = 1.04                    # with fitted tracking the size may exceed the glyph-height size by this much
FIT_MAX_EM = 0.12                # fitted letter-spacing is capped at this fraction of the font size

INDENT_EM = 1.5                  # first-line indent asked for by hand in a book that has none
DEFAULTS = {
    'tracking': None,            # None: fitted; a number: fixed letter-spacing in em
    'size_scale': 1.0,           # multiplies the chosen font size
    'word_space': 1.0,           # multiplies the natural word space
    'paragraph_indent_em': None, # None: as in the original
    'added_pages': 'book',       # text without a place gets a page of its own (added.py): 'book', 'page', 'none'
    'fitting': 'both',           # what a page may change to hold its text (added.FITTING, page_fits)
    'blocks': {},                # human adjustments per block id (render_overrides.resolve)
    'pages': {},                 # human adjustments per page index: body fit, section_end
}

# Per-page fit of the body text: (size factor, letter-spacing change in em, visual cost).  Tried in order of
# cost; letter-spacing is less visible than size, a smaller size less than a larger one.
PAGE_FIT = sorted([(1.0, 0.0, 0), (1.0, -0.01, 2), (1.0, 0.01, 2), (1.0, -0.02, 5), (1.0, 0.02, 5),
                   (0.985, 0.0, 6), (0.985, -0.01, 8), (1.015, 0.0, 8), (0.97, 0.0, 10), (0.97, -0.02, 14),
                   (1.03, 0.0, 14), (0.955, 0.0, 16), (0.94, 0.0, 22), (0.94, -0.02, 28),
                   (0.92, -0.02, 60), (0.90, -0.02, 90)],        # (the last two: rather than a page of its own for a line or two)
                  key=lambda c: c[2])
PAGE_SHRINK = [(f, 0.0, k * 10) for k, f in enumerate((1.0, 0.98, 0.96, 0.94))]
PAGE_CLOSER = [c for c in PAGE_FIT if c[0] == 1.0] + [(1.0, -0.03, 14), (1.0, -0.04, 28)]      # never another size: letters may come closer still


def page_fits(settings):
    """The fits a page is tried in, for the setting ``fitting``.  ``overflow``: none, the book has one size and one letter-spacing, and
    what does not fit goes on on the next page or gets an added one.  With a letter-spacing set by hand only the size can change."""
    fits = {'both': PAGE_FIT, 'spacing': PAGE_CLOSER, 'size': PAGE_SHRINK, 'overflow': PAGE_FIT[:1]}[settings['fitting']]
    return fits if settings['tracking'] is None else [c for c in fits if c[1] == 0.0]
# Costs of a page's flow (see flow.Flow.simulate).
COST_DELAY = 1000                # a paragraph that started on this page in the original starts later
COST_BLANK = 25                  # an empty line slot at the foot of a page
COST_CARRY = 12                  # a line carried to the next page beyond what the original carried
COST_BREAK = 40                  # an orphan or widow that had to be avoided (leaves a slot empty)
COST_OVERFLOW = 500              # a line beyond the last page
ENTRY_JUMP = 1.15                # contents entries: a size this much above the next smaller one is another kind of line
COST_HEAD_MOVE = 4               # a heading moved by a line because the text above it is longer or shorter
COST_ABOVE_HEAD = 40             # a line of the section before set above a heading that opens its page or column
COST_CHANGE = (300, 400)         # per unit of size factor / em of letter-spacing that differs from the page before


# ---------------------------------------------------------------- block helpers
def block_style(block):
    t = block['typography']
    upper = t.get('uppercase_ratio', 0) >= 0.6
    style = 'bold' if block['role'] in ('heading',) and not upper else 'regular'
    return style, upper


def anchor_of(block, col):
    """left / right / center, from where the original block sits in its column."""
    if block.get('anchor'):                          # measured by stage 1 (a table of contents)
        return block['anchor']
    x1, _, x2, _ = block['bbox']
    if block['typography'].get('alignment') == 'justified' or not col:
        return 'left'
    L, R = col['left'], col['right']
    if abs(x2 - R) <= 6 and x1 - L > 20:
        return 'right'
    if abs((x1 + x2) / 2 - (L + R) / 2) <= 8 and x1 - L > 20:
        return 'center'
    return 'left'


def calibrated_size(block, fonts, style, upper, ratios, max_up=1.15):
    """Font size (work px) that sets the block's original text with its original line widths."""
    t = block['typography']
    gh = t['glyph_height_px'] or 12.0
    s_h = gh / (ratios['cap'] if upper else ratios['box'])
    lines = block['lines']
    justified = t.get('alignment') == 'justified'
    num = den = 0.0
    f = fonts.get(style, 100)
    for i, ln in enumerate(lines):
        txt = ln['text'].strip()
        if not txt:
            continue
        natural = text_width(f, txt) / 100.0                     # em widths
        width = ln['bbox'][2] - ln['bbox'][0]
        full = justified and i < len(lines) - 1
        num += width * (0.95 if full else 1.0)
        den += natural
    s_w = num / den if den else s_h
    return float(min(max(s_w, 0.85 * s_h), max_up * s_h)), s_h, s_w


def fit_track(blocks, font, scale, size, max_em=FIT_MAX_EM):
    """Letter-spacing (work px per character) that makes the original lines of ``blocks`` set in
    ``font`` (loaded at ``scale`` x ``size``) as wide as they were on the scan: the median over lines
    of (original width - natural width) / (characters - 1), clamped to [0, max_em * size]."""
    gaps = []
    for b in blocks:
        lines = b['lines']
        justified = b['typography'].get('alignment') == 'justified'
        for i, ln in enumerate(lines):
            t = ln['text'].strip(); n = len(t)
            if n <= 3 or (justified and i == len(lines) - 1):
                continue
            full = justified and i < len(lines) - 1
            target = (ln['bbox'][2] - ln['bbox'][0]) * (0.95 if full else 1.0)
            gaps.append((target - text_width(font, t) / scale) / (n - 1))
    if not gaps:
        return 0.0
    return float(min(max(np.median(gaps), 0.0), max_em * size))


SPACED_PART = 0.5                # letters printed far apart are set with this part of the space, which reads better


def printed_spacing(block, font, scale, size):
    """Letter-spacing (px) of a block printed with its letters far apart (``spaced``): ``SPACED_PART`` of what it was."""
    gaps = [((ln['bbox'][2] - ln['bbox'][0]) - text_width(font, ln['text'].strip()) / scale) / (len(ln['text'].strip()) - 1)
            for ln in block['lines'] if len(ln['text'].strip()) > 1]
    return SPACED_PART * float(min(max(np.median(gaps) if gaps else 0.0, 0.0), size))


def line_tops(block, pitch=None, lines=None):
    """Top y of every original line of a block (or of ``lines``, a subset), regularised to the line pitch (OCR line
    boxes jitter by a pixel or two with the letters in them); a line clearly off the grid keeps its own top.
    ``pitch``: default the block's measured pitch."""
    lines = block.get('lines') or [] if lines is None else lines
    tops = [float(l['bbox'][1]) for l in lines]
    pitch = pitch or block['typography'].get('line_pitch_px')
    if not tops:
        return [float(block['bbox'][1])]
    if len(tops) < 2 or not pitch:
        return tops
    off = float(np.median([t - k * pitch for k, t in enumerate(tops)]))
    return [off + k * pitch if abs(off + k * pitch - t) <= 0.35 * pitch else t for k, t in enumerate(tops)]


def _alnum(text):
    return sum(ch.isalnum() for ch in text or '')


def _junk_line(line, col_width):
    """A line that is a stray mark, not text: very short and almost no letters."""
    return (line['bbox'][2] - line['bbox'][0]) < 0.12 * col_width and _alnum(line.get('text')) <= 2


def is_noise(block):
    """A text block that is scan noise or a lone mark (``|``, ``N``, a page edge, a figure number): almost no
    letters, or narrower than a few glyphs with hardly any.  It is not typeset; see ``make_plan``.  An area marked by hand as
    text is none, however short ("von" on a title page), unless nothing was read in it."""
    t = block.get('text') or ' '.join(l.get('text', '') for l in block.get('lines') or [])
    n = _alnum(t)
    if block.get('marked') and n:
        return False
    gh = (block.get('typography') or {}).get('glyph_height_px') or 12.0
    return n < 2 or (block['bbox'][2] - block['bbox'][0] < 2.5 * gh and n < 4)


def _edge_strip(page, block):
    """The dark edge of the scan read as a row of one character (``22222``) at the head or foot of the page."""
    t = re.sub(r'\s+', '', block.get('text') or '')
    return len(t) >= 4 and len(set(t)) == 1 and (block['bbox'][1] < 0.04 * page['height'] or
                                                 block['bbox'][3] > 0.96 * page['height'])


OUTER = 0.08                     # of the page, from each edge: where the scanner's background can show beside the paper
DARK = 0.45                      # x the paper's brightness: darker is background or print
DARK_PART = 0.5                  # of a block's area: more dark than this is no print (letters on their box stay below a third)


@lru_cache(maxsize=512)
def _dark_part(path, changed, box, size):
    """The part of ``box`` (in a page of ``size``) of the page image ``path`` that is as dark as the background of the scan."""
    with Image.open(path) as im:
        g = np.asarray(im.convert('L'))
    fx, fy = g.shape[1] / size[0], g.shape[0] / size[1]
    r = g[max(0, int(box[1] * fy)):int(box[3] * fy) + 1, max(0, int(box[0] * fx)):int(box[2] * fx) + 1]
    return float((r < DARK * np.percentile(g, 75)).mean()) if r.size else 0.0


def off_paper(doc, page, block):
    """The dark edge of the scan beside the paper that was read as a scrap of text ("227" on an empty page): nothing of the book, so
    it is not drawn.  Only what stage 4 left out as noise or unreadable, near an edge of the page, and mostly dark."""
    if block['kind'] != 'text' or block.get('marked'):
        return False
    if _edge_strip(page, block):
        return True
    x1, y1, x2, y2 = block['bbox']
    w, h = page.get('width') or 0, page.get('height') or 0
    if block.get('translation_status') != 'exclude' or not page.get('image') or not doc.get('_dir') or not w or not h or \
            not (x1 < OUTER * w or x2 > (1 - OUTER) * w or y1 < OUTER * h or y2 > (1 - OUTER) * h):
        return False
    path = Path(doc['_dir']) / page['image']
    try:
        return _dark_part(str(path), path.stat().st_mtime_ns, (x1, y1, x2, y2), (w, h)) > DARK_PART
    except OSError:
        return False


def _even_grid(slots, pitch):
    """Put each run of slots of a column on one even line grid: a run ends at a gap of more than 1.6 lines (a figure,
    a heading); within a run, top = a + b * line number, fitted by least squares to the measured tops.  Small gaps
    between the original paragraph blocks would otherwise appear in the middle of the new paragraphs.

    Line numbers are counted from one slot to the next (at least one per slot), not from the run's first top divided
    by the page pitch: when a block's lines are closer than the page's pitch (22 px against 24 on Winterführer page
    4), the division gave two slots the same number, so two lines were printed on top of each other and the next
    line slot stayed empty.  A run whose tops do not lie on one straight grid (blocks with different pitches) keeps
    its measured tops."""
    out, run = [], []

    def flush():
        if len(run) >= 3:
            ks = [0.0]
            for a_, b_ in zip(run, run[1:]):
                ks.append(ks[-1] + max(1, round((b_['top'] - a_['top']) / pitch)))
            ks = np.array(ks)
            ts = np.array([s_['top'] for s_ in run], float)
            b, a = np.polyfit(ks, ts, 1)
            if abs(b - pitch) <= 0.15 * pitch and np.max(np.abs(a + b * ks - ts)) <= 0.3 * pitch:
                for s_, k in zip(run, ks):
                    s_['top'] = float(a + b * k)
        out.extend(run)

    for s_ in slots:
        if run and (s_['col'] != run[-1]['col'] or s_['top'] - run[-1]['top'] > 1.6 * pitch):
            flush(); run = []
        run.append(dict(s_))
    flush()
    return out


def looks_like_body(block):
    """A block classified as caption / footnote / byline that is body text: four lines or more at body size
    (stage 2 sometimes takes a whole page of text under a plate for its caption).  A type set by hand stays."""
    if block.get('set_apart') or block.get('note'):
        return False
    t = block.get('typography') or {}
    return block.get('role') in ('caption', 'footnote_or_footer', 'author_byline_candidate') \
        and block.get('line_count', 0) >= 4 and (t.get('relative_size') or 0) >= 0.9


def whole_heading(text):
    """The level (1-8) of a text that is a heading from end to end (all of it inside ``<h5>``, say), else 0."""
    text = drop_end_blanks(text or '')                       # empty lines typed after it only make room
    levels = set(re.findall(r'<h([1-8])>', text))
    rest = re.sub(r'<h([1-8])>.*?</h\1>', '', text, flags=re.S)
    return int(levels.pop()) if len(levels) == 1 and not re.sub(r'<[^>]*>', '', rest).strip() else 0


def printed_heading(page, block):
    """A line that stage 2 took for a paragraph (it knows headings in capitals only) and that is a heading: alone, in the
    middle of the column, its letters clearly larger than those of the text."""
    cols = page['layout'].get('columns') or []
    if block.get('line_count', 1) != 1 or len(cols) != 1:
        return False
    L, R = cols[0]['left'], cols[0]['right']
    x1, _, x2, _ = block['bbox']
    return (block['typography'].get('relative_size') or 0) >= HEADING_SIZE and x1 - L >= 0.03 * (R - L) \
        and abs((x1 + x2) / 2 - (L + R) / 2) <= 0.1 * (R - L)


def with_headings(doc, tr, noise):
    """The document with the paragraphs that are headings (``printed_heading``, or the whole text marked H1 to H8 by hand)
    in that role: they stand at their own place, and the running text keeps to its side of them.  ``doc`` itself is left
    as it is.  -> (document, {unit: level set by hand, or 0})"""
    parts = {}
    for page in doc['pages']:
        for b in page['blocks']:
            if b['kind'] == 'text' and b.get('unit_id'):
                parts[b['unit_id']] = parts.get(b['unit_id'], 0) + 1
    found, pages = {}, []
    for page in doc['pages']:
        usable = page.get('type') != 'contents' and has_running_text(page, noise)
        blocks = []
        for b in page['blocks']:
            u = b.get('unit_id')
            v = tr.get(u)
            if usable and b['kind'] == 'text' and b['role'] == 'paragraph' and not b.get('set_apart') and parts.get(u) == 1 \
                    and b['block_id'] not in noise and isinstance(v, dict):
                level = whole_heading(v.get('pl')) if b.get('line_count', 1) <= 3 else 0
                big = printed_heading(page, b)
                if level or big and not re.search(r'<h[1-8]>', v.get('pl') or ''):      # (part of it marked: as running text)
                    found[u] = level
                    b = dict(b, role='heading', typography=dict(b['typography'], **({'alignment': 'center'} if big else {})),
                             **({'anchor': 'center'} if big else {}))
            blocks.append(b)
        pages.append(dict(page, blocks=blocks))
    return (dict(doc, pages=pages) if found else doc), found


def side_by_side(chains, units):
    """Short paragraphs that stand beside each other on one line (place and date at the left, the name at the right): each keeps
    its own place, and the line moves as one.  -> {page index: [[block, ...]]}"""
    short = {}
    for u in units:
        pi, b = chains[u][0]
        if len(chains[u]) == 1 and (b.get('line_count') or 1) <= 2 and not b.get('marked'):
            short.setdefault(pi, []).append(b)
    out = {}
    for pi, blocks in short.items():
        blocks.sort(key=lambda b: b['bbox'][0])
        for b in blocks:
            x1, y1, x2, y2 = b['bbox']
            for row in out.get(pi, ()):
                a = row[-1]['bbox']
                if a[2] < x1 and _overlap(a[1], a[3], y1, y2) > 0.5 * min(a[3] - a[1], y2 - y1):
                    row.append(b)
                    break
            else:
                out.setdefault(pi, []).append([b])
    return {pi: [r for r in rs if len(r) > 1] for pi, rs in out.items() if any(len(r) > 1 for r in rs)}


def book_size(doc):
    """The letter height of the book's running text: the median over the lines of its paragraphs of three lines or more, or None."""
    hs = sorted(h for p in doc['pages'] if p.get('type') != 'contents' for b in p['blocks']
                if b['kind'] == 'text' and b['role'] == 'paragraph' and b.get('line_count', 1) >= 3
                and (h := (b.get('typography') or {}).get('glyph_height_px')) for _ in range(b['line_count']))
    return hs[len(hs) // 2] if hs else None


def _first_text(b):
    return b.get('text') or (b['lines'][0]['text'] if b.get('lines') else '')


def with_captions(doc, noise):
    """The document with the paragraphs that are captions in that role: a few lines right under a picture that begin like one
    ("Abb. 12"), or a line or two under a picture on a page without other text.  As running text they would go on on the next
    page, or text from the page before would stand between them and their picture."""
    pages, seen = [], {}
    for p in doc['pages']:
        for b in p['blocks']:
            seen[b.get('unit_id')] = seen.get(b.get('unit_id'), 0) + 1
    size = book_size(doc)
    small = lambda b: bool(size) and 0 < ((b.get('typography') or {}).get('glyph_height_px') or 0) < 0.85 * size
    for page in doc['pages']:
        text = [b for b in page['blocks'] if b['kind'] == 'text' and b['role'] == 'paragraph' and b.get('unit_id') and b['block_id'] not in noise]
        quiet = page.get('type') != 'contents' and all(b.get('line_count', 1) <= 2 for b in text)
        found = {}
        for b in text if page.get('type') != 'contents' else ():
            named = begins(_first_text(b))
            if seen[b['unit_id']] == 1 and not b.get('marked') and b.get('line_count', 1) <= ((8 if small(b) else 4) if named else 2) \
                    and (named or quiet):
                fig = _caption_figure(page, b)
                if fig and 0 <= b['bbox'][1] - fig['bbox'][3] < 60:
                    found[b['block_id']] = fig['block_id']
        # a long caption stays one when it begins like one, or is set smaller than the text of the *book*: on a page of
        # pictures its own letters are the size of the text of the page
        sure = {b['block_id'] for b in page['blocks'] if b['kind'] == 'text' and b['role'] == 'caption' and looks_like_body(b)
                and (begins(_first_text(b)) or small(b))}
        pages.append(dict(page, blocks=[dict(b, role='caption', note=True, figure_ids=[found[b['block_id']]]) if b['block_id'] in found else
                                        dict(b, note=True) if b['block_id'] in sure else b
                                        for b in page['blocks']]) if found or sure else page)
    return dict(doc, pages=pages)


def with_notes(doc, noise):
    """The document with the paragraphs that are footnotes (``footnotes.first_note``) in that role: they stand at the foot
    of their page and do not flow with the text.  ``doc`` itself is left as it is.  -> (document, [block ids])"""
    parts = {}
    for page in doc['pages']:
        for b in page['blocks']:
            if b['kind'] == 'text' and b.get('unit_id'):
                parts[b['unit_id']] = parts.get(b['unit_id'], 0) + 1
    found = set()
    for page in doc['pages']:
        if page.get('type') == 'contents':
            continue
        text = [b for b in page['blocks'] if b['kind'] == 'text' and b.get('unit_id') and b['block_id'] not in noise and b.get('lines')
                and not b.get('set_apart') and b['role'] in ('paragraph', 'footnote_or_footer')]
        for b in text:
            if b['block_id'] in found:
                continue
            col = [(ln, o) for o in text if o is b or footnotes.overlap_x(o['bbox'], b['bbox']) for ln in o['lines']]
            col.sort(key=lambda e: e[0]['bbox'][1])
            i = footnotes.first_note([ln for ln, _ in col])
            if i is None:
                continue
            above = {o['block_id'] for _, o in col[:i]}
            notes = [o for _, o in col[i:]]
            if all(o['block_id'] not in above and parts[o['unit_id']] == 1 for o in notes):
                found.update(o['block_id'] for o in notes)
    if not found:
        return doc, []
    new = sorted(b['block_id'] for p in doc['pages'] for b in p['blocks'] if b['block_id'] in found and b['role'] == 'paragraph')
    return dict(doc, pages=[dict(p, blocks=[dict(b, role='footnote_or_footer', note=True) if b['block_id'] in found else b for b in p['blocks']])
                            for p in doc['pages']]), new             # (``note``: also one of many lines is not body text)


def _overlap(a1, a2, b1, b2):
    return max(0.0, min(a2, b2) - max(a1, b1))


def columns_of(blocks, layout_cols):
    """Body columns of a page from its body blocks: [(left, right)], left to right, and the column index of
    every block.  Blocks are grouped by horizontal overlap; with one group the measured justified edges of
    the page (``layout.columns``) are used when present."""
    groups = []
    for b in sorted(blocks, key=lambda b: b['bbox'][0]):
        x1, _, x2, _ = b['bbox']
        for g in groups:
            if _overlap(x1, x2, g['x1'], g['x2']) >= 0.5 * min(x2 - x1, g['x2'] - g['x1']):
                g['blocks'].append(b); g['x1'] = min(g['x1'], x1); g['x2'] = max(g['x2'], x2)
                break
        else:
            groups.append({'x1': x1, 'x2': x2, 'blocks': [b]})
    groups.sort(key=lambda g: g['x1'])
    cols, index = [], {}
    for ci, g in enumerate(groups):
        if len(groups) == 1 and layout_cols:
            L, R = layout_cols[0]['left'], layout_cols[0]['right']
        else:
            multi = [b for b in g['blocks'] if b.get('line_count', len(b.get('lines') or [])) >= 2] or g['blocks']
            L = float(np.median([b['bbox'][0] for b in multi]))
            R = float(max(b['bbox'][2] for b in multi))
        cols.append((float(L), float(R)))
        for b in g['blocks']:
            index[b['block_id']] = ci
    return cols, index


# ---------------------------------------------------------------- body text
TYPESET_KEEP = 60000            # broken paragraphs kept from one layout to the next


def paragraph_indent(chain, settings, indent, size0):
    """First-line indent (px) of a paragraph: what a human chose for one of its blocks, else the book's (``indent``), but none
    where the original has none: the first line starts near the edge of the column and not right of the lines below it.  A
    single line does not tell (its distance from the edge is also the tilt of the page): the book's."""
    for _, b in chain:
        wish = settings['blocks'].get(b['block_id'], {}).get('first_line')
        if wish:
            return 0.0 if wish == 'flush' else indent or INDENT_EM * size0
    first = chain[0][1]
    at = first['typography'].get('first_line_indent_px')
    left = [ln['bbox'][0] for ln in first.get('lines') or []]
    if settings['paragraph_indent_em'] is not None or not indent or at is None or at >= 0.5 * indent or len(left) < 2:
        return indent
    return indent if left[0] - float(np.median(left[1:])) >= 0.4 * first['typography']['glyph_height_px'] else 0.0


def body_type(sample, fonts, settings, ratios):
    """(size, letter-spacing in em, first-line indent in px) of the running text of the book, from its blocks."""
    up = FIT_UP if settings['tracking'] is None else 1.15
    sizes = [calibrated_size(b, fonts, 'regular', False, ratios['regular'], up)[0] for b in sample]
    size0 = float(np.median(sizes)) * settings['size_scale']
    track_em = fit_track(sample, fonts.get('regular', size0 * M), M, size0) / size0 if settings['tracking'] is None \
        else float(settings['tracking'])
    ind = float(np.median([b['typography'].get('first_line_indent_px') or 0 for b in sample]))
    indent = ind if ind > 6 else 0.0
    if settings['paragraph_indent_em'] is not None:
        indent = settings['paragraph_indent_em'] * size0
    return size0, track_em, indent


HEADING_SIZE = 1.4                # a line alone with letters this × the text's size is a heading
HEADING_LEADING = 1.25            # a heading line (<h1>…<h8>) needs this × its size of height


def line_need(line, size, pitch):
    """Line slots (of ``pitch``) a typeset line takes at body ``size``: 1, or more for a heading line; it sits on the
    last of them, the slots above give its height."""
    k = line.get('scale', 1.0)
    if k <= 1.0 or not pitch:
        return 1
    return max(1, int(math.ceil(k * size * HEADING_LEADING / pitch - 0.25)))


def _forced_breaks_only_by_hand(units):
    """A newline in a text corrected by hand (``edited``, ``text_edits.py``) is a forced line break; in a machine
    translation it is a space (a model's stray newline must not break a line).  Likewise several spaces in a row and spaces
    at the start of a line, and empty lines: all of them count in a text corrected by hand (``typeset.keep_spaces``,
    ``keep_blank_lines``)."""
    out = {}
    for u, v in units.items():
        pl = v.get('pl') if isinstance(v, dict) else None
        if isinstance(pl, str) and v.get('edited'):
            v = dict(v, pl=keep_spaces(keep_blank_lines(pl)))
        elif isinstance(pl, str) and '\n' in pl:
            v = dict(v, pl=' '.join(pl.split()))
        out[u] = v
    return out


def _word(e):
    w = [e[0], round(e[1] / M, 3)]
    if len(e) > 2:
        meta = dict(e[2])
        if 'track' in meta:
            meta['track'] = round(meta['track'] / M, 4)
        w.append(meta)
    return w


def _middle(line, x, x1, x2):
    """Where a line starts between ``x1`` and ``x2``: ``x``, or for a centred one (``<c>``) in the middle."""
    return (x1 + x2 - line['width'] / M) / 2 if line.get('center') else x


def _plan_line(line, unit, block, role, style, size, track, x, baseline, upper=False, overflow=False):
    k = line.get('scale', 1.0)                       # a heading line (<h1>…<h8>): its own size
    size, track = size * k, track * k
    d = {'unit': unit, 'block': block, 'role': role, 'style': style, 'size': round(size, 3), 'track': round(track, 4),
         'x': round(x + line['indent'] / M, 2), 'baseline': round(baseline, 2), 'width': round(line['width'] / M, 2),
         'gap': round(line['gap'] / M, 3), 'hyphen': bool(line['hyphen']),
         'stretch': round(line['gap'] / line['space'], 3) if line.get('space') else 1.0,
         'words': [_word(e) for e in line_words(line)]}
    if upper:
        d['upper'] = True
    if overflow:
        d['overflow'] = True
    return d


def _leader(page, block, page_plan, uid, size, lower=0.0):
    """The row of dots from the end of a contents entry to its page number.  The dots stand on a grid shared by the page
    (one below the other, as printers set them) and run from the text's baseline to the number's.  An entry whose
    original line left no room for dots gets them when the translation does and the page's other entries have them.  ``lower``: how far the number is set lower than printed."""
    leader = block.get('leader') or (block['role'] == 'contents_entry' and next(
        (b['leader'] for b in page['blocks'] if b.get('leader') and b['role'] == 'contents_entry'), None))
    if not leader:
        return
    mine = [ln for ln in page_plan['lines'] if ln['unit'] == uid]
    if not mine:
        return
    last = max(mine, key=lambda ln: ln['baseline'])
    num, pitch = list(block['page_ref']['bbox']), leader.get('pitch') or 0.6 * size
    text = next((b['block_id'] for b in page['blocks'] if b['kind'] == 'text' and b is not block and b['bbox'] == num), None)
    set_ = [ln for ln in page_plan['lines'] if ln['block'] == text] if text else []
    if set_:
        num[0] = min(ln['x'] for ln in set_)
        for ln in set_:                               # it stands on the row of the last line, like a number
            ln['baseline'] = round(ln['baseline'] + lower, 2)
    a, b = last['x'] + last['width'] + 0.35 * size, num[0] - 0.35 * size
    if set_ or re.search(r'[,;]|[^\W\d_]', block['page_ref'].get('text') or ''):      # a comma hangs below the row
        num[3] = last['baseline'] - lower
    foot = float(np.clip(num[3] + lower, last['baseline'] - 0.6 * size, last['baseline'] + 0.6 * size))
    xs = [k * pitch for k in range(int(np.ceil(a / pitch)), int(b // pitch) + 1)]
    if len(xs) >= (2 if block.get('leader') else 4):
        page_plan.setdefault('dots', []).append({
            'unit': uid, 'block': block['block_id'], 'r': round(0.05 * size, 2),
            'at': [[round(x, 1), round(last['baseline'] + (foot - last['baseline']) * (x - a) / max(1.0, num[0] - a), 1)] for x in xs]})


# ---------------------------------------------------------------- fixed frames
def solid_blocks(page):
    """The blocks of a page, a picture with holes (text marked on it) as the parts of it that have something drawn: those a
    text must not run into.  The parts keep the picture's id.  A picture removed by hand is nothing."""
    out = []
    for o in page['blocks']:
        if o['kind'] == 'removed':
            continue
        if o['kind'] == 'figure' and o.get('holes'):
            out += [dict(o, bbox=p, crop_bbox=p) for p in o['solid']]
        else:
            out.append(o)
    return out


def _caption_figure(page, b):
    """The figure a caption belongs to: its associated figure, else the nearest figure above or beside it."""
    figs = [o for o in page['blocks'] if o['kind'] == 'figure']
    ids = b.get('figure_ids') or []
    for o in figs:
        if o['block_id'] in ids:
            return o
    x1, y1, x2, y2 = b['bbox']
    best = None
    for o in figs:
        ox1, oy1, ox2, oy2 = o['bbox']
        horiz = _overlap(x1, x2, ox1, ox2) > 0
        vert = _overlap(y1, y2, oy1, oy2) > 0.5 * (y2 - y1)
        if (horiz and 0 <= y1 - oy2 < 60) or (vert and min(abs(x1 - ox2), abs(ox1 - x2)) < 40):
            d = abs(y1 - oy2) if horiz else min(abs(x1 - ox2), abs(ox1 - x2))
            if best is None or d < best[0]:
                best = (d, o)
    return best[1] if best else None


def _content_box(page, noise=()):
    """The page's content: the union of its text blocks (not noise) and figures, and of its columns."""
    bs = [o['bbox'] for o in page['blocks'] if o['kind'] in ('text', 'figure') and o['block_id'] not in noise]
    for c in page['layout'].get('columns') or []:
        bs.append([c['left'], 0, c['right'], 0])
    if not bs:
        return None
    return (min(b[0] for b in bs), max(b[2] for b in bs))


CAPTION_KEEP_GAP = 0.6   # share of the printed gap between a caption and the next block that a growing caption keeps
CAPTION_PUSH_LINES = 2   # body lines a caption that does not fit may take from the paragraph under it


def printed_anchor(b):
    """left / right / center: the side on which the printed lines of a block are flush."""
    lines = [l['bbox'] for l in b.get('lines') or [] if l.get('bbox')]
    if len(lines) < 2:
        return 'left'
    spread = lambda v: max(v) - min(v)
    left, right, mid = (spread([k(l) for l in lines]) for k in (lambda l: l[0], lambda l: l[2], lambda l: (l[0] + l[2]) / 2))
    gh = (b.get('typography') or {}).get('glyph_height_px') or 8.0
    if left <= max(gh, min(right, mid)):
        return 'left'
    return 'center' if mid <= right else 'right'


def caption_geometry(page, b, noise=(), pitch=None, tight=True):
    """How much room a caption has: (anchor, lo, hi, extra lines, grow, free px, info).  ``lo``/``hi``: the leftmost and rightmost x the
    text may reach (neighbours on the same rows, else the page content); ``extra``: lines that fit in the free space below
    (``grow`` 'down') or, for a caption beside its figure and aligned with its foot, above (``grow`` 'up'); ``free``:
    that free space in px (``CAPTION_KEEP_GAP`` of the printed gap to the next block, at least a glyph height, already
    taken off); ``info``: ``below`` - the block under a caption growing down (None otherwise), ``keep`` - the gap kept.
    ``tight``: a caption under or over its figure is kept within the figure's width (when it is not wider itself)."""
    x1, y1, x2, y2 = b['bbox']
    gh = (b.get('typography') or {}).get('glyph_height_px') or 8.0
    pitch = pitch or (b.get('typography') or {}).get('line_pitch_px') or 1.6 * gh
    gap = max(6.0, 1.0 * gh)
    fig = _caption_figure(page, b)
    beside = fig is not None and _overlap(y1, y2, fig['bbox'][1], fig['bbox'][3]) > 0.5 * (y2 - y1)
    if fig is None:
        anchor = 'left'
    elif beside and x1 >= fig['bbox'][0] and x2 <= fig['bbox'][2]:       # printed on the picture
        anchor = printed_anchor(b)
    elif b.get('turn') and not beside:                # under a row of pictures, often wider than its own
        lines = b.get('lines') or []
        starts = [ln['bbox'][0] - x1 for ln in lines]
        listed = len(lines) >= 5 and sum(s <= gh for s in starts) >= 0.6 * len(lines)       # a legend, some of its lines hang in
        anchor = 'center' if len(lines) < 2 else 'left' if listed else printed_anchor(b)
    elif beside:
        anchor = 'right' if (x1 + x2) / 2 < (fig['bbox'][0] + fig['bbox'][2]) / 2 else 'left'
    else:
        fx1, _, fx2, _ = fig['bbox']
        if abs((x1 + x2) / 2 - (fx1 + fx2) / 2) <= max(8.0, 0.04 * (fx2 - fx1)) and x1 - fx1 > 10:
            anchor = 'center'
        elif abs(x2 - fx2) <= 8 and abs(x1 - fx1) > 8:
            anchor = 'right'
        else:
            anchor = 'left'
    box = _content_box(page, noise) or (x1, x2)
    lo, hi = min(box[0], x1), max(box[1], x2)
    if tight and fig is not None and not beside:      # under / over its picture: no wider than the picture
        lo, hi = max(lo, min(x1, fig['bbox'][0])), min(hi, max(x2, fig['bbox'][2]))
    around = solid_blocks(page)
    for o in around:
        if o is b or o['block_id'] in noise or o['kind'] not in ('text', 'figure'):
            continue
        ox1, oy1, ox2, oy2 = o['bbox']
        if _overlap(y1 - 1, y2 + 1, oy1, oy2) > 0.3 * min(y2 - y1, oy2 - oy1) or (o is fig and beside):
            if ox2 <= x1 + 2:
                lo = max(lo, ox2 + gap)
            elif ox1 >= x2 - 2:
                hi = min(hi, ox1 - gap)
    grow = 'up' if beside and abs(y2 - fig['bbox'][3]) < pitch else 'down'
    # The caption may take the free space towards the next block, but keeps CAPTION_KEEP_GAP of the printed gap to it:
    # that space is what separates the caption from the text; down to one glyph height a long caption read as part of
    # the paragraph under it (page 52).  No block on that side: up to three lines, as before.
    if grow == 'down':
        nxt = [o for o in around if o is not b and o['block_id'] not in noise
               and o['kind'] in ('text', 'figure', 'graphic') and o['bbox'][1] >= y2 - 1
               and _overlap(lo, hi, o['bbox'][0], o['bbox'][2]) > 0]
        limit = min(o['bbox'][1] for o in nxt) if nxt else y2 + 3 * pitch
        keep = max(gap, CAPTION_KEEP_GAP * (limit - y2)) if nxt else gap
        free = limit - keep - y2
        below = min(nxt, key=lambda o: o['bbox'][1]) if nxt else None
    else:
        prv = [o['bbox'][3] for o in around if o is not b and o['block_id'] not in noise
               and o['kind'] in ('text', 'figure', 'graphic') and o['bbox'][3] <= y1 + 1
               and _overlap(lo, hi, o['bbox'][0], o['bbox'][2]) > 0]
        limit = max(prv) if prv else y1 - 3 * pitch
        keep = max(gap, CAPTION_KEEP_GAP * (y1 - limit)) if prv else gap
        free = y1 - keep - limit
        below = None
    extra = int(max(0, min(3, free // pitch)))
    return anchor, lo, hi, extra, grow, max(0.0, float(free)), {'below': below, 'keep': float(keep)}


def caption_bases(doc, chains, tr, fonts, ratios, settings, role='caption', on=None):
    """(Also for the notes: ``role`` 'footnote_or_footer', ``on`` the pages with running text.)  One size and letter-spacing for captions of the same kind: per caption unit the median fitted size / spacing
    of the book's captions (those whose glyph height is within 0.7–1.6 × the median; others alone).  -> {unit: (size, track_em)}."""
    cands = []
    for uid, fr in chains.items():
        b = fr[0][1]
        if b['role'] != role or uid not in tr or looks_like_body(b) or on is not None and fr[0][0] not in on:
            continue
        style, upper = block_style(b)
        r = ratios.get(style, ratios['regular'])
        size0, s_h, s_w = calibrated_size(b, fonts, style, upper, r, FIT_UP)
        if upper:                     # letter-spaced capitals: the size from the glyph height, the width from spacing
            size0 = float(s_h)
        font = fonts.get(style, size0 * M)
        gaps = []
        for ln in b['lines']:
            n = len(ln['text'].strip())
            if n > 3:
                gaps.append(((ln['bbox'][2] - ln['bbox'][0]) - text_width(font, ln['text'].strip()) / M) / (n - 1))
        track_em = float(min(max(np.median(gaps) if gaps else 0.0, 0.0), 0.25 * size0)) / size0 if upper else \
            fit_track([b], font, M, size0) / size0
        cands.append((uid, b['typography'].get('glyph_height_px') or s_h, size0, track_em))
    out = {}
    if not cands:
        return out
    # a book sets its captions in one size; OCR'd glyph heights scatter (accents, Ä, broken fragments), so all
    # captions near the book median form one group and only clear outliers (another type size) stand alone
    med = float(np.median([c[1] for c in cands]))
    main = [c for c in cands if 0.7 * med <= c[1] <= 1.6 * med]
    groups = [main] + [[c] for c in cands if c not in main]
    for g in groups:
        base = (round(float(np.median([c[2] for c in g])), 2), float(np.median([c[3] for c in g])))
        for c in g:
            out[c[0]] = base
    return out


CAPTION_GAP_EM = 0.5      # the least space between a picture and its caption, in caption sizes


def entry_bases(doc, chains, tr, fonts, ratios):
    """Shared type of the entries of a table of contents: ``{unit: (size, tracking in em)}``.  Fitted one by one, short lines
    come out unevenly; a printer used one size for the titles and perhaps another for the lines between them.  So the
    entries of a page are sorted by fitted size, cut where the size jumps, and each group takes its median."""
    out = {}
    per_page = {}
    block = {pi: run[0] for run in nonstandard.runs(doc['pages']) for pi in run}        # neighbouring pages of entries: one block
    for uid, fr in chains.items():
        pi, b = fr[0]
        if b['role'] != 'contents_entry' or uid not in tr:
            continue
        style, upper = block_style(b)
        size, s_h, s_w = calibrated_size(b, fonts, style, upper, ratios.get(style, ratios['regular']), FIT_UP)
        if upper:
            size = float(min(max(s_w, 0.7 * s_h), 1.15 * s_h))
        # *page* above the numbers is often smaller than the entries and has a size of its own
        cols = doc['pages'][pi]['layout'].get('columns') or []
        edge = cols[min(b.get('column') or 0, len(cols) - 1)]['right'] if cols else 1e9
        over = not b.get('page_ref') and b.get('line_count', 1) == 1 and b['bbox'][0] > edge - 3 * size
        per_page.setdefault((block.get(pi, pi), over), []).append((size, uid, b, style))
    for items in per_page.values():
        items.sort(key=lambda t: t[:2])
        groups = [[items[0]]]
        for it in items[1:]:
            if it[0] > ENTRY_JUMP * groups[-1][-1][0]:
                groups.append([])
            groups[-1].append(it)
        for g in groups:
            size = float(np.median([t[0] for t in g]))
            style = g[0][3]
            track = fit_track([t[2] for t in g], fonts.get(style, size * M), M, size)
            out.update({t[1]: (size, track / size) for t in g})
    return out


def _keep_clear_of_figure(page, b, lines, asc, desc, size, noise=()):
    """Move a caption's lines (in place) so that at least ``CAPTION_GAP_EM`` x its size of paper separates them from
    the picture above or below them - the printed caption is often only a few pixels from it, and the set caption
    (larger glyphs, full ascenders) would touch it.  The move is limited by the free space on the other side (the next
    block), so a caption never runs into the text.  -> the shift in px (+ down, - up)."""
    fig = _caption_figure(page, b)
    if fig is None or not lines or fig.get('holes'):          # set in the picture: its place is the hole
        return 0.0
    fx1, fy1, fx2, fy2 = fig.get('crop_bbox') or fig['bbox']
    x1, y1, x2, y2 = b['bbox']
    if _overlap(y1, y2, fy1, fy2) > 0.5 * (y2 - y1):        # beside the picture: the horizontal room handles it
        return 0.0
    gap = max(3.0, CAPTION_GAP_EM * size)
    top = min(ln['baseline'] for ln in lines) - asc
    bottom = max(ln['baseline'] for ln in lines) + desc
    others = [o['bbox'] for o in page['blocks'] if o is not b and o is not fig and o['block_id'] not in noise
              and o['kind'] in ('text', 'figure', 'graphic') and _overlap(x1, x2, o['bbox'][0], o['bbox'][2]) > 0]
    shift = 0.0
    if fy2 <= y1 + 0.5 * (y2 - y1):                          # the picture is above the caption
        need = fy2 + gap - top
        if need > 0:
            below = [o[1] for o in others if o[1] >= y2 - 1]
            room = (min(below) - 3.0 - bottom) if below else need
            shift = max(0.0, min(need, room))
    elif fy1 >= y2 - 0.5 * (y2 - y1):                        # the picture is below the caption
        need = bottom - (fy1 - gap)
        if need > 0:
            above = [o[3] for o in others if o[3] <= y1 + 1]
            room = (top - 3.0 - max(above)) if above else need
            shift = -max(0.0, min(need, room))
    if shift:
        for ln in lines:
            ln['baseline'] = round(ln['baseline'] + shift, 2)
    return shift


def has_running_text(page, noise=()):
    """True when the page has text that flows: a paragraph of three lines or more."""
    return any(b['kind'] == 'text' and b.get('unit_id') and b['block_id'] not in noise and b.get('line_count', 1) >= 3
               and not b.get('set_apart') and (b['role'] == 'paragraph' or looks_like_body(b)) for b in page['blocks'])


def title_lines(page, noise=()):
    """The lines of a title page: ``{block_id: widest width}`` of the blocks printed around one centre, three or more of
    different lengths.  Their translation stays on that centre, whatever its length.  A title page has no text column, or
    one that was only made up from its lines: no text of three lines, and most of its blocks on the centre."""
    column = bool(page['layout'].get('columns'))
    if page.get('type') == 'contents' or column and has_running_text(page, noise):
        return {}
    tol = max(8.0, 0.02 * page['width']) if column else 8.0
    bl = [b for b in page['blocks'] if b['kind'] == 'text' and b.get('unit_id') and b['block_id'] not in noise
          and b['role'] != 'caption' and not b.get('turn')]
    mid = lambda b: (b['bbox'][0] + b['bbox'][2]) / 2
    best = []
    for b in bl:
        near = [o for o in bl if abs(mid(o) - mid(b)) <= tol]
        if len(near) > len(best):
            best = near
    ws = [b['bbox'][2] - b['bbox'][0] for b in best]
    if len(best) < 3 or min(ws) > 0.9 * max(ws) or column and 2 * len(best) <= len(bl):
        return {}
    c = float(np.median([mid(b) for b in best]))
    full = 2 * min(c - min(b['bbox'][0] for b in bl), max(b['bbox'][2] for b in bl) - c)
    return {b['block_id']: full for b in best}


def _free_box(page, b, noise, anchor):
    """The free room around a block of a title page, for a text enlarged by hand: (x1, x2, top, bottom)."""
    w, h = page['width'], page['height']
    x1, y1, x2, y2 = b['bbox']
    lo, hi, top, bottom = 0.03 * w, 0.97 * w, 0.02 * h, 0.98 * h
    others = [o['bbox'] for o in solid_blocks(page) if o is not b and o['block_id'] not in noise]
    beside = [o for o in others if _overlap(y1, y2, o[1], o[3]) > 0.3 * min(y2 - y1, o[3] - o[1])]
    for o in beside:
        if o[0] >= x2:
            hi = min(hi, o[0] - 6)
        elif o[2] <= x1:
            lo = max(lo, o[2] + 6)
    if anchor == 'center':
        half = max(min((x1 + x2) / 2 - lo, hi - (x1 + x2) / 2), (x2 - x1) / 2)
        lo, hi = (x1 + x2) / 2 - half, (x1 + x2) / 2 + half
    else:
        lo, hi = (x1, max(hi, x2)) if anchor == 'left' else (min(lo, x1), x2)
    for o in others:
        if o in beside or _overlap(lo, hi, o[0], o[2]) <= 0:
            continue
        if o[3] <= (y1 + y2) / 2:
            top = max(top, o[3] + 3)
        elif o[1] >= (y1 + y2) / 2:
            bottom = min(bottom, o[1] - 3)
    return lo, hi, min(top, y1), max(bottom, y2)


TITLE_SHRINK = 0.6               # a line of a title page that needs the free room is set at no less than this part of its size


def _sized_unit(page, uid, b, text, fonts, ratios, plan_page, noise, style, upper, size0, anchor, word_space, max_width=None):
    """A line of a title page with heading sizes set by hand (``<h1>``…``<h8>``), or too long for its frame: it takes the free room around it, about
    the place it was printed, and is made no larger than that room holds.  -> its report entry, or None (not even at the
    size of the original)."""
    text = drop_end_blanks(text)
    lo, hi, top, bottom = _free_box(page, b, noise, anchor)
    if max_width:
        keep = max_width * (b['bbox'][2] - b['bbox'][0])
        lo, hi = {'left': (lo, lo + keep), 'right': (hi - keep, hi)}.get(anchor, ((lo + hi - keep) / 2, (lo + hi + keep) / 2))
    r = ratios.get(style, ratios['regular'])
    asc = r['cap'] if upper else r['asc']
    size, least = size0, None
    while least is None or size >= least:
        lines, _ = typeset(text, fonts.get(style, size * M), (hi - lo) * M, 0.0, False, space_factor=word_space,
                           fonts_for=lambda st, sz=size: fonts.get(st, sz * M), style=style, hyphenate=False)
        if least is None:
            least = min(size0, TITLE_SHRINK * size0 / max(ln['scale'] for ln in lines))
        heights = [size * ln['scale'] * HEADING_LEADING for ln in lines]
        if max(ln['width'] for ln in lines) / M <= hi - lo + 0.5 and sum(heights) <= bottom - top:
            break
        size *= 0.97
    else:
        return None
    lead = next((k for k, ln in enumerate(lines) if not is_blank(ln)), 0)       # empty lines above it move the text down
    y = min(max((b['bbox'][1] + b['bbox'][3] - sum(heights[lead:])) / 2, top), bottom - sum(heights))
    for ln, h in zip(lines, heights):
        if is_blank(ln):
            y += h
            continue
        width, own = ln['width'] / M, size * ln['scale']
        x = lo if anchor == 'left' else hi - width if anchor == 'right' else (lo + hi - width) / 2
        plan_page['lines'].append(_plan_line(ln, uid, b['block_id'], b['role'], style, size, 0.0, _middle(ln, x, lo, hi),
                                             y + (h - (asc + r['desc']) * own) / 2 + asc * own, upper=upper))
        y += h
    return {'unit': uid, 'kind': b['role'], 'lines': len(lines), 'capacity': len(lines), 'size_px': round(size, 2),
            'tracking_px': 0.0, 'tracking_em': 0.0, 'lines_original': b['line_count'], 'shrink': round(size / size0, 3)}


ROW_SHRINK = 0.7                 # a line read in pieces is set at no less than this part of its size


def _split_row(page, group, tr, fonts, ratios, settings, limit):
    """One printed line that was read as several blocks beside each other: when their translations do not fit side by side,
    they are set as one line, one after the other, in one size.  -> [(unit, block, style, upper, size, x, line)] or None
    (they fit, or not even so)."""
    parts = []
    for uid, b in group:
        style, upper = block_style(b)
        r = ratios.get(style, ratios['regular'])
        size, s_h, s_w = calibrated_size(b, fonts, style, upper, r, FIT_UP)
        if upper:
            size = float(min(max(s_w, 0.7 * s_h), 1.15 * s_h))
        parts.append([uid, b, style, upper, size * settings['size_scale'] *
                      float(settings['blocks'].get(b['block_id'], {}).get('size_scale', 1.0))])
    size = min(p[4] for p in parts)

    def line_of(p):
        text = tr[p[0]]['pl'].strip()
        lines, _ = typeset(upper_keep_tags(text) if p[3] else text, fonts.get(p[2], size * M), 1e9, 0.0, False,
                           space_factor=settings['word_space'], fonts_for=lambda st: fonts.get(st, size * M),
                           style=p[2], hyphenate=False)
        return lines
    set_ = [line_of(p) for p in parts]
    if any(len(l) != 1 or l[0]['scale'] != 1.0 for l in set_):     # line breaks or heading sizes set by hand
        return None
    ws = [l[0]['width'] / M for l in set_]
    boxes = [b['bbox'] for _, b in group]
    gaps = [max(b[0] - a[2], 0.9 * size) for a, b in zip(boxes, boxes[1:])]
    if all(w <= box[2] - box[0] + 0.5 for box, w in zip(boxes, ws)):     # each on its own: not wider than printed
        return None
    k = min(1.0, (limit - boxes[0][0]) / (sum(ws) + sum(gaps)))
    if k < ROW_SHRINK:
        return None
    size *= k
    out, x = [], boxes[0][0]
    for i, p in enumerate(parts):
        line = line_of(p)[0]
        x = max(x, boxes[i][0]) if x + sum(ws[i:]) * k + sum(gaps[i:]) * k <= limit - (boxes[i][0] - x) else x
        out.append((p[0], p[1], p[2], p[3], size, x, line))
        x += line['width'] / M + (gaps[i] * k if i < len(gaps) else 0)
    return out


def split_rows(page, units):
    """Groups of single-line units standing on one line of a title page: [[(unit, block), ...]], left to right."""
    if page['layout'].get('columns') or page.get('type') == 'contents':
        return []
    todo = sorted(units, key=lambda t: t[1]['bbox'][0])
    out = []
    while todo:
        run = [todo.pop(0)]
        for t in list(todo):
            a, b = run[-1][1], t[1]
            h = min(a['bbox'][3] - a['bbox'][1], b['bbox'][3] - b['bbox'][1])
            if _overlap(a['bbox'][1], a['bbox'][3], b['bbox'][1], b['bbox'][3]) > 0.5 * h and block_style(a) == block_style(b) \
                    and 0 <= b['bbox'][0] - a['bbox'][2] <= 4 * h:
                run.append(t); todo.remove(t)
        if len(run) > 1:
            out.append(run)
    return out


def _row_step(page):
    """The usual distance of two printed rows of a table of contents, or None."""
    tops = sorted(float(ln['bbox'][1]) for b in page['blocks'] if b['kind'] == 'text' and b['role'] == 'contents_entry'
                  for ln in b.get('lines') or [])
    tall = [ln['bbox'][3] - ln['bbox'][1] for b in page['blocks'] if b['kind'] == 'text' and b['role'] == 'contents_entry'
            for ln in b.get('lines') or []]
    steps = [b - a for a, b in zip(tops, tops[1:]) if b - a >= 0.6 * float(np.median(tall))]
    return float(np.median(steps)) if len(steps) >= 3 else None


ENTRY_LEADING = 1.25             # the closest lines of a contents entry that needs more of them, × the size
ENTRY_SHRINK = 0.94              # no smaller than this to save a line in a table of contents


def _fixed_unit(doc, uid, frames, text, fonts, ratios, settings, report, plan_pages, base=None, size_cap=None,
                noise=(), emit=True, floors=None, centred=None, title=False, by_hand=False, pushes=None, sized=None):
    """Set a heading, caption, byline or footnote in its frame.  Captions (``base``: the shared size and spacing of
    their kind, ``size_cap``: the largest size allowed, to match the other captions of the page) take room from the
    free space around them, follow their figure's alignment and are never hyphenated.  A caption that does not fit
    over a body paragraph takes up to ``CAPTION_PUSH_LINES`` of its lines instead of overflowing; its ink bottom plus
    the kept gap goes to ``floors`` ({page index: [(x1, x2, top, floor)]}) so the body flow starts below it.
    ``centred``: the widest width of a line of a title page, which stays on its centre (``title_lines``).
    ``title``: a text of a title page; heading sizes set by hand may take the free room around it (``_sized_unit``).
    ``by_hand``: the text was corrected by a human.  New lines typed in a heading (or another text with a place of its own) add lines to its frame, and the body text below starts lower.
    ``sized``: (size, height of an empty line) of a heading whose level was set by hand; it may use the width of the column and more lines than
    printed, and what stands below it gives way."""
    first = frames[0][1]
    ends = 0
    if sized:                                         # (size, height of an empty line typed at the end)
        ends = (text.count('\n') - drop_end_blanks(text).count('\n')) * sized[1]
        text, base = re.sub(r'</?h[1-8]>', '', drop_end_blanks(text)), (sized[0], 0.0)
    grows = by_hand and '\n' in text and len(frames) == 1 and not title and first['role'] not in ('caption', 'footnote', 'contents_entry')
    if not grows:
        text = drop_end_blanks(text)
    page = doc['pages'][frames[0][0]]
    adj = settings['blocks'].get(first['block_id'], {})
    tracking, size_scale, word_space = settings['tracking'], settings['size_scale'], settings['word_space']
    if 'tracking_em' in adj:
        tracking = float(adj['tracking_em'])
    size_scale *= float(adj.get('size_scale', 1.0))
    word_space *= float(adj.get('word_space', 1.0))
    up = FIT_UP if tracking is None else 1.15
    style, upper = block_style(first)
    caption = first['role'] == 'caption'
    in_contents = page.get('type') == 'contents'
    if first['role'] == 'author_byline_candidate':
        style = 'italic'
    if upper:
        text = upper_keep_tags(text)
        if first.get('marked'):
            text = areas.marks_as_printed([ln['text'] for ln in first.get('lines') or []], text)
    t0 = first['typography']
    size0, s_h, s_w = calibrated_size(first, fonts, style, upper, ratios.get(style, ratios['regular']), up)
    if upper:
        size0 = float(min(max(s_w, 0.7 * s_h), 1.15 * s_h))
    size_orig = size0                                 # the size matching the original glyphs (for the leading)
    base_track_em = None
    if base:
        size0, base_track_em = base
    size0 *= size_scale
    if size_cap:
        size0 = min(size0, size_cap)
    pitch = t0.get('line_pitch_px') or size0 * 1.5
    if sized:
        pitch = size0 * HEADING_LEADING
    if in_contents and first['role'] == 'contents_entry' and not t0.get('line_pitch_px'):
        pitch = _row_step(page) or pitch              # a second line stands a row below the first
    col = page['layout']['columns']
    col = (col[first['column']] if 'column' in first and first['column'] < len(col) else col[0]) if col else None
    capacity = sum(b['line_count'] for _, b in frames)
    W0 = min(b['bbox'][2] - b['bbox'][0] for _, b in frames)
    extra, grow, Ws_wide, free = 0, 'down', None, 0.0
    space = {'below': None, 'keep': 0.0}
    if caption and len(frames) == 1:
        def widths(lo, hi):
            fx1, _, fx2, _ = first['bbox']
            maxw = hi - fx1 if anchor == 'left' else (fx2 - lo if anchor == 'right' else 2 * min((fx1 + fx2) / 2 - lo,
                                                                                                hi - (fx1 + fx2) / 2))
            maxw = max(W0, maxw)
            return sorted({W0} | {min(maxw, W0 * k) for k in (1.1, 1.25, 1.4, 1.6, 1.8, 2.0, 2.5, 3.0)} | {maxw})
        anchor, lo, hi, extra, grow, free, space = caption_geometry(page, first, noise, pitch)
        anchor = adj.get('anchor') or anchor
        Ws = widths(lo, hi)
        _, lo2, hi2, _, _, _, _ = caption_geometry(page, first, noise, pitch, tight=False)
        if (lo2, hi2) != (lo, hi):
            Ws_wide = widths(lo2, hi2)
    else:
        anchor = adj.get('anchor') or ('center' if centred else anchor_of(first, col))
        Ws = [W0]
        if centred:
            Ws = sorted({W0} | {min(centred, W0 * k) for k in (1.06, 1.12, 1.2, 1.3) if centred > W0} | {max(W0, centred)})
        elif col:
            avail = (col['right'] - first['bbox'][0]) if anchor == 'left' else (first['bbox'][2] - col['left'])
            if in_contents and anchor == 'left' and first['bbox'][0] > col['right'] - 3 * size0:      # *page* above the numbers
                avail = max(avail, .98 * (page.get('width') or 0) - first['bbox'][0])
            # do not grow into a neighbouring block on the same rows (side-by-side captions)
            fx1, fy1, fx2, fy2 = first['bbox']
            for ob in solid_blocks(page):
                if ob is first or ob['kind'] not in ('text', 'figure'):
                    continue
                ox1, oy1, ox2, oy2 = ob['bbox']
                if min(fy2, oy2) - max(fy1, oy1) > 0.3 * (fy2 - fy1):
                    if anchor == 'left' and ox1 >= fx2:
                        avail = min(avail, ox1 - 6 - fx1)
                    elif anchor == 'right' and ox2 <= fx1:
                        avail = min(avail, fx2 - ox2 - 6)
            Ws = [W0 * k for k in (1.0, 1.06, 1.12, 1.2, 1.3) if W0 * k <= avail + 0.5] or [W0]
            if first['role'] == 'footnote_or_footer' and avail > Ws[-1]:      # a short note: the rest of the column is free
                Ws += [W0 * k for k in (1.6, 2.0) if Ws[-1] < W0 * k < avail] + [avail]
            if sized:
                cx = (fx1 + fx2) / 2
                Ws = sorted({*Ws, max(W0, 2 * min(cx - col['left'], col['right'] - cx) if anchor == 'center' or '<c>' in text else avail)})
            if in_contents:                           # up to the page numbers; a centred line to both sides
                full = 2 * min((fx1 + fx2) / 2 - col['left'], col['right'] - (fx1 + fx2) / 2) if anchor == 'center' else avail
                Ws += [full] if full > Ws[-1] else []
    def in_free_room():
        res = _sized_unit(page, uid, first, text, fonts, ratios, plan_pages[frames[0][0]], noise, style, upper, size0, anchor,
                          word_space, adj.get('max_width'))
        return res and dict(res, page_index=frames[0][0], **({'adjusted': sorted(adj)} if adj else {}))
    whole = title and capacity <= 2                   # a title: no word of it is divided, rather a smaller size or the free room
    title = title and emit and len(frames) == 1
    if title and (by_hand and '\n' in text or heading_level(re.findall(r'<(h\d)>', text))):
        res = in_free_room()
        if res:
            return res
    if 'max_width' in adj:                            # a human set the width: that one, as far as the sheet goes
        (x1, _, x2, _), sheet, dx = first['bbox'], page.get('width') or 1e9, float(adj.get('dx') or 0)     # where it stands now
        x1, x2 = x1 + dx, x2 + dx
        most = {'left': 0.98 * sheet - x1, 'right': x2 - 0.02 * sheet}.get(anchor, min(x1 + x2 - 0.04 * sheet, 1.96 * sheet - x1 - x2))
        Ws, Ws_wide = [min(W0 * float(adj['max_width']), max(W0, most))], None
    hyph = first['role'] not in ('caption', 'heading', 'contents_entry') and not whole
    if grows:
        extra += text.count('\n')
    if sized:
        extra += 2
    high = adj.get('max_height') if len(frames) == 1 else None
    if high:                                          # a human said how many lines the frame holds
        extra = max(0, lines_of_height(first, high) - capacity)
    caps = [capacity] + ([capacity + extra] if extra else [])
    if high and high < 1.0:
        caps = [min(capacity, lines_of_height(first, high))]
    tops0 = line_tops(first)
    roomy = caption and len(frames) == 1           # its lines may take the free space, at a leading fitting the size

    def pitch_at(size):
        """Line pitch of a caption at ``size``: the original pitch, closer in proportion when the size is smaller
        than the original glyphs (four lines at 80 % take the room of about three)."""
        return pitch * min(1.0, size / max(size_orig, 1e-6)) if roomy else pitch

    def max_lines(size):
        if not roomy or high:
            return caps[-1]
        span = (tops0[-1] - tops0[0] if len(tops0) > 1 else 0.0) + free
        return int(min(capacity + 4, 1 + span // pitch_at(size)))

    def fit(size, track, caps=caps, Ws=Ws):
        font = fonts.get(style, size * M)
        if caps is None:                              # the original lines plus what the free space holds at this size
            caps = sorted({capacity, max(capacity, max_lines(size))})
        for cap in caps:
            for Wc in Ws:
                lines, relaxed = typeset(text, font, Wc * M, 0.0, False, space_factor=word_space, track=track * M,
                                         fonts_for=lambda st, sz=size: fonts.get(st, sz * M), style=style, hyphenate=hyph)
                if sum(line_need(l, size, pitch_at(size)) for l in lines) <= cap \
                        and max(l['width'] for l in lines) / M <= Wc + 0.5:
                    return Wc, lines, relaxed
        return None

    wide = first.get('spaced') and '<sp' not in text and tracking is None        # printed with the letters far apart
    # a caption keeps its original line count if a slightly smaller size (down to 90 %) allows it, before it takes
    # extra lines from the free space
    # (a caption under its picture first keeps to the picture's width, then may reach over the page's content width)
    near = (1.0, 0.97, 0.94, 0.92, 0.9)
    if size_cap and base and size_cap < base[0] * size_scale - 0.05:
        near = (1.0,)                                 # already at the page's shared (smaller) size: no further shrink
    tries = [(k, [capacity], Ws) for k in near] if (extra or Ws_wide) and not high else []
    tries += [(k, [capacity], Ws_wide) for k in near] if Ws_wide and not high else []
    ladder = (1.0,) if size_cap else (1.0, 0.98, 0.96, 0.94, 0.92, 0.9, 0.86, 0.82)   # capped: the page's size, no less
    tries += [(k, None if roomy and not high else caps, Ws_wide or Ws) for k in ladder]
    def search():
        for shrink, cps, wset in tries:
            size = size0 * shrink
            if tracking is not None:
                track0 = tracking * size
            elif base_track_em is not None:
                track0 = base_track_em * size
            elif wide:
                track0 = printed_spacing(first, fonts.get(style, size * M), M, size)
            elif not upper:                           # fit the letter-spacing to the original line widths
                track0 = fit_track([first], fonts.get(style, size * M), M, size)
            else:                                     # letter-space capitals up to the original line widths
                font = fonts.get(style, size * M)
                gaps = []
                for ln in first['lines']:
                    n = len(ln['text'].strip())
                    if n > 3:
                        gaps.append(((ln['bbox'][2] - ln['bbox'][0]) - text_width(font, ln['text'].strip()) / M) / (n - 1))
                track0 = float(min(max(np.median(gaps) if gaps else 0.0, 0.0), 0.25 * size))
            for tf in ((1.0, 0.85, 0.7, 0.55, 0.4, 0.25, 0.1, 0.0) if wide else (1.0, 0.5, 0.0) if track0 > 0 else (1.0,)):
                res = fit(size, track0 * tf, cps, wset)
                if res:
                    return shrink, res[0], res[1], res[2], size, track0 * tf
        return None

    chosen = search()
    if not chosen and whole:
        res = title and in_free_room()
        if res:
            return res
        hyph = True                                   # not even there
        chosen = search()
    if in_contents and not chosen and first['role'] == 'heading' and col and capacity == 1:      # a title of one line: the room to both sides of it
        x1, _, x2, _ = first['bbox']
        both = 2 * min((x1 + x2) / 2 - col['left'], col['right'] - (x1 + x2) / 2)
        if both > Ws[-1]:
            Ws, anchor = [both], 'center'
            tries = [(k, caps, Ws) for k in ladder]
            chosen = search()
    as_printed = in_contents and len(frames) == 1 and (first['role'] == 'contents_entry' or not chosen)
    entry_pitch = None
    if as_printed and (not chosen or chosen[0] < ENTRY_SHRINK) and capacity >= 2:
        # lines printed far apart: more of them between the first row and that of the number, at a good distance and in the printed size
        span = tops0[-1] - tops0[0]
        for shrink in [k for k in ladder if k >= ENTRY_SHRINK]:
            size = size0 * shrink
            track0 = tracking * size if tracking is not None else (base_track_em or 0.0) * size
            res = next((g for g in (fit(size, track0, [n], Ws) for n in range(capacity + 1, capacity + 4) if span / (n - 1) >= ENTRY_LEADING * size) if g), None)
            if res:
                chosen, entry_pitch = (shrink, res[0], res[1], res[2], size, track0), span / (len(res[1]) - 1)
                break
    if as_printed and (not chosen or chosen[0] < ENTRY_SHRINK):
        # the form comes first: the printed size and distance of the lines, and more of them; what stands below moves (listflow.py)
        for shrink in ladder:
            size = size0 * shrink
            track0 = tracking * size if tracking is not None else (base_track_em or 0.0) * size
            res = next((g for g in (fit(size, track0, [n], Ws[-1:]) for n in range(capacity + 1, capacity + 9)) if g), None)
            if res:
                chosen = (shrink, res[0], res[1], res[2], size, track0)
                break
    below = space['below']
    if not chosen and roomy and not high and grow == 'down' and below is not None and below['role'] == 'paragraph':
        # over a body paragraph: rather than run into it, take up to CAPTION_PUSH_LINES of its lines - the body flow
        # then starts lower (``floors``); the caption keeps its size and the separating gap
        bp = (below.get('typography') or {}).get('line_pitch_px') or pitch
        free0 = free
        for k in range(1, CAPTION_PUSH_LINES + 1):
            free = free0 + k * bp
            for shrink in ladder:
                size = size0 * shrink
                track0 = (tracking * size if tracking is not None else
                          base_track_em * size if base_track_em is not None else
                          fit_track([first], fonts.get(style, size * M), M, size) if not upper else 0.0)
                res = fit(size, track0, None, Ws_wide or Ws)
                if res:
                    chosen = (shrink, res[0], res[1], res[2], size, track0)
                    break
            if chosen:
                break
        if not chosen:
            free = free0
    if not chosen:
        shrink, Wc = ladder[-1], (Ws_wide or Ws)[-1]; size = size0 * shrink
        font = fonts.get(style, size * M)
        lines, relaxed = typeset(text, font, Wc * M, 0.0, False, space_factor=word_space, track=0.0,
                                 fonts_for=lambda st, sz=size: fonts.get(st, sz * M), style=style, hyphenate=hyph)
        chosen = (shrink, Wc, lines, relaxed, size, 0.0)
        if title and tops0[-1] + (len(lines) - capacity) * pitch + size > _free_box(page, first, noise, anchor)[3]:
            res = in_free_room()                      # rather than a line over the text below
            if res:
                return res
        if emit:
            report['warnings'].append('%s: needs %d lines, frame holds %d (overflow)' % (uid, len(lines), max_lines(size)))
    shrink, Wc, lines, relaxed, size, track = chosen
    if wide:                                          # the space after the last letter is not part of the line
        lines = [dict(l, width=l['width'] - track * M) for l in lines]
    pitch_s, room = pitch_at(size), max_lines(size)
    if entry_pitch:
        pitch_s, room = entry_pitch, len(lines)
    r = ratios.get(style, ratios['regular'])
    asc = (r['cap'] if upper else r['asc']) * size
    short = len(lines) > room and first['role'] != 'contents_entry'
    if emit:
        li = 0
        for fi, (pi, b) in enumerate(frames):
            x1, x2 = b['bbox'][0], b['bbox'][2]
            tops = line_tops(b)
            n_here = b['line_count'] if fi < len(frames) - 1 else len(lines) - li
            if roomy and (n_here != len(tops) or pitch_s < pitch - 0.01):     # a new grid at the caption's leading
                if grow == 'up':                      # beside its figure, foot aligned: the last line stays put
                    tops = [tops[-1] - (n_here - 1 - k) * pitch_s for k in range(n_here)]
                else:
                    tops = [tops[0] + k * pitch_s for k in range(n_here)]
            if entry_pitch:
                tops = [tops[0] + k * entry_pitch for k in range(n_here)]
            if first.get('page_ref') and n_here < len(tops):
                tops = tops[-n_here:]                 # fewer lines than printed: the last stays on the row of its number
            shift = 0
            if grow == 'up' and fi == len(frames) - 1 and n_here > len(tops):
                shift = n_here - len(tops)            # beside its figure, foot aligned: extra lines go above
            ex = 0                                    # extra grid lines taken by heading lines (<h1>…<h8>)
            for k in range(n_here):
                if li >= len(lines):
                    break
                line = lines[li]
                if is_blank(line):
                    li += 1
                    continue
                width = line['width'] / M
                x = x2 - width if anchor == 'right' else ((x1 + x2) / 2 - width / 2 if anchor == 'center' else x1)
                x = _middle(line, x, x1, x2)
                ex += line_need(line, size, pitch_s) - 1
                kk = k - shift + ex
                top = tops[kk] if 0 <= kk < len(tops) else (tops[-1] + (kk - len(tops) + 1) * pitch if kk >= 0
                                                            else tops[0] + kk * pitch)
                plan_pages[pi]['lines'].append(_plan_line(line, uid, b['block_id'], first['role'], style, size, track, x,
                                                          top + asc, upper=upper,
                                                          # (an entry of a table of contents may run on: only a collision counts)
                                                          overflow=len(lines) > room and k >= room and not in_contents))
                li += 1
        if in_contents:
            pp = plan_pages[frames[0][0]]
            mine = [ln['baseline'] for ln in pp['lines'] if ln['unit'] == uid]
            lower = round(max(mine) - (line_tops(first)[-1] + asc), 1) if mine else 0.0
            if lower > 0.5 * size and len(lines) > capacity:
                pp.setdefault('grown', {})[first['block_id']] = lower
        if first.get('page_ref'):
            if lower > 0.5 * size and len(lines) > capacity:      # more lines than printed: the number goes with the last
                number = next((n for n, b in moves.number_owners(page).items() if b == first['block_id']), None)
                if number:
                    pp.setdefault('refs', {})[number] = lower
            else:
                lower = 0.0
            pp.setdefault('leaders', []).append((first, uid, size, lower))
        if high and high > 1.0 and pushes is not None:
            foot = tops0[0] + (lines_of_height(first, high) - 1) * pitch + asc + r['desc'] * size
            if foot > first['bbox'][3]:
                pushes[frames[0][0], first['block_id']] = foot
        elif sized and pushes is not None:
            foot = max(ln['baseline'] for ln in plan_pages[frames[0][0]]['lines'] if ln['unit'] == uid) + r['desc'] * size + ends
            if foot > first['bbox'][3] + 1:
                pushes[frames[0][0], first['block_id']] = foot
        elif grows and pushes is not None and len(lines) + ex > len(tops):
            mine = [ln for ln in plan_pages[frames[0][0]]['lines'] if ln['unit'] == uid]
            foot = tops[-1] + (len(lines) + ex - len(tops)) * pitch + asc + r['desc'] * size
            if mine:                                  # the text below starts under the added lines
                pushes[frames[0][0], first['block_id']] = foot
        if caption and len(frames) == 1:
            mine = [ln for ln in plan_pages[frames[0][0]]['lines'] if ln['unit'] == uid]
            _keep_clear_of_figure(page, first, mine, asc, r['desc'] * size, size, noise)
            if floors is not None and mine and below is not None and below['role'] == 'paragraph':
                floor = max(ln['baseline'] for ln in mine) + r['desc'] * size + space['keep']
                if floor > below['bbox'][1]:          # reaches into the paragraph's first line(s)
                    floors[frames[0][0], first['block_id']] = floor
    return {'unit': uid, 'kind': first['role'], 'lines': len(lines), 'capacity': capacity,
            'size_px': round(size, 2), 'tracking_px': round(track, 2), 'tracking_em': round(track / size, 3),
            'lines_original': capacity, 'shrink': shrink, 'page_index': frames[0][0], **({'room': room} if short else {}),
            **({'area': [round(v, 1) for v in (first['bbox'][2] - Wc if anchor == 'right' else (first['bbox'][0] + first['bbox'][2] - Wc) / 2
                                               if anchor == 'center' else first['bbox'][0], tops0[0], first['bbox'][2] if anchor == 'right' else
                                               (first['bbox'][0] + first['bbox'][2] + Wc) / 2 if anchor == 'center' else first['bbox'][0] + Wc,
                                               tops0[0] + (lines_of_height(first, high or 1.0) - 1) * pitch + asc + r['desc'] * size)]}
               if len(frames) == 1 and (high or 'max_width' in adj) else {}),
            **({'adjusted': sorted(adj)} if adj else {})}


FRAME_KEYS = ('size_scale', 'tracking_em', 'word_space', 'anchor', 'max_width', 'max_height')    # give a paragraph a frame
ROW_MIN = 1.1                    # the closest lines of a paragraph in a frame of its own, x the size


def _turned_unit(doc, uid, frames, text, fonts, ratios, settings, report, plan_pages, base, noise, by_hand):
    """Set a text that runs up or down the page: like any caption or heading, on a copy of the page turned so that it is level."""
    pi, b = frames[0]
    page, turn = doc['pages'][pi], b['turn']
    size = (page['width'], page['height'])
    level = vertical.turned_page(page, turn)
    pages = list(doc['pages'])
    pages[pi] = level
    here = {pi: {'lines': []}}
    block = next(o for o in level['blocks'] if o['block_id'] == b['block_id'])
    res = _fixed_unit(dict(doc, pages=pages), uid, [(pi, block)], text, fonts, ratios, settings, report, here, base=base, noise=noise, by_hand=by_hand)
    plan_pages[pi]['lines'] += vertical.plan_lines(here[pi]['lines'], size, turn)
    return dict(res, turn=turn, **({'area': [round(v, 1) for v in vertical.to_page(res['area'], size, turn)]} if res.get('area') else {}))


def standing(block, settings):
    """The box of a block where a human moved it."""
    adj = settings['blocks'].get(block['block_id'], {})
    return moves.shifted(block['bbox'], (float(adj.get('dx') or 0), float(adj.get('dy') or 0)))


def lines_of_height(block, high):
    """How many lines a block has room for when its height is set by hand: ``high`` x its printed lines."""
    return max(1, int(round((block.get('line_count') or 1) * float(high))))


def _framed_unit(doc, uid, frames, text, fonts, ratios, settings, kind, body_ids, noise, plan_pages=None, at=None):
    """Set a paragraph of running text that a human gave a size, spacing, alignment, width or height of its own.  The flow
    keeps room for it, so the text around it stays in the flow.  Called with ``at`` (page index, block, top) it says how high
    it is there, how many lines the free room holds, and their pitch; then, with ``plan_pages``, it replaces the stand-in
    lines the flow has left.
    ``kind``: size and letter-spacing (em) of the text around it, and the book's indent.  A paragraph at the foot of a page may
    use the free room below; lines come closer and type gets smaller only when there is not enough, and type never when its
    size is set by hand."""
    text = drop_end_blanks(text)
    adj = {}
    for _, b in reversed(frames):
        adj.update(settings['blocks'].get(b['block_id'], {}))
    size_b, track_b, indent = kind
    scale, by_hand = float(adj.get('size_scale', 1.0)), 'size_scale' in adj
    track_em = float(adj.get('tracking_em', track_b))
    word_space = settings['word_space'] * float(adj.get('word_space', 1.0))
    wide, high = float(adj.get('max_width', 1.0)), adj.get('max_height')
    anchor = adj.get('anchor')
    indent = paragraph_indent(frames, settings, indent, size_b) if anchor in (None, 'left') else 0.0
    r = ratios['regular']
    ink = (r['asc'] + r['desc']) * size_b

    def spot(pi, b, top, kept=()):
        """Where the paragraph stands on a page.  ``kept``: the tops of the stand-in lines left there for it."""
        page = doc['pages'][pi]
        body = [o for o in page['blocks'] if o['block_id'] in body_ids]
        cols, ci = columns_of(body, page['layout'].get('columns') or [])
        L, R = cols[ci[b['block_id']]]

        def step(blocks):
            found = [d for o in blocks for d in np.diff([ln['bbox'][1] for ln in o.get('lines') or []]) if 0.8 * size_b < d < 2.5 * size_b]
            return float(np.median(found)) if found else None
        usual = step(body) or 1.25 * size_b           # the pitch of the page, unless the block clearly has its own
        pitch = step([b]) or usual
        if abs(pitch - usual) > 0.15 * usual:
            pitch = usual
        solid = [o for o in solid_blocks(page) if o['block_id'] not in body_ids and o['block_id'] not in noise]
        boxes = [standing(o, settings) for o in solid]
        under = [o[1] - 0.3 * pitch for o in boxes if o[1] > top + 0.5 * pitch and _overlap(L, R, o[0], o[2]) > 0]
        return {'pi': pi, 'block': b, 'top': top, 'L': L, 'R': R, 'grid': pitch, 'pitch': pitch * scale, 'width': page.get('width'),
                'kept': kept[-1] - top if kept else None, 'count': len(kept), 'limit': None, 'jump': [],
                # (moved down by hand: less room)
                'free': min(under + [0.97 * page['height'] if page.get('height') else 1e9]) - top - float(adj.get('dy') or 0),
                'beside': [box for o, box in zip(solid, boxes) if o['kind'] in ('figure', 'graphic') or not o.get('unit_id')]}
    if at:
        spots = [spot(at[0], next(o for o in doc['pages'][at[0]]['blocks'] if o['block_id'] == at[1]), at[2])]
    else:
        spots = []
        for pi, pp in enumerate(plan_pages):
            kept = [ln for ln in pp['lines'] if ln['unit'] == uid]
            if kept:
                tops = sorted(ln['baseline'] - r['asc'] * ln['size'] for ln in kept)
                pp['lines'] = [ln for ln in pp['lines'] if ln['unit'] != uid]
                b = next((b for q, b in frames if q == pi), None) or dict(frames[0][1], bbox=[
                    min(ln['x'] for ln in kept), 0, 0, 0])
                here = {o['block_id']: o for o in doc['pages'][pi]['blocks']}
                spots.append(spot(pi, b if b['block_id'] in here else here[kept[0]['block']],
                                  tops[0], tops))
                sp = spots[-1]
                under = [ln['baseline'] - r['asc'] * ln['size'] for ln in pp['lines'] if _overlap(sp['L'], sp['R'], ln['x'], ln['x'] + ln['width']) > 0]
                sp['limit'] = min((t - tops[0] for t in under if t > tops[-1] + 1), default=None)
                # a figure no line of the flow stands beside: the lines go on below it
                sp['jump'] = [o for o in sp['beside'] if _overlap(sp['L'], sp['R'], o[0], o[2]) > 0 and
                              not any(_overlap(t + 0.15 * sp['grid'], t + 0.75 * sp['grid'], o[1], o[3]) > 0 for t in tops)]
        spots = spots or [spot(*frames[0], line_tops(frames[0][1])[0])]
    high = high if len(frames) == 1 else None         # (one that crosses pages: the flow gives its block more lines)
    asked = lines_of_height(frames[0][1], high) if high else None
    height = (min(asked, spots[0]['count'] or asked) - 1) * spots[0]['grid'] + ink if high else None

    def sides(sp, top, pitch):
        """Left and right end of the line at ``top``: the column, less a figure beside it; then the width asked for."""
        x1, x2 = sp['L'], sp['R']
        for ox1, oy1, ox2, oy2 in sp['beside']:
            if _overlap(top + 0.15 * pitch, top + 0.75 * pitch, oy1, oy2) > 0 and _overlap(x1, x2, ox1, ox2) > 0:
                a, b = (max(x1, ox2 + 0.5 * pitch), x2) if (ox1 + ox2) / 2 < (x1 + x2) / 2 else (x1, min(x2, ox1 - 0.5 * pitch))
                if b - a >= 0.25 * (sp['R'] - sp['L']):
                    x1, x2 = a, b
        w = (x2 - x1) * wide
        if wide > 1.0 and sp['width']:                # not over the edge of the sheet
            w = min(w, x2 - 0.02 * sp['width'] if anchor == 'right' else 0.98 * sp['width'] - x1 if anchor != 'center' else
                    min(x1 + x2 - 0.04 * sp['width'], 1.96 * sp['width'] - x1 - x2))
        return (x2 - w, x2) if anchor == 'right' else ((x1 + x2 - w) / 2, (x1 + x2 + w) / 2) if anchor == 'center' else (x1, x1 + w)

    def attempt(size, close):
        """-> (rows [(spot, top, x1, x2)], how many of them have room, typeset lines, rows needed)."""
        rows, held, foot = [], 0, (r['asc'] + r['desc']) * size
        for k, sp in enumerate(spots):
            pitch = max(sp['pitch'] * close, min(sp['pitch'], ROW_MIN * size))
            last = k == len(spots) - 1
            kept = (sp['kept'] or 0.0) + foot
            room = max(sp['free'], kept) if last else kept
            if sp['limit']:
                room = sp['limit'] if last else min(room, sp['limit'])
            hard = sp['top'] + room - foot + 0.2 * pitch
            top, end, n = sp['top'], min(hard, sp['top'] + height - foot + 0.2 * pitch) if high else hard, 0
            while n == 0 or top <= end or last and n < 400:
                over = max((o[3] for o in sp['jump'] if o[1] < top + 0.9 * pitch and o[3] > top + 0.1 * pitch), default=None)
                if over is not None:
                    if high:
                        end = min(hard, end + over + 0.2 * pitch - top)
                    top = over + 0.2 * pitch
                    continue
                rows.append((sp, top, *sides(sp, top, pitch)))
                held += n == 0 or top <= end
                n += 1
                top += pitch
        letter = first_letter.make(frames, text, settings, fonts, ratios, size, rows[0][0]['pitch'] * close, size_b) \
            if anchor in (None, 'left') else None
        if letter and (len(rows) < letter['lines'] or letter['width'] > 0.6 * (rows[0][3] - rows[0][2])):
            letter = None
        for k in range(letter['lines'] if letter else 0):     # a large first letter: the lines beside it give way
            sp, top, x1, x2 = rows[k]
            rows[k] = (sp, top, x1 + letter['width'], x2)
        ws = [x2 - x1 for _, _, x1, x2 in rows]
        lines, _ = typeset(letter['rest'] if letter else text, fonts.get('regular', size * M), None,
                           (letter['indent'] if letter else indent) * M, anchor is None, space_factor=word_space,
                           track=track_em * size * M, widths=lambda n: ws[min(n, len(ws) - 1)] * M,
                           fonts_for=lambda st: fonts.get(st, size * M), uniform=max(ws) - min(ws) < 0.5)
        need = sum(line_need(ln, size, spots[0]['pitch']) for ln in lines)
        return rows, held, lines, max(need, letter['lines']) if letter else need, letter
    if at:
        _, _, lines, need, _ = attempt(size_b * scale, 1.0)
        tall = height if high else (need - 1) * spots[0]['pitch'] + ink * scale
        grid = spots[0]['grid']
        return tall - ink + grid, max(1, 1 + int((spots[0]['free'] - ink) / grid + 0.2)), grid, asked and (asked, need)
    for shrink, close in [(a, c) for a in ((1.0,) if by_hand else (1.0, 0.98, 0.96, 0.94, 0.92, 0.9, 0.86, 0.82))
                          for c in (1.0, 0.96, 0.92, 0.88, 0.84, 0.8)]:
        size = size_b * scale * shrink
        rows, held, lines, need, letter = attempt(size, close)
        if need <= held:
            break
    asc, at, mine = r['asc'] * size, -1, []
    if letter:
        sp, top, x1, _ = rows[letter['lines'] - 1]
        plan_pages[sp['pi']]['lines'].append(first_letter.plan_line(letter, uid, sp['block']['block_id'], rows[0][2] - letter['width'], top + asc))
    for line in lines:
        at += line_need(line, size, spots[0]['pitch'])
        if is_blank(line):
            continue
        sp, top, x1, x2 = rows[min(at, len(rows) - 1)]
        width = line['width'] / M
        x = x2 - width if anchor == 'right' else (x1 + x2 - width) / 2 if anchor == 'center' else x1
        mine.append(_plan_line(line, uid, sp['block']['block_id'], 'paragraph', 'regular', size, track_em * size,
                               _middle(line, x, x1, x2), top + asc, overflow=at >= held and (high is not None or not by_hand)))
        plan_pages[sp['pi']]['lines'].append(mine[-1])
    area = None
    if len(spots) == 1:
        x1, x2 = sides(spots[0], spots[0]['top'], spots[0]['pitch'])
        foot = max([ln['baseline'] for ln in mine], default=spots[0]['top']) + r['desc'] * size
        area = [round(v, 1) for v in (x1, spots[0]['top'], x2, max(foot, spots[0]['top'] + height) if high else foot)]
    return {'unit': uid, 'kind': 'framed', 'lines': len(lines), 'capacity': held, 'size_px': round(size, 2),
            'tracking_px': round(track_em * size, 2), 'tracking_em': round(track_em, 3),
            'lines_original': sum(b['line_count'] for _, b in frames), 'shrink': shrink, 'page_index': spots[0]['pi'], 'area': area,
            **({'asked': asked} if high and scale == 1.0 and shrink == 1.0 else {}),
            'adjusted': sorted(adj)}


# ---------------------------------------------------------------- checks
LOOSE = 1.6                      # a justified line whose word space is stretched beyond this is "loose"
TIGHT = 0.8                      # ... squeezed below this is "tight"


def line_box(line, ratios, core=False):
    """Ink box of a plan line (working px).  ``core``: only the x-height band, for line-against-line tests
    (ascenders and descenders of neighbouring lines may interleave)."""
    r = ratios[line['style']]
    asc = (r['cap'] if line.get('upper') else r['asc']) * line['size']
    if line.get('turn'):
        return vertical.line_box(line, 0.5 * asc if core else asc, 0.0 if core else r['desc'] * line['size'])
    x1, x2 = line['x'], line['x'] + line['width']
    if line.get('initial'):                          # a large first letter: all of it, and nothing below its baseline
        return (x1, line['baseline'] - (0.9 if core else 1.0) * asc, x2, line['baseline'])
    if core:
        return (x1, line['baseline'] - 0.5 * asc, x2, line['baseline'])
    return (x1, line['baseline'] - asc, x2, line['baseline'] + r['desc'] * line['size'])


def _hit(a, b, tol=1.0):
    return min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol


def check_plan(doc, plan):
    """Quality checks on a plan: ``[{page, kind, unit, block, with, detail}]`` and a count per kind per page.

    Kinds: ``collision`` (a line over a figure, a graphic, kept text, a line of another block, or off the page),
    ``overflow`` (lines outside their frame / after the last page), ``drift`` (a paragraph starts on a later page
    than in the original), ``blank`` (empty body slots at a page foot), ``loose`` / ``tight`` (justified word space
    beyond 1.6x / below 0.8x natural), ``caption`` (a picture without its caption, a number missing among the captions of
    the book: ``picture_numbers.findings``)."""
    ratios = plan['ratios']
    out = []
    for pi, (page, pp) in enumerate(zip(doc['pages'], plan['pages'])):
        no = page['page']
        blocks = {b['block_id']: b for b in page['blocks']}
        W = page.get('width') or 1e9
        H = page.get('height') or 1e9
        obstacles = [(b['block_id'], b['bbox']) for b in solid_blocks(page) if b['kind'] in ('figure', 'graphic')]
        obstacles += [(bid, blocks[bid]['bbox']) for bid in pp.get('keep', []) if bid in blocks]
        obstacles = [o for o in obstacles if o[0] not in pp.get('away', ())]
        if pp.get('moved') or pp.get('auto'):
            obstacles = [(bid, moves.shifted(box, moves.offset(pp, bid))) for bid, box in obstacles]
            for bid, box in obstacles:
                if bid in pp.get('moved', {}) and (box[0] < -1 or box[1] < -1 or box[2] > W + 1 or box[3] > H + 1):
                    out.append({'page': no, 'kind': 'collision', 'unit': None, 'block': bid, 'with': 'page',
                                'detail': '%s moved outside the page' % bid})
        lines = pp['lines']
        if pp.get('moved'):                               # a paragraph moved over its neighbour: told apart by their own blocks
            flow = set(plan.get('flow_units', ()))
            own = moves.flow_owners(page, flow)
            lines = [dict(l, block=own.get(l['unit'], l['block'])) for l in lines]
        boxes = [line_box(l, ratios) for l in lines]
        cores = [line_box(l, ratios, core=True) for l in lines]
        seen = set()
        for k, (ln, box) in enumerate(zip(lines, boxes)):
            for oid, ob in obstacles:
                if _hit(box, ob) and (ln['block'], oid) not in seen:
                    seen.add((ln['block'], oid))
                    out.append({'page': no, 'kind': 'collision', 'unit': ln['unit'], 'block': ln['block'], 'with': oid,
                                'detail': 'line at y %.0f over %s' % (ln['baseline'], oid)})
            if box[0] < -1 or box[2] > W + 1 or box[1] < -1 or box[3] > H + 1:
                out.append({'page': no, 'kind': 'collision', 'unit': ln['unit'], 'block': ln['block'], 'with': 'page',
                            'detail': 'line at y %.0f outside the page' % ln['baseline']})
            for j in range(k):
                o = lines[j]
                if o['block'] != ln['block'] and _hit(cores[k], cores[j]) and (ln['block'], o['block']) not in seen:
                    seen.add((ln['block'], o['block'])); seen.add((o['block'], ln['block']))
                    out.append({'page': no, 'kind': 'collision', 'unit': ln['unit'], 'block': ln['block'], 'with': o['block'],
                                'detail': 'lines of %s and %s overlap at y %.0f' % (ln['block'], o['block'], ln['baseline'])})
            if ln.get('overflow'):
                out.append({'page': no, 'kind': 'overflow', 'unit': ln['unit'], 'block': ln['block'], 'with': None,
                            'detail': 'line at y %.0f outside its frame' % ln['baseline']})
            if len(ln['words']) > 1 and ln.get('stretch', 1.0) > LOOSE:
                out.append({'page': no, 'kind': 'loose', 'unit': ln['unit'], 'block': ln['block'], 'with': None,
                            'detail': 'word space %.1fx natural at y %.0f' % (ln['stretch'], ln['baseline'])})
            elif len(ln['words']) > 1 and ln.get('stretch', 1.0) < TIGHT:
                out.append({'page': no, 'kind': 'tight', 'unit': ln['unit'], 'block': ln['block'], 'with': None,
                            'detail': 'word space %.2fx natural at y %.0f' % (ln['stretch'], ln['baseline'])})
        if pp.get('body') and pp['body']['blank']:
            out.append({'page': no, 'kind': 'blank', 'unit': None, 'block': None, 'with': None,
                        'detail': '%d empty body line(s) at the foot' % pp['body']['blank']})
    for u in plan['report']['units']:
        if u.get('kind') == 'body' and u.get('starts_on_page') != u.get('original_page') and plan['settings'].get('fitting') != 'overflow':
            out.append({'page': u['starts_on_page'], 'kind': 'drift', 'unit': u['unit'], 'block': None, 'with': None,
                        'detail': '%s starts on page %s, in the original on page %s' % (u['unit'], u['starts_on_page'],
                                                                                       u['original_page'])})
    out += picture_numbers.checks(doc) + note_match.checks(doc)
    summary = {}
    for c in out:
        summary.setdefault(str(c['page']), {}).setdefault(c['kind'], 0)
        summary[str(c['page'])][c['kind']] += 1
    return out, summary


# ---------------------------------------------------------------- the plan
def _inside(box, outer, tol=2):
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] - tol <= cx <= outer[2] + tol and outer[1] - tol <= cy <= outer[3] + tol


def make_plan(doc, trans, fonts, settings=None):
    """The layout plan of the whole book (see the module docstring)."""
    st = dict(DEFAULTS); st.update({k: v for k, v in (settings or {}).items() if k in DEFAULTS})
    tr = _forced_breaks_only_by_hand(trans['units'])
    tr = {u: dict(v, pl=note_digits(v['pl'], fonts)) if isinstance(v, dict) and isinstance(v.get('pl'), str) else v
          for u, v in tr.items()}
    ratios = {s: fonts.ratios(s) for s in ('regular', 'bold', 'italic')}
    report = {'units': [], 'pages': [], 'warnings': []}
    plan = {'schema': SCHEMA, 'settings': st, 'fonts': dict(fonts.paths), 'ratios': ratios,
            'pages': [{'index': pi, 'page': p['page'], 'side': p.get('side', ''), 'lines': [], 'keep': [], 'body': None}
                      for pi, p in enumerate(doc['pages'])],
            'report': report}

    # scan noise read as text: dropped outside the text column and off the paper (page edges), kept as pixels inside it (a figure
    # number, a page number); never typeset, never part of a unit's flow
    noise = set()
    for pi, page in enumerate(doc['pages']):
        cols = page['layout'].get('columns') or []
        for b in page['blocks']:
            strip = off_paper(doc, page, b)
            if b['kind'] == 'text' and (strip or is_noise(b)):
                noise.add(b['block_id'])
                outside = cols and (b['bbox'][2] < cols[0]['left'] - 20 or b['bbox'][0] > cols[-1]['right'] + 20)
                if strip or outside or b.get('inside_removed'):  # (or a scrap inside an illustration a human removed)
                    plan['pages'][pi].setdefault('dropped', []).append(b['block_id'])
                else:
                    plan['pages'][pi]['keep'].append(b['block_id'])
    report['noise_blocks'] = len(noise)

    doc, report['notes_found'] = with_notes(doc, noise)
    doc = with_captions(doc, noise)
    doc = dict(doc, pages=[page if page.get('type') == 'contents' else footnotes.flush(page) for page in doc['pages']])
    doc, headings = with_headings(doc, tr, noise)
    chains = {}                                   # unit -> [(page index, block)] in document order
    for pi, page in enumerate(doc['pages']):
        for b in page['blocks']:
            if b['kind'] == 'text' and b.get('unit_id') and b['block_id'] not in noise:
                chains.setdefault(b['unit_id'], []).append((pi, b))
    for u, fr in chains.items():                    # a list marked by hand (a legend: a, b, c): an entry a line
        v, b = tr.get(u), fr[0][1]
        if b.get('marked') and len(fr) == 1 and isinstance(v, dict) and not v.get('edited') and isinstance(v.get('pl'), str):
            tr[u] = dict(v, pl=areas.list_breaks([ln['text'] for ln in b.get('lines') or []], v['pl']))

    for pi, page in enumerate(doc['pages']):        # translated text blocks: wiped on a scan background
        plan['pages'][pi]['wipe'] = [b['block_id'] for b in page['blocks']
                                     if b['kind'] == 'text' and b.get('unit_id') in tr]

    def keep(frames, why):
        if why:
            report['warnings'].append(why)
        for pi, b in frames:
            plan['pages'][pi]['keep'].append(b['block_id'])

    # text without a unit (not translatable): original pixels, unless a figure already carries them
    for pi, page in enumerate(doc['pages']):
        figs = [b['crop_bbox'] for b in solid_blocks(page) if b['kind'] == 'figure']
        for b in page['blocks']:
            if b['kind'] == 'text' and not b.get('unit_id') and b['block_id'] not in noise \
                    and not b.get('inside_removed') and not any(_inside(b['bbox'], f) for f in figs):
                keep([(pi, b)], None)

    emptied = [u for u in chains if u in tr and not str(tr[u].get('source', 'x')).strip()]
    for u in emptied:                                # a human emptied the unit (its text joined into another): blank
        del chains[u]
    if emptied:
        report['emptied'] = emptied
    for u, fr in list(chains.items()):               # a human chose to keep the original of a block: its whole unit
        if any(st['blocks'].get(b['block_id'], {}).get('keep_original') for _, b in fr):
            keep(fr, None)
            report.setdefault('kept_by_hand', []).append(u)
            del chains[u]
    turned = {u: fr for u, fr in chains.items() if fr[0][1].get('turn')}      # up or down the page: set on a turned copy of it
    chains = {u: fr for u, fr in chains.items() if u not in turned}
    level = {u: [(pi, vertical.turned_region(b, (doc['pages'][pi]['width'], doc['pages'][pi]['height']))) for pi, b in fr[:1]]
             for u, fr in turned.items()}
    running = {pi for pi, p in enumerate(doc['pages']) for b in p['blocks']     # pages with running text
               if b['kind'] == 'text' and b['block_id'] not in noise and b.get('line_count', 1) >= 2 and not b.get('turn')
               and (b['role'] == 'paragraph' or looks_like_body(b))}

    titles = [title_lines(p, noise) for p in doc['pages']]      # texts that keep their place: the lines of a title page
    flowing = [has_running_text(p, noise) for p in doc['pages']]

    def own_place(fr):                            # ... and an area marked by hand where no text runs
        pi, b = fr[0]
        return len(fr) == 1 and doc['pages'][pi].get('type') != 'contents' and \
            (b['block_id'] in titles[pi] and b.get('line_count', 1) <= 2 or bool(b.get('marked')) and not flowing[pi])

    def display_line(pi, b):                      # a title alone on its page: one line in capitals
        return pi not in running and b['role'] == 'paragraph' and b.get('line_count', 1) <= 1 and block_style(b)[1]

    def body_like(pi, b):                         # a paragraph in the text column, not a narrow note beside it
        cols = doc['pages'][pi]['layout'].get('columns') or []
        if b.get('set_apart') or b['role'] != 'paragraph' and not looks_like_body(b):
            return False
        if display_line(pi, b):
            return False
        if not cols:
            return True
        cw = max(c['right'] - c['left'] for c in cols)
        return b['bbox'][2] - b['bbox'][0] >= 0.3 * cw or b.get('line_count', 1) <= 1 and \
            _overlap(b['bbox'][0], b['bbox'][2], cols[0]['left'], cols[-1]['right']) > 0
    body_units = [u for u, fr in chains.items() if not own_place(fr) and all(body_like(pi, b) for pi, b in fr)]
    rows = side_by_side(chains, [u for u in body_units if u in tr])
    beside = {b['unit_id'] for page_rows in rows.values() for row in page_rows for b in row}
    body_units = [u for u in body_units if u not in beside]
    report['reclassified'] = sorted(b['block_id'] for u in body_units for _, b in chains[u] if b['role'] != 'paragraph')
    fixed_units = [u for u in chains if u not in body_units]
    for u in list(body_units):
        if u not in tr:
            keep(chains[u], '%s: no translation; original pixels kept' % u)
            body_units.remove(u)

    kind = body_type([b for u in body_units for _, b in chains[u]], fonts, st, ratios) if body_units else None

    def size_by_hand(u):                          # <h5> in a text: x the size of the running text, as everywhere in it
        return (kind[0] * fonts.heading_scale[headings[u]], kind[0] * HEADING_LEADING) if headings.get(u) and kind else None

    # captions first: one that has to grow into the paragraph under it leaves a floor the body flow starts below
    floors, pushes = {}, {}
    bases = {**caption_bases(doc, {**chains, **level}, tr, fonts, ratios, st), **caption_bases(doc, chains, tr, fonts, ratios, st, 'footnote_or_footer',
                                                                                      {pi for pi, on in enumerate(flowing) if on})}
    entry_type = entry_bases(doc, chains, tr, fonts, ratios)
    # captions of one page share one size: a dry run gives each its fitted size, the page uses the smallest
    page_cap = {}
    for uid in fixed_units:
        if uid in bases and uid in tr:
            res = _fixed_unit(doc, uid, chains[uid], tr[uid]['pl'].strip(), fonts, ratios, st, report, plan['pages'],
                              base=bases[uid], noise=noise, emit=False)
            key = (res['page_index'], chains[uid][0][1]['role'], bases[uid][0])
            page_cap[key] = min(page_cap.get(key, 1e9), res['size_px'])
    centred = {}                                  # block -> the widest its line may be, on its own centre
    for pi, page in enumerate(doc['pages']):
        centred.update(titles[pi])
        centred.update({b['block_id']: b['bbox'][2] - b['bbox'][0] for b in page['blocks'] if b['kind'] == 'text'
                        and b.get('unit_id') and b['block_id'] not in noise and display_line(pi, b)})
    in_row = set()                                # units set together as the one line they were
    lone = {}
    for u in fixed_units:
        pi, b = chains[u][0]
        if u in tr and len(chains[u]) == 1 and b['line_count'] <= 1 and b['role'] != 'caption':
            lone.setdefault(pi, []).append((u, b))
    for pi, units in lone.items():
        page = doc['pages'][pi]
        for group in split_rows(page, units):
            limit = max(b['bbox'][2] for b in page['blocks'] if b['kind'] == 'text' and b.get('unit_id') and b['block_id'] not in noise and not b.get('turn'))
            for u, b, style, upper, size, x, line in _split_row(page, group, tr, fonts, ratios, st, limit) or []:
                r = ratios.get(style, ratios['regular'])
                top = min(g['bbox'][1] for _, g in group)
                plan['pages'][pi]['lines'].append(_plan_line(line, u, b['block_id'], b['role'], style, size, 0.0, x,
                                                             top + (r['cap'] if upper else r['asc']) * size, upper=upper))
                report['units'].append({'unit': u, 'kind': b['role'], 'lines': 1, 'capacity': 1, 'size_px': round(size, 2),
                                        'tracking_px': 0.0, 'tracking_em': 0.0, 'lines_original': 1, 'shrink': 1.0,
                                        'page_index': pi})
                in_row.add(u)
    for uid in fixed_units:
        if uid in in_row:
            continue
        if uid not in tr:
            keep(chains[uid], '%s: no translation; original pixels kept' % uid)
            continue
        cap = page_cap.get((chains[uid][0][0], chains[uid][0][1]['role'], bases[uid][0])) if uid in bases else None
        report['units'].append(_fixed_unit(doc, uid, chains[uid], tr[uid]['pl'].strip(), fonts, ratios, st, report,
                                           plan['pages'], base=bases.get(uid) or entry_type.get(uid), size_cap=cap, noise=noise,
                                           floors=floors, centred=centred.get(chains[uid][0][1]['block_id']), title=own_place(chains[uid]),
                                           by_hand=bool(tr[uid].get('edited')), pushes=pushes, sized=size_by_hand(uid)))
    for page, pp in zip(doc['pages'], plan['pages']):         # the dots last: the number may be a text of its own (``76 bis 80``)
        for first, uid, size, lower in pp.pop('leaders', ()):
            _leader(page, first, pp, uid, size, lower)
    unit_info = {}
    # a paragraph with a size, width ... set by hand: the flow keeps its room with stand-in lines
    framed = [u for u in body_units if any(k in st['blocks'].get(b['block_id'], {}) for _, b in chains[u] for k in FRAME_KEYS)]
    body_ids = {b['block_id'] for u in body_units for _, b in chains[u]}
    if body_units:
        def framed_unit(u, kind, pages=None, at=None):
            return _framed_unit(doc, u, chains[u], tr[u]['pl'].strip(), fonts, ratios, st, kind, body_ids, noise, pages, at)
        running_text = flow.Flow(doc, tr, fonts, st, chains, body_units, ratios, report, kind, plan['pages'], feet=pushes, floors=floors,
                                 framed={u: framed_unit for u in framed}, rows=rows)
        running_text.run(unit_info)
        report['units'].extend(unit_info[u] for u in running_text.units if u in unit_info and u not in framed)
    for u in framed:                              # in the size the running text of its page got
        at = next((pp['body'] for pp in plan['pages'] if pp['body'] and any(ln['unit'] == u for ln in pp['lines'])), None)
        report['units'].append(framed_unit(u, (at['size_px'], at['tracking_em'], kind[2]) if at else kind, plan['pages']))
    by_hand = {b for b, a in st['blocks'].items() if a.get('dx') or a.get('dy')}
    for page, pp in zip(doc['pages'], plan['pages']):
        if page.get('type') != 'contents':
            footnotes.make_space(page, pp, by_hand)
    for u, fr in turned.items():
        if u in tr:
            report['units'].append(_turned_unit(doc, u, fr, tr[u]['pl'].strip(), fonts, ratios, st, report, plan['pages'], bases.get(u),
                                                noise, bool(tr[u].get('edited'))))
        else:
            keep(fr, '%s: no translation; original pixels kept' % u)
    plan['flow_units'] = list(body_units)
    plan['added'] = running_text.added if body_units else []
    listflow.arrange(doc, plan, st, noise)
    for pp in plan['pages']:
        pp.pop('grown', None)
    moves.place(doc, plan, st['blocks'], {int(k): v for k, v in st['pages'].items()})     # blocks moved by hand
    checks, summary = check_plan(doc, plan)
    report['checks'], report['check_summary'] = checks, summary
    for c in checks:
        if c['kind'] in ('collision', 'caption'):
            report['warnings'].append('page %s: %s' % (c['page'], c['detail']))
    for pg in plan['pages']:
        if pg['body']:
            b = pg['body']
            report['pages'].append({'page': pg['page'], 'body_lines_used': b['used'], 'body_lines_capacity': b['slots'],
                                    'blank': b['blank'], 'size_px': b['size_px'], 'tracking_em': b['tracking_em'],
                                    'delayed': b['delayed']})
    return plan
