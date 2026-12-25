#!/usr/bin/env python3
"""Draws assets/booktrans_icon.png (the GUI's window / Dock icon): an open old book on a dark tile, grey type on the
left page, warm type on the right one, a turning arrow above - a scanned book becoming its translation.
booktrans_icon_busy.png is the same with a stopwatch, shown while something is running.
Run again after changing it: python3 assets/make_icon.py"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024                                   # drawn at 2x, saved at 512
OUT = Path(__file__).with_name('booktrans_icon.png')


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def main():
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    # tile: vertical gradient, rounded
    grad = Image.new('RGB', (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        gd.line([(0, y), (S, y)], fill=lerp((44, 62, 92), (18, 24, 38), y / S))
    mask = Image.new('L', (S, S), 0)
    m = 80
    ImageDraw.Draw(mask).rounded_rectangle([m, m, S - m, S - m], radius=190, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # book shadow
    sh = Image.new('L', (S, S), 0)
    ImageDraw.Draw(sh).ellipse([210, 760, 814, 840], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(28))
    img.paste((0, 0, 0, 255), (0, 0), Image.eval(sh, lambda v: v * 0.7))
    d = ImageDraw.Draw(img)

    cx, top, bot = S // 2, 430, 790
    paper, edge = (243, 232, 204), (196, 178, 140)
    # page stack (edges) then the two pages, slightly curved
    for k, col in ((22, edge), (11, (226, 211, 176)), (0, paper)):
        left = [(cx, top + 30 + k), (cx - 300 - k, top - 10 + k), (cx - 300 - k, bot - 30 + k), (cx, bot + k)]
        right = [(cx, top + 30 + k), (cx + 300 + k, top - 10 + k), (cx + 300 + k, bot - 30 + k), (cx, bot + k)]
        d.polygon(left, fill=col)
        d.polygon(right, fill=col)
    d.line([(cx, top + 30), (cx, bot)], fill=(170, 150, 112), width=6)      # the gutter

    def lines(x0, x1, colour, n=7, short=(3, 6)):
        """Type lines on a page from x0 (outer edge side) to x1 (gutter side); the page dips towards the gutter."""
        for i in range(n):
            y = top + 60 + i * (bot - top - 150) / (n - 1)
            xa, xb = min(x0, x1), max(x0, x1)
            if i in short:                       # a paragraph's last line: short, flush left
                xb = xa + (xb - xa) * 0.5
            dip = lambda x: 26 * (1 - abs(x - cx) / 300)
            d.line([(xa, y + dip(xa)), (xb, y + dip(xb))], fill=colour, width=20)

    # left page: the old print (grey-brown), right page: the translation (warm red)
    lines(cx - 255, cx - 45, (120, 108, 92))
    lines(cx + 255, cx + 45, (196, 64, 52))

    # turning arrow over the book, left -> right
    import math
    gold = (255, 196, 92)
    ccx, ccy, r = cx, 400, 215
    a0, a1 = 205, 330                            # degrees, PIL convention (clockwise from 3 o'clock)
    d.arc([ccx - r, ccy - r, ccx + r, ccy + r], start=a0, end=a1, fill=gold, width=36)
    t = math.radians(a1)
    ex, ey = ccx + r * math.cos(t), ccy + r * math.sin(t)
    tx, ty = -math.sin(t), math.cos(t)           # direction of travel at the end (clockwise)
    nx, ny = math.cos(t), math.sin(t)            # outward normal
    L, W = 70, 52
    d.polygon([(ex + tx * L, ey + ty * L), (ex + nx * W - tx * 8, ey + ny * W - ty * 8),
               (ex - nx * W - tx * 8, ey - ny * W - ty * 8)], fill=gold)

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
    dark, gold, face = (18, 24, 38), (255, 196, 92), (255, 255, 255)
    disc = lambda q, col: d.ellipse([cx - q, cy - q, cx + q, cy + q], fill=col)
    d.rounded_rectangle([cx - 78, cy - r - 100, cx + 78, cy - r - 8], radius=30, fill=dark)     # the button, with a dark rim
    disc(r + 24, dark)
    d.rounded_rectangle([cx - 56, cy - r - 80, cx + 56, cy - r - 30], radius=16, fill=gold)
    d.rectangle([cx - 24, cy - r - 40, cx + 24, cy - r + 10], fill=gold)
    disc(r, gold)
    disc(r - 42, face)
    d.pieslice([cx - 128, cy - 128, cx + 128, cy + 128], start=-90, end=30, fill=(196, 64, 52))    # the time gone by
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
