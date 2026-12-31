"""The flow of the running text (flow.py), what stands between it, and added pages (added.py)."""
import pytest
from PIL import Image, ImageOps

import added
import footnotes
import layout as L
import render as R
from test_layout import PITCH, _doc, _fig, _fonts, _head, _para, _pl, _words_of


def _piece(tmp_path, bid, box, role='page_mark'):
    b = _fig(bid, box, tmp_path)
    return dict(b, kind='graphic', role=role)


def _tops(plan, pi, unit):
    asc = plan['ratios']['regular']['asc']
    return [ln['baseline'] - asc * ln['size'] for ln in plan['pages'][pi]['lines'] if ln['unit'] == unit]


def _plan(doc, st=None, **texts):
    return L.make_plan(doc, {'units': {u: {'pl': t} for u, t in texts.items()}}, _fonts(), st or {})


def _sheet_words(plan, unit):
    return [w for s in plan['added'] for ln in s['lines'] if ln['unit'] == unit for w, *_ in ln['words']]


def _same(words, text):
    return ''.join(words).replace('-', '') == text.replace(' ', '').replace('-', '')


# ------------------------------------------------------------------ a page that is a little too full
def test_the_last_lines_use_the_free_sheet_below_instead_of_the_next_page(tmp_path):
    doc = _doc(tmp_path, [[_para('a', 'u1', 10, 40, 560, 100)], [_para('b', 'u2', 10, 40, 560, 100)]])
    plan = _plan(doc, {'fitting': 'size'}, u1=_pl(700), u2=_pl(500))
    assert not [ln for ln in plan['pages'][1]['lines'] if ln['unit'] == 'u1'] and not plan['added']
    assert max(_tops(plan, 0, 'u1')) > 100 + 9.5 * PITCH


def test_text_printed_across_two_pages_is_not_pulled_onto_the_first(tmp_path):
    doc = _doc(tmp_path, [[_para('a', 'u1', 10, 40, 560, 100, last_short=False)], [_para('b', 'u1', 5, 40, 560, 100), _para('c', 'u2', 8, 40, 560, 100 + 5 * PITCH)]])
    plan = _plan(doc, u1=_pl(1130), u2=_pl(560))
    assert len(_tops(plan, 0, 'u1')) == 10 and len(_tops(plan, 1, 'u1')) >= 3


def test_what_goes_on_on_the_next_page_is_not_a_line_or_two(tmp_path):
    a, num = _para('a', 'u1', 28, 40, 560, 100), _piece(tmp_path, 'n', (290, 730, 310, 742))
    doc = _doc(tmp_path, [[a, num], [_para('b', 'u2', 10, 40, 560, 100)]])
    for chars in range(2350, 3000, 80):
        n = len(_tops(_plan(doc, {'fitting': 'size'}, u1=_pl(chars), u2=_pl(400)), 1, 'u1'))
        assert n == 0 or n >= 3, (chars, n)


def test_smaller_type_has_closer_lines(tmp_path):
    doc = _doc(tmp_path, [[_para('a', 'u1', 28, 40, 560, 100), _piece(tmp_path, 'n', (290, 710, 310, 722))], [_para('b', 'u2', 10, 40, 560, 100)]])
    plan = _plan(doc, u1=_pl(2560), u2=_pl(400))
    body, tops = plan['pages'][0]['body'], sorted(_tops(plan, 0, 'u1'))
    assert body['size_factor'] < 1 and abs((tops[1] - tops[0]) / PITCH - body['size_factor']) < 0.02


# ------------------------------------------------------------------ what stands between the paragraphs
def test_a_line_far_below_the_text_stays_when_the_text_is_longer(tmp_path):
    a, sign = _para('a', 'u1', 6, 40, 560, 100), _para('s', 'u2', 1, 40, 560, 500)
    doc = _doc(tmp_path, [[a, sign]])
    y = [min(_tops(_plan(doc, u1=_pl(c), u2='Wrocław, wiosna 1934'), 0, 'u2')) for c in (380, 700)]
    assert abs(y[0] - y[1]) < 1 and abs(y[0] - 500) < 2


def test_place_and_name_on_one_line_stay_side_by_side(tmp_path):
    a = _para('a', 'u1', 6, 40, 560, 100)
    left, right = _para('l', 'u2', 1, 40, 200, 100 + 7 * PITCH, last_short=False), _para('r', 'u3', 1, 400, 560, 100 + 7 * PITCH, last_short=False)
    doc = _doc(tmp_path, [[a, left, right], [_para('b', 'u4', 6, 40, 560, 100)]])
    plan = _plan(doc, u1=_pl(460), u2='Wiosna 1937', u3='Hans Helmigk', u4=_pl(300))
    (y1,), (y2,) = _tops(plan, 0, 'u2'), _tops(plan, 0, 'u3')
    assert abs(y1 - y2) < 2 and y1 > max(_tops(plan, 0, 'u1')) + 0.9 * PITCH


def test_a_kept_piece_between_paragraphs_goes_with_the_text(tmp_path):
    a, rule = _para('a', 'u1', 5, 40, 560, 100), _piece(tmp_path, 'r', (250, int(100 + 5.5 * PITCH), 350, int(100 + 5.5 * PITCH) + 6), role='rule')
    doc = _doc(tmp_path, [[a, rule, _para('b', 'u2', 5, 40, 560, 100 + 7 * PITCH)]])
    plan = _plan(doc, u1=_pl(640), u2=_pl(300))
    dy = plan['pages'][0]['auto']['r'][1]
    assert dy > 0.9 * PITCH and max(_tops(plan, 0, 'u1')) + 0.8 * PITCH < rule['bbox'][1] + dy < min(_tops(plan, 0, 'u2'))
    assert not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


def test_a_piece_inside_a_paragraph_stays(tmp_path):
    a, scrap = _para('a', 'u1', 8, 40, 560, 100), _piece(tmp_path, 's', (480, int(100 + 3 * PITCH), 556, int(100 + 3 * PITCH) + 14), role='rule')
    a['lines'][3]['bbox'][2] = 470
    plan = _plan(_doc(tmp_path, [[a, scrap]]), u1=_pl(560))
    assert 's' not in plan['pages'][0].get('auto', {}) and not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


def test_text_goes_round_a_picture_where_a_human_put_it(tmp_path):
    fig = _fig('f', (60, 420, 540, 520), tmp_path)
    plan = _plan(_doc(tmp_path, [[_para('a', 'u1', 12, 40, 560, 100), fig]]), {'blocks': {'f': {'dy': -200}}}, u1=_pl(800))
    assert not [t for t in _tops(plan, 0, 'u1') if 220 - 0.8 * PITCH < t < 320 - 2]


def test_a_few_lines_alone_under_a_picture_are_its_caption(tmp_path):
    fig, cap = _fig('f', (60, 100, 540, 500), tmp_path), _para('c', 'u2', 1, 60, 500, 515, last_short=False)
    doc = _doc(tmp_path, [[_para('a', 'u1', 28, 40, 560, 100)], [fig, cap], [_para('b', 'u3', 10, 40, 560, 100)]])
    plan = _plan(doc, u1=_pl(1500), u2='Il. 1. Kolonia robotników leśnych w powiecie toszecko-gliwickim, około roku 1800', u3=_pl(500))
    assert _tops(plan, 1, 'u2') and not _tops(plan, 2, 'u2') and {ln['role'] for ln in plan['pages'][1]['lines']} == {'caption'}


# ------------------------------------------------------------------ added pages
def _too_much(tmp_path, sides='LR', chars=2700):
    """A page with far more text than it holds; a chapter begins on the next one."""
    a, num = _para('a', 'u1', 26, 40, 560, 100), _piece(tmp_path, 'n', (40, 730, 60, 742))
    doc = _doc(tmp_path, [[a, num], [_head('h', 'uh', 'VORWORT', 100), _para('b', 'u2', 20, 40, 560, 140)]])
    for k, (p, s) in enumerate(zip(doc['pages'], sides)):
        p.update(side=s, spread=1 if sides == 'LR' else k + 1)
    return doc, {'u1': _pl(chars), 'uh': 'PRZEDMOWA', 'u2': _pl(700)}


def test_text_without_a_place_gets_a_whole_spread_in_a_book_of_spreads(tmp_path):
    doc, tr = _too_much(tmp_path)
    plan = _plan(doc, **tr)
    assert [(s['side'], s['after'], s['page'], bool(s['lines'])) for s in plan['added']] == [('L', 1, 1, True), ('R', 1, 1, False)]
    assert not [ln for ln in plan['pages'][1]['lines'] if ln['unit'] == 'u1']           # nothing above the new chapter
    assert _same(_words_of(plan, 'u1') + _sheet_words(plan, 'u1'), tr['u1'])
    assert plan['added'][0]['number']['block'] == 'n' and plan['added'][0]['number']['page'] == 0
    assert any('added page' in w for w in plan['report']['warnings'])


@pytest.mark.parametrize('sides, wish, want', [('PP', 'book', [('P', 0)]), ('LR', 'page', [('L', 0)]), ('LR', 'none', [])])
def test_the_kind_of_added_pages_can_be_chosen(tmp_path, sides, wish, want):
    doc, tr = _too_much(tmp_path, sides)
    plan = _plan(doc, {'added_pages': wish}, **tr)
    assert [(s['side'], s['after']) for s in plan['added']] == want
    assert _same(_words_of(plan, 'u1') + _sheet_words(plan, 'u1'), tr['u1'])


def test_very_much_text_fills_more_than_one_added_page(tmp_path):
    doc, tr = _too_much(tmp_path, chars=7000)
    plan = _plan(doc, **tr)
    assert [bool(s['lines']) for s in plan['added']][:2] == [True, True] and len(plan['added']) % 2 == 0
    assert _same(_words_of(plan, 'u1') + _sheet_words(plan, 'u1'), tr['u1'])
    assert all(ln['baseline'] < 780 for s in plan['added'] for ln in s['lines'])


def test_the_rest_before_a_heading_takes_the_heading_along(tmp_path):
    a, h, b = _para('a', 'u1', 12, 40, 560, 100), _head('h', 'uh', 'KREIS', 100 + 13 * PITCH), _para('b', 'u2', 12, 40, 560, 100 + 15 * PITCH)
    doc = _doc(tmp_path, [[a, h, b, _piece(tmp_path, 'n', (40, 730, 60, 742))]])
    tr = {'u1': _pl(3300), 'uh': 'POWIAT', 'u2': _pl(700)}
    plan = _plan(doc, **tr)
    assert {ln['unit'] for ln in plan['pages'][0]['lines']} == {'u1'}
    order = [ln['unit'] for s in plan['added'] for ln in sorted(s['lines'], key=lambda x: x['baseline'])]
    assert list(dict.fromkeys(order)) == ['u1', 'uh', 'u2']
    for u in tr:
        assert _same(_words_of(plan, u) + _sheet_words(plan, u), tr[u])


def test_a_note_goes_to_the_added_page_with_its_mark(tmp_path):
    doc, tr = _too_much(tmp_path)
    note = _para('fn', 'un', 1, 40, 560, 700, last_short=False)
    note.update(role='footnote_or_footer', bbox=[40, 700, 560, 709])
    doc['pages'][0]['blocks'].append(note)
    tr.update(un='¹ Zob. H. Aubin, Wrocław 1930.', u1=tr['u1'][:-1] + ' Opolu.¹')
    plan = _plan(doc, **tr)
    assert _sheet_words(plan, 'un') and not _words_of(plan, 'un')
    s = plan['added'][0]
    assert min(ln['baseline'] for ln in s['lines'] if ln['unit'] == 'un') > max(ln['baseline'] for ln in s['lines'] if ln['unit'] == 'u1')


def test_marks_of_notes():
    assert [footnotes.mark_of(t) for t in ('⁵ Zob.', '19 A. Potthast', '1) H. Aubin', '*) Punkty', 'a) coś', '1930 r. był')] == ['5', '19', '1', '*', None, None]
    assert footnotes.marks_in('na lwie.¹ W Nysie († 1564), tabl. 82. ³ i na Śląsku¹² oraz w górach1) znów') == ['1', '3', '12', '1']
    assert footnotes.mark_of('<sup>12</sup> Zob.') == '12' and footnotes.marks_in('w <i>Opolu</i>.<sup>12</sup> Dalej') == ['12']


def test_added_pages_are_drawn_saved_and_removed_again(tmp_path):
    doc, tr = _too_much(tmp_path)
    trans = lambda t: {'units': {u: {'pl': v} for u, v in t.items()}}
    out = tmp_path / 'out'
    names, _ = R.render(doc, trans(tr), out, _fonts(), ink=(0, 0, 0), resolution='work', pdf='book.pdf')
    assert names == ['page_001_L.png', 'page_002_R.png', 'page_001_L_added1.png', 'page_001_R_added2.png']
    ink = [min(Image.open(out / n).convert('L').getdata()) for n in names[2:]]
    assert ink[0] < 100 and Image.open(out / names[2]).size == (600, 800)
    assert (out / 'book.pdf').read_bytes().count(b'/Type /Page ') == 4
    names, _ = R.render(doc, trans(dict(tr, u1=_pl(1500))), out, _fonts(), ink=(0, 0, 0), resolution='work')
    assert len(names) == 2 and not list(out.glob('*_added*'))
    assert added.names({'added': []}) == []


def _before_an_empty_page(tmp_path, chars):
    doc, tr = _too_much(tmp_path, 'LL', chars)
    empty = dict(doc['pages'][0], page=2, side='R', spread=1, blocks=[])
    doc['pages'][1].update(page=3, spread=2)
    doc['pages'].insert(1, empty)
    return doc, tr


@pytest.mark.parametrize('chars, want', [(2700, [('R', 1)]), (7000, [('R', 1), ('L', None), ('R', None)])])
def test_the_empty_right_page_takes_the_text_first(tmp_path, chars, want):
    doc, tr = _before_an_empty_page(tmp_path, chars)
    plan = _plan(doc, **tr)
    assert [(s['side'], s.get('instead')) for s in plan['added']] == want and added.instead(plan, 1) is plan['added'][0]
    assert _same(_words_of(plan, 'u1') + _sheet_words(plan, 'u1'), tr['u1'])
    assert len(added.bound_after(plan, 1)) == len(added.names(plan)) == len(want) - 1
    assert added.in_order(plan, 3) == [(0, 0)] + [(0, k + 1) for k in range(len(want))] + [(2, 0)]      # each page once, the empty one gone


def test_the_page_that_took_the_text_is_saved_in_the_place_of_the_empty_one(tmp_path):
    doc, tr = _before_an_empty_page(tmp_path, 2700)
    trans, out = {'units': {u: {'pl': t} for u, t in tr.items()}}, tmp_path / 'out'
    names, _ = R.render(doc, trans, out, _fonts(), ink=(0, 0, 0), resolution='work', pdf='book.pdf')
    assert names == ['page_001_L.png', 'page_002_R.png', 'page_003_L.png']
    assert Image.open(out / names[1]).convert('L').getextrema()[0] < 100 and (out / 'book.pdf').read_bytes().count(b'/Type /Page ') == 3
    names, _ = R.render(doc, trans, out, _fonts(), ink=(0, 0, 0), resolution='work', pages=[0])
    assert names == ['page_001_L.png', 'page_002_R.png']                    # the text that went on comes with its page


@pytest.mark.parametrize('x, after', [(40, True), (570, False)])
def test_an_added_page_has_a_plus_beside_its_number(x, after):
    number = Image.new('RGB', (30, 20), 'white')
    number.paste((90, 60, 30), (5, 4, 25, 16))
    canvas = Image.new('RGB', (600, 100), 'white')
    added._plus(canvas, number, (x, 50), _fonts())
    x1, y1, x2, y2 = ImageOps.invert(canvas.convert('L')).getbbox()
    assert (x1 > x + 25) if after else (x2 < x + 5)
    assert 54 <= y1 < y2 <= 66 and 4 <= x2 - x1 <= 10 and abs((y1 + y2) / 2 - 60) <= 1
    added._plus(canvas, Image.new('RGB', (30, 20), 'white'), (300, 50), _fonts())            # no number: no sign
    assert ImageOps.invert(canvas.convert('L')).getbbox() == (x1, y1, x2, y2)


# ------------------------------------------------------------------ what a page may change (setting ``fitting``)
def _full_pages(tmp_path, first=2560):
    num = lambda k: _piece(tmp_path, 'n%d' % k, (290, 710, 310, 722))
    doc = _doc(tmp_path, [[_para('a', 'u1', 28, 40, 560, 100), num(0)], [_para('b', 'u2', 28, 40, 560, 100), num(1)]])
    return doc, {'u1': _pl(first), 'u2': _pl(2000)}


@pytest.mark.parametrize('how, size, spacing', [('spacing', False, True), ('size', True, False), ('overflow', False, False)])
def test_a_full_page_changes_only_what_it_may(tmp_path, how, size, spacing):
    doc, tr = _full_pages(tmp_path)
    plan = _plan(doc, {'fitting': how}, **tr)
    body = plan['pages'][0]['body']
    assert (body['size_factor'] < 1, body['track_delta_em'] < 0) == (size, spacing)
    for u in tr:
        assert _same(_words_of(plan, u) + _sheet_words(plan, u), tr[u])


def _three(tmp_path, sides='LR'):
    """Text, a sub-heading low on the first page and more text; the second page begins with a heading of its own."""
    a, h, b = _para('a', 'u1', 18, 40, 560, 100), _head('h', 'uh', 'KREIS', 100 + 19 * PITCH), _para('b', 'u2', 6, 40, 560, 100 + 21 * PITCH)
    doc = _doc(tmp_path, [[a, h, b, _piece(tmp_path, 'n', (40, 730, 60, 742))],
                          [_head('g', 'ug', 'STADT', 100), _para('c', 'u3', 12, 40, 560, 140), _piece(tmp_path, 'm', (40, 730, 60, 742))]])
    for k, (p, s) in enumerate(zip(doc['pages'], sides)):
        p.update(side=s, spread=k if sides == 'PP' else k // 2)
    return doc, {'u1': _pl(2900), 'uh': 'POWIAT', 'u2': _pl(500), 'ug': 'MIASTO', 'u3': _pl(900)}


def test_overflowing_text_takes_a_heading_along_and_keeps_the_reading_order(tmp_path):
    doc, tr = _three(tmp_path)
    plan = _plan(doc, {'fitting': 'overflow'}, **tr)
    assert {ln['unit'] for ln in plan['pages'][0]['lines']} == {'u1'}
    order, lines = [], sorted(plan['pages'][1]['lines'], key=lambda ln: ln['baseline']) + [ln for s in plan['added'] for ln in s['lines']]
    for ln in lines:
        if not order or order[-1] != ln['unit']:
            order.append(ln['unit'])
    assert [u for u in order if u != 'u1'] == ['uh', 'u2', 'ug', 'u3']
    assert len({ln['size'] for p in plan['pages'] for ln in p['lines'] if ln['role'] == 'paragraph'}) == 1
    for u in tr:
        assert _same(_words_of(plan, u) + _sheet_words(plan, u), tr[u])
    assert not [c for c in plan['report']['checks'] if c['kind'] in ('drift', 'collision', 'overflow')]


def test_a_heading_goes_on_an_added_page_when_the_next_one_begins_a_chapter(tmp_path):
    doc, tr = _three(tmp_path, 'PP')
    plan = _plan(doc, {'fitting': 'overflow'}, **tr)
    assert {ln['unit'] for ln in plan['pages'][1]['lines']} == {'ug', 'u3'} and {'uh', 'u2'} <= {ln['unit'] for s in plan['added'] for ln in s['lines']}
    for u in tr:
        assert _same(_words_of(plan, u) + _sheet_words(plan, u), tr[u])


# ------------------------------------------------------------------ a heading above text that goes on from the page before
def _going_on(tmp_path, gap):
    head, y = _head('h', 'u2', 'Burg Tzschocha', 100), 130 + gap
    return _doc(tmp_path, [[_para('a', 'u1', 10, 40, 560, 100, last_short=False)],
                           [head, _para('b', 'u1', 8, 40, 560, y), _para('c', 'u3', 4, 40, 560, y + 8 * PITCH)]]), y


@pytest.mark.parametrize('gap', [20, 100])
@pytest.mark.parametrize('chars', [1000, 1300])
def test_a_heading_printed_above_the_rest_of_a_paragraph_stays_above_it(tmp_path, gap, chars):
    doc, y = _going_on(tmp_path, gap)
    plan = _plan(doc, u1=_pl(chars), u2='Zamek Czocha', u3=_pl(200))
    head, rest, after = (_tops(plan, 1, u) for u in ('u2', 'u1', 'u3'))
    assert rest and max(head) < min(rest) < min(after) and max(rest) < min(after)
    assert abs(min(rest) - y) < PITCH                              # and the text starts where it was printed


def test_a_heading_below_the_rest_of_a_paragraph_stays_below_it(tmp_path):
    doc = _doc(tmp_path, [[_para('a', 'u1', 10, 40, 560, 100, last_short=False)],
                          [_para('b', 'u1', 8, 40, 560, 100), _head('h', 'u2', 'Burg', 100 + 9 * PITCH), _para('c', 'u3', 6, 40, 560, 100 + 12 * PITCH)]])
    plan = _plan(doc, u1=_pl(1130), u2='Zamek', u3=_pl(300))
    assert max(_tops(plan, 1, 'u1')) < min(_tops(plan, 1, 'u2')) < min(_tops(plan, 1, 'u3'))
