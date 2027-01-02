#!/usr/bin/env python3
"""Forward autocorrect: a word a human corrected is corrected the same way further on in the book (no GUI toolkit).

The OCR makes the same mistake again and again.  Two rules, both for *exactly* the same word (same case):

* ``carry``: when a human writes the right word over a flagged one, the later flags nobody has decided yet get it, too.
* ``learned``: when a human gave the same word the same correction ``TIMES`` times in a row, every later *marked* word that
  reads like it gets the correction: flags and the words the program corrected itself (``form``: how the text spells
  them).  It is asked after every correction and when a book is loaded, so it reaches pages that were read later.  Words
  without a mark are left alone: they are in the dictionary, and a passage in old spelling would change the whole book.

Nobody has compared those words with the page, so they are kept apart from human corrections: ``review/unit_edits.json``
lists them in the unit's ``forward`` entries (``unit_edits.py``) and their marks have the class ``forward`` until a human
confirms or changes them.  A later human correction of the same word also changes the forward ones after it; writing the
word itself puts it back there.  A word put back is noted (``unit_edits.leave``) and not corrected forward again.
"""
import collections

import unit_edits

OPEN = ('uncertain', 'watch')
TIMES = 3                                     # the same correction in a row that makes it a rule for the marked words


def form(m):
    """How the pipeline's text spells the word of a mark: of a flag the OCR word, of a correction the corrected word.  A
    flag that a human's decision replaced in a run (kind ``human``) counts as the flag it was."""
    return ((m['after'] if m['kind'] == 'auto' else None) or m['token'] or '').strip()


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
    """The marks after ``mark`` in the book with the same word that were corrected forward; for a flag also the open flags."""
    marks, word = ix.all_marks(), form(mark)
    here = next((_place(ix, m) for m in marks if _same(m, mark)), None)
    if here is None or not word:
        return []
    return sorted((m for m in marks if form(m) == word and _place(ix, m) > here
                   and (m['cls'] == 'forward' or (mark['kind'] == m['kind'] == 'flag' and m['cls'] in OPEN and not m['decision']
                                                  and not m['left']))), key=lambda m: _place(ix, m))


class _Plan:
    """The texts and forward entries that change, unit by unit."""

    def __init__(self, ix, texts=None):
        self.ix, self.given = ix, texts or {}
        self.texts, self.entries, self.pages, self.left, self.words, self.skipped = {}, {}, set(), [], 0, 0

    def drop(self, m):
        """-> the entries of the mark's unit, without one for the mark."""
        uid = m['unit']
        have = self.entries.get(uid, self.ix.units[uid].get('ocr_forward', []))
        self.entries[uid] = [dict(e) for e in have if e['offset'] != m['offset']]
        return self.entries[uid]

    def put(self, m, new):
        """Write ``new`` for the word of ``m``; the word itself takes a forward correction back."""
        uid, unit, word = m['unit'], self.ix.units[m['unit']], form(m)
        text = self.texts.get(uid, self.given.get(uid, unit['text']))
        now = m['now'] if m['cls'] == 'forward' else word
        r = unit_edits.word_range(unit, m['offset'], word, text)
        at = unit_edits.nearest_word(text, now, r[0]) if r else None
        if at is None or not (at < r[1] and at + len(now) > r[0]):             # not where it should be: leave it alone
            return
        self.texts[uid] = text[:at] + new + text[at + len(now):]
        entries = self.drop(m)
        if new != word:
            e = {'offset': m['offset'], 'token': word, 'word': new}
            entries.append(dict(e, raw=m['token']) if m['kind'] == 'auto' else e)
        else:
            self.left.append((uid, m['offset']))
        self.pages.update(m['_pages'][:1])
        self.words += 1

    def result(self):
        return {'texts': self.texts, 'forward': self.entries, 'left': self.left, 'words': self.words, 'pages': sorted(self.pages),
                'skipped': self.skipped}


def carry(ix, mark, new, texts, skip_pages=(), later=True):
    """Correct the later same words like ``mark``, which a human just changed to ``new`` (``later`` false: only this one).

    ``texts``: unit id -> text of the units saved in the same step (wins over the text in ``ix``).  Units that touch a page
    of ``skip_pages`` are left alone.  -> ``{'texts': {unit id: text}, 'forward': {unit id: entries}, 'left': [(unit id,
    offset)], 'words': n, 'pages': [...], 'skipped': n}``; the first three are what ``MainWindow.commit_edits`` takes."""
    plan, back = _Plan(ix, texts), new == form(mark)
    if ix.units[mark['unit']].get('ocr_forward'):                              # the word itself is a human's now
        plan.drop(mark)
    if back:
        plan.left.append((mark['unit'], mark['offset']))
    for m in later_marks(ix, mark) if later else ():
        if back and m['cls'] != 'forward':
            continue
        if set(m['_pages']) & set(skip_pages):
            plan.skipped += 1
            continue
        plan.put(m, new)
    return plan.result()


def _decided(ix, m):
    """The word a human gave the text for the word of ``m`` (the word itself: it is right); ``None``: not known."""
    unit, word = ix.units[m['unit']], form(m)
    was = m['after'] if m['kind'] == 'human' and m['after'] else word           # how the pipeline's text spells it
    now = was
    if unit.get('ocr_edited'):
        r = unit_edits.word_range(unit, m['offset'], was)
        now = unit['text'][r[0]:r[1]].strip() if r else None
    d = m['decision'] or ''
    if now == word and d.startswith('replaced:'):                               # decided, but not in the text before the next run
        now = d.split(':', 1)[1].strip()
    return now or None


def learned(ix, words=None, skip_units=()):
    """Correct the marked words that come after ``TIMES`` equal corrections of the same word in a row.  A word corrected
    otherwise, accepted as it is or put back ends the row.  ``words``: only these (see ``form``); units in ``skip_units`` are
    left alone.  -> like ``carry``."""
    plan, rows = _Plan(ix), {}
    marks = [m for m in ix.all_marks() if form(m) and (words is None or form(m) in words)]
    human = collections.Counter(form(m) for m in marks if m['cls'] == 'human')
    for m in sorted((m for m in marks if human[form(m)] >= TIMES), key=lambda m: _place(ix, m)):
        word = form(m)
        new, n = rows.get(word, (None, 0))
        if m['cls'] == 'human':
            got = _decided(ix, m)
            if got == word:
                rows.pop(word, None)
            elif got:
                rows[word] = (got, n + 1 if got == new else 1)
        elif m['left']:
            rows.pop(word, None)
        elif n >= TIMES and m['unit'] not in skip_units and not (m['cls'] == 'forward' and m['now'] == new):
            plan.put(m, new)
    return plan.result()


def learned_summary(result):
    """What ``learned`` did, in one sentence (``''`` for nothing)."""
    n, pages = result['words'], result['pages']
    return '' if not n else 'Corrected %d times in a row: %d later marked word%s corrected the same way (%s, light green).' % (
        TIMES, n, '' if n == 1 else 's', 'page %d' % pages[0] if len(pages) == 1 else 'pages %d\u2013%d' % (pages[0], pages[-1]))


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
