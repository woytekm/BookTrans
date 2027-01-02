#!/usr/bin/env python3
"""Human corrections carried over to a new reading of the page (no GUI toolkit, testable alone).

An edit (``unit_edits.py``) and a decision on a flag (``ocr_decisions.py``) are tied to the exact OCR text of their unit.
When the scans are read again - by a newer version, or with other settings - a paragraph may gain a word or a line, or be
joined to the next one, and the correction would be set aside although the corrected word is still there.  To find it, the
old text is needed: the GUI keeps the texts of all units in ``review/ocr_texts.json`` whenever it loads a project::

    {"schema": "1.0", "units": {"<fingerprint>": {"raw": "text_raw", "was": "the pipeline's text, when it differs"}}}

A correction is carried only word by word and only where it is certain: the old and the new text are aligned, the words
around the place must be the same (``RUN`` of them), and the new text must have the word as the human saw it.  Where the
new text already reads as the human wrote - a line added by hand that the OCR now finds itself - nothing is to be done.
Everything else stays set aside, and ``left`` in the edit names the changes that found no place.
"""
import difflib
import functools
import json
import os
import re
import shutil
import time
from pathlib import Path

import ocr_decisions
import unit_edits

SCHEMA = '1.0'
RUN = 3                                       # words in a row, around the place, that old and new text must share
SHARE = .3                                    # of the word triples of the shorter text: the least for "the same passage"
_WORD = re.compile(r'\S+')
_PIECE = re.compile(r'[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]+', re.U)         # the pieces ``ocrfix`` counts for a flag key (a hyphen separates them)


# ------------------------------------------------------------------ the old texts
def load_texts(path):
    """The kept texts; a missing or damaged file is an empty one (it is only a help, no human work)."""
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
        if isinstance(d.get('units'), dict):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {'schema': SCHEMA, 'units': {}}


def save_texts(path, texts):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(texts, ensure_ascii=False, indent=0) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


_raw = unit_edits.raw_text


def keep_copy(path):
    """A dated copy of a file of human work beside it, before corrections are moved to other units."""
    p = Path(path)
    if p.exists():
        shutil.copy2(p, p.with_name('%s.before-%s' % (p.name, time.strftime('%Y%m%d-%H%M%S'))))


def _sha(raw):
    return unit_edits.text_hash({'text_raw': raw})


def keep_texts(texts, doc, edits, decisions):
    """The texts to keep now: those of all units of ``doc``, and the older ones a correction still refers to."""
    bases = {e.get('base') for e in edits.get('units', {}).values()}
    prints = set(decisions.get('bases', {}).values()) | {s.get('base') for s in decisions.get('stale', {}).values()}
    units = {f: t for f, t in texts['units'].items() if f in prints or _sha(t['raw']) in bases}
    for u in doc.get('units', []):
        t = {'raw': _raw(u)}
        was = u.get('text_ocrfix', u.get('text', '')) if u.get('ocr_edited') else u.get('text', '')
        if was != t['raw']:
            t['was'] = was
        units[ocr_decisions.unit_fingerprint(u)] = t
    return {'schema': SCHEMA, 'units': units}


# ------------------------------------------------------------------ finding the place
@functools.lru_cache(maxsize=512)
def _words(text):
    return tuple(m.span() for m in _WORD.finditer(text))


_RAISED = re.compile('[\u00b9\u00b2\u00b3\u2070-\u2079]')


def _core(word):
    """A word up to its last letter or digit: ``Idzikowski"`` and ``Idzikowski\u00b9\u2076`` are the same word."""
    return re.sub(r'(?:[^\w]|[\u00b9\u00b2\u00b3\u2070-\u2079])+$', '', word) or word


@functools.lru_cache(maxsize=512)
def _align(old, new):
    """Word number in ``old`` -> word number in ``new``, for the words both have.  Where the new reading has the raised
    numbers of footnotes, which the old one had as odd signs, only the words themselves are compared."""
    a, b = [old[s:e] for s, e in _words(old)], [new[s:e] for s, e in _words(new)]
    if _RAISED.search(new) and not _RAISED.search(old):
        there = set(b)                                          # ``1%`` before a note is its number now
        a = ['#' if re.fullmatch(r'[\W\d]{1,4}', w) and w not in there else _core(w) for w in a]
        b = ['#' if re.fullmatch(r'\W*[\u00b9\u00b2\u00b3\u2070-\u2079]+\W*', w) else _core(w) for w in b]
    return {m.a + k: m.b + k for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
            for k in range(m.size)}


def _run(same, i, step):
    """How many words in a row, from word ``i`` in direction ``step``, are neighbours in both texts."""
    n = 0
    while i in same and (n == 0 or same[i] - same[i - step] == step):
        n, i = n + 1, i + step
    return n


def _triples(text):
    w = [text[s:e] for s, e in _words(text)]
    return {tuple(w[i:i + 3]) for i in range(len(w) - 2)} or ({tuple(w)} if w else set())


class Units:
    """The units of the new document, found by the words they share with an old text."""

    def __init__(self, doc):
        self.units = doc.get('units', [])
        self.triples = {}
        self.index = {}
        for i, u in enumerate(self.units):
            self.triples[i] = _triples(_raw(u))
            for t in self.triples[i]:
                self.index.setdefault(t, set()).add(i)

    def like(self, old):
        """``[(shared triples, unit)]``, best first: the units that have the passage, or a good part of it."""
        mine, n = _triples(old), {}
        for t in mine:
            for i in self.index.get(t, ()):
                n[i] = n.get(i, 0) + 1
        out = [(k, i) for i, k in n.items() if k >= SHARE * min(len(mine), len(self.triples[i]))]
        return [(k, self.units[i]) for k, i in sorted(out, key=lambda x: (-x[0], x[1]))]


def _best(candidates, place):
    """``(unit, place(unit))`` of the best candidate that has a place; ``None`` when there is none or two are equal."""
    hits = [(k, u, r) for k, u in candidates for r in (place(u),) if r is not None]
    if not hits or len(hits) > 1 and hits[1][0] == hits[0][0]:
        return None
    return hits[0][1:]


# ------------------------------------------------------------------ edits
def changes(old, new):
    """What the human changed, word by word: ``[(i1, i2, text, at)]``, words ``i1:i2`` of ``old`` became ``text``, which is
    at offset ``at`` of ``new``."""
    a, b = _words(old), _words(new)
    ops = difflib.SequenceMatcher(None, [old[s:e] for s, e in a], [new[s:e] for s, e in b], autojunk=False).get_opcodes()
    return [(i1, i2, new[b[j1][0]:b[j2 - 1][1]] if j2 > j1 else '', b[j1][0] if j2 > j1 else None) for tag, i1, i2, j1, j2 in ops if tag != 'equal']


def reads_so(human, change, now):
    """True when ``now`` has the words of the change as the human wrote them, in the human's surroundings."""
    a, b, same = _words(human), _words(now), _align(human, now)
    at = [m.start() for m in _WORD.finditer(human)]
    put = change[2].split()
    for j in range(len(a) - len(put) + 1):
        if [human[s:e] for s, e in a[j:j + len(put)]] == put and at[j] == change[3] and j in same:
            n = _run(same, j, -1) + _run(same, j, 1) - 1
            return n >= min(max(RUN, len(put) + 1), len(a)) and _run(same, j, 1) >= len(put)
    return False


def place_change(old, change, now, human=''):
    """Where a change of ``old`` belongs in ``now``: ``(start, end, text)`` to replace, ``()`` when ``now`` already reads
    so, ``None`` when the place is not certain."""
    if change[2] and reads_so(human, change, now):
        return ()
    i1, i2, text, _at = change
    a, b, same = _words(old), _words(now), _align(old, now)
    gone, put = [old[s:e] for s, e in a[i1:i2]], text.split()
    words = [now[s:e] for s, e in b]
    left, right = same.get(i1 - 1), same.get(i2)
    if i1 > 0 and left is None or i2 < len(a) and right is None:
        return None
    around = (_run(same, i1 - 1, -1) if left is not None else 0) + (_run(same, i2, 1) if right is not None else 0)
    if not around or around < min(RUN, len(a) - (i2 - i1)):
        return None
    if left is not None and right is not None:
        spans = [(left + 1, right)] * 2 if right > left else []
    elif left is not None:                                      # the end of the old text: the new one may go on
        spans = [(left + 1, left + 1 + len(gone)), (left + 1, left + 1 + len(put))]
    else:
        spans = [(right - len(gone), right), (right - len(put), right)]
    if not spans or min(s for s, _ in spans) < 0:
        spans = [s for s in spans if s[0] >= 0]
        if not spans:
            return None
    if put and any(words[s:e] == put for s, e in spans):
        return ()
    s, e = spans[0]
    if e > len(words):                                          # the new text ends before the place
        return None
    if words[s:e] != gone and len(gone) == len(put) == 1 and e - s == 1 and _RAISED.search(words[s]) \
            and _core(words[s]) in (_core(gone[0]), _core(put[0])):              # the word is the same, its footnote number is read now
        own = words[s][len(_core(words[s])):]
        return () if _core(put[0]) == _core(words[s]) else (b[s][0], b[s][1], _core(put[0]) + own)
    if words[s:e] != gone:
        return None if gone or put or left is None or right is None else ()
    if not gone and (left is None and s > 0 or right is None and e < len(b)):
        return None                                             # words added at an edge that is no edge any more
    if not gone:
        return (b[s][0], b[s][0], text + ' ') if s < len(b) else (len(now), len(now), ' ' + text)
    lo, hi = b[s][0], b[e - 1][1]
    if not text:                                                # taken out: with one of the spaces around it
        if e < len(b):
            hi = b[e][0]
        elif s:
            lo = b[s - 1][1]
    return lo, hi, text


def _inside(old, now):
    """True when the words of ``old`` stand in ``now`` (a hyphen at its end may have been resolved)."""
    a, b = ' '.join(old.split()), ' '.join(now.split())
    a = a[:-1] if a.endswith('-') else a
    return bool(a) and re.search(r'(?<!\S)' + re.escape(a), b) is not None


def carry_edits(doc, edits, texts):
    """Place the set-aside edits on ``doc`` (after ``unit_edits.apply_edits`` / ``rekey``).  Changes both in place: the
    units get the texts, and ``edits`` gets entries for them; an edit placed completely is dropped, one placed in part is
    kept aside with ``left`` = the changes without a place, and is not tried again.
    -> ``{'carried': [new unit ids], 'left': [edit keys]}``."""
    by_sha = {_sha(t['raw']): t for t in texts['units'].values()}
    live = {unit_edits.text_hash(u) for u in doc.get('units', [])}
    todo = [(k, e) for k, e in edits['units'].items()
            if e.get('base') in by_sha and e['base'] not in live and 'left' not in e]
    out = {'carried': [], 'left': []}
    if not todo:
        return out
    units = Units(doc)
    plan, forward, touched = {}, {}, {}
    for key, e in todo:
        t = by_sha[e['base']]
        was = t.get('was', t['raw'])
        near = units.like(was)
        left, hits = [], 0
        if not e['text'].strip():                               # emptied: its text was put into another unit by hand
            hit = [u for u in units.units if was.split() and _inside(was, _raw(u))]
            if len(hit) == 1:
                hits = 1
                touched.setdefault(hit[0]['unit_id'], hit[0])
            else:
                left = [{'before': was, 'after': ''}]
        else:
            a = _words(was)
            for ch in changes(was, e['text']):
                r = _best(near, lambda u: place_change(was, ch, u['text'], e['text']))
                if r is None:
                    left.append({'before': was[a[ch[0]][0]:a[ch[1] - 1][1]] if ch[1] > ch[0] else '', 'after': ch[2],
                                 'near': was[a[max(0, ch[0] - 4)][0]:a[min(len(a), ch[1] + 4) - 1][1]] if a else ''})
                    continue
                hits += 1
                touched.setdefault(r[0]['unit_id'], r[0])
                if r[1]:
                    plan.setdefault(r[0]['unit_id'], []).append(r[1])
            for f in e.get('forward', []):
                p = find_piece(units, t['raw'], f['offset'], f.get('raw', f['token']))
                if p:
                    forward.setdefault(p[0]['unit_id'], []).append(dict(f, offset=p[1]))
        if left:
            out['left'].append(key)
            if hits:
                e['left'] = left
        else:
            edits['units'].pop(key)
    for uid, u in touched.items():
        text, last = u['text'], None
        for lo, hi, new in sorted(set(plan.get(uid, [])), reverse=True):
            if last is not None and hi > last:                  # two old edits want the same place: the first one is kept
                continue
            text, last = text[:lo] + new + text[hi:], lo
        have = {f['offset'] for f in u.get('ocr_forward', [])}
        fw = u.get('ocr_forward', []) + [f for f in forward.get(uid, []) if f['offset'] not in have]
        if unit_edits.set_edit(edits, u, text, fw):
            out['carried'].append(uid)
    unit_edits.apply_edits(doc, {'units': {k: edits['units'][k] for k in out['carried']}})
    for uid in out['carried']:                                  # units that had an edit already keep their pipeline text
        u, e = touched[uid], edits['units'][uid]
        u['text'] = e['text']
    return out


# ------------------------------------------------------------------ decisions on flags
def find_piece(units, old, offset, token):
    """The flagged word at ``offset`` of the old raw text in the new document -> ``(unit, offset in its raw text)``."""
    spans = _words(old)
    i = next((k for k, (s, e) in enumerate(spans) if s <= offset < e), None)
    if i is None or old[offset:offset + len(token)] != token:
        return None

    def place(u):
        new = _raw(u)
        same = _align(old, new)
        if i not in same or _run(same, i, -1) + _run(same, i, 1) - 1 < min(RUN, len(spans)):
            return None
        return _words(new)[same[i]][0] + offset - spans[i][0]
    r = _best(units.like(old), place)
    return r


def _nth(text, token, n):
    """Offset of the ``n``-th piece of ``text`` that is ``token`` (how a flag key counts), or ``None``."""
    hits = [m.start() for m in _PIECE.finditer(text) if m.group() == token]
    return hits[n - 1] if 0 < n <= len(hits) else None


def carry_decisions(decisions, doc, texts, keys):
    """Move the set-aside decisions ``keys`` to the flags of the same words in ``doc``.  Changes ``decisions``.
    -> the keys that found their word."""
    units, done = Units(doc) if keys else None, []
    for key in keys:
        s = decisions['stale'].get(key)
        t = texts['units'].get((s or {}).get('base'))
        try:
            _uid, token, n = key.split('|')
            at = _nth(t['raw'], token, int(n)) if t else None
        except ValueError:
            continue
        r = find_piece(units, t['raw'], at, token) if at is not None else None
        if r is None:
            continue
        raw = _raw(r[0])
        count = sum(1 for m in _PIECE.finditer(raw) if m.group() == token and m.start() <= r[1])
        new = '%s|%s|%d' % (r[0]['unit_id'], token, count)
        if new not in decisions['resolutions']:
            decisions['resolutions'][new] = s['resolution']
            decisions['bases'][new] = ocr_decisions.unit_fingerprint(r[0])
        del decisions['stale'][key]
        done.append(key)
    return done


def set_aside(doc, edits, decisions, texts):
    """What found no place, for the GUI: ``[{'what', 'before', 'after', 'near', 'unit'}]``; ``unit`` = the id of the unit
    that has most of the passage now, or ``None``.  Left out: words
    that were only confirmed, and word decisions whose old text is unknown."""
    units = Units(doc)

    def row(what, before, after, near, old):
        like = units.like(old) if old else []
        out.append({'what': what, 'before': before, 'after': after, 'near': near,
                    'unit': like[0][1]['unit_id'] if like else None})
    by_sha = {_sha(t['raw']): t for t in texts['units'].values()}
    out = []
    for key in sorted(k for k in edits.get('units', {}) if k.endswith('~stale')):
        e = edits['units'][key]
        t = by_sha.get(e.get('base'))
        if 'left' in e:
            for c in e['left']:
                row('text', c['before'], c['after'], c.get('near', ''), e['text'])
        elif t:
            was = t.get('was', t['raw'])
            a = _words(was)
            for i1, i2, new, _at in changes(was, e['text']):
                row('text', was[a[i1][0]:a[i2 - 1][1]] if i2 > i1 else '', new,
                    was[a[max(0, i1 - 4)][0]:a[min(len(a), i2 + 4) - 1][1]] if a else '', was)
        else:
            # set aside before 0.72, the old text is unknown: what the human wrote against what the passage reads now
            like = units.like(e.get('text', ''))
            if not like:
                row('paragraph', '', e.get('text', ''), '', '')
                continue
            now = like[0][1]['text']
            a = _words(now)
            for i1, i2, new, _at in changes(now, e['text']):
                if new or 0 < i1 and i2 < len(a):              # not the text before and after the old, shorter paragraph
                    row('paragraph', now[a[i1][0]:a[i2 - 1][1]] if i2 > i1 else '', new,
                        now[a[max(0, i1 - 4)][0]:a[min(len(a), i2 + 4) - 1][1]], now)
    for key, s in sorted(decisions.get('stale', {}).items()):
        token = (key.split('|') + [''])[1]
        t = texts['units'].get(s.get('base'), {}).get('raw', '')
        if not t or s.get('resolution') == '=':                 # from before 0.72, or only confirmed: no work is lost
            continue
        m = re.search(r'(?<!\w)' + re.escape(token) + r'(?!\w)', t) if token else None
        near = ' '.join(t[max(0, m.start() - 30):m.end() + 30].split()) if m else ''
        row('word', token, s.get('resolution', ''), near, t)
    return out
