"""A picture without a caption: its foot is read again."""
import numpy as np

import areas
import captions as C
import second_look as L


def _line(text, box, conf=90.0, gh=8.0, typ='body_line'):
    caps = [c.isupper() for c in text if c.isalpha()]
    return {'text': text, 'bbox': list(box), 'confidence': conf, 'glyph_height': gh, 'type': typ, 'word_count': len(text.split()),
            'uppercase_ratio': sum(caps) / max(1, len(caps)), 'words': []}


PIC = [100, 100, 600, 500]
PAGE = np.full((1000, 800, 3), 230, np.uint8)
TEXT = [_line('ein Satz mit vielen Worten hier', (100, 560 + 24 * i, 700, 574 + 24 * i), gh=14.0) for i in range(5)]


def test_what_begins_like_a_caption():
    assert C.begins('Abb. 12. Haus') and C.begins('52 LEOBSCHÜTZ, PORTAL') and not C.begins('1408') and not C.begins('Im Jahre 1356')
    assert C.under_picture([100, 510, 400, 520], PIC) and not C.under_picture([100, 570, 400, 580], PIC)
    assert not C.under_picture([620, 510, 700, 520], PIC) and not C.under_picture([100, 450, 400, 460], PIC)


def test_the_caption_is_told_from_the_picture_and_the_text():
    strip = [_line('SR Wen', (300, 480, 360, 490), 30), _line('91 WIESENSCHÖPFRAD IM WASSER', (100, 506, 400, 515)),
             _line('BEI KADLUB 1:650', (102, 518, 240, 527)), _line('35', (580, 530, 600, 540)),
             _line('gen sind von Holz hergestellt', (100, 531, 600, 545), gh=14.0)]
    assert [l['text'] for l in L.caption_in(strip, PIC, 14.0, [])] == ['91 WIESENSCHÖPFRAD IM WASSER', 'BEI KADLUB 1:650']
    assert L.caption_in(strip, PIC, 14.0, [[90, 500, 420, 530]]) == []                       # it is known
    assert L.caption_in([_line('Abb. 63 zeigt den Faden', (100, 520, 600, 534), gh=14.0)], PIC, 14.0, []) == []      # running text
    assert L.caption_in([_line('12 TOR', (100, 506, 140, 515))], PIC, 14.0, []) == []        # lettering of a drawing
    assert L.caption_in([_line('91 WIESENSCHÖPFRAD', (100, 506, 300, 515), 30)], PIC, 14.0, []) == []


def test_a_caption_with_lines_missing_is_not_taken(monkeypatch):
    monkeypatch.setattr(areas, 'read', lambda *a, **k: [])
    whole = [_line('Abb. 25. Speicher in Schnellewalde', (100, 510 + 14 * i, 590, 519 + 14 * i)) for i in range(2)]
    whole[1]['text'] = 'ruhende Dach ist unabhängig'
    assert len(L.find(PAGE, [PIC], [], 8.0, 'deu', read=lambda *a: whole)[0][1]) == 2
    leaning = [dict(whole[0], bbox=[100, 510, 590, 545]), dict(whole[1], bbox=[100, 547, 590, 580])]
    assert L.find(PAGE, [PIC], [], 8.0, 'deu', read=lambda *a: leaning) == []


def test_a_caption_wider_than_the_strip_is_read_whole(monkeypatch):
    monkeypatch.setattr(areas, 'read', lambda *a, **k: [])
    def read(img, big, box, psm):
        right = min(box[2], 780)
        return [_line('Abb. 25. Speicher in Schnellewalde (Kreis Neustadt)'[:51 if right > 700 else 38], (100, 510, right, 519))]
    got = L.find(PAGE, [PIC], [], 8.0, 'deu', read=read)
    assert got[0][1][0]['text'].endswith('Neustadt)') and got[0][0][2] == 783


def test_pictures_with_a_caption_are_not_read_again(monkeypatch):
    calls = []
    read = lambda img, big, box, psm: calls.append(psm) or []
    cap = _line('90 HAUS', (100, 510, 300, 519), typ='caption_line')
    assert L.find(PAGE, [PIC, [0, 0, 60, 60]], TEXT + [cap], 14.0, 'deu', read=read) == [] and not calls
    assert L.find(PAGE, [PIC], TEXT, 14.0, 'deu', read=read) == [] and calls == [6, 11, 6]


def test_a_caption_glued_to_the_paragraph_is_found_without_reading(monkeypatch):
    monkeypatch.setattr(areas, 'read', lambda *a, **k: [])
    glued = _line('52 LEOBSCHUTZ, WESTPORTAL DER KIRCHE', (100, 536, 480, 546))
    got = L.find(PAGE, [PIC], [glued] + TEXT, 14.0, 'deu', read=lambda *a: [])
    assert got == [([97, 533, 483, 549], [glued], '')]


def test_captions_of_a_drawing_printed_sideways(monkeypatch):
    monkeypatch.setattr(areas, 'read', lambda *a, **k: [])
    def read(img, big, box, psm):
        if img.shape[0] != 800:                                     # level: nothing
            return []
        return [_line('67 GRUNDRISS DER KIRCHE', (box[0] + 20, box[3] - 70, box[0] + 180, box[3] - 60)),
                _line('68 GRUNDRISS IN KUTTENBERG', (box[0] + 220, box[3] - 70, box[0] + 380, box[3] - 60))]
    got = L.find(PAGE, [PIC], [], 8.0, 'deu', read=read)
    assert [ls[0]['text'][:2] for _, ls, _ in got] == ['67', '68'] and {t for _, _, t in got} == {'up'}
    assert all(b[3] - b[1] > 5 * (b[2] - b[0]) for b, _, _ in got)
    assert L.find(PAGE, [PIC], TEXT, 14.0, 'deu', read=read) == []             # beside running text nothing is looked for sideways
