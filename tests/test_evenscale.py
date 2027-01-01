"""evenscale.py: one scale for the pages of a book."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src' / 'versio'))
import evenscale as E  # noqa: E402
import render_overrides as RO  # noqa: E402

FROM_DPI = 400 / 135.0


def _page(n, scale, full=(3700, 5130)):
    w, h = round(full[0] / scale), round(full[1] / scale)
    box = [round(v / scale) for v in (1000, 1500, 2000, 2600)]
    block = {'block_id': 'b%d' % n, 'kind': 'text', 'role': 'paragraph', 'bbox': box, 'unit_id': 'u%d' % n, 'line_count': 3,
             'lines': [{'bbox': list(box), 'text': 'x', 'confidence': 90.0}], 'typography': {'line_pitch_px': 30.0, 'relative_size': 1.1}}
    return {'page': n, 'scale': scale, 'width': w, 'height': h, 'blocks': [block], 'deskew': {'matrix_src_to_dst': [1.0, 2.0, 3.0]},
            'layout': {'columns': [{'left': box[0], 'right': box[2]}], 'paper_color_rgb': [240, 230, 200], 'body_glyph_height_px': 14.0}}


def _book(odd=FROM_DPI, **more):
    return {'pages': [_page(k, s) for k, s in enumerate((3.281, 3.284, 3.29, 3.27, 3.285), 1)] + [_page(6, odd, **more)]}


def test_a_page_without_lines_to_measure_gets_the_scale_of_the_book():
    doc = _book()
    before = copy.deepcopy(doc)
    assert E.even_out(doc) == [6]
    assert doc['pages'][:5] == before['pages'][:5]                       # the measured pages stay
    p, was = doc['pages'][5], before['pages'][5]
    k = FROM_DPI / 3.284
    assert p['scale'] == 3.284 and abs(p['height'] - doc['pages'][1]['height']) <= 1
    b, old = p['blocks'][0], was['blocks'][0]
    assert b['bbox'] == pytest.approx([v * k for v in old['bbox']], abs=0.51) and b['read_bbox'] == old['bbox']
    assert b['lines'][0]['bbox'] == b['bbox'] and p['layout']['columns'][0]['left'] == b['bbox'][0]
    assert b['typography'] == {'line_pitch_px': pytest.approx(30 * k, abs=0.01), 'relative_size': 1.1}
    assert b['line_count'] == 3 and p['deskew'] == was['deskew'] and p['layout']['paper_color_rgb'] == [240, 230, 200]
    assert E.even_out(doc) == []                                         # once


def test_a_page_of_another_size_or_a_book_without_measures_stays():
    for doc in (_book(full=(3000, 4650)), {'pages': [_page(k, FROM_DPI) for k in range(1, 7)]}, {'pages': []},
                {'pages': [_page(k, 1.0) for k in range(1, 7)]}):
        before = copy.deepcopy(doc)
        assert E.even_out(doc) == [] and doc == before


@pytest.mark.parametrize('odd', [2.561, 3.89])
def test_a_wrong_measure_gets_the_scale_of_the_book(odd):
    doc = _book(odd)                                                     # the sheet is as high as the others: small print, or wide lines
    assert E.measured(doc['pages'][5]) and E.even_out(doc) == [6]
    assert doc['pages'][5]['scale'] == pytest.approx(3.284, abs=0.002) and abs(doc['pages'][5]['height'] - doc['pages'][1]['height']) <= 2


@pytest.mark.parametrize('odd, full', [(2.561, (3000, 4000)), (3.1, (3700, 5130)), (2.561, (4700, 6600))])
def test_a_measured_page_of_another_size_or_nearly_the_same_scale_stays(odd, full):
    doc = _book(odd, full=full)
    before = copy.deepcopy(doc)
    assert E.even_out(doc) == [] and doc == before


def test_the_numbers_are_those_of_the_scale_detection():
    import scale
    assert (E.REF_DPI, E.MIN_WORK_HEIGHT) == (scale.REF_DPI, scale.MIN_WORK_HEIGHT)
    assert not E.measured({'scale': scale.dpi_scale(5130, 400), 'height': 1731})
    assert not E.measured({'scale': scale.dpi_scale(2731, 600), 'height': 1250})
    assert E.measured({'scale': 3.284, 'height': 1562})


def test_an_adjustment_made_before_still_finds_its_block():
    doc = _book()
    was = {'at': list(doc['pages'][5]['blocks'][0]['bbox'])}
    E.even_out(doc)
    assert RO._place(doc['pages'][5]['blocks'][0]) == was['at'] != doc['pages'][5]['blocks'][0]['bbox']
