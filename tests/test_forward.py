"""Forward autocorrect: a word corrected by hand is corrected the same way in the later flags with the same OCR word."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'versio'))
import forward                                                       # noqa: E402
import ocr_decisions                                                 # noqa: E402
import pageindex                                                     # noqa: E402
import unit_edits as ue                                              # noqa: E402

RAW = ['Der vesten Bau, ein vesten Bau', 'Das vesten Tor und Vesten', 'Im vesten steht die vestenburg', 'Zum vesten']
WORDS = ('vesten', 'Vesten', 'vestenburg')


def _index(raw=RAW, first=1, decisions=None):
    pages, units, flags = [], [], []
    for i, t in enumerate(raw):
        uid = 'u%d' % (i + first)
        pages.append({'page': i + 1, 'blocks': [{'block_id': 'b%d' % i, 'kind': 'text', 'unit_id': uid, 'reading_order': 1,
                                                 'lines': [{'text': t, 'bbox': [0, 0, 300, 10]}]}]})
        units.append({'unit_id': uid, 'text': t, 'text_raw': t, 'source_block_ids': ['b%d' % i]})
        pos, seen = 0, {}
        for w in t.replace(',', ' ').split(' '):
            if w in WORDS:
                seen[w] = seen.get(w, 0) + 1
                flags.append({'unit': uid, 'offset': pos, 'token': w, 'key': '%s|%s|%d' % (uid, w, seen[w]), 'severity': 'high'})
            pos += len(w) + 1
    return pageindex.DocIndex({'pages': pages, 'units': units}, {'flags': flags}, decisions=decisions)


def _flags(ix, n):
    return [m for m in ix.page_marks(n) if m['kind'] == 'flag']


def _write(ix, edits, mark, new, skip=()):
    """What the window does: write the word of ``mark``, carry it on, store, apply."""
    u = ix.units[mark['unit']]
    s, e = ue.word_range(u, mark['offset'], mark['token'])
    changes = {mark['unit']: u['text'][:s] + new + u['text'][e:]}
    r = forward.carry(ix, mark, new, changes, skip)
    changes.update(r['texts'])
    for uid, t in changes.items():
        ue.set_edit(edits, ix.units[uid], t, r['forward'].get(uid))
        ue.revert(ix.units[uid])
    ue.apply_edits(ix.doc, edits)
    ix.refresh()
    return r


def _texts(ix):
    return [u['text'] for u in ix.doc['units']]


def test_later_equal_flags_are_corrected_and_earlier_or_other_words_are_not():
    ix, edits = _index(), ue.empty()
    r = _write(ix, edits, _flags(ix, 1)[1], 'festen')
    assert _texts(ix) == ['Der vesten Bau, ein festen Bau', 'Das festen Tor und Vesten', 'Im festen steht die vestenburg', 'Zum festen']
    assert (r['words'], r['pages'], r['skipped']) == (3, [2, 3, 4], 0)
    assert [m['cls'] for m in _flags(ix, 1)] == ['uncertain', 'human']
    assert [(m['cls'], m['after']) for m in _flags(ix, 2)] == [('forward', 'festen'), ('uncertain', None)]
    assert [x['forward'] for x in ix.page_rows()] == [0, 1, 1, 1]
    assert 'forward' not in edits['units']['u1']
    assert edits['units']['u2']['forward'] == [{'offset': 4, 'token': 'vesten', 'word': 'festen'}]
    assert '3 later words' in forward.summary(r, 'festen') and 'pages 2–4' in forward.summary(r, 'festen')


def test_two_equal_words_in_one_paragraph_and_a_longer_replacement():
    ix, edits = _index(['Ein vesten, ein vesten und ein vesten']), ue.empty()
    assert _write(ix, edits, _flags(ix, 1)[0], 'fe sten')['words'] == 2
    assert _texts(ix) == ['Ein fe sten, ein fe sten und ein fe sten']
    assert [m['cls'] for m in _flags(ix, 1)] == ['human', 'forward', 'forward']


def test_words_a_human_decided_are_left_alone():
    d = ocr_decisions.empty()
    ocr_decisions.resolve(d, 'u2|vesten|1')
    ix, edits = _index(decisions=d), ue.empty()
    _write(ix, edits, _flags(ix, 3)[0], 'Osten')
    _write(ix, edits, _flags(ix, 1)[0], 'festen')
    assert _texts(ix) == ['Der festen Bau, ein festen Bau', RAW[1], 'Im Osten steht die vestenburg', 'Zum festen']
    assert _flags(ix, 3)[0]['cls'] == 'human' and _flags(ix, 4)[0]['cls'] == 'forward'      # the latest correction wins


def test_a_second_correction_changes_the_forward_ones_and_the_ocr_word_takes_them_back():
    ix, edits = _index(), ue.empty()
    _write(ix, edits, _flags(ix, 1)[0], 'fetsen')
    _write(ix, edits, _flags(ix, 1)[0], 'festen')
    assert _texts(ix)[3] == 'Zum festen' and _flags(ix, 4)[0]['cls'] == 'forward'
    _write(ix, edits, _flags(ix, 3)[0], 'Westen')                     # a forward one corrected by hand: from there on
    assert [_flags(ix, n)[0]['cls'] for n in (2, 3, 4)] == ['forward', 'human', 'forward']
    assert _texts(ix)[1:] == ['Das festen Tor und Vesten', 'Im Westen steht die vestenburg', 'Zum Westen']
    r = _write(ix, edits, _flags(ix, 1)[0], 'vesten')
    assert _texts(ix) == [RAW[0], RAW[1], 'Im Westen steht die vestenburg', RAW[3]] and list(edits['units']) == ['u3']
    assert 'taken back' in forward.summary(r, 'vesten', back=True)


def test_pages_with_unsaved_changes_are_skipped():
    ix, edits = _index(), ue.empty()
    r = _write(ix, edits, _flags(ix, 1)[1], 'festen', skip=(3,))
    assert _texts(ix)[2] == RAW[2] and (r['words'], r['skipped']) == (2, 1) and '1 left alone' in forward.summary(r, 'festen')


def test_the_forward_flag_survives_a_new_run_and_new_unit_numbers():
    ix, edits = _index(), ue.empty()
    _write(ix, edits, _flags(ix, 1)[1], 'festen')
    again = _index(first=2)                                          # every unit has the next number now
    r = ue.apply_edits(again.doc, edits)
    again.refresh()
    assert _texts(again) == _texts(ix) and _flags(again, 2)[0]['cls'] == 'forward'
    edits = ue.rekey(edits, r)
    assert list(edits['units']) == ['u2', 'u3', 'u4', 'u5']
    _write(again, edits, _flags(again, 2)[1], 'Westen')               # an edit of the new u3 must not replace another's
    fresh = _index(first=2)
    assert ue.apply_edits(fresh.doc, edits)['stale'] == [] and _texts(fresh) == _texts(again)


def test_a_stale_edit_is_kept_when_its_number_is_used_again():
    old = {'units': [{'unit_id': 'u1', 'text': 'alt'}]}
    edits = ue.empty()
    ue.set_edit(edits, old['units'][0], 'ALT')
    new = {'units': [{'unit_id': 'u1', 'text': 'neu'}]}
    edits = ue.rekey(edits, ue.apply_edits(new, edits))
    ue.set_edit(edits, new['units'][0], 'NEU')
    assert ue.apply_edits(old, edits)['applied'] == ['u1'] and old['units'][0]['text'] == 'ALT'


def test_editing_another_word_keeps_the_flag_and_editing_the_word_drops_it():
    ix, edits = _index(), ue.empty()
    _write(ix, edits, _flags(ix, 1)[1], 'festen')
    u = ix.units['u2']
    for text, cls in (('Das festen Thor und Vesten', 'forward'), ('Das befesten Thor und Vesten', 'human')):
        ue.set_edit(edits, u, text)
        ue.apply_edits(ix.doc, edits)
        ix.refresh()
        assert _flags(ix, 2)[0]['cls'] == cls


# ---------------------------------------------------------------- the same correction three times in a row (learned)
def _book(words, kinds=None, decisions=None, left=None, first=1):
    """One page per word; ``kinds``: 'flag', 'auto' (the program corrected it from ``x<word>``) or '' (no mark)."""
    pages, units, flags = [], [], []
    for i, w in enumerate(words):
        uid, kind = 'u%d' % (i + first), (kinds or ['flag'] * len(words))[i]
        raw = 'Seite %d x%s da' % (i, w) if kind == 'auto' else 'Seite %d %s da' % (i, w)
        at, text = raw.index(('x' if kind == 'auto' else '') + w), 'Seite %d %s da' % (i, w)
        pages.append({'page': i + 1, 'blocks': [{'block_id': 'b%d' % i, 'kind': 'text', 'unit_id': uid, 'reading_order': 1,
                                                 'lines': [{'text': raw, 'bbox': [0, 0, 300, 10]}]}]})
        units.append({'unit_id': uid, 'text': text, 'text_raw': raw, 'source_block_ids': ['b%d' % i]})
        if kind == 'auto':
            units[-1]['ocr_corrections'] = [{'offset': at, 'before': 'x' + w, 'after': w, 'rule': 'lexicon'}]
        if kind == 'flag':
            flags.append({'unit': uid, 'offset': at, 'token': w, 'key': '%s|%s|1' % (uid, w), 'severity': 'high'})
    return pageindex.DocIndex({'pages': pages, 'units': units}, {'flags': flags}, decisions=decisions, left=left)


def _hand(ix, edits, page, new):
    """A human writes the word of a page, and nothing else happens."""
    m = ix.page_marks(page)[0]
    _store(ix, edits, forward.carry(ix, m, new, {}, later=False), {m['unit']: ix.units[m['unit']]['text'].replace(
        m['now'] or forward.form(m), new)})


def _store(ix, edits, r, texts=None):
    ue.store(ix.doc, edits, {**(texts or {}), **r['texts']}, r['forward'], r['left'])
    ix.left = edits.get('left', {})
    ix.refresh()


def _learn(ix, edits, **kw):
    r = forward.learned(ix, **kw)
    _store(ix, edits, r)
    return r


def _word(ix, page):
    return ix.doc['units'][page - 1]['text'].split()[2]


def test_three_equal_corrections_in_a_row_change_every_later_marked_word():
    ix, edits = _book(['Rotz'] * 7, ['flag', 'auto', 'auto', 'auto', 'flag', '', 'auto']), ue.empty()
    for page in (2, 3):
        _hand(ix, edits, page, 'Roß')
        assert _learn(ix, edits)['words'] == 0
    _hand(ix, edits, 4, 'Roß')
    r = _learn(ix, edits)
    assert [_word(ix, n) for n in range(1, 8)] == ['Rotz', 'Roß', 'Roß', 'Roß', 'Roß', 'Rotz', 'Roß']     # not the earlier, not the unmarked
    assert [ix.page_marks(n)[0]['cls'] for n in (1, 4, 5, 7)] == ['uncertain', 'human', 'forward', 'forward']
    m = ix.page_marks(7)[0]
    assert (m['now'], m['after'], m['token']) == ('Roß', 'Rotz', 'xRotz')
    assert 'pages 5–7' in forward.learned_summary(r) and '2 later' in forward.learned_summary(r)
    assert _learn(ix, edits)['words'] == 0


def test_another_correction_or_an_accepted_word_ends_the_row():
    d = ocr_decisions.empty()
    ocr_decisions.resolve(d, 'u3|Nat|1')
    ix, edits = _book(['Nat'] * 6, decisions=d), ue.empty()
    for page in (1, 2, 4):
        _hand(ix, edits, page, 'Rat')
    assert _learn(ix, edits)['words'] == 0
    ix, edits = _book(['Nat'] * 6), ue.empty()
    for page, new in ((1, 'Rat'), (2, 'Rat'), (3, 'Not'), (4, 'Rat')):
        _hand(ix, edits, page, new)
    assert _learn(ix, edits)['words'] == 0


def test_a_replacement_chosen_in_the_menu_counts():
    d = ocr_decisions.empty()
    ocr_decisions.resolve(d, 'u2|Nat|1', 'Rat')
    ix, edits = _book(['Nat'] * 4, decisions=d), ue.empty()
    for page in (1, 3):
        _hand(ix, edits, page, 'Rat')
    assert _learn(ix, edits)['words'] == 1 and _word(ix, 4) == 'Rat'


def test_pages_read_later_get_the_correction_and_a_word_put_back_stays():
    ix, edits = _book(['Nat'] * 3), ue.empty()
    for page in (1, 2, 3):
        _hand(ix, edits, page, 'Rat')
    more = _book(['Nat'] * 6, ['flag'] * 4 + ['auto', 'flag'])
    ue.apply_edits(more.doc, edits)
    more.refresh()
    assert _learn(more, edits)['words'] == 3
    for page in (4, 5):                                              # the flag and the program's own correction
        m = more.page_marks(page)[0]
        r = forward.carry(more, m, 'Nat', {}, later=False)
        _store(more, edits, r, {m['unit']: more.units[m['unit']]['text'].replace('Rat', 'Nat')})
        assert _word(more, page) == 'Nat' and more.page_marks(page)[0]['cls'] in ('uncertain', 'auto')
    assert _learn(more, edits)['words'] == 0
    again = _book(['Nat'] * 6, ['flag'] * 4 + ['auto', 'flag'], left=edits['left'])           # opened again
    ue.apply_edits(again.doc, edits)
    again.refresh()
    assert _learn(again, edits)['words'] == 0 and [_word(again, n) for n in (4, 5, 6)] == ['Nat', 'Nat', 'Rat']


def test_units_with_unsaved_text_are_left_alone():
    ix, edits = _book(['Nat'] * 5), ue.empty()
    for page in (1, 2, 3):
        _hand(ix, edits, page, 'Rat')
    assert _learn(ix, edits, skip_units={'u4': 'x'})['words'] == 1 and _word(ix, 4) == 'Nat'
    assert _learn(ix, edits, words={'Tor'})['words'] == 0
