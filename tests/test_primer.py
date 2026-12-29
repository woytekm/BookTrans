"""The letters of the Fraktur primer and the words set from them (primer.py)."""
from PIL import Image

import pageindex
import primer


def test_every_letter_has_a_picture_and_a_note():
    for q in primer.CAPITALS + primer.SMALL + primer.DIGITS + primer.LIGATURES:
        assert any(primer.letter(k, q) is not None for k in primer.TYPES), q
        assert primer.NOTES[q]
    for labels, text in primer.CONFUSED:
        assert len(labels) > 1 and text
        assert all(any(primer.letter(k, q) is not None for k in primer.TYPES) for q in labels)


def test_the_pictures_show_ink_and_have_one_height():
    for k in primer.TYPES:
        for q in primer.sheet()[0]['types'][k]['letters']:
            im = primer.letter(k, q)
            assert im.height == primer.sheet()[0]['height'] and im.getextrema()[0] < 90, (k, q)


def test_the_printed_x_goes_below_the_line_and_r_does_not():
    base = primer.sheet()[0]['baseline']
    for k in ('helmigk', 'springer'):
        below = [primer.letter(k, q).crop((0, base + 10, primer.letter(k, q).width, primer.sheet()[0]['height'])).getextrema()[0] for q in 'rx']
        assert below[0] > 150 and below[1] < 90, (k, below)


def test_the_long_s():
    for word, want in (('Kunst', 'Kunſt'), ('Wasser', 'Waſſer'), ('das', 'das'), ('sein', 'ſein'), ('schlesisch', 'ſchleſiſch'),
                       ('Ausgestaltung', 'Ausgeſtaltung'), ('Landsberg', 'Landsberg'), ('S', 'S'), ('', '')):
        assert primer.long_s(word) == want


def test_ligatures_as_the_typeface_has_them():
    assert primer.split('Kunſt', 'helmigk') == ['K', 'u', 'n', 'ſt']
    assert primer.split('Kunſt', 'springer') == ['K', 'u', 'n', 'ſ', 't']         # this book sets two letters
    for k in primer.BOOKS:
        assert primer.split('Dachſtuck', k)[2] == 'ch' and primer.split('Dachſtuck', k)[-1] == 'ck'


def test_a_word_is_set():
    for k in primer.BOOKS:
        short, long = primer.compose('Burg', k), primer.compose('Burgruine', k)
        assert long.width > short.width > 60 and short.getextrema()[0] < 90
    assert primer.compose('', 'helmigk').width >= 1 and primer.compose('Aé-1', 'helmigk').width > 40
    assert primer.tinted(Image.new('L', (2, 2), 0), '#102030', '#ffffff').getpixel((0, 0)) == (16, 32, 48)


def _index(pages):
    blocks = []
    for n, words in pages.items():
        ws = [{'text': w, 'bbox': [i * 50, 0, i * 50 + 40, 12], 'conf': c} for i, (w, c) in enumerate(words)]
        blocks.append({'page': n, 'blocks': [{'kind': 'text', 'lines': [{'text': ' '.join(w for w, _ in words), 'words': ws}]}]})

    class Index:
        page_by_no = {p['page']: p for p in blocks}
    return Index


def test_words_with_a_letter_come_from_the_nearest_pages():
    ix = _index({1: [('Burg', 95), ('sein', 95)], 5: [('Buch', 95), ('Bach', 40), ('Haus,', 95)], 6: [('Buch', 95), ('Dach', 95)]})
    assert [(n, w) for n, w, _ in primer.words_with(ix, 'ch', 5)] == [(5, 'Buch'), (6, 'Dach')]       # no doubtful word, none twice
    assert [w for _, w, _ in primer.words_with(ix, 'ſ', 5)] == ['sein']
    assert [w for _, w, _ in primer.words_with(ix, 's', 5)] == ['Haus']
    assert primer.words_with(ix, 'X', 5) == []
    assert pageindex.line_words_ok(ix.page_by_no[1]['blocks'][0]['lines'][0])
