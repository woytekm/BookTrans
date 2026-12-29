"""The words from the scan in the font settings (font_sample.py)."""
import random

from PIL import Image

import font_sample as F


def _index(pages, base=None):
    """pages: {n: [(role, word, conf)]}"""
    class Index:
        base_dir = base
        page_by_no = {n: {'page': n, 'width': 400, 'height': 100, 'image': 'p%d.png' % n, 'blocks': [
            {'role': role, 'lines': [{'text': w, 'words': [{'text': w, 'conf': c, 'bbox': [100, 20, 200, 40]}]}]} for role, w, c in ws]}
            for n, ws in pages.items()}

        def image_path(self, n):
            return base / ('p%d.png' % n)
    return Index()


def test_what_counts_as_a_long_word():
    assert [F.kind_of(w) for w in ('OBERSCHLESIEN', 'mittelalterlich', 'Pfarrkirche', 'KIRCHE', 'kurz', 'Ober-Glogau', 'KirchenBau', '')] == [
        F.CAPITALS, F.SMALL, F.INITIAL, None, None, None, None, None]


def test_the_longest_words_of_one_page_are_chosen():
    p = 'paragraph'
    ix = _index({1: [(p, 'mittelalterlich,', 95)], 2: [(p, 'HIMMELWITZ', 95), (p, 'STOLLARZOWITZ', 95), (p, 'bemerkenswert', 95), (p, 'unzweifelhaftes', 50)],
                 3: [(p, 'Pfarrkirche', 95)]})
    for seed in range(5):
        assert [x[:3] for x in F.choose(ix, rng=random.Random(seed))] == [(F.CAPITALS, 2, 'STOLLARZOWITZ'), (F.SMALL, 2, 'bemerkenswert')]
    # Fraktur has no capitals of its own typeface: a word with a capital letter, here from another page than the small letters
    assert [x[:3] for x in F.choose(ix, True)][0] == (F.INITIAL, 3, 'Pfarrkirche')
    assert F.choose(_index({1: [(p, 'kurz', 95)]})) == []


def test_another_page_is_another_page():
    ix = _index({n: [('paragraph', 'STOLLARZOWITZ', 95), ('paragraph', 'bemerkenswert', 95)] for n in (4, 7)})
    assert {F.choose(ix, other_than=[4], rng=random.Random(k))[0][1] for k in range(8)} == {7}
    assert {F.choose(ix, other_than=[4, 7], rng=random.Random(k))[0][1] for k in range(8)} == {4, 7}


def test_captions_only_where_the_text_has_too_few():
    few = {1: [('paragraph', 'STOLLARZOWITZ', 95)], 2: [('caption', 'PFARRKIRCHE', 95)]}
    assert set(F.words(_index(few))[F.CAPITALS]) == {1, 2}
    many = {n: [('paragraph', 'STOLLARZOWITZ', 95)] for n in range(1, 6)}
    assert set(F.words(_index({**many, 9: [('caption', 'PFARRKIRCHE', 95)]}))[F.CAPITALS]) == {1, 2, 3, 4, 5}


def test_the_picture_comes_from_the_page_at_full_size(tmp_path):
    ix = _index({1: []}, tmp_path)
    Image.new('RGB', (400, 100), 'white').save(tmp_path / 'p1.png')
    assert F.cut(ix, 1, [100, 20, 200, 40]).getpixel((20, 20)) == (255, 255, 255)
    Image.new('RGB', (1200, 300), 'red').save(tmp_path / 'full.png')
    ix.page_by_no[1]['image_full'] = 'full.png'
    im = F.cut(ix, 1, [100, 20, 200, 40])
    assert im.getpixel((20, 20)) == (255, 0, 0) and im.height <= F.HIGH and im.width <= F.WIDE


def _printed(tmp_path, words):
    """A page with these words, printed."""
    from PIL import ImageDraw, ImageFont
    import typeset
    font = ImageFont.truetype(str(typeset.font_spec(typeset.default_fonts('antiqua')['regular'])[0]), 40)
    im = Image.new('RGB', (1200, 60 * len(words) + 40), (240, 230, 200))
    d, lines = ImageDraw.Draw(im), []
    for i, w in enumerate(words):
        x = 40
        for c in w:                                              # apart, so that no letters touch
            d.text((x, 60 * i + 20), c, font=font, fill=(40, 30, 20))
            x += round(d.textlength(c, font=font)) + 3
        lines.append({'text': w, 'words': [{'text': w, 'conf': 95, 'bbox': [38, 60 * i + 20, x + 2, 60 * i + 72]}]})
    im.save(tmp_path / 'p1.png')
    ix = _index({1: []}, tmp_path)
    ix.page_by_no[1].update(width=im.width, height=im.height, blocks=[{'role': 'paragraph', 'lines': lines}])
    return ix


def test_a_word_in_capitals_is_put_together_from_the_book(tmp_path):
    words = [q + rest for q in 'KLOSTERMAUN' for rest in ('ameruna', 'onnema', 'erunom')]
    ix = _printed(tmp_path, words + ['klostermauern'])
    (kind, page, word, im), small = F.samples(ix, True, rng=random.Random(1))
    assert (kind, page, word) == (F.SET, 1, 'KLOSTERMAUERN') and small[0] == F.SMALL
    assert im.height <= F.HIGH and im.width > 4 * im.height
    ix = _printed(tmp_path, [w for w in words if w[0] != 'K'] + ['klostermauern'])           # no K: nothing is made up
    assert F.set_capitals(ix) is None


def test_a_misread_letter_is_outvoted():
    import numpy as np
    a, b = np.zeros((40, 30)), np.zeros((40, 30))
    a[:, :8] = b[:8, :] = 1
    assert F.typical([(b, 40, 25), (a, 40, 25), (a.copy(), 40, 25)])[0][30, 2] == 1


def test_half_a_letter_at_a_cut_edge():
    assert F.kind_of('ısswanderungen') is None and F.kind_of('fusswanderungen') == F.SMALL


def test_a_letter_that_is_really_another_one_is_left_out():
    import numpy as np
    r, n = np.zeros((40, 30)), np.zeros((40, 30))
    r[:, :8] = n[:8, :] = 1
    of = lambda shape, k: [(shape.copy(), 40, 25) for _ in range(k)]
    assert set(F.alphabet({'R': of(r, 5), 'N': of(r, 2) + of(n, 1), 'S': of(n, 4), 'T': of(n, 2)})) == {'R', 'S'}
    assert set(F.alphabet({'A': of(r, 6) + of(n, 4), 'S': of(n, 9) + of(r, 1)})) == {'S'}          # two letters under one name; one slip
    assert set(F.alphabet({'I': of(r, 3), 'J': of(r, 4)})) == {'I', 'J'}


def test_letters_only_from_words_without_a_doubt(tmp_path):
    import json
    words = [q + rest for q in 'KLOSTERMAUN' for rest in ('ameruna', 'onnema', 'erunom')]
    ix = _printed(tmp_path, words + ['klostermauern'])
    assert F.doubted(ix) == set() and F.set_capitals(ix)
    (tmp_path / 'ocr_words.json').write_text(json.dumps({'words': {w: ['fix', []] if w[0] == 'A' else None for w in words}}))
    assert F.doubted(ix) == {'Aameruna', 'Aonnema', 'Aerunom'} and F.set_capitals(ix) is None


def test_the_words_in_the_fonts(tmp_path):
    import typeset
    (tmp_path / 'broken.ttf').write_text('no font')
    specs = [typeset.library_font('Crimson Text'), typeset.library_font('Libre Bodoni Bold'), None, str(tmp_path / 'broken.ttf')]
    wide = F.in_fonts(F.WORDS, specs, 600, '#ffffff', '#102030')
    assert wide[2] is None and wide[3] is None
    assert wide[0].height == wide[1].height and wide[0].width < wide[1].width <= 600          # one size, the fonts' own widths
    assert wide[0].getpixel((0, 0)) == (0x10, 0x20, 0x30) and len(wide[0].getcolors(100000)) > 5
    narrow = F.in_fonts(F.WORDS, specs[:2], 250, '#ffffff', '#102030')
    assert narrow[1].width <= 250 and narrow[0].height < wide[0].height
