"""Which translation belongs to which unit of the document, by the German text and not by the unit's number.

Unit numbers run through the book, so a spread read again shifts the numbers after it.  Until the translation has run again,
``translations.json`` still has the old ones; taken by number, texts would land in the wrong blocks."""
import difflib
import json
import re
from pathlib import Path

LIKE = 0.8                       # two texts that are one text read twice, or corrected since, share at least this much
SHORT = 12                       # letters: a shorter text must be the same


def _plain(text):
    return re.sub(r'\W+', '', re.sub(r'<[^>]*>', '', str(text or ''))).casefold()


def like(a, b):
    """How much two plain texts have in common (0 to 1); 0 when it cannot reach ``LIKE``."""
    if a == b:
        return 1.0
    if min(len(a), len(b)) < SHORT:
        return 0.0
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if m.real_quick_ratio() < LIKE or m.quick_ratio() < LIKE:
        return 0.0
    r = m.ratio()
    return r if r >= LIKE else 0.0


def source_texts(doc, folder=None):
    """{unit id: [the texts it may have been translated from]}: as read, and as corrected (``document.corrected.json``)."""
    out = {u['unit_id']: [u.get('text', '')] for u in doc.get('units', [])}
    f = Path(folder or doc.get('_dir') or '.') / 'document.corrected.json'
    try:
        corrected = json.loads(f.read_text(encoding='utf-8')).get('units', []) if f.exists() else []
    except (OSError, ValueError):
        corrected = []
    for u in corrected:
        if u.get('unit_id') in out:
            out[u['unit_id']].append(u.get('text', ''))
    return out


def align(doc, trans, folder=None):
    """``trans`` with every translation under the number its text has in ``doc`` now.  -> (translations, {new number: old
    number} of the moved ones, [units whose number has the translation of another text, and none of their own]).  Entries without a ``source``
    (made by hand, or by another program) and an emptied unit stay where they are."""
    units = trans.get('units', {})
    texts = {u: [_plain(t) for t in ts] for u, ts in source_texts(doc, folder).items()}
    if not texts or not any(isinstance(e, dict) and e.get('source') for e in units.values()):
        return trans, {}, []
    src = {u: _plain(e['source']) for u, e in units.items() if isinstance(e, dict) and str(e.get('source') or '').strip()}
    out = {u: e for u, e in units.items() if u not in src}                   # no source, or an emptied one: by number
    left, taken = [], set()
    for u, ts in texts.items():
        if u in out:
            continue
        if u in src and src[u] in ts:                                        # as it should be: nearly always all of them
            out[u] = units[u]
            taken.add(u)
        else:
            left.append(u)
    by_text = {}
    for u, s in src.items():
        if u not in taken:
            by_text.setdefault(s, []).append(u)
    moved, rest = {}, []

    def take(u, old):
        out[u] = units[old]
        taken.add(old)
        if old != u:
            moved[u] = old
    for u in left:
        old = next((o for t in texts[u] if t for o in by_text.get(t, ()) if o not in taken), None)
        take(u, old) if old else rest.append(u)
    lost = []
    for u in rest:                                                           # corrected since, or read a little differently
        best = max(((max(like(src[o], t) for t in texts[u]), o == u, o) for o in src if o not in taken), default=(0, 0, None))
        if best[0]:
            take(u, best[2])
        elif u in units and any(texts[u]):
            lost.append(u)
    if not moved and not lost:
        return trans, {}, []
    out.update({u: e for u, e in units.items() if u not in texts and u not in taken})       # (a picture turned into text, say)
    return dict(trans, units=out), moved, lost
