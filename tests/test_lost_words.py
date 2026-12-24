"""Words OCR drops from text lines (a raised note number costs a word its confidence): kept, or read again."""
import numpy as np

import captions as C
import stage2


def _data(words):
    """A Tesseract word table from (text, conf, left, width) of one line."""
    return {'text': [w[0] for w in words], 'conf': [w[1] for w in words], 'left': [w[2] for w in words],
            'width': [w[3] for w in words], 'top': [10] * len(words), 'height': [14] * len(words)}


def _line(words, y=100, gh=14.0, conf=92.0, typ='body_line'):
    """A text line from (text, x1, x2) words."""
    return {'type': typ, 'text': ' '.join(w[0] for w in words), 'bbox': [words[0][1], y, words[-1][2], y + 18],
            'glyph_height': gh, 'confidence': conf, 'uppercase_ratio': .1, 'word_count': len(words),
            'words': [{'text': t, 'conf': conf, 'bbox': [a, y, b, y + 18]} for t, a, b in words]}


def _paper(*ink):
    page = np.full((400, 900, 3), 230, np.uint8)
    for x1, x2, y in ink:
        page[y + 2:y + 14, x1:x2:4] = 40
    return page


def test_a_doubtful_word_in_a_well_read_line_is_kept():
    d = _data([('Sprache', 95, 0, 60), ('bei', 96, 70, 30), ('Inschriften', 94, 110, 90), ('und', 96, 210, 30),
               ('Urkunden.*', 2, 250, 90), ('Diese', 96, 350, 50), ('Sprache', 1, 5, 50)])
    good = [0, 1, 2, 3, 5]
    assert sorted(stage2.with_doubtful_words(good, [4, 6], d)) == [0, 1, 2, 3, 4, 5]     # not the word read twice
    poor = dict(d, conf=[20] * 7)
    assert stage2.with_doubtful_words(good, [4], poor) == good                           # a picture read as letters


def test_two_pieces_of_a_line_are_joined_over_ink_not_over_blank_paper():
    a = _line([('Sprache', 100, 160), ('bei', 170, 200), ('Inschriften', 210, 300)])
    b = _line([('Diese', 420, 470), ('böhmischen', 480, 600)])
    assert [l['text'] for l in stage2.join_split_rows([dict(a), dict(b)], _paper((310, 410, 100)))] == \
        ['Sprache bei Inschriften Diese böhmischen']
    assert len(stage2.join_split_rows([dict(a), dict(b)], _paper())) == 2                # two columns


def test_holes_are_read_again_in_the_line_and_at_its_end():
    full = [_line([('ein', 100, 160), ('voller', 170, 300), ('Textzeile', 310, 700)], y=60 + 24 * i) for i in (0, 1, 2)]
    hole = _line([('Stadtportale', 100, 200), ('von', 210, 240), ('behandelt,', 340, 700)], y=140)
    end = _line([('auf', 100, 160), ('Grabsteinen', 170, 300), ('nichts', 310, 400)], y=170)
    short = _line([('Ende', 100, 160), ('des', 170, 300), ('Absatzes.', 310, 400)], y=200)
    page = _paper((250, 330, 140), (410, 520, 170))
    asked = []

    def read(box):
        asked.append(box)
        t = '1250-1350' if box[1] == 140 else 'Ungewöhnliches.'
        return [{'text': t, 'conf': 60.0, 'bbox': [box[0] + 4, box[1], box[0] + 90, box[3]]}]
    stage2.fill_holes(full + [hole, end, short], read, page)
    assert hole['text'] == 'Stadtportale von 1250-1350 behandelt,' and hole['recovered'] == ['1250-1350']
    assert end['text'].endswith('nichts Ungewöhnliches.') and end['bbox'][2] > 400
    assert short['text'] == 'Ende des Absatzes.' and len(asked) == 2


def test_a_hole_must_read_like_text():
    page = _paper((100, 200, 50))
    got = lambda *w: [x['text'] for x in C.read_gap(page, [100, 50, 200, 68], 'deu', ocr=lambda im: {
        'text': [t for t, _ in w], 'conf': [80] * len(w), 'left': [20 + 90 * i for i in range(len(w))],
        'top': [10] * len(w), 'width': [x for _, x in w], 'height': [30] * len(w)})]
    assert got(('Abb.', 80), ('22,', 60)) == ['Abb.', '22,']
    assert got(('|', 80)) == [] and got(('x', 20)) == [] and got(('ii', 250)) == []
