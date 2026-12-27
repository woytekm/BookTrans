"""The render preview session (no Tk): loading, layout, drawing, block lookup, adjustments, settings."""
import json

import pytest

import gui_demo
import render_session as RS
from project import ProjectError


@pytest.fixture()
def demo(tmp_path):
    return gui_demo.make_demo(tmp_path / 'p', translate=True)


def test_needs_a_document_and_a_translation(tmp_path):
    p = gui_demo.make_demo(tmp_path / 'p')                       # no translation
    with pytest.raises(ProjectError, match='run the translation first'):
        RS.RenderSession(p).load()


def test_layout_rows_drawing_and_blocks(demo):
    s = RS.RenderSession(demo).load()
    plan = s.relayout()
    assert plan['ink'] and s.timings['layout'] >= 0
    rows = s.page_rows()
    assert [r['page'] for r in rows] == [1, 2, 3] and rows[0]['lines'] == '5/8' and rows[0]['checks']['blank'] == 0
    assert set(rows[1]['checks']) == set(RS.CHECK_KINDS)
    rebuilt, orig = s.draw(0, 0.5)
    assert rebuilt.size == orig.size and abs(rebuilt.width - 0.5 * demo_page_width(s)) <= 1
    bid = s.block_at(0, 300, 250)
    info = s.block_info(0, bid)
    assert info['body'] and info['state'] == 'body text' and info['text']
    assert s.block_at(0, 5, 5) is None


def demo_page_width(s):
    from PIL import Image
    p = s.doc['pages'][0]
    return p.get('width') or Image.open('%s/%s' % (s.doc['_dir'], p['image'])).width


def test_adjustments_are_saved_tied_and_applied(demo):
    s = RS.RenderSession(demo).load()
    s.relayout()
    cap = next(b for p in s.doc['pages'] for b in p['blocks'] if b.get('role') == 'caption')
    pi = next(i for i, p in enumerate(s.doc['pages']) if cap in p['blocks'])
    before = s.block_info(pi, cap['block_id'])['report']['size_px']
    s.set_block(pi, cap['block_id'], size_scale=0.8, anchor='center')
    saved = json.loads(demo.overrides_file.read_text(encoding='utf-8'))
    assert saved['blocks'][cap['block_id']]['size_scale'] == 0.8 and saved['blocks'][cap['block_id']]['base']
    s.relayout()
    info = s.block_info(pi, cap['block_id'])
    assert info['report']['size_px'] < before * 0.85 and info['report']['adjusted'] == ['anchor', 'size_scale']
    with pytest.raises(ValueError):
        s.set_block(pi, cap['block_id'], size_scale=7)
    assert s.block_adjustment(cap['block_id'])['size_scale'] == 0.8           # a refused value changes nothing
    s.set_page(0, size_factor=0.95, track_delta_em=0.0)
    s.relayout()
    assert s.plan['pages'][0]['body']['size_factor'] == 0.95 and s.page_rows()[0]['adjusted']
    s.clear_page(0)
    s.clear_block(pi, cap['block_id'])
    assert s.page_adjustment(0) == {} and s.block_adjustment(cap['block_id']) == {}
    # a stale adjustment (its OCR text changed) is listed, not applied
    s.set_block(pi, cap['block_id'], size_scale=0.8)
    cap['lines'][0]['text'] = 'anders'
    s.relayout()
    assert s.stale and cap['block_id'] in s.stale[0]


def test_book_settings_are_validated_and_saved(demo):
    s = RS.RenderSession(demo).load()
    s.relayout()
    with pytest.raises(ProjectError):
        s.save_settings({'size_scale': 9})
    assert demo.render_settings['size_scale'] == 1.0
    s.save_settings({'tracking': '0.05', 'ink': '40,30,20'})
    assert json.loads(demo.file.read_text(encoding='utf-8'))['render']['tracking'] == '0.05'
    s.relayout()
    assert s.plan['ink'] == [40, 30, 20] and abs(s.plan['report']['units'][0]['tracking_em'] - 0.05) < 0.002
    assert RS.settings_for_layout({'tracking': 'auto', 'paragraph_indent': '', 'size_scale': 1, 'word_space': 1})['tracking'] is None


def test_render_command_with_pdf(demo):
    c = demo.render_command(pages='2', pdf=True)
    assert c[c.index('--pdf') + 1] == 'book.pdf' and c[c.index('--pages') + 1] == '2'


def test_a_newline_in_a_corrected_heading_breaks_its_line(demo):
    s = RS.RenderSession(demo).load()
    uid = s.block(0, 's1-h1')['unit_id']
    s.set_text(uid, 'Kościół\nw Byczynie')
    plan = s.relayout()
    lines = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == uid]
    assert [[w[0] for w in ln['words']] for ln in lines] == [['KOŚCIÓŁ'], ['W', 'BYCZYNIE']] or \
        [[w[0] for w in ln['words']] for ln in lines] == [['Kościół'], ['w', 'Byczynie']]


def test_heading_sizes_are_validated_and_used(demo):
    from project import ProjectError
    s = RS.RenderSession(demo).load()
    with pytest.raises(ProjectError, match='heading sizes'):
        s.save_settings({'heading_sizes': '2, 1.5'})
    s.save_settings({'heading_sizes': '3, 2, 1.5, 1.2'})
    assert s.fonts().heading_scale == {1: 6.0, 2: 4.8, 3: 3.75, 4: 3.0, 5: 2.0, 6: 1.5, 7: 1.2, 8: 0.9}   # four: before 0.94
    s.save_settings({'heading_sizes': '3, 2.5, 2, 1.8, 1.5, 1.3, 1.1, 1'})
    uid = s.block(0, 's1-p1')['unit_id']
    s.set_text(uid, '<h1>Wstęp</h1>\n' + s.text_of(uid)[1])
    plan = s.relayout()
    head = [ln for ln in plan['pages'][0]['lines'] if [w[0] for w in ln['words']] == ['Wstęp']]
    assert head and abs(head[0]['size'] - 3.0 * plan['pages'][0]['body']['size_px']) < 0.05
    i = demo.render_command().index('--heading-sizes')
    assert demo.render_command()[i + 1] == '3,2.5,2,1.8,1.5,1.3,1.1,1'
    demo.render_settings['heading_sizes'] = '2.0, 1.6, 1.3, 1.1'
    demo.save()
    from project import Project
    assert Project.load(demo.root).render_settings['heading_sizes'] == '4.0, 3.2, 2.5, 2.0, 1.6, 1.3, 1.1, 0.9'


def test_the_selection_shows_where_its_translation_landed(demo):
    s = RS.RenderSession(demo).load()
    s.relayout()
    bid = s.block_at(0, 300, 250)
    boxes = s.landed_boxes(0, bid)
    assert boxes and all(b[2] > b[0] and b[3] > b[1] for b in boxes)
    assert s.landed_note(0, bid).startswith('Drawn')
    # pushed down by a long text before it: the note says how far
    p1, p2 = s.block(0, 's1-p1'), s.block(0, 's1-p2')
    s.set_text(p1['unit_id'], ' '.join([s.text_of(p1['unit_id'])[1]] * 8))
    s.relayout()
    note = s.landed_note(0, 's1-p2')
    assert 'lower' in note or note.startswith('Not drawn'), note
    assert s.landed_boxes(0, 's1-fig1') == []


def test_a_click_on_the_rebuilt_page_selects_the_text_drawn_there(demo):
    import layout as L
    s = RS.RenderSession(demo).load()
    s.relayout()
    pi, b, ln = next((pi, b, ln) for pi, p in enumerate(s.doc['pages']) for b in p['blocks'] if b['kind'] == 'text'
                     for ln in s.plan['pages'][pi]['lines'] if ln['unit'] == b.get('unit_id'))
    x1, y1, x2, y2 = L.line_box(ln, s.plan['ratios'])
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    b['bbox'] = [2, 2, 12, 12]                                                # its text has flowed away from its place
    assert s.block_at(pi, x, y, rebuilt=True) == b['block_id'] != s.block_at(pi, x, y)
    assert s.block_at(pi, 7, 7, rebuilt=True) == s.block_at(pi, 7, 7) == b['block_id']          # no text there: the old place
    s.plan = None                                                             # no layout yet
    assert s.block_at(pi, 7, 7, rebuilt=True) == b['block_id']


def test_first_lines_stand_as_printed_or_as_a_human_wants(demo):
    s = RS.RenderSession(demo).load()
    s.relayout()
    flow = set(s.plan["flow_units"])
    body = [(pi, b) for pi, p in enumerate(s.doc['pages']) for b in p['blocks'] if b.get('unit_id') in flow]
    for k, (pi, b) in enumerate(body):                                        # a book with indents of 40 px, one list without
        ls = b['lines']
        while len(ls) < 3:
            ls.append(dict(ls[-1]))
        x = min(ln['bbox'][0] for ln in ls)
        for j, ln in enumerate(ls):
            ln['bbox'] = [x + (40 if j == 0 and k else 0), *ln['bbox'][1:]]
        b['typography']['first_line_indent_px'] = 40.0 if k else 0.0
    lst, other = body[0], body[1]

    def shift(b):
        """How far right of the edge of its column a paragraph starts."""
        lines = [ln for p in s.plan['pages'] for ln in p['lines'] if ln['unit'] == b['unit_id']]
        page = next(p for p in s.plan['pages'] if any(ln['unit'] == b['unit_id'] for ln in p['lines']))
        return lines[0]['x'] - min(ln['x'] for ln in page['lines'] if ln['unit'] in flow)
    s.relayout()
    assert shift(lst[1]) == pytest.approx(0, abs=1) and shift(other[1]) == pytest.approx(40, abs=1)
    s.set_block(lst[0], lst[1]['block_id'], first_line='indent')
    s.set_block(other[0], other[1]['block_id'], first_line='flush')
    s.relayout()
    assert shift(lst[1]) == pytest.approx(40, abs=1) and shift(other[1]) == pytest.approx(0, abs=1)
    s.clear_block(lst[0], lst[1]["block_id"])
    s.settings['paragraph_indent'] = '1'                                      # typed for the book: all of them
    s.relayout()
    assert shift(lst[1]) > 10 and shift(other[1]) == pytest.approx(0, abs=1)
    with pytest.raises(ValueError):
        s.set_block(lst[0], lst[1]['block_id'], first_line='middle')


def test_adjustments_follow_a_block_that_was_read_again(demo):
    s = RS.RenderSession(demo).load()
    cap = next(b for p in s.doc['pages'] for b in p['blocks'] if b.get('role') == 'caption')
    pi = next(i for i, p in enumerate(s.doc['pages']) if cap in p['blocks'])
    s.set_block(pi, cap['block_id'], size_scale=0.8)
    path = demo.files()['document']
    raw = json.loads(path.read_text(encoding='utf-8'))
    b = next(b for p in raw['pages'] for b in p['blocks'] if b['block_id'] == cap['block_id'])
    b['block_id'] = 'new-id'
    b['lines'][0]['text'] += '.'
    path.write_text(json.dumps(raw), encoding='utf-8')
    s = RS.RenderSession(demo).load()
    assert s.carried == [cap['block_id']] and s.block_adjustment('new-id') == {'size_scale': 0.8}
    assert 'new-id' in json.loads(demo.overrides_file.read_text(encoding='utf-8'))['blocks']
    assert list(demo.overrides_file.parent.glob('render_overrides.json.before-*'))


def test_one_frame_and_what_stops_a_block(demo):
    s = RS.RenderSession(demo).load()
    s.relayout()
    pi, b = next((i, b) for i, p in enumerate(s.doc['pages']) for b in p['blocks'] if b.get('role') == 'paragraph' and b.get('line_count', 0) > 3)
    bid = b['block_id']
    assert s.frames(pi, bid) == s.landed_boxes(pi, bid) and s.stopped(pi, bid) == ''
    s.set_block(pi, bid, max_height=5.0)
    s.relayout()
    assert len(s.frames(pi, bid)) == 1 and s.frames(pi, bid)[0] == s.area(pi, bid)
    note = s.stopped(pi, bid)
    assert note.startswith('Room for ') and ' px below' in note and s.below(pi, bid)[0] in note
