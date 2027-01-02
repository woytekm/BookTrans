"""Blocks moved by hand (moves.py): the layout, the drawing, the stored adjustments."""
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import gui_demo
import layout
import moves as MV
import render
import render_overrides as RO
from project import Project
from render_session import RenderSession


@pytest.fixture()
def demo(tmp_path):
    gui_demo.make_demo(tmp_path / 'p', translate=True)
    s = RenderSession(Project.load(tmp_path / 'p'))
    s.load(); s.relayout()
    return s


def _contents():
    """Six one-line entries 23 px apart, each with a number of its own."""
    blocks, units = [], {}
    for i in range(6):
        y, t = 100 + 23 * i, 'Der Weg zur Baude'
        blocks.append({'block_id': 'b%d' % i, 'kind': 'text', 'role': 'contents_entry', 'bbox': [100, y, 330, y + 18], 'line_count': 1,
                       'unit_id': 'u%d' % i, 'lines': [{'bbox': [100, y, 330, y + 18], 'text': t, 'glyph_height_px': 18}], 'anchor': 'left',
                       'page_ref': {'bbox': [542, y + 2, 556, y + 16], 'text': '9', 'value': 9},
                       'leader': {'bbox': [335, y, 538, y + 18], 'pitch': 12.0},
                       'typography': {'glyph_height_px': 18, 'line_pitch_px': None, 'uppercase_ratio': 0.0, 'alignment': 'left'}})
        blocks.append({'block_id': 'n%d' % i, 'kind': 'graphic', 'role': 'page_ref', 'bbox': [540, y, 558, y + 18],
                       'crop_bbox': [540, y, 558, y + 18]})
        units['u%d' % i] = {'source': t, 'pl': 'Droga do schroniska'}
    units['u2']['pl'] = 'Bardzo długa droga przez las i przełęcz do starego schroniska pod szczytem'
    return {'pages': [{'page': 1, 'width': 700, 'height': 1000, 'type': 'contents', 'blocks': blocks,
                       'layout': {'columns': [{'left': 100, 'right': 534}]}}]}, {'units': units}


def test_a_second_line_stands_one_row_below_and_takes_the_number_along():
    doc, tr = _contents()
    plan = layout.make_plan(doc, tr, render.Fonts())
    pp = plan['pages'][0]
    a, b = [ln['baseline'] for ln in pp['lines'] if ln['unit'] == 'u2']
    assert b - a == pytest.approx(23, abs=.1)
    # what stands below makes room, each number with its entry; what stands above stays
    assert sorted(pp['moved']) == ['n2', 'n3', 'n4', 'n5'] and all(m[1] == pytest.approx(23, abs=1) for m in pp['moved'].values())
    assert [ln['baseline'] for ln in pp['lines'] if ln['unit'] == 'u3'][0] - b == pytest.approx(23, abs=1)
    row = next(r for r in pp['dots'] if r['unit'] == 'u2')
    assert all(abs(y - b) < 8 for _, y in row['at'])
    kinds = [(c['kind'], c['block']) for c in plan['report']['checks']]
    assert not any(k in ('collision', 'overflow') for k, _ in kinds)
    # everything down to the long entry moved one row up by hand: room for its second line, nothing below it has to move
    up = {'b%d' % i: {'dy': -23} for i in range(3)}
    plan2 = layout.make_plan(doc, tr, render.Fonts(), {'blocks': up})
    assert not [c for c in plan2['report']['checks'] if c['kind'] in ('collision', 'overflow')]
    moved = plan2['pages'][0]['moved']
    assert moved['n0'] == [0, -23] and abs(moved.get('n2', [0, 0])[1]) < 1 and abs(moved.get('n5', [0, 0])[1]) < 1
    assert MV.place(doc, plan, up, {}) == [0] and MV.place(doc, plan, up, {}) == []     # on a finished layout: only these move
    assert [ln['baseline'] for ln in pp['lines'] if ln['unit'] == 'u2'] == pytest.approx([a - 23, b - 23])
    MV.place(doc, plan, {}, {})
    assert [ln['baseline'] for ln in pp['lines'] if ln['unit'] == 'u2'] == [a, b]


def test_items_hits_and_what_stands_above():
    doc, tr = _contents()
    plan = layout.make_plan(doc, tr, render.Fonts())
    found = MV.items(doc, plan, 0, lambda ln: layout.line_box(ln, plan['ratios']))
    assert [it['id'] for it in found] == ['b%d' % i for i in range(6)]              # the numbers belong to their entries
    assert MV.hit(found, 548, 110) == 'b0' and MV.hit(found, 650, 110) is None and MV.hit(found, 110, 110, home=True) == 'b0'
    assert MV.beside(found, ['b1'], True) == ['b0', 'b1'] and MV.beside(found, ['b4'], False) == ['b4', 'b5'] and MV.beside(found, [], True) == []


def test_moves_are_saved_placed_and_the_same_after_a_new_layout(demo):
    s = demo
    flow = set(s.plan['flow_units'])
    pi, para = next((i, b['block_id']) for i in range(3) for b in s.doc['pages'][i]['blocks'] if b.get('unit_id') in flow and
                    b['block_id'] in {it['id'] for it in s.move_items(i)} and any(f['kind'] == 'figure' for f in s.doc['pages'][i]['blocks']))
    found = {it['id']: it for it in s.move_items(pi)}
    fig = next(b['block_id'] for b in s.doc['pages'][pi]['blocks'] if b['kind'] == 'figure')
    fixed = next(i for i, it in found.items() if i not in (fig, MV.BODY) and s.block(pi, i)['kind'] == 'text' and
                 s.block(pi, i)['unit_id'] not in flow)
    before = [dict(ln) for ln in s.plan['pages'][pi]['lines']]
    want = {fig: (12, -7), fixed: (5, 9), para: (0, 11)}
    s.set_moves(pi, want)
    assert s.place() == [pi] and s.place() == []
    for a, b in zip(before, s.plan['pages'][pi]['lines']):
        dx, dy = (0, 11) if a['unit'] == s.block(pi, para)['unit_id'] else (5, 9) if a['unit'] == s.block(pi, fixed)['unit_id'] else (0, 0)
        assert (b['x'], b['baseline']) == pytest.approx((a['x'] + dx, a['baseline'] + dy), abs=.011)
    now = {it['id']: it for it in s.move_items(pi)}
    assert now[fig]['at'] == pytest.approx(MV.shifted(found[fig]['at'], (12, -7))) and now[fig]['home'] == found[fig]['home']
    assert s.saved_moves(pi, want) == want
    lines = json.dumps(s.plan['pages'])
    again = RenderSession(s.project)
    again.load(); again.relayout()
    assert json.dumps(again.plan['pages']) == lines and not again.stale
    s.set_block(pi, fixed, size_scale=.9)
    s.clear_block(pi, fixed)                                                 # the Block tab's Clear leaves the place alone
    assert s.block_adjustment(fixed) == {'dx': 5, 'dy': 9}
    s.set_moves(pi, {i: (0, 0) for i in want})
    s.place()
    assert not s.overrides['blocks'] and not s.overrides['pages'] and 'moved' not in s.plan['pages'][pi]
    with pytest.raises(ValueError):
        s.set_moves(pi, {fig: (99999, 0)})


def test_paragraphs_move_one_by_one_and_so_does_the_end_of_one_from_the_page_before(demo):
    s = demo
    flow = set(s.plan['flow_units'])
    pi = max(range(3), key=lambda i: len({ln['unit'] for ln in s.plan['pages'][i]['lines'] if ln['unit'] in flow}))
    page, lines = s.doc['pages'][pi], s.plan['pages'][pi]['lines']
    first, second = list(dict.fromkeys(ln['unit'] for ln in lines if ln['unit'] in flow))[:2]
    gone = next(b for b in page['blocks'] if b.get('unit_id') == first)
    page['blocks'].remove(gone)                                               # as if it had begun on the page before
    para = MV.flow_owners(page, flow)[second]
    was = {u: [ln['baseline'] for ln in lines if ln['unit'] == u] for u in {ln['unit'] for ln in lines}}
    found = {it['id']: it for it in s.move_items(pi)}
    assert found[MV.BODY]['label'] == 'text from the page before' and para in found
    on = next(ln for ln in lines if ln['unit'] == second)
    assert MV.hit(list(found.values()), on['x'] + on['width'] / 2, on['baseline'] - 3) == para
    dy = min(was[first]) - min(was[second])                                   # onto the lines above it
    s.set_moves(pi, {para: (0, dy)})
    s.place()
    assert s.moved(pi, para) == (0, dy) and any({c['block'], c['with']} >= {para} for c in s.checks_for(pi) if c['kind'] == 'collision')
    s.set_moves(pi, {para: (0, 0), MV.BODY: (0, 6)})
    s.place()
    for u, ys in was.items():
        assert [ln['baseline'] for ln in lines if ln['unit'] == u] == pytest.approx([y + 6 * (u == first) for y in ys], abs=.011)
    assert {it['id']: it for it in s.move_items(pi)}[MV.BODY]['home'] == pytest.approx(found[MV.BODY]['home'], abs=.02)


@pytest.mark.parametrize('background', ['paper', 'scan'])
def test_a_moved_picture_is_drawn_at_its_new_place(demo, background):
    s = demo
    pi, b = next((i, b) for i, p in enumerate(s.doc['pages']) for b in p['blocks'] if b['kind'] == 'figure')
    x1, y1, x2, y2 = [int(v) for v in b['crop_bbox']]
    folder = Path(s.doc['_dir'])
    yy, xx = np.mgrid[0:y2 - y1, 0:x2 - x1]                                   # the demo's is blank: something like a photograph
    photo = (110 + 60 * np.sin(xx / 37) * np.cos(yy / 23)).astype(np.uint8)
    Image.fromarray(np.stack([photo] * 3, axis=2)).save(folder / b['file'])
    assert not render.is_line_drawing(np.stack([photo] * 3, axis=2))
    draw = lambda: np.asarray(render.draw_page(s.doc, s.plan, pi, s.fonts(), background, (20, 20, 20), 'work', 1.0)[0]).astype(int)
    a = draw()
    s.set_moves(pi, {b['block_id']: (0, -30)})
    s.place()
    c = draw()
    assert np.abs(c[y1 - 25:y2 - 35, x1 + 5:x2 - 5] - a[y1 + 5:y2 - 5, x1 + 5:x2 - 5]).mean() < 6
    paper = np.median(c[:, 20:60].reshape(-1, 3), axis=0)
    assert np.abs(c[y2 - 26:y2 + 3, x1:x2] - paper).max() <= 6                 # nothing of it is left at the old place


def test_a_move_off_the_page_is_reported(demo):
    s = demo
    pi, b = next((i, b) for i, p in enumerate(s.doc['pages']) for b in p['blocks'] if b['kind'] == 'figure')
    s.set_moves(pi, {b['block_id']: (0, -4000)})
    s.place()
    assert any(c['block'] == b['block_id'] and c['with'] == 'page' for c in s.checks_for(pi))


def test_a_move_of_another_picture_is_not_applied():
    fig = {'block_id': 'f1', 'kind': 'figure', 'bbox': [100, 100, 300, 300]}
    data = RO.set_block(RO.empty(), fig, dy=-20)
    page = lambda b: {'pages': [{'page': 1, 'blocks': [b]}]}
    assert RO.resolve(page(fig), data)[0] == {'f1': {'dy': -20}}
    assert RO.resolve(page(dict(fig, bbox=[102, 99, 301, 303])), data)[0] == {'f1': {'dy': -20}}
    other = dict(fig, bbox=[100, 500, 300, 700])
    blocks, _, stale = RO.resolve(page(other), data)
    assert not blocks and 'another picture' in stale[0] and RO.block_adjustment(data, other) == {}
