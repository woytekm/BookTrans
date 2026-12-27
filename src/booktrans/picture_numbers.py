"""The numbers of the pictures, checked over the whole book (no GUI, no project: pure functions on a ``document.json``).

Captions are numbered 1, 2, 3 ... through a book.  That says more than any one page can:

* a number that is out of order while exactly one number is missing at its place was misread (``65`` between 62 and 64 is
  63): ``repairs``, applied by the OCR correction like any other automatic change;
* a number that is missing means a caption that was not found, or one whose number was not read;
* a picture without a caption on a page without any, in a book that has captions under its pictures, is suspicious even
  without numbers.

The last two are only reported (``checks``: the render window lists them with the other checks of a page); nothing is guessed.
A scan with such a picture is offered for a new reading when it was read before the program looked again under pictures
(``suspects``, ``spreads.outdated_why``).
"""
import re
from pathlib import Path

from captions import begins, under_picture

WORD = r'(Abb|Bild|Fig|Taf)[a-zäöü]*\b\.?\s*'
MORE = r'(?:\s*(?:,|u\.|und|bis|[-–—])\s*\d{1,3}\b(?!\s*[:/]))*'
NAMED = re.compile(WORD + r'(\d{1,3})\b(' + MORE + ')')
PLAIN = re.compile(r'\W{0,2}(\d{1,3})\.?\s+(?=[A-ZÄÖÜ(])')
MIN_SERIES = 5            # fewer numbered captions say nothing about an order
IN_ORDER = .7             # ... nor do captions of which fewer than this share are in order
MIN_PICTURE = 100         # px of the working page: a smaller one is an ornament
CAPTIONED = .7            # a book has captions under its pictures when this share of the pages with pictures has one


def numbers(text):
    """(series, numbers of a caption in rising order, place of the first in the text).  ``Abb. 25. ... Abb. 26 u. 27. ...`` -> 25,
    26, 27; a next number that opens a sentence counts, too (``Abb. 5 u. 6. ...; 7. Scheune ...``).  None for a caption without a
    number."""
    at = 0
    for line in text.split('\n')[:2]:             # (a scrap of the picture can be read before it)
        if begins(line):
            break
        at += len(line) + 1
    else:
        at = 0
    m = NAMED.match(text, len(text[at:]) - len(text[at:].lstrip()) + at)
    if m is None:
        m = PLAIN.match(text, at)
        if not m:
            return None
        series, start, out, end = '', m.start(1), [int(m.group(1))], m.end()
    else:
        series, start, out, end = m.group(1), m.start(2), [int(m.group(2))], m.start(3)
    for n in re.finditer(r'(,|u\.|und|bis|[-–—])\s*(\d{1,3})\b(?!\s*[:/])', m.group(3)) if series else ():
        v = int(n.group(2))
        out += range(out[-1] + 1, v + 1) if n.group(1) in ('bis', '-', '–', '—') and v <= out[-1] + 12 else [v] if v > out[-1] else []
    for n in re.finditer(r'(?:' + WORD + r')?(?<!\d)(\d{1,3})(' + MORE + r')(\.?\s+[A-ZÄÖÜ(])?', text[end:]):
        v, named = int(n.group(2)), bool(n.group(1))
        if v == out[-1] + 1 and (named or n.group(4)):
            out.append(v)
            out += [w for w in map(int, re.findall(r'\d+', n.group(3))) if out[-1] < w <= out[-1] + 3]
    return series, out, start


def captions_of(page):
    """The caption blocks of a page in reading order, with short texts right under a picture that begin like one."""
    figs = [b['bbox'] for b in page['blocks'] if b['kind'] == 'figure']
    return [b for b in page['blocks'] if b['kind'] == 'text' and b.get('unit_id') and (
        b.get('role') == 'caption' or b.get('role') in ('paragraph', 'heading') and b.get('line_count', 1) <= 4
        and begins(b.get('text') or '') and any(under_picture(b['bbox'], f) for f in figs))]


def _rising(values):
    """Indices of the longest strictly rising run through ``values``."""
    best = []                                     # per index: (length, index before)
    for i, v in enumerate(values):
        prev = max(((best[j][0], -i + j, j) for j in range(i) if values[j] < v), default=(0, 0, None))
        best.append((prev[0] + 1, prev[2]))
    i = max(range(len(values)), key=lambda k: best[k][0], default=None)
    out = []
    while i is not None:
        out.append(i)
        i = best[i][1]
    return out[::-1]


def _alike(a, b):
    a, b = str(a), str(b)
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def _scans_missing(doc):
    """Indices of the pages before which scans are missing."""
    from stage4 import missing_scans
    pages = [{'scan': Path(str(p.get('source_tiff') or '')).stem} for p in doc['pages']]
    gaps = missing_scans(pages)
    return {i for i, p in enumerate(pages) if id(p) in gaps}


def survey(doc):
    """-> ``{'repairs': [{block, unit, before, after, start}], 'missing': [{number, first, last}]}``.  ``first``, ``last``: indices of
    the pages between whose captions the number is missing (both may hold it)."""
    series = {}
    for pi, page in enumerate(doc['pages']):
        if page.get('type') == 'contents':
            continue
        for b in captions_of(page):
            got = numbers(b.get('text') or '')
            if got and got[1]:
                series.setdefault(got[0], []).append({'page': pi, 'block': b, 'numbers': got[1], 'start': got[2]})
    repairs, missing = [], []
    gaps = _scans_missing(doc) if series else set()
    for found in series.values():
        run = _rising([e['numbers'][0] for e in found])
        if len(run) < MIN_SERIES or len(run) < IN_ORDER * len(found):
            continue
        known = {n for i in run for n in found[i]['numbers']}
        if min(known) <= MIN_SERIES:
            run = [None] + run                    # the book begins with 1
        for i, j in zip(run, run[1:]):
            a = found[i] if i is not None else {'page': 0, 'numbers': [0]}
            b = found[j]
            lost = [n for n in range(max(a['numbers']) + 1, b['numbers'][0]) if n not in known]
            odd = [found[k] for k in range((-1 if i is None else i) + 1, j)]
            if lost and len(odd) == len(lost) and all(
                    len(o['numbers']) == 1 and _alike(o['numbers'][0], n) and o['numbers'][0] not in (a['numbers'][-1], b['numbers'][0])
                    for o, n in zip(odd, lost)):
                repairs += [{'block': o['block']['block_id'], 'unit': o['block']['unit_id'], 'before': str(o['numbers'][0]), 'after': str(n),
                             'start': o['start']} for o, n in zip(odd, lost)]
                continue
            if any(a['page'] < g <= b['page'] for g in gaps):
                continue                          # its page was not scanned
            missing += [{'number': n, 'first': a['page'], 'last': b['page']} for n in lost]
    return {'repairs': repairs, 'missing': missing}


def _pictures(page):
    return [b for b in page['blocks'] if b['kind'] == 'figure' and b.get('role') == 'illustration' and b.get('detector') != 'marked'
            and min(b['bbox'][2] - b['bbox'][0], b['bbox'][3] - b['bbox'][1]) >= MIN_PICTURE]


def pages_caps(pages, pi):
    """The numbered captions of page ``pi``."""
    return [b for i, _, caps in pages if i == pi for b in caps if numbers(b.get('text') or '')]


def bare_pages(doc):
    """{page index: its first picture}: pages with pictures and no caption at all, in a book that has captions under its
    pictures; the title pages before its first caption and what follows the last do not count."""
    pages = [(pi, _pictures(p), captions_of(p)) for pi, p in enumerate(doc['pages']) if p.get('type') != 'contents']
    with_one = [pi for pi, figs, caps in pages if figs and caps]
    counted = [pi for pi, figs, caps in pages if figs and any(numbers(b.get('text') or '') for b in caps)]
    if len(counted) >= MIN_SERIES:
        first = next((pi for pi in counted if any(numbers(b.get('text') or '')[1][0] <= MIN_SERIES for b in pages_caps(pages, pi))), counted[0])
        with_one = [pi for pi in with_one if pi >= first]
    inside = [(pi, figs, caps) for pi, figs, caps in pages if figs and with_one and with_one[0] <= pi <= with_one[-1]]
    if len(with_one) < MIN_SERIES or len(with_one) < CAPTIONED * len(inside):
        return {}
    return {pi: figs[0] for pi, figs, caps in inside if not caps}


def _uncaptioned(page):
    """The first picture of a page none of whose captions stands under, over or beside it."""
    caps = [b['bbox'] for b in captions_of(page)]
    return next((f for f in _pictures(page) if not f.get('captions') and not any(under_picture(c, f['bbox']) for c in caps)), None)


def findings(doc):
    """What a human should look at: ``[{index, block, detail, bare}]`` (page index, block to select, what is wrong; ``bare``: a
    picture whose caption may have been missed, so that a new reading can find it)."""
    pages, out, bare = doc['pages'], [], bare_pages(doc)
    told, nowhere = {}, {}
    missing = survey(doc)['missing']
    for m in missing:
        here = range(m['first'], m['last'] + 1)
        place = [pi for pi in here if pi in bare]
        if len(place) < sum((o['first'], o['last']) == (m['first'], m['last']) for o in missing):       # beside one that has its caption
            place = [pi for pi in here if pi in bare or _uncaptioned(pages[pi]) is not None]
        if place:
            for pi in place:
                told.setdefault(pi, []).append(m['number'])
            continue
        plain = next(((pi, b) for pi in here for b in captions_of(pages[pi])
                      if b['role'] == 'caption' and not b.get('marked') and numbers(b.get('text') or '') is None), None)
        if plain:
            out.append({'index': plain[0], 'block': plain[1]['block_id'], 'bare': False,
                        'detail': 'caption without a number: %d is missing here' % m['number']})
        else:
            nowhere.setdefault((m['first'], m['last']), []).append(str(m['number']))
    for (i, j), lost in nowhere.items():
        a, b = pages[i]['page'], pages[j]['page']
        out.append({'index': i, 'block': None, 'bare': False, 'detail': 'picture number %s was found nowhere %s' % (
            ', '.join(lost), 'on this page' if a == b else 'between page %s and page %s' % (a, b))})
    for pi in sorted(set(bare) | set(told)):
        fig = bare.get(pi) or _uncaptioned(pages[pi])
        lost = told.get(pi)
        out.append({'index': pi, 'block': fig['block_id'], 'bare': True, 'detail': 'picture without a caption' + (
            ' (missing about here: %s)' % ', '.join(map(str, lost)) if lost else '')})
    return sorted(out, key=lambda c: c['index'])


def checks(doc):
    """``findings`` as checks of the layout report (``layout.check_plan``)."""
    return [{'page': doc['pages'][c['index']]['page'], 'kind': 'caption', 'unit': None, 'block': c['block'], 'with': None,
             'detail': c['detail']} for c in findings(doc)]


def suspects(doc):
    """The scans (file name without its ending) with a picture whose caption may have been missed."""
    return {Path(str(doc['pages'][c['index']].get('source_tiff') or '')).stem for c in findings(doc) if c['bare']} - {''}
