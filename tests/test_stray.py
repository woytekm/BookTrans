"""stray.py: text that stands alone and was missed, titles in larger letters; and what stage 4 and the run window make of it."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src' / 'versio'))
import spreads
import stage4
import stray
import version

MARGINS = (15, 15, 15, 15)


class Lex:
    def known(self, t):
        return t.lower() in ('dorf', 'kirche', 'winter')


def line(text, x, y, high=18, conf=90, typ='body_line', width=None, words=None):
    toks = text.split()
    w = width or int(len(text) * high * .5)
    step = w / max(1, len(toks))
    return {'bbox': [x, y, x + w, y + high], 'text': text, 'glyph_height': high, 'confidence': conf, 'uppercase_ratio': .1, 'type': typ,
            'word_count': words or len(toks),
            'words': [{'text': t, 'conf': conf, 'bbox': [int(x + i * step), y, int(x + (i + 1) * step) - 4, y + high]} for i, t in enumerate(toks)]}


def paragraph(y, n=5, x=60, width=600):
    return [line('eine Zeile des Textes mit vielen kleinen Woertern', x, y + 26 * i, width=width) for i in range(n)]


def sheet(*texts, size=.9):
    """A white page with the texts printed at (x, baseline), in large letters."""
    img = np.full((900, 760, 3), 255, np.uint8)
    for t, x, y in texts:
        cv2.putText(img, t, (x, y), cv2.FONT_HERSHEY_DUPLEX, size, (0, 0, 0), 2, cv2.LINE_AA)
    return img


def join(a, b):
    return dict(a, text=a['text'] + ' ' + b['text'], words=a['words'] + b['words'],
                bbox=[a['bbox'][0], min(a['bbox'][1], b['bbox'][1]), b['bbox'][2], max(a['bbox'][3], b['bbox'][3])])


def run(img, lines, ocr, pictures=(), others=(), **kw):
    return stray.complete(img, lines, MARGINS, list(pictures), list(others), ocr, join, Lex(), **kw)


def says(text, conf=92, asked=None):
    def ocr(box, psm, scale, alone):
        if asked is not None:
            asked.append((box, psm, scale, alone))
        return [line(text, box[0], box[1], box[3] - box[1], conf, width=box[2] - box[0])] if text else []
    return ocr


def test_a_short_name_nobody_read_is_found_and_read():
    asked = []
    lines, found, unread = run(sheet(('Zodel', 400, 300)), paragraph(500), says('Zodel', asked=asked))
    assert [l['text'] for l in lines if l.get('found_later')] == ['Zodel'] and found == [('Zodel', True, [])] and unread == []
    assert len(asked) == len(stray.WAYS)
    x1, y1, x2, y2 = asked[0][0]
    assert 395 <= x1 <= 410 and x2 - x1 < 110                      # narrower than any box of stage 1


def test_what_was_read_or_lies_in_a_picture_is_left_alone():
    img, no = sheet(('Zodel', 400, 300)), says('Zodel')
    done = paragraph(500) + [line('Zodel', 395, 275, 32, width=100)]
    lines, found, unread = run(img, done, no)
    assert sorted(l['bbox'] for l in lines) == sorted(l['bbox'] for l in done) and (found, unread) == ([], [])
    flat = dict(done[-1], bbox=[395, 292, 495, 307])               # the box of the line too low, those of its words right
    assert run(img, paragraph(500) + [flat], no)[1:] == ([], [])
    for kw in ({'pictures': [[380, 250, 520, 330]]}, {'others': [[380, 250, 520, 330]]}):
        assert run(img, paragraph(500), no, **kw)[1:] == ([], [])


def test_unreadable_ink_is_reported_and_a_page_number_kept_as_a_picture():
    lines, found, unread = run(sheet(('Zodel', 400, 300)), paragraph(500), says('', 0))
    assert found == [] and len(unread) == 1 and len(lines) == 5
    lines, found, unread = run(sheet(('158', 400, 800)), paragraph(500), says('158'))
    assert (found, unread) == ([], []) and len(lines) == 5


def test_a_page_number_read_as_letters_is_no_title_and_an_unread_one_no_warning():
    for text in ('I13', 'IOI', ''):
        lines, found, unread = run(sheet(('113', 400, 800), size=.7), paragraph(500), says(text, 95))
        assert (found, unread) == ([], []) and len(lines) == 5


def test_a_year_between_lines_of_text_is_no_page_number():
    text = paragraph(200, 3) + paragraph(330, 3)
    lines, found, _ = run(sheet(('1596', 100, 310)), text, says('1596'))
    assert [f[0] for f in found] == ['1596']


def test_fraktur_asks_its_second_data_alone_when_both_together_give_nothing():
    def ocr(box, psm, scale, alone):
        return [line('Nieder-Lichtenau', box[0], box[1], 28, 91 if alone else 28)]
    img = sheet(('Lichtenau', 300, 300))
    assert run(img, paragraph(500), ocr)[1] == []
    assert [f[0] for f in run(img, paragraph(500), ocr, twice=True)[1]] == ['Nieder-Lichtenau']


def test_a_doubtful_line_gives_way_to_a_better_reading_and_is_confirmed_by_the_same():
    img, bad = sheet(('Kirche', 300, 300)), lambda t: line(t, 298, 276, 28, 30, width=110)
    lines, found, _ = run(img, paragraph(500) + [bad('Kixcbe')], says('Kirche'))
    assert [l['text'] for l in lines if l['bbox'][1] < 400] == ['Kirche'] and found[0][2] == ['Kixcbe']
    lines, found, _ = run(img, paragraph(500) + [bad('Kirchc')], says('Kirchs'))      # no better: the first one stays
    assert found == [] and [l['text'] for l in lines if l['bbox'][1] < 400] == ['Kirchc']
    lines, found, _ = run(img, paragraph(500) + [bad('Kirche')], says('Kir che'))
    mine = [l for l in lines if l['bbox'][1] < 400]
    assert found == [] and [l['text'] for l in mine] == ['Kirche'] and mine[0]['confidence'] == 92 == mine[0]['words'][0]['conf']


def test_a_doubtful_caption_stays_it_was_read_twice_already():
    cap = line('Kixcbe', 298, 276, 28, 30, 'caption_line', width=110)
    assert run(sheet(('Kirche', 300, 300)), paragraph(500) + [cap], says('Kirche'))[1:] == ([], [])


def test_a_word_found_beside_a_line_becomes_part_of_it():
    row = [line('steht die alte', 60, 280, 24, width=200), line('im Dorf', 400, 280, 24, width=90)]
    lines, found, _ = run(sheet(('Kirche', 285, 302)), row + paragraph(500), says('Kirche'))
    assert lines[0]['text'] == 'steht die alte Kirche im Dorf' and found == [('Kirche', False, [])] and len(lines) == 6


def test_speckle_all_over_the_page_is_not_read():
    img = sheet(*[('###', x, y) for x in range(40, 700, 140) for y in range(60, 860, 60)])
    asked = []
    assert run(img, [], says('Dorf', asked=asked))[1:] == ([], []) and not asked


def test_titles_are_larger_and_stand_apart():
    ls = paragraph(500) + [line('Zodel', 400, 300, 26)]
    assert stray.titles(ls, 18) == ['Zodel'] and ls[-1]['type'] == 'heading_line' and all(l['type'] == 'body_line' for l in ls[:-1])
    three = [line('Schönberg', 500, 380, 26), line('Marktecke', 500, 415, 26), line('mit Kirche', 500, 450, 26)]
    assert stray.titles(paragraph(500) + three, 18) == ['Schönberg / Marktecke / mit Kirche']


def test_what_is_no_title():
    for other in (line('Zodel', 400, 300, 18),                     # the size of the text
                  line('Zodel', 60, 478, 26),                      # directly above a line
                  line('zodel', 400, 300, 26),                     # goes on from something
                  line('Zodel', 400, 300, 26, conf=30),            # hardly read
                  line('2b. Hxn.', 400, 300, 26, conf=55),         # no readable word: it would be left out as a heading
                  line('Bedeutung.', 60, 300, 23),                 # the end of a paragraph, its box as high as B and g
                  line('Eine lange Zeile in etwas groesseren Buchstaben ueber die ganze Seite', 60, 300, 26)):
        ls = paragraph(500) + [other]
        assert stray.titles(ls, 18) == [] and other['type'] == 'body_line'
    beside = paragraph(500) + [line('Zodel', 690, 552, 26)]        # at the end of a line
    assert stray.titles(beside, 18) == []
    assert stray.titles([line('Zodel', 400, 300, 26)], 18) == []   # a title page: no text to compare with


# ------------------------------------------------------------------ stage 4
def region(oid, lines, typ='paragraph'):
    return {'type': typ, 'translation_status': 'translate', 'object_id': oid, 'text': '\n'.join(l['text'] for l in lines), 'lines': lines,
            'bbox': [min(l['bbox'][0] for l in lines), lines[0]['bbox'][1], max(l['bbox'][2] for l in lines), lines[-1]['bbox'][3]]}


def test_a_narrow_text_is_noise_only_when_it_cannot_be_read_or_lies_at_the_edge():
    page = {'page': 1, 'width': 760, 'regions': [
        region('text', paragraph(500)), region('title', [line('Seidenberg', 400, 300, 26)]), region('dirt', [line('Sxe', 400, 200, conf=30)]),
        region('edge', [line('Kirche', 700, 100, width=58)])]}
    stage4.mark_noise(page, lex=Lex())
    assert {r['object_id']: r.get('exclude_reason') for r in page['regions']} == {'text': None, 'title': None, 'dirt': 'noise', 'edge': 'noise'}


def test_a_paragraph_goes_on_below_the_title_of_a_picture():
    prev = region('a', [line('Der Ort liegt an der alten Strasse und hat', 60, 500 + 26 * i, width=600) for i in range(4)])
    nxt = region('b', [line('Kirchen und Tore in grosser Zahl aus dem', 60, 700 + 26 * i, width=600) for i in range(4)])
    title = region('t', [line('Zodel', 560, 640, 26)], 'heading')
    page = {'page': 2, 'regions': [title, nxt]}
    assert not stage4.runs_on(prev, nxt, page, 660)
    page['regions'].append({'type': 'illustration', 'bbox': [60, 100, 640, 630]})
    assert stage4.runs_on(prev, nxt, page, 660)


# ------------------------------------------------------------------ the scans worth reading again
def test_only_scans_with_text_left_out_are_offered_again(tmp_path):
    def page(k, img, *more):
        cv2.imwrite(str(tmp_path / ('%d.png' % k)), img)
        blocks = [{'block_id': 'b', 'kind': 'text', 'role': 'paragraph', 'bbox': r['bbox'],
                   'lines': [dict(l, glyph_height_px=l['glyph_height']) for l in r['lines']]} for r in [region('a', paragraph(500))] + list(more)]
        return {'page': k, 'side': 'P', 'image': '%d.png' % k, 'source_tiff': '%04d.tif' % k, 'layout': {'body_glyph_height_px': 18}, 'blocks': blocks}
    pages = [page(1, sheet(('Zodel', 400, 300))), page(2, sheet()), page(3, sheet(), region('t', [line('Seidenberg', 400, 300, 26)])),
             page(4, sheet(('158', 400, 800)))]
    pages[3]['blocks'].append({'kind': 'graphic', 'role': 'page_mark', 'bbox': [390, 770, 470, 810]})
    doc = {'pages': pages}
    assert stray.missed(doc, tmp_path) == {'0001', '0003'}
    (tmp_path / 'document.json').write_text(json.dumps(doc), encoding='utf-8')
    for s in ('0001', '0002'):
        (tmp_path / 'stages' / s / 's3').mkdir(parents=True)
        (tmp_path / 'stages' / s / 's3' / 'page_structure_stage3.json').write_text('{}')
        (tmp_path / 'stages' / s / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': '0.156', 'fraktur_words': True}))
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {'0001': 'text'}
    spreads.stamp_reading(tmp_path / 'stages' / '0001')
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {}


def _faint():
    """A page with a paragraph in print and, above it, the pale mirror image of the back of the sheet."""
    img = np.full((900, 760, 3), 225, np.uint8)
    cv2.putText(img, 'ESSEN', (70, 200), cv2.FONT_HERSHEY_DUPLEX, .9, (216, 216, 216), 2, cv2.LINE_AA)
    for l in paragraph(500):
        cv2.putText(img, l['text'], (l['bbox'][0], l['bbox'][3] - 3), cv2.FONT_HERSHEY_DUPLEX, .6, (30, 30, 30), 1, cv2.LINE_AA)
    return img


def test_lines_read_on_blank_paper_are_left_out():
    img, text = _faint(), paragraph(500)
    ghost = [line('555 5 o', 70, 175, 28, conf=34), line('no', 90, 420, 12, conf=9)]
    lines, out = stray.without_blank(img, ghost + text)
    assert lines == text and out == ghost
    assert stray.without_blank(img, text) == (text, []) and stray.without_blank(img, []) == ([], [])
    assert stray.without_blank(img, ghost) == (ghost, [])          # nothing else: stage 4 takes the page for a blank one


def test_a_finished_scan_with_such_a_line_in_a_text_is_offered(tmp_path):
    cv2.imwrite(str(tmp_path / 'p.png'), _faint())
    def page(scan, *lines, status='translate'):
        return {'side': 'R', 'image': 'p.png', 'source_tiff': scan + '.tif', 'blocks': [
            {'kind': 'text', 'role': 'paragraph', 'translation_status': status, 'bbox': [60, 400, 660, 640], 'lines': list(lines)}]}
    ghost = line('no', 90, 420, 12, conf=9)
    doc = {'pages': [page('0001', ghost, *paragraph(500)), page('0002', *paragraph(500)), page('0003', ghost, status='exclude')]}
    assert stray.read_nothing(doc, tmp_path) == {'0001'}
    (tmp_path / 'document.json').write_text(json.dumps(doc))
    for s in ('0001', '0002'):
        (tmp_path / 'stages' / s / 's3').mkdir(parents=True)
        (tmp_path / 'stages' / s / 's3' / 'page_structure_stage3.json').write_text('{}')
        (tmp_path / 'stages' / s / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': '0.159', 'fraktur_words': True}))
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {'0001': 'blank'}
    (tmp_path / 'stages' / '0001' / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': '0.160', 'fraktur_words': True}))
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {}
