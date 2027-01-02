"""Pages with a layout of their own: two columns, blocks of neighbouring pages, and their layout (nonstandard.py, listflow.py)."""
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

import added
import contents as C
import layout
import nonstandard as N
import render
import spreads
import version
import versio

LEFT = [('Arnsdorf', '47'), ('Bautzen', '146'), ('Berzdorf', '45'), ('Bunzlau', '109'), ('Drehsa', '56'), ('Ebersbach', '34'), ('Florsdorf', '61')]
RIGHT = [('Lomnitz', '28'), ('Ludwigsdorf', '55, 56'), ('Marklissa', '90'), ('Melaune', '48'), ('Nieda', '30'), ('Ostritz', '112'), ('Penzig', '68')]
INK = (30, 30, 30)


def _two(left=LEFT, right=RIGHT, dots=True):
    """A drawn page with a title and two columns -> (rgb, {(column, y): number})."""
    img = Image.new('RGB', (1000, 1000), (238, 230, 205))
    d, f, where = ImageDraw.Draw(img), render.Fonts().get('regular', 20), {}
    d.text((500, 120), 'Inhaltsverzeichnis der Orte', font=render.Fonts().get('regular', 34), fill=INK, anchor='ms')
    for c, (x, end, rows) in enumerate(((100, 460, left), (560, 900, right))):
        for i, (name, num) in enumerate(rows):
            y = 200 + 34 * i
            d.text((x, y), name, font=f, fill=INK, anchor='ls')
            d.text((end, y), num, font=f, fill=INK, anchor='rs')
            where[c, y] = num
            for gx in range(int(x + f.getlength(name)) + 14, int(end - f.getlength(num)) - 10, 12) if dots else ():
                d.rectangle((gx, y - 2, gx + 1, y - 1), fill=INK)
    return np.array(img), where


@pytest.fixture
def read(monkeypatch):
    def use(where):
        monkeypatch.setattr(C, '_ocr', lambda page, hires, f, box, lang, config, scale=2.5: next(
            (n for (c, y), n in where.items() if abs(y - box[3]) <= 8 and (box[0] > 500) == bool(c)), 'Wort'))
    return use


def test_two_columns_in_the_order_of_the_alphabet(read):
    page, where = _two()
    read(where)
    got = N.detect(page, 'P', (65,) * 4)
    assert got['class'] == 'contents-2' and len(got['numbers']) == 14 and len(got['columns']) == 2
    ents = [e for e in got['entries'] if e['number']]
    assert [e['number']['text'] for e in ents] == [n for _, n in LEFT + RIGHT] and [e['column'] for e in ents] == [0] * 7 + [1] * 7
    assert all(e['leader'] for e in ents)
    two = next(e for e in ents if e['number']['text'] == '55, 56')          # both numbers in one box
    assert two['number']['bbox'][2] - two['number']['bbox'][0] > 40
    title = [e for e in got['entries'] if e['kind'] == 'heading']
    assert len(title) == 1 and 'column' not in title[0]
    assert N.leftovers(page, got, (65,) * 4) == []                         # everything has its place


def test_without_dots_the_numbers_must_rise(read):
    page, where = _two(dots=False)
    read(where)
    assert N.detect(page, 'P', (65,) * 4) is None


def test_print_that_belongs_to_nothing_is_read_or_reported(read):
    page, where = _two()
    img = Image.fromarray(page)
    ImageDraw.Draw(img).text((100, 700), 'Nachtrag siehe unten', font=render.Fonts().get('regular', 20), fill=INK, anchor='ls')
    read(where)
    got = N.detect(np.array(img), 'P', (65,) * 4)
    got['entries'] = [e for e in got['entries'] if e['lines'][0][1] < 600]
    left = N.leftovers(np.array(img), got, (65,) * 4)
    assert left and min(b[1] for b in left) > 670
    word = lambda t, c: [{'text': t, 'bbox': left[0], 'words': [{'text': t, 'bbox': left[0], 'conf': c}]}]
    assert len(N.read_left(left, lambda b, psm: word('Nachtrag', 90), 14)[0]) == 1
    assert len(N.read_left(left, lambda b, psm: word('e-i', 20), 14)[1]) == 1
    assert N.read_left(left, lambda b, psm: word('162', 90), 14) == ([], [])      # the page number: kept as a picture elsewhere


def test_several_numbers_of_one_entry():
    assert [C.as_number(t) for t in ('49, 50', '146 bis einschließlich 152', '136, 137, 138, 139', '5 ff.', 'Seite', '12 Uhr')] == [49, 146, 136, 5, None, None]
    assert C._falls('420, 191') and not C._falls('120, 121, 122')


# ---------------------------------------------------------------- the layout of a block
LONG = 'Bardzo długa droga przez las i przełęcz do starego schroniska pod szczytem'


def _pages(rows, count=1, long=(), columns=((100, 534),), side='', height=1000):
    """``count`` contents pages with ``rows`` rows in each column; ``long``: (page, column, row) of entries that need a second line."""
    pages, units = [], {}
    for p in range(count):
        blocks = []
        for c, (x, end) in enumerate(columns):
            for i in range(rows):
                y, k = 100 + 23 * i, '%d-%d-%d' % (p, c, i)
                blocks.append({'block_id': 'b' + k, 'kind': 'text', 'role': 'contents_entry', 'bbox': [x, y, x + 230, y + 18], 'line_count': 1, 'unit_id': 'u' + k,
                               'lines': [{'bbox': [x, y, x + 230, y + 18], 'text': 'Der Weg zur Baude', 'glyph_height_px': 18}], 'anchor': 'left',
                               'page_ref': {'bbox': [end + 8, y + 2, end + 22, y + 16], 'text': '9', 'value': 9}, 'leader': {'bbox': [x + 235, y, end + 4, y + 18], 'pitch': 12.0},
                               'typography': {'glyph_height_px': 18, 'line_pitch_px': None, 'uppercase_ratio': 0.0, 'alignment': 'left'},
                               **({'column': c} if len(columns) > 1 else {})})
                box = [end + 6, y, end + 24, y + 18]
                blocks.append({'block_id': 'n' + k, 'kind': 'graphic', 'role': 'page_ref', 'bbox': box, 'crop_bbox': box})
                units['u' + k] = {'source': 'Der Weg zur Baude', 'pl': LONG if (p, c, i) in long else 'Droga do schroniska'}
        pages.append({'page': p + 1, 'side': side, 'width': 700 if len(columns) == 1 else 1200, 'height': height, 'type': 'contents', 'blocks': blocks,
                      'layout': {'columns': [{'left': a, 'right': b} for a, b in columns], 'text_area': [100, 100, 560, 900], 'paper_color_rgb': [240, 235, 220]}})
    return {'pages': pages}, {'units': units}


def _units(lines):
    return sorted({ln['unit'] for ln in lines}, key=lambda u: [int(v) for v in u[1:].split('-')])


def _clean(plan):
    return [c for c in plan['report']['checks'] if c['kind'] in ('collision', 'overflow')] == []


def test_pages_where_all_fits_are_not_touched():
    doc, tr = _pages(5, 2)
    plan = layout.make_plan(doc, tr, render.Fonts())
    assert not plan['added'] and not any(k in pp for pp in plan['pages'] for k in ('refs', 'moved', 'marks', 'away', 'grown', 'leaders'))


def test_a_little_less_distance_before_a_row_leaves_its_page():
    doc, tr = _pages(36, 1, long={(0, 0, 3), (0, 0, 4)})
    plan = layout.make_plan(doc, tr, render.Fonts())
    rows = [next(ln['baseline'] for ln in plan['pages'][0]['lines'] if ln['unit'] == 'u0-0-%d' % i) for i in range(10, 36)]
    step = np.diff(rows)
    assert not plan['added'] and _clean(plan) and 21 < step.min() and step.max() < 23.1


def test_a_row_below_a_picture_does_not_go_up_into_it():
    doc, tr = _pages(36, 1, long={(0, 0, 8), (0, 0, 9)})
    page = doc['pages'][0]
    for b in page['blocks']:
        if int(b['block_id'].split('-')[-1]) < 5:
            for d in [b, *b.get('lines', []), b.get('leader'), b.get('page_ref')]:
                for k in ('bbox', 'crop_bbox'):
                    if d and k in d:
                        x1, y1, x2, y2 = d[k]
                        d[k] = [x1, y1 - 40, x2, y2 - 40]
    page['blocks'].append({'block_id': 'orn', 'kind': 'figure', 'role': 'illustration', 'bbox': [250, 178, 350, 192], 'crop_bbox': [250, 178, 350, 192]})
    plan = layout.make_plan(doc, tr, render.Fonts())
    first = next(ln for ln in plan['pages'][0]['lines'] if ln['unit'] == 'u0-0-5')
    assert first['baseline'] >= 225 and not [w for w in plan['report']['warnings'] if 'orn' in w]


def test_a_full_page_runs_on_into_the_next_of_its_block():
    doc, tr = _pages(36, 2, long={(0, 0, i) for i in range(3, 9)})
    doc['pages'][1]['blocks'] = [b for b in doc['pages'][1]['blocks'] if int(b['block_id'].split('-')[-1]) < 6]
    plan = layout.make_plan(doc, tr, render.Fonts())
    one, two = plan['pages']
    gone = [u for u in _units(two['lines']) if u.startswith('u0')]
    assert gone and gone[-1] == 'u0-0-35' and _units(one['lines'])[-1] == 'u0-0-%d' % (35 - len(gone))
    assert one['away'] == ['n' + u[1:] for u in gone] and [m['block'] for m in two['marks']] == one['away']       # each with its number
    top = {u: min(ln['baseline'] for ln in two['lines'] if ln['unit'] == u) for u in _units(two['lines'])}
    assert list(top.values()) == sorted(top.values()) and _clean(plan) and not plan['added']
    size = {round(ln['size'], 2) for pp in plan['pages'] for ln in pp['lines']}
    assert len(size) == 1                                                  # one size in the whole block


def test_what_has_no_place_in_the_block_stands_on_an_added_page(tmp_path):
    long = {(0, c, i) for c in (0, 1) for i in range(0, 12)}
    doc, tr = _pages(34, 1, long=long, columns=((100, 534), (640, 1074)))
    plan = layout.make_plan(doc, tr, render.Fonts())
    sheet = plan['added'][0]
    last = _units(sheet['lines'])
    assert last[-1] == 'u0-1-33' and len(sheet['marks']) == len(last) == len(sheet['dots']) and _clean(plan)
    drawn = _units(plan['pages'][0]['lines']) + last
    assert sorted(drawn) == sorted(tr['units'])                            # nothing lost, nothing twice
    second = [ln for ln in plan['pages'][0]['lines'] if ln['x'] > 600]
    assert any(ln['unit'].startswith('u0-0') for ln in second)            # the first column ran on into the second
    img = added.draw(doc, plan, sheet, render.Fonts(), INK, 1.0)
    assert img.size == (1200, 1000) and (np.asarray(img.convert('L')) < 100).sum() > 500
    none = layout.make_plan(doc, tr, render.Fonts(), {'added_pages': 'none'})
    assert not none['added'] and any(c['kind'] == 'overflow' for c in none['report']['checks'])


def test_blocks_of_neighbouring_pages():
    kinds = ['contents', 'contents', None, 'contents', 'picture']
    assert N.runs([{'type': k} if k else {} for k in kinds]) == [[0, 1], [3]]


# ---------------------------------------------------------------- neighbours and finished books
def test_a_page_beside_a_contents_page_is_looked_at_again(tmp_path, monkeypatch):
    from pathlib import Path
    def stage1(stem, *types):
        d = tmp_path / 'stages' / stem / 's1'
        d.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (20, 20)).save(d / 'p.png')
        (d / 'page_structure.json').write_text(json.dumps({'pages': [dict({'side': s, 'page_image': 'p.png', 'ignore_margins': [0] * 4}, **({'page_type': t} if t else {}))
                                                                     for s, t in zip('LR', types)]}))
    stage1('1', None, 'contents'); stage1('2', None, None); stage1('3', None, None)
    asked, again = [], []
    monkeypatch.setattr(N, 'like_neighbour', lambda *a: asked.append(a[1]) or len(asked) == 2)      # 1 L: no, 2 L: yes, 2 R: no
    def read(tiff, types):
        again.append((tiff.stem, types))
        stage1(tiff.stem, 'contents', None)
    book = [Path('1.tif'), Path('2.tif'), Path('3.tif')]
    versio.look_at_neighbours(book, {}, tmp_path, 'deu', read, set())
    assert asked == [] and again == []                                    # finished before this run: kept
    versio.look_at_neighbours(book, {}, tmp_path, 'deu', read, {'1', '2', '3'})
    assert asked == ['L', 'L', 'R'] and again == [('2', {'L': 'contents'})]
    versio.look_at_neighbours(book, {}, tmp_path, 'deu', read, {'1', '2', '3'})
    assert len(asked) == 3                                                # asked once
    stage1('3', 'contents', None)
    versio.look_at_neighbours(book, {'3': {'page_type': {'R': 'text'}}}, tmp_path, 'deu', read, {'1', '2', '3'})
    assert len(asked) == 3                                                # set by hand: left alone
    versio.look_at_neighbours(book, {'3': {'areas': [{'kind': 'text', 'box': [.6, .1, .9, .3]}]}}, tmp_path, 'deu', read, {'1', '2', '3'})
    assert len(asked) == 3                                                # so is a page with areas drawn by hand
    versio.look_at_neighbours(book, {'3': {'areas': [{'kind': 'text', 'box': [.1, .1, .4, .3]}]}}, tmp_path, 'deu', read, {'1', '2', '3'})
    assert len(asked) == 4                                                # (they are on the other page)


def test_a_finished_scan_with_an_unread_list_is_offered(tmp_path):
    def page(scan, texts, **more):
        return dict({'source_tiff': scan + '.tif', 'blocks': [{'kind': 'text', 'lines': [{'text': t}]} for t in texts]}, **more)
    rows = ['Ort %d' % i for i in range(30)]
    doc = {'pages': [page('1', rows), page('2', ['Inhaltsverzeichnis'] + ['lll', 'gg'] * 12), page('3', rows[:5]), page('5', ['ein Satz'] * 30), page('4', rows, type='contents')]}
    assert N.suspects(doc) == {'1', '2'}
    (tmp_path / 'document.json').write_text(json.dumps(doc))
    for s, v in (('1', '0.177'), ('2', '0.178')):
        (tmp_path / 'stages' / s / 's3').mkdir(parents=True)
        (tmp_path / 'stages' / s / 's3' / 'page_structure_stage3.json').write_text('{}')
        (tmp_path / 'stages' / s / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': v, 'fraktur_words': True}))
    assert spreads.outdated_why(tmp_path, ['1', '2']) == {'1': 'list'}


def test_only_a_page_that_is_a_list_goes_on_with_the_one_beside_it(read):
    def page(rows, text=0, numbers=(), turn=0):
        img = Image.new('RGB', (1000, 1000), (238, 230, 205))
        d, f, where = ImageDraw.Draw(img), render.Fonts().get('regular', 20), {}
        for i, (name, num) in enumerate(rows):
            d.text((200, 150 + 34 * i), name, font=f, fill=INK, anchor='ls')
            d.text((800, 150 + 34 * i), num, font=f, fill=INK, anchor='rs')
            where[1, 150 + 34 * i] = num
            for x in range(380, 760, 12):
                d.rectangle((x, 148 + 34 * i, x + 1, 149 + 34 * i), fill=INK)
        for i in range(text):
            d.text((200, 500 + 30 * i), 'Von hier aus geht der alte Weg am Bach entlang hinab', font=f, fill=INK, anchor='ls')
        for y, num in numbers:                                      # bits of print at the edge, without a word beside them
            d.text((800, y), num, font=f, fill=INK, anchor='rs')
            where[1, y] = num
        read(where)
        return N.like_neighbour(np.array(img.rotate(turn, fillcolor=(238, 230, 205))), 'P', (65,) * 4)
    end = [('Register der Orte', '158'), ('Register der Namen', '164')]
    assert page(end)
    assert not page(end, turn=3)                                    # crooked: its rows run into each other
    assert not page(end, text=12)                                   # running text
    assert not page([], text=3, numbers=[(200, '5'), (240, '6'), (280, '8'), (320, '9')])


def test_a_drawing_is_left_out_of_the_search(read):
    page, where = _two()
    img = Image.fromarray(page)
    d = ImageDraw.Draw(img)
    for i in range(60):                                             # hatching that hangs together, with loose strokes as high as figures
        d.line((120 + 5 * i, 560, 100 + 5 * i, 880), fill=INK, width=2)
        d.line((120 + 5 * i, 890, 118 + 5 * i, 904), fill=INK, width=2)
    d.rectangle((90, 540, 440, 910), outline=INK, width=3)
    drawn, text = [88, 538, 443, 913], [95, 180, 470, 420]
    gray = np.array(img.convert('L'))
    assert not N.may_be_print(gray, drawn) and N.may_be_print(gray, text)
    shade = np.ones(gray.shape)
    shade[:, 95:470] = np.linspace(1, .78, 375)                     # a grey corner: less bare paper, and still nothing but letters
    grey = (gray * shade).astype(np.uint8)
    assert (grey[180:420, 95:470] > 184).mean() < .9 and N.may_be_print(grey, text) and not N.may_be_print(grey, drawn)
    assert N.may_be_print(gray, [400, 285, 470, 345])              # two numbers and some dots: too little to tell
    clean = N.without_pictures(np.array(img), [drawn, text])
    assert (clean[545:905, 95:435] > 200).all() and (clean[180:420, 95:470] == np.array(img)[180:420, 95:470]).all()
    read(where)
    got = N.detect(np.array(img), 'P', (65,) * 4, pictures=[drawn])
    assert got['class'] == 'contents-2' and [e['number']['text'] for e in got['entries'] if e['number']] == [n for _, n in LEFT + RIGHT]
    assert all(b[3] < 530 for b in N.parts(got)) and N.leftovers(np.array(img), got, (65,) * 4, [drawn]) == []
