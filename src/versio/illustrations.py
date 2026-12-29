#!/usr/bin/env python3
"""Illustration detection, run *before* any text OCR.

Why this exists: the old pipeline found text blocks first, OCR'd every one of
them, and only afterwards tried to decide that some of that OCR was really a
drawing (a "large region with low OCR confidence" fallback).  On a drawing page
that sent junk such as ``ä faf`` and ``{ LEA l" A`` to translation, and it only
worked for one drawing group.  Here the page is split geometrically first:

1. **Tonal images** (photographs, halftones) - large dark/mid-tone blobs.
2. **Line art** (technical drawings) - everything that is *not* part of a text
   line.  A text line is a row of glyph-sized pieces; anything left over that
   forms a sizeable cluster is an illustration.

Illustration boxes are then masked out of the text analysis, so drawing
fragments never reach OCR, and captions (which are ordinary text lines) are
left to the text pipeline instead of being swallowed by a figure box.

Only geometry and ink statistics are used.  Thresholds are expressed in pixels
for the ~135 DPI sample scans (body glyph height ~8 px, line pitch ~24 px).
"""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from deskew import ink_mask

OUTER_MARGIN = 65      # px, ignore the physical book edge
INNER_MARGIN = 10      # px, gutter side (line art); photos use OUTER on both sides
MERGE_GAP = 40         # px, nearby line-art pieces belong to one figure
MIN_FIGURE_W = 48      # px
MIN_FIGURE_H = 48      # px
MIN_FIGURE_INK = 150   # px of non-text ink


CROP_MARGIN = 10       # px, a crop has no physical book edge to ignore


def edge_margins(side):
    """(left, top, right, bottom) ink-ignore margins, in working px.

    ``L`` / ``R``: a page of an open spread (physical edge outside, gutter inside);
    ``P``: a single whole page (edge on all sides); ``C``: a crop of a page.
    """
    if side == 'L':
        return OUTER_MARGIN, OUTER_MARGIN, INNER_MARGIN, OUTER_MARGIN
    if side == 'R':
        return INNER_MARGIN, OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN
    if side == 'C':
        return (CROP_MARGIN,) * 4
    return (OUTER_MARGIN,) * 4


EDGE_MAX_FRAC = 0.15    # the stacked page edges never take more than this of the page width
EDGE_START_FRAC = 0.05  # ... and start within this of the outer border
EDGE_LINE_FRAC = 0.08   # a page-edge line runs unbroken over at least this much of the page height (faint lines break)
EDGE_GAP = 40           # px between neighbouring edge lines (scaled with the page, see book_edge)


def book_edge(gray, side):
    """Width in px of the band of stacked page edges on the outer side(s) of a page: many long, nearly vertical lines
    at the border of the scan (a thick book seen from the side, the further from its middle the wider).  The fixed
    ``OUTER_MARGIN`` is too narrow for it near the front and the back of a book.  -> {'left': px, 'right': px}."""
    h, w = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    tall = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, int(h * EDGE_LINE_FRAC)))))
    cols = (tall > 0).sum(axis=0) > 0
    gap = max(12, int(EDGE_GAP * w / 900.0))

    def band(order):
        end, last = 0, None
        for i, x in enumerate(order):
            if i > w * EDGE_MAX_FRAC:
                break
            if cols[x]:
                if last is None and i > w * EDGE_START_FRAC:
                    break                               # a line further in is content (a frame, a rule), not the edge
                last = i
                end = i + 1
            elif last is not None and i - last > gap:
                break
        return end
    out = {'left': 0, 'right': 0}
    if side in ('L', 'P'):
        out['left'] = band(range(w))
    if side in ('R', 'P'):
        out['right'] = band(range(w - 1, -1, -1))
    return out


PAGE_EDGE_STRIPS = 40       # flat strips over the height that vote for the page's outer edge
PAGE_EDGE_MAX_FRAC = 0.30   # the edge is looked for within this of the outer border
PAGE_EDGE_AGREE = 0.75      # ... and needs a line or step in this many strips
PAGE_EDGE_ENDS = 0.60       # ... and in this many of the strips at the very top and at the very bottom


def page_edge(gray, side):
    """Width in px of what lies beside the page of an open spread on its outer side: table, cover flap, stacked pages, a
    loose sheet.  -> px from the outer border, 0 when no edge is found.

    The edge of the page is a line or a brightness step over the whole height of the book, like the fold
    (``stage1.detect_gutter``).  The frame of a tall picture with a text column under it can be nearly as long, but it
    does not reach the top and the bottom of the page; so both ends must agree too."""
    if side not in ('L', 'R'):
        return 0
    g = gray if side == 'L' else gray[:, ::-1]
    h, w = g.shape
    m = int(w * PAGE_EDGE_MAX_FRAC)
    inner = g[:, w // 3:]
    paper = float(np.percentile(inner[h // 5:4 * h // 5], 70))
    ys = np.linspace(0, h, PAGE_EDGE_STRIPS + 1).astype(int)
    rows = list(zip(ys, ys[1:]))
    strips = np.array([np.median(g[a:b, :m + 40], axis=0) for a, b in rows]).astype(np.float32)
    # without the table above and below the book, and the strip on its border; a dark strip further in is a picture on the page
    on_book = np.nonzero(np.array([np.median(inner[a:b]) for a, b in rows]) > .6 * paper)[0]
    if len(on_book):
        top, foot = on_book[0], on_book[-1] + 1
        top, foot = top + (top > 0), foot - (foot < len(rows))
        if foot - top > PAGE_EDGE_STRIPS / 2:
            strips = strips[top:foot]
    d = max(2, int(w * .004))
    level = cv2.blur(strips, (d, 1))
    step = np.zeros_like(strips)
    step[:, d:-d] = np.abs(level[:, 2 * d:] - level[:, :-2 * d])
    line = cv2.morphologyEx(strips, cv2.MORPH_CLOSE, np.ones((1, int(w * .012) | 1), np.uint8)) - strips
    votes = (np.maximum(step, line) > .04 * paper).astype(np.uint8)
    votes = cv2.dilate(votes, np.ones((1, 2 * max(2, int(w * .008)) + 1), np.uint8))   # the edge may lean a little
    k = max(2, len(votes) // 12)
    ends = np.minimum(votes[:k].mean(axis=0), votes[-k:].mean(axis=0))
    x = np.nonzero((votes.mean(axis=0) >= PAGE_EDGE_AGREE)[:m] & (ends >= PAGE_EDGE_ENDS)[:m])[0]
    return int(x[-1]) + 1 if len(x) else 0


def page_ignore_margins(gray, side, fixed=None):
    """``edge_margins`` widened over a detected band of stacked page edges (``book_edge``) on the outer side(s), and up to
    the page's own edge where that lies further in (``page_edge``).
    ``fixed``: a number of px to ignore on the outer side(s) instead (the project's *edge margin* set by hand; 0 =
    nothing), or None / 'auto' for the detection."""
    ml, mt, mr, mb = edge_margins(side)
    if side == 'C':
        return ml, mt, mr, mb
    if fixed not in (None, '', 'auto'):
        f = int(round(float(fixed)))
        if side in ('L', 'P'):
            ml = f
        if side in ('R', 'P'):
            mr = f
        return ml, mt, mr, mb
    e = book_edge(gray, side)
    pad = 8
    if e['left']:
        ml = max(ml, e['left'] + pad)
    if e['right']:
        mr = max(mr, e['right'] + pad)
    x = page_edge(gray, side)
    if x and side == 'L':
        ml = max(ml, x + pad)
    elif x:
        mr = max(mr, x + pad)
    return ml, mt, mr, mb


def page_margins(side):
    """(left, right) ignore margins for the line-art detector."""
    m = edge_margins(side)
    return m[0], m[2]


def _is_glyph(h, w, area):
    """Component sized like a printed letter (or a pair of touching letters)."""
    return 4 <= h <= 22 and 2 <= w <= 30 and area >= 6


def _glyph_stats(pieces, lab, n, inkpix):
    """Per text-line blob (labels ``lab``): number of glyph-sized pieces and ink inside them."""
    n0, lab0, st0, _ = cv2.connectedComponentsWithStats(pieces, 8)
    glyph = np.zeros(n0, bool)
    for i in range(1, n0):
        x, y, ww, hh, a = st0[i]
        glyph[i] = _is_glyph(hh, ww, a)
    glyph_pix = glyph[lab0] & inkpix          # every ink pixel lies inside one (possibly closed) piece
    glyph_ink = np.bincount(lab[glyph_pix], minlength=n)
    cnt = np.zeros(n, int)
    for i in np.nonzero(glyph)[0]:
        x, y, ww, hh, a = st0[i]
        b = lab[y + hh // 2, x + ww // 2]
        if b == 0:
            sub = lab[y:y + hh, x:x + ww]
            v = sub[sub > 0]
            b = np.bincount(v).argmax() if v.size else 0
        if b > 0:
            cnt[b] += 1
    return cnt, glyph_ink


LINE_END_GAP = 2.5     # x the height of the line: the widest word space of a justified line


def _line_ends(st, lines, glyphs):
    """Which blobs are a word or two cut off from their text line by a wide word space (a justified line, a note number):
    too short for a line of their own, made of glyphs, within the rows of a line and close to it."""
    out = np.zeros(len(st), bool)
    rows = [st[i][:4] for i in np.nonzero(lines)[0]]
    for i in np.nonzero(glyphs & ~lines)[0]:
        x, y, ww, hh = st[i][:4]
        out[i] = 4 <= hh and any(
            y >= ly - 3 and y + hh <= ly + lh + 3 and max(x - lx - lw, lx - x - ww) <= LINE_END_GAP * lh
            for lx, ly, lw, lh in rows)
    return out


def text_line_mask(ink):
    """Boolean mask of ink pixels that belong to text-line-shaped structures.

    A *text line* is a horizontally closed blob that is wide enough (>= 50 px),
    about one line high, dense, contains several glyph-sized pieces, and whose
    ink is mostly made of such pieces.  Dimension lines, hatching, frames and
    halftone texture fail at least one of these tests.
    """
    text, _, blobs = _text_lines(ink)
    return text, blobs


def _text_lines(ink):
    """-> (ink of the text lines, the same with their cut-off ends (``_line_ends``), the closed blobs of the lines)."""
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (21, 1)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(closed, 8)
    inkpix = ink > 0
    total_ink = np.bincount(lab[inkpix], minlength=n)

    shape_ok = np.zeros(n, bool)
    for i in range(1, n):
        x, y, ww, hh, a = st[i]
        shape_ok[i] = 6 <= hh <= 40 and ww >= 50 and a / float(ww * hh) >= 0.30
    widths = st[:, 2]

    # The glyph tests run on the raw ink and on two closed versions; passing any of them is enough.
    # Pale small print breaks letters into 2-3 px fragments (a 3x3 closing makes them letters again);
    # thin serif faces break into 1-px stems whose hairline joins vanish (a 5x3 closing rejoins them,
    # while letter spacing keeps neighbouring letters apart).  Normal text already passes on raw ink.
    keep, glyphs = np.zeros(n, bool), np.zeros(n, bool)
    for kernel in (None, (3, 3), (5, 3)):
        pieces = ink if kernel is None else cv2.morphologyEx(
            ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, kernel))
        cnt, glyph_ink = _glyph_stats(pieces, lab, n, inkpix)
        keep |= (shape_ok & (cnt >= np.maximum(3, 0.04 * widths))
                 & (glyph_ink >= 0.40 * np.maximum(1, total_ink)))
        glyphs |= (cnt >= 1) & (glyph_ink >= 0.40 * np.maximum(1, total_ink))
    keep[0] = glyphs[0] = False
    line_blobs = keep[lab]
    return line_blobs & inkpix, (keep | _line_ends(st, keep, glyphs))[lab] & inkpix, line_blobs


def _merge_boxes(boxes, gap):
    """Merge [x1,y1,x2,y2,ink] boxes that are within ``gap`` px of each other."""
    boxes = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                dx = max(0, max(a[0], b[0]) - min(a[2], b[2]))
                dy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
                if dx <= gap and dy <= gap:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    boxes.pop(j)
                    changed = True
                    break
            if changed:
                break
    return boxes


LINE_ART_MAX_TEXT = 0.5  # a candidate whose box holds more text-line ink than this is text, not a drawing


def _mostly_text(ink, text_ink, box):
    """True when most ink inside ``box`` belongs to text lines: a block of text with a few lines the text-line test
    missed (a letter-spaced line in a thin face, a footnote rule) - not a drawing.  Drawings, even labelled ones,
    hold little text-line ink (measured: 0-15 %); a footnote block about 75 %."""
    x1, y1, x2, y2 = box
    total = int(np.count_nonzero(ink[y1:y2, x1:x2]))
    return total > 0 and int(np.count_nonzero(text_ink[y1:y2, x1:x2])) > LINE_ART_MAX_TEXT * total


def detect_line_art(gray, side, exclude=(), margins=None):
    """Find line drawings: clusters of ink that is not part of any text line.

    ``exclude`` lists boxes (already-found photographs) whose ink is ignored, so
    that a caption set right next to a photo is not fused with it.  ``margins``: (left, top, right, bottom) px to
    ignore (default ``edge_margins(side)``).
    """
    h, w = gray.shape
    ink = ink_mask(gray)
    ml, mt, mr, mb = margins or edge_margins(side)
    ink[:mt, :] = 0; ink[h - mb:, :] = 0; ink[:, :ml] = 0; ink[:, w - mr:] = 0
    for x1, y1, x2, y2 in exclude:
        ink[max(0, y1):y2, max(0, x1):x2] = 0

    # The ends count when a candidate is judged, not when it is collected: with less loose ink the pieces of a badly printed
    # text form smaller candidates, which then pass as drawings.
    _, text_ink, line_blobs = _text_lines(ink)
    zone = cv2.dilate(line_blobs.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    nontext = (ink > 0) & ~zone
    closed = cv2.morphologyEx((nontext * 255).astype(np.uint8), cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)))
    n, lab, _, _ = cv2.connectedComponentsWithStats(closed, 8)
    boxes = []
    for i in range(1, n):
        ys, xs = np.nonzero((lab == i) & nontext)
        if len(xs) >= 20:
            boxes.append([int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1, int(len(xs))])
    out = []
    for x1, y1, x2, y2, ink_px in _merge_boxes(boxes, MERGE_GAP):
        if x2 - x1 >= MIN_FIGURE_W and y2 - y1 >= MIN_FIGURE_H and ink_px >= MIN_FIGURE_INK:
            if _mostly_text(ink, text_ink, (x1, y1, x2, y2)):
                continue
            out.append({'bbox': [x1, y1, x2, y2], 'ink_pixels': ink_px})
    return out


GROW_STEP = 2           # px per step when a photograph's box grows over its light parts
GROW_MAX = 200          # px at most per side (a light half of a photo: stone columns, sky)
GROW_NEAR = 12          # a pixel within this of the local paper grey looks like paper
GROW_PAPER_FRAC = 0.4   # a strip with more paper-like pixels than this is paper (or text on paper), not picture
GROW_LOOKAHEAD = 2      # strips: a pale stripe inside a picture this thin is crossed


def grow_halftone(gray, box, paper, limits):
    """A photograph's box grown over its light parts (a sunlit pavement, sky, pale stone): the dark-tone contour stops
    where the picture gets lighter than the threshold, and the rest of the picture was then taken for a line drawing
    that also swallowed the caption.  Each side moves out in ``GROW_STEP`` strips while the strip is picture: fewer
    than ``GROW_PAPER_FRAC`` of its pixels are as light as the paper beside that side (the paper's grey is the 75th
    percentile of a wide band beside the side - a curved page is darker towards the gutter or the edge, a gutter has a
    bright highlight; text on paper still has mostly paper pixels).  A thin light stripe inside the picture (a pale
    column) is crossed when picture follows within ``GROW_LOOKAHEAD`` strips.  ``paper`` is kept for callers;
    ``limits``: the ignore margins (left, top, right, bottom)."""
    h, w = gray.shape
    x1, y1, x2, y2 = box
    ml, mt, mr, mb = limits
    reach = GROW_MAX + 60              # far enough to reach paper beyond a light part of the picture

    def local(region):
        return float(np.percentile(region, 75)) if region.size else None

    def picture(strip, ref):
        return strip.size > 0 and ref is not None and float(np.mean(strip >= ref - GROW_NEAR)) < GROW_PAPER_FRAC

    def grow(pos, step, lo, hi, strip_at, ref):
        start = pos
        while abs(pos - start) < GROW_MAX:
            ok = False
            for k in range(1, GROW_LOOKAHEAD + 2):          # this strip, or one shortly after it
                a = pos + step * (k - 1) * GROW_STEP
                b = a + step * GROW_STEP
                if not (lo <= min(a, b) and max(a, b) <= hi):
                    break
                if picture(strip_at(min(a, b), max(a, b)), ref):
                    pos = b
                    ok = True
                    break
            if not ok:
                break
        return pos
    y2 = grow(y2, 1, 0, h - mb, lambda a, b: gray[a:b, x1:x2], local(gray[y2:min(h, y2 + reach), x1:x2]))
    y1 = grow(y1, -1, mt, h, lambda a, b: gray[a:b, x1:x2], local(gray[max(0, y1 - reach):y1, x1:x2]))
    x1 = grow(x1, -1, ml, w, lambda a, b: gray[y1:y2, a:b], local(gray[y1:y2, max(0, x1 - reach):x1]))
    x2 = grow(x2, 1, 0, w - mr, lambda a, b: gray[y1:y2, a:b], local(gray[y1:y2, x2:min(w, x2 + reach)]))
    return [x1, y1, x2, y2]


PALE_STEP = 5           # grey levels between the paper and a pale part of a photograph (sky)
PALE_PARTS = 16         # the edge is looked for in this many parts of the side
PALE_AGREE = 0.85       # ... and must be there in this many of them


def pale_edges(gray, box, limits, others=()):
    """The box moved out to the photograph's own edge where its sky is nearly as light as the paper: a straight step to the lighter
    paper along the whole side, with no row as light as that paper in between, and no such edge where the side is now (a caption stands on paper, so it is never taken in).
    ``others``: the photographs beside it, which it does not grow into."""
    x1, y1, x2, y2 = box
    ml, mt, mr, mb = limits
    h, w = gray.shape

    def out(part, inside):
        """How far the edge lies above the lowest row of ``part`` (the rows outside the side, the nearest one last); ``inside``: the
        rows of the picture along the side."""
        n, gone = len(part), 0
        if n < 16 or part.shape[1] < 4 * PALE_PARTS:
            return 0
        in_parts = lambda a: np.stack([np.median(p, axis=1) for p in np.array_split(a, PALE_PARTS, axis=1)], axis=1).astype(np.float32)
        rows = in_parts(part)[::-1]
        if (rows[2:8].mean(axis=0) - in_parts(inside).mean(axis=0) >= PALE_STEP).mean() > .5:        # the side is an edge already
            return 0
        level = cv2.blur(rows, (1, 5))                                   # level[d]: the paper or picture d px outside the box
        for d in range(4, n - 9):
            if ((level[d + 6] - level[max(0, d - 6)]) >= PALE_STEP).mean() < PALE_AGREE or d < gone + 4:
                continue
            paper = level[d + 6]
            if ((rows[:max(1, d - 5)] <= paper - .6 * PALE_STEP).mean(axis=1) >= .7).all():
                step = [float((level[min(n - 1, e + 6)] - level[max(0, e - 6)]).mean()) for e in range(d, min(n - 7, d + 12))]
                gone = d + int(np.argmax(step))
        return gone
    reach = GROW_MAX + 12
    up = out(gray[max(mt, y1 - reach):y1, x1:x2], gray[y1 + 2:y1 + 8, x1:x2])
    down = out(gray[y2:min(h - mb, y2 + reach), x1:x2][::-1], gray[y2 - 8:y2 - 2, x1:x2])
    y1, y2 = y1 - up, y2 + down
    left = out(gray[y1:y2, max(ml, x1 - reach):x1].T, gray[y1:y2, x1 + 2:x1 + 8].T)
    right = out(gray[y1:y2, x2:min(w - mr, x2 + reach)].T[::-1], gray[y1:y2, x2 - 8:x2 - 2].T)
    sides, new = [x1 - left, y1, x2 + right, y2], list(box)
    for k in (1, 3, 0, 2):
        wider = new[:k] + [sides[k]] + new[k + 1:]
        if not any(min(wider[2], o[2]) > max(wider[0], o[0]) and min(wider[3], o[3]) > max(wider[1], o[1]) for o in others):
            new = wider
    return new


DARK = 170               # grey below this is picture or ink ...
SHADE_TILE = 24          # px, the paper is followed in tiles of this size
SHADE_STEP = 6           # grey levels between two neighbouring tiles of the same sheet
SHADE_FLAT = 9           # ... and within a tile, its ink left out
SHADE_DARK = 0.88        # ... where the paper itself is that dark: ink and picture are darker than this part of it
SHADE_LEFT = 0.5         # a dark area that keeps less than this against the paper around it is paper in shade


def dark_limit(gray, paper):
    """The grey below which a pixel is dark, for every pixel: ``DARK``, and less where the sheet lies in shade (the corner of a
    page that curves away from the light).  The paper is followed from the bright part of the page, tile by tile, as long as it
    is even and gets darker gradually; a photograph has an edge or a texture, so the way ends there."""
    h, w = gray.shape
    if paper * SHADE_DARK <= DARK * .75:                 # hardly any light on the page: nothing to go by
        return np.full((h, w), DARK, np.float32)
    ny, nx = max(1, h // SHADE_TILE), max(1, w // SHADE_TILE)
    ys, xs = np.linspace(0, h, ny + 1).astype(int), np.linspace(0, w, nx + 1).astype(int)
    level, flat = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), bool)
    widths = np.diff(xs)
    for i in range(ny):
        for wide in set(widths):                         # the tiles of one width in one go
            js = np.flatnonzero(widths == wide)
            tiles = np.stack([gray[ys[i]:ys[i + 1], xs[j]:xs[j + 1]].ravel() for j in js])
            low, mid, high = np.percentile(tiles, (60, 75, 90), axis=1)
            level[i, js], flat[i, js] = mid, high - low <= SHADE_FLAT
    sheet = flat & (level >= paper * .93)
    todo = [tuple(t) for t in np.argwhere(sheet)]
    while todo:
        i, j = todo.pop()
        for a, b in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
            if 0 <= a < ny and 0 <= b < nx and flat[a, b] and not sheet[a, b] and abs(level[a, b] - level[i, j]) <= SHADE_STEP:
                sheet[a, b] = True
                todo.append((a, b))
    limit = np.where(sheet, np.minimum(DARK, level * SHADE_DARK), DARK).astype(np.float32)
    return np.repeat(np.repeat(limit, np.diff(ys), axis=0), np.diff(xs), axis=1)


def _paper_in_shade(gray, shade, box):
    """True when the dark area ``box`` is mostly paper in shade (``shade``: ``dark_limit``)."""
    part = (slice(box[1], box[3]), slice(box[0], box[2]))
    return np.count_nonzero(gray[part] <= shade[part]) < SHADE_LEFT * np.count_nonzero(gray[part] <= DARK)


def shaded_pictures(doc, book_dir):
    """The scans (file name without its ending) of a finished book with a "photograph" that is paper in shade (read before 0.136)."""
    def shaded(page):
        figs = [b for b in page['blocks'] if b.get('kind') == 'figure' and b.get('detector') == 'tonal']
        scan = Path(str(page.get('source_tiff') or '')).stem
        gray = cv2.imread(str(Path(book_dir) / page['image']), cv2.IMREAD_GRAYSCALE) if figs and scan else None
        if gray is None:
            return None
        shade = dark_limit(gray, float(np.percentile(gray, 90)))
        return scan if any(_paper_in_shade(gray, shade, [max(0, int(v)) for v in b['bbox']]) for b in figs) else None
    with ThreadPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
        return set(pool.map(shaded, doc['pages'])) - {None}


def detect_tonal_images(rgb, side='L', margins=None):
    """Photographs / halftones: large, dense contours of dark and mid tones, grown over their light parts
    (``grow_halftone``).

    Otsu is deliberately avoided (uneven lighting).  Typical printed text has an
    ink density well below the 0.35 required here.
    """
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ml, mt, mr, mb = margins or edge_margins(side)
    paper = float(np.percentile(gray, 90))

    def found(limit, inside=(0, 0, w, h)):
        """[(box, density)] of the large areas no lighter than ``limit`` (one grey, or one for every pixel) in the box ``inside``."""
        dark, darker = gray <= limit, gray < limit
        bw = np.zeros((h, w), np.uint8)
        x1, y1, x2, y2 = max(ml, inside[0]), max(mt, inside[1]), min(w - mr, inside[2]), min(h - mb, inside[3])
        bw[y1:y2, x1:x2] = dark[y1:y2, x1:x2] * 255
        for c in cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, ww, hh = (int(v) for v in cv2.boundingRect(c))
            density = float(np.mean(darker[y:y + hh, x:x + ww]))
            if ww >= 120 and hh >= 120 and ww * hh >= w * h * .01 and density >= .35:
                yield [x, y, x + ww, y + hh], density
    shade, kept = None, []
    for box, density in found(DARK):
        shade = dark_limit(gray, paper) if shade is None else shade
        if _paper_in_shade(gray, shade, box):
            kept += found(shade, box)                   # mostly paper in shade: only what is darker than that paper
        else:
            kept.append((box, density))
    out = [{'bbox': [int(v) for v in grow_halftone(gray, box, paper, (ml, mt, mr, mb))], 'ink_density': round(density, 3)}
           for box, density in kept]
    for r in out:
        r['bbox'] = pale_edges(gray, r['bbox'], (ml, mt, mr, mb), [o['bbox'] for o in out if o is not r])
    return out


# Illustration boxes are masked out of text detection with a small safety margin.
# Photographs leave faint halftone residue just outside the dark-tone contour
# (mostly below it); line art is tight. Captions sit >= ~9 px beside/below a
# figure, so the horizontal margin must stay small.
MASK_PAD = {'tonal': (4, 4), 'line_art': (4, 5), 'marked': (0, 0)}


def mask_box(region):
    px,py=MASK_PAD.get(region.get('detector'),(4,5))
    x1,y1,x2,y2=region['bbox']
    return [x1-px,y1-py,x2+px,y2+py]



def detect_illustrations(rgb, side, margins=None):
    """All illustrations on a page, as dicts with ``bbox`` and ``detector``.

    Photographs first; their boxes are masked before the line-art pass.  ``margins``: px to ignore at the page's
    sides (default: ``page_ignore_margins``, which covers the stacked page edges).
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    margins = margins or page_ignore_margins(gray, side)
    tonal = detect_tonal_images(rgb, side, margins)
    out = [dict(t, detector='tonal') for t in tonal]
    for fig in detect_line_art(gray, side, exclude=[t['bbox'] for t in tonal], margins=margins):
        out.append(dict(fig, detector='line_art'))
    out.sort(key=lambda r: (r['bbox'][1], r['bbox'][0]))
    return out
