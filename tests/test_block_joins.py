"""Text blocks joined by hand (``block_joins.py``): in a document, and through a whole project and back."""
import copy
import json

import pytest

import block_joins as B
import booktrans
import carry
import gui_demo
import ocr_decisions
import render_session as RS
import text_edits as TE
import unit_edits
from pageindex import DocIndex


def _block(bid, uid, y, texts, x=(100, 500), role='paragraph', **kw):
    lines = [{'bbox': [x[0], y + 20 * k, x[1], y + 20 * k + 14], 'text': t, 'paragraph_start': k == 0} for k, t in enumerate(texts)]
    b = {'block_id': bid, 'kind': 'text', 'role': role, 'bbox': [x[0], y, x[1], y + 20 * len(texts) - 6], 'lines': lines,
         'text': '\n'.join(texts), 'line_count': len(texts), 'translation_status': 'translate' if uid else 'exclude',
         'typography': {'glyph_height_px': 10, 'line_pitch_px': 20.0 if len(texts) > 1 else None, 'gap_above_px': y}, **kw}
    if uid:
        b['unit_id'] = uid
    return b


def _doc(*pages):
    out = {'pages': [], 'units': []}
    for n, blocks in enumerate(pages, 1):
        for k, b in enumerate(blocks, 1):
            b['reading_order'] = k
            if b.get('unit_id'):
                out['units'].append({'unit_id': b['unit_id'], 'type': b['role'], 'text': B.unit_text([b])[0], 'joins': [], 'dehyphenated': False,
                                     'source_block_ids': [b['block_id']]})
        out['pages'].append({'page': n, 'side': 'LR'[n % 2 - 1], 'blocks': blocks, 'layout': {'columns': [{'left': 100.0, 'right': 500.0}]}})
    return out


def _get(doc, bid):
    return B._find(doc, bid)[1]


def test_two_blocks_of_a_page_become_one_block_and_one_unit():
    doc = _doc([_block('a', 'u1', 100, ['An zwei Seiten des Unter-', 'marktes sind Lau-']), _block('b', 'u2', 140, ['ben zu finden.']),
                _block('c', 'u3', 200, ['Ein anderer Absatz.'])])
    assert B.neighbour(doc, 'a', 1) == 'b' and B.neighbour(doc, 'c', -1) == 'b'
    assert B.join_blocks(doc, 'b', 'a', 0) == 'a'                       # in reading order, however they are named
    a = _get(doc, 'a')
    assert _get(doc, 'b') is None and a['line_count'] == 3 and a['bbox'] == [100, 100, 500, 154] and a['joined_by'] == [0]
    assert [u['unit_id'] for u in doc['units']] == ['u1', 'u3'] and doc['units'][0]['text'] == 'An zwei Seiten des Untermarktes sind Lauben zu finden.'
    assert [b['reading_order'] for b in doc['pages'][0]['blocks']] == [1, 2] and not a['lines'][2]['paragraph_start']
    ix = DocIndex(doc)
    assert ix.unit_map('u1').aligned                                    # words are still found on the scan


def test_a_piece_within_the_other_is_put_at_its_place_line_by_line():
    whole = _block('a', 'u1', 100, ['eins zwei', 'drei vier', 'fünf sechs', 'sieben acht'])
    whole['lines'] = [whole['lines'][0], whole['lines'][3]]
    doc = _doc([whole, _block('b', 'u2', 120, ['drei', 'fünf'], x=(100, 300), role='caption', figure_ids=['f']),
                _block('c', None, 120, ['vier', 'sechs'], x=(310, 500)),
                {'block_id': 'f', 'kind': 'figure', 'role': 'illustration', 'bbox': [100, 0, 500, 90], 'captions': ['b']}])
    B.join_blocks(doc, 'a', 'b')
    B.join_blocks(doc, 'a', 'c')                                        # taken for noise until now: it has no unit
    assert doc['units'][0]['text'] == 'eins zwei drei vier fünf sechs sieben acht' and len(doc['units']) == 1
    assert _get(doc, 'a')['role'] == 'paragraph' and _get(doc, 'f')['captions'] == []


def test_over_a_page_two_blocks_of_one_unit():
    doc = _doc([_block('a', 'u1', 100, ['Ein Satz, der wei-']), _block('n', 'u2', 900, ['1) Fußnote.'], role='footnote_or_footer', note=True)],
               [_block('b', 'u3', 100, ['tergeht.']), _block('c', 'u4', 200, ['Ende.'])])
    assert B.neighbour(doc, 'a', 1) == 'b'                              # not the footnote
    B.join_blocks(doc, 'a', 'b')
    assert _get(doc, 'a')['continues_to'] == 'b' and _get(doc, 'b')['continues_from'] == 'a' and _get(doc, 'b')['unit_id'] == 'u1'
    u = doc['units'][0]
    assert u['text'] == 'Ein Satz, der weitergeht.' and u['source_block_ids'] == ['a', 'b'] and len(doc['units']) == 3
    with pytest.raises(B.JoinError, match='already'):
        B.join_blocks(doc, 'a', 'b')
    B.join_blocks(doc, 'b', 'c')                                        # and the rest of the page after it
    assert doc['units'][0]['text'] == 'Ein Satz, der weitergeht. Ende.' and _get(doc, 'b')['continues_from'] == 'a'
    with pytest.raises(B.JoinError, match='no text block after'):
        B.neighbour(doc, 'b', 1)


def test_what_cannot_be_joined():
    doc = _doc([_block('a', None, 100, ['xx']), _block('b', None, 140, ['yy']), _block('t', 'u1', 200, ['Turm'], turn='up'),
                {'block_id': 'f', 'kind': 'figure', 'bbox': [0, 0, 9, 9]}])
    for x, y in (('a', 'b'), ('a', 't'), ('a', 'f'), ('a', 'a')):
        with pytest.raises(B.JoinError):
            B.join_blocks(doc, x, y)
    with pytest.raises(B.JoinError):
        B.neighbour(doc, 'f', 1)


def test_the_noted_joins_are_applied_again_to_a_new_document(tmp_path):
    base = _doc([_block('a', 'u1', 100, ['Der erste Teil des Absatzes']), _block('b', 'u2', 120, ['und sein zweiter Teil']),
                 _block('c', 'u3', 140, ['und noch das Ende.'])])
    doc, data = copy.deepcopy(base), B.empty()
    for x, y in (('a', 'b'), ('a', 'c')):
        data['joins'].append({'a': B.note(doc, x), 'b': B.note(doc, y)})
        B.join_blocks(doc, x, y, len(data['joins']) - 1)
    (tmp_path / 'j.json').write_text(json.dumps(data), encoding='utf-8')
    new = copy.deepcopy(base)
    for b, bid in zip(new['pages'][0]['blocks'], 'xyz'):                # read again: other ids, one letter differs
        b['block_id'] = bid
    for u, bid in zip(new['units'], 'xyz'):
        u['source_block_ids'] = [bid]
    new['pages'][0]['blocks'][1]['lines'][0]['text'] = 'und sein zweiter Tell'
    booktrans.write_document(new, {'typeface': 'antiqua', 'lang': 'deu'}, _out(tmp_path), tmp_path / 'j.json')
    got = json.loads((tmp_path / 'out' / 'document.json').read_text(encoding='utf-8'))
    assert [u['text'] for u in got['units']] == ['Der erste Teil des Absatzes und sein zweiter Tell und noch das Ende.'] and got['joined_blocks'] == 2
    assert len(json.loads((tmp_path / 'out' / B.BASE).read_text(encoding='utf-8'))['units']) == 3
    whole = _doc([_block('a', 'u1', 100, ['Der erste Teil des Absatzes', 'und sein zweiter Teil', 'und noch das Ende.'])])
    assert B.write_document(whole, tmp_path / 'out' / 'document.json', tmp_path / 'j.json') == [0, 1]      # found whole now: left out
    assert not (tmp_path / 'out' / B.BASE).exists() and 'joined_blocks' not in whole


def _out(tmp_path):
    (tmp_path / 'out' / 'stages').mkdir(parents=True, exist_ok=True)
    return tmp_path / 'out'


# ------------------------------------------------------------------ a whole project
@pytest.fixture()
def demo(tmp_path, monkeypatch):
    monkeypatch.setattr(B, '_correct', _correct)                        # stage 5 without its dictionaries
    return gui_demo.make_demo(tmp_path / 'p', translate=True)


def _correct(p):
    doc = json.loads(p.files()['document'].read_text(encoding='utf-8'))
    for u in doc['units']:
        u['text_raw'] = u['text']
    edits = unit_edits.load_edits(p.edits_file)
    edits = unit_edits.rekey(edits, unit_edits.apply_edits(doc, edits))
    carry.carry_edits(doc, edits, carry.load_texts(p.ocr_texts_file))
    p.files()['corrected'].write_text(json.dumps(doc), encoding='utf-8')


def _files(p):
    return {f.name: json.loads(f.read_text(encoding='utf-8')) if f.exists() else None
            for f in (p.files()['document'], p.edits_file, p.text_edits_file, p.overrides_file, p.translations_file, p.joins_file)}


def _pair(s):
    """Two paragraphs of the demo, one under the other: (page index, id, id)."""
    for pi, page in enumerate(s.doc['pages']):
        paras = [b for b in page['blocks'] if b['role'] == 'paragraph' and b.get('unit_id')]
        for a in paras:
            b = _get(s.doc, B.neighbour(s.doc, a['block_id'], 1))
            if b in paras and b['unit_id'] != a['unit_id']:
                return pi, a, b
    raise AssertionError('no pair in the demo')


def test_a_join_goes_through_the_project_and_can_be_taken_back(demo):
    _correct(demo)
    s = RS.RenderSession(demo).load()
    s.relayout()
    pi, a, b = _pair(s)
    ua, ub = a['unit_id'], b['unit_id']
    doc, _ = demo.load_document()
    by = {u['unit_id']: u for u in doc['units']}
    edits = unit_edits.empty()
    unit_edits.set_edit(edits, by[ub], by[ub]['text'] + ' Nachtrag.')
    unit_edits.save_edits(demo.edits_file, edits)
    _correct(demo)
    s.load()
    s.relayout()
    s.set_text(ua, 'Poprawiony początek.')
    s.set_block(pi, a['block_id'], size_scale=0.9)
    pl_b = s.trans['units'][ub]['pl']
    before = _files(demo)

    r = s.join(a['block_id'], 1)
    assert r['block'] == a['block_id'] and r['unit'] == ua and b['text'].split()[0] in r['with']
    doc, which = demo.load_document()
    u = {x['unit_id']: x for x in doc['units']}
    assert which == 'corrected' and ub not in u and u[ua]['text'].endswith(' Nachtrag.') and u[ua]['ocr_edited']
    t = json.loads(demo.translations_file.read_text(encoding='utf-8'))['units']
    assert ub not in t and t[ua]['old'] and t[ua]['source'] == u[ua]['text']
    assert s.trans['units'][ua]['pl'] == 'Poprawiony początek. ' + pl_b and not s.untranslated and not s.orphans
    info = s.block_info(pi, a['block_id'])
    assert info['joined'] and info['adjustment'] == {} and s.block(pi, b['block_id']) is None
    assert '--joins' in demo.command(resume=True)

    s.split(a['block_id'])
    assert _files(demo) == before and s.trans['units'][ua]['pl'] == 'Poprawiony początek.'
    assert not (demo.book_dir() / B.BASE).exists() and not s.block_info(pi, a['block_id'])['joined']
    with pytest.raises(B.JoinError, match='not joined'):
        s.split(a['block_id'])


def test_a_decision_on_a_word_goes_along(demo):
    _correct(demo)
    s = RS.RenderSession(demo).load()
    _pi, a, b = _pair(s)
    doc, _ = demo.load_document()
    unit = next(u for u in doc['units'] if u['unit_id'] == b['unit_id'])
    word = max(unit['text'].replace('.', ' ').replace(',', ' ').split(), key=len)
    d = ocr_decisions.empty()
    ocr_decisions.resolve(d, '%s|%s|1' % (unit['unit_id'], word), 'Neuwort')
    ocr_decisions.stamp(d, {unit['unit_id']: unit})
    ocr_decisions.save_decisions(demo.decisions_file, d)
    B.join(demo, a['block_id'], 1)
    new, _ = demo.load_document()
    d, _moved, stale = ocr_decisions.remap(ocr_decisions.load_decisions(demo.decisions_file), new)
    assert carry.carry_decisions(d, new, carry.load_texts(demo.ocr_texts_file), stale) == stale and len(stale) == 1
    assert [k.split('|')[0] for k in d['resolutions']] == [a['unit_id']]


def test_nothing_is_changed_when_the_correction_fails(demo, monkeypatch):
    _correct(demo)
    s = RS.RenderSession(demo).load()
    pi, a, _b = _pair(s)
    s.relayout()
    s.set_block(pi, a['block_id'], size_scale=0.9)
    before = _files(demo)

    def fail(_p):
        raise B.JoinError('no dictionaries')
    monkeypatch.setattr(B, '_correct', fail)
    with pytest.raises(B.JoinError, match='no dictionaries'):
        s.join(a['block_id'], 1)
    assert _files(demo) == before and s.plan is not None and not (demo.book_dir() / B.BASE).exists()


def test_a_polish_text_written_after_the_join_is_not_lost(demo):
    _correct(demo)
    s = RS.RenderSession(demo).load()
    _pi, a, _b = _pair(s)
    s.relayout()
    s.set_text(a['unit_id'], 'Część pierwsza.')
    r = s.join(a['block_id'], 1)
    s.set_text(r['unit'], 'Całość poprawiona.')
    s.split(r['block'])
    texts = [e['pl'] for e in TE.load(demo.text_edits_file)['edits'].values()]
    assert sorted(texts) == ['Całość poprawiona.', 'Część pierwsza.'] and [o['pl'] for o in s.orphans] == ['Całość poprawiona.']
