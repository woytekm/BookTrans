#!/usr/bin/env python3
"""Human edits of unit texts (no GUI toolkit, testable alone).

A human compares the scan with the OCR-corrected text of a unit (paragraph) and fixes it.  The fix is stored apart from
the pipeline output, in ``review/unit_edits.json`` of the GUI project::

    {"schema": "1.0", "units": {"u0004": {"base": "<sha1 of text_raw>", "text": "...", "edited": "2026-11-17T21:30:02"}}}

``apply_edits`` puts the edits on a document (used by the GUI when it loads a project and meant for ``ocrfix.py run``,
so that a re-run reproduces the edits).  ``base`` ties an edit to the OCR text it was made against: unit ids are renumbered
on every pipeline run, so an edit is attached to the unit with the same hash, and not applied at all when no unit has it
(*stale*: the OCR changed under it).

An edit may have ``"forward": [{"offset": 12, "token": "vesten", "word": "besten"}]``: words the program corrected like an
earlier correction by a human (``forward.py``); ``offset`` and ``token`` are those of the OCR flag, in ``text_raw``.

An entry for a word the program had corrected itself has its corrected word as ``token`` and the OCR word as ``raw``.
``"left": {base: [offset, ...]}`` beside ``units``: marked words a human put back; not corrected forward again.

``validate_review`` checks a page's review JSON as edited in the GUI: only a unit's ``text`` may change.
``edit_touches`` tells whether an edit changed the word of an OCR flag (that flag then counts as decided by the human;
the other flags of the paragraph stay open).
``word_range`` finds the word of a flag or correction in the current text, also after it was edited.
"""
import difflib
import functools
import hashlib
import json
import os
import re
import time
from pathlib import Path

SCHEMA = '1.0'


def raw_text(unit):
    """What the OCR read: ``text_raw``; in a document without OCR correction the text before a human edit."""
    return unit.get('text_raw', unit.get('text_ocrfix', unit.get('text', '')))


def text_hash(unit):
    """Hash of what the OCR read (``raw_text``)."""
    return hashlib.sha1(raw_text(unit).encode('utf-8')).hexdigest()


def empty():
    return {'schema': SCHEMA, 'units': {}}


def load_edits(path):
    """The edits file, or an empty set when there is none.  Raises ``ValueError`` for a file that is not an edits file."""
    p = Path(path)
    if not p.exists():
        return empty()
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError('cannot read %s: %s' % (p, e))
    if not isinstance(data, dict) or not isinstance(data.get('units'), dict):
        raise ValueError('%s is not a unit edits file' % p)
    return data


def save_edits(path, edits):
    """Atomic write (a crash must not leave half a file: this is human work)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(edits, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


def _still_there(unit, entry, text):
    """True when ``text`` still has the word a forward entry put there."""
    r = word_range(unit, entry['offset'], entry['token'], text)
    if r is None:
        return False
    word = entry['word']
    at = nearest_word(text, word, r[0])
    if at is None or not (at < r[1] and at + len(word) > r[0]):
        return False
    return not (text[at - 1:at].isalnum() and word[0].isalnum()) and not (
        text[at + len(word):at + len(word) + 1].isalnum() and word[-1].isalnum())


def set_edit(edits, unit, text, forward=None):
    """Record ``text`` as the human text of ``unit`` (with or without an earlier edit applied).
    An edit that equals the pipeline's text is removed instead.  ``forward``: the unit's forward entries, default those it
    has; entries whose word ``text`` does not have any more are dropped.  -> True when an edit is stored."""
    base_text = unit.get('text_ocrfix', unit['text'])
    if text == base_text:
        edits['units'].pop(unit['unit_id'], None)
        return False
    edits['units'][unit['unit_id']] = {'base': text_hash(unit), 'text': text,
                                       'edited': time.strftime('%Y-%m-%dT%H:%M:%S')}
    kept = [e for e in (unit.get('ocr_forward', []) if forward is None else forward) if _still_there(unit, e, text)]
    if kept:
        edits['units'][unit['unit_id']]['forward'] = sorted(kept, key=lambda e: e['offset'])
    return True


def leave(edits, unit, offset):
    """Note that the word at ``offset`` of ``text_raw`` was put back by a human: nothing corrects it forward again."""
    at = edits.setdefault('left', {}).setdefault(text_hash(unit), [])
    if offset not in at:
        at.append(offset)


def store(doc, edits, changes, forward=None, left=()):
    """Record the texts ``changes`` (``{unit id: text}``) in ``edits`` and apply them to ``doc``; ``forward``: unit id -> its
    forward entries where they change, ``left``: ``(unit id, offset)`` of words put back.  A caller
    that writes the file before anything is shown takes the two halves, ``record`` and ``show``."""
    record(doc, edits, changes, forward, left)
    show(doc, edits, changes)


def record(doc, edits, changes, forward=None, left=()):
    """The first half of ``store``: only ``edits`` changes."""
    units = {u['unit_id']: u for u in doc.get('units', [])}
    for uid, text in changes.items():
        set_edit(edits, units[uid], text, (forward or {}).get(uid))
    for uid, offset in left:
        leave(edits, units[uid], offset)


def show(doc, edits, changes):
    """The second half of ``store``: the units of ``changes`` get the texts of ``edits``."""
    for u in doc.get('units', []):
        if u['unit_id'] in changes:
            revert(u)
    apply_edits(doc, {'units': {k: v for k, v in edits['units'].items() if k in changes}})


def apply_edits(doc, edits):
    """Apply ``edits`` to ``doc`` in place.  -> ``{'applied': [unit ids], 'stale': [edit keys],
    'moved': {edit key: unit id}}`` (``moved``: edits of renumbered units, see ``rekey``).

    The unit gets ``text`` = the human text, ``ocr_edited`` = True and ``text_ocrfix`` = the text the pipeline made
    (kept so that an edit can be undone).  Idempotent: a document that already carries the edit is left as it is."""
    by_id = {u['unit_id']: u for u in doc.get('units', [])}
    by_hash = {}
    for u in doc.get('units', []):
        by_hash.setdefault(text_hash(u), []).append(u)
    applied, stale, moved = [], [], {}
    for key, e in edits.get('units', {}).items():
        u = by_id.get(key)
        if u is None or text_hash(u) != e.get('base'):
            same = by_hash.get(e.get('base'), [])
            u = same[0] if len(same) == 1 else None            # renumbered; ambiguous hashes are not guessed
        if u is None:
            stale.append(key)
            continue
        if not u.get('ocr_edited'):
            u['text_ocrfix'] = u['text']
        u['text'] = e['text']
        u['ocr_edited'] = True
        u.pop('ocr_forward', None)
        if e.get('forward'):
            u['ocr_forward'] = e['forward']
        applied.append(u['unit_id'])
        if key != u['unit_id']:
            moved[key] = u['unit_id']
    return {'applied': applied, 'stale': stale, 'moved': moved}


def rekey(edits, result):
    """The edits under the present numbers of their units (``result``: of ``apply_edits``), so that a new edit of the unit
    that now has an old number does not overwrite them.  Stale edits are kept, under a key no unit has."""
    out = {k: v for k, v in edits.items() if k != 'units'}
    out['units'] = {}
    for key, e in edits['units'].items():
        if key in result['stale']:
            key = key if key.endswith('~stale') else key + '~stale'
        out['units'][result['moved'].get(key, key)] = e
    return out


def revert(unit):
    """Take a human edit off a unit (back to the text the pipeline made)."""
    if unit.get('ocr_edited'):
        unit['text'] = unit.pop('text_ocrfix', unit['text'])
        unit.pop('ocr_edited', None)
        unit.pop('ocr_forward', None)


def text_offset(unit, raw_offset):
    """Offset in the pipeline's corrected text (``text_ocrfix``) of an offset in ``text_raw``: the automatic corrections
    before it (``ocr_corrections``, offsets in ``text_raw``) shift it by their change in length."""
    shift = 0
    for c in unit.get('ocr_corrections', []):
        before, after, off = c.get('before', ''), c.get('after', ''), c['offset']
        start = off - len(before) if c.get('rule') == 'abbrev_space' else off   # abbrev_space: offset is the token's end
        if start + len(before) <= raw_offset:
            shift += len(after) - len(before)
    return raw_offset + shift


def edited_ranges(unit):
    """The ranges of the pipeline's corrected text that the human edit changed, ``[(start, end)]`` in ``text_ocrfix``
    coordinates (an insertion is an empty range).  Empty for a unit without an edit."""
    if not unit.get('ocr_edited'):
        return []
    old = unit.get('text_ocrfix', unit.get('text_raw', ''))
    return [(i1, i2) for tag, i1, i2, _j1, _j2 in _char_opcodes(old, unit.get('text', '')) if tag != 'equal']


@functools.lru_cache(maxsize=4096)
def _char_opcodes(old, new):
    """Character diff, remembered: every save re-marks the whole book, but only the saved units have a new text."""
    return tuple(difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes())


def _touched(ranges, lo, hi):
    return any((a < hi and b > lo) or (a == b and lo <= a <= hi) for a, b in ranges)


def correction_touched(unit, correction, ranges):
    """True when the human edit changed the word an automatic correction had put into the text."""
    before, after, off = correction.get('before', ''), correction.get('after') or '', correction['offset']
    lo = text_offset(unit, off - len(before) if correction.get('rule') == 'abbrev_space' else off)
    return _touched(ranges, lo, lo + len(after))


def edit_touches(unit, raw_start, raw_end, token=None, ranges=None):
    """True when the human edit of ``unit`` changed the word at ``[raw_start, raw_end)`` of ``text_raw`` (an OCR flag):
    the word itself was rewritten, removed or had characters added at either end.  Words elsewhere in the paragraph
    are not affected by the edit.  ``ranges``: ``edited_ranges(unit)`` when the caller has it already."""
    if not unit.get('ocr_edited'):
        return False
    ranges = edited_ranges(unit) if ranges is None else ranges
    old = unit.get('text_ocrfix', unit.get('text_raw', ''))
    lo, hi = text_offset(unit, raw_start), text_offset(unit, raw_start) + (raw_end - raw_start)
    if token and old[lo:hi] != token:                  # the offsets do not map (an unusual correction): find the word
        near = [m for m in _find_all(old, token)]
        if not near:
            return token not in unit.get('text', '')
        lo = min(near, key=lambda p: abs(p - lo))
        hi = lo + len(token)
    return _touched(ranges, lo, hi)


def map_offset(old, new, k):
    """Where character ``k`` of ``old`` is in ``new`` (an edited version of it); inside a changed stretch the
    position is clamped to the replacement."""
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if i1 <= k < i2 or (k == i2 and tag == 'equal' and i2 == len(old)):
            return j1 + (k - i1 if tag == 'equal' else min(k - i1, j2 - j1))
    return len(new)


def current_offset(unit, raw_offset):
    """Where an offset in ``text_raw`` (a flag, a correction) is in the unit's current ``text``: shifted through the
    automatic corrections, then through the human edit."""
    k = text_offset(unit, raw_offset)
    if unit.get('ocr_edited'):
        k = map_offset(unit.get('text_ocrfix', unit.get('text_raw', '')), unit.get('text', ''), k)
    return k


def nearest_word(text, word, near):
    """Start of the occurrence of ``word`` in ``text`` closest to ``near``, preferring whole words (not a piece of a
    longer word: ``ichn`` in ``Verzeichnis``).  None when the word is not in the text."""
    hits = list(_find_all(text, word)) if word else []
    if not hits:
        return None
    alnum = lambda c: c.isalnum()
    whole = [p for p in hits if not (p > 0 and alnum(text[p - 1]) and alnum(word[0]))
             and not (p + len(word) < len(text) and alnum(text[p + len(word)]) and alnum(word[-1]))]
    return min(whole or hits, key=lambda p: abs(p - near))


_TOKEN = re.compile(r'\w+|\s+|[^\w\s]')


def _spans(text):
    return [m.span() for m in _TOKEN.finditer(text)]


def _best_run(word, new, spans):
    """The stretch of the tokens ``spans`` that ``word`` became, when a passage was rewritten into another number of
    words: up to five tokens that spell something like it (``inder`` -> ``in der``), else the whole passage."""
    best, run = .5, (spans[0][0], spans[-1][1])
    for i in range(len(spans)):
        for j in range(i, min(i + 5, len(spans))):
            s = new[spans[i][0]:spans[j][1]]
            if s != s.strip():
                continue
            r = difflib.SequenceMatcher(None, word, ''.join(s.split()), autojunk=False).ratio()
            if r > best:
                best, run = r, (spans[i][0], spans[j][1])
    return run


def map_word(old, new, lo, hi):
    """The range of ``new`` (an edited version of ``old``) that holds what ``old[lo:hi]`` became, compared word by word.
    Letters glued to the word belong to it; a word that was taken out gives an empty range."""
    if old == new:
        return lo, hi
    a, b = _spans(old), _spans(new)
    first = next(i for i, s in enumerate(a) if s[1] > lo)
    last = next(i for i in range(len(a) - 1, -1, -1) if a[i][0] < hi)
    ops = difflib.SequenceMatcher(None, [old[s:e] for s, e in a], [new[s:e] for s, e in b], autojunk=False).get_opcodes()

    def image(i):                                      # -> (start, end, unchanged) of token i in the new text
        for tag, i1, i2, j1, j2 in ops:
            if i1 <= i < i2:
                if tag == 'delete':
                    at = b[j1][0] if j1 < len(b) else len(new)
                    return at, at, False
                if tag == 'equal' or i2 - i1 == j2 - j1:
                    return b[j1 + i - i1] + (tag == 'equal',)
                return _best_run(old[a[i][0]:a[i][1]], new, b[j1:j2]) + (False,)
    (s, _, same_s), (_, e, same_e) = image(first), image(last)
    s += lo - a[first][0] if same_s else 0
    e -= a[last][1] - hi if same_e else 0
    for tag, i1, _i2, j1, j2 in ops:
        if tag == 'insert' and i1 == last + 1 and b[j1][0] == e:
            e += len(re.match(r'\S*', new[e:b[j2 - 1][1]]).group())
        if tag == 'insert' and i1 == first and b[j2 - 1][1] == s:
            s -= len(re.search(r'\S*$', new[b[j1][0]:s]).group())
    return s, max(s, e)


def word_range(unit, raw_offset, word, text=None):
    """Where the word of a mark is in the unit's current text (or in ``text``, typed but not saved) -> ``(start, end)``.
    ``raw_offset``: its offset in ``text_raw``; ``word``: how the pipeline's text spells it (the OCR word of a flag, the
    corrected word of a correction).  ``None`` when the pipeline's text does not have it."""
    old = unit.get('text_ocrfix', unit['text']) if unit.get('ocr_edited') else unit['text']
    lo = text_offset(unit, raw_offset)
    if old[lo:lo + len(word)] != word:
        lo = nearest_word(old, word, lo)
    if lo is None or not word:
        return None
    return map_word(old, unit['text'] if text is None else text, lo, lo + len(word))


def _find_all(text, sub):
    i = text.find(sub)
    while i >= 0:
        yield i
        i = text.find(sub, i + 1)


def validate_review(original, text):
    """Check the edited review JSON of a page against the one that was shown.

    -> ``(changes, errors)``: ``changes`` maps unit id -> new text for every unit whose ``text`` differs; ``errors`` is a
    list of readable messages (empty when the JSON may be saved).  Only ``text`` of a unit may change."""
    try:
        new = json.loads(text)
    except ValueError as e:
        return {}, ['not valid JSON: %s' % e]
    if not isinstance(new, dict) or not isinstance(new.get('units'), list):
        return {}, ['the top level must be an object with a "units" list']
    errors = []
    for k in original:
        if k != 'units' and new.get(k) != original[k]:
            errors.append('"%s" must not be changed' % k)
    ou, nu = original['units'], new['units']
    if [u.get('unit_id') if isinstance(u, dict) else None for u in nu] != [u['unit_id'] for u in ou]:
        errors.append('units must not be added, removed, renamed or reordered')
        return {}, errors
    changes = {}
    for o, n in zip(ou, nu):
        for k in set(o) | set(n):
            if k != 'text' and n.get(k) != o.get(k):
                errors.append('%s: "%s" must not be changed' % (o['unit_id'], k))
        if not isinstance(n.get('text'), str):
            errors.append('%s: "text" must be a string' % o['unit_id'])
        elif n['text'] != o['text']:
            changes[o['unit_id']] = n['text']
    return ({} if errors else changes), errors


if __name__ == '__main__':
    import sys
    e = load_edits(sys.argv[1])
    print('%d edits' % len(e['units']))
