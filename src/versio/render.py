#!/usr/bin/env python3
"""Page assembly: rebuild each page from ``document.json`` with translated text.

    python render.py output/0001/document.json translations.json -o output/0001/render [--pages 3,5-7]

Two steps:

1. **Layout** (``layout.py``): where every line of the translation goes: body text through the original
   line slots, kept in step with the pages, size and letter-spacing fitted per page; headings, captions,
   bylines and footnotes in their original blocks.  The result is a plan (``layout.json``).
2. **Drawing** (this file): a page from the plan.  A clean canvas in the page's paper colour
   (``--background scan`` starts from the scanned page and wipes the translated text blocks), figures and
   page furniture pasted at their place, untranslated text kept as original pixels, then the lines.

The layout always covers the whole book (body text flows across pages); ``--pages`` only limits which
pages are drawn.  Writes ``page_NNN_X.png`` (full resolution when the scan was high resolution),
``compare.png`` (original | reconstruction), ``layout.json`` and ``report.json``.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import added
import evenscale  # noqa: E402
import log  # noqa: E402
import unitmatch  # noqa: E402
from moves import offset, shifted  # noqa: E402
from typeset import (FONT_SETS, HEADING_RANGE, HEADING_SCALE, HTAGS, all_heading_sizes,  # noqa: E402,F401
                     Fonts, font_set, SUP_RAISE, typeset, pieces_of, break_lines, line_words, text_of,  # noqa: E402,F401
                     SINGLE_LETTER, RMIN, RMAX, _HYPH)
from layout import (make_plan, fit_track, calibrated_size, block_style, anchor_of,  # noqa: E402,F401
                    FIT_UP, FIT_MAX_EM, DEFAULTS)

INK = (34, 30, 26)


# ---------------------------------------------------------------- drawing
def _draw_turned(draw, line, font, S, ink, hyph_char, fonts):
    room = int(round(2 * line['size'] * S)) + 2                # around the line: letters reach over their widths
    mask = Image.new('L', (int(round(line['width'] * S)) + 2 * room, 2 * room), 0)
    level = {k: v for k, v in line.items() if k != 'turn'}
    # the parts of a pixel are kept, so that the lines of a text stand as evenly as level ones
    x, y = line['x'] * S, line['baseline'] * S
    px, py = int(np.floor(x)), int(np.floor(y))
    fx, fy = x - px, y - py
    up = line['turn'] == 'up'
    along, across = (1 - fy, fx) if up else (fy, 1 - fx)
    draw_line(ImageDraw.Draw(mask), dict(level, x=(room + along) / S, baseline=(room + across) / S), font, S, 255, hyph_char, fonts)
    turned = mask.transpose(Image.Transpose.ROTATE_90 if up else Image.Transpose.ROTATE_270)
    at = (px - room, py + 1 + room - turned.height) if up else (px + 1 + room - turned.width, py - room)
    draw.bitmap(at, turned, fill=tuple(ink) if isinstance(ink, (list, tuple)) else ink)


def draw_line(draw, line, font, S, ink, hyph_char='-', fonts=None):
    """Draw one plan line at scale ``S`` (working px -> output px) with ``font`` loaded at ``line['size'] * S``;
    ``fonts`` (a ``Fonts``) for words in another style (``<i>``, ``<b>``)."""
    if line.get('turn'):                      # runs up or down the page: drawn level, then turned
        return _draw_turned(draw, line, font, S, ink, hyph_char, fonts)
    cx = line['x'] * S
    base = line['baseline'] * S
    words = line['words']
    for i, e in enumerate(words):
        t, w = e[0], e[1]
        meta = e[2] if len(e) > 2 else {}
        f = fonts.get(meta['style'], line['size'] * S) if meta.get('style') and fonts else font
        tr = meta.get('track', line.get('track', 0.0)) * S
        y = base - (SUP_RAISE * line['size'] * S if str(meta.get('style', '')).startswith('sup_') else 0.0)
        if not t:                             # spaces at the start of a line
            pass
        elif tr > 0:
            for k, ch in enumerate(t):
                draw.text((cx + f.getlength(t[:k]) + tr * k, y), ch, font=f, fill=ink, anchor='ls')
        else:
            draw.text((cx, y), t, font=f, fill=ink, anchor='ls')
        cx += w * S
        if i < len(words) - 1 and not meta.get('join'):
            cx += line['gap'] * S
    if line.get('hyphen'):
        draw.text((cx, base), hyph_char, font=font, fill=ink, anchor='ls')


# ---------------------------------------------------------------- background
def wipe(arr, box, S):
    """Image of ``box`` with the text removed: the local paper tone (max filter + blur of the
    region and its surround) so shading and the gutter gradient continue under the new text."""
    import cv2
    h, w = arr.shape[:2]
    x1, y1, x2, y2 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
    m = int(round(12 * S))
    X1, Y1, X2, Y2 = max(0, x1 - m), max(0, y1 - m), min(w, x2 + m), min(h, y2 + m)
    ctx = arr[Y1:Y2, X1:X2]
    k = int(round(9 * S)) | 1
    bg = cv2.dilate(ctx, np.ones((k, k), np.uint8))
    bg = cv2.GaussianBlur(bg, (0, 0), max(1.0, 5 * S)).astype(np.float32)
    inner = (slice(y1 - Y1, y2 - Y1), slice(x1 - X1, x2 - X1))
    ring = np.ones(ctx.shape[:2], bool); ring[inner] = False
    if ring.any():          # the max filter is brighter than real paper: match the surrounding tone
        gain = np.median(ctx[ring], axis=0) / np.maximum(np.median(bg[inner].reshape(-1, 3), axis=0), 1.0)
        bg *= gain
    return Image.fromarray(np.clip(bg[inner], 0, 255).astype(np.uint8))




def fill_with_paper(arr, box, S):
    """Image of ``box`` as plain paper, for a picture that is gone from it: the tones beside its four sides run into each
    other.  (``wipe`` takes the paper from inside the box, where a picture has none.)"""
    h, w = arr.shape[:2]
    x1, y1, x2, y2 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
    m = max(3, int(round(8 * S)))
    sides = [arr[y1:y2, max(0, x1 - m):x1], arr[y1:y2, x2:x2 + m], arr[max(0, y1 - m):y1, x1:x2], arr[y2:y2 + m, x1:x2]]
    tones = [np.percentile(s.reshape(-1, 3), 70, axis=0) if s.size else None for s in sides]     # paper, not the print on it
    some = [t for t in tones if t is not None] or [np.percentile(arr.reshape(-1, 3), 80, axis=0)]
    left, right, top, bottom = [np.mean(some, axis=0) if t is None else t for t in tones]
    u, v = np.linspace(0, 1, max(1, x2 - x1))[None, :, None], np.linspace(0, 1, max(1, y2 - y1))[:, None, None]
    return Image.fromarray(np.clip((left * (1 - u) + right * u + top * (1 - v) + bottom * v) / 2, 0, 255).astype(np.uint8))


DEFAULT_OUTPUT_DPI = 300.0       # final pages: sharp text at print resolution even from the working images


def output_scale(page, resolution='auto', output_dpi=None):
    """Output pixels per working pixel of a final page: 1 for ``resolution`` 'work'; else ``output_dpi`` (default
    ``DEFAULT_OUTPUT_DPI``) / ``WORK_DPI`` - text is drawn at that size and the scan / figures are resampled to it
    (from the full-resolution scan when there is one)."""
    if resolution == 'work':
        return 1.0
    return float(output_dpi or DEFAULT_OUTPUT_DPI) / WORK_DPI


def is_line_drawing(arr, paper=None):
    """True when a figure crop (H x W x 3 array) is mostly paper (``paper``: the page's paper colour, default the crop's
    bright end) with dark strokes (a line drawing, a plan): it is then printed ink-only like the page furniture instead of pasting its own paper tone onto the page."""
    a = np.asarray(arr, dtype=np.float32)
    if a.size == 0:
        return False
    own = np.percentile(a.reshape(-1, 3), 90, axis=0)
    paper = own if paper is None else np.asarray(paper, dtype=np.float32)
    if np.mean(own) < 0.8 * np.mean(paper):          # the crop's bright end is not paper: a dark picture
        return False
    dark = np.clip(1.0 - a.mean(axis=2) / max(float(np.mean(paper)), 1.0), 0.0, 1.0)
    light = float((dark < 0.12).mean())             # paper
    mid = float(((dark >= 0.12) & (dark < 0.45)).mean())   # half-tones: a photograph has many
    return light > 0.8 and mid < 0.12


def _ink_only(canvas, img, pos):
    """Multiply ``img``'s ink (its darkness against its own paper) onto the canvas at ``pos``."""
    arr = np.asarray(img).astype(np.float32)
    paper_c = np.percentile(arr.reshape(-1, 3), 90, axis=0)
    dark = np.clip(1.0 - arr / np.maximum(paper_c, 1.0), 0.0, 1.0)
    ratio = 1.0 - np.clip((dark - 0.06) / 0.94, 0.0, 1.0)      # drop paper noise, keep the ink
    region = np.asarray(canvas.crop((pos[0], pos[1], pos[0] + img.width, pos[1] + img.height))).astype(np.float32)
    canvas.paste(Image.fromarray((region * ratio[:region.shape[0], :region.shape[1]]).astype(np.uint8)), pos)


def _on_paper(page, block, img):
    """Is a kept piece of the scan print on paper (then only its ink is drawn), not a part of a picture or a dark patch?"""
    x1, y1, x2, y2 = block['bbox']
    if any(o['kind'] == 'figure' and min(x2, o['bbox'][2]) > max(x1, o['bbox'][0]) and min(y2, o['bbox'][3]) > max(y1, o['bbox'][1])
           for o in page['blocks']):
        return False
    paper = page['layout'].get('paper_color_rgb')
    own = np.percentile(np.asarray(img, dtype=np.float32).reshape(-1, 3), 90, axis=0)
    return not paper or float(np.mean(own)) >= 0.7 * float(np.mean(paper))


def _whole_signs(page, block, orig, box, S):
    """The crop ``box`` (output px) of a kept piece, grown to take in the signs its edge cuts through (the OCR's box can be
    too low for its digits: half a page number); not what reaches into another block or further than a line."""
    import cv2
    m = int(round(20 * S))
    X1, Y1, X2, Y2 = max(0, box[0] - m), max(0, box[1] - m), min(orig.width, box[2] + m), min(orig.height, box[3] + m)
    if X2 <= X1 or Y2 <= Y1:
        return box
    gray = np.asarray(orig.crop((X1, Y1, X2, Y2)).convert('L')).astype(np.float32)
    ink = (gray < 0.7 * np.percentile(gray, 80)).astype(np.uint8)
    others = [[v * S for v in o['bbox']] for o in page['blocks'] if o['block_id'] != block['block_id']]
    out = list(box)
    for x, y, w, h, a in cv2.connectedComponentsWithStats(ink, connectivity=8)[2][1:]:
        c = (X1 + x, Y1 + y, X1 + x + w, Y1 + y + h)
        if a < 6 * S or x == 0 or y == 0 or c[2] == X2 or c[3] == Y2 or min(c[2], box[2]) <= max(c[0], box[0]) or min(c[3], box[3]) <= max(c[1], box[1]) \
                or any(min(c[2], o[2]) > max(c[0], o[0]) and min(c[3], o[3]) > max(c[1], o[1]) for o in others):
            continue
        out = [min(out[0], c[0] - 2), min(out[1], c[1] - 2), max(out[2], c[2] + 2), max(out[3], c[3] + 2)]
    return (max(0, out[0]), max(0, out[1]), out[2], out[3])


def _page_images(doc, page, background, resolution, scale=None):
    """(canvas, original, S): S = output pixels per working pixel.  ``scale``: draw at exactly that S (a preview at
    the zoom on screen; the full-resolution scan is used as the source when S is above 1 and there is one)."""
    base = Path(doc.get('_dir', '.'))
    f = float(page.get('scale') or 1.0)
    if scale:
        use_full = page.get('image_full') and scale > 1.01
        orig = Image.open(base / (page['image_full'] if use_full else page['image'])).convert('RGB')
        work = (page.get('width'), page.get('height'))
        if not all(work):
            work = (orig.width / f, orig.height / f) if use_full else orig.size
        size = (max(1, int(round(work[0] * scale))), max(1, int(round(work[1] * scale))))
        if orig.size != size:
            orig = orig.resize(size, Image.LANCZOS)
        S = float(scale)
    else:
        use_full = page.get('image_full') and resolution != 'work'
        S = f if use_full else 1.0
        orig = Image.open(base / (page['image_full'] if use_full else page['image'])).convert('RGB')
    paper = page['layout'].get('paper_color_rgb')
    if not paper:                                   # older/synthetic documents: the bright end of the page
        paper = np.percentile(np.asarray(orig.convert('RGB')).reshape(-1, 3), 90, axis=0).astype(int).tolist()
    canvas = orig.copy() if background == 'scan' else Image.new('RGB', orig.size, tuple(paper))
    return canvas, orig, S


POSITIONS = ('original', 'centered')
COLUMN_PART = 0.5                # a text column narrower than this part of the content is not what the page is centred by
PAGE_EDGE = 0.03                 # of the page: what would be pushed over the edge keeps this distance from it


def _reference_box(page, doc):
    """The box a page's content is placed by: its text columns, if they are a good part of its width, else its figures,
    graphics and text blocks (scan noise and the edge of the scan left out).  None for an empty page."""
    from layout import is_noise, off_paper
    bs = [b['bbox'] for b in page['blocks']
          if b['kind'] in ('figure', 'graphic') or (b['kind'] == 'text' and not is_noise(b) and not off_paper(doc, page, b))]
    if not bs:
        return None
    top = min(b[1] for b in bs)
    bottom = max(b[3] for b in bs)
    left, right = min(b[0] for b in bs), max(b[2] for b in bs)
    cols = page['layout'].get('columns') or []
    if cols:
        x1, x2 = min(c['left'] for c in cols), max(c['right'] for c in cols)
        if x2 - x1 >= COLUMN_PART * (right - left):       # not a page number or a word beside pictures
            left, right = x1, x2
    return [left, top, right, bottom]


def _drawn_extent(page, pp):
    """(left, top, right, bottom) of what is drawn on a page, with the moved and the translated text; None: nothing."""
    ext = [added.line_extent(pp['lines'])] if pp['lines'] else []
    keep = pp.get('keep', [])
    ext += [shifted(b.get('crop_bbox') or b['bbox'], offset(pp, b['block_id'])) for b in page['blocks']
            if b['kind'] in ('figure', 'graphic') or b['block_id'] in keep]
    return (min(e[0] for e in ext), min(e[1] for e in ext), max(e[2] for e in ext), max(e[3] for e in ext)) if ext else None


def _onto(d, lo, hi, size):
    """The shift ``d`` changed so that lo … hi stays on a page of ``size``; in the middle when it is larger than that."""
    if hi - lo >= size:
        return (size - hi - lo) / 2
    edge = min(PAGE_EDGE * size, (size - hi + lo) / 2)
    return min(max(d, edge - lo), size - edge - hi) if lo + d < 0 or hi + d > size else d


def page_frame(doc, pi, position='original', plan=None, extent=None):
    """Where page ``pi``'s content goes on the output page: (dx, dy, width, height) in working px.

    'original': as scanned (0, 0, the page's own size) - left and right pages keep their different margins, for a
    print edition.  'centered': every page has the book's median size, the content is centred horizontally (by the
    text column, else by the content) and its top is at the book's median top, so pages do not jump left and right
    or up and down from one page to the next - for a PDF read on a screen.  Nothing drawn on the page (``plan``, or
    ``extent``: left, top, right, bottom) is pushed over its edge."""
    page = doc['pages'][pi]
    w, h = float(page.get('width') or 0), float(page.get('height') or 0)
    if position != 'centered' or shown_as_scanned(page):
        return 0.0, 0.0, w, h
    cache = doc.get('_frame_cache')
    if not cache or cache.get('n') != len(doc['pages']):
        boxes = [_reference_box(p, doc) for p in doc['pages']]
        text = [k for k, p in enumerate(doc['pages']) if not shown_as_scanned(p)] or range(len(doc['pages']))
        tops = [boxes[k][1] for k in text if boxes[k]]
        text = [doc['pages'][k] for k in text]         # a cover does not set the page size of the book
        cache = {'n': len(doc['pages']), 'boxes': boxes,
                 'W': float(np.median([p.get('width') or 0 for p in text])),
                 'H': float(np.median([p.get('height') or 0 for p in text])),
                 'top': float(np.median(tops)) if tops else 0.0}
        doc['_frame_cache'] = cache
    box = cache['boxes'][pi]
    W, H = cache['W'] or w, cache['H'] or h
    if box is None:
        return (W - w) / 2, (H - h) / 2, W, H
    dx = W / 2 - (box[0] + box[2]) / 2
    dy = cache['top'] - box[1]
    dy = min(max(dy, -box[1]), H - box[3])         # never push content off the page
    if extent is None and plan:
        extent = _drawn_extent(page, plan['pages'][pi])
    if extent:
        dx, dy = _onto(dx, extent[0], extent[2], W), _onto(dy, extent[1], extent[3], H)
    return float(dx), float(dy), W, H


def shown_as_scanned(page):
    """A page kept as a picture (scan settings) that still is one: not when a human removed it or made it text."""
    return page.get('type') == 'picture' and any(b['kind'] == 'figure' for b in page['blocks'])


def draw_dots(draw, pp, S, ink, dx=0.0, dy=0.0):
    """The rows of dots of a table of contents."""
    for row in pp.get('dots', []):
        r = max(0.6, row['r'] * S)
        for x, y in row['at']:
            x, y = x + dx, y + dy
            draw.ellipse((x * S - r, y * S - 2 * r, x * S + r, y * S), fill=ink)


def draw_page(doc, plan, pi, fonts=None, background='paper', ink=None, resolution='auto', scale=None, output_dpi=None,
              position='original'):
    """Page ``pi`` (index into ``doc['pages']``) drawn from the layout plan: (rebuilt image, original image).
    ``ink``: default the plan's (``render`` stores the measured one) or ``INK``.  ``scale``: output pixels per working
    pixel (a preview at any zoom); default ``output_scale(page, resolution, output_dpi)``.  ``position``: 'original'
    or 'centered' (``page_frame``)."""
    if not scale:
        scale = output_scale(doc['pages'][pi], resolution, output_dpi)
    ink = tuple(ink or plan.get('ink') or INK)
    fonts = fonts or Fonts(plan['fonts']['regular'], plan['fonts']['bold'], plan['fonts']['italic'], plan['fonts'].get('f2'),
                           f3=plan['fonts'].get('f3'), f4=plan['fonts'].get('f4'))
    base = Path(doc.get('_dir', '.'))
    page, pp = doc['pages'][pi], plan['pages'][pi]
    canvas, orig, S = _page_images(doc, page, background, resolution, scale)
    sheet = added.instead(plan, pi)
    if sheet:                                        # an empty page that took the text the page before has no place for
        return added.draw(doc, plan, sheet, fonts, ink, S, position), orig
    if shown_as_scanned(page):                       # the whole scan, whatever its size: nothing cut, cleaned or moved
        return orig.copy(), orig
    blocks = {b['block_id']: b for b in page['blocks']}
    wipe_ids = set(pp.get('wipe', []))
    moved, away = pp.get('moved', {}), set(pp.get('away', ()))          # away: numbers that went to another page with their entry
    if background == 'scan':                         # what a human moved leaves its printed place
        for bid in moved:
            b = blocks.get(bid)
            if b and (b['kind'] in ('figure', 'graphic') or bid in pp.get('keep', [])):
                box = b.get('crop_bbox') or b['bbox']
                x1, y1, x2, y2 = [int(round(v * S)) for v in (box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3)]
                clean = fill_with_paper if b['kind'] == 'figure' else wipe
                canvas.paste(clean(np.asarray(canvas), (x1, y1, x2, y2), S), (max(0, x1), max(0, y1)))
    # with something moved, the pictures come after everything that is wiped: one can stand where a text was
    for b, wiping, placing in [(b, True, not moved) for b in page['blocks']] + ([(b, False, True) for b in page['blocks']] if moved else []):
        if wiping and background == 'scan' and b['block_id'] in wipe_ids:
            # widely set entries of a table of contents: line by line, the paper between them stays
            for box in ([ln['bbox'] for ln in b['lines']] if b['role'] == 'contents_entry' else [b['bbox']]):
                x1, y1, x2, y2 = [int(round(v * S)) for v in (box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3)]
                canvas.paste(wipe(np.asarray(canvas), (x1, y1, x2, y2), S), (max(0, x1), max(0, y1)))
            if b.get('leader'):                                # the old row of dots; a new one is drawn
                x1, y1, x2, y2 = [int(round(v * S)) for v in b['leader']['bbox']]
                canvas.paste(wipe(np.asarray(canvas), (x1, y1, x2, y2), S), (max(0, x1), max(0, y1)))
        if wiping and b['kind'] == 'removed' and background == 'scan':    # an illustration removed by hand: wiped from the scan
            x1, y1, x2, y2 = [int(round(v * S)) for v in (b['bbox'][0] - 3, b['bbox'][1] - 3, b['bbox'][2] + 3, b['bbox'][3] + 3)]
            canvas.paste(wipe(np.asarray(canvas), (x1, y1, x2, y2), S), (max(0, x1), max(0, y1)))
        if wiping and background == 'scan' and b['block_id'] in away:
            x1, y1, x2, y2 = [int(round(v * S)) for v in b['crop_bbox']]
            canvas.paste(wipe(np.asarray(canvas), (x1, y1, x2, y2), S), (max(0, x1), max(0, y1)))
        if placing and b['kind'] in ('figure', 'graphic') and b['block_id'] not in away:
            img = Image.open(base / b['file']).convert('RGB')
            x1, y1, x2, y2 = shifted(b['crop_bbox'], offset(pp, b['block_id']))
            size = (max(1, int(round((x2 - x1) * S))), max(1, int(round((y2 - y1) * S))))      # a thin rule on a small page: not nothing
            if img.size != size:
                img = img.resize(size, Image.LANCZOS)
            pos = (int(round(x1 * S)), int(round(y1 * S)))
            if b['kind'] == 'graphic' or is_line_drawing(np.asarray(img), page['layout'].get('paper_color_rgb')):
                # page numbers, rules, line drawings: keep only the ink, not the scan's paper tone
                _ink_only(canvas, img, pos)
            else:
                canvas.paste(img, pos)
    for bid in pp.get('keep', []):                  # untranslated text: the original pixels
        x1, y1, x2, y2 = [int(round(v * S)) for v in blocks[bid]['bbox']]
        pad = int(round(2 * S))
        box = (max(0, x1 - pad), max(0, y1 - pad))
        box += (max(box[0] + 1, x2 + pad), max(box[1] + 1, y2 + pad))                       # a speck on a small page
        dx, dy = (int(round(v * S)) for v in offset(pp, bid))
        if background == 'paper' and _on_paper(page, blocks[bid], orig.crop(box)):     # (a page number read as text)
            box = _whole_signs(page, blocks[bid], orig, box, S)
            _ink_only(canvas, orig.crop(box), (box[0] + dx, box[1] + dy))
        else:
            canvas.paste(orig.crop(box), (box[0] + dx, box[1] + dy))
    draw = ImageDraw.Draw(canvas)
    added.draw_marks(canvas, doc, pp, S)
    draw_dots(draw, pp, S, ink)
    for line in pp['lines']:
        draw_line(draw, line, fonts.get(line['style'], line['size'] * S), S, ink, fonts=fonts)
    if position == 'centered':                      # the drawn page moved onto a page of the book's size
        dx, dy, W, H = page_frame(doc, pi, position, plan)
        paper = page['layout'].get('paper_color_rgb') or canvas.getpixel((canvas.width - 1, canvas.height - 1))
        out = Image.new('RGB', (max(1, int(round(W * S))), max(1, int(round(H * S)))), tuple(paper))
        out.paste(canvas, (int(round(dx * S)), int(round(dy * S))))
        canvas = out
    return canvas, orig


def measure_ink(doc, max_pages=12):
    """The hue of the printed text, from the scan: inside the text blocks of up to ``max_pages`` pages, the median
    colour of the pixels clearly darker than the paper (below 0.6 x its brightness).  Scanners clip the stroke cores
    to black, so the median (edges and cores) is the colour the eye sees.  (R, G, B) or None when there is no text.
    ``render`` with ``ink='auto'`` uses ``typecolour.match_ink`` instead, which also matches the darkness."""
    base = Path(doc.get('_dir', '.'))
    pages = [p for p in doc['pages'] if any(b['kind'] == 'text' for b in p['blocks'])]
    if not pages:
        return None
    step = max(1, len(pages) // max_pages)
    samples = []
    for page in pages[::step][:max_pages]:
        try:
            arr = np.asarray(evenscale.working_image(Image.open(base / page['image']).convert('RGB'), page)).astype(np.float32)
        except OSError:
            continue
        for b in page['blocks']:
            if b['kind'] != 'text':
                continue
            x1, y1, x2, y2 = [int(round(v)) for v in b['bbox']]
            reg = arr[max(0, y1):y2, max(0, x1):x2].reshape(-1, 3)
            if len(reg) < 50:
                continue
            lum = reg.mean(axis=1)
            dark = reg[lum < 0.6 * np.percentile(lum, 90)]
            if len(dark):
                samples.append(dark)
    if not samples:
        return None
    return tuple(int(round(v)) for v in np.median(np.concatenate(samples), axis=0))


WORK_DPI = 120.0                 # resolution of the working page images (the 600 DPI originals at scale ~5)


class PdfWriter:
    """A book PDF written page by page (each page a JPEG; nothing is kept in memory).  Page size from the image
    and ``dpi``, so a printout has the original's physical size when the DPI is right."""

    def __init__(self, path, quality=90):
        self.f = open(path, 'wb')
        self.quality = quality
        self.offsets = {}
        self.kids = []
        self.next = 3                                 # 1: catalog, 2: page tree (written last)
        self.f.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')

    def _obj(self, num, body, stream=None):
        self.offsets[num] = self.f.tell()
        self.f.write(b'%d 0 obj\n' % num + body)
        if stream is not None:
            self.f.write(b'\nstream\n' + stream + b'\nendstream')
        self.f.write(b'\nendobj\n')

    def add(self, img, dpi):
        import io
        buf = io.BytesIO()
        img.convert('RGB').save(buf, 'JPEG', quality=self.quality, dpi=(dpi, dpi))
        data = buf.getvalue()
        w_pt, h_pt = img.width * 72.0 / dpi, img.height * 72.0 / dpi
        page, content, image = self.next, self.next + 1, self.next + 2
        self.next += 3
        self._obj(image, b'<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB '
                         b'/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>' % (img.width, img.height, len(data)), data)
        cs = b'q %.3f 0 0 %.3f 0 0 cm /Im0 Do Q' % (w_pt, h_pt)
        self._obj(content, b'<< /Length %d >>' % len(cs), cs)
        self._obj(page, b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents %d 0 R '
                        b'/Resources << /XObject << /Im0 %d 0 R >> >> >>' % (w_pt, h_pt, content, image))
        self.kids.append(page)

    def close(self):
        self._obj(2, b'<< /Type /Pages /Kids [%s] /Count %d >>' % (b' '.join(b'%d 0 R' % k for k in self.kids), len(self.kids)))
        self._obj(1, b'<< /Type /Catalog /Pages 2 0 R >>')
        xref = self.f.tell()
        n = self.next
        self.f.write(b'xref\n0 %d\n0000000000 65535 f \n' % n)
        for i in range(1, n):
            self.f.write(b'%010d 00000 n \n' % self.offsets.get(i, 0))
        self.f.write(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (n, xref))
        self.f.close()


def compare_strip(images, H=1100):
    tiles = [im.resize((int(im.width * H / im.height), H), Image.LANCZOS) for im in images]
    comp = Image.new('RGB', (sum(t.width for t in tiles) + 10 * (len(tiles) - 1), H), (90, 90, 90))
    x = 0
    for t in tiles:
        comp.paste(t, (x, 0)); x += t.width + 10
    return comp


def parse_pages(spec, doc):
    """'3,5-7' (the page numbers of document.json: consecutive over the book, not the printed ones) -> page indexes;
    None -> all."""
    if not spec:
        return list(range(len(doc['pages'])))
    want = set()
    for part in str(spec).split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1); want.update(range(int(a), int(b) + 1))
        else:
            want.add(int(part))
    return [i for i, p in enumerate(doc['pages']) if p['page'] in want]


OWN_FILE = re.compile(r'(?:page_(\d{3,})_([A-Z]?)(_added\d+)?|compare_page_(\d{3,}))\.png')


def remove_old_pages(out_dir, doc, whole=True, added_names=()):
    """Delete page images of earlier renders that are no page of the book any more -> their names.  When a scan becomes a
    single page or is left out, the pages after it get other numbers and sides, and the old files would stay among the
    new ones.  ``whole``: all pages were drawn, so ``compare.png`` of a render of a few pages is old too.  Only files with
    render.py's own names are touched.  ``added_names``: the files of the added pages there are now."""
    sides = {p['page']: p.get('side', '') for p in doc['pages']}
    old = []
    for f in sorted(Path(out_dir).iterdir()):
        m = OWN_FILE.fullmatch(f.name)
        if m and f.is_file():
            gone = f.name not in added_names if m.group(3) else sides.get(int(m.group(1))) != m.group(2) if m.group(1) else \
                int(m.group(4)) not in sides
        else:
            gone = f.name == 'compare.png' and whole and len(sides) > 4
        if gone:
            f.unlink()
            old.append(f.name)
    return old


def render(doc, trans, out_dir, fonts, background='paper', ink='auto', resolution='auto', para_indent_em=None,
           tracking=None, size_scale=1.0, word_space=1.0, pages=None, settings=None, pdf=None, pdf_dpi=None,
           output_dpi=None, position=None, arguments=None):
    """Lay out the whole book, draw the pages ``pages`` (indexes; default all) into ``out_dir``.

    ``tracking``: None = fit the letter-spacing so the translation fills the original line widths; a number =
    fixed letter-spacing in em (0 = none).  ``size_scale`` and ``word_space`` multiply the chosen font size and
    the natural word space.  ``ink``: (R, G, B) or 'auto' (``typecolour.match_ink``: the scan's ink hue at the shade
    where the rebuilt text is as dark as the scan).  ``settings``
    (a dict, see ``layout.DEFAULTS``) overrides these.  ``pdf``: a file name in ``out_dir`` for the drawn pages as one
    PDF, at ``pdf_dpi`` (default: the output resolution).  ``output_dpi``: resolution of the drawn pages (default
    ``DEFAULT_OUTPUT_DPI``; ignored for ``resolution`` 'work').  ``position``: 'original' (as scanned, default) or
    'centered' (``page_frame``); default ``settings['page_position']``.
    Returns (file names, report)."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    st = {'tracking': tracking, 'size_scale': size_scale, 'word_space': word_space, 'paragraph_indent_em': para_indent_em}
    st.update(settings or {})
    plan = make_plan(doc, trans, fonts, st)
    report = plan['report']
    if arguments:
        report['arguments'] = list(arguments)          # the command's options: workflow.py sees when the settings changed
    if ink is None or ink == 'auto':
        from typecolour import match_ink
        ink, report['ink_match'] = match_ink(doc, fonts)
        ink = ink or measure_ink(doc) or INK
    report['ink'] = plan['ink'] = list(ink)
    idx = list(range(len(doc['pages']))) if pages is None else list(pages)
    names, tiles = [], []
    many = len(idx) > 4
    pdf_w = PdfWriter(out_dir / pdf) if pdf else None
    sheets = added.names(plan)
    for s in plan['added']:                            # an empty page with text of a page that is drawn
        if 'instead' in s and s['source'] in idx and s['instead'] not in idx:
            idx.insert(idx.index(s['source']) + 1, s['instead'])
    for k, pi in enumerate(idx, 1):
        page = doc['pages'][pi]
        canvas, orig = draw_page(doc, plan, pi, fonts, background, ink, resolution, output_dpi=output_dpi,
                                 position=position or st.get('page_position') or 'original')
        name = 'page_%03d_%s.png' % (page['page'], page.get('side', ''))
        canvas.save(out_dir / name); names.append(name)
        if pdf_w:
            pdf_w.add(canvas, pdf_dpi or WORK_DPI * output_scale(page, resolution, output_dpi))
        if many:                                      # a whole book: one comparison per page, written at once
            compare_strip([orig, canvas]).save(out_dir / ('compare_page_%03d.png' % page['page']))
        else:                                         # keep small copies only (full-resolution pages are large)
            tiles += [im.resize((int(im.width * 1100 / im.height), 1100), Image.LANCZOS) for im in (orig, canvas)]
        for sheet, name in sheets:                     # pages added after this one
            if sheet['after'] == pi or sheet['source'] == pi and sheet['after'] not in idx:
                img = added.draw(doc, plan, sheet, fonts, ink, output_scale(page, resolution, output_dpi),
                                 position or st.get('page_position') or 'original')
                img.save(out_dir / name); names.append(name)
                if pdf_w:
                    pdf_w.add(img, pdf_dpi or WORK_DPI * output_scale(page, resolution, output_dpi))
        log.info('render', '[%d/%d] page %d%s drawn' % (k, len(idx), page['page'], page.get('side', '')))
        del canvas, orig
    if tiles:
        compare_strip(tiles).save(out_dir / 'compare.png')
    if pdf_w:
        pdf_w.close()
        report['pdf'] = pdf
    (out_dir / 'layout.json').write_text(json.dumps({k: v for k, v in plan.items() if k != 'report'}, ensure_ascii=False),
                                         encoding='utf-8')
    (out_dir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    old = remove_old_pages(out_dir, doc, len(idx) == len(doc['pages']), {n for _, n in sheets})
    if old:
        log.info('render', 'removed %d page image(s) of an earlier render that are not in the book any more' % len(old))
    return names, report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('document', type=Path, help='document.json written by versio.py')
    ap.add_argument('translations', type=Path, help='JSON with {"units": {unit_id: {"pl": text}}}')
    ap.add_argument('-o', '--output', type=Path, default=None, help='default: <document dir>/render')
    ap.add_argument('--font', type=Path, help='regular serif TTF with Polish letters, or path@weight for a variable font, or the name of a bundled font, e.g. "Old Standard" (default: config/fonts.json, Crimson Text)')
    ap.add_argument('--font-set', choices=FONT_SETS, default='auto',
                    help='default font when --font is not given: auto = by the typeface of the original (Fraktur: Grenze Gotisch)')
    ap.add_argument('--bold-font', type=Path)
    ap.add_argument('--italic-font', type=Path)
    ap.add_argument('--f2-font', type=Path, help='"alt font 1" for text marked <f2>...</f2> (default: Archivo Narrow Bold)')
    ap.add_argument('--f3-font', type=Path, help='"alt font 2", <f3>...</f3> (default: Libre Bodoni Bold)')
    ap.add_argument('--f4-font', type=Path, help='"alt font 3", <f4>...</f4> (default: Rum Raisin)')
    ap.add_argument('--background', choices=['paper', 'scan'], default='paper',
                    help='paper: clean canvas (default); scan: the scanned page with text blocks wiped')
    ap.add_argument('--resolution', choices=['auto', 'work'], default='auto',
                    help='auto: pages at --dpi (from the full-resolution scan when there is one); work: analysis scale')
    ap.add_argument('--page-position', choices=POSITIONS, default='original',
                    help='original: content where it is on the scan (left / right pages differ; print); centered: '
                         'one page size, content centred and level on every page (a PDF for the screen)')
    ap.add_argument('--added-pages', choices=added.ADDED_PAGES, default='book',
                    help='text that has no place on its page gets a page of its own with the same number. book: a whole spread in a book of '
                         'spreads (text on the left page), a page in a book of single pages; page: always one page; none: drawn below the text')
    ap.add_argument('--dpi', type=float, default=None,
                    help='resolution of the drawn pages (default %g; text is drawn at this size)' % DEFAULT_OUTPUT_DPI)
    ap.add_argument('--tracking', default='auto',
                    help="letter-spacing: 'auto' (default) fits it per block so the translation fills the original "
                         "line widths; a number in em (e.g. 0.05) fixes it; 0 = none")
    ap.add_argument('--size-scale', type=float, default=1.0, help='multiply the chosen font size (default 1.0)')
    ap.add_argument('--word-space', type=float, default=1.0, help='multiply the natural word space (default 1.0)')
    ap.add_argument('--ink', default='auto', help="text colour R,G,B, or 'auto' (default): the scan's ink, shaded so the text is as dark as on the scan")
    ap.add_argument('--paragraph-indent', type=float, default=None,
                    help='first-line indent in em (default: as in the original page, normally none)')
    ap.add_argument('--pages', help="draw only these pages (the document's page numbers, e.g. 3,5-7); the layout still covers the book")
    ap.add_argument('--overrides', type=Path,
                    help="human adjustments of blocks and pages (a project's review/render_overrides.json, see render_overrides.py)")
    ap.add_argument('--pdf', nargs='?', const='book.pdf', help='also write the drawn pages as one PDF (default name book.pdf)')
    ap.add_argument('--pdf-dpi', type=float, help='PDF resolution (default: the page resolution, so the PDF has the physical size of the scans)')
    ap.add_argument('--text-edits', type=Path, default=None,
                    help='human corrections of the translation (review/text_edits.json, text_edits.py), set over it')
    ap.add_argument('--heading-sizes', default=','.join('%g' % x for x in HEADING_SCALE.values()),
                    help='sizes of <h1>…<h8> in corrected texts, × the size of the text they are in (default 4,3.2,2.5,2,1.6,1.3,1.1,0.9)')
    ap.add_argument('--figure-edits', type=Path, default=None,
                    help='human decisions about illustrations: removed or turned into text (review/figure_edits.json, figure_edits.py)')
    ap.add_argument('--fitting', choices=added.FITTING, default='both',
                    help='what a page may change when its text is too long. both: letter-spacing and size; spacing: only the letter-spacing; '
                         'size: only the size; overflow: neither, the text goes on on the next page or gets an added one')
    ap.add_argument('--no-page-fit', action='store_const', const='size', dest='fitting', help='the same as --fitting size')
    a = ap.parse_args()
    doc = json.loads(a.document.read_text(encoding='utf-8'))
    doc['_dir'] = str(a.document.parent)
    if a.figure_edits:
        import figure_edits
        r = figure_edits.apply(doc, figure_edits.load(a.figure_edits))
        log.info('render', 'illustrations: %d removed, %d turned into text by hand%s' % (
            len(r['removed']), len(r['text']), '; %d stale (not applied): %s' % (len(r['stale']), ', '.join(r['stale'])) if r['stale'] else ''))
    evened = evenscale.even_out(doc)
    if evened:
        log.info('render', 'pages without enough lines to measure their scale get that of the book: %s' % ', '.join(map(str, evened)))
    trans = json.loads(a.translations.read_text(encoding='utf-8'))
    trans, moved, lost = unitmatch.align(doc, trans)
    if moved or lost:
        log.info('render', 'WARNING the book was read again after its translation: %d text(s) found again under another number, %d unit(s) '
                 'without a translation keep the original (run the translation)' % (len(moved), len(lost)))
    if a.text_edits:
        import text_edits as TE
        edits = TE.load(a.text_edits)
        TE.follow(edits, trans, doc)
        trans, applied, orphans = TE.apply(trans, edits, doc)
        log.info('render', 'text edits: %d unit(s) with a human correction%s' % (
            len(applied), '; %d edit(s) match no unit (the German changed) and are not used' % len(orphans) if orphans else ''))
    out = a.output or a.document.parent / 'render'
    ink = 'auto' if a.ink == 'auto' else tuple(int(v) for v in a.ink.split(','))
    log.info('render', 'typesetting %d pages with %d translated units' % (len(doc['pages']), len(trans['units'])))
    if _HYPH is None:
        log.info('render', 'pyphen not installed: no hyphenation (pip install pyphen)')
    pages = parse_pages(a.pages, doc)
    if a.pages and not pages:
        have = [p['page'] for p in doc['pages']]
        log.info('render', 'ERROR no page matches --pages %s (pages of this document: %s-%s)' % (a.pages, min(have), max(have)))
        sys.exit(2)
    settings = {'fitting': a.fitting, 'added_pages': a.added_pages}
    stale = []
    if a.overrides:
        import render_overrides
        by_hand = render_overrides.load(a.overrides)
        carried = render_overrides.carry(doc, by_hand)
        if carried:
            log.info('render', 'overrides: %d follow their block to a page read again: %s' % (len(carried), ', '.join(carried)))
        settings['blocks'], settings['pages'], stale = render_overrides.resolve(doc, by_hand)
        log.info('render', 'overrides: %d block(s), %d page(s) adjusted by hand' % (len(settings['blocks']), len(settings['pages'])))
    fonts = Fonts(a.font, a.bold_font, a.italic_font, a.f2_font, font_set(a.font_set, doc), a.f3_font, a.f4_font)
    try:
        hs = all_heading_sizes(a.heading_sizes.split(','))
        assert len(hs) == len(HTAGS) and all(HEADING_RANGE[0] <= x <= HEADING_RANGE[1] for x in hs)
    except (ValueError, AssertionError):
        ap.error('--heading-sizes: eight numbers from 0.5 to 8, e.g. 4,3.2,2.5,2,1.6,1.3,1.1,0.9')
    fonts.set_heading_scale(hs)
    names, rep = render(doc, trans, out, fonts, a.background, ink, a.resolution, a.paragraph_indent,
                        None if a.tracking == 'auto' else float(a.tracking), a.size_scale, a.word_space,
                        pages=pages, settings=settings, pdf=a.pdf, pdf_dpi=a.pdf_dpi, output_dpi=a.dpi, position=a.page_position,
                        arguments=sys.argv[1:])
    for s in stale:
        log.info('render', 'WARNING stale override (not applied): ' + s)
    for r in rep['units']:
        log.info('render', '%s %s: %d lines (original %d), size %.1f px, tracking %.3f em' % (r['unit'], r['kind'], r['lines'], r['lines_original'], r['size_px'], r['tracking_em']))
    for r in rep['pages']:
        log.info('render', 'page %d body: %d of %d lines used, size %.1f px, tracking %.3f em' % (
            r['page'], r['body_lines_used'], r['body_lines_capacity'], r['size_px'], r['tracking_em']))
    for w in rep['warnings']:
        log.info('render', 'WARNING ' + w)
    kinds = {}
    for c in rep.get('checks', []):
        kinds[c['kind']] = kinds.get(c['kind'], 0) + 1
    log.info('render', 'ink %s' % ','.join(str(v) for v in rep['ink']))
    log.info('render', 'checks: %s' % (', '.join('%s %d' % kv for kv in sorted(kinds.items())) or 'none'))
    log.info('render', 'wrote %s' % ', '.join(names) + ', compare, layout.json, report.json in %s' % out)


if __name__ == '__main__':
    main()
