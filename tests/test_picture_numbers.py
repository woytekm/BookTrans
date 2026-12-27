"""The numbers of the pictures over a whole book: misread ones are put right, missing captions are reported."""
import json

import layout
import ocrfix
import picture_numbers as N
import spreads
import version


def _doc(captions, scans=True):
    """A book with a picture a page; ``captions``: the text under it, None for none."""
    pages = []
    for i, text in enumerate(captions):
        blocks = [{'block_id': 'f%d' % i, 'kind': 'figure', 'role': 'illustration', 'bbox': [100, 100, 600, 600], 'detector': 'tonal',
                   'captions': ['c%d' % i] if text else []}]
        if text:
            blocks.append({'block_id': 'c%d' % i, 'kind': 'text', 'role': 'caption', 'bbox': [100, 610, 500, 622], 'text': text,
                           'unit_id': 'u%d' % i, 'line_count': 1, 'translation_status': 'translate'})
        pages.append({'page': i + 1, 'blocks': blocks, 'source_tiff': '%04d.tif' % (i + 1 if scans else i * i)})
    return {'pages': pages, 'units': [{'unit_id': 'u%d' % i, 'text': t} for i, t in enumerate(captions) if t]}


def test_numbers_of_a_caption():
    n = lambda t: N.numbers(t) and N.numbers(t)[:2]
    assert n('Abb. 25. Speicher. Das Dach\nruht. Abb. 26 u. 27. Zwei Leimes; Abb. 28. Leimes') == ('Abb', [25, 26, 27, 28])
    assert n('Abb. 5 u. 6. Häuser in Altewalde; 7. Scheune in Karmerau; 8. Scheunen') == ('Abb', [5, 6, 7, 8])
    assert n('Tafel 3-5 Ansichten') == ('Taf', [3, 4, 5])
    assert n('29 GEORG HONDORF 30 KASPAR KORTNER') == ('', [29, 30])
    assert n('34 (LU)DMILIANNA PACZENSKIN + 1655') == ('', [34])
    assert n('27 JOHANN VON POSADOWSKY 1520') == ('', [27])
    assert N.numbers('b 5\nAbb. 2. Holzverbände') == ('Abb', [2], 9)
    assert n('POLITZ, WESTPORTAL') is None and n('1408') is None


def test_a_number_out_of_order_where_one_is_missing_was_misread():
    names = ['%d KIRCHE IN NEISSE' % i for i in (1, 2, 5, 4, 5, 6, 7)]
    got = N.survey(_doc(names))
    assert [(r['unit'], r['before'], r['after']) for r in got['repairs']] == [('u2', '5', '3')] and not got['missing']
    # nothing is changed when the digits do not fit, when two are missing, or in a book without an order
    assert N.survey(_doc(['%d KIRCHE' % i for i in (1, 2, 58, 4, 5, 6, 7)]))['repairs'] == []
    assert N.survey(_doc(['%d KIRCHE' % i for i in (1, 2, 9, 5, 6, 7, 8)]))['repairs'] == []
    assert N.survey(_doc(['%d KIRCHE' % i for i in (7, 2, 9, 1, 6, 3, 8)])) == {'repairs': [], 'missing': []}
    assert N.survey(_doc(['1 KIRCHE', '3 KIRCHE'])) == {'repairs': [], 'missing': []}


def test_the_ocr_correction_puts_the_number_right():
    class Same:
        def process(self, text, uid, res):
            return text, [], []
    doc = _doc(['%d KIRCHE IN NEISSE' % i for i in (1, 2, 5, 4, 5, 6)])
    cors, _ = ocrfix.run(doc, Same())
    u = doc['units'][2]
    assert u['text'] == '3 KIRCHE IN NEISSE' and u['text_raw'].startswith('5 ')
    assert cors == [{'unit': 'u2', 'offset': 0, 'before': '5', 'after': '3', 'rule': 'picture_number', 'cost': 0.0}]


def test_pictures_without_captions_and_gaps_are_reported():
    names = ['%d KIRCHE' % i for i in range(1, 11)]
    doc = _doc([None] + names[:3] + [None] + names[4:7] + ['POLITZ, PORTAL'] + names[8:])
    got = [(c['page'], c['block'], c['detail']) for c in N.checks(doc)]
    assert got == [(5, 'f4', 'picture without a caption (missing about here: 4)'), (9, 'c8', 'caption without a number: 8 is missing here')]
    assert N.suspects(doc) == {'0005'}                              # the picture on the title page needs none
    # a picture beside one with its caption counts only where a number is missing
    doc = _doc(names)
    doc['pages'][3]['blocks'].append(dict(doc['pages'][3]['blocks'][0], block_id='g', bbox=[620, 100, 900, 600], captions=[]))
    assert N.checks(doc) == []
    doc['pages'][4]['blocks'][1]['text'] = '6 KIRCHE'
    for i in range(5, 10):
        doc['pages'][i]['blocks'][1]['text'] = '%d KIRCHE' % (i + 2)
    assert [(c['page'], c['block']) for c in N.checks(doc)] == [(4, 'g')]
    # a book without captions, and a number on a scan that is missing
    assert N.checks(_doc([None] * 9 + ['1 KIRCHE'])) == []
    gone = _doc(names[:4] + names[5:])
    for i, p in enumerate(gone['pages']):
        p['source_tiff'] = '%04d.tif' % (i + 1 + (3 if i >= 4 else 0))
    assert N.checks(gone) == []


def test_only_scans_with_such_a_picture_are_offered_again(tmp_path):
    doc = _doc(['%d KIRCHE' % i if i != 4 else None for i in range(1, 9)])
    (tmp_path / 'document.json').write_text(json.dumps(doc), encoding='utf-8')
    stems = ['%04d' % i for i in range(1, 9)]
    for s in stems:
        st = tmp_path / 'stages' / s
        (st / 's3').mkdir(parents=True)
        (st / 's3' / 'page_structure_stage3.json').write_text('{}')
        (st / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': '0.126', 'fraktur_words': True}))
    assert spreads.outdated_why(tmp_path, stems) == {'0004': 'caption'}
    spreads.stamp_reading(tmp_path / 'stages' / '0004')
    assert spreads.outdated_why(tmp_path, stems) == {}              # looked at again: not offered for ever


def test_a_long_caption_on_a_page_of_pictures_stays_a_caption():
    """Four lines are the text size of a page without other text (``relative_size`` 1); running text flowed into their place."""
    def text(bid, role, lines, gh, rel, words):
        return {'block_id': bid, 'unit_id': 'u-' + bid, 'kind': 'text', 'role': role, 'bbox': [100, 610, 700, 610 + 16 * lines],
                'text': words, 'line_count': lines, 'typography': {'glyph_height_px': gh, 'relative_size': rel}}
    fig = {'block_id': 'f', 'kind': 'figure', 'role': 'illustration', 'bbox': [100, 100, 700, 600], 'captions': ['c']}
    def role_kept(words, gh):
        doc = {'pages': [{'page': 1, 'blocks': [text('p', 'paragraph', 30, 17.0, 1.0, 'Fließtext')]},
                         {'page': 2, 'blocks': [fig, text('c', 'caption', 4, gh, 1.0, words)]}]}
        assert layout.book_size(doc) == 17.0
        b = layout.with_captions(doc, set())['pages'][1]['blocks'][1]
        return b['role'] == 'caption' and not layout.looks_like_body(b)
    assert role_kept('Abb. 25. Umgebindespeicher', 13.0) and role_kept('Abb. 25. Umgebindespeicher', 17.0)
    assert role_kept('Umgebindespeicher in Schnellewalde', 13.0)            # smaller than the text of the book
    assert not role_kept('Das ehemals ruhende Dach', 17.0)                  # the text under a plate is still text
