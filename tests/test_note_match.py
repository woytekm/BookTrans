"""note_marks.py / note_match.py: the raised numbers of footnotes, read from the page image and matched over the book."""
import json

import cv2
import numpy as np
import pytest

import carry
import footnotes
import glossary
import note_marks as K
import note_match as M
import ocrfix
import stage4
import translate
import unit_edits


# ------------------------------------------------------------------ pages without images: groups as note_marks gives them
def group(region, line, n, x, y, start=False, sure=.99, **kw):
    probs = []
    for d in str(n):
        p = [(1 - sure) / 10] * 11
        p[int(d)] = sure
        probs.append(p)
    return dict({'region': region, 'line': line, 'box': [x, y, x + 5 * len(str(n)), y + 6], 'xh': 8.0, 'start': start,
                 'bracket': False, 'dot': False, 'quote': False, 'probs': probs}, **kw)


def text_line(text, x, y, step=8):
    words, at = [], x
    for w in text.split():
        words.append({'text': w, 'bbox': [at, y, at + step * len(w), y + 14], 'conf': 90.0})
        at += step * (len(w) + 1)
    return {'text': text, 'bbox': [x, y, at - step, y + 14], 'glyph_height': 12, 'words': words, 'type': 'paragraph'}


def region(oid, kind, lines, x=100, y=100):
    ls = [text_line(t, x, y + 20 * i) for i, t in enumerate(lines)]
    return {'object_id': oid, 'type': kind, 'lines': ls, 'text': '\n'.join(lines), 'line_count': len(ls), 'translation_status': 'translate',
            'bbox': [x, y, max(ln['bbox'][2] for ln in ls), ls[-1]['bbox'][3]]}


def mark_at(reg, line, word, n, **kw):
    """A group printed at the end of a word."""
    ln = reg['lines'][line]
    w = next(w for w in ln['words'] if w['text'] == word)
    return group(reg['object_id'], line, n, w['bbox'][2] - 5 * len(str(n)), w['bbox'][1], **kw)


def book():
    """Two pages; the OCR lost every number, and took the second note of page 1 for a part of the first."""
    a = region('s1-a', 'paragraph', ['Dies meint Idzikowski" in seinem Buch', 'und die Burg” stand schon früher da'])
    b = region('s1-b', 'footnote_or_footer', ['* Ebenda Seite vier', '? Ebenda Seite sieben'], y=600)
    c = region('s2-a', 'paragraph', ['Der Turm® wurde später neu gebaut'])
    d = region('s2-b', 'paragraph', ['Photo der Ausgrabungen im Museum'], y=600)          # a note taken for text, its number lost
    pages = [{'page': 1, 'input_index': 1, 'regions': [a, b]}, {'page': 2, 'input_index': 1, 'regions': [c, d]}]
    signs = [[mark_at(a, 0, 'Idzikowski"', 1), mark_at(a, 1, 'Burg”', 2), group('s1-b', 0, 1, 100, 600, start=True), group('s1-b', 1, 2, 100, 620, start=True)],
             [mark_at(c, 0, 'Turm®', 3), group('s2-b', 0, 3, 92, 600, start=True)]]
    return pages, signs


def test_numbers_go_into_the_text_and_every_note_is_a_region():
    pages, signs = book()
    got = M.apply(pages, signs, stage4.unfinished)
    assert [x['n'] for x in got['notes']] == [1, 2, 3] and all(x['tied'] for x in got['notes']) and not got['open'] and not got['lost']
    assert pages[0]['regions'][0]['text'] == 'Dies meint Idzikowski¹ in seinem Buch\nund die Burg² stand schon früher da'
    notes = pages[0]['regions'][1:]
    assert [(r['object_id'], r['type'], r['text']) for r in notes] == [
        ('s1-b', M.NOTE, '¹ Ebenda Seite vier'), ('s1-b-n2', M.NOTE, '² Ebenda Seite sieben')]
    late = pages[1]['regions'][1]
    assert late['type'] == M.NOTE and late['note'] and late['text'].startswith('³ Photo')
    for p in pages:                                  # the words still make up the line (pageindex.replay)
        for r in p['regions']:
            assert all(' '.join(w['text'] for w in ln['words']) == ln['text'] for ln in r['lines'])


def test_a_doubtful_number_is_settled_by_its_place_in_the_row():
    pages, signs = book()
    signs[0][1]['probs'] = [[.02] * 2 + [.25] + [.02] * 4 + [.35] + [.02] * 2 + [.2]]     # the 2 at "Burg": rather a 7
    M.apply(pages, signs, stage4.unfinished)
    assert 'Burg²' in pages[0]['regions'][0]['text']


def test_a_note_whose_number_was_not_seen_is_found_by_its_mark():
    pages, signs = book()
    e = region('s3-a', 'paragraph', ['Der Graben² lag vor der Mauer'])
    pages.append({'page': 3, 'input_index': 2, 'regions': [e, region('s3-b', M.NOTE, ['* Mitteilung von Raschke'], y=600)]})
    signs.append([mark_at(e, 0, 'Graben²', 4), group('s3-b', 0, 4, 100, 600, start=True)])
    signs[0].pop(3)                                  # nothing raised was seen before "Ebenda Seite sieben"
    got = M.apply(pages, signs, stage4.unfinished)
    assert not got['open'] and [r['text'] for r in pages[0]['regions'][1:]] == ['¹ Ebenda Seite vier', '² Ebenda Seite sieben']


def test_a_book_without_numbered_notes_stays_as_it_is():
    pages, signs = book()
    before = json.dumps(pages)
    noise = [group('s1-a', 0, 2, 120 + 30 * i, 100) for i in range(9)]                   # specks that look like a 2
    assert not M.apply(pages, [noise + signs[0][2:], signs[1][1:]], stage4.unfinished)['notes'] and json.dumps(pages) == before
    assert not M.apply(pages, [[], []], stage4.unfinished)['notes'] and json.dumps(pages) == before


def test_numbers_may_start_again_on_every_page():
    starts = [(p, group('r', i, n, 10, 600 + 20 * i, start=True)) for p, ns in enumerate([(1, 2), (1,), (1, 2, 3)]) for i, n in enumerate(ns)]
    assert M.series(starts) == [1, 2, 1, 1, 2, 3]
    assert M.series([(0, group('r', 0, 9, 0, 0)), (4, group('r', 0, 10, 0, 0))]) == [9, 10]


def test_a_note_that_goes_on_on_the_next_page_is_one_text():
    pages, signs = book()
    pages[0]['regions'][1]['lines'][1] = text_line('? Ebenda ver-', 100, 620)
    more = region('s2-c', M.NOTE, ['mählte sich die Schwester'], y=560)
    pages[1]['regions'].insert(1, more)
    M.apply(pages, signs, stage4.unfinished)
    assert more['continues_from'] == 's1-b-n2'
    unit = next(u for u in stage4.build_units(pages) if 's2-c' in u['source_object_ids'])
    assert unit['text'] == '² Ebenda vermählte sich die Schwester'


@pytest.mark.parametrize('word, how, result', [
    ('Idzikowski"', {}, 'Idzikowski³'), ('Museum,”', {}, 'Museum,³'), ('an“.*', {}, 'an“.³'), ('Künste”,', {}, 'Künste³,'),
    ('Kreis²)', {'bracket': True}, 'Kreis³)'), ('hatten?).', {'bracket': True}, 'hatten³).'), ('hat).“', {'bracket': True}, 'hat³).“'),
    ('sein!).', {'bracket': True}, 'sein³).'), ('Kreiss).', {'bracket': True, 'known': lambda w: w == 'Kreis'}, 'Kreis³).'),
    ('19303', {}, '1930³'), ('Volk', {}, 'Volk³'), ('1679.“”', {'quote': True}, '1679.“³')])
def test_the_number_replaces_what_the_ocr_made_of_it(word, how, result):
    assert M.tail(word, '³', **how) == result


def test_open_cases_are_shown_until_they_are_settled_by_hand():
    pages, signs = book()
    signs[0].pop(1)                                  # the mark at "Burg" was not seen
    got = M.apply(pages, signs, stage4.unfinished)
    blocks = [[{'block_id': r['object_id'], 'kind': 'text', 'role': r['type'], 'unit_id': r['object_id'], 'text': r['text']} for r in p['regions']] for p in pages]
    doc = {'pages': [{'page': p['page'], 'blocks': b} for p, b in zip(pages, blocks)], 'notes': M.summary(got, pages),
           'units': [{'unit_id': b['unit_id'], 'text': b['text']} for bs in blocks for b in bs]}
    assert [(c['kind'], c['block']) for c in M.checks(doc)] == [('note', 's1-b-n2')]
    doc['units'][0]['text'] = doc['units'][0]['text'].replace('Burg”', 'Burg²')
    assert M.checks(doc) == []


# ------------------------------------------------------------------ the reader, on a drawn page
def drawn_page(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    root = tmp_path / 'stages' / '0001'
    font = K.Path(K.__file__).resolve().parent.parent.parent / 'fonts'
    ttf = next(p for p in sorted(font.rglob('*.ttf')) if 'crimson' in p.name.lower() and 'italic' not in p.name.lower())
    big, small = ImageFont.truetype(str(ttf), 60), ImageFont.truetype(str(ttf), 36)
    im = Image.new('L', (1600, 900), 235)
    dr, lines = ImageDraw.Draw(im), []
    for i, (a, n, b) in enumerate([('Der alte Turm', '12', ' wurde gebaut'), ('und das Haus', '', ' steht noch da')]):
        y, x = 100 + 100 * i, 100
        dr.text((x, y), a, font=big, fill=30)
        x += dr.textlength(a, font=big)
        dr.text((x, y + 4), n, font=small, fill=30)
        x += dr.textlength(n, font=small)
        dr.text((x, y), b, font=big, fill=30)
        lines.append({'text': a + b, 'bbox': [50, (y + 10) // 2, int(x + dr.textlength(b, font=big)) // 2, (y + 70) // 2], 'glyph_height': 20, 'words': []})
    (root / 's1').mkdir(parents=True)
    (root / 's3').mkdir()
    im.save(root / 's1' / 'p.png')
    f = root / 's3' / 'page_structure_stage3.json'
    f.write_text(json.dumps({'pages': [{'page': 1, 'width': 800, 'height': 450, 'page_image': 'p.png', 'regions': [
        {'object_id': 'r', 'type': 'paragraph', 'lines': lines}]}]}))
    return f


def test_a_raised_number_is_read_from_the_image_and_kept(tmp_path):
    f = drawn_page(tmp_path)
    got = K.read_scan(f)
    assert [(M.read_as(g)[0], g['line'], g['start']) for g in got[1] if M.read_as(g)[0]] == [(12, 0, False)]
    (f.parent.parent / 's1' / 'p.png').unlink()
    assert K.read_scan(f) == got                     # from notes.json
    f.write_text(f.read_text() + ' ')
    assert K.read_scan(f) == {}                      # read again, and the image is gone


def test_a_digit_broken_in_two_is_one_sign():
    base = lambda x: 40
    assert len(K.mended([(10, 10, 6, 6, 30, (1,)), (10, 17, 6, 2, 10, (2,))], 20, base)) == 1
    assert len(K.mended([(10, 10, 6, 6, 30, (1,)), (18, 10, 6, 6, 30, (2,))], 20, base)) == 2


# ------------------------------------------------------------------ the numbers on their way through the program
def test_raised_digits_are_no_part_of_a_word():
    assert ocrfix.TOKEN.findall('Idzikowski¹⁶ und 1930¹') == ['Idzikowski', 'und', '1930']
    assert ocrfix.TOKEN_FRAKTUR.findall('Kreis³).') == ['Kreis']
    assert glossary.words('Burg⁵ und') == ['Burg', 'und']


def test_an_illustration_number_in_brackets_is_no_mark():
    assert footnotes.marks_in('Zamek (il. 29) i wieża¹⁶, dom 2) oraz kościół3)') == ['16', '3']


def test_the_translation_must_keep_the_numbers():
    found, remark = translate.problems('Die Burg⁵ und der Turm⁶.', 'Zamek¹ i wieża⁶.', [])
    assert any('footnote numbers' in f for f in found) and '⁵ ⁶' in remark
    assert not any('footnote' in f for f in translate.problems('Die Burg⁵.', 'Zamek<sup>5</sup>.', [])[0])
    assert '⁵' in translate.kind_hint('paragraph', False, 'Die Burg⁵') and translate.kind_hint('paragraph', False, 'Die Burg') == translate.KIND_HINT['paragraph']


@pytest.mark.parametrize('old, human, new, result', [
    ('Dies meint Idzikowskj" in seinem Buche aus Oppeln hier', 'Dies meint Idzikowski" in seinem Buch aus Oppeln hier',
     'Dies meint Idzikowskj¹⁶ in seinem Buche aus Oppeln hier', 'Dies meint Idzikowski¹⁶ in seinem Buch aus Oppeln hier'),
    ('1% Tdzikowski Seite 141 Zeichnung', '1% Idzikowski Seite 141 Zeichnung', '¹⁶ Tdzikowski Seite 141 Zeichnung', '¹⁶ Idzikowski Seite 141 Zeichnung'),
    # a number put right by hand is there now, with or without the same punctuation
    *[('Das steht so in der Beschreibung über den Toster Kreiss). Danach kam er nach Oppeln und Neisse zurück',
       'Das steht so in der Beschreibung über den Toster %s Danach kam er nach Oppeln und Neisse zurück' % hand,
       *['Das steht so in der Beschreibung über den Toster Kreis³). Danach kam er nach Oppeln und Neisse zurück'] * 2)
      for hand in ('Kreis³).', 'Kreis³)')]])
def test_corrections_survive_the_new_numbers(old, human, new, result):
    doc = lambda t: {'units': [{'unit_id': 'u0001', 'text_raw': t, 'text': t}]}
    d, edits = doc(old), unit_edits.empty()
    unit_edits.set_edit(edits, d['units'][0], human)
    unit_edits.apply_edits(d, edits)
    texts = carry.keep_texts(carry.load_texts('/none'), d, edits, {'units': {}})
    n = doc(new)
    edits = unit_edits.rekey(edits, unit_edits.apply_edits(n, edits))
    assert not carry.carry_edits(n, edits, texts)['left']
    assert n['units'][0]['text'] == result


def test_what_the_ocr_lost_beside_the_number():
    line = text_line('stehen bleiben mit Vorstoß', 100, 100)
    w = line['words'][-1]['bbox']
    M.write(line, group('r', 0, 1, w[2] + 2, 100, bracket=True, stop='.'), 1)
    assert line['text'].endswith('mit Vorstoß¹).')
    line = text_line('Vorstoß, stehen', 100, 100)
    M.write(line, group('r', 0, 1, line['words'][0]['bbox'][2] - 5, 100, stop=','), 1)
    assert line['text'] == 'Vorstoß¹, stehen'                   # the comma once


def test_a_note_line_read_together_with_the_next_one():
    line = text_line('55 15 Vgl. auch Schuh', 100, 600)          # "¹) Vgl. auch Schuh" and "Nr. 15." below it
    M.write(line, group('r', 0, 1, line['words'][1]['bbox'][0] + 5, 600, start=True, bracket=True), 1)
    assert line['text'] == '¹) Vgl. auch Schuh'


def test_a_scrap_inside_a_note_is_dropped():
    pages, signs = book()
    pages[0]['regions'].append(region('s1-x', 'paragraph', ['19.'], x=120, y=602))
    M.apply(pages, signs, stage4.unfinished)
    assert [r['object_id'] for r in pages[0]['regions']] == ['s1-a', 's1-b', 's1-b-n2']
