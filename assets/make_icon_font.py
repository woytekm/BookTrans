"""Makes assets/versio_icons.ttf: the line icons of the program as a font (needs fontTools and shapely, only for this script).

A font, because Tk draws images at one pixel per point: on a high-resolution screen they are soft, while text is sharp.
Each icon is drawn on a field of 24 x 24 with lines of one width; its letter is in ``ICONS`` of ``src/versio/gui_icons.py``.

    python3 assets/make_icon_font.py
"""
import math
import sys
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.bezierTools import cubicPointAtT, quadraticPointAtT
from fontTools.pens.basePen import BasePen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src' / 'versio'))
from gui_icons import ARCS, ICONS                          # noqa: E402

OUT = ROOT / 'assets' / 'versio_icons.ttf'
UNIT = 1000                                          # font units for the field of 24
WIDTH = 1.5                                          # of the lines, on the field of 24
BOLD = {'check': 2.4, 'back': 2.6, 'forward': 2.6}    # icons with thicker lines


def cells(rows, cols, gap=2.9):
    """Pages in rows and columns, each a small upright box."""
    wide, high = (18.4 - gap * (cols - 1)) / cols, (18.4 - gap * (rows - 1)) / rows
    wide = min(wide, 0.86 * high)
    left = 12 - (cols * wide + (cols - 1) * gap) / 2
    return ''.join('M%.2f %.2fh%.2fv%.2fh%.2fz' % (left + c * (wide + gap), 2.8 + r * (high + gap), wide, high, -wide) for r in range(rows) for c in range(cols))


PATHS = {                                            # lines; an icon can also have a letter (LETTERS), thinner lines (FINE) and sparks (SPARKS)
    'pipeline': 'M4.5 3.5v17M1.7 17.6 4.5 20.5 7.3 17.6M11.5 2.8h8.5v4.4h-8.5zM11.5 9.8h8.5v4.4h-8.5zM11.5 16.8h8.5v4.4h-8.5zM15.75 7.2v2.6M15.75 14.2v2.6',
    'correct': 'M15.5 6h6.5M15.5 10h4M21.8 13.6l-5.4 5.4-2.5.7.7-2.5 5.4-5.4z',
    'apply': 'M12 3v9M8.5 8.8 12 12.3l3.5-3.5M7 5H5.5A1.5 1.5 0 0 0 4 6.5v13A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5v-13A1.5 1.5 0 0 0 18.5 5H17M8 16h8',
    'translate': 'M10.6 14h4M12.9 12.2 14.7 14 12.9 15.8M16.4 18.2 19.7 9.8 23 18.2M17.6 15.4h4.2',
    'render': 'M9.4 3.5H3.2V20.5H16.7V14.6M6.2 11.3h2.8M6.2 14.4h4.6M6.2 17.5h7.5',
    'pages': 'M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01',
    'scans': 'M8.5 1.2V11.5h10.6M4.9 4.3H15.5v10.4',
    'projects': 'M2.8 8.2H15.4V21.4H2.8zM6.2 5.1H18.5V18.2M9.4 2H21.4V15',
    'glossary': 'M5 18.5V5A1.5 1.5 0 0 1 6.5 3.5H19V17H6.5A1.5 1.5 0 0 0 5 18.5 2 2 0 0 0 7 20.5h12V17M9 7.5h6',
    'settings': 'M4 7h9M17 7h3M4 17h3M11 17h9M13 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M7 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
    'check': 'M5 12.5 10 17.5 19.5 7',
    'back': 'M20 12H4.5M11 5.5 4.5 12 11 18.5',
    'forward': 'M4 12h15.5M13 5.5 19.5 12 13 18.5',
    'zoom_out': 'M3.8 10.4a6.6 6.6 0 1 0 13.2 0a6.6 6.6 0 1 0-13.2 0M15.2 15.2 20.5 20.5M7.6 10.4h5.6',
    'zoom_in': 'M3.8 10.4a6.6 6.6 0 1 0 13.2 0a6.6 6.6 0 1 0-13.2 0M15.2 15.2 20.5 20.5M7.6 10.4h5.6M10.4 7.6v5.6',
    'zoom_fit': 'M3.5 8.5v-5h5M15.5 3.5h5v5M20.5 15.5v5h-5M8.5 20.5h-5v-5M8.5 7.5h7v9h-7z',
    'sheet_2x2': cells(2, 2),
    'sheet_2x3': cells(2, 3),
    'sheet_3x3': cells(3, 3),
    'zoom_full': 'M4.8 8 7.6 6V18M16.4 8 19.2 6V18M12.2 9.8h.01M12.2 14.6h.01',
}


# The Fraktur A of STIX Two Math (Copyright 2001-2021 The STIX Fonts Project Authors, SIL Open Font License: OFL-icons.txt), 10 high
FRAKTUR_A = (
    'M8.9 8.76 8.73 8.46 7.84 8.83 C7.69 8.67 7.46 8.44 7.46 7.93V3 C7.46 1.63 7.51 0.79 8.85 0.37 L8.75 0 L5.85 1.2 C5.95 1.87 5.95 2.68 5.95 3.7V7.77 '
    'L4.03 8.76 C3.57 8.31 3.1 7.8 2.41 7.41 C4.11 6.38 5.29 5.09 5.29 3.16 C5.29 1.08 3.93 0.01 2.41 0.01 C1.05 0.01 0 0.85 0 2.09 C0 3.54 1.44 3.76 1.44 '
    '4.83 C1.44 5.52 0.85 5.94 0.49 6.08 L0.61 6.4 C1.5 6.17 2.72 5.36 2.72 4.21 C2.72 2.97 1.28 2.45 1.28 1.35 C1.28 0.73 1.76 0.43 2.28 0.43 C3.46 0.43 '
    '3.67 1.97 3.67 3.17 C3.67 5.89 2.56 7.12 0.56 8.01V8.23 C1.25 8.46 2.39 9.25 2.93 9.99 L5.95 8.23 C5.99 9.15 6.3 9.65 6.92 10Z ')
LETTERS = {'correct': (FRAKTUR_A, 0.9, 6.4, 1.24), 'translate': (FRAKTUR_A, 0.9, 9.4, 0.92), 'projects': (FRAKTUR_A, 5.1, 10.9, 0.78)}       # letter, left, top, size
O, C, R = 'M{0} 19.8a2 2.6 0 1 0 4 0a2 2.6 0 1 0-4 0', 'M{0} 18.1a2 2.6 0 1 0 0 3.4', 'M{0} 22.4v-5.2h1.7a1.45 1.45 0 0 1 0 2.9h-1.7M{1} 20.1l1.6 2.3'
FINE = {'scans': (O.format(4.4) + C.format(13.6) + R.format(15.9, 17.5), 1.15)}                     # lines, their width

SPARKS = {'render': ((14.3, 8.1, 4.8), (19.4, 3.9, 2.0), (19.7, 12.7, 1.8))}                        # middle and size of each


class Lines(BasePen):
    """The path as lists of points."""

    def __init__(self):
        super().__init__(None)
        self.lines = []

    def _moveTo(self, p):
        self.lines.append([p])

    def _lineTo(self, p):
        self.lines[-1].append(p)

    def _curveToOne(self, a, b, c):
        p = self._getCurrentPoint()
        self.lines[-1] += [cubicPointAtT(p, a, b, c, k / 12) for k in range(1, 13)]

    def _qCurveToOne(self, a, b):
        p = self._getCurrentPoint()
        self.lines[-1] += [quadraticPointAtT(p, a, b, k / 12) for k in range(1, 13)]

    def _closePath(self):
        self.lines[-1].append(self.lines[-1][0])


def stroke(path, width):
    pen = Lines()
    parse_path(path, pen)
    return unary_union([(LineString(p) if len(set(p)) > 1 else Point(p[0])).buffer(width / 2, quad_segs=8) for p in pen.lines])


def spark(x, y, size, waist=0.17):
    """A star with four points and hollow sides, its points as round as the ends of the lines."""
    pts = []
    for q in range(4):
        (ax, ay), (bx, by) = [(math.cos(a), math.sin(a)) for a in (q * math.pi / 2, (q + 1) * math.pi / 2)]
        pts += [quadraticPointAtT((ax, ay), (waist * (ax + bx), waist * (ay + by)), (bx, by), k / 12) for k in range(12)]
    return Polygon([(x + size * a, y + size * b) for a, b in pts]).buffer(0.22, quad_segs=4)


def letter(path, left, top, size, bolder=0.12):
    """A letter by its outline (a contour inside another one is a hole), a little bolder so that thin strokes stay visible."""
    pen, out = Lines(), Polygon()
    parse_path(path, pen)
    for p in pen.lines:
        out = out.symmetric_difference(Polygon([(left + x * size, top + y * size) for x, y in p]).buffer(0))
    return out.buffer(bolder, quad_segs=4)


# The logo, also drawn by make_icon.py: an open book with a Fraktur A at the left and an A of today at the right, an arrow from one to the other.
# Its parts are letters of the font of their own, all on the same field, so that each can have its own colour.
BOOK = 'M12 11 2.8 9.4V19.6L12 21.6 21.2 19.6V9.4L12 11V21.6'
SLANT, LETTER_HIGH, LETTER_AT = 0.16, 6.6, (7.35, 16.65, 15.6)       # of the pages; of the letters; their middles across, and down
START, TIP, RISE = (4.8, 6.7), (19.2, 6.3), 2.0                      # of the arrow: its ends, and how far it bends upwards
THIN, STRONG = (0.78, 1.65, 0.0), (1.08, 2.3, 0.12)                  # lines of the book and of the A of today, added to the Fraktur A: in the window; in the icon
SHAFT, HEAD, SPREAD = 2.3, 4.8, math.radians(36)                     # its width, the length of the sides of its head and their angle


def on_page(shape, x, slant):
    """A letter at its size in the middle of a page, slanted like it."""
    x1, y1, x2, y2 = shape.bounds
    k = LETTER_HIGH / (y2 - y1)
    shape = affinity.scale(affinity.translate(shape, -(x1 + x2) / 2, -(y1 + y2) / 2), k, k, origin=(0, 0))
    return affinity.affine_transform(shape, [1, 0, slant, 1, x, LETTER_AT[2]])


def on_arrow(t):
    return START[0] + (TIP[0] - START[0]) * t, START[1] + (TIP[1] - START[1]) * t - 4 * RISE * t * (1 - t)


def logo(weight=THIN):
    """name -> shape of each part; ``weight``: of the book and the letters, the arrow has one.  The shaft is in ``ARCS`` pieces, so that a light can go along it, and ends inside the head."""
    book, modern, more = weight
    old = letter(FRAKTUR_A, 0, 0, 1, 0)
    new = unary_union([stroke('M0 10 3.9 0 7.8 10', modern), stroke('M1.4 6.6H6.4', modern)])
    out = {'logo_book': stroke(BOOK, book), 'logo_left': on_page(old, LETTER_AT[0], SLANT).buffer(more), 'logo_right': on_page(new, LETTER_AT[1], -SLANT)}
    (x, y), before = TIP, on_arrow(0.925)
    a = math.atan2(y - before[1], x - before[0])
    sides = [(x - HEAD * math.cos(a + s), y - HEAD * math.sin(a + s)) for s in (SPREAD, -SPREAD)]
    out['logo_head'] = Polygon([(x + 0.2 * math.cos(a), y + 0.2 * math.sin(a)), *sides]).buffer(0.35, quad_segs=8)
    end = 1 - 0.7 * HEAD * math.cos(SPREAD) / math.dist(START, TIP)
    for k in range(ARCS):
        piece = LineString([on_arrow(end * (k + j / 6) / ARCS) for j in range(7)] + [on_arrow(end * (k + 1.05) / ARCS)])     # no gap between two
        out['logo_arc%d' % (k + 1)] = piece.buffer(SHAFT / 2, quad_segs=8, cap_style='flat')
    out['logo_arc1'] = unary_union([out['logo_arc1'], Point(START).buffer(SHAFT / 2, quad_segs=8)])
    return out


LOGO = logo()


def shape(name, width):
    if name in LOGO:
        return LOGO[name]
    parts = [stroke(PATHS[name], width)]
    if name in LETTERS:
        parts.append(letter(*LETTERS[name]))
    if name in FINE:
        parts.append(stroke(*FINE[name]))
    parts += [spark(*s) for s in SPARKS.get(name, ())]
    return unary_union(parts)


def glyph(name, width):
    pen, s = TTGlyphPen(None), shape(name, width)
    for poly in getattr(s, 'geoms', [s]):
        poly = orient(poly.simplify(0.01), -1)
        for ring in (poly.exterior, *poly.interiors):
            pts = [(round(x * UNIT / 24), round((24 - y) * UNIT / 24)) for x, y in ring.coords[:-1]]
            pen.moveTo(pts[0])
            for p in pts[1:]:
                pen.lineTo(p)
            pen.closePath()
    return pen.glyph()


def main():
    names = ['.notdef', *ICONS]
    fb = FontBuilder(UNIT, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): n for n, c in ICONS.items()})
    fb.setupGlyf({'.notdef': TTGlyphPen(None).glyph(), **{n: glyph(n, BOLD.get(n, WIDTH)) for n in ICONS}})
    glyphs = fb.font['glyf']                         # the margin at the left is part of the drawing
    fb.setupHorizontalMetrics({n: (UNIT, getattr(glyphs[n], 'xMin', 0)) for n in names})
    fb.setupHorizontalHeader(ascent=UNIT, descent=0)
    fb.setupNameTable({'familyName': 'Versio Icons', 'styleName': 'Regular', 'psName': 'VersioIcons-Regular', 'uniqueFontIdentifier': 'VersioIcons'})
    fb.setupOS2(sTypoAscender=UNIT, sTypoDescender=0, usWinAscent=UNIT, usWinDescent=0)
    fb.setupPost()
    fb.font['head'].created = fb.font['head'].modified = 0           # the same file each time
    fb.font.recalcTimestamp = False
    fb.save(OUT)
    print(OUT, OUT.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
