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


def test_a_new_area_replaces_the_ones_it_crosses():
    old = [{'kind': 'text', 'box': [0, 0, .2, .2]}, {'kind': 'picture', 'box': [.5, .5, .9, .9]}, {'kind': 'text', 'box': [.2, 0, .4, .2]}]
    new = {'kind': 'text', 'box': [.1, .1, .2, .6]}
    assert A.add(old, new) == [old[1], old[2], new]              # touching edges do not cross
    assert A.add(old, {'kind': 'picture', 'box': [0, 0, 1, 1]}) == [{'kind': 'picture', 'box': [0, 0, 1, 1]}]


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
    got = A.cut_pictures(pics, [{'kind': 'text', 'box': [0, 170, 200, 220]}, {'kind': 'picture', 'box': [350, 50, 600, 90]}])
    assert [r['bbox'] for r in got] == [[0, 0, 200, 170]]            # cut above the subtitle; replaced by the marked picture
    assert A.cut_pictures(pics[:1], [{'kind': 'text', 'box': [0, 5, 200, 195]}]) == []


def test_the_program_does_not_see_the_areas_but_still_finds_the_rest(monkeypatch):
    seen = {}
    monkeypatch.setattr(stage1, 'detect_illustrations', lambda rgb, side, m: seen.update(img=rgb) or [
        {'bbox': [300, 300, 400, 400], 'detector': 'tonal'}])
    monkeypatch.setattr(stage1.contents, 'detect', lambda *a: None)
    monkeypatch.setattr(stage1, 'detect_text_regions', lambda rgb, lang, side, exclude, margins: seen.update(ex=exclude) or [
        {'id': 1, 'bbox': [100, 450, 300, 480], 'text': 'automatic', 'ocr_line_height': 10, 'ocr_confidence': 90}])
    page = np.full((500, 500, 3), 230, np.uint8)
    page[100:120, 100:200] = 0
    regs, _, _ = stage1.process_page(page, 'P', 0, 'deu', marked=[{'kind': 'text', 'role': 'heading', 'box': [90, 90, 210, 130]}])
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
