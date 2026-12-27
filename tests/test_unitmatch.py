"""Translations find their unit by the German text when a spread was read again."""
import json

import unitmatch as M

T = ['Der eigentliche Baustoff Oberschlesiens war das Holz.', 'Abb. 2', 'Die uralte Form dieser Speicher ragt bis heute herein.',
     'Vgl. Krause, W., Laubenhäuser.']


def doc(texts):
    return {'units': [{'unit_id': 'u%04d' % i, 'text': t} for i, t in enumerate(texts, 1)]}


def trans(texts):
    return {'schema': '1.0', 'units': {'u%04d' % i: {'source': t, 'pl': 'PL ' + t} for i, t in enumerate(texts, 1)}}


def test_nothing_changes_for_the_book_that_was_translated(tmp_path):
    t = trans(T)
    assert M.align(doc(T), t, tmp_path) == (t, {}, [])
    part = {'units': {'u0001': t['units']['u0001']}}                       # only some pages translated: nothing to complain about
    assert M.align(doc(T), part, tmp_path) == (part, {}, [])
    bare = {'units': {'u0001': {'pl': 'x'}}}
    assert M.align(doc(T), bare, tmp_path) == (bare, {}, [])


def test_a_new_unit_shifts_the_numbers(tmp_path):
    now = T[:1] + ['1) Auch die mit Lehm verkleideten Bauernspeicher.'] + T[1:]
    out, moved, lost = M.align(doc(now), trans(T), tmp_path)
    assert {u: e['pl'][3:] for u, e in out['units'].items()} == {'u0001': T[0], 'u0003': T[1], 'u0004': T[2], 'u0005': T[3]}
    assert moved == {'u0003': 'u0002', 'u0004': 'u0003', 'u0005': 'u0004'} and lost == ['u0002']


def test_a_text_read_a_little_differently_is_the_same(tmp_path):
    now = [T[0].replace('Holz', 'Hol3'), T[2].replace('uralte', 'uralle'), T[3]]
    out, moved, lost = M.align(doc(now), trans(T), tmp_path)
    assert out['units']['u0001']['pl'][3:] == T[0] and out['units']['u0002']['pl'][3:] == T[2] and not lost


def test_equal_texts_keep_their_order_and_the_corrected_text_counts(tmp_path):
    d = doc(['x x x', 'Ebenda.', 'Ebenda.'])
    out, _, _ = M.align(d, trans(['Ebenda.', 'Ebenda.']), tmp_path)
    assert set(out['units']) >= {'u0002', 'u0003'}
    raw = doc(['Schuf an'])
    (tmp_path / 'document.corrected.json').write_text(json.dumps(doc(['Schutz an'])), encoding='utf-8')
    t = trans(['Schutz an'])
    assert M.align(raw, t, tmp_path) == (t, {}, [])


def test_other_entries_stay(tmp_path):
    t = trans(T)
    t['units']['fig1'] = {'source': 'Grundriss', 'pl': 'Rzut'}            # a picture turned into text, not in this document
    t['units']['u0002'] = {'source': '', 'pl': ''}                         # emptied by a human
    out, _, lost = M.align(doc(T[2:3] + T[1:]), t, tmp_path)
    assert out['units']['fig1']['pl'] == 'Rzut' and out['units']['u0002'] == {'source': '', 'pl': ''}
