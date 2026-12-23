"""Tables of contents: recognition, entries, the document model and the layout (contents.py)."""
import numpy as np
import pytest
from PIL import Image, ImageDraw

import contents as C
import docmodel
import layout
import render
import stage4

ENTRIES = [('Vorwort', '7'), ('Einführung in das Land', '9'), ('Die großen Gutshöfe', '13'), ('Die Herrenhäuser', '67'),
           ('Der Kultbau', '113'), ('Die alten Siedlungen', '139')]
RIGHT = 560


def _page(rows, dots=True, size=20, heading='Inhalt'):
    """A drawn contents page: ``rows`` = [(x, text, number or None)] -> (rgb, {y of a number: number})."""
    img = Image.new('RGB', (700, 1000), (238, 230, 205))
    d = ImageDraw.Draw(img)
    f = render.Fonts().get('regular', size)
    if heading:
        d.text((310, 90), heading, font=render.Fonts().get('regular', 34), fill=(30, 30, 30), anchor='ls')
    where = {}
    for i, (x, text, num) in enumerate(rows):
        y = 180 + 34 * i
        d.text((x, y), text, font=f, fill=(30, 30, 30), anchor='ls')
        if num:
            d.text((RIGHT, y), num, font=f, fill=(30, 30, 30), anchor='rs')
            where[y] = num
            if dots:
                for gx in range(int(x + f.getlength(text)) + 14, int(RIGHT - f.getlength(num)) - 10, 12):
                    d.rectangle((gx, y - 2, gx + 1, y - 1), fill=(30, 30, 30))
    return np.array(img), where


@pytest.fixture
def read(monkeypatch):
    """Numbers are "read" from the known positions: the tests check the geometry, not Tesseract."""
    def use(where):
        def ocr(page, hires, f, box, lang, config, scale=2.5):
            return next((n for y, n in where.items() if abs(y - box[3]) <= 6), 'Wort')
        monkeypatch.setattr(C, '_ocr', ocr)
    return use


def _detect(rows, read, **kw):
    page, where = _page(rows, **kw)
    read(where)
    return page, C.detect(page, 'P', (65, 65, 65, 65))


def test_entries_and_numbers(read):
    _, c = _detect([(100, t, n) for t, n in ENTRIES], read)
    assert c is not None
    assert [e['number']['text'] for e in c['entries'] if e['number']] == [n for _, n in ENTRIES]
    head = c['entries'][0]
    assert head['kind'] == 'heading' and head['centred'] and head['number'] is None
    assert all(e['leader'] for e in c['entries'][1:]) and 11 <= c['dot_pitch'] <= 13


def test_contents_without_dots(read):
    _, c = _detect([(100, t, n) for t, n in ENTRIES], read, dots=False)
    assert c and sum(e['number'] is not None for e in c['entries']) == 6 and not any(e['leader'] for e in c['entries'])


def test_title_over_two_lines_is_one_entry(read):
    rows = [(100, t, n) for t, n in ENTRIES[:3]] + [(100, 'Der lange Titel eines Kapitels', None), (120, 'von zwei Zeilen', '67')] \
        + [(100, t, n) for t, n in ENTRIES[4:]]
    _, c = _detect(rows, read)
    two = [e for e in c['entries'] if len(e['lines']) == 2]
    assert len(two) == 1 and two[0]['number']['text'] == '67'


def test_running_text_is_no_contents(read):
    line = 'Die Kirche wurde im Jahre 1230 gebaut und'
    page, where = _page([(100, line, None)] * 20, heading=None)
    read(where)
    assert C.detect(page, 'P', (65, 65, 65, 65)) is None


def test_a_column_that_is_not_numbers_or_does_not_rise(read):
    page, where = _page([(100, t, n) for t, n in ENTRIES])
    read({})
    assert C.detect(page, 'P', (65, 65, 65, 65)) is None
    read(dict(zip(where, ['90', '80', '70', '60', '50', '40'])))
    assert C.detect(page, 'P', (65, 65, 65, 65)) is None


def test_as_number():
    assert C.as_number('23') == 23 and C.as_number(' 1O1.') == 101 and C.as_number('11-15') == 11
    assert C.as_number('Seite') is None and C.as_number('') is None


def test_clean_line():
    assert C.clean_line('Vorwort . . .', True) == 'Vorwort'
    assert C.clean_line('Nachweis S.', True) == 'Nachweis S.'
    assert C.clean_line('Vorwort .', False) == 'Vorwort .'
    assert C.clean_line('I N H A L T', False) == 'INHALT'


def test_tighten_only_letter_spaced_lines():
    f = render.Fonts().get('regular', 30)
    def crop(text):
        im = Image.new('L', (int(f.getlength(text)) + 20, 44), 235)
        ImageDraw.Draw(im).text((10, 34), text, font=f, fill=20, anchor='ls')
        return np.array(im)
    assert C.tighten(crop('INHALTSVERZEICHNIS')) is None
    wide = crop('I   N   H   A   L   T')
    assert C.tighten(wide).shape[1] < .7 * wide.shape[1]


def test_pictures(read):
    _, c = _detect([(100, t, n) for t, n in ENTRIES], read)
    n = len(c['entries'])
    whole, apart, over_heading = {'bbox': [90, 150, 580, 370]}, {'bbox': [100, 700, 300, 900]}, {'bbox': [280, 50, 460, 110]}
    assert C.share_with_pictures(c, [whole, apart]) == [apart] and len(c['entries']) == n
    assert C.share_with_pictures(c, [over_heading]) == [over_heading] and len(c['entries']) == n - 1


def _document(tmp_path, read, texts):
    """The drawn page through stage 2's reading (with the known texts), stage 4 and the document model."""
    page, c = _detect([(100, t, n) for t, n in ENTRIES], read)
    known = iter(texts)

    def ocr(b, psm):
        t = next(known)
        return [{'bbox': b, 'text': t, 'glyph_height': 14.0, 'words': [{'text': w, 'bbox': b, 'conf': 90.0} for w in t.split()]}]
    regs, body = C.read_entries(c, ocr)
    for i, r in enumerate(regs, 1):
        r.update(object_id='s1-p1-reg-%d' % i, translation_status='translate')
    pg = {'page': 1, 'side': 'P', 'x_offset': 0, 'width': 700, 'height': 1000, 'regions': regs, 'illustrations': [],
          'page_type': 'contents', 'page_numbers': c['numbers'], 'estimated_body_glyph_height': body, 'input_index': 1}
    stage4.link_pages([pg])
    units = stage4.build_units([pg])
    (tmp_path / 'pages').mkdir()
    Image.fromarray(page).save(tmp_path / 'pages' / 'p.png')
    m = docmodel.build_page(pg, 'pages/p.png', page, tmp_path / 'figures', {o: u['unit_id'] for u in units for o in u['source_object_ids']})
    return {'pages': [m], 'units': units, '_dir': str(tmp_path)}


def test_document_and_layout(tmp_path, read):
    doc = _document(tmp_path, read, ['Inhalt'] + [t for t, _ in ENTRIES])
    page = doc['pages'][0]
    assert page['type'] == 'contents'
    entries = [b for b in page['blocks'] if b['role'] == 'contents_entry']
    assert [b['page_ref']['text'] for b in entries] == [n for _, n in ENTRIES]
    assert sum(b['role'] == 'page_ref' for b in page['blocks']) == 6
    assert not any(b['role'] in ('page_mark', 'rule') for b in page['blocks'])          # dots and numbers are no marks
    pl = {u['unit_id']: {'source': u['text'], 'pl': 'Wielkie folwarki i dwory' if 'Guts' in u['text'] else 'Wstęp'} for u in doc['units']}
    plan = layout.make_plan(doc, {'units': pl}, render.Fonts())
    pp = plan['pages'][0]
    assert not plan['report']['checks']
    assert len(pp['dots']) == 6
    for row in pp['dots']:
        b = next(b for b in entries if b['block_id'] == row['block'])
        end = max(ln['x'] + ln['width'] for ln in pp['lines'] if ln['block'] == row['block'])
        assert row['at'][0][0] > end and row['at'][-1][0] < b['page_ref']['bbox'][0]
    assert len({ln['size'] for ln in pp['lines'] if ln['role'] == 'contents_entry'}) == 1          # one size
    for bg in ('paper', 'scan'):
        img, _ = render.draw_page(doc, plan, 0, background=bg, resolution='work')
        x, y = pp['dots'][0]['at'][3]
        near = np.asarray(img.convert('L'))[int(y) - 3:int(y) + 2, int(x) - 2:int(x) + 3]
        assert near.min() < 170


def test_a_short_entry_with_a_number_is_not_noise():
    r = lambda **k: dict({'type': 'contents_entry', 'bbox': [0, 0, 50, 12], 'text': 'Au', 'translation_status': 'translate',
                          'lines': [{'bbox': [0, 0, 50, 12], 'text': 'Au', 'words': [{'text': 'Au', 'conf': 20.0}]}]}, **k)
    page = {'page': 1, 'regions': [r(page_ref={'text': '5'}), r()]}
    stage4.mark_noise(page)
    assert [x['translation_status'] for x in page['regions']] == ['translate', 'exclude']


def test_fewer_lines_keep_the_row_of_the_number(tmp_path):
    lines = [{'bbox': [100, y, 400, y + 16], 'text': 'Ein langer Titel eines Kapitels', 'glyph_height_px': 14} for y in (100, 130)]
    b = {'block_id': 'b', 'kind': 'text', 'role': 'contents_entry', 'bbox': [100, 100, 400, 146], 'line_count': 2, 'unit_id': 'u',
         'lines': lines, 'anchor': 'left', 'page_ref': {'bbox': [540, 130, 560, 146], 'text': '9', 'value': 9},
         'leader': {'bbox': [405, 130, 538, 148], 'pitch': 12.0},
         'typography': {'glyph_height_px': 14, 'line_pitch_px': 30, 'uppercase_ratio': 0.0, 'alignment': 'left'}}
    doc = {'pages': [{'page': 1, 'width': 700, 'height': 1000, 'type': 'contents', 'blocks': [b],
                      'layout': {'columns': [{'left': 100, 'right': 534}]}}]}
    plan = layout.make_plan(doc, {'units': {'u': {'source': 'x', 'pl': 'Krótki tytuł'}}}, render.Fonts())
    ln, = plan['pages'][0]['lines']
    assert 138 <= ln['baseline'] <= 150
