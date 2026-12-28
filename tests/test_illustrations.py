"""Illustration detector on synthetic pages: text is never an illustration,
a line drawing is found as one figure, and a caption under it stays text."""
import cv2
import numpy as np

import illustrations as ill


def glyph_line(img, x0, x1, y, rng):
    """A line of word-like groups of letter-sized rectangles (glyph height ~9 px)."""
    x = x0
    while x < x1:
        for _ in range(int(rng.integers(3, 9))):
            w = int(rng.integers(3, 8)); h = int(rng.integers(8, 11))
            if x + w >= x1:
                return
            cv2.rectangle(img, (x, y + 10 - h), (x + w, y + 10), 25, -1)
            x += w + int(rng.integers(1, 3))
        x += int(rng.integers(6, 10))


def text_page(w=900, h=1300, n_lines=30, y0=700, seed=3):
    rng = np.random.default_rng(seed)
    img = np.full((h, w), 235, np.uint8)
    for i in range(n_lines):
        glyph_line(img, 120, 780, y0 + i * 18, rng)
    return img, rng


def draw_figure(img, box):
    """Thin-line technical drawing: frame, diagonals, arcs, dimension ticks."""
    x1, y1, x2, y2 = box
    cv2.rectangle(img, (x1, y1), (x2, y2), 30, 1)
    cv2.line(img, (x1, y1), (x2, y2), 30, 1)
    cv2.line(img, (x1, y2), (x2, y1), 30, 1)
    cv2.ellipse(img, ((x1 + x2) // 2, (y1 + y2) // 2), ((x2 - x1) // 3, (y2 - y1) // 3), 0, 0, 360, 30, 1)
    for k in range(6):
        xx = x1 + 20 + k * (x2 - x1 - 40) // 5
        cv2.line(img, (xx, y1 + 20), (xx, y2 - 20), 30, 1)


def to_rgb(g):
    return cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)


def test_plain_text_page_has_no_illustration():
    img, _ = text_page(y0=200, n_lines=45)
    assert ill.detect_line_art(img, 'R') == []


def test_line_drawing_found_and_caption_left_as_text():
    img, rng = text_page(y0=700, n_lines=25)
    fig = (150, 200, 700, 500)
    draw_figure(img, fig)
    # caption: two short lines 14 px below the figure
    glyph_line(img, 150, 330, 514, rng)
    glyph_line(img, 150, 280, 532, rng)
    found = ill.detect_line_art(img, 'R')
    assert len(found) == 1
    x1, y1, x2, y2 = found[0]['bbox']
    # figure covered...
    assert x1 <= fig[0] + 3 and y1 <= fig[1] + 3 and x2 >= fig[2] - 3 and y2 >= fig[3] - 3
    # ...but the caption (starts at y=514) and the body text (y >= 700) are not
    assert y2 < 514


def test_tonal_photo_is_detected():
    img, _ = text_page(y0=800, n_lines=20)
    cv2.rectangle(img, (200, 150), (500, 450), 90, -1)          # mid-dark halftone-like block
    rng = np.random.default_rng(0)
    noise = rng.integers(0, 60, (300, 300)).astype(np.uint8)
    img[150:450, 200:500] = np.clip(img[150:450, 200:500].astype(int) - noise, 0, 255).astype(np.uint8)
    found = ill.detect_tonal_images(to_rgb(img))
    assert len(found) == 1
    x1, y1, x2, y2 = found[0]['bbox']
    assert abs(x1 - 200) <= 3 and abs(y1 - 150) <= 3 and abs(x2 - 500) <= 4 and abs(y2 - 450) <= 4


def test_mask_box_pads_small_so_captions_directly_below_stay_readable():
    photo = {'detector': 'tonal', 'bbox': [100, 100, 200, 200]}
    art = {'detector': 'line_art', 'bbox': [100, 100, 200, 200]}
    # A caption can sit only ~6 working px under a photo (crop of a 600 DPI page).
    assert ill.mask_box(photo) == [96, 96, 204, 204]
    assert ill.mask_box(art) == [96, 95, 204, 205]


def stem_line(img, x0, x1, y):
    """A letter-spaced line in a thin face as a pale scan shows it: each letter is two 1-px stems, the hairline
    joins are lost, so no piece looks like a letter."""
    x = x0
    while x < x1 - 20:
        for _ in range(5):
            img[y:y + 8, x] = 60; img[y + 2:y + 8, x + 4] = 60
            x += 9
        x += 14


def test_footnotes_with_a_rule_and_a_thin_line_are_not_a_drawing():
    """Scan 0010 p71: a footnote block (a dashed rule, notes in small type, one letter-spaced line in a thin face)
    was found as a line drawing.  Mostly text-line ink in the box -> text, not a figure."""
    img, rng = text_page(n_lines=12, y0=300)
    y = 300 + 12 * 18 + 14
    for x in range(120, 780, 40):
        img[y:y + 2, x:x + 36] = 70                       # footnote rule, dashed
    for i in range(6):
        if i == 2:
            stem_line(img, 120, 780, y + 10 + i * 16)
        else:
            glyph_line(img, 120, 780, y + 10 + i * 16, rng)
    assert ill.detect_line_art(img, 'L') == []


def test_mostly_text_measures_ink_inside_the_box():
    ink = np.zeros((100, 100), np.uint8); ink[10:90, 10:90:3] = 255
    text = np.zeros((100, 100), bool); text[10:70, 10:90:3] = True
    assert ill._mostly_text(ink, text, (0, 0, 100, 100))
    assert not ill._mostly_text(ink, np.zeros_like(text), (0, 0, 100, 100))


def _justified_end(img, rng, gap):
    """Scan 0019 p29: the last word of the text stands ``gap`` px after its line, a thin footnote rule in pieces below."""
    glyph_line(img, 120, 780, 300, rng)
    glyph_line(img, 120, 700, 324, rng)
    img[325:335, 680:700:4] = 25; img[325:335, 681:700:4] = 25; img[334, 680:700] = 25      # it ends exactly at 700
    glyph_line(img, 700 + gap, 700 + gap + 42, 324, rng)
    img[314:316, 722] = 40                                    # a loose dot above it
    img[366, 120:600] = 60
    img[366, 690:780] = 60


def test_the_last_word_of_a_justified_line_and_a_rule_are_not_a_drawing(monkeypatch):
    img, rng = text_page(n_lines=0)
    _justified_end(img, rng, 26)
    assert ill.detect_line_art(img, 'L') == []
    monkeypatch.setattr(ill, 'LINE_END_GAP', 0)
    assert len(ill.detect_line_art(img, 'L')) == 1            # what the rule is for


def test_line_ends_are_glyphs_in_the_row_and_near():
    st = np.array([[0, 0, 0, 0, 0], [100, 100, 400, 16, 0], [525, 102, 40, 9, 0], [50, 104, 20, 9, 0], [560, 102, 40, 9, 0],
                   [525, 112, 40, 9, 0], [525, 102, 40, 30, 0], [525, 102, 40, 9, 0], [525, 108, 40, 1, 0]])
    line = np.arange(9) == 1
    glyphs = np.arange(9) != 7
    glyphs[0] = False
    #   the word after the line and the one before it; not: too far, in the next row, too high, no glyphs, a rule
    assert np.nonzero(ill._line_ends(st, line, glyphs))[0].tolist() == [2, 3]


def test_a_labelled_drawing_beside_text_is_still_found():
    img, rng = text_page(y0=700, n_lines=20)
    draw_figure(img, (150, 200, 500, 500))
    for y in (240, 330, 420):
        glyph_line(img, 520, 640, y, rng)                     # labels, with a short piece of each at the drawing
        glyph_line(img, 440, 470, y, rng)
    found = ill.detect_line_art(img, 'R')
    assert len(found) == 1 and found[0]['bbox'][0] <= 152 and found[0]['bbox'][3] >= 498


# ------------------------------------------------------------------ a corner of the sheet in shade
def shaded_page(photo=False):
    """A page of text whose paper gets dark towards the lower right corner, darker than the limit for a photograph."""
    img, rng = text_page(y0=300, n_lines=45)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    d = np.clip(1 - np.hypot((900 - xx) / 420.0, (1300 - yy) / 620.0), 0, 1)
    out = img * (1 - 0.5 * d)
    if photo:
        noise = cv2.GaussianBlur(rng.integers(0, 255, (300, 260)).astype(np.float32), (0, 0), 9)
        out[900:1200, 560:820] = 40 + 110 * (noise - noise.min()) / np.ptp(noise)
    out = out.astype(np.uint8)
    return cv2.cvtColor(out, cv2.COLOR_GRAY2RGB)


def test_a_dark_corner_of_the_sheet_is_no_photograph(monkeypatch):
    page = shaded_page()
    assert ill.detect_tonal_images(page, 'R', (20, 20, 20, 20)) == []
    monkeypatch.setattr(ill, '_paper_in_shade', lambda *_: False)        # it is dark enough for the fixed limit alone
    assert len(ill.detect_tonal_images(page, 'R', (20, 20, 20, 20))) == 1


def test_a_photograph_in_the_dark_corner_is_still_found():
    got = ill.detect_tonal_images(shaded_page(photo=True), 'R', (20, 20, 20, 20))
    x1, y1, x2, y2 = got[0]['bbox']
    assert len(got) == 1 and x1 <= 565 and y1 <= 905 and x2 >= 815 and y2 >= 1195


def test_scans_read_with_such_a_picture_are_offered_again(tmp_path):
    import json
    import spreads
    import version
    pages = []
    for scan, photo, box in (('0001', False, [640, 900, 880, 1280]), ('0002', True, [560, 900, 820, 1200])):
        cv2.imwrite(str(tmp_path / (scan + '.png')), shaded_page(photo)[:, :, 0])
        pages.append({'page': len(pages) + 1, 'image': scan + '.png', 'source_tiff': scan + '.tif', 'width': 900, 'height': 1300, 'blocks': [
            {'block_id': scan, 'kind': 'figure', 'role': 'illustration', 'detector': 'tonal', 'bbox': box, 'captions': ['c']}]})
        s3 = tmp_path / 'stages' / scan / 's3'
        s3.mkdir(parents=True)
        (s3 / 'page_structure_stage3.json').write_text('{}')
        (s3.parent / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': '0.135', 'fraktur_words': True}))
    doc = {'pages': pages, 'units': []}
    assert ill.shaded_pictures(doc, tmp_path) == {'0001'}
    (tmp_path / 'document.json').write_text(json.dumps(doc))
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {'0001': 'shade'}
    spreads.stamp_reading(tmp_path / 'stages' / '0001')
    assert spreads.outdated_why(tmp_path, ['0001', '0002']) == {}
