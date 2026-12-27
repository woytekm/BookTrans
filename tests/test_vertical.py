"""Text that runs up or down the page (vertical.py): found, read, set, drawn, moved, corrected."""
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

import added
import areas as A
import caption_tools
import docmodel
import figure_edits as FE
import layout as L
import pageindex
import render as R
import scan_settings as S
import stage1
import stage2
import stage3
import stage4
import vertical as V
from reading_order import same_line_order
from test_layout import _doc, _fig, _fonts, _para, _pl

SIZE = (700, 1000)
CAPTION = ['Abb. 14 und 15. Der alte Speicher des Pfarrers', 'mit dem Dach aus Schindeln und einer Laube', 'im Hof']


def _font(size):
    from pathlib import Path
    return ImageFont.truetype(str(Path(__file__).resolve().parents[1] / 'fonts' / 'CrimsonText-Regular.ttf'), size)


def _scan(turn=None, photo=True, k=3):
    """A page at ``k`` x the working size: a photograph, with a caption along its side that runs ``turn``; lines of level text."""
    W, H = SIZE
    img = Image.new('RGB', (W * k, H * k), (236, 226, 196))
    d = ImageDraw.Draw(img)
    for i in range(4):
        d.text((100 * k, (90 + 24 * i) * k), 'Die Scheunen der Bauern stehen am Rand des Dorfes und sind aus Holz', font=_font(17 * k), fill=(30, 26, 22))
    if photo:
        rng = np.random.default_rng(1)
        noise = rng.integers(30, 120, (120, 80), np.uint8)
        img.paste(Image.fromarray(noise).resize((400 * k, 600 * k), Image.BICUBIC).convert('RGB'), (150 * k, 250 * k))
    if turn:
        strip = Image.new('RGB', (560 * k, 70 * k), (236, 226, 196))
        s = ImageDraw.Draw(strip)
        for i, t in enumerate(CAPTION):
            s.text((10 * k, (4 + 19 * i) * k), t, font=_font(16 * k), fill=(30, 26, 22))
        up = turn == 'up'
        img.paste(strip.rotate(90 if up else -90, expand=True), ((565 if up else 65) * k, 260 * k))
    full = np.asarray(img)
    return np.asarray(img.resize((W, H), Image.LANCZOS)), full, float(k)


# ---------------------------------------------------------------- coordinates
@pytest.mark.parametrize('turn', V.TURNS)
def test_boxes_turn_with_the_picture_and_back(turn):
    page = np.zeros((100, 60), np.uint8)
    page[70:90, 10:15] = 1
    box = V.to_turned([10, 70, 15, 90], (60, 100), turn)
    ys, xs = np.nonzero(V.turned_image(page, turn))
    assert box == [xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]
    assert V.to_page(box, (60, 100), turn) == [10, 70, 15, 90]
    assert np.array_equal(np.asarray(V.turned_picture(Image.fromarray(page), turn)), V.turned_image(page, turn))


# ---------------------------------------------------------------- finding and reading
@pytest.mark.parametrize('turn', V.TURNS)
def test_a_caption_beside_a_picture_is_found_and_read(turn):
    page, full, f = _scan(turn)
    found = V.find(page, (10, 10, 10, 10), 'deu', hires=lambda: full, f=f)
    assert [a['turn'] for a in found] == [turn]
    lines = A.read(page, found[0]['box'], 'deu', 2.0, full, f, turn)
    assert len(lines) == 3 and lines[2]['text'] == 'im Hof'             # the short last line belongs to it
    assert 'Speicher des Pfarrers' in lines[0]['text'] and lines[0]['turn'] == turn
    x1, y1, x2, y2 = lines[0]['bbox']
    assert y2 - y1 > 10 * (x2 - x1)
    xs = [ln['bbox'][0] for ln in lines]
    assert xs == sorted(xs, reverse=turn == 'down')


def test_nothing_is_found_among_level_text_and_in_a_photograph():
    page, full, f = _scan(None)
    assert V.find(page, (10, 10, 10, 10), 'deu', hires=lambda: full, f=f) == []


def test_the_columns_of_a_turned_list():
    side = np.zeros((200, 400), np.uint8)
    rows = [[20, 20 + 20 * i, 360, 30 + 20 * i] for i in range(6)]
    for _, y1, _, y2 in rows:
        side[y1:y2, 20:180:2] = side[y1:y2, 200:360:2] = 255
    assert [(b[0], b[2]) for b in V._columns(side, [20, 20, 360, 130], rows)] == [(20, 179), (200, 360)]
    assert len(V._columns(side, [20, 20, 360, 50], rows[:2])) == 1      # two lines: a wide word space can be in both


def test_lettering_in_a_drawing_stays_with_it():
    found = [{'box': [100, 100, 110, 300]}, {'box': [500, 100, 510, 300]}]
    assert V.outside(found, [{'bbox': [50, 50, 400, 400]}]) == found[1:]


def test_a_picture_ends_at_the_caption_beside_it():
    assert V.clear_of([100, 100, 402, 400], [[400, 90, 420, 420]]) == [100, 100, 400, 400]
    assert V.clear_of([100, 100, 402, 400], [[80, 90, 101, 420], [600, 0, 610, 900]]) == [101, 100, 402, 400]


def test_a_marked_area_decides_for_itself_or_is_told():
    page, full, f = _scan('up')
    box = [563, 255, 632, 825]
    assert A.read(page, box, 'deu', 2.0, full, f)[0]['turn'] == 'up'
    assert not any(ln.get('turn') for ln in A.read(page, box, 'deu', 2.0, full, f, 'across'))
    level = A.read(page, [95, 85, 640, 190], 'deu', 2.0, full, f)
    assert len(level) == 4 and not level[0].get('turn')


def test_the_direction_is_a_setting_of_the_area():
    box = [.1, .1, .2, .9]
    s = S.check({'areas': [{'kind': 'text', 'box': box, 'turn': 'up', 'role': 'caption'}, {'kind': 'text', 'box': box, 'turn': ''}]})
    assert s['areas'][0]['turn'] == 'up' and 'turn' not in s['areas'][1]
    assert json.loads(S.stage1_args(s, 'spread')[-1])[0]['turn'] == 'up'
    for bad in ({'kind': 'text', 'box': box, 'turn': 'sideways'}, {'kind': 'picture', 'box': box, 'turn': 'up'}):
        with pytest.raises(S.ScanSettingsError):
            S.check({'areas': [bad]})


def test_through_the_stages(tmp_path, monkeypatch):
    """A page as a scan: the caption becomes a text of its own, the photograph stays without it."""
    _, full, _ = _scan('up')
    Image.fromarray(full).save(tmp_path / '1.png')
    run = lambda mod, *args: (monkeypatch.setattr('sys.argv', [mod.__name__] + [str(a) for a in args]), mod.main())
    run(stage1, tmp_path / '1.png', '-o', tmp_path / 's1', '--layout', 'page', '--scale', '3', '--edge-margin', '10')
    run(stage2, tmp_path / '1.png', '--stage1-json', tmp_path / 's1' / 'page_structure.json', '-o', tmp_path / 's2')
    p1 = json.loads((tmp_path / 's1' / 'page_structure.json').read_text())
    p2 = json.loads((tmp_path / 's2' / 'page_structure_stage2.json').read_text())
    data = stage3.classify(p2, p1, .3)
    page = data['pages'][0]
    cap = [r for r in page['regions'] if r.get('turn')]
    assert len(cap) == 1 and cap[0]['type'] == 'caption' and cap[0]['line_count'] == 3
    assert len(page['illustrations']) == 1 and page['illustrations'][0]['bbox'][2] <= cap[0]['bbox'][0]
    assert stage4.body_paragraphs(page) and cap[0] not in stage4.body_paragraphs(page)
    img = np.asarray(Image.open(tmp_path / 's1' / p1['pages'][0]['page_image']).convert('RGB'))
    model = docmodel.build_page(page, 'pages/p.png', img, tmp_path / 'figures', {})
    b = next(b for b in model['blocks'] if b.get('turn'))
    assert b['turn'] == 'up' and b['set_apart'] and b['figure_ids'] and b['lines'][0]['turn'] == 'up'
    assert 17 <= b['typography']['line_pitch_px'] <= 21
    fig = next(b for b in model['blocks'] if b['kind'] == 'figure')
    assert fig['crop_bbox'][2] <= b['bbox'][0]


def test_reading_order_of_columns():
    r = lambda i, turn, box: {'id': i, 'bbox': box, 'turn': turn}
    up = [r('d', 'up', [400, 100, 500, 300]), r('n', 'up', [600, 100, 620, 900]), r('c', 'up', [402, 320, 500, 500]), r('a', 'up', [401, 600, 500, 900])]
    level = {'id': 'x', 'bbox': [100, 50, 300, 60]}
    assert [q['id'] for q in same_line_order([level] + up)] == ['x', 'a', 'c', 'd', 'n']
    down = [r('a', 'down', [400, 100, 500, 300]), r('n', 'down', [300, 100, 320, 900]), r('b', 'down', [402, 320, 500, 500])]
    assert [q['id'] for q in same_line_order(down)] == ['a', 'b', 'n']


def test_figure_numbers_are_no_column_of_text(tmp_path):
    img = np.full((400, 300, 3), 230, np.uint8)
    num = {'object_id': 'n', 'type': 'paragraph', 'bbox': [100, 50, 110, 60], 'text': '12', 'line_count': 1,
           'lines': [{'bbox': [100, 50, 110, 60], 'text': '12', 'glyph_height': 8}]}
    page = {'page': 1, 'side': 'P', 'width': 300, 'height': 400, 'x_offset': 0, 'regions': [num], 'illustrations': []}
    assert docmodel.build_page(page, 'p.png', img, tmp_path / 'f', {})['layout']['columns'] == []


# ---------------------------------------------------------------- setting and drawing
def _book(tmp_path, turn, text='Il. 14 i 15. Stary spichlerz proboszcza z dachem krytym gontem'):
    """A page with body text and, below, a picture with a caption along its side."""
    fig = _fig('f', (150, 300, 450, 700), tmp_path)
    size = (600, 800)
    x = 462 if turn == 'up' else 118
    boxes = [[x, 330, x + 12, 690], [x + 18, 430, x + 30, 690]] if turn == 'up' else [[x + 8, 310, x + 20, 670], [x - 10, 310, x + 2, 560]]
    lines = [{'bbox': b, 'text': t, 'glyph_height_px': 12.0, 'turn': turn} for b, t in zip(boxes, ('Abb. 14 und 15. Der alte Speicher des Pfarrers mit einem', 'Dach aus Schindeln und einer Laube'))]
    box = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
    cap = {'block_id': 'c', 'kind': 'text', 'role': 'caption', 'unit_id': 'uc', 'turn': turn, 'set_apart': True, 'marked': True, 'bbox': box,
           'text': '\n'.join(ln['text'] for ln in lines), 'line_count': 2, 'lines': lines, 'figure_ids': ['f'],
           'typography': {'glyph_height_px': 12.0, 'line_pitch_px': 18.0, 'alignment': 'left', 'uppercase_ratio': 0.0}}
    doc = _doc(tmp_path, [[_para('p', 'u', 6, 40, 560, 60), fig, cap]], size=size)
    tr = {'units': {'u': {'pl': _pl(380)}, 'uc': {'pl': text}}}
    return doc, tr


@pytest.mark.parametrize('turn', V.TURNS)
def test_the_translation_runs_like_the_original(tmp_path, turn):
    doc, tr = _book(tmp_path, turn)
    plan = L.make_plan(doc, tr, _fonts())
    lines = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'uc']
    assert lines and all(ln['turn'] == turn for ln in lines)
    boxes = [L.line_box(ln, plan['ratios']) for ln in lines]
    for x1, y1, x2, y2 in boxes:
        assert y2 - y1 > 3 * (x2 - x1) and 290 <= y1 and y2 <= 710
        assert x1 >= 450 if turn == 'up' else x2 <= 150                       # beside the picture, not on it
    first = lines[0]['baseline']
    assert abs(first - (690 if turn == 'up' else 310)) < 12                   # it starts where the printed one does
    if len(lines) > 1:
        assert (lines[1]['x'] > lines[0]['x']) == (turn == 'up')
    assert not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]
    level = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'u']
    assert level and not any(ln.get('turn') for ln in level)
    ext = added.line_extent(lines)
    assert ext[3] - ext[1] > ext[2] - ext[0]


@pytest.mark.parametrize('turn', V.TURNS)
def test_a_turned_line_is_drawn_like_a_level_one(turn):
    fonts = _fonts()
    line = {'x': 40.0, 'baseline': 60.0, 'width': 120.0, 'size': 20.0, 'track': 0.0, 'gap': 5.0, 'style': 'regular', 'words': [['Spichlerz', 70.0], ['stary', 40.0]]}
    level = Image.new('RGB', (200, 100), (255, 255, 255))
    R.draw_line(ImageDraw.Draw(level), line, fonts.get('regular', 40), 1.0, (0, 0, 0), fonts=fonts)
    size = (100, 200)                                                         # the page the level copy belongs to
    page = Image.new('RGB', size, (255, 255, 255))
    R.draw_line(ImageDraw.Draw(page), V.plan_lines([line], size, turn)[0], fonts.get('regular', 40), 1.0, (0, 0, 0), fonts=fonts)
    diff = np.abs(V.turned_image(np.asarray(page).astype(int), turn) - np.asarray(level).astype(int))
    assert np.asarray(level).min() < 60 and diff.mean() < 1.0 and (diff > 100).mean() < .001


def test_without_a_translation_the_pixels_stay(tmp_path):
    doc, tr = _book(tmp_path, 'up')
    del tr['units']['uc']
    plan = L.make_plan(doc, tr, _fonts())
    assert 'c' in plan['pages'][0]['keep'] and not any(ln['unit'] == 'uc' for ln in plan['pages'][0]['lines'])


def test_moves_and_block_settings_work_on_it(tmp_path):
    doc, tr = _book(tmp_path, 'up')
    base = [ln for ln in L.make_plan(doc, tr, _fonts())['pages'][0]['lines'] if ln['unit'] == 'uc']
    moved = [ln for ln in L.make_plan(doc, tr, _fonts(), {'blocks': {'c': {'dx': 20, 'dy': -15}}})['pages'][0]['lines'] if ln['unit'] == 'uc']
    assert [(round(b['x'] - a['x']), round(b['baseline'] - a['baseline'])) for a, b in zip(base, moved)] == [(20, -15)] * len(base)
    plan = L.make_plan(doc, tr, _fonts(), {'blocks': {'c': {'size_scale': 1.3, 'max_width': 1.0}}})
    big = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'uc']
    assert big[0]['size'] > 1.1 * base[0]['size']
    x1, y1, x2, y2 = next(u for u in plan['report']['units'] if u['unit'] == 'uc')['area']
    assert y2 - y1 > x2 - x1 and 440 < x1 and y2 <= 700


# ---------------------------------------------------------------- the windows' helpers
def test_a_picture_turned_into_text_runs_as_it_was_read(tmp_path):
    page, full, f = _scan('up')
    (tmp_path / 'pages').mkdir()
    Image.fromarray(page).save(tmp_path / 'pages' / 'w.png')
    Image.fromarray(full).save(tmp_path / 'pages' / 'f.png')
    fig = _fig('f', (563, 255, 632, 825), tmp_path)
    doc = _doc(tmp_path, [[fig]], size=SIZE)
    doc['pages'][0].update(image='pages/w.png', image_full='pages/f.png', scale=f)
    doc['units'] = []
    lines = FE.ocr_region(doc, doc['pages'][0], fig)
    assert len(lines) == 3 and all(ln['turn'] == 'up' for ln in lines)
    data = FE.set_text(FE.empty(), doc['pages'][0], fig, 'caption', '\n'.join(ln['text'] for ln in lines), lines)
    assert data['figures']['f']['turn'] == 'up'
    two = FE.set_text(FE.empty(), doc['pages'][0], fig, 'caption', 'eins\nzwei', lines)['figures']['f']['lines']
    assert two[0]['bbox'][2] <= two[1]['bbox'][0] + 1 and two[0]['bbox'][3] - two[0]['bbox'][1] > 500      # shared out side by side
    FE.apply(doc, data)
    b = doc['pages'][0]['blocks'][0]
    assert b['kind'] == 'text' and b['turn'] == 'up' and b['set_apart'] and 8 <= b['typography']['glyph_height_px'] <= 16
    plan = L.make_plan(doc, {'units': {b['unit_id']: {'pl': 'Il. 14 i 15. Stary spichlerz'}}}, _fonts())
    assert plan['pages'][0]['lines'][0]['turn'] == 'up'


def test_a_word_of_a_turned_line_has_its_box():
    line = {'text': 'alter Hof', 'bbox': [10, 100, 20, 190], 'turn': 'up'}
    assert pageindex.line_box(line, 6, 9)[0] == [10, 100, 20, 130]
    assert pageindex.line_box(dict(line, turn='down'), 6, 9)[0] == [10, 160, 20, 190]


def test_the_caption_helper_shows_it_level():
    img = Image.new('RGB', (100, 400))
    z, _ = caption_tools.zoomed(img, [10, 50, 30, 350], width=300, turn='up')
    assert z.width > 5 * z.height


# ---------------------------------------------------------------- legends
def test_numbers_in_brackets_are_no_marks_of_a_list():
    rows = ['7 GEBURT (5)', '8 KÖNIGE (7)', '9 TEMPEL (8)']
    assert A.list_breaks(rows, '7 Narodzenie (5) 8 Królowie (7) 9 Świątynia (8)') == '7 Narodzenie (5)\n8 Królowie (7)\n9 Świątynia (8)'
    rows = ['ALTES TESTAMENT:', '1 MENSCH', '2 FALL', '3 ARCHE']
    assert A.list_breaks(rows, 'Stary Testament: 1 człowiek 2 upadek 3 arka') == 'Stary Testament:\n1 człowiek\n2 upadek\n3 arka'
    assert A.list_breaks(rows, '1 człowiek 2 upadek 3 arka') == '1 człowiek 2 upadek 3 arka'
