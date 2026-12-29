"""Makes assets/booktrans_icons.ttf: the line icons of the program as a font (needs fontTools and shapely, only for this script).

A font, because Tk draws images at one pixel per point: on a high-resolution screen they are soft, while text is sharp.
Each icon is drawn on a field of 24 x 24 with lines of one width; its letter is in ``ICONS`` of ``src/booktrans/gui_icons.py``.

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
from shapely.geometry import LineString, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src' / 'booktrans'))
from gui_icons import ARCS, ICONS                          # noqa: E402

OUT = ROOT / 'assets' / 'booktrans_icons.ttf'
UNIT = 1000                                          # font units for the field of 24
WIDTH = 1.5                                          # of the lines, on the field of 24
PATHS = {
    'pipeline': 'M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16M3 12h18M8 8.5h8M8 15.5h5',
    'correct': 'M3 17 7.5 6 12 17M4.6 13.2h5.8M14 7h7M14 11h4M20.5 13.5l-5 5-2.5.7.7-2.5 5-5z',
    'apply': 'M12 3v9M8.5 8.8 12 12.3l3.5-3.5M7 5H5.5A1.5 1.5 0 0 0 4 6.5v13A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5v-13A1.5 1.5 0 0 0 18.5 5H17M8 16h8',
    'translate': 'M3 5.5h10M8 3.5v2M11 5.5c-.8 4-3.6 7-7.5 8.5M5.5 8.5c1.2 2.4 3.3 4.2 6 5.2M12.5 20.5 16.7 11l4.3 9.5M14 17.3h5.5',
    'render': 'M5 3.5h9.5L19 8v12.5H5zM14.5 3.5V8H19M8 11h8M8 17.5h8M8 14.2h5',
    'pages': 'M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01',
    'scans': 'M7 2.5V17h14.5M2.5 7H17v14.5',
    'glossary': 'M5 18.5V5A1.5 1.5 0 0 1 6.5 3.5H19V17H6.5A1.5 1.5 0 0 0 5 18.5 2 2 0 0 0 7 20.5h12V17M9 7.5h6',
    'settings': 'M4 7h9M17 7h3M4 17h3M11 17h9M13 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M7 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
    'check': 'M5 12.5 10 17.5 19.5 7',
}


# The logo, also drawn by make_icon.py: an open book, the original at the left, the translation at the right, an arrow from one to the other.
# Its parts are letters of their own, all on the same field, so that each can have its own colour.
CENTRE, RADIUS, FROM, TO = (12, 9.6), 6.6, 206, 322                    # of the arrow; degrees, clockwise from the right


def on_arc(deg, r=RADIUS):
    return CENTRE[0] + r * math.cos(math.radians(deg)), CENTRE[1] + r * math.sin(math.radians(deg))


def polyline(points):
    return 'M' + 'L'.join('%.3f %.3f' % p for p in points)


def logo():
    step = (TO - FROM) / ARCS
    out = {'logo_book': 'M12 11 2.8 9.4V19.6L12 21.6 21.2 19.6V9.4L12 11V21.6', 'logo_left': 'M5 12.4 9.8 13.2M5 14.9 9.8 15.7M5 17.4 8 17.9',
           'logo_right': 'M14.2 13.2 19 12.4M14.2 15.7 19 14.9M14.2 18.2 17.2 17.7'}
    for k in range(ARCS):
        out['logo_arc%d' % (k + 1)] = polyline([on_arc(FROM + step * (k + j / 6)) for j in range(7)])
    x, y = on_arc(TO)
    out['logo_head'] = 'M%.3f %.3fL%.3f %.3fL%.3f %.3f' % (x - 3.0, y - 0.2, x + 0.4, y + 0.5, x + 0.9, y - 2.9)
    return out


PATHS.update(logo())
LOGO_WIDTH = 1.0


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


def shape(path, width):
    pen = Lines()
    parse_path(path, pen)
    return unary_union([(LineString(p) if len(set(p)) > 1 else Point(p[0])).buffer(width / 2, quad_segs=8) for p in pen.lines])


def glyph(path, width):
    pen, s = TTGlyphPen(None), shape(path, width)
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
    fb.setupGlyf({'.notdef': TTGlyphPen(None).glyph(), **{n: glyph(PATHS[n], 2.4 if n == 'check' else LOGO_WIDTH if n.startswith('logo_') else WIDTH) for n in ICONS}})
    glyphs = fb.font['glyf']                         # the margin at the left is part of the drawing
    fb.setupHorizontalMetrics({n: (UNIT, getattr(glyphs[n], 'xMin', 0)) for n in names})
    fb.setupHorizontalHeader(ascent=UNIT, descent=0)
    fb.setupNameTable({'familyName': 'BookTrans Icons', 'styleName': 'Regular', 'psName': 'BookTransIcons-Regular', 'uniqueFontIdentifier': 'BookTransIcons'})
    fb.setupOS2(sTypoAscender=UNIT, sTypoDescender=0, usWinAscent=UNIT, usWinDescent=0)
    fb.setupPost()
    fb.font['head'].created = fb.font['head'].modified = 0           # the same file each time
    fb.font.recalcTimestamp = False
    fb.save(OUT)
    print(OUT, OUT.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
