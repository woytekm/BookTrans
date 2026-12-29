"""Human corrections of the Polish translation (no GUI toolkit, testable alone).

A human polishes the translation of a block (a comma, a word) in the render window.  The corrected text is kept apart
from the machine translation, in ``review/text_edits.json``, so that a new translation run never overwrites it::

    {"schema": "booktrans.text_edits/2",
     "edits": {"<fingerprint of the German text>": {"pl": "corrected Polish", "unit": "u0040", "german": "...",
                                                        "saved": "2026-11-19T08:40"}}}

An edit is keyed by a fingerprint of the **German text the unit was translated from**, not by the unit number: unit
numbers change when the pipeline runs again, the German of a block does not (unless its OCR is corrected).  ``unit``
and ``saved`` are only there for a human reading the file.  A unit whose German changed no longer matches its edit:
the edit is *orphaned* - listed, never applied to a text it was not written for, never deleted silently.  Only when a new
reading of the scan differs by a letter or two (``same_text``, against the ``german`` kept with the edit) it goes along (``follow``).

``apply`` puts the edits over the machine translation (``translations.json`` stays as the translation wrote it); the
renderer and the render window use the result.  Every save keeps one backup (``text_edits.json.bak``).
"""
import difflib
import hashlib
import json
import os
import re
import time
from pathlib import Path

from typeset import renumber_headings

SCHEMA = 'booktrans.text_edits/2'
FOUR_SIZES = 'booktrans.text_edits/1'                   # before 0.94: <h1>…<h4>, now <h4>…<h7>


def fingerprint(german):
    """Short, stable id of a German text (whitespace folded)."""
    t = re.sub(r'\s+', ' ', str(german or '')).strip()
    return hashlib.sha1(t.encode('utf-8')).hexdigest()[:16]


def empty():
    return {'schema': SCHEMA, 'edits': {}}


def load(path):
    p = Path(path)
    if not p.exists():
        return empty()
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
    except ValueError as e:
        raise ValueError('%s does not parse: %s' % (p, e))
    if not isinstance(d, dict) or not isinstance(d.get('edits'), dict):
        raise ValueError('%s is not a text edits file' % p)
    if d.get('schema', FOUR_SIZES) == FOUR_SIZES:      # kept at the size it was given; the file changes with the next save
        for e in d['edits'].values():
            if isinstance(e, dict) and isinstance(e.get('pl'), str):
                e['pl'] = renumber_headings(e['pl'])
        d['schema'] = SCHEMA
    return d


def save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():                                     # one backup of the previous state
        os.replace(str(p), str(p.with_name(p.name + '.bak')))
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


def german_of(uid, trans_units, doc=None):
    """The German text unit ``uid`` was translated from: the translation's ``source``, else the document's text."""
    src = (trans_units.get(uid) or {}).get('source')
    if src:
        return src
    for u in (doc or {}).get('units', []):
        if u.get('unit_id') == uid:
            return u.get('text', '')
    return ''


def apply(trans, edits, doc=None):
    """The translation with the human edits over it: (translation, applied unit ids, orphaned edits).  Edited units
    get ``pl`` = the human text, ``pl_machine`` = the translation's, ``edited`` = True.  ``trans`` is not changed."""
    units = dict(trans.get('units', {}))
    by_fp = {}
    for uid in units:
        by_fp.setdefault(fingerprint(german_of(uid, units, doc)), []).append(uid)
    applied, used = [], set()
    for fp, e in edits.get('edits', {}).items():
        for uid in by_fp.get(fp, []):
            u = dict(units[uid])
            u['pl_machine'] = u.get('pl', '')
            u['pl'] = e.get('pl', '')
            u['edited'] = True
            units[uid] = u
            applied.append(uid)
            used.add(fp)
    orphans = [dict(e, fingerprint=fp) for fp, e in edits.get('edits', {}).items() if fp not in used]
    return dict(trans, units=units), sorted(applied), orphans


def same_text(a, b):
    """True when two German texts are one text read twice: nearly all letters alike, the same numbers, not short."""
    a, b = (re.sub(r'\W+', '', str(t or '')).casefold() for t in (a, b))
    return min(len(a), len(b)) >= 20 and re.findall(r'\d+', a) == re.findall(r'\d+', b) \
        and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.96


def follow(data, trans, doc=None):
    """Give edits whose German was read a little differently the new German's fingerprint, and note the German of the
    others (edits saved before 0.84 have none).  Changes ``data`` (the caller saves it with the next edit); -> how many
    edits moved."""
    units = trans.get('units', {})
    german = {}
    for uid in units:
        g = german_of(uid, units, doc)
        german.setdefault(fingerprint(g), g)
    edits, moved = data['edits'], 0
    for fp in list(edits):
        if fp in german:
            edits[fp].setdefault('german', german[fp])
            continue
        old = edits[fp].get('german')
        hits = [f for f, g in german.items() if old and f not in edits and abs(len(g) - len(old)) <= 0.1 * len(old) and same_text(old, g)]
        if len(hits) == 1:                                  # two alike: a human decides
            edits[hits[0]] = dict(edits.pop(fp), german=german[hits[0]])
            moved += 1
    return moved


def set_edit(data, german, uid, pl, machine=None):
    """Store a human text for the unit with this German (``pl`` equal to the ``machine`` text removes the edit).
    -> the fingerprint."""
    fp = fingerprint(german)
    if machine is not None and pl.rstrip(' ') in (str(machine).rstrip(' '), str(machine).strip()):
        data['edits'].pop(fp, None)
    else:
        data['edits'][fp] = {'pl': pl, 'unit': uid, 'german': german, 'saved': time.strftime('%Y-%m-%dT%H:%M')}
    return fp


def remove(data, fp):
    return data['edits'].pop(fp, None) is not None


def warnings(pl):
    """What the translation checks would say about a human text (``translate.punctuation_problems`` and
    ``tag_problems`` with all the renderer's tags: <i> <b> <sp> <f2> to <f4> <sup>): shown as a warning, the human decides."""
    import translate as T
    from typeset import TAGS
    out = list(T.punctuation_problems(pl))
    tags = T.tag_problems(pl, allowed=TAGS)              # a human may use every tag the renderer knows
    if tags:
        out.append(tags)
    return out
