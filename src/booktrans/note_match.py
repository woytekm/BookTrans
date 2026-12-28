"""Footnotes and their numbers, over the whole book (stage 4).

``note_marks.py`` finds raised signs and says how much each looks like which digit.  A single sign proves little; the numbers of a
book do: notes are counted 1, 2, 3 - through a chapter or on every page anew - and the number at the foot stands once more in
the text above.  ``match`` finds the most likely series (``series``), ties every note to its mark in the text (``tie``), and
``apply`` puts the result into the pages:

* the numbers replace what the OCR read in their place (``Idzikowski"`` -> ``Idzikowski¹⁶``), in the text and at the foot;
* every note is a region of its own, also when it was read as a paragraph or as a part of the note above;
* a note that goes on at the foot of the next page is linked to its beginning, so that it is translated as one text.

A book without numbered notes is left as it is.  What stays open - a note without a mark, a mark without a note - is
reported (``open`` in the result; ``checks`` for the render window)."""
import math
import re

import footnotes
import log

FLOOR = 1e-4               # no sign is so clear that a digit is impossible
SURE = .9
LEAST_TIED = .5            # fewer notes than this share with a mark in the text: these are no notes
NOTE = 'footnote_or_footer'
LEAST_KNOWN = .5           # fewer of the clear raised numbers of a book than this belong to notes: they are something else
NONE = 10


# ------------------------------------------------------------------ what the numbers are
def read_as(group):
    """The number a group shows and how sure that is, or (None, 0)."""
    best = [max(range(11), key=p.__getitem__) for p in group['probs']]
    if NONE in best or best[0] == 0 or len(best) > 3:
        return None, 0.
    return int(''.join(map(str, best))), min(p[d] for p, d in zip(group['probs'], best))


def cost(group, n):
    """How badly a group fits the number ``n`` (0: surely it).  None: it has not enough signs."""
    s, probs = str(n), group['probs']
    if len(probs) < len(s):
        return None
    lead, own = probs[:len(probs) - len(s)], probs[len(probs) - len(s):]
    return -sum(math.log(max(p[int(d)], FLOOR)) for p, d in zip(own, s)) - sum(math.log(max(p[NONE], FLOOR)) for p in lead)


def step(last, n, new_page):
    """How unusual ``n`` is after ``last``."""
    if n == last + 1:
        return 0.
    if n == 1:
        return 1. if new_page else 4.
    return 4. if n == last else min(5., 2 + .5 * (n - last)) if n > last else 6.


def series(starts):
    """``[(page index, group)]`` at the beginning of lines -> their numbers (None: not a note), the most likely series."""
    best = {0: (0., ())}                       # last number -> (cost, numbers so far)
    page_of = {0: None}
    for page, g in starts:
        shown, sure = read_as(g)
        new = {}
        for last, (c, path) in best.items():
            other = c + 5.
            if last not in new or other < new[last][0]:
                new[last] = (other, path + (None,), page_of.get(last))
            for n in {shown, last + 1, 1} - {None}:
                e = cost(g, n)
                if e is None or e > 9 and n != shown:
                    continue
                v = c + e + step(last, n, page_of.get(last) != page)
                if n not in new or v < new[n][0]:
                    new[n] = (v, path + (n,), page)
        keep = sorted(new.items(), key=lambda kv: kv[1][0])[:40]
        best = {n: v[:2] for n, v in keep}
        page_of = {n: v[2] for n, v in keep}
    return list(min(best.values(), key=lambda v: v[0])[1]) if starts else []


def above(group, note):
    """A mark stands above its note on the page, or in another column."""
    a, b = group['box'], note['box']
    return a[3] <= b[1] + 2 or group['region'] != note['region'] and abs(a[0] - b[0]) > 40 * note['xh']


def tie(notes, groups, fits=None):
    """The marks of the notes of one page: ``notes`` numbers in order, ``groups`` raised signs in the text in reading order
    -> {index in notes: index in groups}: the best pairs that keep the order."""
    free = 4.6                                 # a note stays without a mark rather than take a sign less likely than 1 %
    n, m = len(notes), len(groups)
    table = [[(0., ())] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        table[i][0] = (i * free, ())
        for j in range(1, m + 1):
            c = cost(groups[j - 1], notes[i - 1]) if fits is None or fits(i - 1, j - 1) else None
            take = (table[i - 1][j - 1][0] + c, table[i - 1][j - 1][1] + ((i - 1, j - 1),)) if c is not None else (1e9, ())
            leave = (table[i - 1][j][0] + free, table[i - 1][j][1])
            table[i][j] = min(take, leave, table[i][j - 1], key=lambda t: t[0])
    return dict(table[n][m][1])


def expected(page, i, n, notes):
    """The number ``n`` stands clearly in the text of page ``i``, but no note was found for it: the line at the foot, between the notes
    ``n - 1`` and ``n + 1``, that begins with a number or a sign - or, without such a line, the one block there without a number."""
    lines = [(r, k, ln) for r in sorted((r for r in page['regions'] if r['type'] == NOTE), key=lambda r: (r['bbox'][0] // 200, r['bbox'][1]))
             for k, ln in enumerate(r.get('lines') or []) if ln.get('words')]
    at = {(r['object_id'], k): j for j, (r, k, _) in enumerate(lines)}
    have = [(at.get((x['group']['region'], x['group']['line']), -1), x['n']) for x in notes if x['page'] == i]
    a, b = max([j for j, m in have if m < n], default=-1), min([j for j, m in have if m > n and j >= 0], default=len(lines))
    taken = {j for j, _ in have}
    free = [(j,) + lines[j] for j in range(a + 1, b) if j not in taken]
    odd = [x for x in free if re.fullmatch(r'[\W\d_]{1,4}', x[3]['words'][0]['text']) and len(x[3]['words']) > 1 and not x[3]['words'][0]['text'].endswith('.')]
    own = [x for x in odd if re.sub(r'\D', '', x[3]['words'][0]['text']) == str(n)] or odd or [x for x in free if x[2] == 0 and re.search(r'[^\W\d_]{3}', x[3]['text'])]
    if len(own) != 1:
        return None
    _, r, k, ln = own[0]
    w, sign = ln['words'][0]['bbox'], bool(odd)
    return {'region': r['object_id'], 'line': k, 'box': [w[0], w[1], w[2] if sign else w[0], (w[1] + w[3]) / 2], 'xh': (ln.get('glyph_height') or 12) * .75,
            'start': True, 'bracket': ')' in ln['words'][0]['text'] if sign else False, 'dot': False, 'quote': False, 'probs': []}


def match(pages, signs):
    """``pages``: stage 4 pages in book order; ``signs``: per page its raised groups (``note_marks.read_page``), their regions
    named as in the page.  -> ``{'notes': [...], 'marks': [...]}`` with ``{page, group, n, tied}`` (``page``: index)."""
    starts, inside = [], [[] for _ in pages]
    for i, (page, gs) in enumerate(zip(pages, signs)):
        at = {r.get('object_id'): (r['bbox'][0] // 200, r['bbox'][1]) for r in page['regions']}
        for g in sorted((g for g in gs if g['region'] in at), key=lambda g: (at[g['region']], g['line'], g['box'][0])):
            if g['start']:
                starts.append((i, g))
            else:
                inside[i].append(g)
    row = series(starts)
    for k in range(1, len(row) - 1):           # one unreadable number between two that leave room for it
        if row[k] is None and row[k - 1] and row[k + 1] == row[k - 1] + 2 and starts[k - 1][0] == starts[k][0] == starts[k + 1][0]:
            row[k] = row[k - 1] + 1
    notes = [{'page': i, 'group': g, 'n': n, 'tied': False} for (i, g), n in zip(starts, row) if n]
    marks, used = [], set()

    def put(i, g, n, tied):
        used.add(id(g))
        marks.append({'page': i, 'group': g, 'n': n, 'tied': tied})
    for i in range(len(pages)):
        mine = [x for x in notes if x['page'] == i]
        # several notes on one line: the second starts inside it, after a note of the page
        for g in inside[i]:
            before = [x for x in mine if (x['group']['region'], x['group']['line']) <= (g['region'], g['line']) and x['group']['region'] == g['region']]
            if before and read_as(g)[0] == max(x['n'] for x in before) + 1 and read_as(g)[1] >= SURE and not any(x['n'] == read_as(g)[0] for x in mine):
                used.add(id(g))
                mine.append({'page': i, 'group': g, 'n': read_as(g)[0], 'tied': False, 'inline': True})
                notes.append(mine[-1])
        mine.sort(key=lambda x: x['n'])
        text = [g for g in inside[i] if id(g) not in used]
        for a, b in tie([x['n'] for x in mine], text, lambda a, b: above(text[b], mine[a]['group'])).items():
            mine[a]['tied'] = True
            put(i, text[b], mine[a]['n'], True)
    # the note stands on the next page, or its mark was passed over there
    for x in notes:
        for j in (x['page'], x['page'] - 1, x['page'] + 1):
            if x['tied'] or not 0 <= j < len(pages):
                continue
            hit = [g for g in inside[j] if id(g) not in used and read_as(g)[0] == x['n'] and read_as(g)[1] >= SURE]
            if hit:
                x['tied'] = True
                put(j, hit[-1] if j < x['page'] else hit[0], x['n'], True)
    clear = sum(1 for gs in inside for g in gs if read_as(g)[1] >= SURE)
    known = sum(1 for x in marks if read_as(x['group'])[0] == x['n']) + sum(1 for x in notes if x.get('inline'))
    if len(notes) < 3 or sum(x['tied'] for x in notes) < LEAST_TIED * len(notes) or known < LEAST_KNOWN * clear:
        return {'notes': [], 'marks': []}
    # clear numbers without a note of their own: a second mark of the same note, or one that fits the row
    for i in range(len(pages)):
        near = {x['n'] for x in notes if x['page'] == i}
        next_to = {m['n'] + d for m in marks if abs(m['page'] - i) <= 1 for d in (-1, 1)}
        for g in inside[i]:
            n, sure = read_as(g)
            if id(g) not in used and n and sure >= SURE and (n in near or n in next_to):
                put(i, g, n, n in near)
    for m in marks:
        if not m['tied'] and not any(x['n'] == m['n'] and abs(x['page'] - m['page']) <= 1 for x in notes):
            part_of = [x for x in notes if x['page'] == m['page'] and not x['tied'] and str(x['n']) in str(m['n'])]
            if len(part_of) == 1:              # one of its digits was not seen at the foot
                m['tied'] = part_of[0]['tied'] = True
                part_of[0]['n'] = m['n']
                continue
            g = expected(pages[m['page']], m['page'], m['n'], notes)
            if g:
                m['tied'] = True
                notes.append({'page': m['page'], 'group': g, 'n': m['n'], 'tied': True})
    return {'notes': notes, 'marks': marks}


# ------------------------------------------------------------------ into the text
WRONG = '\\d®©*\'’‘”"“„°%§»«<>^`´|¹²³⁰⁴⁵⁶⁷⁸⁹'          # what the OCR makes of a raised number
QUOTES = '”"“\'’‘'


def tail(text, mark, bracket=False, dot=False, quote=False, known=None):
    """The last word before a mark, as the OCR read it together with the mark -> the word with the mark in its place.
    ``bracket``, ``dot``, ``quote``: what is printed beside the mark.  ``known(word)``: a word of the language; in Fraktur the
    number before a bracket is read as a letter, too (``Kreiss)`` for ``Kreis³)``)."""
    m = re.match(r'^(.*?(?<!\d)\d{4})(\d{0,2}[\W_]*)$|^(.*[^\W\d_¹²³⁰⁴-⁹])([\W\d_¹²³⁰⁴-⁹]*)$|^(.*?\d)(\D*)$', text, re.S)
    if not m:
        return text + mark + (')' if bracket else '')
    stem, rest = next((m.group(i), m.group(i + 1)) for i in (1, 3, 5) if m.group(i) is not None)
    close = ')' if bracket else ''
    if bracket and ')' in rest:
        rest, after = rest[:rest.rindex(')')].rstrip('!'), rest[rest.rindex(')') + 1:]
        if not rest and known and not known(stem) and known(stem[:-1]):
            stem = stem[:-1]
        rest += '\0'
    else:
        after = ''
    r = re.search(r'([%s]{1,3}\??|\?)([.,;:!]*)\0?$' % WRONG, rest)
    if r:
        run, before, after = r.group(1), rest[:r.start()], r.group(2) + after
        if quote:                              # a quotation mark is printed there, too
            before += next((c for c in run if c in QUOTES), '')
    else:
        rest = rest.rstrip('\0')
        before, after = (rest, after) if dot or bracket or not re.fullmatch(r'.*[.,;:]', rest) else (rest[:-1], rest[-1] + after)
    return stem + before + mark + close + after


def _box(a, b):
    return [min(a[0], int(b[0])), min(a[1], int(b[1])), max(a[2], math.ceil(b[2])), max(a[3], math.ceil(b[3]))]


def write(line, group, n, known=None):
    """Put the number ``n`` into a line of text (its ``words`` and ``text``) where the group stands.  -> done?"""
    words = line.get('words')
    if not words or ' '.join(w['text'] for w in words) != line['text']:
        return False
    mark, (x1, _, x2, _), xh = footnotes.raised(n), group['box'], group['xh']
    close = ')' if group['bracket'] else ''
    plain = lambda w: not re.search(r'[^\W\d_]', w['text']) and len(w['text']) <= 5
    reach = x2 + (.9 if close else .25) * xh
    own = [w for w in words if plain(w) and (group['start'] or x1 - .3 * xh <= (w['bbox'][0] + w['bbox'][2]) / 2) and (w['bbox'][0] + w['bbox'][2]) / 2 <= reach]
    sign = {'text': mark + close, 'bbox': [int(group['box'][0]), int(group['box'][1]), math.ceil(x2), math.ceil(group['box'][3])], 'conf': 95.}
    if group['start']:
        rest = [w for w in words if w not in own]
        if rest and rest[0]['bbox'][0] < x2 - .2 * xh:                  # joined with the first word
            t = re.sub(r'^(?:\d{1,3}(?=\D)|[^\w„(]{1,2})[)?.]?', '', rest[0]['text'])
            rest[0] = dict(rest[0], text=t, bbox=[math.ceil(x2)] + list(rest[0]['bbox'][1:]))
            rest = rest if t else rest[1:]
        new = [sign] + rest
    else:
        before = [w for w in words if w not in own and w['bbox'][0] < x1 - .3 * xh]
        if not before or before[-1]['bbox'][2] < x1 - 3 * xh:
            return False
        host, at = before[-1], words.index(before[-1])
        t, k = host['text'], len(host['text']) * (x1 - host['bbox'][0]) / max(1, host['bbox'][2] - host['bbox'][0])
        holes = [m for m in re.finditer(r'(?<=\w)[%s]{1,3}\)?|(?<=[.,;:])(?=[A-ZÄÖÜ])' % WRONG, t) if abs(m.start() - k) <= 3 and m.end() < len(t)] \
            if host['bbox'][2] > x2 + 1.6 * xh and re.search(r'[^\W\d_]', t[round(k) + 1:]) else []
        if holes:                                                       # joined with the next word
            m = min(holes, key=lambda m: abs(m.start() - k))
            parts = [dict(host, text=t[:m.start()] + mark + close, bbox=[host['bbox'][0], host['bbox'][1], math.ceil(x2), host['bbox'][3]]),
                     dict(host, text=t[m.end():], bbox=[math.ceil(x2) + 1] + list(host['bbox'][1:]))]
        else:
            if host['bbox'][2] > x1 + .3 * (x2 - x1):
                t = tail(host['text'], mark, bool(close), group['dot'], group['quote'], known)
            else:
                t = host['text'] + mark + close
            seen = ''.join(re.findall(r'[.,;:]+$', ' '.join(w['text'] for w in own)))
            t += seen or ('' if re.search(r'[.,;:][%s]*$' % QUOTES, t) or re.search(r'[.,;:]\W*$', host['text']) else group.get('stop', ''))
            parts = [dict(host, text=t, bbox=_box(host['bbox'], group['box']), conf=max(host.get('conf') or 0, 90.))]
        new = words[:at] + parts + [w for w in words[at + 1:] if w not in own]
    line['words'] = new
    line['text'] = ' '.join(w['text'] for w in new)
    line['bbox'] = [min(w['bbox'][0] for w in new), line['bbox'][1], max(w['bbox'][2] for w in new), line['bbox'][3]] if group['start'] or new else line['bbox']
    return True


# ------------------------------------------------------------------ the notes as regions
def part(region, lines, k, kind):
    """The lines of a region as a region of its own; the first part (``k`` 0) keeps the name."""
    r = dict(region, lines=lines, type=kind, bbox=[min(ln['bbox'][0] for ln in lines), min(ln['bbox'][1] for ln in lines),
                                                   max(ln['bbox'][2] for ln in lines), max(ln['bbox'][3] for ln in lines)])
    if kind == NOTE:
        r['note'] = True
    r['text'], r['line_count'] = '\n'.join(ln['text'] for ln in lines), len(lines)
    if kind != region['type']:
        r['lines'] = [dict(ln, type=kind) for ln in lines]
    if k:
        r['object_id'] = '%s-n%d' % (region['object_id'], k + 1)
    return r


def cut(page, notes):
    """Every note of a page a region of its own, in the role of a note.  ``notes``: those of the page.  -> how many are new."""
    begin = {}
    for x in notes:
        if not x.get('inline'):
            begin.setdefault(x['group']['region'], set()).add(x['group']['line'])
    out, new = [], 0
    for r in page['regions']:
        at = begin.get(r.get('object_id'))
        if not at or r.get('marked') and r['type'] not in ('paragraph', NOTE):
            out.append(r)
            continue
        edges = sorted(at | {0}) + [len(r['lines'])]
        for k, (a, b) in enumerate(zip(edges, edges[1:])):
            kind = NOTE if a in at else r['type']
            new += a in at and (r['type'] != NOTE or k > 0)
            for x in notes:
                if x['group']['region'] == r['object_id'] and a <= x['group']['line'] < b and k:
                    x['block'] = '%s-n%d' % (r['object_id'], k + 1)
            out.append(part(r, r['lines'][a:b], k, kind) if len(edges) > 2 or kind != r['type'] else dict(r, note=True))
    inside = lambda a, b: a[0] >= b[0] - 3 and a[1] >= b[1] - 3 and a[2] <= b[2] + 3 and a[3] <= b[3] + 3
    heads = [r for r in out if r.get('note')]          # a scrap of a note read a second time, by itself: no text of its own
    out = [r for r in out if r.get('note') or r.get('marked') or r['type'] not in ('paragraph', NOTE)
                       or len(re.findall(r'[^\W\d_]', r['text'])) >= 3 or not any(inside(r['bbox'], q['bbox']) for q in heads)]
    numbered = [r for r in out if r['type'] == NOTE and footnotes.mark_of(r['text'])]
    for r in out:                              # a paragraph under a note is a part of it
        if r['type'] == 'paragraph' and not r.get('marked') and any(
                q['bbox'][1] < r['bbox'][1] and footnotes.overlap_x(q['bbox'], r['bbox']) for q in numbered):
            r.update(part(r, r['lines'], 0, NOTE) if r.get('lines') else {'type': NOTE, 'note': True})
            new += 1
    page['regions'] = out
    return new


def chain(pages, notes, unfinished):
    """Link a note that goes on - under a block break, or at the foot of the next page - to its beginning.  Only text without a
    number of its own, after a note that ``unfinished(note, rest)`` says is not complete.  -> how many."""
    have, last, count = {x['page'] for x in notes}, None, 0
    for i, page in enumerate(pages):
        mine = sorted((r for r in page['regions'] if r['type'] == NOTE and r.get('lines') and r.get('translation_status') == 'translate'
                       and re.search(r'[^\W\d_]{3}', r['text'])), key=lambda r: (r['bbox'][0] // 200, r['bbox'][1]))
        for k, r in enumerate(mine):
            if last and not footnotes.mark_of(r['text']) and not r['text'].lstrip()[:1] in '*' and (last[0] == i or last[0] == i - 1 and k == 0) \
                    and footnotes.mark_of(last[2]['text']) and not r.get('continues_from') and unfinished(last[1], r, last[0] == i):
                last[1]['continues_to'], r['continues_from'] = r['object_id'], last[1]['object_id']
                count += 1
                last = (i, r, last[2])
            else:
                last = (i, r, r)
        if i in have and not mine:
            last = None
    return count


def apply(pages, signs, unfinished, known=None):
    """All of it, on the pages of stage 4 -> the result of ``match`` with ``written`` and ``lost`` numbers."""
    got = match(pages, signs)
    got['open'] = got['lost'] = []
    if not got['notes']:
        return got
    where = {(i, r.get('object_id')): r for i, p in enumerate(pages) for r in p['regions']}
    lost = []
    # from right to left, so that the words left of a mark keep their places
    for x in sorted(got['notes'] + got['marks'], key=lambda x: -x['group']['box'][0]):
        line = where[x['page'], x['group']['region']]['lines'][x['group']['line']]
        if not write(line, x['group'], x['n'], known):
            lost.append(x)
    for r in where.values():
        if r.get('lines'):
            r['text'] = '\n'.join(ln['text'] for ln in r['lines'])
    new = sum(cut(p, [x for x in got['notes'] if x['page'] == i]) for i, p in enumerate(pages))
    joined = chain(pages, got['notes'], unfinished)
    got['lost'] = lost
    got['open'] = [dict(x, what=what) for what, xs in (('note', got['notes']), ('mark', got['marks'])) for x in xs if not x['tied']]
    log.info('stage4', 'footnotes: %d numbered notes, %d marks in the text, %d of them tied; %d notes set apart, %d joined over a break; %d unclear' % (
        len(got['notes']), len(got['marks']), sum(x['tied'] for x in got['notes']), new, joined, len(got['open']) + len(lost)))
    return got


def summary(got, pages):
    """What the document keeps: how many, and the open cases by region."""
    row = lambda x, what: {'what': what, 'n': x['n'], 'input_index': pages[x['page']].get('input_index'), 'page': pages[x['page']].get('page'),
                           'block': x.get('block') or x['group']['region']}
    return {'numbered': len(got['notes']), 'marks': len(got['marks']),
            'open': [row(x, x['what']) for x in got['open']] + [row(x, 'lost') for x in got.get('lost', ())]}


WHAT = {'note': 'note %d: its number was not found in the text above it',
        'mark': 'the text has the footnote number %d, but no note with it was found',
        'lost': 'footnote number %d: the place in the text is not certain, it was not put in'}


def checks(doc):
    """The open cases as checks of the layout report (``layout.check_plan``).  A number put in by hand settles its case."""
    texts, out = {u['unit_id']: u['text'] for u in doc.get('units', ())}, []
    open_ = (doc.get('notes') or {}).get('open', ())
    for p in doc['pages'] if open_ else ():
        blocks = {b['block_id']: b for b in p['blocks'] if b['kind'] == 'text'}
        read = lambda bs: [texts.get(b.get('unit_id'), b.get('text') or '') for b in bs]
        heads = {footnotes.mark_of(t) for t in read(b for b in blocks.values() if b['role'] == NOTE)}
        marks = {m for t in read(b for b in blocks.values() if b['role'] != NOTE) for m in footnotes.marks_in(t)}
        for c in open_:
            if c['block'] in blocks:
                n, is_note = str(c['n']), blocks[c['block']]['role'] == NOTE
                there = {'note': n in marks, 'mark': n in heads, 'lost': n in (heads if is_note else marks)}[c['what']]
                if not there:
                    out.append({'page': p['page'], 'kind': 'note', 'unit': None, 'block': c['block'], 'with': None, 'detail': WHAT[c['what']] % c['n']})
    return out
