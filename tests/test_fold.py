"""The fold of an open spread: a line or a step that runs the whole height of the book, whatever is printed beside it."""
import numpy as np
import pytest

import stage1

W, H, PAPER = 1800, 1300, 225


def spread(fold, x=900):
    """A synthetic open book on a dark table, two text columns, a fold of the given kind at ``x``."""
    g = np.full((H, W), 60, np.float32)
    g[40:H - 40, 30:W - 30] = PAPER
    for y in range(150, H - 150, 23):                       # text lines, the left column ragged
        g[y:y + 8, x - 700:x - 150 - (y * 7) % 60:3] = 50
        g[y:y + 8, x + 110:x + 650:3] = 50
    rows = slice(40, H - 40)
    if fold == 'shadow':                                    # a narrow, slightly darker band
        g[rows, x - 5:x + 5] -= 18
    elif fold == 'bright':                                  # the page curves into the light, only a hairline is dark
        g[rows, x - 25:x] += 14
        g[rows, x - 2:x + 1] -= 24
    elif fold == 'step':                                    # bright left page, right page in a shadow that fades out
        g[rows, x - 80:x] += 20
        g[rows, x:x + 200] -= np.linspace(35, 0, 200)
    noise = np.random.default_rng(1).normal(0, 2, (H, W))
    return np.repeat(np.clip(g + noise, 0, 255).astype(np.uint8)[:, :, None], 3, axis=2)


def photo(rgb, x1, x2, y1=120, y2=900, grey=70):
    rgb[y1:y2, x1:x2] = grey                                # 60 % of the height: the median of its columns is the photo
    return rgb


@pytest.mark.parametrize('fold', ['shadow', 'bright', 'step'])
def test_fold_between_text_columns(fold):
    assert abs(stage1.detect_gutter(spread(fold)) - 900) <= 8


@pytest.mark.parametrize('fold', ['shadow', 'bright', 'step'])
def test_a_tall_photo_is_not_the_fold(fold):
    assert abs(stage1.detect_gutter(photo(spread(fold), 300, 780)) - 900) <= 8
    assert abs(stage1.detect_gutter(photo(spread(fold), 1010, 1500)) - 900) <= 8


def test_book_not_centred_on_the_scan():
    assert abs(stage1.detect_gutter(spread('shadow', x=1170)) - 1170) <= 8


def test_tilted_fold():
    rgb = photo(spread('shadow'), 300, 780)
    for y in range(H):
        rgb[y] = np.roll(rgb[y], int(round((y - H / 2) * .006)), axis=0)     # 8 px over the height
    assert abs(stage1.detect_gutter(rgb) - 900) <= 8


def test_scan_size_does_not_matter():
    rgb = photo(spread('shadow'), 300, 780)
    big = rgb.repeat(2, axis=0).repeat(2, axis=1)
    assert abs(stage1.detect_gutter(big) - 1800) <= 16
