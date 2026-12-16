#!/usr/bin/env python3
"""Human edits of unit texts (no GUI toolkit, testable alone).

A human compares the scan with the OCR-corrected text of a unit (paragraph) and fixes it.  The fix is stored apart from
the pipeline output, in ``review/unit_edits.json`` of the GUI project::

    {"schema": "1.0", "units": {"u0004": {"base": "<sha1 of text_raw>", "text": "...", "edited": "2026-11-17T21:30:02"}}}

``apply_edits`` puts the edits on a document (used by the GUI when it loads a project and meant for ``ocrfix.py run``,
so that a re-run reproduces the edits).  ``base`` ties an edit to the OCR text it was made against: unit ids are renumbered
on every pipeline run, so an edit is attached to the unit with the same hash, and not applied at all when no unit has it
(*stale*: the OCR changed under it).

``validate_review`` checks a page's review JSON as edited in the GUI: only a unit's ``text`` may change.
``edit_touches`` tells whether an edit changed the word of an OCR flag (that flag then counts as decided by the human;
the other flags of the paragraph stay open).
"""
import difflib
import hashlib
import json
import os
import time
from pathlib import Path

SCHEMA = '1.0'


def text_hash(unit):
    """Hash of what the OCR read (``text_raw``; ``text`` for a document that was never corrected)."""
    return hashlib.sha1(unit.get('text_raw', unit.get('text', '')).encode('utf-8')).hexdigest()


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


def set_edit(edits, unit, text):
    """Record ``text`` as the human text of ``unit`` (a unit of the document *without* this edit applied).
    An edit that equals the pipeline's text is removed instead.  -> True when an edit is stored."""
    base_text = unit.get('text_ocrfix', unit['text'])
    if text == base_text:
        edits['units'].pop(unit['unit_id'], None)
        return False
    edits['units'][unit['unit_id']] = {'base': text_hash(unit), 'text': text,
                                       'edited': time.strftime('%Y-%m-%dT%H:%M:%S')}
    return True


def apply_edits(doc, edits):
    """Apply ``edits`` to ``doc`` in place.  -> ``{'applied': [unit ids], 'stale': [edit keys]}``.

    The unit gets ``text`` = the human text, ``ocr_edited`` = True and ``text_ocrfix`` = the text the pipeline made
    (kept so that an edit can be undone).  Idempotent: a document that already carries the edit is left as it is."""
    by_id = {u['unit_id']: u for u in doc.get('units', [])}
    by_hash = {}
    for u in doc.get('units', []):
        by_hash.setdefault(text_hash(u), []).append(u)
    applied, stale = [], []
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
        applied.append(u['unit_id'])
    return {'applied': applied, 'stale': stale}


def revert(unit):
    """Take a human edit off a unit (back to the text the pipeline made)."""
    if unit.get('ocr_edited'):
        unit['text'] = unit.pop('text_ocrfix', unit['text'])
        unit.pop('ocr_edited', None)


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
    sm = difflib.SequenceMatcher(None, old, unit.get('text', ''), autojunk=False)
    return [(i1, i2) for tag, i1, i2, _j1, _j2 in sm.get_opcodes() if tag != 'equal']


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
    for a, b in ranges:
        if (a < hi and b > lo) or (a == b and lo <= a <= hi):
            return True
    return False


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
