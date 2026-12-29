#!/usr/bin/env python3
"""Draws assets/booktrans_icon.png (the GUI's window / Dock icon): the logo of the program on a dark tile: an open book in
light grey, the original at the left in light yellow, its translation at the right in light blue, a glowing arrow from one to the other.  The same drawing is in the foot of the
window (its paths are in make_icon_font.py; needs fontTools and shapely).
booktrans_icon_busy.png is the same with a stopwatch, shown while something is running.
Run again after changing it: python3 assets/make_icon.py"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from make_icon_font import PATHS, Lines, parse_path

S = 1024                                   # drawn at 2x, saved at 512
OUT = Path(__file__).with_name('booktrans_icon.png')


GREY, YELLOW, BLUE, PINK = (206, 207, 210), (240, 222, 158), (146, 204, 242), (240, 150, 178)
TILE = (30, 33, 42), (12, 13, 17)          # its colour at the top and at the bottom
FIELD, LEFT, TOP = 27.6, 181, 172          # px for one unit of the field of 24 of the logo, and where that field begins


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def lines(name):
    """A part of the logo as lists of points on the picture."""
    pen = Lines()
    parse_path(PATHS[name], pen)
    return [[(LEFT + x * FIELD, TOP + y * FIELD) for x, y in p] for p in pen.lines]


def stroke(size, paths, width):
    """A mask of the lines, with round ends."""
    m = Image.new('L', (size, size), 0)
    d = ImageDraw.Draw(m)
    for p in paths:
        d.line(p, fill=255, width=width, joint='curve')
        for x, y in (p[0], p[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=255)
    return m


def neon(img, tile, paths, colour, width, strength=1.0, glow=1.0):
    """Lines that glow: a wide and a narrow halo (``glow``: how strong), the line, and its lighter middle."""
    line = stroke(img.width, paths, width)
    for blur, much in ((46, 0.55), (16, 0.6)):
        halo = ImageChops.multiply(line.filter(ImageFilter.GaussianBlur(blur)), tile)          # no light beside the tile
        img.paste(colour, (0, 0), halo.point(lambda v, m=much: min(255, int(v * m * strength * glow * 1.6))))
    img.paste(colour, (0, 0), line.point(lambda v: int(v * strength)))
    core = stroke(img.width, paths, max(2, width // 3)).filter(ImageFilter.GaussianBlur(3))
    img.paste(lerp(colour, (255, 255, 255), 0.7), (0, 0), core.point(lambda v: int(v * 0.8 * strength)))


def main():
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    grad = Image.new('RGB', (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        gd.line([(0, y), (S, y)], fill=lerp(*TILE, y / S))
    mask = Image.new('L', (S, S), 0)
    m = 80
    ImageDraw.Draw(mask).rounded_rectangle([m, m, S - m, S - m], radius=190, fill=255)
    img.paste(grad, (0, 0), mask)
    neon(img, mask, lines('logo_left'), YELLOW, 24, 0.95, 0.6)
    neon(img, mask, lines('logo_right'), BLUE, 24, 0.95, 0.6)
    neon(img, mask, lines('logo_book'), GREY, 30, 1.0, 0.18)
    arc = [p for k in range(1, 7) for p in lines('logo_arc%d' % k)[0]]
    neon(img, mask, [arc] + lines('logo_head'), PINK, 34)

    img.resize((512, 512), Image.LANCZOS).save(OUT)
    print('wrote', OUT)
    make_icns(img, m)
    busy = OUT.with_name('booktrans_icon_busy.png')
    stopwatch(img.copy()).resize((512, 512), Image.LANCZOS).save(busy)
    print('wrote', busy)


def stopwatch(img):
    """A stopwatch over the lower right corner, large and plain: in the Dock the icon is often under 60 px."""
    d = ImageDraw.Draw(img)
    cx, cy, r = 735, 735, 205
    dark, gold, face = (14, 15, 20), PINK, (236, 246, 248)
    disc = lambda q, col: d.ellipse([cx - q, cy - q, cx + q, cy + q], fill=col)
    d.rounded_rectangle([cx - 78, cy - r - 100, cx + 78, cy - r - 8], radius=30, fill=dark)     # the button, with a dark rim
    disc(r + 24, dark)
    d.rounded_rectangle([cx - 56, cy - r - 80, cx + 56, cy - r - 30], radius=16, fill=gold)
    d.rectangle([cx - 24, cy - r - 40, cx + 24, cy - r + 10], fill=gold)
    disc(r, gold)
    disc(r - 42, face)
    d.pieslice([cx - 128, cy - 128, cx + 128, cy + 128], start=-90, end=30, fill=(58, 122, 172))    # the time gone by
    d.line([(cx, cy), (cx, cy - 128)], fill=dark, width=26)
    disc(24, dark)
    return img


def make_icns(img, m):
    """assets/BookTrans.icns, the icon of the macOS app (macos/make_app.py): the tile in Apple's grid, 824 of 1024 px (another
    shape gets a grey frame since macOS 26).  Needs ``iconutil`` (macOS)."""
    if not shutil.which('iconutil'):
        return
    k = 824 / (S - 2 * m)
    big = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    big.paste(img.crop((m, m, S - m, S - m)).resize((round((S - 2 * m) * k),) * 2, Image.LANCZOS), (100, 100))
    icns = OUT.with_name('BookTrans.icns')
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / 'BookTrans.iconset'
        d.mkdir()
        for n in (16, 32, 128, 256, 512):
            big.resize((n, n), Image.LANCZOS).save(d / ('icon_%dx%d.png' % (n, n)))
            big.resize((2 * n, 2 * n), Image.LANCZOS).save(d / ('icon_%dx%d@2x.png' % (n, n)))
        subprocess.run(['iconutil', '-c', 'icns', str(d), '-o', str(icns)], check=True)
    print('wrote', icns)


if __name__ == '__main__':
    main()
