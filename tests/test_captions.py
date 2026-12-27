"""Caption OCR helpers: the figure mask stops at a caption, caption pieces on one row are joined, the strip re-read."""
import numpy as np

import captions as C
import stage2


def _line(text, box, conf=80.0, gh=8.0, typ='caption_line'):
    return {'text': text, 'bbox': list(box), 'confidence': conf, 'glyph_height': gh, 'type': typ,
            'word_count': len(text.split()), 'words': [{'text': w, 'bbox': list(box), 'conf': conf} for w in text.split()]}


def test_mask_stops_at_a_caption_touching_the_picture():
    fig = [173, 157, 648, 499]                       # figure 177..494 plus the mask pad
    assert C.clip_mask(fig, [[168, 489, 419, 511]]) == [173, 157, 648, 488]
    assert C.clip_mask(fig, [[300, 300, 400, 320]]) == fig          # a label inside a drawing: left alone
    assert C.clip_mask([300, 100, 600, 400], [[200, 380, 296, 395]]) == [300, 100, 600, 400]   # not touching
    assert C.clip_mask([300, 100, 600, 400], [[590, 300, 700, 312]])[2] == 589                  # caption beside


def test_pieces_under_one_figure_are_joined_side_by_side_captions_are_not():
    fig = [[170, 160, 650, 494], [700, 160, 900, 494]]
    page = np.full((600, 1000, 3), 230, np.uint8)
    page[497:505, 185:240] = 40                       # letters the OCR dropped between the pieces
    page[497:505, 300:325] = 40
    lines = [_line('Br', (170, 495, 180, 503), 17), _line('U, MAR', (243, 497, 298, 503), 21),
             _line('AL DER MKCHE', (327, 497, 415, 505), 37), _line('46 OTHER', (710, 497, 800, 505)),
             _line('body text', (100, 540, 900, 552), 90, 14, 'body_line')]
    out = C.join_caption_rows(lines, fig, page)
    caps = [l for l in out if l['type'] == 'caption_line']
    assert [l['text'] for l in caps] == ['Br U, MAR AL DER MKCHE', '46 OTHER']
    assert caps[0]['bbox'] == [170, 495, 415, 505] and caps[0]['joined_from'] == ['Br', 'U, MAR', 'AL DER MKCHE']
    # two captions under one wide picture with blank paper between them stay apart
    two = [_line('38 FRIEDLAND OS', (233, 577, 459, 586)), _line('39 RITTERSWALDE', (575, 576, 802, 585))]
    assert len(C.join_caption_rows(two, [[220, 100, 820, 560]], np.full((700, 900, 3), 230, np.uint8))) == 2
    inked = np.full((700, 900, 3), 230, np.uint8)
    inked[577:586, 470:570] = 40                      # the ink between them is a label of its own, one half row lower
    label = _line('OSTWAND', (468, 580, 572, 589))
    assert len(C.join_caption_rows(two, [[220, 100, 820, 560]], inked)) == 1
    assert C._between([*two, label], *two)


def test_reocr_keeps_the_better_reading():
    page = np.full((300, 600, 3), 230, np.uint8)
    ln = _line('U, MAR AL DER MKCHE', (170, 100, 415, 110), 30)
    good = {'text': ['43', 'RAUDEN', 'OS,', 'WESTPORTAL'], 'conf': [90, 92, 91, 93],
            'left': [40, 120, 300, 400], 'top': [30] * 4, 'width': [60, 160, 80, 300], 'height': [30] * 4}
    new = C.reocr_line(ln, page, 'deu', ocr=lambda im: good)
    assert new['text'] == '43 RAUDEN OS, WESTPORTAL' and new['ocr_first']['text'] == 'U, MAR AL DER MKCHE'
    assert len(new['words']) == 4 and all(len(w['bbox']) == 4 for w in new['words'])
    bad = {'text': ['~~', 'x'], 'conf': [20, 10], 'left': [0, 10], 'top': [0, 0], 'width': [5, 5], 'height': [5, 5]}
    assert C.reocr_line(_line('43 RAUDEN OS', (170, 100, 300, 110), 88), page, 'deu', ocr=lambda im: bad)['text'] == '43 RAUDEN OS'


def test_junk_pieces_and_figure_junk():
    assert C.is_junk_caption(_line('"Bere', (0, 0, 10, 5), 17)) and not C.is_junk_caption(_line('40', (0, 0, 10, 5), 90))
    inside = _line('~#iI', (300, 300, 340, 310), 20, typ='body_line')
    assert C.drop_junk_in_figures([inside, _line('ok', (300, 300, 340, 310))], [[200, 200, 500, 500]])[0]['text'] == 'ok'


def test_mixed_case_body_size_text_beside_a_picture_is_not_a_caption():
    body = 14.0
    assert not stage2.caption_sized({'glyph_height': 14.0, 'uppercase_ratio': 0.05}, body)
    assert stage2.caption_sized({'glyph_height': 15.0, 'uppercase_ratio': 0.9}, body)       # capitals with an Ä
    assert stage2.caption_sized({'glyph_height': 10.0, 'uppercase_ratio': 0.05}, body)


def test_a_photo_edge_read_as_letters_under_the_mask_line_is_dropped():
    fig = [[255, 688, 628, 962]]
    edge = _line('IE Er EEE SE', (254, 950, 627, 967), 30, 17, 'heading_line')     # 70 % over the photo
    cap = _line('36 GROTTKAU, KATHOLISCHE PFARRKIRCHE', (153, 963, 626, 978), 90)
    body = _line('Text unter dem Bild', (150, 1000, 620, 1012), 35, 9, 'body_line')
    assert [l['text'] for l in C.drop_junk_in_figures([edge, cap, body], fig)] == [cap['text'], body['text']]


def _caps(text, box, gh, adv):
    """A line of capitals whose letters are ``adv`` px wide."""
    ln = _line(text, box, gh=gh); x = box[0]
    ln['uppercase_ratio'] = 1.0
    for w in ln['words']:
        w['bbox'] = [x, box[1], x + adv * len(w['text']), box[3]]; x += adv * len(w['text']) + 6
    return ln


def test_a_caption_measured_into_its_picture_keeps_the_size_of_its_letters():
    pic = [{'bbox': [250, 160, 840, 697]}]
    tall = _caps('10 ROSENBERG, SIPPENALTAR', (252, 692, 454, 716), 24.0, 8)
    out = stage2.check_heights([tall], pic)[0]
    assert 8 <= out['glyph_height'] <= 10 and out['glyph_height_measured'] == 24.0
    assert out['bbox'][3] == 716 and out['bbox'][1] > 697                    # clear of the picture
    text = dict(_line('ein Satz aus dem Text des Buches hier', (250, 760, 840, 774), 90, 14), uppercase_ratio=.05)
    assert stage2.classify_lines([out, text], pic, 1300)[0][0]['type'] == 'caption_line'     # was a heading
    flat = _caps('120 COSEL, GARNISONKIRCHE', (252, 700, 454, 716), 1.0, 8)
    assert 8 <= C.credible_height(flat) <= 10
    good = _caps('KREIS BEUTHEN', (252, 720, 400, 734), 14.0, 11)
    assert stage2.check_heights([good], pic)[0]['glyph_height'] == 14.0
    far = _caps('SCHMALE SCHRIFT', (252, 1000, 400, 1024), 24.0, 8)
    assert stage2.check_heights([far], pic)[0] is far                        # not at a picture: left alone


def test_a_caption_box_over_two_rows_is_cut_to_its_own_row():
    ln = _caps('KATHOLISCHE KIRCHE', (468, 624, 646, 655), 8.0, 8)
    for w in ln['words']:
        w['bbox'][1], w['bbox'][3] = 646, 655
    assert C.tighten(ln)['bbox'] == [468, 645, 646, 655]


def test_captions_lying_over_each_other_are_one():
    a = [_line('29 GEORG HONDORF', (110, 540, 467, 550)), _line('NEISSE', (308, 557, 346, 565))]
    b = [_line('+ 1580 - NEISSE', (111, 556, 192, 566))]
    c = [_line('31 HANNS PUCKLER', (486, 540, 636, 550))]
    for w, (x1, x2) in zip(b[0]['words'], ((111, 116), (120, 146), (149, 152), (154, 192))):
        w['bbox'] = [x1, 556, x2, 566]
    got = C.merge_overlapping([a, b, c])
    assert [[l['text'] for l in g] for g in got] == [['29 GEORG HONDORF', '+ 1580 - NEISSE NEISSE'], ['31 HANNS PUCKLER']]
    # a row of a legend read twice, once with a hole: each word once, from left to right
    row = [_line('c BACKHAUS o BRUNNEN', (429, 797, 804, 806)), _line('g KLEINER STOCK', (606, 797, 713, 806))]
    for ln, xs in zip(row, (((429, 433), (438, 502), (742, 746), (750, 804)), ((606, 611), (616, 665), (671, 713)))):
        for w, (x1, x2) in zip(ln['words'], xs):
            w['bbox'] = [x1, 797, x2, 806]
    assert [l['text'] for l in C.merge_overlapping([row])[0]] == ['c BACKHAUS g KLEINER STOCK o BRUNNEN']


def test_a_label_across_the_page_on_the_row_of_a_caption_is_a_caption():
    cap = dict(_line('101 CARLSRUHE OS, SCHLOSS', (263, 657, 545, 666), gh=8.5), uppercase_ratio=1.0)
    lab = dict(_line('GRUNDRISS', (779, 657, 847, 666), gh=9.0, typ='body_line'), uppercase_ratio=1.0)
    text = dict(_line('häuser von 1780', (265, 694, 846, 709), gh=14.0, typ='body_line'), uppercase_ratio=.05)
    stage2.absorb_caption_continuations([cap, lab, text], 14.0)
    assert lab['type'] == 'caption_line' and text['type'] == 'body_line'


def test_a_text_line_beside_a_picture_stays_in_its_paragraph():
    ls = [dict(_line(t, (614, 900 + 24 * i, 853, 914 + 24 * i), 90, gh, typ), uppercase_ratio=.05) for i, (t, gh, typ) in enumerate(
        [('Veranlassung des Provin-', 14.0, 'body_line'), ('genauen Untersuchung un-', 12.0, 'caption_line'),
         ('terzogen, da mit Recht ein', 14.0, 'body_line')])]
    ls.append(dict(_line('105 Teilansicht des Bildes', (614, 1010, 853, 1021), 90, 11.0), uppercase_ratio=.1))
    stage2.text_lines_among_captions(ls, 14.0)
    assert [l['type'] for l in ls] == ['body_line'] * 3 + ['caption_line']


def _page_line(text, box, gh=13.0):
    return dict(_line(text, box, gh=gh, typ='body_line'), uppercase_ratio=.1)


def test_captions_of_a_page_with_pictures_only():
    """Two photographs with a caption each and nothing else (Landbaukunst, page 30): the captions' size is not the text's size."""
    pics = [{'bbox': [511, 215, 1329, 755]}, {'bbox': [521, 805, 1329, 1352]}]
    lines = [_page_line('Abb. 16. Bauernhaus in der Gegend um Groß-Strehlitz', (637, 763, 1218, 784)),
             _page_line('Abb. 17. Scheune in Schrotholz mit typischem Schindeldach', (524, 1367, 1010, 1387)),
             _page_line('liegen der Feuersgefahr wegen weit hinter den Gehöften', (524, 1382, 1200, 1402)),
             _page_line('28', (519, 1410, 546, 1428))]
    ls, body = stage2.classify_lines(lines, pics, 2000)
    assert [l['type'] for l in ls] == ['caption_line'] * 3 + ['body_line']
    assert [(r['type'], r['line_count']) for r in stage2.build_regions(ls, body, pics)] == [('caption', 1), ('caption', 2), ('paragraph', 1)]


def test_a_sentence_that_begins_with_a_figure_number_is_text():
    pics = [{'bbox': [100, 100, 800, 500]}]
    text = [_page_line('Abb. 12 zeigt ein Haus, das in der Gegend noch heute steht', (100, 515 + 22 * i, 800, 530 + 22 * i)) for i in range(6)]
    assert {l['type'] for l in stage2.classify_lines(text, pics, 1500)[0]} == {'body_line'}
    far = [_page_line('Abb. 12 zeigt ein Haus, das heute steht', (100, 700, 800, 715))]
    assert stage2.classify_lines(far, pics, 1500)[0][0]['type'] == 'body_line'


def test_a_picture_ends_a_paragraph():
    a = _page_line('Scheune in Schrotholz mit Dach und', (100, 300, 700, 315))
    b = _page_line('typischem Schindeldach aus dem Dorf', (100, 620, 700, 635))
    ls, body = stage2.classify_lines([a, b], [], 1500)
    between = [{'bbox': [100, 330, 700, 600]}]
    assert [r['line_count'] for r in stage2.build_regions(ls, body, between)] == [1, 1]
    assert stage2.picture_between(a, b, between) and not stage2.picture_between(a, b, [{'bbox': [750, 330, 900, 600]}])
