"""Claude's suggestion for the areas of a scan (claude_areas.py), without calling Claude."""
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

import claude_areas as C
import claude_page


def _page(tilt=0, lines=3):
    """A sparse page: a few rows of letter-like bars, an ornament and a photograph with a light side."""
    im = Image.new('RGB', (800, 1100), (235, 230, 215))
    d = ImageDraw.Draw(im)
    for r in range(lines):
        for k in range(16):
            d.rectangle([150 + 30 * k, 200 + 60 * r, 166 + 30 * k, 222 + 60 * r - (k % 3) * 4 + 8], fill=(20, 20, 20))
    return im.rotate(-tilt, Image.BICUBIC, fillcolor=(235, 230, 215)) if tilt else im


def _answer(page, *areas):
    return lambda exe, model, msg, timeout, cmd, whole: {'structured_output': {'page': page, 'areas': list(areas)}}


def _area(kind, box, role='none'):
    return {'kind': kind, 'role': role, 'box': box, 'starts': ''}


@pytest.mark.parametrize('tilt', [-3.0, 0, 1.7, 5.0])
def test_tilt_of_a_page_with_three_lines(tilt):
    assert abs(C.page_tilt(_page(tilt)) - tilt) < .3


def test_no_tilt_without_lines():
    assert C.page_tilt(Image.new('RGB', (800, 1100), (235, 230, 215))) is None
    a = np.random.default_rng(1).integers(0, 255, (1100, 800, 3), np.uint8)
    assert C.page_tilt(Image.fromarray(a)) is None


def test_rectangles_are_drawn_to_the_print():
    im = _page()
    d = ImageDraw.Draw(im)
    d.rectangle([100, 500, 500, 900], fill=(200, 195, 185))                  # a photograph: only its middle is dark
    d.ellipse([200, 600, 400, 800], fill=(40, 40, 40))
    d.rectangle([620, 208, 780, 211], fill=(20, 20, 20))                     # a rule beside the first line
    got = C.snap(im, [{'kind': 'text', 'box': [155, 203, 700, 226]}, {'kind': 'picture', 'box': [100, 500, 500, 900]},
                      {'kind': 'picture', 'box': [610, 200, 790, 220]}, {'kind': 'text', 'box': [600, 1000, 700, 1040]}])
    x1, y1, x2, y2 = got[0]['box']
    assert 145 <= x1 <= 150 and 190 <= y1 <= 200 and 616 <= x2 <= 622 and 228 <= y2 <= 236      # whole letters, no rule
    assert got[1]['box'] == [100, 500, 500, 900]                             # does not shrink to the dark part
    assert got[2]['box'][3] - got[2]['box'][1] < 12                          # the ornament does
    assert got[3]['box'] == [600, 1000, 700, 1040]                           # nothing there: as it was


def test_text_goes_before_the_drawing_it_stands_in():
    got = C.snap(_page(lines=1), [{'kind': 'picture', 'box': [50, 100, 700, 600]}, {'kind': 'text', 'box': [300, 195, 640, 235]}])
    assert got[0]['box'] == [50, 100, 700, 600] and 295 <= got[1]['box'][0] <= 302 and got[1]['box'][2] >= 616


def test_areas_of_a_kind_are_parted():
    t = lambda *b: {'kind': 'text', 'box': list(b)}
    got = C.apart([t(0, 0, 100, 50), t(0, 44, 100, 90), t(10, 50, 60, 80), {'kind': 'picture', 'box': [0, 0, 100, 90]}])
    assert [a['box'] for a in got] == [[0, 0, 100, 47], [0, 47, 100, 90], [0, 0, 100, 90]]


def test_suggestion_for_a_page():
    im = _page(2.0)
    r = C.suggest(im, chat=_answer('title', _area('text', [140, 195, 630, 235], 'paragraph'), _area('text', [900, 5, 950, 9], 'heading'),
                                   _area('picture', [140, 600, 400, 800])), claude_bin='x')
    assert r['page'] == 'title' and abs(r['tilt'] - 2) < .3
    assert [a['kind'] for a in r['areas']] == ['text', 'picture'] and r['areas'][0]['role'] == 'heading' and 'role' not in r['areas'][1]
    assert all(0 <= v <= 1 for a in r['areas'] for v in a['box'])
    assert C.suggest(im, 0, chat=_answer('blank'), claude_bin='x') == {'page': 'blank', 'tilt': None, 'areas': []}     # set by hand
    assert C.suggest(_page(.2), chat=_answer('blank'), claude_bin='x')['tilt'] is None                                 # the pipeline's
    lists = C.suggest(im, chat=_answer('contents', _area('text', [140, 195, 630, 235], 'paragraph'), _area('picture', [1, 600, 90, 800])),
                      claude_bin='x')
    assert [a['kind'] for a in lists['areas']] == ['picture']
    for bad in ({}, {'page': 'x', 'areas': []}, {'page': 'text'}):
        with pytest.raises(RuntimeError):
            C.suggest(im, chat=lambda *a, **k: {'structured_output': bad}, claude_bin='x')


def test_what_is_sent():
    seen = {}
    C.ask(_page().resize((3200, 4400)), chat=lambda exe, model, msg, timeout, cmd, whole: seen.update(m=json.loads(msg), cmd=cmd) or {
        'structured_output': {'page': 'text', 'areas': []}}, claude_bin='x')
    text = seen['m']['message']['content'][1]['text']
    assert '1140 x 1568 pixels' in text and '{' not in text
    assert C.SYSTEM in seen['cmd'] and json.dumps(C.SCHEMA) in seen['cmd']
    assert json.dumps(claude_page.SCHEMA) in claude_page.command('x', 'opus')
