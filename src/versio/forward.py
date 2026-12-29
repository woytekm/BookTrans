#!/usr/bin/env python3
"""Forward autocorrect: a word a human corrected is corrected the same way further on in the book (no GUI toolkit).

The OCR makes the same mistake again and again.  When a human writes the right word over a flagged one, the later flags
nobody has decided yet and that have *exactly* the same OCR word (same case) get the same correction.  Nobody has
compared those with the page, so they are kept apart from human corrections: ``review/unit_edits.json`` lists them in the
unit's ``forward`` entries (``unit_edits.py``) and their marks have the class ``forward`` until a human confirms or
changes them.  A later human correction of the same OCR word also changes the forward ones after it; writing the OCR
word itself puts it back there.
"""
import unit_edits

OPEN = ('uncertain', 'watch')


def _place(ix, m):
    """Sort key of a mark (of ``DocIndex.all_marks``) in the reading order of the book."""
    at = [ix.block[f.block] for f in m['_frags'] if f.block in ix.block]
    if at:
        page, block = min(at, key=lambda e: (e[0], e[1].get('reading_order', 0)))
        return page, block.get('reading_order', 0), m['unit'], m['offset']
    return (m['_pages'] or [0])[0], -1, m['unit'], m['offset']


def _same(a, b):
    return all(a[k] == b[k] for k in ('unit', 'offset', 'length', 'kind'))


def later_marks(ix, mark):
    """The flags after ``mark`` in the book with the same OCR word that are open or were corrected forward."""
    marks = ix.all_marks()
    here = next((_place(ix, m) for m in marks if _same(m, mark)), None)
    if here is None or mark['kind'] != 'flag' or not mark['token']:
        return []
    return sorted((m for m in marks if m['kind'] == 'flag' and m['token'] == mark['token'] and _place(ix, m) > here
                   and (m['cls'] == 'forward' or (m['cls'] in OPEN and not m['decision']))), key=lambda m: _place(ix, m))


def carry(ix, mark, new, texts, skip_pages=()):
    """Correct the later same words like ``mark``, which a human just changed to ``new``.

    ``texts``: unit id -> text of the units saved in the same step (wins over the text in ``ix``).  Units that touch a page
    of ``skip_pages`` are left alone.  -> ``{'texts': {unit id: text}, 'forward': {unit id: entries}, 'words': n,
    'pages': [...], 'skipped': n}``; ``texts`` and ``forward`` are what ``MainWindow.commit_edits`` takes."""
    token, back = mark['token'], new == mark['token']
    out, entries, pages, skipped, n = {}, {}, set(), 0, 0

    def unit_entries(uid):
        return entries.setdefault(uid, [dict(e) for e in ix.units[uid].get('ocr_forward', [])])
    if mark['kind'] == 'flag' and ix.units[mark['unit']].get('ocr_forward'):       # the word itself is a human's now
        entries[mark['unit']] = [e for e in unit_entries(mark['unit']) if e['offset'] != mark['offset']]
    for m in later_marks(ix, mark):
        if back and m['cls'] != 'forward':
            continue
        uid, unit = m['unit'], ix.units[m['unit']]
        if set(m['_pages']) & set(skip_pages):
            skipped += 1
            continue
        text = out.get(uid, texts.get(uid, unit['text']))
        now = m['after'] if m['cls'] == 'forward' else token
        r = unit_edits.word_range(unit, m['offset'], token, text)
        at = unit_edits.nearest_word(text, now, r[0]) if r else None
        if at is None or not (at < r[1] and at + len(now) > r[0]):             # not where it should be: leave it alone
            continue
        out[uid] = text[:at] + new + text[at + len(now):]
        entries[uid] = [e for e in unit_entries(uid) if e['offset'] != m['offset']]
        if not back:
            entries[uid].append({'offset': m['offset'], 'token': token, 'word': new})
        pages.update(m['_pages'][:1])
        n += 1
    return {'texts': out, 'forward': entries, 'words': n, 'pages': sorted(pages), 'skipped': skipped}


def summary(result, new, back=False):
    """What ``carry`` did, in one sentence (``''`` for nothing)."""
    n, pages, s = result['words'], result['pages'], ''
    if n:
        where = 'page %d' % pages[0] if len(pages) == 1 else 'pages %d–%d' % (pages[0], pages[-1])
        s = ('%d later forward correction%s taken back (%s).' if back else
             'Forward autocorrect: %d later word%s corrected the same way (%s, light green).') % (n, '' if n == 1 else 's', where)
    if result['skipped']:
        s += '%s%d left alone: another window has unsaved changes there.' % ('  ' if s else '', result['skipped'])
    return s
