"""Layout plan: line slots, page-synchronised flow, orphans/widows, drawing one page from the plan."""
import json

import numpy as np
import pytest
from PIL import Image

import flow
import layout as L
import render as R
from typeset import Fonts, typeset, text_of, line_words

DE = ('Den politischen und sozialen Verhältnissen ist es wohl zumeist zuzuschreiben, daß Oberschlesien nicht '
      'reich an monumentalen Werken des frühen Mittelalters ist. Leider ist nun auch das Wenige, was wir aus '
      'jener frühen Zeit besitzen, vielfach durch nachträgliche Um- und Erweiterungsbauten besonders in neuerer '
      'Zeit so entstellt, daß der ursprüngliche Zustand schwer festgestellt werden kann. ')
PL = ('Stosunkom politycznym i społecznym należy zapewne przypisać przede wszystkim to, że Górny Śląsk nie jest '
      'bogaty w monumentalne dzieła wczesnego średniowiecza. Niestety także to nieliczne, co z owych wczesnych '
      'czasów posiadamy, zostało w wielu wypadkach tak oszpecone późniejszymi przebudowami, że pierwotny stan '
      'trudno obecnie ustalić. ')
PITCH, GH = 22.0, 14.0
PAPER = (240, 230, 190)


def _fonts():
    return Fonts()


def _lines(n, x1, x2, top, last_short=True):
    """n original lines of German body text, justified between x1 and x2, the last one shorter."""
    words = (DE * 4).split()
    out, k = [], 0
    for i in range(n):
        t = ' '.join(words[k:k + 9]); k += 9
        right = x2 if (i < n - 1 or not last_short) else x1 + 0.5 * (x2 - x1)
        if i == n - 1 and last_short:
            t = ' '.join(t.split()[:4])
        out.append({'bbox': [x1, top + i * PITCH, right, top + i * PITCH + GH], 'text': t, 'glyph_height_px': GH})
    return out


def _para(bid, unit, n, x1, x2, top, **kw):
    lines = _lines(n, x1, x2, top, **kw)
    return {'block_id': bid, 'kind': 'text', 'role': 'paragraph', 'unit_id': unit, 'line_count': n,
            'bbox': [x1, top, x2, top + (n - 1) * PITCH + GH], 'lines': lines,
            'typography': {'glyph_height_px': GH, 'line_pitch_px': PITCH, 'alignment': 'justified',
                           'uppercase_ratio': 0.0, 'first_line_indent_px': 0.0}}


def _fig(bid, box, tmp_path):
    (tmp_path / 'figures').mkdir(exist_ok=True)
    x1, y1, x2, y2 = box
    Image.new('RGB', (x2 - x1, y2 - y1), (60, 60, 60)).save(tmp_path / 'figures' / (bid + '.png'))
    return {'block_id': bid, 'kind': 'figure', 'role': 'illustration', 'bbox': list(box), 'crop_bbox': list(box),
            'file': 'figures/%s.png' % bid}


def _doc(tmp_path, pages, cols=((40, 560),), size=(600, 800)):
    out = []
    for k, blocks in enumerate(pages, 1):
        name = 'page%d.png' % k
        Image.new('RGB', size, PAPER).save(tmp_path / name)
        out.append({'page': k, 'side': 'LR'[(k - 1) % 2], 'image': name, 'image_full': None, 'scale': 1.0,
                    'width': size[0], 'height': size[1], 'blocks': blocks,
                    'layout': {'paper_color_rgb': list(PAPER),
                               'columns': [{'left': a, 'right': b} for a, b in cols] if len(cols) == 1 else []}})
    return {'_dir': str(tmp_path), 'pages': out, 'units': []}


def _pl(chars):
    t = ''
    while len(t) < chars:
        t += PL
    return t[:chars].rsplit(' ', 1)[0] + '.'


def _words_of(plan, unit):
    return [w for pg in plan['pages'] for ln in pg['lines'] if ln['unit'] == unit for w, _ in ln['words']]


# ---------------------------------------------------------------- typeset helpers
def test_text_of_and_line_words_round_trip():
    f = _fonts().get('regular', 8 * 16)
    lines, _ = typeset(PL * 2, f, 8 * 400, 0.0, True)
    assert text_of(lines).split() == (PL * 2).split() or len(text_of(lines)) == len((PL * 2).strip())
    rest = text_of(lines[3:])
    assert rest.split()[0] in (PL * 2) and len(rest) < len(PL * 2)
    for ln in lines:
        words = line_words(ln)
        assert abs(sum(w for _, w in words) + ln['gap'] * (len(words) - 1) - (ln['width'] - (f.getlength('-') if ln['hyphen'] else 0))) < 1.0


@pytest.mark.parametrize('justify', [True, False])
@pytest.mark.parametrize('narrow', [0, 1, 3, 6])
def test_sharing_equal_line_widths_does_not_change_the_breaks(narrow, justify):
    """``same_from`` only saves work: lines beside a figure (narrow), then lines of one width."""
    f = _fonts().get('regular', 8 * 16)
    ws = [8 * (230 + 7 * k) for k in range(narrow)] + [8 * 400]
    wf = lambda ln: ws[min(ln, len(ws) - 1)]
    args = dict(widths=wf, uniform=False)
    every, relaxed = typeset(PL * 3, f, None, 8 * 12.0, justify, **args)
    shared, relaxed2 = typeset(PL * 3, f, None, 8 * 12.0, justify, same_from=len(ws) - 1, **args)
    assert shared == every and relaxed == relaxed2 and len(every) > narrow + 2


def test_a_second_layout_with_the_same_fonts_is_the_same(tmp_path):
    """Broken paragraphs are kept with the fonts from one layout to the next; a changed setting is not served from them."""
    blocks = [[_para('p1', 'u1', 20, 40, 560, 100), ], [_para('p2', 'u2', 20, 40, 560, 100)]]
    doc = _doc(tmp_path, blocks)
    trans = {'units': {'u1': {'pl': _pl(1300)}, 'u2': {'pl': '<h2>Tytuł</h2> ' + _pl(900)}}}
    dump = lambda fonts, st=None: json.dumps(L.make_plan(doc, trans, fonts, st), sort_keys=True, default=float)
    kept = _fonts()
    first = dump(kept)
    assert dump(kept) == first and kept.typeset_cache
    wide = dump(_fonts(), {'word_space': 1.3})
    assert wide != first and dump(kept, {'word_space': 1.3}) == wide and dump(kept) == first
    big, scales = _fonts(), [5, 4, 3, 2.4, 1.9, 1.3, 1.1, 1]
    big.set_heading_scale(scales); kept.set_heading_scale(scales)
    assert dump(kept) == dump(big) != first
    trans['units']['u1']['pl'] = _pl(1000)
    assert dump(kept) == dump(big) and dump(kept) != first


# ---------------------------------------------------------------- slots
def test_body_never_runs_over_a_figure_in_the_column(tmp_path):
    p1 = _para('p1', 'u1', 6, 40, 560, 100)
    fig = _fig('f1', (60, 240, 540, 460), tmp_path)
    p2 = _para('p2', 'u2', 8, 40, 560, 480)
    doc = _doc(tmp_path, [[p1, fig, p2]])
    trans = {'units': {'u1': {'pl': _pl(380)}, 'u2': {'pl': _pl(520)}}}
    plan = L.make_plan(doc, trans, _fonts())
    lines = plan['pages'][0]['lines']
    assert lines
    for ln in lines:                                    # no baseline inside the figure
        assert not (240 - 4 <= ln['baseline'] <= 460 + 14), ln
    # every line sits on the line grid of the original (the last one may stand below the printed foot)
    tops = {round(l['bbox'][1]) for b in (p1, p2) for l in b['lines']} | {round(p2['lines'][-1]['bbox'][1] + PITCH)}
    asc = plan['ratios']['regular']['asc']
    for ln in lines:
        assert min(abs(ln['baseline'] - asc * ln['size'] - t) for t in tops) < 1.5


def test_two_columns_fill_left_then_right(tmp_path):
    a = _para('a', 'u1', 10, 40, 290, 100)
    b = _para('b', 'u2', 10, 310, 560, 100)
    doc = _doc(tmp_path, [[a, b]], cols=((40, 290), (310, 560)))
    trans = {'units': {'u1': {'pl': _pl(330)}, 'u2': {'pl': _pl(330)}}}
    plan = L.make_plan(doc, trans, _fonts())
    lines = plan['pages'][0]['lines']
    left = [l for l in lines if l['x'] < 300]
    right = [l for l in lines if l['x'] >= 300]
    assert left and right
    assert all(l['x'] + l['width'] <= 290.5 for l in left)
    assert all(l['x'] + l['width'] <= 560.5 for l in right)
    assert lines[0]['unit'] == 'u1' and lines[0]['x'] < 300     # reading order: left column first


def test_text_wraps_beside_a_figure(tmp_path):
    p = _para('p', 'u1', 12, 40, 560, 100)
    for ln in p['lines'][2:8]:                          # lines 3..8 stop short of a picture on the right
        ln['bbox'][2] = 380
    fig = _fig('f', (400, 140, 560, 270), tmp_path)
    doc = _doc(tmp_path, [[p, fig]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(700)}}}, _fonts())
    for ln in plan['pages'][0]['lines']:
        top = ln['baseline'] - plan['ratios']['regular']['asc'] * ln['size']
        if 140 - 10 < top < 270:
            assert ln['x'] + ln['width'] <= 400 - 6 + 0.5


# ---------------------------------------------------------------- page sync
def test_short_translation_does_not_pull_the_next_page_back(tmp_path):
    p1 = _para('p1', 'u1', 20, 40, 560, 100)
    p2 = _para('p2', 'u2', 20, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [p2]])
    trans = {'units': {'u1': {'pl': _pl(600)}, 'u2': {'pl': _pl(1200)}}}  # u1 needs far fewer lines
    plan = L.make_plan(doc, trans, _fonts(), {'fitting': 'size'})
    assert {l['unit'] for l in plan['pages'][0]['lines']} == {'u1'}
    assert plan['pages'][1]['lines'][0]['unit'] == 'u2'
    rep = {u['unit']: u for u in plan['report']['units']}
    assert rep['u2']['starts_on_page'] == rep['u2']['original_page'] == 2
    assert any('empty body line' in w for w in plan['report']['warnings'])


def test_paragraph_crossing_a_page_keeps_every_word_once(tmp_path):
    p1a = _para('p1a', 'u1', 10, 40, 560, 100)
    p1b = _para('p1b', 'u2', 10, 40, 560, 100 + 11 * PITCH, last_short=False)
    p2a = _para('p2a', 'u2', 6, 40, 560, 100)
    p2b = _para('p2b', 'u3', 8, 40, 560, 100 + 7 * PITCH)
    doc = _doc(tmp_path, [[p1a, p1b], [p2a, p2b]])
    texts = {'u1': _pl(700), 'u2': _pl(1100), 'u3': _pl(560)}
    plan = L.make_plan(doc, {'units': {u: {'pl': t} for u, t in texts.items()}}, _fonts())
    for u, t in texts.items():
        got = ''.join(_words_of(plan, u))
        assert got.replace('-', '') == t.replace(' ', '').replace('-', ''), u
    pages_u2 = {pg['page'] for pg in plan['pages'] for l in pg['lines'] if l['unit'] == 'u2'}
    assert pages_u2 == {1, 2}
    assert plan['pages'][1]['lines'][0]['unit'] == 'u2'            # page 2 starts with the rest of u2


def test_long_translation_is_fitted_per_page_then_pushed(tmp_path):
    p1 = _para('p1', 'u1', 10, 40, 560, 100)
    p2 = _para('p2', 'u2', 10, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [p2]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(900)}, 'u2': {'pl': _pl(600)}}}, _fonts())
    sizes = [pg['body']['size_px'] for pg in plan['pages']]
    assert sizes[0] <= sizes[1]                         # page 1 had to shrink (or tighten) to keep u1 on it
    rep = {u['unit']: u for u in plan['report']['units']}
    assert rep['u2']['starts_on_page'] == 2
    # far too long: pushed, with a warning, and nothing lost
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(2600)}, 'u2': {'pl': _pl(600)}}}, _fonts(), {'added_pages': 'none'})
    assert any('later page' in w or 'overflow' in w for w in plan['report']['warnings'])
    assert ''.join(_words_of(plan, 'u2')).replace('-', '') == _pl(600).replace(' ', '').replace('-', '')


def test_no_orphan_at_the_foot_no_widow_at_the_head(tmp_path):
    p1a = _para('p1a', 'u1', 9, 40, 560, 100)
    p1b = _para('p1b', 'u2', 1, 40, 560, 100 + 10 * PITCH, last_short=False)
    p2a = _para('p2a', 'u2', 9, 40, 560, 100)
    doc = _doc(tmp_path, [[p1a, p1b], [p2a]])
    f = _fonts()
    flow_plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(560)}, 'u2': {'pl': _pl(700)}}}, f, {'fitting': 'size'})
    on1 = [l for l in flow_plan['pages'][0]['lines'] if l['unit'] == 'u2']
    on2 = [l for l in flow_plan['pages'][1]['lines'] if l['unit'] == 'u2']
    assert len(on1) != 1                                # never one first line alone at the foot
    assert len(on2) != 1 or not on1                     # never one last line alone at the head


def test_untranslated_body_paragraph_keeps_its_slots(tmp_path):
    p1 = _para('p1', 'u1', 5, 40, 560, 100)
    p2 = _para('p2', 'u2', 5, 40, 560, 100 + 6 * PITCH)
    p3 = _para('p3', 'u3', 5, 40, 560, 100 + 12 * PITCH)
    doc = _doc(tmp_path, [[p1, p2, p3]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(400)}, 'u3': {'pl': _pl(400)}}}, _fonts())
    assert plan['pages'][0]['keep'] == ['p2']
    y1, y2 = p2['bbox'][1], p2['bbox'][3]
    assert all(not (y1 - 2 <= l['baseline'] <= y2 + 6) for l in plan['pages'][0]['lines'])


def test_text_without_a_unit_outside_figures_keeps_pixels(tmp_path):
    p1 = _para('p1', 'u1', 5, 40, 560, 100)
    label = {'block_id': 'lab', 'kind': 'text', 'role': 'paragraph', 'bbox': [100, 400, 160, 414], 'line_count': 1,
             'lines': [{'bbox': [100, 400, 160, 414], 'text': 'A-B'}], 'typography': {'glyph_height_px': GH}}
    inside = dict(label, block_id='lab2', bbox=[300, 600, 340, 614])
    fig = _fig('f', (280, 560, 500, 700), tmp_path)
    doc = _doc(tmp_path, [[p1, label, inside, fig]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(400)}}}, _fonts())
    assert plan['pages'][0]['keep'] == ['lab']


# ---------------------------------------------------------------- drawing from the plan
def test_draw_one_page_from_a_saved_plan(tmp_path):
    p1 = _para('p1', 'u1', 20, 40, 560, 100)
    p2 = _para('p2', 'u2', 20, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [p2]])
    trans = {'units': {'u1': {'pl': _pl(1200)}, 'u2': {'pl': _pl(1200)}}}
    names, rep = R.render(doc, trans, tmp_path / 'out', _fonts())
    plan = json.loads((tmp_path / 'out' / 'layout.json').read_text(encoding='utf-8'))
    assert plan['schema'] == L.SCHEMA
    img, _ = R.draw_page(doc, plan, 1)                 # fonts from the plan
    ref = np.asarray(Image.open(tmp_path / 'out' / names[1]).convert('RGB'))
    assert np.array_equal(np.asarray(img), ref)
    only, _ = R.render(doc, trans, tmp_path / 'one', _fonts(), pages=R.parse_pages('2', doc))
    assert only == [names[1]]
    assert np.array_equal(np.asarray(Image.open(tmp_path / 'one' / only[0]).convert('RGB')), ref)


def test_parse_pages():
    doc = {'pages': [{'page': n} for n in (50, 51, 52, 53)]}
    assert R.parse_pages(None, doc) == [0, 1, 2, 3]
    assert R.parse_pages('51,53', doc) == [1, 3]
    assert R.parse_pages('50-52', doc) == [0, 1, 2]


# ---------------------------------------------------------------- checks
def _line(block, x, baseline, width, size=16.0, words=3, stretch=1.0, **kw):
    d = {'unit': 'u_' + block, 'block': block, 'role': 'paragraph', 'style': 'regular', 'size': size, 'track': 0.0,
         'x': x, 'baseline': baseline, 'width': width, 'gap': 4.0, 'hyphen': False, 'stretch': stretch,
         'words': [['w', width / words]] * words}
    d.update(kw)
    return d


def _check_doc(tmp_path, lines, keep=()):
    fig = _fig('f', (60, 300, 540, 500), tmp_path)
    doc = _doc(tmp_path, [[fig, {'block_id': 'k', 'kind': 'text', 'role': 'caption', 'bbox': [60, 520, 300, 534]}]])
    plan = {'ratios': {'regular': _fonts().ratios('regular')}, 'report': {'units': []},
            'pages': [{'page': 1, 'lines': lines, 'keep': list(keep), 'body': None}]}
    return L.check_plan(doc, plan)


def test_checks_find_collisions_overflow_and_loose_lines(tmp_path):
    checks, summary = _check_doc(tmp_path, [
        _line('a', 40, 120, 500),                                  # clean
        _line('b', 40, 320, 500),                                  # over the figure
        _line('c', 40, 528, 200),                                  # over kept text
        _line('d', 40, 600, 300), _line('e', 200, 603, 300),       # two blocks on top of each other
        _line('g', 40, 700, 500, stretch=2.3),                     # loose
        _line('h', 40, 760, 500, overflow=True),                   # outside its frame
    ], keep=['k'])
    kinds = {(c['kind'], c['block'], c['with']) for c in checks}
    assert ('collision', 'b', 'f') in kinds and ('collision', 'c', 'k') in kinds
    assert any(c['kind'] == 'collision' and {c['block'], c['with']} == {'d', 'e'} for c in checks)
    assert ('loose', 'g', None) in kinds and ('overflow', 'h', None) in kinds
    assert not any(c['block'] == 'a' for c in checks)
    assert summary['1']['collision'] == 3


def test_a_real_plan_around_a_figure_has_no_collisions(tmp_path):
    p1 = _para('p1', 'u1', 6, 40, 560, 100)
    fig = _fig('f1', (60, 240, 540, 460), tmp_path)
    p2 = _para('p2', 'u2', 8, 40, 560, 480)
    doc = _doc(tmp_path, [[p1, fig, p2]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(380)}, 'u2': {'pl': _pl(520)}}}, _fonts())
    assert not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


def test_drift_is_reported(tmp_path):
    p1 = _para('p1', 'u1', 10, 40, 560, 100)
    p2 = _para('p2', 'u2', 10, 40, 560, 100)
    p3 = _para('p3', 'u3', 10, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [p2], [p3]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(1500)}, 'u2': {'pl': _pl(300)}, 'u3': {'pl': _pl(300)}}}, _fonts())
    drift = [c for c in plan['report']['checks'] if c['kind'] == 'drift']
    assert drift and drift[0]['unit'] == 'u2'


# ---------------------------------------------------------------- emphasis inside a paragraph, PDF
STYLED = ('Portal kościoła w <sp>Byczynie</sp> jest jednym z najstarszych, a jego <i>tympanon</i> i <i>archiwolta</i> '
          'pochodzą z <b>XIII</b> wieku; zachowały się też <i>Steinmetzzeichen</i>u oraz <sp>bardzo charakterystyczne</sp> '
          'detale portalu bocznego, które opisał już Lutsch w swoim spisie zabytków.')


def test_styled_runs_round_trip_and_carry_their_style():
    f = _fonts(); size = 18
    font = f.get('regular', size * 8)
    lines, _ = typeset(STYLED, font, 8 * 400, 0.0, True, fonts_for=lambda st: f.get(st, size * 8))
    assert text_of(lines) == STYLED
    rest = text_of(lines[2:])
    assert rest.count('<sp>') == rest.count('</sp>') and rest.count('<i>') == rest.count('</i>')
    entries = [e for ln in lines for e in line_words(ln)]
    by_text = {e[0]: (e[2] if len(e) > 2 else {}) for e in entries}
    assert by_text['tympanon'] == {'style': 'italic'} and by_text['XIII'] == {'style': 'bold'}
    assert by_text['Byczynie']['track'] > 0.1 * size * 8                       # letter-spaced
    assert by_text['Steinmetzzeichen'] == {'style': 'italic', 'join': True} and 'u' in by_text   # style change inside a word
    for ln in lines[:-1]:                                                      # still justified
        assert abs(ln['width'] - 8 * 400) < 1.0
    plain, _ = typeset(STYLED, font, 8 * 400, 0.0, True)                       # without fonts_for: tags dropped
    assert '<' not in ''.join(e[0] for ln in plain for e in line_words(ln))


def test_styled_text_through_the_plan_and_drawing(tmp_path):
    p1 = _para('p1', 'u1', 6, 40, 560, 100)
    doc = _doc(tmp_path, [[p1]])
    trans = {'units': {'u1': {'pl': STYLED}}}
    names, _ = R.render(doc, trans, tmp_path / 'out', _fonts())
    plan = json.loads((tmp_path / 'out' / 'layout.json').read_text(encoding='utf-8'))
    metas = [w[2] for ln in plan['pages'][0]['lines'] for w in ln['words'] if len(w) > 2]
    assert any(m.get('style') == 'italic' for m in metas) and any('track' in m for m in metas)
    assert not any('<' in w[0] for ln in plan['pages'][0]['lines'] for w in ln['words'])
    img, _ = R.draw_page(doc, plan, 0)
    assert np.array_equal(np.asarray(img), np.asarray(Image.open(tmp_path / 'out' / names[0]).convert('RGB')))


def test_heading_uppercase_keeps_tags(tmp_path):
    from typeset import upper_keep_tags
    assert upper_keep_tags('portal w <i>byczynie</i>') == 'PORTAL W <i>BYCZYNIE</i>'


def test_pdf_has_one_page_per_drawn_page_at_the_physical_size(tmp_path):
    doc = _doc(tmp_path, [[_para('p1', 'u1', 6, 40, 560, 100)], [_para('p2', 'u2', 6, 40, 560, 100)]])
    trans = {'units': {'u1': {'pl': _pl(380)}, 'u2': {'pl': _pl(380)}}}
    _, rep = R.render(doc, trans, tmp_path / 'out', _fonts(), pdf='book.pdf')
    data = (tmp_path / 'out' / 'book.pdf').read_bytes()
    assert data.startswith(b'%PDF-1.4') and data.rstrip().endswith(b'%%EOF') and rep['pdf'] == 'book.pdf'
    assert data.count(b'/Type /Page ') == 2
    assert b'/MediaBox [0 0 360.000 480.000]' in data                    # 600 x 800 px at 120 DPI
    try:
        import pypdf
    except ImportError:
        return
    r = pypdf.PdfReader(str(tmp_path / 'out' / 'book.pdf'))
    assert len(r.pages) == 2 and float(r.pages[0].mediabox.width) == 360.0
    R.render(doc, trans, tmp_path / 'o2', _fonts(), pages=[1], pdf='p.pdf', pdf_dpi=300)
    assert len(pypdf.PdfReader(str(tmp_path / 'o2' / 'p.pdf')).pages) == 1


# ---------------------------------------------------------------- robustness (found on the first real book, 2026-11-18)
def _noise(bid, unit, box, text='|'):
    return {'block_id': bid, 'kind': 'text', 'role': 'paragraph', 'unit_id': unit, 'line_count': 1, 'bbox': list(box),
            'text': text, 'lines': [{'bbox': list(box), 'text': text}],
            'typography': {'glyph_height_px': GH, 'line_pitch_px': None, 'alignment': 'left'}}


def test_scan_noise_is_not_typeset_and_does_not_steal_a_paragraph(tmp_path):
    p1 = _para('p1', 'u1', 8, 40, 560, 100)
    edge = _noise('n1', 'u2', (585, 300, 588, 360))                    # '|' at the page edge, outside the column
    num = _noise('n2', 'u3', (300, 700, 318, 714), '62')               # a page number read as a paragraph
    junk_head = _noise('n3', 'u4', (586, 500, 589, 540), '| x |')     # noise that stage 4 joined to the next page's paragraph
    p2 = _para('p2', 'u4', 8, 40, 560, 100)
    doc = _doc(tmp_path, [[p1, edge, num, junk_head], [p2]])
    trans = {'units': {'u1': {'pl': _pl(500)}, 'u2': {'pl': '|'}, 'u3': {'pl': '62'}, 'u4': {'pl': _pl(500)}}}
    plan = L.make_plan(doc, trans, _fonts())
    pg = plan['pages'][0]
    assert set(pg['dropped']) == {'n1', 'n3'} and 'n2' in pg['keep']
    assert {l['unit'] for l in pg['lines']} == {'u1'}
    assert all(l['x'] + l['width'] <= 560.5 for p in plan['pages'] for l in p['lines'])
    assert {u['unit']: u for u in plan['report']['units']}['u4']['original_page'] == 2   # starts where its real text is


def test_stray_marks_read_as_lines_get_no_slot_and_keep_the_pitch(tmp_path):
    a = _para('a', 'u1', 4, 40, 560, 100)
    b = _para('b', 'u2', 4, 40, 560, 100 + 4 * PITCH + 2)
    b['lines'].insert(1, {'bbox': [556, 100 + 4 * PITCH + 12, 559, 100 + 4 * PITCH + 20], 'text': '5'})   # a margin mark
    b['line_count'] = 5
    b['typography']['line_pitch_px'] = 11.0                             # what such a mark does to the measured pitch
    doc = _doc(tmp_path, [[a, b]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(330)}, 'u2': {'pl': _pl(330)}}}, _fonts())
    assert plan['pages'][0]['body']['slots'] == 8
    base = sorted(l['baseline'] for l in plan['pages'][0]['lines'])
    gaps = np.diff(base)
    assert gaps.min() > 0.85 * PITCH and gaps.max() < 1.25 * PITCH


def test_even_line_grid_across_paragraph_blocks(tmp_path):
    a = _para('a', 'u1', 5, 40, 560, 100)
    b = _para('b', 'u2', 5, 40, 560, 100 + 5 * PITCH + 4)               # the original has 4 px more between blocks
    doc = _doc(tmp_path, [[a, b]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(420)}, 'u2': {'pl': _pl(260)}}}, _fonts())
    base = sorted(l['baseline'] for l in plan['pages'][0]['lines'])
    gaps = np.diff(base)
    assert gaps.max() - gaps.min() < 1.0                                # one grid: no bump inside the new paragraphs


def test_a_long_body_size_caption_is_set_as_body_text(tmp_path):
    fig = _fig('f', (100, 40, 500, 200), tmp_path)
    cap = _para('c', 'u1', 12, 40, 560, 240)
    cap['role'] = 'caption'
    cap['typography'].update(relative_size=1.0, alignment='left')
    doc = _doc(tmp_path, [[fig, cap]], cols=())
    doc['pages'][0]['layout']['columns'] = []
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(800)}}}, _fonts())
    assert plan['report']['reclassified'] == ['c']
    lines = plan['pages'][0]['lines']
    assert lines[0]['role'] == 'paragraph' and all(abs(l['width'] - 520) < 1.0 for l in lines[:-1])   # justified


# ---------------------------------------------------------------- captions (2026-11-18)
def _cap(bid, unit, box, text='40 BOSDORF OS PORTALSOCKEL', gh=8.0, fig=None):
    x1, y1, x2, y2 = box
    return {'block_id': bid, 'kind': 'text', 'role': 'caption', 'unit_id': unit, 'line_count': 1, 'bbox': list(box),
            'text': text, 'figure_ids': [fig] if fig else [], 'lines': [{'bbox': list(box), 'text': text, 'glyph_height_px': gh}],
            'typography': {'glyph_height_px': gh, 'line_pitch_px': None, 'alignment': 'left', 'uppercase_ratio': 1.0}}


def test_caption_geometry_follows_its_figure():
    page = {'layout': {'columns': [{'left': 40, 'right': 560}]}, 'blocks': []}
    fig = {'block_id': 'f', 'kind': 'figure', 'bbox': [300, 100, 560, 400]}
    beside = _cap('c', 'u1', (60, 388, 290, 398), fig='f')
    under = _cap('d', 'u2', (380, 410, 480, 418), fig='f')
    page['blocks'] = [fig, beside]
    anchor, lo, hi, extra, grow, _, _ = L.caption_geometry(page, beside)
    assert anchor == 'right' and grow == 'up' and hi < 300 and lo == 40            # flush to the picture, room above
    page['blocks'] = [fig, under]
    anchor, lo, hi, extra, grow, _, _ = L.caption_geometry(page, under)
    assert anchor == 'center' and (lo, hi) == (300, 560) and grow == 'down' and extra >= 1
    assert L.caption_geometry(page, under, tight=False)[1:3] == (40, 560)


def test_captions_share_one_size_and_are_not_hyphenated(tmp_path):
    figs = [_fig('f%d' % k, (40 + 180 * k, 100, 200 + 180 * k, 300), tmp_path) for k in range(3)]
    caps = [_cap('c%d' % k, 'u%d' % k, (40 + 180 * k, 310, 190 + 180 * k, 318), gh=8.0 + k, fig='f%d' % k) for k in range(3)]
    doc = _doc(tmp_path, [figs + caps])
    trans = {'units': {'u0': {'pl': '40 PAKOSŁAWICE COKÓŁ'}, 'u1': {'pl': '41 BARTULTOVICE COKÓŁ PORTALU'},
                       'u2': {'pl': '57 KORFANTÓW IMPOST PORTALU ZACHODNIEGO KATOLICKIEGO KOŚCIOŁA'}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    sizes = {ln['size'] for ln in plan['pages'][0]['lines']}
    assert len(sizes) == 1                                                       # one size for the page's captions
    words = [w for ln in plan['pages'][0]['lines'] for w, _ in ln['words']]
    assert not any(w.endswith('-') for w in words)                               # captions are never hyphenated


def test_typeset_without_hyphenation_keeps_words_whole():
    from typeset import _merge_soft
    f = _fonts().get('regular', 40)
    lines, _ = typeset('KATOLICKIEGO KOŚCIOŁA PARAFIALNEGO', f, f.getlength('KATOLICKIEGO KOŚC') + 2, 0.0, False,
                       hyphenate=False)
    assert [text_of([l]) for l in lines] == ['KATOLICKIEGO', 'KOŚCIOŁA', 'PARAFIALNEGO']
    assert _merge_soft([{'t': 'ko', 'w': 1, 'brk': 'soft'}, {'t': 'ściół', 'w': 2, 'brk': 'space'}]) == \
        [{'t': 'kościół', 'w': 3, 'brk': 'space'}]


def test_an_emptied_caption_is_neither_drawn_nor_kept(tmp_path):
    fig = _fig('f0', (40, 100, 400, 300), tmp_path)
    a = _cap('a', 'u1', (40, 310, 120, 318), fig='f0')
    b = _cap('b', 'u2', (160, 310, 300, 318), fig='f0')
    doc = _doc(tmp_path, [[fig, a, b]])
    trans = {'units': {'u1': {'pl': '43 RUDY, PORTAL ZACHODNI', 'source': '43 RAUDEN OS, WESTPORTAL'},
                       'u2': {'pl': '', 'source': ''}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    assert {ln['unit'] for ln in plan['pages'][0]['lines']} == {'u1'}
    assert 'b' not in plan['pages'][0]['keep'] and plan['report']['emptied'] == ['u2']


def test_a_caption_taking_extra_lines_closes_its_leading_and_stays_clear_of_the_text_below(tmp_path):
    f0, f1 = _fig('f0', (40, 100, 120, 300), tmp_path), _fig('f1', (130, 100, 560, 300), tmp_path)
    c0 = _cap('c0', 'u0', (40, 310, 120, 318), '59 POLITZ', fig='f0')
    c1 = _cap('c1', 'u1', (130, 310, 560, 318), '58 BOSDORF PORTALKÄMPFER', fig='f1')
    c0['typography']['line_pitch_px'] = c1['typography']['line_pitch_px'] = 14.0
    body = _para('p', 'u2', 3, 40, 560, 362)
    doc = _doc(tmp_path, [[f0, f1, c0, c1, body]])
    trans = {'units': {'u0': {'pl': '59 POLICE. PIERŚCIEŃ TRZONU KOLUMNY'}, 'u1': {'pl': '58 PAKOSŁAWICE, IMPOST PORTALU'},
                       'u2': {'pl': _pl(300)}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    mine = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'u0']
    assert len(mine) >= 2 and not any(ln.get('overflow') for ln in mine)
    assert max(ln['baseline'] for ln in mine) < 362 - 4                        # clear of the paragraph below
    gaps = {round(b['baseline'] - a['baseline'], 1) for a, b in zip(mine, mine[1:])}
    assert len(gaps) == 1 and gaps.pop() <= 14.0                               # one even leading, not wider than the original


def test_centered_page_position_puts_every_page_on_one_size_centred_and_level(tmp_path):
    # a left page with a wide outer margin and a right page with a narrow one, of slightly different sizes
    p1 = [_para('a', 'u1', 6, 230, 810, 150)]
    p2 = [_para('b', 'u2', 6, 60, 640, 165)]
    doc = _doc(tmp_path, [p1, p2], cols=((0, 0), (0, 0)), size=(900, 1300))
    doc['pages'][0]['layout']['columns'] = [{'left': 230, 'right': 810}]
    doc['pages'][1]['layout']['columns'] = [{'left': 60, 'right': 640}]
    doc['pages'][1]['width'] = 880
    assert R.page_frame(doc, 0, 'original') == (0.0, 0.0, 900.0, 1300.0)
    f0, f1 = R.page_frame(doc, 0, 'centered'), R.page_frame(doc, 1, 'centered')
    assert f0[2:] == f1[2:] == (890.0, 1300.0)                                 # one size: the medians
    assert 230 + f0[0] == pytest.approx(60 + f1[0]) == pytest.approx((890 - 580) / 2)   # column centred on both
    assert 150 + f0[1] == pytest.approx(165 + f1[1])                           # tops level
    trans = {'units': {'u1': {'pl': _pl(400)}, 'u2': {'pl': _pl(400)}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    img, _ = R.draw_page(doc, plan, 1, _fonts(), resolution='work', position='centered')
    assert img.size == (890, 1300)
    ink = np.where((np.asarray(img.convert('L')) < 150).any(axis=0))[0]
    assert abs((ink.min() + ink.max()) / 2 - 445) < 12                          # the text sits in the middle


def test_a_page_number_beside_pictures_is_not_what_the_page_is_centred_by(tmp_path):
    text = [_para('a', 'u1', 6, 150, 750, 150)]
    fig = _fig('f', (300, 150, 860, 900), tmp_path)
    number = _para('n', 'u2', 1, 300, 322, 1100)                               # "32", read as a paragraph
    doc = _doc(tmp_path, [text, [fig, number], text], cols=((0, 0), (0, 0)), size=(900, 1300))
    for page, (a, b) in zip(doc['pages'], ((150, 750), (300, 322), (150, 750))):
        page['layout']['columns'] = [{'left': a, 'right': b}]
    dx, _, W, _ = R.page_frame(doc, 1, 'centered')
    assert 300 + dx == pytest.approx(W - 860 - dx)                             # the picture in the middle


def test_nothing_drawn_is_moved_over_the_edge_of_a_centred_page(tmp_path):
    text = _para('a', 'u1', 6, 40, 500, 150)
    fig = _fig('f', (520, 150, 880, 400), tmp_path)                            # beside a column that is wide enough
    doc = _doc(tmp_path, [[text, fig]], cols=((40, 500),), size=(900, 1300))
    trans = {'units': {'u1': {'pl': _pl(300)}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    assert 880 + R.page_frame(doc, 0, 'centered')[0] > 900                     # by the column alone
    dx, _, W, _ = R.page_frame(doc, 0, 'centered', plan)
    assert 880 + dx <= W and 40 + dx >= 0
    assert R._onto(10.0, 0, 1000, 900) == -50.0                                # wider than the page: the same on both sides


def test_a_caption_keeps_a_gap_to_its_picture_but_not_at_the_cost_of_the_text(tmp_path):
    fig = _fig('f0', (40, 100, 400, 300), tmp_path)
    cap = _cap('c0', 'u1', (40, 301, 400, 309), '49 ZIEGENHALS OS, HAUPTPORTAL', fig='f0')    # printed 1 px under it
    body = _para('p', 'u2', 3, 40, 400, 360)
    doc = _doc(tmp_path, [[fig, cap, body]])
    trans = {'units': {'u1': {'pl': '49 GŁUCHOŁAZY, PORTAL GŁÓWNY'}, 'u2': {'pl': _pl(200)}}}
    plan = L.make_plan(doc, trans, _fonts(), {})
    ln = [x for x in plan['pages'][0]['lines'] if x['unit'] == 'u1'][0]
    cap_top = ln['baseline'] - 0.7 * ln['size']                               # about the capital height
    assert cap_top >= 300 + 0.5 * ln['size'] - 2                               # paper between picture and caption
    # with the paragraph right under it there is no room: the caption stays where it was, clear of the text
    tight = _para('p', 'u2', 3, 40, 400, 312)
    doc2 = _doc(tmp_path, [[fig, _cap('c0', 'u1', (40, 301, 400, 309), '49 ZIEGENHALS OS', fig='f0'), tight]])
    ln2 = [x for x in L.make_plan(doc2, trans, _fonts(), {})['pages'][0]['lines'] if x['unit'] == 'u1'][0]
    assert ln2['baseline'] <= ln['baseline']


# ---------------------------------------------------------------- caption over text (2026-11-20)
def test_a_growing_caption_keeps_most_of_the_printed_gap_to_the_text():
    page = {'layout': {'columns': [{'left': 40, 'right': 560}]}, 'blocks': []}
    fig = {'block_id': 'f', 'kind': 'figure', 'bbox': [300, 100, 560, 400]}
    cap = _cap('c', 'u1', (380, 410, 480, 418), fig='f')
    para = _para('p', 'u2', 3, 40, 560, 448)                         # 30 px of paper between caption and text
    page['blocks'] = [fig, cap, para]
    *_, free, info = L.caption_geometry(page, cap)
    assert info['below'] is para and info['keep'] == pytest.approx(18.0) and free == pytest.approx(12.0)
    page['blocks'] = [fig, cap]                                       # nothing below: room as before
    *_, free, info = L.caption_geometry(page, cap)
    assert info['below'] is None and free > 12.0


def test_a_caption_that_cannot_fit_moves_the_text_down_instead_of_touching_it(tmp_path):
    """Page 52: a caption in a narrow column at the page edge needs four lines (its words are each almost a full
    line wide, captions are not hyphenated); it ran down to a few px above the paragraph.  Now the paragraph starts
    lower and the caption keeps its gap and its size."""
    fig = _fig('f', (480, 100, 540, 200), tmp_path)
    cap = _cap('c', 'u1', (480, 210, 556, 225), text='59 POLITZ SCHAFTRING', fig='f')
    cap['line_count'] = 2
    cap['lines'] = [{'bbox': [480, 210, 540, 218], 'text': '59 POLITZ', 'glyph_height_px': 8.0},
                    {'bbox': [480, 225, 556, 233], 'text': 'SCHAFTRING', 'glyph_height_px': 8.0}]
    cap['bbox'] = [480, 210, 556, 233]
    cap['typography']['line_pitch_px'] = 15.0
    para = _para('p', 'u2', 12, 40, 560, 263)                         # 30 px below the caption
    doc = _doc(tmp_path, [[fig, cap, para]])
    tr = {'units': {'u1': {'pl': '59 POLICE. PIERŚCIEŃ TRZONU KOLUMNY'}, 'u2': {'pl': _pl(500)}}}
    plan = L.make_plan(doc, tr, _fonts())
    assert not [w for w in plan['report']['warnings'] if 'u1' in w]
    lines = plan['pages'][0]['lines']
    capl = [l for l in lines if l['unit'] == 'u1']
    body = [l for l in lines if l['unit'] == 'u2']
    r = plan['ratios']['regular']
    cap_bottom = max(l['baseline'] for l in capl) + r['desc'] * capl[0]['size']
    body_top = min(l['baseline'] for l in body) - r['asc'] * body[0]['size']
    assert len(capl) >= 3 and body_top - cap_bottom >= 0.6 * 30 - 1


# ---------------------------------------------------------------- Winterführer render bugs (0.53)
def test_even_grid_never_gives_two_slots_one_line():
    # a block whose lines are 22 px apart on a page whose pitch is 24: counting line numbers from the first top
    # gave two slots the same number, two lines were printed on top of each other (Winterführer page 4)
    slots = [{'block': 'b', 'col': 0, 'top': 136.0 + 22.0 * k, 'pitch': 22.0, 'x1': 0, 'x2': 100} for k in range(18)]
    out = L._even_grid(slots, 24.0)
    tops = [s['top'] for s in out]
    assert len(tops) == 18 and all(b - a > 15 for a, b in zip(tops, tops[1:]))


def test_a_line_missing_inside_a_block_gets_its_slot(tmp_path):
    p = _para('p1', 'u1', 12, 40, 560, 100)
    del p['lines'][5]                                   # two text lines read as one: the block has a hole
    doc = _doc(tmp_path, [[p]])
    plan = L.make_plan(doc, {'units': {'u1': {'pl': _pl(1400)}}}, _fonts())
    tops = sorted(l['baseline'] for l in plan['pages'][0]['lines'] if not l.get('overflow'))
    assert len(tops) >= 12 and max(b - a for a, b in zip(tops, tops[1:])) < 1.5 * PITCH


def test_text_ends_on_a_page_marked_as_section_end(tmp_path):
    # contents (page 1), a blank page, then the first text page (Winterführer: page V -> page 1).  Without the mark the
    # text runs on over the gap, as it must across a plate in the middle of a chapter; with it, it ends on page 1
    p1 = _para('p1', 'u1', 10, 40, 560, 100)
    p3 = _para('p3', 'u3', 10, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [], [p3]])
    trans = {'units': {'u1': {'pl': _pl(2400)}, 'u3': {'pl': _pl(600)}}}
    plan = L.make_plan(doc, trans, _fonts())
    assert 'u1' in {l['unit'] for l in plan['pages'][2]['lines']}              # runs on over the gap (unchanged)
    assert not any('end of the section' in w for w in plan['report']['warnings'])
    plan = L.make_plan(doc, trans, _fonts(), {'pages': {0: {'section_end': True}}, 'added_pages': 'none'})
    assert {l['unit'] for l in plan['pages'][2]['lines']} == {'u3'}
    assert any('end of the section' in w for w in plan['report']['warnings'])
    assert any(l.get('overflow') for l in plan['pages'][0]['lines'])
    assert ''.join(_words_of(plan, 'u1')).replace('-', '') == _pl(2400).replace(' ', '').replace('-', '')
    assert plan['pages'][0]['body']['size_factor'] <= 1.0                      # the mark alone does not fix the fit


def test_section_end_override_is_checked():
    import render_overrides as RO
    RO.check_page({'section_end': True})
    with pytest.raises(ValueError):
        RO.check_page({'section_end': 'yes'})


# ---------------------------------------------------------------- forced line breaks (newlines typed by hand)
def test_a_newline_forces_a_line_break_and_survives_text_of():
    f = _fonts().get('regular', 8 * 16)
    t = '— 3 —\nA. Uwagi ogólne. ' + PL.strip() + '\nKoniec'
    lines, _ = typeset(t, f, 8 * 300, 0.0, True)
    assert [w[0] for w in line_words(lines[0])] == ['—', '3', '—'] and lines[0]['forced']
    assert lines[0]['gap'] == lines[0]['space']                     # not stretched like a justified line
    assert [w[0] for w in line_words(lines[-1])] == ['Koniec']
    assert lines[-2]['forced'] and lines[-2]['gap'] == lines[-2]['space']
    assert text_of(lines) == t.strip() and text_of(lines[1:]).endswith('.\nKoniec')
    ff = lambda st: _fonts().get(st, 8 * 16)
    lines, _ = typeset('<b>— 3 —</b>\nA. <i>Uwagi</i> ogólne.', f, 8 * 300, 0.0, True, fonts_for=ff)
    assert len(lines) == 2 and text_of(lines) == '<b>— 3 —</b>\nA. <i>Uwagi</i> ogólne.'
    lines, _ = typeset('a\n\n  b', f, 8 * 300, 0.0, True)         # empty lines count in a human's text only (keep_blank_lines)
    assert [[w[0] for w in line_words(ln)] for ln in lines] == [['a'], ['b']]


def test_newlines_break_lines_only_in_a_text_corrected_by_hand(tmp_path):
    h = _para('h', 'uh', 1, 100, 500, 40)
    h['role'] = 'heading'
    h['bbox'] = [100, 30, 500, 110]
    doc = _doc(tmp_path, [[h, _para('p', 'u1', 6, 40, 560, 140)]])
    text = '— 3 —\nA. Uwagi ogólne.'
    for edited, n in ((True, 2), (False, 1)):
        trans = {'units': {'uh': {'pl': text, 'edited': edited}, 'u1': {'pl': _pl(380)}}}
        plan = L.make_plan(doc, trans, _fonts())
        hl = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'uh']
        assert len(hl) == n, (edited, [[w[0] for w in ln['words']] for ln in hl])
    # a paragraph carried to the next page keeps its forced break
    p1, p2 = _para('p1', 'u1', 4, 40, 560, 100), _para('p2', 'u2', 4, 40, 560, 100)
    doc = _doc(tmp_path, [[p1], [p2]])
    pl = _pl(400) + '\nOstatnia linia.'
    plan = L.make_plan(doc, {'units': {'u1': {'pl': pl, 'edited': True}, 'u2': {'pl': _pl(200)}}}, _fonts())
    lines = [ln for pg in plan['pages'] for ln in pg['lines'] if ln['unit'] == 'u1']
    assert [w[0] for w in lines[-1]['words']] == ['Ostatnia', 'linia.']


def test_several_spaces_count_only_in_a_text_corrected_by_hand(tmp_path):
    h = _para('h', 'uh', 1, 100, 500, 40)
    h['role'] = 'heading'
    doc = _doc(tmp_path, [[h, _para('p', 'u1', 6, 40, 560, 140)]])
    width = {}
    for text in ('A. Uwagi', '  A.    Uwagi'):
        for edited in (True, False):
            plan = L.make_plan(doc, {'units': {'uh': {'pl': text, 'edited': edited}, 'u1': {'pl': _pl(380)}}}, _fonts())
            ln, = [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'uh']
            width[text, edited] = ln['width'] / ln['size']
    assert width['  A.    Uwagi', False] == pytest.approx(width['A. Uwagi', False], abs=0.02)
    assert width['  A.    Uwagi', True] > width['A. Uwagi', True] + 0.8


def _heading_page(tmp_path, text, role='heading', edited=True):
    h = _para('h', 'uh', 1, 100, 500, 40)
    h['role'] = role
    doc = _doc(tmp_path, [[h, _para('p', 'u1', 14, 40, 560, 80 if role == 'heading' else 62)]])
    plan = L.make_plan(doc, {'units': {'uh': {'pl': text, 'edited': edited}, 'u1': {'pl': _pl(300)}}}, _fonts())
    lines = plan['pages'][0]['lines']
    return [ln for ln in lines if ln['unit'] == 'uh'], [ln for ln in lines if ln['unit'] == 'u1'], plan


@pytest.mark.parametrize('role', ['heading', 'paragraph'])
@pytest.mark.parametrize('tag', ['%s', '<b>%s</b>'])
def test_empty_lines_typed_by_hand_show_on_the_page(tmp_path, role, tag):
    one, body, _ = _heading_page(tmp_path, tag % 'Uwagi ogólne', role)
    step = 22
    for text, first, last, below in ((tag % '\nUwagi ogólne', 1, 1, 1), ('\n' + tag % 'Uwagi ogólne', 1, 1, 1),
                                     (tag % 'Uwagi ogólne' + '\n', 0, 0, 1), (tag % 'Uwagi\n\nogólne', 0, 2, 2)):
        got, under, plan = _heading_page(tmp_path, text, role)
        assert [w[0] for ln in got for w in ln['words']] == ['Uwagi', 'ogólne'], text
        assert got[0]['size'] == pytest.approx(one[0]['size'], abs=0.01), text          # not made smaller
        assert not any(ln.get('overflow') for ln in got)
        d = [got[0]['baseline'] - one[0]['baseline'], got[-1]['baseline'] - one[0]['baseline'], under[0]['baseline'] - body[0]['baseline']]
        assert d[0] == pytest.approx(first * step, abs=0.6 * step) and (d[0] > 5) == (first > 0), (text, d)
        assert d[1] == pytest.approx(last * step, abs=0.7 * step), (text, d)
        assert under[0]['baseline'] - got[-1]['baseline'] > 0.8 * step, (text, d)
        assert d[2] >= 0 and (role == 'heading' or d[2] > 5), (text, d)
        assert got[0]['x'] == pytest.approx(one[0]['x'], abs=0.1) or 'ogólne' not in [w[0] for w in got[0]['words']]


def test_a_line_end_marked_with_the_line_is_no_empty_line(tmp_path):
    a, b, _ = _heading_page(tmp_path, '<b>Uwagi ogólne</b>')
    c, d, _ = _heading_page(tmp_path, '<b>Uwagi ogólne\n</b>')
    assert [ln['baseline'] for ln in a + b] == [ln['baseline'] for ln in c + d]


def test_empty_lines_of_a_machine_translation_do_not_count(tmp_path):
    a, b, _ = _heading_page(tmp_path, 'Uwagi ogólne', edited=False)
    c, d, _ = _heading_page(tmp_path, '\nUwagi\n\nogólne\n', edited=False)
    assert [ln['baseline'] for ln in a + b] == [ln['baseline'] for ln in c + d]


def test_a_page_neither_ends_nor_begins_with_an_empty_line(tmp_path):
    p1, p2 = _para('p1', 'u1', 6, 40, 560, 100), _para('p2', 'u2', 6, 40, 560, 100)
    text = _pl(330) + '\n\n\n\n' + _pl(200)
    plan = L.make_plan(_doc(tmp_path, [[p1], [p2]]), {'units': {'u1': {'pl': text, 'edited': True}, 'u2': {'pl': _pl(100)}}}, _fonts())
    second = [ln for ln in plan['pages'][1]['lines'] if ln['unit'] == 'u1']
    top = L.make_plan(_doc(tmp_path, [[p1], [p2]]), {'units': {'u1': {'pl': _pl(330)}, 'u2': {'pl': _pl(100)}}}, _fonts())['pages'][1]['lines'][0]
    assert second and min(ln['baseline'] for ln in second) == pytest.approx(top['baseline'], abs=1)
    words = lambda t: ''.join(t.split()).replace('-', '')
    assert words(''.join(_words_of(plan, 'u1'))) == words(text)


# ---------------------------------------------------------------- heading sizes (<h1>…<h8>), centred lines
def test_heading_tags_set_their_own_lines_bigger():
    from typeset import base_style
    F = _fonts()
    f = F.get('regular', 8 * 16)
    ff = lambda st: F.get(st, 8 * 16)
    t = 'Tekst przed. <h5>1. Pora <b>sportów</b></h5> Dalszy tekst ' + PL.strip()
    lines, _ = typeset(t, f, 8 * 300, 0.0, True, fonts_for=ff)
    assert [ln['scale'] for ln in lines[:3]] == [1.0, 1.6, 1.0]
    assert [w[0] for w in line_words(lines[1])] == ['1.', 'Pora', 'sportów']
    assert line_words(lines[1])[2][2]['style'] == 'bold'             # drawn bold at the heading line's size
    assert lines[1]['gap'] == lines[1]['space']                      # a heading line is not justified
    assert text_of(lines).startswith('Tekst przed.\n<h5>1. Pora <b>sportów</b></h5>\nDalszy tekst')
    assert base_style('sup_h3_italic') == 'sup_italic' and base_style('h1_bold') == 'bold' and base_style(None) is None
    assert abs(F.get('h2_regular', 100).size - 320) < 0.01 and abs(F.get('sup_h1_bold', 100).size - 400 * 0.62) < 0.01
    F.set_heading_scale([3, 2, 1.5, 1.2])                            # four sizes, from before 0.94: <h4> to <h7>
    assert abs(F.get('h5_regular', 100).size - 200) < 0.01 and abs(F.get('h1_regular', 100).size - 600) < 0.01
    from typeset import upper_keep_tags
    assert upper_keep_tags('<c><h8>ab</h8></c>') == '<c><h8>AB</h8></c>'


def test_centred_lines_in_body_text(tmp_path):
    p = _para('p', 'u1', 14, 40, 560, 100)
    p['typography']['first_line_indent_px'] = 20.0
    pl = '<c>Wstęp <i>krótki</i></c> ' + _pl(300) + '\n<c><h6>Koniec</h6></c>'
    plan = L.make_plan(_doc(tmp_path, [[p]]), {'units': {'u1': {'pl': pl, 'edited': True}}}, _fonts())
    lines = plan['pages'][0]['lines']
    assert [w[0] for w in lines[0]['words']] == ['Wstęp', 'krótki'] and [w[0] for w in lines[-1]['words']] == ['Koniec']
    assert abs(_mid(lines[0]) - 300) < 1 and abs(_mid(lines[-1]) - 300) < 1
    assert lines[1]['x'] == 40 and abs(lines[1]['width'] - 520) < 1        # the text between is justified as before
    F = _fonts()
    f, ff = F.get('regular', 128), lambda st: F.get(st, 128)
    t = '<c>jeden dwa trzy cztery pięć sześć siedem</c> osiem'
    ls, _ = typeset(t, f, 8 * 120, 0.0, True, fonts_for=ff)
    assert text_of(ls[1:]).startswith('<c>') and [bool(x.get('center')) for x in ls][-2:] == [True, False]


def test_a_heading_line_in_body_text_takes_the_slots_it_needs(tmp_path):
    p = _para('p', 'u1', 14, 40, 560, 100)
    doc = _doc(tmp_path, [[p]])
    pl = 'Krótki wstęp.\n<h4>Rozdział pierwszy</h4>\n' + _pl(300)
    plan = L.make_plan(doc, {'units': {'u1': {'pl': pl, 'edited': True}}}, _fonts())
    lines = plan['pages'][0]['lines']
    head = [ln for ln in lines if [w[0] for w in ln['words']] == ['Rozdział', 'pierwszy']]
    assert len(head) == 1
    h, prev = head[0], lines[lines.index(head[0]) - 1]
    body = plan['pages'][0]['body']['size_px']
    assert abs(h['size'] - 2.0 * body) < 0.01
    assert h['baseline'] - prev['baseline'] >= 2 * PITCH - 0.5      # it sits on a later slot: room for its height
    used = plan['pages'][0]['body']['used']
    assert used == len(lines) + (round((h['baseline'] - prev['baseline']) / PITCH) - 1)
    assert not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


# ---------------------------------------------------------------- headings part the text
def _head(bid, unit, text, top, x1=200, x2=400):
    return {'block_id': bid, 'kind': 'text', 'role': 'heading', 'unit_id': unit, 'line_count': 1, 'text': text,
            'bbox': [x1, top, x2, top + GH], 'lines': [{'bbox': [x1, top, x2, top + GH], 'text': text, 'glyph_height_px': GH}],
            'typography': {'glyph_height_px': GH, 'line_pitch_px': None, 'alignment': 'center', 'uppercase_ratio': 1.0}}


def _sides(plan, pi, head, above, below):
    """The lines of ``above`` end over the heading's, those of ``below`` start under it; -> the heading's baseline."""
    ln = plan['pages'][pi]['lines']
    h = [l['baseline'] for l in ln if l['unit'] == head]
    a = [l['baseline'] for l in ln if l['unit'] == above]
    b = [l['baseline'] for l in ln if l['unit'] == below]
    assert h and b and (not a or max(a) <= min(h) - 0.8 * PITCH) and min(b) >= max(h) + 0.8 * PITCH, (a, h, b)
    return h[0]


def _section_page(tmp_path, chars1, chars2, between=()):
    p1 = _para('p1', 'u1', 8, 40, 560, 100)
    p2 = _para('p2', 'u2', 12, 40, 560, 100 + 11 * PITCH)
    head = _head('h', 'uh', 'KREIS BEUTHEN', 100 + 9 * PITCH)
    doc = _doc(tmp_path, [[p1, head, *between, p2]])
    trans = {'units': {'u1': {'pl': _pl(chars1)}, 'uh': {'pl': 'POWIAT BYTOM'}, 'u2': {'pl': _pl(chars2)}}}
    return L.make_plan(doc, trans, _fonts(), {'fitting': 'size'})


def test_a_heading_gives_way_to_a_longer_or_shorter_text_above_it(tmp_path):
    same = _sides(_section_page(tmp_path, 600, 500), 0, 'uh', 'u1', 'u2')
    longer = _section_page(tmp_path, 850, 350)
    down = _sides(longer, 0, 'uh', 'u1', 'u2')
    shorter = _section_page(tmp_path, 250, 500)
    up = _sides(shorter, 0, 'uh', 'u1', 'u2')
    assert up < same < down and abs((down - up) / PITCH - round((down - up) / PITCH)) < 0.05        # by whole lines
    for plan, n in ((longer, 850), (shorter, 250)):
        assert ''.join(_words_of(plan, 'u1')).replace('-', '') == _pl(n).replace(' ', '').replace('-', '')
        assert not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]


def test_a_heading_beside_a_picture_stays_and_text_does_not_start_above_it(tmp_path):
    fig = _fig('f', (420, 290, 560, 330), tmp_path)
    plan = _section_page(tmp_path, 250, 500, between=(fig,))
    assert abs(_sides(plan, 0, 'uh', 'u1', 'u2') - 100 - 9 * PITCH) < PITCH


def test_a_chapter_ends_on_its_own_page(tmp_path):
    # the chapter ends half way down page 2 and its translation is longer; the next begins with a heading on page 3
    full = [_para('p%d' % k, 'u%d' % k, 25, 40, 560, 100) for k in (1, 3)]
    end = _para('p2', 'u2', 8, 40, 560, 100)
    head = _head('h', 'uh', 'VORWORT', 60)
    doc = _doc(tmp_path, [[full[0]], [end], [head, full[1]]])
    trans = {'units': {'u1': {'pl': _pl(1500)}, 'u2': {'pl': _pl(1000)}, 'uh': {'pl': 'PRZEDMOWA'}, 'u3': {'pl': _pl(1500)}}}
    plan = L.make_plan(doc, trans, _fonts(), {'fitting': 'size'})
    assert {l['unit'] for l in plan['pages'][2]['lines']} == {'uh', 'u3'}
    tops = [l['baseline'] for l in plan['pages'][1]['lines'] if l['unit'] == 'u2']
    assert len(tops) > 8 and not any(l.get('overflow') for l in plan['pages'][1]['lines'])
    assert np.allclose(np.diff(tops), PITCH, atol=0.1)


def test_text_over_a_full_page_goes_above_the_next_heading_not_below_it(tmp_path):
    p1 = _para('p1', 'u1', 25, 40, 560, 100)
    p2 = _para('p2', 'u2', 22, 40, 560, 140)
    doc = _doc(tmp_path, [[p1], [_head('h', 'uh', 'VORWORT', 100), p2]])
    trans = {'units': {'u1': {'pl': _pl(2100)}, 'uh': {'pl': 'PRZEDMOWA'}, 'u2': {'pl': _pl(900)}}}
    plan = L.make_plan(doc, trans, _fonts(), {'fitting': 'size', 'added_pages': 'none'})
    assert 'u1' in {l['unit'] for l in plan['pages'][1]['lines']}
    _sides(plan, 1, 'uh', 'u1', 'u2')


def test_what_is_not_a_heading_between_two_sections(tmp_path):
    # a picture number taken for a heading, and a "heading" in the middle of one paragraph, do not part the text
    a, b = _para('a', 'u1', 6, 40, 560, 320, last_short=False), _para('b', 'u1', 6, 40, 560, 320 + 8 * PITCH)
    fig = _fig('f', (40, 60, 560, 280), tmp_path)
    doc = _doc(tmp_path, [[fig, _head('n', 'un', '10 ROSENBERG', 285), a, _head('h', 'uh', 'ABC', 320 + 6.5 * PITCH), b]])
    trans = {'units': {u: {'pl': _pl(700) if u == 'u1' else 'ABC'} for u in ('u1', 'un', 'uh')}}
    fonts = _fonts()
    ratios = {s: fonts.ratios(s) for s in ('regular', 'bold', 'italic')}
    chains = {'u1': [(0, a), (0, b)], 'un': [(0, doc['pages'][0]['blocks'][1])], 'uh': [(0, doc['pages'][0]['blocks'][3])]}
    text = flow.Flow(doc, trans['units'], fonts, dict(L.DEFAULTS), chains, ['u1'], ratios, {'warnings': []},
                     L.body_type([a, b], fonts, dict(L.DEFAULTS), ratios), [{'lines': []}])
    assert not text.pages[0].blocks and [it['unit'] for it in text.pages[0].items] == ['u1']


def _framed(tmp_path, adj, n_b=5, chars=230, edited=None, extra=()):
    """Three paragraphs of running text, the middle one adjusted: (plan, {unit: its lines on the page})."""
    a = _para('a', 'u1', 4, 40, 560, 60)
    b = _para('b', 'u2', n_b, 40, 560, 60 + 4 * PITCH)
    c = _para('c', 'u3', 4, 40, 560, 60 + (4 + n_b) * PITCH)
    doc = _doc(tmp_path, [[a, b, c, *extra]])
    tr = {'units': {'u1': {'pl': _pl(180)}, 'u2': edited or {'pl': _pl(chars)}, 'u3': {'pl': _pl(180)}}}
    plan = L.make_plan(doc, tr, _fonts(), {'blocks': {'b': adj} if adj else {}})
    return plan, {u: [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == u] for u in ('u1', 'u2', 'u3')}


@pytest.mark.parametrize('adj', [{'size_scale': 0.8}, {'size_scale': 1.2}, {'max_width': 0.6}, {'max_width': 0.7, 'anchor': 'right'},
                                 {'anchor': 'center'}, {'tracking_em': 0.1}, {'word_space': 2.0}, {'max_height': 1.4}])
def test_a_paragraph_of_running_text_takes_the_settings_of_its_block(tmp_path, adj):
    base, plain = _framed(tmp_path, {})
    plan, by = _framed(tmp_path, adj)
    unit = next(u for u in plan['report']['units'] if u['unit'] == 'u2')
    assert unit['kind'] == 'framed' and unit['adjusted'] == sorted(adj)
    assert ''.join(_words_of(plan, 'u2')) == ''.join(_words_of(base, 'u2')) and by['u2'] != plain['u2']        # changed, and all of it there
    size = plan['pages'][0]['body']['size_px']
    assert by['u2'][0]['size'] == pytest.approx(size * adj.get('size_scale', 1.0), abs=0.05)
    left, right = min(ln['x'] for ln in by['u2']), max(ln['x'] + ln['width'] for ln in by['u2'])
    assert right - left <= 520 * adj.get('max_width', 1.0) + 1
    if adj.get('anchor') == 'right':
        assert all(ln['x'] + ln['width'] == pytest.approx(right, abs=0.1) for ln in by['u2'])
    # the text around it stays above and below
    assert max(ln['baseline'] for ln in by['u1']) < min(ln['baseline'] for ln in by['u2'])
    assert max(ln['baseline'] for ln in by['u2']) < min(ln['baseline'] for ln in by['u3'])
    assert not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


def _sized(tmp_path, adj, blocks=(), chars=230, **more):
    """Three paragraphs with a free half page below, the middle one with a height of its own."""
    a, b = _para('a', 'u1', 4, 40, 560, 60), _para('b', 'u2', 5, 40, 560, 60 + 4 * PITCH)
    c = _para('c', 'u3', 4, 40, 560, 60 + 9 * PITCH)
    doc = _doc(tmp_path, [[a, b, c, *blocks]])
    tr = {'units': {'u1': {'pl': _pl(180)}, 'u2': {'pl': _pl(chars)}, 'u3': {'pl': _pl(180)}}}
    plan = L.make_plan(doc, tr, _fonts(), {'blocks': dict(more, b=adj)})
    return plan, {u: [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == u] for u in ('u1', 'u2', 'u3')}


def test_a_higher_block_holds_more_lines_at_the_same_spacing(tmp_path):
    """Until 0.110 the height only spread the lines."""
    plan, by = _sized(tmp_path, {'max_height': 2.0}, chars=520)
    unit = next(u for u in plan['report']['units'] if u['unit'] == 'u2')
    ys = [ln['baseline'] for ln in by['u2']]
    assert len(ys) > 7 and unit['capacity'] == unit['asked'] == 10 and unit['shrink'] == 1.0
    assert all(b - a == pytest.approx(PITCH, abs=0.3) for a, b in zip(ys, ys[1:]))
    assert unit['area'][3] - unit['area'][1] > 9 * PITCH
    assert min(ln['baseline'] for ln in by['u3']) > unit['area'][3]                  # what stands below made way, on the same page
    assert not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]


def test_a_higher_block_stops_at_a_picture_unless_it_was_moved(tmp_path):
    fig = _fig('f', (40, 60 + 15 * int(PITCH), 560, 60 + 18 * int(PITCH)), tmp_path)
    plan, by = _sized(tmp_path, {'max_height': 3.0}, [fig])
    unit = next(u for u in plan['report']['units'] if u['unit'] == 'u2')
    assert 5 < unit['capacity'] < unit['asked'] == 15
    assert max(ln['baseline'] for ls in by.values() for ln in ls) < fig['bbox'][1]
    plan, _ = _sized(tmp_path, {'max_height': 3.0}, [fig], f={'dy': 250})
    assert next(u for u in plan['report']['units'] if u['unit'] == 'u2')['capacity'] == 15


def test_a_higher_block_moves_the_heading_below_it(tmp_path):
    a, h, b = _para('a', 'u1', 4, 40, 560, 60), _head('h', 'uh', 'ABC', 60 + 5 * PITCH), _para('b', 'u2', 4, 40, 560, 60 + 7 * PITCH)
    doc = _doc(tmp_path, [[a, h, b]])
    tr = {'units': {'u1': {'pl': _pl(180)}, 'uh': {'pl': 'ABC'}, 'u2': {'pl': _pl(180)}}}

    def at(unit, adj):
        return min(ln['baseline'] for ln in L.make_plan(doc, tr, _fonts(), {'blocks': adj})['pages'][0]['lines'] if ln['unit'] == unit)
    moved = [at(unit, {'a': {'max_height': 2.0}}) - at(unit, {}) for unit in ('uh', 'u2')]
    assert moved[0] == pytest.approx(moved[1], abs=1) and moved[0] >= 4 * PITCH - 1


def test_a_higher_block_without_room_below_keeps_its_type_size(tmp_path):
    """A footnote right below the text: the block takes lines of the paragraph after it rather than smaller type."""
    note = dict(_para('n', 'un', 1, 40, 560, 60 + 13 * PITCH + 4), role='footnote')
    plan, by = _sized(tmp_path, {'max_height': 2.0}, [note], chars=400)
    unit = next(u for u in plan['report']['units'] if u['unit'] == 'u2')
    assert unit['shrink'] == 1.0 and len(by['u2']) > 5 and unit['asked'] == 10


def test_a_paragraph_across_pages_puts_more_lines_on_the_page_of_its_higher_block(tmp_path):
    a, b = _para('a', 'u1', 5, 40, 560, 60, last_short=False), _para('b', 'u1', 6, 40, 560, 60)
    doc = _doc(tmp_path, [[a], [b]])
    tr = {'units': {'u1': {'pl': _pl(560)}}}
    plans = [L.make_plan(doc, tr, _fonts(), {'blocks': adj}) for adj in ({}, {'a': {'max_height': 1.6}})]
    n = [len(p['pages'][0]['lines']) for p in plans]
    assert n[0] == 5 and n[1] == 8 and len(plans[1]['pages'][1]['lines']) > 0


def test_a_paragraph_in_a_frame_keeps_its_empty_lines_and_uses_the_free_room(tmp_path):
    """The list of the Winterführer's page V: more lines than printed, half the page empty below."""
    pl = '\n\n'.join('%d. Od Nowej Budy' % k for k in range(1, 8))
    kw = dict(n_b=3, edited={'pl': pl, 'edited': True})
    a, b = _para('a', 'u1', 4, 40, 560, 60), _para('b', 'u2', 3, 40, 560, 60 + 4 * PITCH)
    doc = _doc(tmp_path, [[a, b], [_para('d', 'u4', 6, 40, 560, 60)]])
    tr = {'units': {'u1': {'pl': _pl(180)}, 'u2': kw['edited'], 'u4': {'pl': _pl(280)}}}
    here = lambda adj: [ln for ln in L.make_plan(doc, tr, _fonts(), {'blocks': adj})['pages'][0]['lines'] if ln['unit'] == 'u2']
    assert len(here({})) < 7
    got = here({'b': {'size_scale': 1.0}})
    assert len(got) == 7 and got[1]['baseline'] - got[0]['baseline'] > 1.5 * PITCH
    doc['pages'][0]['blocks'].append(_fig('f', (40, 456, 560, 500), tmp_path))                # room for all 13 lines
    for dy in (0, 15):                                                                    # also when moved down by hand
        plan = L.make_plan(doc, tr, _fonts(), {'blocks': {'b': {'size_scale': 1.0, 'dy': dy}}})
        assert not [c for c in plan['report']['checks'] if c['kind'] == 'collision']


def test_a_framed_paragraph_that_begins_with_a_single_line_keeps_the_pitch_of_the_page(tmp_path):
    a, b = _para('a', 'u1', 4, 40, 560, 60), _para('b', 'u2', 1, 40, 560, 60 + 4 * PITCH, last_short=False)
    b2, c = _para('b2', 'u2', 9, 40, 560, 60 + 5 * PITCH), _para('c', 'u3', 4, 40, 560, 60 + 14 * PITCH)
    doc = _doc(tmp_path, [[a, b, b2, c]])
    tr = {'units': {'u1': {'pl': _pl(180)}, 'u2': {'pl': _pl(560)}, 'u3': {'pl': _pl(180)}}}
    ys = [ln['baseline'] for ln in L.make_plan(doc, tr, _fonts(), {'blocks': {'b': {'size_scale': 1.0}}})['pages'][0]['lines'] if ln['unit'] == 'u2']
    assert len(ys) > 5 and ys[1] - ys[0] == pytest.approx(PITCH, abs=0.3)


def test_a_heading_takes_a_height(tmp_path):
    """A frame of two lines for a heading printed in one: the text needs no smaller type.  The paragraph below makes way for as
    many lines as there are, with the frame or without."""
    doc = _doc(tmp_path, [[_head('h', 'uh', 'ABC DEF', 60), _para('a', 'u1', 4, 40, 560, 60 + 2 * PITCH)]])
    tr = {'units': {'uh': {'pl': 'Kościół parafialny świętego Jakuba w Nysie i jego dawne wyposażenie wnętrza'}, 'u1': {'pl': _pl(180)}}}

    def lines(adj):
        out = L.make_plan(doc, tr, _fonts(), {'blocks': adj})['pages'][0]['lines']
        return [ln for ln in out if ln['unit'] == 'uh'], min(ln['baseline'] for ln in out if ln['unit'] == 'u1')
    (one, y1), (two, y2) = lines({}), lines({'h': {'max_height': 3.0}})
    assert two[0]['size'] >= one[0]['size'] and y1 > max(ln['baseline'] for ln in one) and y2 > max(ln['baseline'] for ln in two)


def test_note_numbers_the_font_lacks_are_set_as_small_digits(tmp_path):
    from typeset import SUP_DIGITS, note_digits
    fonts = _fonts()                                     # Crimson Text has ¹ to ⁴, not ⁵ to ⁹
    assert set(fonts.lacks(SUP_DIGITS)) == set('⁵⁶⁷⁸⁹') and not fonts.lacks('abc¹')
    assert note_digits('nagrobek.¹⁶ Dalej <sup>7</sup>, <sup>⁸</sup>', fonts) == \
        'nagrobek.<sup>16</sup> Dalej <sup>7</sup>, <sup>8</sup>'
    p1 = _para('p1', 'u1', 6, 40, 560, 100)
    plan = L.make_plan(_doc(tmp_path, [[p1]]), {'units': {'u1': {'pl': 'Grób Dluhomila.⁵ ' + _pl(200)}}}, fonts)
    words = [w[0] for ln in plan["pages"][0]["lines"] for w in ln["words"]]
    assert "5" in words[1] + words[2] and not any(c in SUP_DIGITS for w in words for c in w)
    grenze = Fonts(face='fraktur')                       # has them all: left as they are
    assert note_digits('nagrobek.¹⁶', grenze) == 'nagrobek.¹⁶'


# ---------------------------------------------------------------- title pages, contents entries
def _caps(bid, unit, text, x1, x2, top, role='heading', gh=GH):
    return {'block_id': bid, 'kind': 'text', 'role': role, 'unit_id': unit, 'line_count': 1, 'text': text,
            'bbox': [x1, top, x2, top + gh], 'lines': [{'bbox': [x1, top, x2, top + gh], 'text': text, 'glyph_height_px': gh}],
            'typography': {'glyph_height_px': gh, 'line_pitch_px': None, 'alignment': 'left', 'uppercase_ratio': 1.0}}


def _mid(ln):
    return ln['x'] + ln['width'] / 2


def test_a_title_alone_on_its_page_is_no_body_text(tmp_path):
    """The scan's edge read as '22222' gives the page a text column, and its only line the role of a paragraph."""
    title = _caps('t', 'u1', 'DEUTSCHE KULTURDENKMÄLER', 110, 450, 380, role='paragraph')
    edge = _caps('e', None, '22222', 10, 580, 760, role='paragraph', gh=36)
    doc = _doc(tmp_path, [[title, edge], [_para('p', 'u2', 12, 40, 560, 100)]], cols=((10, 580),))
    trans = {'units': {'u1': {'pl': 'Zabytki kultury'}, 'u2': {'pl': _pl(700)}}}
    plan = L.make_plan(doc, trans, _fonts())
    (ln,) = plan['pages'][0]['lines']
    assert [w[0] for w in ln['words']] == ['ZABYTKI', 'KULTURY'] and abs(_mid(ln) - 280) < 1
    assert plan['pages'][0]['dropped'] == ['e'] and 'e' not in plan['pages'][0]['keep']
    # beside running text a line in capitals stays part of it
    doc['pages'][0]['blocks'].append(_para('q', 'u3', 6, 40, 560, 420))
    trans['units']['u3'] = {'pl': _pl(300)}
    lines = L.make_plan(doc, trans, _fonts())['pages'][0]['lines']
    assert next(l for l in lines if l['unit'] == 'u1')['words'][0][0] == 'Zabytki'


def test_title_page_lines_stay_centred_and_a_split_line_is_one_line(tmp_path):
    rows = [_caps('a', 'u1', 'JAHRBUCH DER DENKMALPFLEGE', 100, 500, 100), _caps('b', 'u2', 'IM AUFTRAGE', 200, 400, 200),
            _caps('c', 'u3', 'HERAUSGEGEBEN VON', 170, 430, 300)]
    foot = [_caps('d', 'u4', 'OSTDEUTSCHE', 100, 230, 500), _caps('e', 'u5', 'VERLAGSANSTALT', 250, 410, 501),
            _caps('f', 'u6', 'BRESLAU', 430, 500, 502)]
    doc = _doc(tmp_path, [rows + foot], cols=((0, 1), (2, 3)))
    pl = ['Rocznik', 'Na zlecenie komisji', 'Wydał', 'Wschodnioniemiecki', 'Zakład Wydawniczy', 'Wrocław']
    units = {'u%d' % (k + 1): {'pl': t} for k, t in enumerate(pl)}
    lines = L.make_plan(doc, {'units': units}, _fonts())['pages'][0]['lines']
    by = {}
    for ln in lines:
        by.setdefault(ln['unit'], []).append(ln)
    assert all(abs(_mid(ln) - 300) < 1 for u in ('u1', 'u2', 'u3') for ln in by[u])
    row = [by[u][0] for u in ('u4', 'u5', 'u6')]
    assert all(len(by[u]) == 1 for u in ('u4', 'u5', 'u6'))
    assert len({(ln['baseline'], ln['size']) for ln in row}) == 1
    assert all(a['x'] + a['width'] + 0.4 * a['size'] < b['x'] for a, b in zip(row, row[1:]))
    assert row[-1]['x'] + row[-1]['width'] <= 501
    # pieces that fit where they were are left there
    for u, t in (('u4', 'Wschodni'), ('u5', 'Zakład'), ('u6', 'Opole')):
        units[u]['pl'] = t
    xs = {ln['unit']: ln['x'] for ln in L.make_plan(doc, {'units': units}, _fonts())['pages'][0]['lines']}
    assert [xs['u4'], xs['u5'], xs['u6']] == [100, 250, 430]


def test_a_long_contents_entry_stays_above_the_next(tmp_path):
    def entry(bid, unit, tops, x2=460):
        b = _caps(bid, unit, 'DIE KIRCHE DES HEILIGEN JAKOBUS IN NEISSE', 60, x2, tops[0], role='contents_entry')
        b['lines'] = [dict(b['lines'][0], bbox=[60, t, x2, t + GH]) for t in tops]
        b.update(line_count=len(tops), bbox=[60, tops[0], x2, tops[-1] + GH], anchor='left')
        b['typography']['line_pitch_px'] = 50.0
        return b
    doc = _doc(tmp_path, [[entry('a', 'u1', [100, 150, 200]), entry('b', 'u2', [250, 300])]], cols=((60, 500),))
    doc['pages'][0]['type'] = 'contents'
    text = 'Kościół parafialny świętego Jakuba w Nysie, najdalej na wschód wysunięty przedstawiciel późnogotyckich kościołów ' \
           'halowych z obejściem chórowym'
    lines = L.make_plan(doc, {'units': {'u1': {'pl': text}, 'u2': {'pl': 'Zamek w Opolu'}}}, _fonts())['pages'][0]['lines']
    one = [ln['baseline'] for ln in lines if ln['unit'] == 'u1']
    assert len(one) > 3 and max(one) <= 200 + GH + 4                # its last line on the row of the last printed one
    assert not any(ln.get('overflow') for ln in lines)
    assert min(b - a for a, b in zip(one, one[1:])) >= L.ENTRY_LEADING * lines[0]['size'] - 0.1


def test_a_split_title_line_stays_one_line_after_a_manual_adjustment(tmp_path):
    """A width set by hand for one piece must not let it run over its neighbour; its size still counts."""
    foot = [_caps('d', 'u4', 'OSTDEUTSCHE', 100, 230, 500), _caps('e', 'u5', 'VERLAGSANSTALT', 250, 410, 501),
            _caps('f', 'u6', 'BRESLAU', 430, 500, 502)]
    doc = _doc(tmp_path, [[_caps('a', 'u1', 'JAHRBUCH DER DENKMALPFLEGE', 100, 500, 100)] + foot], cols=((0, 1), (2, 3)))
    tr = {'units': {'u1': {'pl': 'Rocznik'}, 'u4': {'pl': 'Wschodnioniemiecki'}, 'u5': {'pl': 'Zakład Wydawniczy'},
                    'u6': {'pl': 'Wrocław'}}}

    def row(adj):
        by = {ln['unit']: ln for ln in L.make_plan(doc, tr, _fonts(), {'blocks': adj})['pages'][0]['lines']}
        return [by[u] for u in ('u4', 'u5', 'u6')]
    plain, wide, small = row({}), row({'d': {'max_width': 1.7, 'anchor': 'left'}}), row({'d': {'size_scale': 0.6}})
    assert [(ln['x'], ln['size']) for ln in wide] == [(ln['x'], ln['size']) for ln in plain]
    assert all(a['x'] + a['width'] < b['x'] for r in (plain, wide, small) for a, b in zip(r, r[1:]))
    assert small[0]['size'] < plain[0]['size']


# ---------------------------------------------------------------- a title page marked by hand keeps its lines
def _marked(bid, unit, text, x1, x2, top, gh):
    b = _caps(bid, unit, text, x1, x2, top, role='paragraph', gh=gh)
    b['typography']['uppercase_ratio'] = 0.1
    return dict(b, marked=True)


def _title_doc(tmp_path):
    rows = [_marked('a', 'u1', 'Winterführer', 120, 480, 100, 50), _marked('b', 'u2', 'durch das', 255, 350, 200, 14),
            _marked('c', 'u3', 'Riesengebirge', 180, 420, 280, 36), _marked('d', 'u4', 'Verlag', 270, 330, 420, 14),
            _marked('e', 'u5', 'Schweidnitz', 220, 380, 500, 20)]
    doc = _doc(tmp_path, [rows, [_para('p', 'u6', 12, 40, 560, 100)]], cols=((100, 500),))
    pl = ['Przewodnik zimowy', 'przez', 'Karkonosze', 'Wydawnictwo', 'Świdnica']
    return doc, {'units': dict({'u%d' % (k + 1): {'pl': t} for k, t in enumerate(pl)}, u6={'pl': _pl(600)})}


def test_title_lines_marked_as_text_stay_on_their_page(tmp_path):
    """They were set as running text, in one size, and the last ones went on to the next text page (Winterführer, page 2)."""
    doc, tr = _title_doc(tmp_path)
    plan = L.make_plan(doc, tr, _fonts())
    first, second = (p['lines'] for p in plan['pages'])
    assert [ln['unit'] for ln in sorted(first, key=lambda l: l['baseline'])] == ['u1', 'u2', 'u3', 'u4', 'u5']
    assert {ln['unit'] for ln in second} == {'u6'}
    by = {ln['unit']: ln for ln in first}
    assert all(abs(_mid(ln) - 300) < 5 for ln in first)
    assert by['u1']['size'] > by['u3']['size'] > by['u5']['size'] > by['u2']['size']       # as printed
    for b in doc['pages'][0]['blocks']:
        assert b['bbox'][1] <= by[b['unit_id']]['baseline'] <= b['bbox'][3] + 0.3 * (b['bbox'][3] - b['bbox'][1])


def _book_title(tmp_path, adj=None):
    """A book title of two lines, read as a paragraph, on a title page; -> its lines."""
    doc, tr = _title_doc(tmp_path)
    b = doc['pages'][0]['blocks'][0]
    b.update(line_count=2, bbox=[170, 60, 430, 150], lines=[
        {'bbox': [200, 60, 400, 95], 'text': 'Kunstdenkmäler', 'glyph_height_px': 35},
        {'bbox': [170, 115, 430, 150], 'text': 'des deutschen Ostens', 'glyph_height_px': 35}])
    b['typography'].update(glyph_height_px=35, line_pitch_px=55)
    tr['units']['u1'] = {'pl': 'Zabytki sztuki niemieckiego Wschodu'}
    plan = L.make_plan(doc, tr, _fonts(), {'blocks': {'a': adj}} if adj else None)
    return [ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'u1']


def test_the_words_of_a_book_title_are_not_divided(tmp_path):
    for adj in (None, {'max_width': 0.7}, {'max_width': 1.0}, {'max_width': 1.4}):
        lines = _book_title(tmp_path, adj)
        assert lines and not any(ln['hyphen'] for ln in lines)
        assert ' '.join(w[0] for ln in lines for w in ln['words']) == 'Zabytki sztuki niemieckiego Wschodu'


def test_a_block_width_set_by_hand_is_the_width(tmp_path):
    """It was only the widest allowed: a text that fitted in less stayed as narrow as before."""
    assert len(_book_title(tmp_path, {'max_width': 1.0})) > 1
    (one,) = _book_title(tmp_path, {'max_width': 2.0})
    assert one['width'] > 1.3 * 260 and abs(_mid(one) - 300) < 1
    (most,) = _book_title(tmp_path, {'max_width': 3.0})                # never over the edge of the sheet
    assert most['x'] >= 0.02 * 600 - 1 and most['x'] + most['width'] <= 0.98 * 600 + 1


def test_marked_lines_beside_running_text_are_part_of_it(tmp_path):
    doc, tr = _title_doc(tmp_path)
    doc['pages'][0]['blocks'].append(_para('q', 'u7', 6, 40, 560, 600))
    tr['units']['u7'] = {'pl': _pl(300)}
    assert L.make_plan(doc, tr, _fonts())['pages'][0]['body']


def test_a_title_line_enlarged_by_hand_takes_the_free_room(tmp_path):
    doc, tr = _title_doc(tmp_path)
    plain = {ln['unit']: ln for ln in L.make_plan(doc, tr, _fonts())['pages'][0]['lines']}
    tr['units']['u5'] = {'pl': '<h5>Świdnica</h5>', 'edited': True}
    tr['units']['u4'] = {'pl': '<h1>Wydawnictwo</h1>', 'edited': True}
    plan = L.make_plan(doc, tr, _fonts())
    by = {ln['unit']: ln for ln in plan['pages'][0]['lines']}
    assert abs(by['u5']['size'] / plain['u5']['size'] - 1.6) < 0.1 and abs(_mid(by['u5']) - 300) < 1
    assert by['u4']['size'] > 2.5 * plain['u4']['size']
    assert by['u3']['baseline'] < by['u4']['baseline'] - 0.6 * by['u4']['size']            # clear of its neighbours
    assert by['u4']['baseline'] < 500 and not [c for c in plan['report']['checks'] if c['kind'] == 'collision']
    tr['units']['u1'] = {'pl': '<h1>Przewodnik zimowy</h1>', 'edited': True}               # more than the page holds
    big = [ln for ln in L.make_plan(doc, tr, _fonts())['pages'][0]['lines'] if ln['unit'] == 'u1']
    assert big and all(ln['x'] >= 0 and ln['x'] + ln['width'] <= 600 and ln['baseline'] < 200 for ln in big)
    assert big[0]['size'] >= 0.8 * plain['u1']['size']


def _title_page(tmp_path, pl, rel=2.0, x1=150, x2=450, n=1, **kw):
    """A large line read as a paragraph, a gap, then running text; -> (plan, heading lines, text lines)."""
    h = _para('h', 'uh', n, x1, x2, 60)
    h['typography'].update(relative_size=rel, glyph_height_px=GH * rel)
    h.update(kw)
    a = _para('a', 'u1', 10, 40, 560, 60 + 4 * PITCH)
    doc = _doc(tmp_path, [[h, a]])
    tr = {'units': {'uh': {'pl': pl, 'edited': '<h' in pl}, 'u1': {'pl': _pl(380)}}}
    plan = L.make_plan(doc, tr, _fonts())
    assert h['role'] == 'paragraph'                       # the document itself is not changed
    lines = plan['pages'][0]['lines']
    return plan, [l for l in lines if l['unit'] == 'uh'], [l for l in lines if l['unit'] == 'u1']


def test_a_large_line_in_the_middle_is_a_heading(tmp_path):
    plan, head, text = _title_page(tmp_path, 'B. Rodzaje sportów')
    assert 'uh' not in plan['flow_units'] and head[0]['size'] > 1.3 * text[0]['size']
    assert abs(head[0]['x'] + head[0]['width'] / 2 - 300) < 1
    for more in ({'rel': 1.2}, {'x1': 40, 'x2': 200}, {'n': 3}, {'set_apart': True}):      # as large as text, at the edge, long
        plan, head, _ = _title_page(tmp_path, 'B. Rodzaje sportów', **more)
        assert ('uh' in plan['flow_units']) == ('set_apart' not in more)


def test_a_paragraph_marked_as_heading_stays_in_its_place(tmp_path):
    first = {}
    for rel in (1.0, 2.0):
        for tag in ('h8', 'h5', 'h4'):
            plan, head, text = _title_page(tmp_path, '<b><%s><c>B. Rodzaje</c></%s></b>' % (tag, tag), rel=rel)
            assert len(head) == 1 and head[0]['block'] == 'h'
            assert head[0]['baseline'] - head[0]['size'] < 60 + PITCH                 # at its own place, not a block lower
            first.setdefault(tag, []).append(head[0]['size'])
            assert text[0]['block'] == 'a'
    assert all(abs(a - b) < 0.01 for a, b in first.values())                          # x the text's size, whatever was printed
    assert first['h8'] < first['h5'] < first['h4']


def test_a_very_large_heading_moves_the_text_down(tmp_path):
    _, _, before = _title_page(tmp_path, '<h5>B. Rodzaje</h5>')
    plan, head, text = _title_page(tmp_path, '<h1>B. Rodzaje sportów zimowych</h1>')
    assert len(head) >= 2 and text[0]['baseline'] > before[0]['baseline'] + PITCH
    assert text[0]['baseline'] - text[0]['size'] > head[-1]['baseline']
    assert not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]


def test_an_empty_line_after_a_heading_makes_room_and_keeps_its_size(tmp_path):
    _, one, text1 = _title_page(tmp_path, '<h4>B. Rodzaje</h4>')
    _, two, text2 = _title_page(tmp_path, '<h4>B. Rodzaje</h4>\n\n\n')
    assert [(l['size'], l['baseline']) for l in one] == [(l['size'], l['baseline']) for l in two]
    assert text2[0]['baseline'] > text1[0]['baseline'] + PITCH


def test_whole_heading():
    assert L.whole_heading('<b><h5><c>B. Rodzaje</c></h5></b>\n') == 5
    assert L.whole_heading('<h2>A</h2>\n<h2>B</h2>') == 2
    assert not L.whole_heading('Wstęp <h5>B</h5>') and not L.whole_heading('<h2>A</h2><h3>B</h3>') and not L.whole_heading('B')


# ---------------------------------------------------------------- footnotes
def _note_page(space=30.0, number=None, role='paragraph', first='1) Vgl. Krause'):
    """Ten lines of text and two notes, ``space`` from the last line of the text to the first of the notes."""
    body = _para('b1', 'u1', 10, 40, 560, 100, last_short=False)
    top, out = 100 + 9 * PITCH + space, [body]
    for k, u in enumerate(('n1', 'n2')):
        y = top + k * 34
        lines = [dict(ln, bbox=[40, y + i * 17, 560, y + i * 17 + 12], glyph_height_px=12.5)
                 for i, ln in enumerate(_lines(2, 40, 560, y, last_short=False))]
        lines[0]['text'] = first if k == 0 else '2) Schier, B., Kultur'
        out.append({'block_id': u, 'kind': 'text', 'role': role, 'unit_id': u, 'line_count': 2, 'bbox': [40, y, 560, y + 29], 'lines': lines,
                    'typography': {'glyph_height_px': 12.5, 'line_pitch_px': 17.0, 'alignment': 'justified', 'uppercase_ratio': 0.0,
                                   'relative_size': 0.92, 'first_line_indent_px': 0.0}})
    if number:
        out.append({'block_id': 'no', 'kind': 'text', 'role': 'paragraph', 'unit_id': None, 'line_count': 1, 'bbox': [40, number, 56, number + 12],
                    'lines': [{'bbox': [40, number, 56, number + 12], 'text': '18', 'glyph_height_px': 12}],
                    'typography': {'glyph_height_px': 12.0, 'uppercase_ratio': 0.0, 'alignment': 'left'}})
    return out


def _note_plan(tmp_path, found, **settings):
    tr = {'units': {'u1': {'pl': _pl(560)}, 'n1': {'pl': '1 Zob. Krause, Laubenhäuser.'}, 'n2': {'pl': '2 Schier, Kultur.'}}}
    plan = L.make_plan(_doc(tmp_path, [found]), tr, _fonts(), settings)
    ln = plan['pages'][0]['lines']
    last = max(l['baseline'] for l in ln if l['unit'] == 'u1')
    return plan, [next(l for l in ln if l['unit'] == u) for u in ('n1', 'n2')], last


def test_notes_taken_for_paragraphs_do_not_flow_with_the_text(tmp_path):
    plan, notes, _ = _note_plan(tmp_path, _note_page())
    assert plan['report']['notes_found'] == ['n1', 'n2']
    assert [n['role'] for n in notes] == ['footnote_or_footer'] * 2 and [n['block'] for n in notes] == ['n1', 'n2']
    assert all(n['size'] < next(l['size'] for l in plan['pages'][0]['lines'] if l['unit'] == 'u1') for n in notes)


def test_half_a_line_above_the_notes(tmp_path):
    for sub, role in (('a', 'paragraph'), ('b', 'footnote_or_footer')):       # found now, or by stage 2
        (tmp_path / sub).mkdir()
        _, notes, last = _note_plan(tmp_path / sub, _note_page(space=28.0, role=role))
        full = _para('b1', 'u1', 10, 40, 560, 100)['lines'][-1]['bbox'][1]
        assert last > full                                                    # the text reaches its last line
        assert notes[0]['baseline'] - last == pytest.approx(1.5 * PITCH, abs=0.6)
        assert notes[1]['baseline'] - notes[0]['baseline'] == pytest.approx(34, abs=1)    # the notes move together


def test_on_a_full_page_the_notes_stay_off_the_page_number(tmp_path):
    foot = 100 + 9 * PITCH + 28 + 34 + 29
    (tmp_path / 'a').mkdir(); (tmp_path / 'b').mkdir()
    _, free, last = _note_plan(tmp_path / 'a', _note_page(space=28.0, role='footnote_or_footer'))
    plan, notes, last2 = _note_plan(tmp_path / 'b', _note_page(space=28.0, role='footnote_or_footer', number=foot - 14))
    assert last2 == last and notes[0]['baseline'] < free[0]['baseline']       # less space, but no text pushed away
    assert not [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')]


def test_a_note_placed_by_hand_and_the_end_of_a_sentence_get_no_space(tmp_path):
    (tmp_path / 'a').mkdir(); (tmp_path / 'b').mkdir(); (tmp_path / 'c').mkdir()
    _, free, _ = _note_plan(tmp_path / 'a', _note_page(space=24.0, role='footnote_or_footer'))
    _, moved, _ = _note_plan(tmp_path / 'b', _note_page(space=24.0, role='footnote_or_footer'), blocks={'n1': {'dx': 0, 'dy': 1}})
    assert moved[0]['baseline'] < free[0]['baseline'] - 2
    _, rest, _ = _note_plan(tmp_path / 'c', _note_page(space=24.0, role='footnote_or_footer', first='und andere mehr'))
    assert rest[0]['baseline'] < free[0]['baseline'] - 2


def test_a_long_note_is_not_body_text(tmp_path):
    for sub, role in (('a', 'paragraph'), ('b', 'footnote_or_footer')):
        (tmp_path / sub).mkdir()
        blocks = _note_page(role=role)
        y = blocks[2]['bbox'][1]
        blocks[2]['lines'] = [dict(blocks[2]['lines'][k > 0], bbox=[40, y + k * 17, 560, y + k * 17 + 12]) for k in range(5)]
        blocks[2].update(line_count=5, bbox=[40, y, 560, y + 80])
        blocks[2]['typography']['relative_size'] = 0.95
        assert L.looks_like_body(dict(blocks[2], role='footnote_or_footer'))      # by its size alone
        plan, notes, _ = _note_plan(tmp_path / sub, blocks)
        assert notes[1]['role'] == 'footnote_or_footer' and notes[1]['block'] == 'n2'


def test_notes_under_a_heading_keep_their_place(tmp_path):
    tops = []
    for sub, head in (('a', False), ('b', True)):
        (tmp_path / sub).mkdir()
        blocks = _note_page(space=26.0, role='footnote_or_footer')
        if head:
            last = blocks[0]['lines'].pop()
            blocks[0].update(line_count=9, bbox=[40, 100, 560, last['bbox'][1] - 8])
            blocks.insert(1, dict(blocks[0], block_id='h', unit_id='h', role='heading', line_count=1, bbox=[40] + last['bbox'][1:2] + [200] + last['bbox'][3:],
                                  lines=[dict(last, bbox=[40, last['bbox'][1], 200, last['bbox'][3]], text='SCHRIFTTUM')]))
        tr = {'units': {'u1': {'pl': _pl(400)}, 'h': {'pl': 'LITERATURA'}, 'n1': {'pl': '1 Zob. Krause.'}, 'n2': {'pl': '2 Schier.'}}}
        ln = L.make_plan(_doc(tmp_path / sub, [blocks]), tr, _fonts())['pages'][0]['lines']
        tops.append(next(l['baseline'] for l in ln if l['unit'] == 'n1'))
        assert any(l['unit'] == 'h' for l in ln) == head
    printed = 100 + 9 * PITCH + 26
    assert printed < tops[1] < printed + 14


def test_all_notes_of_a_book_have_one_size_and_a_short_one_may_use_the_column(tmp_path):
    pages, tr = [], {}
    for k, (gh, w) in enumerate([(7.0, 500), (8.4, 520), (7.6, 90)]):
        body = _para('b%d' % k, 'u%d' % k, 20, 40, 560, 100)
        note = _cap('n%d' % k, 'n%d' % k, (40, 640, 40 + w, 650), text='1) H. Aubin, Breslau', gh=gh)
        pages.append([body, dict(note, role='footnote_or_footer')])
        tr['u%d' % k], tr['n%d' % k] = {'pl': _pl(1000)}, {'pl': '1) Zob. H. Aubin, Wrocław, tabl. 12'}
    plan = L.make_plan(_doc(tmp_path, pages), {'units': tr}, _fonts())
    notes = [[ln for ln in p['lines'] if ln['unit'][0] == 'n'] for p in plan['pages']]
    assert [len(n) for n in notes] == [1, 1, 1] and len({n[0]['size'] for n in notes}) == 1


def test_a_short_word_marked_by_hand_is_no_noise():
    von = {'kind': 'text', 'text': 'von', 'bbox': [461, 514, 501, 534], 'typography': {'glyph_height_px': 20.0}}
    assert L.is_noise(von) and not L.is_noise(dict(von, marked=True))
    assert not L.is_noise(dict(von, text='N', marked=True)) and L.is_noise(dict(von, text='|', marked=True))


def test_the_dark_edge_of_the_scan_is_not_drawn(tmp_path):
    """The background of the scanner under the paper of an empty page was read as "227" and kept as a picture of the original."""
    img = np.full((1000, 700, 3), 230, np.uint8)
    img[960:] = 45
    img[500:530, 100:600] = 45
    img[30:50, 300:340:4] = 30                                    # print: thin strokes
    Image.fromarray(img).save(tmp_path / 'p.png')
    def block(bid, box, **k):
        return dict({'block_id': bid, 'kind': 'text', 'role': 'paragraph', 'bbox': box, 'text': '227', 'line_count': 1,
                     'translation_status': 'exclude', 'lines': [{'text': '227', 'bbox': box}],
                     'typography': {'glyph_height_px': 20.0}}, **k)
    blocks = [block('strip', [100, 955, 600, 985]), block('middle', [100, 500, 600, 530]), block('print', [300, 30, 340, 50])]
    page = {'page': 1, 'width': 700, 'height': 1000, 'image': 'p.png', 'layout': {}, 'blocks': blocks}
    doc = {'_dir': str(tmp_path), 'pages': [page], 'units': []}
    assert [L.off_paper(doc, page, b) for b in blocks] == [True, False, False]
    assert not L.off_paper(doc, page, block('m', [100, 955, 600, 985], marked=True))
    assert not L.off_paper(doc, page, block('t', [100, 955, 600, 985], translation_status='translate'))
    plan = L.make_plan(doc, {'units': {}}, Fonts())
    assert plan['pages'][0]['dropped'] == ['strip'] and sorted(plan['pages'][0]['keep']) == ['middle', 'print']
    assert R._reference_box(dict(page, blocks=blocks[:1]), doc) is None
    assert not L.off_paper(dict(doc, _dir=str(tmp_path / 'gone')), page, blocks[0])      # no picture: kept as before
