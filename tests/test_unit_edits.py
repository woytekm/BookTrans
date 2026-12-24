import json

import pytest

import unit_edits as ue


def _unit(uid, raw, text=None):
    return {'unit_id': uid, 'text_raw': raw, 'text': text if text is not None else raw}


def _doc():
    return {'units': [_unit('u0001', 'Das Portal ist alt', 'Das Portal ist alt'),
                      _unit('u0002', 'Der Spitzbogen fin', 'Der Spitzbogen find')]}


def test_edit_is_tied_to_the_hash_of_the_ocr_text_and_applied():
    doc, edits = _doc(), ue.empty()
    assert ue.set_edit(edits, doc['units'][1], 'Der Spitzbogen fin.')
    e = edits['units']['u0002']
    assert e['base'] == ue.text_hash(doc['units'][1]) and e['text'] == 'Der Spitzbogen fin.'
    r = ue.apply_edits(doc, edits)
    u = doc['units'][1]
    assert r == {'applied': ['u0002'], 'stale': [], 'moved': {}}
    assert u['text'] == 'Der Spitzbogen fin.' and u['ocr_edited'] and u['text_ocrfix'] == 'Der Spitzbogen find'
    assert u['text_raw'] == 'Der Spitzbogen fin'                # what the OCR read is never touched
    ue.apply_edits(doc, edits)                                   # idempotent
    assert u['text_ocrfix'] == 'Der Spitzbogen find'


def test_an_edit_equal_to_the_pipeline_text_is_removed_and_revert_restores_it():
    doc, edits = _doc(), ue.empty()
    ue.set_edit(edits, doc['units'][1], 'xx')
    ue.apply_edits(doc, edits)
    u = doc['units'][1]
    assert not ue.set_edit(edits, u, 'Der Spitzbogen find') and edits['units'] == {}      # back to the pipeline text
    ue.revert(u)
    assert u['text'] == 'Der Spitzbogen find' and 'ocr_edited' not in u and 'text_ocrfix' not in u


def test_renumbered_units_keep_their_edit_and_changed_ocr_makes_it_stale():
    doc, edits = _doc(), ue.empty()
    ue.set_edit(edits, doc['units'][1], 'Der Spitzbogen fin.')
    renum = {'units': [_unit('u0001', 'Der Spitzbogen fin', 'Der Spitzbogen find'), _unit('u0002', 'Etwas Neues')]}
    assert ue.apply_edits(renum, edits) == {'applied': ['u0001'], 'stale': [], 'moved': {'u0002': 'u0001'}}      # same hash, new number
    assert renum['units'][0]['text'] == 'Der Spitzbogen fin.' and renum['units'][1]['text'] == 'Etwas Neues'
    changed = {'units': [_unit('u0001', 'Das Portal'), _unit('u0002', 'Der Spitzbogen fim')]}   # the OCR read it differently
    assert ue.apply_edits(changed, edits) == {'applied': [], 'stale': ['u0002'], 'moved': {}}
    assert changed['units'][1]['text'] == 'Der Spitzbogen fim'
    twin = {'units': [_unit('u0007', 'same'), _unit('u0008', 'same')]}                # ambiguous hash: not guessed
    e2 = {'units': {'u0001': {'base': ue.text_hash(twin['units'][0]), 'text': 'x'}}}
    assert ue.apply_edits(twin, e2)['stale'] == ['u0001']


def test_save_and_load_round_trip_and_bad_files(tmp_path):
    p = tmp_path / 'review' / 'unit_edits.json'
    assert ue.load_edits(p) == ue.empty()
    e = ue.empty()
    e['units']['u1'] = {'base': 'h', 'text': 'Größe – „Zitat“', 'edited': 'now'}
    ue.save_edits(p, e)
    assert ue.load_edits(p) == e and not list(p.parent.glob('*.tmp'))
    assert 'Größe' in p.read_text(encoding='utf-8')               # not escaped to ö
    p.write_text('[1]')
    with pytest.raises(ValueError):
        ue.load_edits(p)
    p.write_text('{oops')
    with pytest.raises(ValueError):
        ue.load_edits(p)


def _review():
    return {'schema': '1.0', 'page': 1, 'units': [
        {'unit_id': 'u0001', 'role': 'paragraph', 'blocks': ['b1'], 'text_raw': 'a b', 'text': 'a b', 'edited': False},
        {'unit_id': 'u0002', 'role': 'heading', 'blocks': ['b2'], 'text_raw': 'c d', 'text': 'c d', 'edited': False}]}


def test_validate_accepts_text_changes_only():
    orig = _review()
    new = json.loads(json.dumps(orig))
    new['units'][1]['text'] = 'c D'
    assert ue.validate_review(orig, json.dumps(new)) == ({'u0002': 'c D'}, [])
    assert ue.validate_review(orig, json.dumps(orig)) == ({}, [])


@pytest.mark.parametrize('mutate, needle', [
    (lambda r: r['units'][0].__setitem__('text_raw', 'x'), 'text_raw'),
    (lambda r: r['units'][0].__setitem__('role', 'heading'), 'role'),
    (lambda r: r['units'][0].__setitem__('text', 5), 'string'),
    (lambda r: r['units'].pop(), 'added, removed'),
    (lambda r: r['units'].reverse(), 'added, removed'),
    (lambda r: r.__setitem__('page', 9), 'page'),
])
def test_validate_refuses_structural_changes(mutate, needle):
    orig = _review()
    new = json.loads(json.dumps(orig))
    mutate(new)
    changes, errors = ue.validate_review(orig, json.dumps(new))
    assert changes == {} and any(needle in e for e in errors), errors


def test_validate_reports_broken_json_with_position():
    changes, errors = ue.validate_review(_review(), '{"units": [')
    assert changes == {} and 'not valid JSON' in errors[0] and 'line' in errors[0]
    assert ue.validate_review(_review(), '[]')[1]


def test_ocrfix_applies_human_edits_after_the_correction(tmp_path):
    import ocrfix
    doc = {'units': [_unit('u0001', 'Das Portal ist alt', 'Das Portal ist alt'),
                     _unit('u0002', 'Der Spitzbogen fin', 'Der Spitzbogen find')], 'ocr_correction': {'version': 1}}
    edits = ue.empty()
    ue.set_edit(edits, doc['units'][1], 'Der Spitzbogen fin.')
    p = tmp_path / 'review' / 'unit_edits.json'
    ue.save_edits(p, edits)
    assert ocrfix.apply_human_edits(doc, None) is None
    r = ocrfix.apply_human_edits(doc, p)
    assert r['applied'] == ['u0002'] and doc['units'][1]['text'] == 'Der Spitzbogen fin.' and doc['units'][0]['text'] == 'Das Portal ist alt'
    assert doc['ocr_correction']['edits_applied'] == 1
    assert ocrfix.apply_human_edits({'units': [_unit('u0002', 'Der Spitzbogen fin')]}, tmp_path / 'missing.json')['applied'] == []


def test_booktrans_passes_edits_and_the_aggressive_flag_to_ocrfix(monkeypatch, tmp_path):
    import importlib.util
    import booktrans
    calls = []
    monkeypatch.setattr(booktrans, 'run', lambda cmd: calls.append([str(c) for c in cmd]))
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: object())
    monkeypatch.setattr(booktrans.Path, 'exists', lambda self: True)
    assert booktrans.ocr_correct(tmp_path, suggest=False, aggressive=True, edits=tmp_path / 'e.json', decisions=tmp_path / 'd.json')
    c = calls[0]
    assert c[c.index('--decisions') + 1].endswith('d.json') and '--aggressive' in c and '--no-suggest' in c and c[c.index('--edits') + 1].endswith('e.json')
    calls.clear()
    booktrans.ocr_correct(tmp_path, suggest=True)
    assert '--aggressive' not in calls[0] and '--edits' not in calls[0] and '--decisions' not in calls[0] and '--no-suggest' not in calls[0]


# ---------------------------------------------------------------- which flags an edit decides
def _edited(raw, corrected, human, corrections=()):
    return {'unit_id': 'u9', 'text_raw': raw, 'text_ocrfix': corrected, 'text': human, 'ocr_edited': True,
            'ocr_corrections': list(corrections)}


def test_an_edit_decides_only_the_flags_whose_word_it_changed():
    # bug report: fixing one red word turned every red word below it green
    raw = 'Die Kirche ist ein Bau mit Tnrm und Cbor aus dem Jahr Iöl2 neben dem Rathaus.'
    u = _edited(raw, raw, raw.replace('Tnrm', 'Turm'))
    flag = lambda w: (raw.index(w), raw.index(w) + len(w), w)
    assert ue.edit_touches(u, *flag('Tnrm'))
    assert not ue.edit_touches(u, *flag('Cbor'))                # later flags of the same paragraph stay open
    assert not ue.edit_touches(u, *flag('Iöl2'))
    assert not ue.edit_touches(_unit('u1', raw), *flag('Tnrm'))  # no edit, nothing decided


def test_flag_offsets_are_mapped_through_the_automatic_corrections():
    raw = 'Der Spitzbogcn ist ein Bau mit Tnrm und Cbor.'
    corrected = 'Der Spitzbogen ist ein Bau mit Tnrm und Cbor.'           # same length; and one that changes length:
    raw2 = 'Das sehr schone Haus mit Tnrm und Cbor.'
    corr2 = 'Das sehr schöne Haus mit Tnrm und Cbor.'
    c = [{'offset': raw.index('Spitzbogcn'), 'before': 'Spitzbogcn', 'after': 'Spitzbogen', 'rule': 'x'}]
    u = _edited(raw, corrected, corrected.replace('Cbor', 'Chor'), c)
    assert ue.edit_touches(u, raw.index('Cbor'), raw.index('Cbor') + 4, 'Cbor')
    assert not ue.edit_touches(u, raw.index('Tnrm'), raw.index('Tnrm') + 4, 'Tnrm')
    c2 = [{'offset': raw2.index('schone'), 'before': 'schone', 'after': 'schöne', 'rule': 'x'},
          {'offset': raw2.index('Haus'), 'before': 'Haus', 'after': 'Hausse', 'rule': 'x'}]   # +2 characters
    corr2 = corr2.replace('Haus', 'Hausse')
    u2 = _edited(raw2, corr2, corr2.replace('Tnrm', 'Turm'), c2)
    assert ue.edit_touches(u2, raw2.index('Tnrm'), raw2.index('Tnrm') + 4, 'Tnrm')
    assert not ue.edit_touches(u2, raw2.index('Cbor'), raw2.index('Cbor') + 4, 'Cbor')


def test_characters_added_at_the_end_of_a_flagged_word_decide_it():
    raw = 'Der Spitzbogen fin und mehr Text danach.'
    u = _edited(raw, raw, raw.replace(' fin ', ' find '))
    assert ue.edit_touches(u, raw.index('fin '), raw.index('fin ') + 3, 'fin')
    assert not ue.edit_touches(u, raw.index('Text'), raw.index('Text') + 4, 'Text')


# ---------------------------------------------------------------- finding a flag's word in the current text
def test_nearest_word_prefers_the_whole_word_near_the_offset():
    t = 'Inhalts-Verzeichnis ichn; ia Wintersport'          # Winterführer, page I: the flag is the second "ichn"
    assert ue.nearest_word(t, 'ichn', 20) == t.index(' ichn') + 1
    assert ue.nearest_word(t, 'ichn', 0) == t.index(' ichn') + 1   # a piece of "Verzeichnis" is not the word
    assert ue.nearest_word('Ein Ort, ein Fin, ein Ort.', 'Ort', 20) == 22
    assert ue.nearest_word('abc', 'x', 0) is None


def test_current_offset_follows_corrections_and_the_human_edit():
    raw = 'Die grösseren Sportplätzen t namentlich bei den'
    c = [{'offset': raw.index('grösseren'), 'before': 'grösseren', 'after': 'größeren', 'rule': 'x'}]   # one shorter
    corrected = raw.replace('grösseren', 'größeren')
    u = {'unit_id': 'u', 'text_raw': raw, 'text': corrected, 'ocr_corrections': c}
    assert corrected[ue.current_offset(u, raw.index(' t ') + 1)] == 't'
    u.update(text_ocrfix=corrected, text='Bei den größeren Sportplätzen ist namentlich bei den', ocr_edited=True)
    k = ue.current_offset(u, raw.index('namentlich'))
    assert u['text'][k:k + 10] == 'namentlich'


# ---------------------------------------------------------------- the word of a mark in the current text (word window)
def _word(u, raw_word, pipeline_word=None, text=None):
    r = ue.word_range(u, u['text_raw'].index(raw_word), pipeline_word or raw_word, text)
    return r and (u['text'] if text is None else text)[r[0]:r[1]]


@pytest.mark.parametrize('human, want', [
    ('Der vesten Burg zu Neisse', 'vesten'),                     # untouched
    ('Der festen Burg zu Neisse', 'festen'),                     # rewritten
    ('Der ganz festen, alten Burg zu Neisse', 'festen'),         # other words added around it
    ('Der ve sten Burg zu Neisse', 've sten'),                   # cut in two
    ('Der vesten-artigen Burg zu Neisse', 'vesten-artigen'),     # something glued to it
    ('Der Burg zu Neisse', ''),                                  # taken out
    ('Die feste Burgen zu Neisse', 'feste'),                     # its neighbours changed too
])
def test_the_word_of_a_mark_is_found_after_an_edit(human, want):
    raw = 'Der vesten Burg zu Neisse'
    assert _word(_edited(raw, raw, human), 'vesten') == want


def test_the_word_is_found_behind_automatic_corrections_and_in_unsaved_text():
    raw, cor = 'Die grösseren vesten Burgen', 'Die größeren vesten Burgen'
    c = [{'offset': 4, 'before': 'grösseren', 'after': 'größeren', 'rule': 'x'}]
    u = {'unit_id': 'u', 'text_raw': raw, 'text': cor, 'ocr_corrections': c}
    assert _word(u, 'vesten') == 'vesten' and _word(u, 'grösseren', 'größeren') == 'größeren'
    assert _word(u, 'vesten', text='Die größeren festen Burgen') == 'festen'          # typed, not saved
    assert ue.word_range(u, 0, 'fehlt') is None


def test_the_right_one_of_equal_words_is_found():
    raw = 'ein Ort, ein Ort, ein Ort'
    u = _edited(raw, raw, 'ein Ort, ein Dorf, ein Ort')
    assert [u['text'][slice(*ue.word_range(u, k, 'Ort'))] for k in (4, 13, 22)] == ['Ort', 'Dorf', 'Ort']


def test_an_automatic_correction_changed_by_a_human_counts_as_decided():
    import pageindex
    raw, cor = 'Die grösseren vesten Burgen', 'Die größeren vesten Burgen'
    c = [{'offset': 4, 'before': 'grösseren', 'after': 'größeren', 'rule': 'x'}]

    def cls(human):
        u = _edited(raw, cor, human, c)
        doc = {'pages': [{'page': 1, 'blocks': [{'block_id': 'b', 'kind': 'text', 'unit_id': u['unit_id'],
                                                 'lines': [{'text': raw, 'bbox': [0, 0, 300, 10]}]}]}],
               'units': [dict(u, source_block_ids=['b'])]}
        return [m['cls'] for m in pageindex.DocIndex(doc).page_marks(1)]
    assert cls('Die großen vesten Burgen') == ['human']
    assert cls('Die größeren festen Burgen') == ['auto']             # another word was changed
