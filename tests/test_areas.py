"""Areas marked by hand (areas.py): geometry, what the stages make of them, and that the rest of the page stays automatic."""
import json

import numpy as np
import pytest
from PIL import Image

import areas as A
import deskew
import docmodel
import scan_settings as S
import stage1
import stage2
import stage3
import stage4


def _line(text, box, conf=90.0, h=10.0):
    x1, y1, x2, y2 = box
    return {'bbox': list(box), 'text': text, 'glyph_height': h, 'confidence': conf, 'uppercase_ratio': .1,
            'word_count': len(text.split()), 'words': []}


def test_a_new_area_replaces_the_ones_of_its_kind_it_crosses():
    old = [{'kind': 'text', 'box': [0, 0, .2, .2]}, {'kind': 'picture', 'box': [.1, .1, .9, .9]}, {'kind': 'text', 'box': [.2, 0, .4, .2]}]
    new = {'kind': 'text', 'box': [.1, .1, .2, .6]}
    assert A.add(old, new) == [old[1], old[2], new]              # touching edges do not cross
    pic = {'kind': 'picture', 'box': [0, 0, 1, 1]}
    assert A.add(old, pic) == [old[0], old[2], pic]               # text may lie on a picture


def test_settings_check_and_pass_the_areas_on():
    a = {'kind': 'text', 'role': 'heading', 'box': [.1, .2, .3, .4]}
    b = {'kind': 'picture', 'box': [.5, .2, .6, .4]}
    s = S.check({'areas': [b, a]})
    assert s == {'areas': [b, a]} and S.describe(s) == '1 text area, 1 picture area' and S.check({'areas': []}) == {}
    args = S.stage1_args(s, 'spread')
    assert json.loads(args[args.index('--areas') + 1]) == [a, b]
    assert S.reading({'areas': [a, b]}, 'spread') == S.reading({'areas': [b, a]}, 'spread')      # the order changes nothing
    assert '--areas' not in S.stage1_args(dict(s, picture='all'), 'spread')
    for bad in ('x', [1], [{'kind': 'x', 'box': [0, 0, 1, 1]}], [{'kind': 'text', 'box': [0, 0, 1]}], [{'kind': 'text'}],
                [{'kind': 'text', 'box': [.5, 0, .5, 1]}], [{'kind': 'text', 'box': [0, 0, 1, 1.2]}],
                [{'kind': 'text', 'role': 'x', 'box': [0, 0, 1, 1]}], [{'kind': 'picture', 'role': 'heading', 'box': [0, 0, 1, 1]}]):
        with pytest.raises(S.ScanSettingsError):
            S.check({'areas': bad})


def test_an_area_follows_the_straightened_page_and_stops_at_the_fold():
    page = np.full((400, 500, 3), 230, np.uint8)
    page[40:60, 400:440] = 0                                         # far from the middle, so the tilt moves it
    out, info = deskew.deskew_page(page, 3.0)
    here = A.on_page([{'kind': 'text', 'box': [900 / 1000, 40 / 400, 940 / 1000, 60 / 400]},
                      {'kind': 'text', 'box': [.1, .1, .2, .2]}, {'kind': 'picture', 'box': [.45, .5, .9, .6]}],
                     (1000, 400), 500, (500, 400), info['matrix_src_to_dst'])
    assert len(here) == 2                                            # the second lies on the left page
    x1, y1, x2, y2 = here[0]['box']
    ys, xs = np.nonzero(out[:, :, 0] < 100)
    assert abs(xs.mean() - (x1 + x2) / 2) < 2 and abs(ys.mean() - (y1 + y2) / 2) < 2 and y1 < 35
    assert here[1]['box'][0] <= 3
    back = A.move(here[0]['box'], A.inverse(info['matrix_src_to_dst']))
    assert np.allclose(back, [400, 40, 440, 60], atol=1.5)


def test_pictures_make_room():
    pics = [{'bbox': [0, 0, 200, 200], 'detector': 'tonal'}, {'bbox': [300, 0, 400, 100], 'detector': 'tonal'}]
    page = np.full((300, 600, 3), 230, np.uint8)
    got = A.cut_pictures(pics, [{'kind': 'text', 'box': [0, 170, 200, 220]}, {'kind': 'picture', 'box': [350, 50, 600, 90]}], page)
    assert [r['bbox'] for r in got] == [[0, 0, 200, 170]]            # cut above the subtitle; replaced by the marked picture
    assert A.cut_pictures(pics[:1], [{'kind': 'text', 'box': [0, 5, 200, 195]}], page) == []
    legend = [{'kind': 'text', 'box': [120, 150, 205, 205]}]
    assert A.cut_pictures(pics[:1], legend, page)[0]['bbox'] == [0, 0, 200, 150]
    page[160:190, 20:80] = 20                                        # something is drawn beside the text: the picture stays whole
    assert A.cut_pictures(pics[:1], legend, page)[0]['bbox'] == [0, 0, 200, 200]


def test_what_is_left_of_a_picture_around_its_holes():
    parts = A.without([0, 0, 100, 100], [[60, 70, 120, 90], [0, 0, 10, 10]])
    size = sum((x2 - x1) * (y2 - y1) for x1, y1, x2, y2 in parts)
    assert size == 10000 - 40 * 20 - 100 and not any(A.crosses(p, [60, 70, 120, 90]) for p in parts)
    crop = np.full((50, 50, 3), 200, np.uint8)
    crop[10:12] = crop[30:32] = 10
    out = A.blank(crop, [[-5, 5, 60, 20]])
    assert out[:20].min() == 200 and out[30:32].max() == 10 and crop[10].max() == 10      # a copy, only the hole


def test_a_marked_list_keeps_its_lines():
    rows = ['a VERLIESS', 'b KÜCHE', 'c_ FAMILIE', 'UND GÄSTE', 'd) SAAL']
    assert A.list_breaks(rows, 'a Loch b Kuchnia c Rodzina i goście d) Sala') == 'a Loch\nb Kuchnia\nc Rodzina i goście\nd) Sala'
    assert A.list_breaks(['1 Tor', '2 Turm'], '1 Brama 2 Wieża') == '1 Brama\n2 Wieża'
    for r, t in ((rows, 'a Loch b Kuchnia c Rodzina'), (rows, 'a Loch b Kuchnia a sala c Rodzina d Sala'), (rows, 'a Loch c Rodzina b Kuchnia d Sala'),
                 (['Der Turm', 'a Tor', 'b Saal'], 'Wieża a Brama b Sala'), (['a Tor', 'c Saal'], 'a Brama c Sala')):
        assert A.list_breaks(r, t) == t
    assert A.marks_as_printed(rows, 'A LOCH\nB KUCHNIA\nC RODZINA\nD) SALA') == 'a LOCH\nb KUCHNIA\nc RODZINA\nd) SALA'
    assert A.marks_as_printed(rows, 'A LOCH\nB KUCHNIA') == 'A LOCH\nB KUCHNIA'


def test_a_marked_caption_counts_for_the_lines_beside_it():
    title = dict(_line('75 SCHLOSSTURM', (90, 100, 200, 110)), type='heading_line', uppercase_ratio=1.0)
    own = [dict(_line('e TURMWÄCHTER', (500, 100, 600, 110)), uppercase_ratio=1.0)]
    A.captions_beside([title], [(own, 'heading')], [], 800, None, 10)
    assert title['type'] == 'heading_line'
    A.captions_beside([title], [(own, 'caption')], [], 800, None, 10)
    assert title['type'] == 'caption_line' and 'type' not in own[0]


def test_the_program_does_not_see_the_areas_but_still_finds_the_rest(monkeypatch):
    seen = {}
    monkeypatch.setattr(stage1, 'detect_illustrations', lambda rgb, side, m: seen.update(img=rgb) or [
        {'bbox': [300, 300, 400, 400], 'detector': 'tonal'}])
    monkeypatch.setattr(stage1.contents, 'detect', lambda *a: None)
    monkeypatch.setattr(stage1, 'detect_text_regions', lambda rgb, lang, side, exclude, margins: seen.update(ex=exclude) or [
        {'id': 1, 'bbox': [100, 450, 300, 480], 'text': 'automatic', 'ocr_line_height': 10, 'ocr_confidence': 90}])
    page = np.full((500, 500, 3), 230, np.uint8)
    page[100:120, 100:200] = 0
    regs, _, _, _ = stage1.process_page(page, 'P', 0, 'deu', marked=[{'kind': 'text', 'role': 'heading', 'box': [90, 90, 210, 130]}])
    assert seen['img'].min() > 200 and page.min() == 0               # painted over in a copy
    assert [(r.get('marked', False), r['bbox']) for r in regs] == [(True, [90, 90, 210, 130]), (False, [300, 300, 400, 400]),
                                                                    (False, [100, 450, 300, 480])]
    assert len({r['id'] for r in regs}) == 3


def test_one_area_is_one_region_whatever_its_lines():
    lines = [_line('Ein Absatz endet.', (100, 100, 180, 110)), _line('Noch einer', (130, 140, 400, 150)),
             _line('daneben', (460, 141, 520, 151))]
    rows = A.rows(lines)
    assert [r['text'] for r in rows] == ['Ein Absatz endet.', 'Noch einer daneben']
    r = A.region(rows, 'paragraph', [], [], 800, None)
    assert r['type'] == 'paragraph' and r['line_count'] == 2 and r['marked']
    assert [l['paragraph_break'] for l in r['lines']] == [True, False]
    for role, typ in (('heading', 'heading'), ('caption', 'caption'), ('footnote', 'footnote_or_footer')):
        assert A.region(A.rows(lines), role, [], [], 800, None)['type'] == typ


def test_a_single_line_gets_a_second_try(monkeypatch):
    got = {6: [_line('l', (0, 0, 5, 10), 20)], 7: [_line('Untertitel', (0, 0, 90, 10), 88)]}
    monkeypatch.setattr(stage2, 'ocr_lines', lambda *a, psm, **k: got[psm])
    assert [l['text'] for l in A.read(None, [0, 0, 100, 12], 'deu')] == ['Untertitel']
    got[7] = [_line('Titel', (40, 0, 90, 10), 95)]                   # surer, but a word is lost
    got[6] = [_line('Untertitel eins', (0, 0, 90, 10), 90), _line('SE', (0, 11, 9, 12), 30)]     # the edge of a picture below
    assert [l['text'] for l in A.read(None, [0, 0, 100, 12], 'deu')] == ['Untertitel eins']
    assert len(A.without_edges([_line('Das Tor', (0, 0, 9, 9)), _line('12', (0, 11, 9, 20), 90)])) == 2


def test_stage4_keeps_marked_text_and_does_not_join_it_on_the_page():
    def reg(i, text, box, **k):
        return dict({'object_id': 'p1-reg-%d' % i, 'type': 'paragraph', 'bbox': box, 'text': text, 'translation_status': 'translate',
                     'lines': [_line(text, box)]}, **k)
    def page(**k):
        return {'page': 1, 'input_index': 1, 'side': 'P', 'width': 600, 'height': 800, 'illustrations': [], 'regions': [
            reg(1, 'Der Text geht hier ohne Ende weiter und', [100, 100, 500, 110], **k),
            reg(2, 'wird im nächsten Teil fortgesetzt.', [100, 115, 500, 125]), reg(3, 'Tor', [100, 300, 130, 310], **k)]}
    auto, marked = stage4.link_pages([page()])[0]['regions'], stage4.link_pages([page(marked=True)])[0]['regions']
    assert auto[0].get('continues_to') and auto[2]['translation_status'] == 'exclude'
    assert not marked[0].get('continues_to') and marked[2]['translation_status'] == 'translate'


def test_marked_areas_through_the_stages(tmp_path, monkeypatch):
    """A page with one text and one picture area: nothing found automatically, both arrive in the document."""
    a = np.full((700, 600, 3), 235, np.uint8)
    a[100:112, 100:300] = 20
    a[300:500, 100:400] = 90
    Image.fromarray(a).save(tmp_path / 't.png')
    monkeypatch.setattr(stage1, 'detect_illustrations', lambda *x: [])
    monkeypatch.setattr(stage1, 'detect_text_regions', lambda *x, **k: [])
    monkeypatch.setattr(stage1.contents, 'detect', lambda *x: None)
    monkeypatch.setattr(stage2, 'ocr_lines', lambda page, box, *x, **k: [_line('Kleiner Untertitel', (100, 100, 300, 112))])
    marks = [{'kind': 'text', 'role': 'caption', 'box': [90 / 600, 90 / 700, 310 / 600, 120 / 700]},
             {'kind': 'picture', 'box': [100 / 600, 300 / 700, 400 / 600, 500 / 700]}]
    d = {n: tmp_path / n for n in ('s1', 's2', 's3', 's4')}
    run = lambda mod, *args: (monkeypatch.setattr('sys.argv', ['x'] + [str(v) for v in args]), mod.main())
    run(stage1, tmp_path / 't.png', '-o', d['s1'], '--scale', '1', '--layout', 'page', '--areas', json.dumps(marks))
    run(stage2, tmp_path / 't.png', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s2'])
    run(stage3, d['s2'] / 'page_structure_stage2.json', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s3'])
    run(stage4, d['s3'] / 'page_structure_stage3.json', '-o', d['s4'])
    doc = docmodel.build_document(json.loads((d['s4'] / 'units.json').read_text()), d['s1'], tmp_path / 'out', tmp_path / 't.png')
    got = {b['kind']: b for b in doc['pages'][0]['blocks'] if b['kind'] in ('text', 'figure')}
    assert got['text']['role'] == 'caption' and got['text']['text'] == 'Kleiner Untertitel' and len(doc['units']) == 1
    assert got['figure']['crop_bbox'] == [100, 300, 400, 500]        # exactly the area
    f = A.found(tmp_path)
    assert {(x['kind'], x['marked']) for x in f} == {('text', True), ('picture', False)}
    assert np.allclose([x for x in f if x['kind'] == 'picture'][0]['box'], marks[1]['box'], atol=.002)
    assert A.found(tmp_path / 'none') == []
    doc['pages'][0]['source_tiff'] = 't.png'
    final = A.final_blocks(doc)                                      # the same blocks in the finished document
    text = [x for x in f if x['kind'] == 'text'][0]
    assert final[('t', text['id'])] is got['text'] and A.block_class(text, got['text']) == 'caption'


def _stages(tmp_path, monkeypatch, name, marks):
    d = {n: tmp_path / name / n for n in ('s1', 's2', 's3', 's4')}
    (tmp_path / name).mkdir()
    run = lambda mod, *args: (monkeypatch.setattr('sys.argv', ['x'] + [str(v) for v in args]), mod.main())
    run(stage1, tmp_path / 't.png', '-o', d['s1'], '--scale', '1', '--layout', 'page', '--areas', json.dumps(marks))
    run(stage2, tmp_path / 't.png', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s2'])
    run(stage3, d['s2'] / 'page_structure_stage2.json', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s3'])
    run(stage4, d['s3'] / 'page_structure_stage3.json', '-o', d['s4'])
    doc = docmodel.build_document(json.loads((d['s4'] / 'units.json').read_text()), d['s1'], tmp_path / name / 'out', tmp_path / 't.png')
    return doc['pages'][0]['blocks'], np.asarray(Image.open(tmp_path / name / 'out' / doc['pages'][0]['image']).convert('L'))


def test_an_invalid_block_is_gone_from_all_stages(tmp_path, monkeypatch):
    """A stamp read as text and a shadow taken for a picture; the other picture, with a false text on it, stays complete."""
    a = np.full((700, 600, 3), 235, np.uint8)
    a[100:112, 100:300] = 20
    a[150:162, 100:300] = 20                                         # the stamp
    a[300:400, 100:200] = 90                                         # the shadow
    a[300:400, 300:400] = 90                                         # a picture
    Image.fromarray(a).save(tmp_path / 't.png')
    dark = lambda img, b: img[b[1]:b[3], b[0]:b[2]].min() < 150
    rows = {(100, 100, 300, 112): 'Ein Satz', (100, 150, 300, 162): 'Stempel'}
    pics = [[100, 300, 200, 400], [300, 300, 400, 400]]
    monkeypatch.setattr(stage1, 'detect_illustrations', lambda img, *x: [{'bbox': list(b), 'detector': 'tonal'} for b in pics if dark(img, b)])
    monkeypatch.setattr(stage1, 'detect_text_regions', lambda img, *x, **k: [
        {'id': i, 'bbox': list(b), 'text': t, 'ocr_line_height': 10, 'ocr_confidence': 90} for i, (b, t) in enumerate(rows.items()) if dark(img, b)])
    monkeypatch.setattr(stage1.contents, 'detect', lambda *x: None)
    monkeypatch.setattr(stage2, 'ocr_lines', lambda page, box, *x, **k: [
        _line(t, b) for b, t in rows.items() if A.part_in(b, box) > .5 and dark(page, b)])
    blocks, img = _stages(tmp_path, monkeypatch, 'plain', [])
    texts = lambda bs: [b['text'] for b in bs if b['kind'] == 'text']
    figures = lambda bs: sorted(b['bbox'] for b in bs if b['kind'] == 'figure')
    assert texts(blocks) and 'Stempel' in ' '.join(texts(blocks)) and figures(blocks) == pics
    invalid = [{'kind': k, 'invalid': True, 'box': [b[0] / 600, b[1] / 700, b[2] / 600, b[3] / 700]} for k, b in (
        ('text', (96, 146, 304, 166)), ('picture', pics[0]), ('text', (320, 320, 360, 340)))]
    blocks, img = _stages(tmp_path, monkeypatch, 'without', invalid)
    assert texts(blocks) == ['Ein Satz'] and figures(blocks) == [pics[1]]
    assert img[140:170, 90:310].min() > 200 and img[300:400, 100:200].min() > 200      # nothing left for a later stage to find
    assert img[300:400, 300:400].max() < 100 and img[100:112, 100:300].max() < 60


def test_a_found_block_becomes_an_area():
    size = (1000, 500)
    b = {'kind': 'text', 'box': [.1, .1, .5, .2], 'size': size}
    assert A.from_found(b) == {'kind': 'text', 'box': [.096, .092, .504, .208]}
    close = A.from_found(b, [[.1, .204, .5, .3], [.502, .1, .9, .2]])['box']       # no further than its neighbours
    assert close == [.096, .092, .502, .204]
    assert A.from_found({'kind': 'picture', 'box': [.1, .1, .5, .2], 'size': size})['box'] == [.1, .1, .5, .2]
    assert A.covered(b, [{'kind': 'text', 'box': [.1, .1, .4, .2]}]) and not A.covered(b, [{'kind': 'picture', 'box': [0, 0, 1, 1]}])
    assert A.covered(b, [{'kind': 'picture', 'invalid': True, 'box': [0, 0, 1, 1]}])


def test_invalid_areas_are_kept_in_the_settings():
    a = {'kind': 'text', 'box': [.1, .2, .3, .4], 'invalid': True, 'found': True}
    s = S.check({'areas': [a, {'kind': 'picture', 'box': [.5, .2, .6, .4], 'invalid': False}]})
    assert s['areas'] == [a, {'kind': 'picture', 'box': [.5, .2, .6, .4]}] and S.describe(s) == '1 picture area, 1 inv'
    assert S.describe(dict(s, straighten={'R': -1}, page_type={'L': 'text'})) == 'straightened R -1°, L: text page, 1 picture area, 1 inv'
    assert S.reading(s, 'spread') != S.reading({'areas': s['areas'][1:]}, 'spread')            # the scan is read again


def test_the_kind_of_a_found_block():
    text = {'kind': 'text', 'type': 'paragraph'}
    assert A.block_class(text) == 'text' and A.block_class({'kind': 'text', 'type': 'heading'}) == 'heading'
    assert A.block_class({'kind': 'picture', 'type': 'illustration'}, {'kind': 'text'}) == 'picture'
    assert A.block_class(text, {'kind': 'text', 'role': 'caption', 'translation_status': 'translate'}) == 'caption'
    assert A.block_class(text, {'kind': 'text', 'role': 'paragraph', 'translation_status': 'exclude'}) == 'out'


@pytest.mark.parametrize('found', [True, False])
def test_text_on_a_drawing_is_a_hole_in_it(tmp_path, monkeypatch, found):
    """A legend in the corner of a drawing: translated as a caption, gone from the picture, which is otherwise complete."""
    import layout
    a = np.full((700, 600, 3), 235, np.uint8)
    a[100:104, 100:500] = a[100:390, 100:104] = a[380:400, 100:250] = 20        # the drawing
    for k in range(5):
        a[300 + 20 * k:308 + 20 * k, 320:420] = 20                              # the legend
    Image.fromarray(a).save(tmp_path / 't.png')
    pic = [98, 98, 502, 402]
    monkeypatch.setattr(stage1, 'detect_illustrations', lambda *x: [{'bbox': list(pic), 'detector': 'line_art'}] if found else [])
    monkeypatch.setattr(stage1, 'detect_text_regions', lambda *x, **k: [])
    monkeypatch.setattr(stage1.contents, 'detect', lambda *x: None)
    monkeypatch.setattr(stage2, 'ocr_lines', lambda page, box, *x, **k: [
        _line('%s Wort' % m, (320, 300 + 20 * i, 420, 308 + 20 * i)) for i, m in enumerate('abcde')])
    marks = [{'kind': 'text', 'role': 'caption', 'box': [310 / 600, 290 / 700, 430 / 600, 395 / 700]}]
    if not found:
        marks.append({'kind': 'picture', 'box': [v / s for v, s in zip(pic, (600, 700) * 2)]})
    d = {n: tmp_path / n for n in ('s1', 's2', 's3', 's4')}
    run = lambda mod, *args: (monkeypatch.setattr('sys.argv', ['x'] + [str(v) for v in args]), mod.main())
    run(stage1, tmp_path / 't.png', '-o', d['s1'], '--scale', '1', '--layout', 'page', '--areas', json.dumps(marks))
    run(stage2, tmp_path / 't.png', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s2'])
    run(stage3, d['s2'] / 'page_structure_stage2.json', '--stage1-json', d['s1'] / 'page_structure.json', '-o', d['s3'])
    run(stage4, d['s3'] / 'page_structure_stage3.json', '-o', d['s4'])
    doc = docmodel.build_document(json.loads((d['s4'] / 'units.json').read_text()), d['s1'], tmp_path / 'out', tmp_path / 't.png')
    blocks = {b['kind']: b for b in doc['pages'][0]['blocks'] if b['kind'] in ('text', 'figure')}
    fig, text = blocks['figure'], blocks['text']
    assert fig['bbox'] == pic and fig['holes'] == [[310, 290, 430, 395]]
    x, y = fig['crop_bbox'][:2]
    img = np.asarray(Image.open(tmp_path / 'out' / fig['file']).convert('RGB'))
    assert img[290 - y:395 - y, 310 - x:430 - x].min() > 200 and img[380 - y:399 - y, 110 - x:240 - x].max() < 60
    assert text['role'] == 'caption' and text['set_apart'] and not layout.looks_like_body(dict(text, typography={'relative_size': 1.0}))
    assert not any(A.crosses(p['bbox'], text['bbox']) for p in layout.solid_blocks(doc['pages'][0]) if p['kind'] == 'figure')


# ---------------------------------------------------------------- widely spaced letters, a page with a shade
def _spaced(text, gap, word, size=40, tail=60):
    from PIL import ImageDraw
    from typeset import Fonts
    f = Fonts().get('regular', size)
    im = Image.new('RGB', (2400, 160), (230, 220, 185))
    d, x, at = ImageDraw.Draw(im), 60, []
    for c in text:
        if c == ' ':
            x += word - gap
            continue
        d.text((x, 100), c, font=f, fill=(40, 38, 35), anchor='ls')
        at.append((c, x, x + f.getlength(c)))
        x += f.getlength(c) + gap
    return np.array(im)[:, :int(x + tail)], at


def test_letters_far_apart_are_moved_together():
    img, at = _spaced('Verlag für Kunst', 34, 70)
    (row, top, places), = A.closed_up(img)
    assert row.shape[1] < .65 * img.shape[1] and row.shape[0] < img.shape[0] and len(places) == 14
    for (c, x1, x2), (a, b, move) in zip(at, places):                 # every column is known by its place on the page
        assert a + move <= x1 + 6 and b + move >= x2 - 6, c
        assert (row[:, a:b] == img[top:top + row.shape[0], a + move:b + move]).all()
    gaps = [q[0] - p[1] for p, q in zip(places, places[1:])]
    assert min(gaps[5], gaps[8]) > max(g for k, g in enumerate(gaps) if k not in (5, 8))      # the words stay apart
    assert A.closed_up(_spaced('Verlag für Kunst', 1, 14)[0]) == []                       # ordinary letters
    assert A.closed_up(np.full((80, 500, 3), 230, np.uint8)) == []


def test_an_area_with_letters_far_apart_is_read():
    img, at = _spaced('Verlag Berlin', 34, 75)
    page = np.full((400, img.shape[1] + 100, 3), img[0, 0], np.uint8)
    page[200:200 + img.shape[0], 50:50 + img.shape[1]] = img
    line, = A.read(page, [55, 205, 45 + img.shape[1], 195 + img.shape[0]], 'deu', 1.0)
    assert line['text'] == 'Verlag Berlin'
    assert abs(line['bbox'][0] - (50 + at[0][1])) < 12 and abs(line['bbox'][2] - (50 + at[-1][2])) < 12


def test_a_painted_area_has_the_shade_of_the_page():
    """A page that gets darker to the right: in one colour the edges of the patch looked like ink, and gave a text of its own."""
    page = np.repeat(np.linspace(235, 165, 900)[None, :, None], 600, 0).repeat(3, 2).astype(np.uint8)
    inked = page.copy()
    inked[300:330, 200:700:12] = 30
    out = A.paint_over(inked, [{'kind': 'text', 'box': [150, 280, 760, 350]}])
    assert np.abs(out.astype(int) - page.astype(int)).max() <= 6
    dark = page.copy()
    dark[200:360, 100:148] = 20                                        # a picture beside it: its shade does not run in
    out = A.paint_over(dark, [{'kind': 'text', 'box': [150, 280, 760, 350]}])
    assert out[285:345, 155:755].min() > 150
    assert (A.paint_over(page, [{'kind': 'text', 'box': [0, 0, 900, 600]}]) > 100).all()      # nothing beside it at all


def test_a_line_with_letters_far_apart_is_found_and_kept_spaced():
    img, at = _spaced('Verlag Berlin', 44, 95)
    page = np.full((700, img.shape[1] + 300, 3), img[0, 0], np.uint8)
    page[400:400 + img.shape[0], 150:150 + img.shape[1]] = img
    M = np.float32([[1, 0, 0], [.012, 1, 0]])                                   # a little askew
    import cv2
    page = cv2.warpAffine(page, M, page.shape[1::-1], borderMode=cv2.BORDER_REPLICATE)
    a, = A.find_spaced(page, (0, 0, 0, 0), 'deu', 1.0)
    assert a['spaced'] and a['box'][0] < 215 and a['box'][2] > 145 + at[-1][2]
    line, = A.read(page, a['box'], 'deu', 1.0)
    assert line['text'] == 'Verlag Berlin' and line['spaced']
    line['uppercase_ratio'] = .1
    assert A.region([line], '', [], [], 450, page)['type'] != 'footnote_or_footer'        # at the foot of the page
    assert A.find_spaced(page, (0, 0, 0, 0), 'deu', 1.0) and not A.find_spaced(page, (600, 0, 0, 0), 'deu', 1.0)
    near, _ = _spaced('Verlag Berlin', 1, 14)                                    # an ordinary line
    page[400:400 + img.shape[0], 150:] = img[0, 0]
    page[400:400 + near.shape[0], 150:150 + near.shape[1]] = near
    assert A.find_spaced(page, (0, 0, 0, 0), 'deu', 1.0) == []


def test_a_spaced_line_is_set_with_half_of_the_space():
    import layout
    from typeset import Fonts, text_width
    f = Fonts().get('regular', 20 * 8)
    wide = text_width(f, 'Verlag') / 8
    b = {'lines': [{'text': 'Verlag', 'bbox': [0, 0, wide + 5 * 12, 20]}]}
    assert abs(layout.printed_spacing(b, f, 8, 20) - 6) < .01
    assert layout.printed_spacing({'lines': [{'text': 'V', 'bbox': [0, 0, 90, 20]}]}, f, 8, 20) == 0


def test_the_wide_tag():
    from typeset import Fonts, line_words, typeset
    fonts = Fonts()
    get = lambda st: fonts.get(st, 160)
    def width(t):
        (l,), _ = typeset(t, get('regular'), 1e6, 0, False, fonts_for=get)
        return l
    plain, sp, wide = (width(t) for t in ('Nauk Sztuka', '<sp>Nauk Sztuka</sp>', '<sp2>Nauk Sztuka</sp2>'))
    assert plain['width'] < sp['width'] < wide['width']
    assert [w[0] for w in line_words(wide)] == ['Nauk', 'Sztuka']


def test_text_marked_on_a_picture_does_not_join_the_running_text():
    """Page 16L of Landbaukunst: a caption on a map ended without a full stop and went on with the paragraph on the next page."""
    def reg(i, text, y, **k):
        box = [100, y, 500, y + 10]
        return dict({'object_id': i, 'type': 'paragraph', 'bbox': box, 'text': text, 'translation_status': 'translate',
                     'lines': [_line(text, box)]}, **k)
    def book(kind='paragraph', pictures=1, n=1, **k):
        cap = reg('cap', 'Unten: Karte von Schlesien', 600, marked=True, area=[90, 590, 510, 620], **k)
        cap.update(type=kind, lines=cap['lines'] * n)
        pages = [[reg('a', 'Die mittelalterliche Besiedlung schuf hier eine große', 700)], [cap], [reg('b', 'kolonisatorische Kraft, weil sie wuchs.', 100)]]
        ill = [{'object_id': 'ill', 'type': 'illustration', 'bbox': [80, 100, 560, 700]}] * pictures
        return stage4.link_pages([{'page': i + 1, 'input_index': 1, 'side': 'L', 'width': 600, 'height': 800, 'regions': r,
                                   'illustrations': ill if i == 1 else []} for i, r in enumerate(pages)])
    def link(pages):
        return [r.get('continues_to') for p in pages for r in p['regions']]
    assert link(book()) == ['b', None, None]                                                   # on a picture, no type given
    assert link(book('caption', n=5, role_by_hand=True, pictures=0)) == ['b', None, None]      # said to be a caption, however long
    assert link(book(pictures=0))[1] == 'b'                                                    # marked running text still goes on


def test_a_hole_takes_the_shade_of_the_paper_around():
    crop = np.repeat(np.linspace(230, 200, 400)[None, :, None], 200, 0).repeat(3, 2).astype(np.uint8)
    inked = crop.copy()
    inked[90:110, 100:300:9] = 30
    assert np.abs(A.blank(inked, [[90, 80, 310, 120]]).astype(int) - crop.astype(int)).max() <= 6
    photo = crop.copy()
    photo[:80] = 180                                                  # a photo above it: one tone, nothing runs in
    out = A.blank(photo, [[90, 80, 310, 120]])[80:120, 90:310]
    assert (out == out[0, 0]).all()


def test_a_caption_on_a_picture_is_flush_where_it_was_printed():
    import layout
    def cap(*xs):
        lines = [{'text': 'x', 'bbox': [a, 100 + 20 * i, b, 112 + 20 * i]} for i, (a, b) in enumerate(xs)]
        return {'block_id': 'c', 'kind': 'text', 'role': 'caption', 'lines': lines, 'typography': {'glyph_height_px': 10},
                'bbox': [min(a for a, _ in xs), 100, max(b for _, b in xs), 100 + 20 * len(xs)]}
    assert layout.printed_anchor(cap((100, 300), (101, 260), (99, 310))) == 'left'
    assert layout.printed_anchor(cap((100, 300), (150, 301), (120, 300))) == 'right'
    assert layout.printed_anchor(cap((100, 300), (150, 250), (120, 280))) == 'center'
    assert layout.printed_anchor(cap((100, 300))) == 'left'
    b = cap((100, 300), (101, 260))
    fig = {'block_id': 'f', 'kind': 'figure', 'role': 'illustration', 'bbox': [90, 10, 900, 600], 'captions': ['c']}
    page = {'width': 1000, 'height': 800, 'blocks': [fig, b], 'layout': {'columns': []}}
    assert layout.caption_geometry(page, dict(b, figure_ids=['f']))[0] == 'left'


# ---------------------------------------------------------------- the font of an area (0.138)
def test_the_language_of_an_area_in_another_font():
    import typeface as T
    assert T.lang_as('', 'deu_latf') == T.lang_as('fraktur', 'deu_latf') == 'deu_latf'
    assert T.lang_as('antiqua', 'deu_latf') == T.lang_as('antiqua', 'deu') == 'deu' and T.lang_as('fraktur', 'deu') == 'deu_latf'
    assert T.lang_as('antiqua', 'deu_latf+eng') == 'deu+eng' and T.lang_as('fraktur', 'deu+eng') == 'deu_latf+eng'
    assert T.lang_as('antiqua', 'pol') == 'pol' and T.lang_as('fraktur', 'pol') == 'deu_latf+pol' and T.lang_as('antiqua', 'Fraktur') == 'deu'


def test_the_font_of_an_area_is_checked_and_passed_on():
    box = [.1, .1, .5, .2]
    s = S.check({'areas': [{'kind': 'text', 'box': box, 'face': 'antiqua'}, {'kind': 'text', 'box': box, 'face': ''}]})
    assert s['areas'][0]['face'] == 'antiqua' and 'face' not in s['areas'][1]
    assert json.loads(S.stage1_args(s, 'spread')[-1])[0]['face'] == 'antiqua'
    assert [r.get('face') for r in A.regions(s['areas'])] == ['antiqua', None]
    for bad in ({'kind': 'text', 'box': box, 'face': 'gothic'}, {'kind': 'picture', 'box': box, 'face': 'antiqua'}):
        with pytest.raises(S.ScanSettingsError):
            S.check({'areas': [bad]})


def test_an_area_without_the_data_for_its_font_is_read_like_the_book(monkeypatch):
    import typeface as T
    asked = []
    monkeypatch.setattr(T, 'use', asked.append)
    assert stage2.area_lang('fraktur', 'deu') == 'deu_latf' and stage2.area_lang(None, 'deu') == 'deu' and asked == ['deu_latf+deu']
    monkeypatch.setattr(T, 'use', lambda lang: (_ for _ in ()).throw(T.TypefaceError('no data')))
    assert stage2.area_lang('fraktur', 'deu') == 'deu'
