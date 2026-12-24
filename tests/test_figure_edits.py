"""Illustrations removed or turned into text by hand (figure_edits.py), in the layout, the translation and the
render window's session."""
import json

import pytest

import figure_edits as FE
import gui_demo
import layout as L
import render_overrides as RO
import render_session as RS
import translate
from test_layout import _doc, _fig, _fonts, _para, _pl


def _page_with_text_taken_for_a_drawing(tmp_path):
    p = _para('p', 'u1', 12, 40, 560, 100)
    for ln in p['lines'][2:8]:                          # lines 3..8 stop short of the "drawing" on the right
        ln['bbox'][2] = 380
    fig = _fig('f', (400, 140, 560, 270), tmp_path)
    scrap = {'block_id': 's', 'kind': 'text', 'role': 'caption', 'bbox': [540, 150, 548, 160], 'text': '0',
             'line_count': 1, 'lines': [{'bbox': [540, 150, 548, 160], 'text': '0', 'confidence': 30.0}],
             'translation_status': 'exclude', 'exclude_reason': 'noise', 'typography': {'glyph_height_px': 8.0}}
    doc = _doc(tmp_path, [[p, fig, scrap]])
    doc['units'] = [{'unit_id': 'u1', 'type': 'paragraph', 'text': 'Text', 'source_block_ids': ['p']}]
    return doc


def test_check_and_line_boxes():
    FE.check({'action': 'remove'})
    with pytest.raises(ValueError):
        FE.check({'action': 'paint'})
    with pytest.raises(ValueError):
        FE.check({'action': 'text', 'role': 'heading', 'lines': []})
    with pytest.raises(ValueError):
        FE.check({'action': 'text', 'role': 'title', 'lines': [{'text': 'A', 'bbox': [0, 0, 1, 1]}]})
    # as many lines as the OCR found: its boxes; otherwise the height shared evenly
    ocr = [{'bbox': [10, 10, 90, 30]}, {'bbox': [12, 40, 80, 60]}]
    assert [ln['bbox'] for ln in FE.line_boxes('a\nb', [0, 0, 100, 100], ocr)] == [[10, 10, 90, 30], [12, 40, 80, 60]]
    assert [ln['bbox'] for ln in FE.line_boxes('a\n\nb\nc', [0, 0, 100, 90], ocr)] == \
        [[0, 0, 100, 30], [0, 30, 100, 60], [0, 60, 100, 90]]
    assert FE.joined([{'text': 'Winter-'}, {'text': 'sport im'}, {'text': 'Riesen-'}, {'text': 'und Isergebirge'}]) == \
        'Wintersport im Riesen- und Isergebirge'


def test_removed_illustration_frees_the_lines_beside_it(tmp_path):
    doc = _page_with_text_taken_for_a_drawing(tmp_path)
    data = FE.set_remove(FE.empty(), doc['pages'][0], doc['pages'][0]['blocks'][1])
    page_hash = RO.page_hash(doc['pages'][0])
    r = FE.apply(doc, data)
    assert r == {'removed': ['f'], 'text': [], 'stale': []}
    assert FE.apply(doc, data)['removed'] == ['f']                  # idempotent
    assert RO.page_hash(doc['pages'][0]) == page_hash               # page adjustments stay tied
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(700)}}}, _fonts())
    assert 's' in plan['pages'][0].get('dropped', []) and 's' not in plan['pages'][0]['keep']   # a scrap of it goes too
    beside = [ln for ln in plan['pages'][0]['lines']
              if 150 < ln['baseline'] - plan['ratios']['regular']['asc'] * ln['size'] < 260]
    assert beside and max(ln['x'] + ln['width'] for ln in beside) > 450   # the text runs over where the drawing was


def test_a_decision_for_another_box_is_stale(tmp_path):
    doc = _page_with_text_taken_for_a_drawing(tmp_path)
    data = FE.set_remove(FE.empty(), doc['pages'][0], doc['pages'][0]['blocks'][1])
    doc['pages'][0]['blocks'][1]['bbox'] = [400, 150, 560, 270]   # stage 1 found it elsewhere on a re-run
    assert FE.apply(doc, data)['stale'] == ['f']
    assert doc['pages'][0]['blocks'][1]['kind'] == 'figure'


def test_illustration_turned_into_a_heading_is_a_unit_in_reading_order(tmp_path):
    h = _fig('f', (150, 60, 450, 110), tmp_path)
    p1 = _para('p1', 'u1', 4, 40, 560, 130)
    p0 = _para('p0', 'u0', 2, 40, 560, 10)
    doc = _doc(tmp_path, [[p0, h, p1]])
    doc['units'] = [{'unit_id': 'u0', 'type': 'paragraph', 'text': 'Vorher', 'source_block_ids': ['p0']},
                    {'unit_id': 'u1', 'type': 'paragraph', 'text': 'Danach', 'source_block_ids': ['p1']}]
    data = FE.set_text(FE.empty(), doc['pages'][0], h, 'heading', '— 3 —\nA. Allgemeines.',
                       [{'bbox': [280, 60, 320, 75]}, {'bbox': [160, 82, 440, 110]}])
    assert FE.apply(doc, data)['text'] == ['f']
    FE.apply(doc, data)
    assert [u['unit_id'] for u in doc['units']] == ['u0', 'h-f', 'u1']
    b = doc['pages'][0]['blocks'][1]
    assert b['kind'] == 'text' and b['role'] == 'heading' and b['unit_id'] == 'h-f' and len(b['lines']) == 2
    assert [x[:3] for x in translate.collect(doc)][1] == ('h-f', '— 3 — A. Allgemeines.', 'heading')
    plan = L.make_plan(doc, {'units': {'u0': {'pl': 'Przedtem było tak samo. ' * 6}, 'h-f': {'pl': '— 3 — A. Uwagi ogólne.'},
                                       'u1': {'pl': 'Potem.'}}}, _fonts())
    lines = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'h-f']
    assert lines and all(55 <= ln['baseline'] <= 115 for ln in lines)
    # not translated yet: the original pixels are kept
    plan = L.make_plan(doc, {'units': {'u0': {'pl': 'Przedtem.'}, 'u1': {'pl': 'Potem.'}}}, _fonts())
    assert 'f' in plan['pages'][0]['keep']


def test_render_session_removes_turns_and_restores(tmp_path):
    proj = gui_demo.make_demo(tmp_path / 'p', translate=True)
    s = RS.RenderSession(proj).load()
    s.relayout()
    assert s.block_at(0, 400, 450) == 's1-fig1'
    assert s.block_info(0, 's1-fig1')['figure'] == 'figure'
    s.remove_figure(0, 's1-fig1')
    saved = json.loads(proj.figure_edits_file.read_text(encoding='utf-8'))
    assert saved['figures']['s1-fig1']['action'] == 'remove'
    assert s.block(0, 's1-fig1')['kind'] == 'removed' and s.block_info(0, 's1-fig1')['figure'] == 'removed'
    s.relayout()
    s.draw(0, 0.5)
    s2 = RS.RenderSession(proj).load()                       # kept across a reload
    assert s2.block(0, 's1-fig1')['kind'] == 'removed'
    s.figure_to_text(0, 's1-fig1', 'paragraph', 'Ein Absatz,\nder als Bild galt.')
    assert s.figure_text('s1-fig1') == ('paragraph', 'Ein Absatz,\nder als Bild galt.')
    info = s.block_info(0, 's1-fig1')
    assert info['figure'] == 'text' and info['unit'] == 'h-s1-fig1' and 'not translated yet' in info['state']
    assert s.text_of('h-s1-fig1')[0] == 'Ein Absatz, der als Bild galt.'
    s.relayout()
    assert 's1-fig1' in s.plan['pages'][0]['keep']
    s.restore_figure(0, 's1-fig1')
    assert s.block(0, 's1-fig1')['kind'] == 'figure' and 'h-s1-fig1' not in [u['unit_id'] for u in s.doc['units']]
    assert s.figure_crop(0, 's1-fig1').size[0] > 600
    cmd = proj.render_command()
    assert '--figure-edits' in cmd and '--figure-edits' in proj.translate_command()


def test_a_unit_without_a_translation_is_sent_to_the_model(tmp_path, monkeypatch):
    import subprocess
    proj = gui_demo.make_demo(tmp_path / 'p', translate=True)
    s = RS.RenderSession(proj).load()
    s.figure_to_text(0, 's1-fig1', 'heading', 'A. Allgemeines.')
    uid = 'h-s1-fig1'
    assert not s.block_info(0, 's1-fig1')['machine']
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        t = json.loads(proj.translations_file.read_text(encoding='utf-8'))
        t['units'][uid] = {'pl': 'A. Uwagi ogólne.', 'source': 'A. Allgemeines.'}
        proj.translations_file.write_text(json.dumps(t), encoding='utf-8')
        return subprocess.CompletedProcess(cmd, 0, 'done', '')
    monkeypatch.setattr(subprocess, 'run', fake_run)
    assert s.translate_unit(uid) == 'A. Uwagi ogólne.'
    cmd = calls[0]
    assert cmd[cmd.index('--only') + 1] == uid and '--figure-edits' in cmd
    assert s.block_info(0, 's1-fig1')['machine'] and s.block_info(0, 's1-fig1')['text'] == 'A. Uwagi ogólne.'
    plan = s.relayout()
    assert [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == uid] and 's1-fig1' not in plan['pages'][0]['keep']
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, '', 'no claude'))
    from project import ProjectError
    with pytest.raises(ProjectError, match='no claude'):
        s.translate_unit(uid)
