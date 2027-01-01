import json
from pathlib import Path

import pytest

import numpy as np
from PIL import Image

import layout
import render as R


def _fonts():
    return R.Fonts()


TEXT = ('Najstarsze dzieła, jakie do nas dotarły, należą do drugiej połowy XIII wieku, co dla obszaru '
        'górnośląskiego oznacza epokę wczesnego gotyku. Czystych romańskich zabytków budownictwa, '
        'jakie na Dolnym Śląsku spotykamy jeszcze często, w szczątkach, nie znam.')


def test_justified_lines_fill_the_width():
    f = _fonts().get('regular', 160)
    lines, _ = R.typeset(TEXT, f, 3200, 0.0, True)
    assert len(lines) > 3
    for ln in lines[:-1]:
        assert abs(ln['width'] - 3200) < 1.0
    assert lines[-1]['width'] <= 3200


def test_no_line_ends_with_a_one_letter_word():
    f = _fonts().get('regular', 160)
    text = 'Zakres badań obejmuje w istocie kościoły z cegły i z kamienia, a także o ' * 6
    lines, _ = R.typeset(text, f, 2600, 0.0, True)
    for ln in lines[:-1]:
        last = ln['pieces'][-1]['t'].strip('.,;:')
        assert last.lower() not in R.SINGLE_LETTER


def test_hyphenation_only_with_pyphen():
    f = _fonts().get('regular', 160)
    pieces = R.pieces_of('przebudowami', f)
    if R._HYPH is not None:
        assert len(pieces) > 1 and 'soft' in {p['brk'] for p in pieces}
    else:
        assert len(pieces) == 1
    # kerning-preserving widths: the pieces add up to the whole word
    assert abs(sum(p['w'] for p in pieces) - f.getlength('przebudowami')) < 0.5


def _doc(tmp_path, with_translation=True):
    page = np.full((400, 600, 3), (240, 230, 190), np.uint8)
    page[20:80, 30:200] = (60, 60, 60)                                  # the "photo"
    Image.fromarray(page).save(tmp_path / 'page.png')
    Image.fromarray(page[20:80, 30:200]).save(tmp_path / 'fig.png')
    (tmp_path / 'figures').mkdir(exist_ok=True)
    Image.fromarray(page[20:80, 30:200]).save(tmp_path / 'figures' / 'fig.png')
    lines = [{'bbox': [40, 120 + 22 * i, 560, 134 + 22 * i], 'text': 'x' * 60, 'glyph_height_px': 14}
             for i in range(4)]
    para = {'block_id': 'p1-reg-1', 'kind': 'text', 'role': 'paragraph', 'bbox': [40, 120, 560, 206],
            'line_count': 4, 'unit_id': 'u1', 'lines': lines, 'reading_order': 2,
            'typography': {'glyph_height_px': 14.0, 'line_pitch_px': 22.0, 'alignment': 'justified',
                           'uppercase_ratio': 0.0, 'first_line_indent_px': 0.0}}
    fig = {'block_id': 'p1-ill-1', 'kind': 'figure', 'role': 'illustration', 'bbox': [30, 20, 200, 80],
           'crop_bbox': [30, 20, 200, 80], 'file': 'figures/fig.png', 'reading_order': 1}
    doc = {'_dir': str(tmp_path), 'units': [{'unit_id': 'u1', 'text': 'x'}],
           'pages': [{'page': 1, 'side': 'L', 'image': 'page.png', 'width': 600, 'height': 400, 'scale': 1.0,
                      'image_full': None,
                      'layout': {'paper_color_rgb': [240, 230, 190], 'columns': [{'left': 40, 'right': 560}]},
                      'blocks': [fig, para]}]}
    trans = {'units': {'u1': {'pl': TEXT}} if with_translation else {}}
    return doc, trans


def test_render_end_to_end(tmp_path):
    doc, trans = _doc(tmp_path)
    names, rep = R.render(doc, trans, tmp_path / 'out', _fonts(), resolution='work')
    out = np.asarray(Image.open(tmp_path / 'out' / names[0]).convert('RGB'))
    assert (out[30:70, 40:190] == 60).all()                              # figure pasted
    assert (out[400 - 5, 5] == (240, 230, 190)).all()                    # clean paper
    text_zone = out[115:215, 40:560]
    assert (text_zone.sum(axis=2) < 300).sum() > 200                     # ink was drawn
    assert not rep['warnings']
    assert (tmp_path / 'out' / 'compare.png').exists() and (tmp_path / 'out' / 'report.json').exists()


def test_missing_translation_keeps_original_pixels(tmp_path):
    doc, trans = _doc(tmp_path, with_translation=False)
    page = np.array(Image.open(tmp_path / 'page.png').convert('RGB'))
    page[130:140, 100:300] = (10, 10, 10)                                # "original text" pixels
    Image.fromarray(page).save(tmp_path / 'page.png')
    names, rep = R.render(doc, trans, tmp_path / 'out', _fonts(), resolution='work')
    out = np.asarray(Image.open(tmp_path / 'out' / names[0]).convert('RGB'))
    assert (out[130:140, 100:300] == 10).all()
    assert any('no translation' in w for w in rep['warnings'])


def _blk(widths_texts, justified=False):
    lines = [{'text': t, 'bbox': [0, i * 20, w, i * 20 + 14]} for i, (t, w) in enumerate(widths_texts)]
    return {'lines': lines, 'typography': {'alignment': 'justified' if justified else 'left'}}


def test_fit_track_fills_original_widths():
    f = _fonts().get('regular', 8 * 16)
    txt = 'Mittelalterliche Kirchenportale'
    nat = f.getlength(txt) / 8
    b = _blk([(txt, nat + 31 * 1.0)] * 3)                 # original is 1 px/char wider than natural
    t = R.fit_track([b], f, 8, 16)
    assert abs(t - 1.0) < 0.05
    wide = _blk([(txt, nat + 31 * 9.0)] * 3)              # absurdly wide original: capped at 0.12 em
    assert abs(R.fit_track([wide], f, 8, 16) - 0.12 * 16) < 1e-6
    narrow = _blk([(txt, nat - 20)] * 3)                  # original narrower: never negative
    assert R.fit_track([narrow], f, 8, 16) == 0.0


def test_tracking_option_and_report(tmp_path):
    doc, trans = _doc(tmp_path)
    _, rep0 = R.render(doc, trans, tmp_path / 'o0', _fonts(), tracking=0.0)
    _, rep1 = R.render(doc, trans, tmp_path / 'o1', _fonts(), tracking=0.06)
    u0, u1 = rep0['units'][0], rep1['units'][0]
    assert u0['tracking_em'] == 0.0 and abs(u1['tracking_em'] - 0.06) < 0.002
    assert 'lines_original' in u1
    _, rep2 = R.render(doc, trans, tmp_path / 'o2', _fonts(), size_scale=0.9)
    assert rep2['units'][0]['size_px'] < rep0['units'][0]['size_px'] * 0.95


# ---------------------------------------------------------------- output resolution, line drawings (captions work)
def test_final_pages_are_drawn_at_the_output_dpi(tmp_path):
    doc, trans = _doc(tmp_path)
    page = doc['pages'][0]
    assert R.output_scale(page) == R.DEFAULT_OUTPUT_DPI / R.WORK_DPI
    assert R.output_scale(page, 'work') == 1.0 and R.output_scale(page, 'auto', 240) == 2.0
    names, _ = R.render(doc, trans, tmp_path / 'out', _fonts(), output_dpi=240)
    out = Image.open(tmp_path / 'out' / names[0])
    assert out.size == (1200, 800)                                        # 600 x 400 working px at 2x
    assert (np.asarray(out.convert('RGB'))[60:140, 80:380] == 60).all()   # the figure scaled with the page


def test_line_drawings_are_printed_ink_only():
    paper = np.full((60, 80, 3), (235, 225, 190), np.uint8)
    drawing = paper.copy()
    drawing[10:50, 20:22] = 40; drawing[30:32, 10:70] = 40                # strokes on paper
    photo = np.linspace(40, 230, 60 * 80).reshape(60, 80, 1).repeat(3, axis=2).astype(np.uint8)
    assert R.is_line_drawing(drawing) and not R.is_line_drawing(photo)
    canvas = Image.new('RGB', (80, 60), (250, 245, 230))
    R._ink_only(canvas, Image.fromarray(drawing), (0, 0))
    a = np.asarray(canvas)
    assert tuple(a[5, 5]) == (250, 245, 230)                              # the drawing's paper tone is not pasted
    assert a[20, 20].max() < 80                                           # its strokes are


# ---------------------------------------------------------------- font B and superscripts (2026-11-20)
def test_font_b_and_superscript_markup(tmp_path):
    from typeset import Fonts, styled_pieces, strip_tags, upper_keep_tags, SUP_SCALE
    root = Path(__file__).resolve().parent.parent / 'fonts'
    f = Fonts(str(root / 'CrimsonText-Regular.ttf'), f2=str(root / 'CrimsonPro-Light.ttf'))
    assert f.paths['f2'].endswith('CrimsonPro-Light.ttf') and Fonts(str(root / 'CrimsonText-Regular.ttf')).paths['f2'].endswith('ArchivoNarrow[wght].ttf@700')
    assert f.get('sup_regular', 100).size == pytest.approx(100 * SUP_SCALE, abs=1)
    ps = styled_pieces('ut <f2>ipse advocatus</f2> valeat<sup>2</sup> <i><sup>3</sup></i>', lambda st: f.get(st, 40), 'regular')
    styles = [(p['t'], p.get('style')) for p in ps]
    assert ('ipse', 'f2') in styles and ('tus', 'f2') in styles and ('2', 'sup_regular') in styles
    assert ('3', 'sup_italic') in styles and ('ut', None) in styles
    assert strip_tags('a<f2>b</f2><sup>1</sup>') == 'ab1' and upper_keep_tags('a<f2>b</f2>') == 'A<f2>B</f2>'


def test_three_alternative_fonts():
    from typeset import Fonts, styled_pieces, text_of, typeset
    f = Fonts('Old Standard', f3='Besley Black', f4='Abril Fatface')
    ff = lambda st: f.get(st, 40)
    text = 'a <f2>b <f3>c</f3> d</f2> <f4><b>e</b></f4> <h3><f3>g</f3></h3>'
    got = {p['t']: p.get('style') for p in styled_pieces(text, ff, 'regular')}
    assert got == {'a': None, 'b': 'f2', 'c': 'f3', 'd': 'f2', 'e': 'f4', 'g': 'h3_f3'}      # the inner typeface counts
    assert ff('f3').bt_spec.endswith('Besley[wght].ttf@900') and ff('f4').bt_spec.endswith('AbrilFatface-Regular.ttf')
    lines, _ = typeset(text, ff('regular'), 4000, 0, False, fonts_for=ff)
    again = {p['t']: p.get('style') for p in styled_pieces(text_of(lines), ff, 'regular')}
    assert again == got                                                        # carried to the next page


def test_superscripts_are_raised_when_drawn():
    from PIL import ImageDraw
    from typeset import Fonts
    root = Path(__file__).resolve().parent.parent / 'fonts'
    f = Fonts(str(root / 'CrimsonText-Regular.ttf'))
    img = Image.new('RGB', (200, 80), 'white')
    line = {'x': 10, 'baseline': 60, 'size': 40, 'gap': 10, 'words': [['1', 20, {'style': 'sup_regular'}]]}
    R.draw_line(ImageDraw.Draw(img), line, f.get('regular', 40), 1.0, (0, 0, 0), fonts=f)
    rows = np.where((np.asarray(img.convert('L')) < 128).any(axis=1))[0]
    assert rows.max() < 60 - 0.25 * 40                                  # well above the baseline


def test_old_pages_are_removed_and_nothing_else(tmp_path):
    doc = {'pages': [{'page': 1, 'side': 'P'}] + [{'page': n, 'side': 'LR'[n % 2]} for n in range(2, 7)]}
    keep = ['page_001_P.png', 'page_002_L.png', 'compare_page_006.png', 'book.pdf', 'page_002_R_mine.png', 'my page_009_L.png', 'cover.png']
    old = ['compare_page_007.png', 'page_001_L.png', 'page_002_R.png', 'page_007_R.png']
    for n in keep + old + ['compare.png']:
        (tmp_path / n).write_bytes(b'')
    assert R.remove_old_pages(tmp_path, doc, whole=False) == old
    assert R.remove_old_pages(tmp_path, doc) == ['compare.png']
    assert sorted(f.name for f in tmp_path.iterdir()) == sorted(keep)


def test_a_kept_page_number_is_whole_and_brings_no_paper():
    """The OCR read the number as text, in a box too low for it, on paper darker than the page's colour."""
    from PIL import Image, ImageDraw
    scan = Image.new('RGB', (300, 300), (190, 180, 150))
    ImageDraw.Draw(scan).rectangle([100, 200, 104, 220], fill=(40, 40, 40))
    block = {'block_id': 'n', 'kind': 'text', 'bbox': [95, 203, 115, 211]}
    page = {'layout': {'paper_color_rgb': [235, 225, 190]}, 'blocks': [block]}
    assert R._on_paper(page, block, scan.crop((93, 201, 117, 213)))
    box = R._whole_signs(page, block, scan, (93, 201, 117, 213), 1.0)
    assert box[1] <= 200 and box[3] >= 221
    canvas = Image.new('RGB', scan.size, (235, 225, 190))
    R._ink_only(canvas, scan.crop(box), box[:2])
    assert canvas.getpixel((110, 210)) == (235, 225, 190) and max(canvas.getpixel((102, 210))) < 80
    over = dict(page, blocks=[block, {'block_id': 'f', 'kind': 'figure', 'bbox': [0, 0, 300, 300]}])
    assert not R._on_paper(over, block, scan.crop((93, 201, 117, 213)))        # a part of a picture stays as it is


@pytest.mark.parametrize('background', ['paper', 'scan'])
@pytest.mark.parametrize('scale', [0.02, 0.05, 0.2])
def test_a_page_can_be_drawn_very_small(tmp_path, background, scale):
    """Several pages at once: a speck and a thin rule are less than a pixel then ("index -1 is out of bounds")."""
    doc, trans = _doc(tmp_path)
    Image.new('RGB', (80, 1), (40, 40, 40)).save(tmp_path / 'figures' / 'rule.png')
    page = doc['pages'][0]
    page['blocks'] += [{'block_id': 'p1-reg-2', 'kind': 'text', 'role': 'paragraph', 'bbox': [300, 300, 301, 301], 'line_count': 1, 'unit_id': None,
                        'lines': [{'bbox': [300, 300, 301, 301], 'text': '.', 'glyph_height_px': 1}], 'reading_order': 3, 'typography': {}},
                       {'block_id': 'p1-rule', 'kind': 'graphic', 'role': 'rule', 'bbox': [300, 350, 380, 351], 'crop_bbox': [300, 350, 380, 351],
                        'file': 'figures/rule.png', 'reading_order': 4}]
    fonts = R.Fonts()
    plan = layout.make_plan(doc, trans, fonts)
    plan['pages'][0]['keep'] = ['p1-reg-2']
    rebuilt, original = R.draw_page(doc, plan, 0, fonts, background, scale=scale)
    assert rebuilt.size == original.size == (round(600 * scale), round(400 * scale))
