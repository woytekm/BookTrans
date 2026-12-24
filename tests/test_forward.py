"""Forward autocorrect: a word corrected by hand is corrected the same way in the later flags with the same OCR word."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'booktrans'))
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
