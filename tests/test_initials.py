"""Large first letters: found and taken out of the page, joined to their word, set large in the translation."""
import numpy as np
import pytest
from PIL import Image, ImageDraw

import first_letter
import initials
import layout as L
import render as R
from test_layout import DE, PAPER, PITCH, _doc, _fonts, _para, _pl

STEP = 23


def _page(kind, letter='D', ground=PAPER, lines=7, x=60, top=120):
    """A page whose text begins with a large letter; (image, box of the letter)."""
    im = Image.new('RGB', (620, 460), ground)
    d, fonts = ImageDraw.Draw(im), _fonts()
    f = fonts.get('regular', 19)
    base = [top + k * STEP for k in range(lines)]
    n = 2 if kind == 'dropped' else 1
    big = fonts.get('regular', 58 if kind == 'dropped' else 76)
    foot = base[n - 1]
    box = d.textbbox((x, foot), letter, font=big, anchor='ls')
    d.text((x, foot), letter, font=big, fill=(30, 28, 25), anchor='ls')
    words = iter((DE * 3).split())
    for k, y in enumerate(base):
        left, t = box[2] + 4 if k < n else x, ''
        while f.getlength(t) < 540 - left:
            t += next(words) + ' '
        d.text((left, y), t.strip(), font=f, fill=(30, 28, 25), anchor='ls')
    return np.array(im), box


@pytest.mark.parametrize('kind,lines', [('dropped', 2), ('raised', 1)])
def test_a_large_letter_is_found_and_taken_out(kind, lines):
    rgb, box = _page(kind)
    found = initials.candidates(rgb)
    assert len(found) == 1 and (found[0]['kind'], found[0]['lines']) == (kind, lines)
    assert np.abs(np.array(found[0]['bbox']) - box).max() <= 5
    clean = initials.paint_over(rgb, found)
    x1, y1, x2, y2 = box
    assert clean[y1:y2, x1:x2 - 1].min() > 150 and rgb[y1:y2, x1:x2].min() < 60      # the page itself is not touched
    far = slice(x2 + 6, None)
    assert (clean[:, far] == rgb[:, far]).all() and initials.candidates(clean) == []


def test_no_large_letter_in_plain_text_or_a_heading():
    rgb, _ = _page('dropped', letter=' ')
    assert initials.candidates(rgb) == []
    im = Image.fromarray(rgb)
    ImageDraw.Draw(im).text((60, 70), 'DIE BAUKUNST', font=_fonts().get('regular', 50), fill=(30, 28, 25), anchor='ls')
    assert initials.candidates(np.array(im)) == []


def test_nothing_is_found_on_a_photo():
    rgb, _ = _page('dropped')
    noise = np.random.default_rng(1).normal(0, 40, rgb.shape[:2])[..., None]
    assert initials.candidates(np.clip(rgb + noise, 0, 255).astype(np.uint8)) == []


def _found(**kw):
    return dict({'letter': 'D', 'confidence': 90, 'bbox': [60, 104, 100, 143], 'top': 104, 'foot': 143, 'baseline': 120, 'lines': 2,
                 'kind': 'dropped', 'gap': 2, 'outline': []}, **kw)


def _line(text, x, base):
    return {'bbox': [x, base - 14, 540, base + 4], 'text': text, 'words': [{'text': w, 'bbox': [x, base - 14, x + 30, base], 'conf': 90} for w in text.split()]}


def test_the_letter_goes_back_to_its_word():
    lines = [_line('IESES Buch verdankt', 104, 120), _line('des Preußischen', 104, 143), _line('Volksbildung', 60, 166)]
    assert initials.join(lines, [_found()]) == []
    first = lines[0]
    assert first['text'] == 'Dieses Buch verdankt' == ' '.join(w['text'] for w in first['words'])
    assert first['initial']['capitals'] and first['initial']['lines'] == 2 and 'outline' not in first['initial']
    assert [ln['bbox'][0] for ln in lines] == [60, 60, 60] and 'initial' not in lines[1]
    lines = [_line('m das Jahr', 104, 120)]
    initials.join(lines, [_found(letter='U', kind='raised', lines=1, foot=120)])
    assert lines[0]['text'] == 'Um das Jahr' and 'capitals' not in lines[0]['initial']
    lines = [_line('jener Zeit', 112, 120)]                               # a word of its own
    initials.join(lines, [_found(letter='O', gap=12)])
    assert lines[0]['text'] == 'O jener Zeit' and len(lines[0]['words']) == 3
    assert len(initials.join([_line('weit unten', 60, 400)], [_found()])) == 1


# ---------------------------------------------------------------- in the translation
def _set(tmp_path, ini, pl, blocks=None, n=8):
    p = _para('p1', 'u1', n, 40, 560, 200)
    if ini:
        p['initial'] = ini
    doc = _doc(tmp_path, [[p]])
    fonts = _fonts()
    plan = L.make_plan(doc, {'units': {'u1': {'pl': pl}}}, fonts, {'blocks': blocks or {}})
    lines = plan['pages'][0]['lines']
    return doc, plan, fonts, [ln for ln in lines if ln.get('initial')], [ln for ln in lines if not ln.get('initial')]


DROPPED = {'letter': 'D', 'bbox': [40, 200, 80, 236], 'top': 200, 'foot': 236, 'baseline': 214, 'lines': 2, 'kind': 'dropped', 'capitals': True}
RAISED = {'letter': 'U', 'bbox': [40, 160, 84, 214], 'top': 160, 'foot': 214, 'baseline': 214, 'lines': 1, 'kind': 'raised'}


def test_a_dropped_letter_stands_beside_its_lines(tmp_path):
    doc, plan, fonts, big, rest = _set(tmp_path, DROPPED, _pl(420))
    assert [w[0] for w in big[0]['words']] == ['S'] and rest[0]['words'][0][0] == 'TOSUNKOM' and rest[0]['words'][1][0] == 'politycznym'
    right = big[0]['x'] + big[0]['width']
    assert big[0]['x'] == 40 and [round(ln['x'] - right, 1) for ln in rest[:2]] == [0, 0] and rest[2]['x'] == 40
    assert big[0]['baseline'] == rest[1]['baseline']
    cap = plan['ratios']['regular']['cap']
    assert big[0]['baseline'] - cap * big[0]['size'] == pytest.approx(rest[0]['baseline'] - cap * rest[0]['size'], abs=.5)      # top of the capitals
    assert all(ln['x'] + ln['width'] <= 561 for ln in rest) and not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]
    im = np.asarray(R.draw_page(doc, plan, 0, fonts=fonts, scale=2)[0].convert('L'))
    x1, y1, x2, y2 = [int(2 * v) for v in L.line_box(big[0], plan['ratios'])]
    assert im[y1 + 4:y2, x1:x2].min() < 90


def test_a_raised_letter_stands_on_the_first_line_as_high_as_printed(tmp_path):
    _, plan, _, big, rest = _set(tmp_path, RAISED, 'O' + _pl(420)[1:])
    assert big[0]['baseline'] == rest[0]['baseline'] and rest[1]['x'] == 40 < rest[0]['x']
    box = L.line_box(big[0], plan['ratios'])
    assert box[3] - box[1] == pytest.approx(plan['ratios']['regular']['asc'] * 54 / plan['ratios']['regular']['cap'], rel=.3)
    assert plan['ratios']['regular']['cap'] * big[0]['size'] == pytest.approx(54, abs=.5)


def test_a_human_asks_for_a_large_letter_or_for_none(tmp_path):
    assert not _set(tmp_path, DROPPED, _pl(420), {'p1': {'first_line': 'flush'}})[3]
    big, rest = _set(tmp_path, None, _pl(420), {'p1': {'first_line': 'letter 3 lines'}})[3:]
    assert big[0]['baseline'] == rest[2]['baseline'] and rest[3]['x'] == 40 and rest[0]['words'][0][0] == 'tosunkom'
    assert _set(tmp_path, None, _pl(420), {'p1': {'first_line': 'letter raised'}})[3]
    big, rest = _set(tmp_path, DROPPED, _pl(420), {'p1': {'max_width': .8}})[3:]            # a paragraph with a frame of its own
    assert big[0]['baseline'] == rest[1]['baseline'] and rest[0]['x'] > rest[2]['x'] == big[0]['x']


@pytest.mark.parametrize('pl,letter,word', [('„Nad początkami okresu', '„N', 'AD'), ('<i>Żaden</i> z nich nie', 'Ż', 'ADEN'), ('W roku 1850 było', 'W', 'ROKU')])
def test_quotes_tags_and_words_of_one_letter(tmp_path, pl, letter, word):
    big, rest = _set(tmp_path, DROPPED, pl + ' ' + _pl(400))[3:]
    assert big[0]['words'][0][0] == letter and rest[0]['words'][0][0] == word
    assert big[0]['style'] == ('italic' if '<i>' in pl else 'regular')


@pytest.mark.parametrize('pl', ['1850 był rokiem', '— a jednak', ''])
def test_a_text_that_begins_with_no_letter_is_set_as_usual(pl):
    chain = [(0, {'block_id': 'p1', 'initial': DROPPED})]
    assert first_letter.make(chain, pl, {'blocks': {}}, _fonts(), {'regular': {'cap': .65}}, 16, PITCH) is None


def test_the_letter_is_not_parted_from_its_lines(tmp_path):
    a, b, c = _para('p1', 'u1', 24, 40, 560, 100), _para('p2', 'u2', 2, 40, 560, 100 + 24 * PITCH), _para('p3', 'u3', 6, 40, 560, 100)
    b['initial'] = dict(DROPPED, lines=3)
    doc = _doc(tmp_path, [[a, b], [c]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(1900)}, 'u2': {'pl': _pl(600)}, 'u3': {'pl': _pl(300)}}}, _fonts())
    for pg in plan['pages']:
        big = [ln for ln in pg['lines'] if ln.get('initial')]
        if big:
            assert sum(ln['unit'] == 'u2' and not ln.get('initial') for ln in pg['lines']) >= 3
