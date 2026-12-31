#!/usr/bin/env python3
"""Stage 4: link paragraphs across page breaks and build translation units.

Input: one or more Stage 3 JSON files, in book order (page order inside each
file is kept; files are concatenated).  A paragraph that runs over a page (or
spread) boundary is one sentence flow, so it must be translated as one unit.

For every page the last and the first *body paragraph* are the only candidates:

* the earlier one must not end a sentence (no ``. ! ? : ;`` or closing quote
  after trimming), or must end in a hyphen;
* the later one must start with a lower-case letter, or the earlier one must
  end in a hyphen, or the text plainly runs on: a last line as full as the
  column, the same type size, and no heading between the two (``runs_on``;
  German nouns start with a capital).

Hyphen handling when joining (``dehyphenate``), applied inside units as well as
across page breaks:

* ``Spitz-`` + ``bogen``            -> ``Spitzbogen`` (hyphen removed);
* ``Gra-`` + ``Nit`` (upper case)   -> ``Gra-Nit`` kept without space;
* ``Werk-`` + ``und Form-``         -> ``Werk- und Form-`` (suspended compound:
  next word is und/oder/bzw/sowie/noch, hyphen kept, space inserted).

Every join that touched a hyphen is recorded in ``joins`` for audit.

Output (``units.json``): ``units`` (id, text, source object ids, pages,
``dehyphenated`` flag) plus ``pages`` with ``continues_from`` / ``continues_to``
on the linked paragraphs.  Illustration-associated text is excluded; captions
are separate units.
"""
import argparse
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor

import areas
import log
import note_marks
import note_match
import readable as RD
from captions import FIGURE_NUMBER
from reading_order import same_line_order
from pathlib import Path

CONJ = {'und', 'oder', 'bzw', 'bzw.', 'sowie', 'noch'}
SENTENCE_END = tuple('.!?:;') + ('»', '“', '"', "'")


def ends_hyphen(t):
    return t.rstrip().endswith(('-', '‐', '¬'))


# a note mark after the end of a sentence, as OCR reads it: ``Urkunden.*``, ``Reisse.”``, ``führte.‘``, ``Grab.12``
NOTE_MARK = re.compile('(?<=[.!?:;»“"])[*\'’‘”°\u00b9\u00b2\u00b3\u2070-\u2079\\d)]{1,4}$')


def ends_sentence(t):
    t = t.rstrip().rstrip(')]')
    return NOTE_MARK.sub('', t).endswith(SENTENCE_END)


def join_pair(a, b):
    """Join text ``a`` (ending in a hyphen) with ``b``. Returns (text, rule)."""
    a = a.rstrip(); b = b.lstrip()
    stem = a[:-1]
    first = re.match(r"[^\W\d_]+\.?", b)
    word = first.group(0).lower() if first else ''
    if word in CONJ:
        return a + ' ' + b, 'suspended_compound'
    if b[:1].isupper():
        return a + b, 'kept_hyphen_uppercase'
    return stem + b, 'removed_hyphen'


def dehyphenate(lines):
    """Join OCR lines of one paragraph into text. Returns (text, joins)."""
    text = ''; joins = []
    for ln in lines:
        t = ln.strip()
        if not text:
            text = t; continue
        if ends_hyphen(text):
            text, rule = join_pair(text, t)
            joins.append({'rule': rule})
        else:
            text += ' ' + t
    return text, joins


# ---------------------------------------------------------------- OCR region errors
def junk_line(line, width):
    """A stray mark read as a line (``)``, ``5``, ``Ef`` from a margin mark): narrower than 12 % of its region and at
    most 2 letters or digits.  Such lines are left out of the unit text (``unit_lines``); ``pageindex.replay`` uses the
    same rule, so word positions stay exact."""
    box = line.get('bbox')
    if not box or not width:
        return False
    return (box[2] - box[0]) < 0.12 * width and sum(c.isalnum() for c in line.get('text', '')) <= 2


def region_width(r):
    return (r['bbox'][2] - r['bbox'][0]) if r.get('bbox') else 0


def unit_lines(r):
    """The lines of a region that go into its unit text (stray marks left out)."""
    w = region_width(r)
    return [ln for ln in r.get('lines', []) if not junk_line(ln, w)]


def clean_text(r):
    return ' '.join(ln['text'] for ln in unit_lines(r)) if r.get('lines') else r.get('text', '')


def _at_edge(r, page):
    """The region touches the left or the right edge of the page (within 2 % of its width)."""
    w = page.get('width')
    return bool(w) and (r['bbox'][0] <= .02 * w or r['bbox'][2] >= .98 * w)


def mark_noise(page, lex=None):
    """Regions that are scan noise, not text: fewer than 3 letters once stray marks are removed (``|``, ``N``, a
    figure or page number), or a "paragraph" narrower than a quarter of the page's widest paragraph without a readable word or at
    the edge of the page (a strip of the facing one).  They get ``translation_status: exclude`` (``exclude_reason: noise``): no unit, nothing to translate;
    the renderer keeps their pixels inside the text column and drops them outside.

    Then regions with not one readable word (``readable.unreadable``: dirt, paper texture, a blank page's speckle read
    as ``Se Sa EEE``) get ``exclude_reason: unreadable``.  A page whose text regions are all excluded is blank or
    unreadable (``page['no_readable_text']``).  Illustrations are not text regions and are never touched."""
    paras = [r for r in page['regions'] if r.get('type') == 'paragraph' and r.get('translation_status') == 'translate']
    widest = max((region_width(r) for r in paras), default=0)
    for r in page['regions']:
        if r.get('translation_status') != 'translate':
            continue
        letters = sum(c.isalpha() for c in clean_text(r))
        if (r.get('page_ref') or r.get('marked')) and letters:   # an entry of a table of contents, a marked area: however short
            continue
        narrow = r.get('type') == 'paragraph' and widest and region_width(r) < 0.25 * widest
        if narrow and RD.judgeable(r) and not _at_edge(r, page):   # a short title that was read well is text
            lex = lex if lex is not None else RD.lexicon()
            narrow = RD.unreadable(r, lex)
        if letters < 3 or narrow:
            r['translation_status'] = 'exclude'
            r['exclude_reason'] = 'noise'
    where = ('scan %s page %s' % (page['input_index'], page.get('page'))) if page.get('input_index') else \
        'page %s' % page.get('page')
    texts = [r for r in page['regions'] if r.get('lines')]
    judged = [r for r in texts if r.get('translation_status') == 'translate' and not r.get('page_ref')
              and not r.get('marked') and RD.judgeable(r)]
    if judged:
        lex = lex if lex is not None else RD.lexicon()
        dropped = 0
        for r in judged:
            if RD.unreadable(r, lex):
                r['translation_status'] = 'exclude'
                r['exclude_reason'] = 'unreadable'
                dropped += 1
        if dropped:
            log.info('stage4', '%s: %d region(s) without a readable word excluded' % (where, dropped))
    if texts and not any(r.get('translation_status') == 'translate' for r in texts):
        page['no_readable_text'] = True
        log.info('stage4', '%s: no readable text, treated as blank' % where)
    return page


def _glyph(r):
    g = [ln.get('glyph_height') for ln in r.get('lines', []) if ln.get('glyph_height')]
    return sorted(g)[len(g) // 2] if g else None


def body_glyph(pages):
    """Median glyph height of the book's body paragraphs (None when unknown)."""
    g = [_glyph(r) for p in pages for r in p['regions'] if r.get('type') == 'paragraph' and _glyph(r)]
    return sorted(g)[len(g) // 2] if g else None


def body_paragraphs(page, gh=None):
    """The page's body paragraphs in reading order (column, then top).  A *caption* of 4 lines or more at body size
    (``gh``: the book's body glyph height) counts as body text: stage 2 sometimes takes the text under a plate for its
    caption, and the paragraph flowing into it must be linked (the renderer sets it as body text as well).  Text marked by
    hand on a picture, or marked as a caption, is none: the text before it goes on after it."""
    pictures = page.get('illustrations') or []
    def body(r):
        if r.get('translation_status') != 'translate' or areas.set_apart(r, pictures):
            return False
        if r['type'] == 'paragraph':
            return True
        g = _glyph(r)
        return r['type'] == 'caption' and len(r.get('lines', [])) >= 4 and gh and g and g >= 0.9 * gh
    return sorted([r for r in page['regions'] if body(r)], key=lambda r: (r['bbox'][0] // 200, r['bbox'][1]))


def last_line_full(r, right=None):
    """The region's last text line reaches the right edge of the column (``right``; default the region's widest line),
    within 6 % of the width: in this book a paragraph ends with a short line, so a full last line means the paragraph
    goes on."""
    ls = unit_lines(r)
    if len(ls) < 1 or not ls[-1].get('bbox'):
        return False
    edge = right if right is not None else max(ln['bbox'][2] for ln in ls if ln.get('bbox'))
    return edge - ls[-1]['bbox'][2] <= 0.06 * max(region_width(r), 1)


LABEL = re.compile(r'[^\W\d_][\w.-]{2,}(?: [\w.-]+)?: ')      # ``Druck: Verlag ...``: an entry of its own


def _one_size(a, b):
    """The two texts are not of plainly different sizes (a title and the small line under it)."""
    g, h = _glyph(a), _glyph(b)
    return not g or not h or 0.7 <= g / h <= 1.43


def _own_entry(text):
    """The text opens with a label (a capital, a word or two, a colon), as the lines of an imprint do."""
    return text[:1].isupper() and LABEL.match(text) is not None


def continues(prev, nxt, same_page=False, right=None):
    """``nxt`` continues the paragraph ``prev``: ``prev`` ends in a hyphen, or does not end a sentence and ``nxt``
    starts with a small letter.  On one page (``same_page``: a paragraph stage 2 split, e.g. at a margin mark) a full
    last line of ``prev`` is enough too: German nouns start with a capital, so the small-letter test alone misses
    ``... mit tiefen`` / ``Hohlkehlen ab``.  Across pages the full last line counts only with the other signs of
    ``runs_on``."""
    p = clean_text(prev).rstrip(); n = clean_text(nxt).lstrip()
    if not p or not n:
        return False
    if ends_hyphen(p):
        return not (n[:1].isdigit() and p.rstrip('-\u2010\u00ac')[-1:].isalpha())         # no word goes on with a number
    return (not ends_sentence(p)) and (n[:1].islower() or (same_page and last_line_full(prev, right) and not _own_entry(n)
                                                                 and _one_size(prev, nxt)))


def _names_picture(r, page):
    """The heading stands close under or beside a picture: it names that, and the text of the page before may go on below."""
    x1, y1, x2, y2 = r['bbox']
    near = 2.2 * (_glyph(r) or 14)
    for q in page['regions']:
        if q.get('type') == 'illustration' and q['bbox'][1] < y1:
            a, b, c, d = q['bbox']
            if max(a - x2, x1 - c) <= near and y1 - d <= near:
                return True
    return False


def runs_on(prev, nxt, page, right=None):
    """The last paragraph of a page goes on with ``nxt``, the first of a later page (``page``), although ``nxt`` starts
    with a capital: the sentence is not finished, the last line is full, both are set in the same size, and nothing on
    the new page speaks for a new start - no heading above ``nxt``, no first-line indent, no entry that opens with a word
    in capitals (``BEUTHEN. Wiederholte Beratungen``) or with a label (``Druck: ...``).  ``right``: the edge of the column, None
    when no other line of that size shows where it is (a line alone on a title page): then nothing can be said."""
    p = clean_text(prev).rstrip(); n = clean_text(nxt).lstrip()
    if not p or not n or ends_sentence(p) or right is None or not last_line_full(prev, right) or _own_entry(n):
        return False
    if sum(c.isalpha() for c in p) < 20:
        return False
    a, b = _glyph(prev), _glyph(nxt)
    if a and b and not 0.88 <= a / b <= 1.14:
        return False
    first = re.match(r'[^\W\d_]+', n)
    if first and len(first.group(0)) >= 3 and first.group(0).isupper():
        return False
    ls = unit_lines(nxt)
    if len(ls) >= 3 and ls[0]['bbox'][0] - min(ln['bbox'][0] for ln in ls[1:]) > 0.8 * (b or 14):
        return False
    top = nxt['bbox'][1]
    return not any(r['type'] == 'heading' and r.get('translation_status') == 'translate' and r['bbox'][1] < top and not _names_picture(r, page)
                   for r in page['regions'])


def text_edge(r, paras):
    """The right edge of the text column of ``r``, from the lines of its size in its column (``paras``: the page's body
    paragraphs); None when ``r`` is a single line and there is no other."""
    g = _glyph(r)
    alike = [q for q in paras if _same_column(r, q) and (not g or not _glyph(q) or 0.88 <= _glyph(q) / g <= 1.14)]
    return max(q['bbox'][2] for q in alike) if sum(len(unit_lines(q)) for q in alike) > 1 else None


def note_under(r, page):
    """A note without a mark of its own stands directly under ``r``, at the leading of its lines: the end of ``r`` is the
    start of that note, not text that goes on over the page."""
    return any(q['type'] == 'footnote_or_footer' and q.get('lines') and 0 <= q['bbox'][1] - r['bbox'][3] < 0.6 * (_glyph(r) or 14)
               and re.match(r'\s*[^\W\d_]', clean_text(q)) for q in page['regions'])


def missing_scans(pages):
    """Pages (by ``id``) before which scans are missing: the number in the scan's file name (``page['scan']``) jumps by
    more than it usually does.  Only a small first letter then shows that a sentence goes on."""
    nums = []
    for page in pages:
        m = re.search(r'(\d+)\D*$', str(page.get('scan') or ''))
        if m and (not nums or nums[-1][2] != page['scan']):
            nums.append((int(m.group(1)), id(page), page['scan']))
    steps = [b[0] - a[0] for a, b in zip(nums, nums[1:])]
    usual = max(1, sorted(steps)[len(steps) // 2]) if len(steps) > 2 else 1
    return {b[1] for a, b in zip(nums, nums[1:]) if b[0] - a[0] > usual or b[0] < a[0]}


def _same_column(a, b):
    """``b`` stands in the column of ``a``: they share most of the width of the narrower one (a paragraph goes on beside
    a picture in a narrower column)."""
    ax1, _, ax2, _ = a['bbox']; bx1, _, bx2, _ = b['bbox']
    return min(ax2, bx2) - max(ax1, bx1) >= 0.5 * max(1, min(ax2 - ax1, bx2 - bx1))




def captions_on_plates(page, gh):
    """On a page of pictures without body text stage 2 takes the captions' size for the size of the text, and a longer
    caption becomes a paragraph.  With the size of the book's text (``gh``) it is recognised: much smaller, on a page
    with a picture, and opening with a figure number and a word in capitals."""
    if not gh or not any(r['type'] == 'illustration' for r in page['regions']):
        return
    for r in page['regions']:
        g = _glyph(r)
        if r['type'] == 'paragraph' and not r.get('marked') and g and g < 0.75 * gh and FIGURE_NUMBER.match(clean_text(r).lstrip()):
            r['type'] = 'caption'
            r['classification_reason'] = 'figure number, much smaller than the text of the book'


def link_pages(pages):
    """Mark noise regions, then set continues_from / continues_to (object ids): between the last body paragraph of a
    page and the first of the next, and between consecutive body paragraphs of one column on a page (a paragraph that
    stage 2 split, e.g. at a margin mark)."""
    prev, prev_right, under = None, None, False
    for page in pages:
        page['regions'] = same_line_order(page['regions'])   # a run-in heading before the text to its right
        mark_noise(page)
    gh = body_glyph(pages)
    gaps, gap = missing_scans(pages), False
    for page in pages:
        gap |= id(page) in gaps
        captions_on_plates(page, gh)
        paras = body_paragraphs(page, gh)
        if not paras:
            continue
        col_right = {id(r): max(q['bbox'][2] for q in paras if _same_column(r, q)) for r in paras}
        for a, b in zip(paras, paras[1:]):
            if a.get('marked') or b.get('marked'):          # an area marked by hand is a paragraph of its own
                continue
            if _same_column(a, b) and not b.get('continues_from') and \
                    continues(a, b, same_page=True, right=col_right[id(a)]):
                a['continues_to'] = b['object_id']
                b['continues_from'] = a['object_id']
        first = paras[0]
        if prev is not None and (
                continues(prev, first) or (not gap and not under and runs_on(prev, first, page, prev_right))):
            prev['continues_to'] = first['object_id']
            first['continues_from'] = prev['object_id']
        prev, prev_right, gap = paras[-1], text_edge(paras[-1], paras), False
        under = note_under(prev, page)
    return pages


def build_units(pages):
    units = []; chain_of = {}
    seq = [(p, r) for p in pages for r in p['regions']]
    # chains of linked paragraphs
    chain = None
    for page, r in seq:
        if r.get('translation_status') != 'translate':
            continue
        if r.get('continues_from') in chain_of:
            chain = chain_of[r['continues_from']]
            chain['parts'].append((page, r)); chain_of[r['object_id']] = chain; continue
        chain = {'parts': [(page, r)]}
        chain_of[r['object_id']] = chain
        units.append(chain)
    out = []
    for i, c in enumerate(units, 1):
        text = ''; joins = []
        for k, (page, r) in enumerate(c['parts']):
            t, j = dehyphenate([l['text'] for l in unit_lines(r)])
            joins += j
            if k == 0:
                text = t
            elif ends_hyphen(text):
                text, rule = join_pair(text, t)
                joins.append({'rule': rule, 'across_page': True, 'page': page['page'], 'input_index': page['input_index']})
            else:
                text += ' ' + t
        r0 = c['parts'][0][1]
        out.append({'unit_id': 'u%04d' % i, 'type': r0['type'], 'text': text,
                    'source_object_ids': [r['object_id'] for _, r in c['parts']],
                    'pages': sorted({(p['input_index'], p['page']) for p, _ in c['parts']}),
                    'joins': joins, 'dehyphenated': bool(joins)})
    return out


def unfinished(note, rest, same_page):
    """A footnote goes on in ``rest``, a piece without a number under it or at the foot of the next page."""
    return continues(note, rest, same_page) or clean_text(rest).lstrip()[:1].islower() or last_line_full(note)


def raised_signs(files):
    """Per page of the stage 3 ``files`` its raised signs (``note_marks``); several scans at a time."""
    todo = [f for f in files if (Path(f).parent.parent / 's1').is_dir()]
    if not todo:
        return {}
    if len(todo) < 3:
        return dict(zip(map(str, todo), map(note_marks.read_scan, todo)))
    with ProcessPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
        return dict(zip(map(str, todo), pool.map(note_marks.read_scan, todo)))


def scan_name(path):
    """The scan a Stage 3 file belongs to: ``.../stages/<scan>/s3/page_structure_stage3.json`` -> ``<scan>``."""
    path = Path(path)
    return path.parent.parent.name if path.parent.name == 's3' else path.stem


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+', type=Path, help='stage3 JSON files, in book order')
    ap.add_argument('-o', '--output', type=Path, default=Path('stage4_out'))
    ap.add_argument('--index', help='the number of each input among the scans of the book, e.g. 1,2,4 when the third is left '
                                    'out (default 1,2,3...): the block ids start with it, so they stay the same')
    a = ap.parse_args()
    pages = []
    index = [int(x) for x in a.index.split(',')] if a.index else list(range(1, len(a.inputs) + 1))
    if len(index) != len(a.inputs):
        ap.error('--index: %d numbers for %d files' % (len(index), len(a.inputs)))
    signs, raised = [], raised_signs(a.inputs)
    for k, f in zip(index, a.inputs):
        for pg in json.loads(f.read_text(encoding='utf-8'))['pages']:
            # page numbers and object ids restart in every input file: make them unique
            for r in pg['regions']:
                if r.get('object_id'):
                    r['object_id'] = 's%d-%s' % (k, r['object_id'])
            pg['input_index'] = k
            pg['scan'] = scan_name(f)
            pages.append(pg)
            signs.append([dict(g, region='s%d-%s' % (k, g['region'])) for g in raised.get(str(f), {}).get(pg['page'], [])])
    lex = RD.lexicon() if any(signs) else None
    known = (lambda w: lex.known(re.sub(r'^.*[^\w-]', '', w))) if lex else None
    notes = note_match.apply(pages, signs, unfinished, known)
    log.info('stage4','linking paragraphs across %d pages' % len(pages))
    link_pages(pages)
    for pg in pages:
        for r in pg['regions']:
            if r.get('continues_to'):
                log.info('stage4','  paragraph %s continues on the next page in %s' % (r['object_id'],r['continues_to']))
    units = build_units(pages)
    log.info('stage4','%d translation units, %d with dehyphenation joins' % (len(units),sum(u['dehyphenated'] for u in units)))
    a.output.mkdir(parents=True, exist_ok=True)
    doc = {'schema_version': '0.4.0', 'stage': 'stage4_units',
           'inputs': [str(f) for f in a.inputs], 'units': units, 'pages': pages, **({'notes': note_match.summary(notes, pages)} if notes['notes'] else {})}
    (a.output / 'units.json').write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding='utf-8')
    for u in units:
        if len(u['source_object_ids']) > 1 or u['joins']:
            print(u['unit_id'], u['pages'], [j['rule'] for j in u['joins']], repr(u['text'][:70]))
    print(len(units), 'units')


if __name__ == '__main__':
    main()
