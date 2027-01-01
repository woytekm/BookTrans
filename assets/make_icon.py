#!/usr/bin/env python3
"""Draws assets/versio_icon.png (the GUI's window / Dock icon): the logo of the program on a dark tile: an open book in light grey,
a Fraktur A at the left in light yellow, an A of today at the right in light blue, a glowing arrow from one to the other.  The same drawing, with
thinner lines, is in the foot of the window (its shapes are in make_icon_font.py; needs fontTools and shapely).
versio_icon_busy.png is the same with a stopwatch, shown while something is running.
Run again after changing it: python3 assets/make_icon.py"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from shapely.ops import unary_union

from make_icon_font import STRONG, logo

LOGO = logo(STRONG)                        # in the Dock it is often small: stronger lines than in the window
S = 1024                                   # drawn at 2x, saved at 512
OUT = Path(__file__).with_name('versio_icon.png')


GREY, YELLOW, BLUE, INDIGO = (206, 207, 210), (240, 222, 158), (146, 204, 242), (112, 112, 250)
TILE = (74, 78, 94), (0, 0, 0)             # its colour at the top, where the light falls, and at the bottom
EDGE = 5                                   # px: a fine light line along its upper edge
FIELD, LEFT, TOP = 27.6, 181, 172          # px for one unit of the field of 24 of the logo, and where that field begins


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def mask(shape):
    """A shape of the logo as a mask on the picture."""
    m = Image.new('L', (S, S), 0)
    d = ImageDraw.Draw(m)
    for part in getattr(shape, 'geoms', [shape]):
        for ring, fill in ((part.exterior, 255), *((r, 0) for r in part.interiors)):
            if not part.is_empty:
                d.polygon([(LEFT + x * FIELD, TOP + y * FIELD) for x, y in ring.coords], fill=fill)
    return m


def neon(img, tile, shape, colour, glow, rim, light):
    """A shape that glows: a wide and a narrow halo (``glow``: how strong), the shape, and its lighter middle (``rim``: how far from its
    edge that begins, ``light``: how light)."""
    line = mask(shape)
    for blur, much in ((46, 0.55), (16, 0.6)):
        halo = ImageChops.multiply(line.filter(ImageFilter.GaussianBlur(blur)), tile)          # no light beside the tile
        img.paste(colour, (0, 0), halo.point(lambda v, m=much: min(255, int(v * m * glow * 1.6))))
    img.paste(colour, (0, 0), line)
    core = mask(shape.buffer(-rim)).filter(ImageFilter.GaussianBlur(3))
    img.paste(lerp(colour, (255, 255, 255), light), (0, 0), core.point(lambda v: int(v * 0.75)))


def fall(m, most, share):
    """A mask that is ``most`` at the top of the tile and fades to nothing at ``share`` of its height."""
    column = Image.new('L', (1, S))
    for y in range(S):
        t = min(max((y - m) / ((S - 2 * m) * share), 0), 1)
        column.putpixel((0, y), round(most * (1 - t) ** 2))
    return column.resize((S, S))


def light(m):
    """The background: lit from above like the icons of macOS, black at the bottom."""
    column = Image.new('RGB', (1, S))
    for y in range(S):
        t = min(max((y - m) / (S - 2 * m), 0), 1)
        column.putpixel((0, y), lerp(*TILE, t ** 0.8))
    return column.resize((S, S))


def main():
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    m = 80
    box = [m, m, S - m, S - m]
    tile = Image.new('L', (S, S), 0)
    ImageDraw.Draw(tile).rounded_rectangle(box, radius=190, fill=255)
    img.paste(light(m), (0, 0), tile)
    inner = Image.new('L', (S, S), 0)
    ImageDraw.Draw(inner).rounded_rectangle([m + EDGE, m + EDGE, S - m - EDGE, S - m - EDGE], radius=190 - EDGE, fill=255)
    edge = ImageChops.multiply(ImageChops.subtract(tile, inner), fall(m, 105, 0.6))
    img.paste((255, 255, 255), (0, 0), edge)
    neon(img, tile, LOGO['logo_left'], YELLOW, 0.6, 0.22, 0.6)
    neon(img, tile, LOGO['logo_right'], BLUE, 0.6, 0.3, 0.6)
    neon(img, tile, LOGO['logo_book'], GREY, 0.18, 0.33, 0.7)
    neon(img, tile, unary_union([part for name, part in LOGO.items() if name.startswith(('logo_arc', 'logo_head'))]), INDIGO, 1.0, 0.62, 0.38)

    img.resize((512, 512), Image.LANCZOS).save(OUT)
    print('wrote', OUT)
    make_icns(img, m)
    busy = OUT.with_name('versio_icon_busy.png')
    stopwatch(img.copy()).resize((512, 512), Image.LANCZOS).save(busy)
    print('wrote', busy)


def stopwatch(img):
    """A stopwatch over the lower right corner, large and plain: in the Dock the icon is often under 60 px."""
    d = ImageDraw.Draw(img)
    cx, cy, r = 735, 735, 205
    dark, gold, face = (14, 15, 20), INDIGO, (236, 246, 248)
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
    """assets/Versio.icns, the icon of the macOS app (macos/make_app.py): the tile in Apple's grid, 824 of 1024 px (another
    shape gets a grey frame since macOS 26).  Needs ``iconutil`` (macOS)."""
    if not shutil.which('iconutil'):
        return
    k = 824 / (S - 2 * m)
    big = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    big.paste(img.crop((m, m, S - m, S - m)).resize((round((S - 2 * m) * k),) * 2, Image.LANCZOS), (100, 100))
    icns = OUT.with_name('Versio.icns')
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / 'Versio.iconset'
        d.mkdir()
        for n in (16, 32, 128, 256, 512):
            big.resize((n, n), Image.LANCZOS).save(d / ('icon_%dx%d.png' % (n, n)))
            big.resize((2 * n, 2 * n), Image.LANCZOS).save(d / ('icon_%dx%d@2x.png' % (n, n)))
        subprocess.run(['iconutil', '-c', 'icns', str(d), '-o', str(icns)], check=True)
    print('wrote', icns)


if __name__ == '__main__':
    main()
