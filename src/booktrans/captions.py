"""Caption OCR helpers for stage 2 (no GUI, no project: pure functions on page arrays and line dicts).

Captions are the weakest text on a page: small, often letter-spaced capitals, set right against the picture.  Three
things go wrong in a whole-region OCR pass and are repaired here:

* the paper mask painted over a figure before OCR (``illustrations.mask_box``, a few pixels larger than the figure)
  covers the tops of a caption that touches the picture -> ``clip_mask`` stops it at the caption;
* Tesseract (``--psm 6`` over a large region) breaks one caption into several few-letter pieces ->
  ``join_caption_rows`` makes the pieces under one figure on one row one line again;
* a word box runs up into the picture, so the letters seem two or three times their size and the caption was taken for
  a heading and set huge -> ``credible_height`` checks the height against the width of the letters;
* the pieces come back as near-random letters -> ``reocr_line`` reads the caption's own strip again, enlarged and as
  a single text line (``--psm 7``); the better reading (higher confidence) is kept.

Coordinates are working-scale page pixels; lines are stage 2 line dicts (``bbox``, ``text``, ``confidence``,
``glyph_height``, ``words``, ``type``).
"""
import re

import numpy as np

import typeface

PICTURE_NO = re.compile(r'\s*(?:Abb(?:ildung(?:en)?)?|Bild(?:er)?|Fig(?:ur)?|Tafel|Taf)\b\.?\s*\d')      # how a caption begins
FIGURE_NUMBER = re.compile(r'\s*\d{1,3}\.?\s+[A-ZÄÖÜ][A-ZÄÖÜ\-]{2,}')                     # ... or with a number and a word in capitals
LETTER = re.compile(r'[A-Za-zÄÖÜäöüß0-9]')


def begins(text):
    """Does the text begin like a caption: ``Abb. 12. ...``, ``52 LEOBSCHÜTZ, ...``?"""
    return bool(PICTURE_NO.match(text) or FIGURE_NUMBER.match(text))


def under_picture(box, picture, below=60, inside=12):
    """``box`` starts at the foot of ``picture``: at most ``below`` px under its edge or ``inside`` px within, and shares a good part
    of its width with it."""
    return -inside <= box[1] - picture[3] <= below and \
        min(box[2], picture[2]) - max(box[0], picture[0]) > .3 * min(box[2] - box[0], picture[2] - picture[0])


def _ov(a1, a2, b1, b2):
    return max(0, min(a2, b2) - max(a1, b1))


def clip_mask(box, text_boxes, max_overlap=14):
    """The figure mask ``box`` [x1,y1,x2,y2] shrunk so it does not cover text regions that only touch the figure (an
    overlap of at most ``max_overlap`` px at one edge: a caption set against the picture).  Text regions deep inside
    the figure (labels in a drawing) are left alone."""
    x1, y1, x2, y2 = box
    for tx1, ty1, tx2, ty2 in text_boxes:
        if _ov(x1, x2, tx1, tx2) <= 0 or _ov(y1, y2, ty1, ty2) <= 0:
            continue
        horiz = _ov(x1, x2, tx1, tx2) > 0.5 * (tx2 - tx1)
        vert = _ov(y1, y2, ty1, ty2) > 0.5 * (ty2 - ty1)
        if horiz and ty2 > y2 and y2 - ty1 <= max_overlap:          # caption below, its top under the mask
            y2 = min(y2, ty1 - 1)
        elif horiz and ty1 < y1 and ty2 - y1 <= max_overlap:        # caption above
            y1 = max(y1, ty2 + 1)
        elif vert and tx2 > x2 and x2 - tx1 <= max_overlap:         # caption right of the figure
            x2 = min(x2, tx1 - 1)
        elif vert and tx1 < x1 and tx2 - x1 <= max_overlap:         # caption left of the figure
            x1 = max(x1, tx2 + 1)
    return [x1, y1, x2, y2]


def figure_of(line, figures, below=45):
    """The figure (index into ``figures``: [x1,y1,x2,y2] boxes) a caption line sits directly under or over, or None."""
    x1, y1, x2, y2 = line['bbox']
    cx = (x1 + x2) / 2
    best = None
    for i, (fx1, fy1, fx2, fy2) in enumerate(figures):
        if not fx1 - 10 <= cx <= fx2 + 10:
            continue
        d = y1 - fy2 if y1 >= fy2 - 12 else (fy1 - y2 if y2 <= fy1 + 12 else None)
        if d is not None and d <= below and (best is None or d < best[0]):
            best = (d, i)
    return best[1] if best else None


def _same_row(a, b):
    return _ov(a['bbox'][1], a['bbox'][3], b['bbox'][1], b['bbox'][3]) >= 0.4 * min(
        a['bbox'][3] - a['bbox'][1], b['bbox'][3] - b['bbox'][1])


def gap_has_ink(page, a, b, frac=0.12):
    """True when the row between caption pieces ``a`` and ``b`` (left to right) holds ink: letters the OCR dropped.  A
    blank gap wider than two glyph heights separates two captions."""
    x1, x2 = a['bbox'][2], b['bbox'][0]
    gh = max(a.get('glyph_height') or 0, b.get('glyph_height') or 0, 6)
    if x2 - x1 <= 2 * gh:
        return True
    if page is None:
        return False
    y1 = min(a['bbox'][1], b['bbox'][1]); y2 = max(a['bbox'][3], b['bbox'][3])
    strip = np.asarray(page[max(0, int(y1)):int(y2) + 1, int(x1) + 2:int(x2) - 1], dtype=np.float32)
    if strip.size == 0:
        return False
    g = strip.mean(axis=2) if strip.ndim == 3 else strip
    paper = float(np.percentile(np.asarray(page, dtype=np.float32).mean(axis=2) if np.ndim(page) == 3 else page, 90))
    cols = (g < 0.75 * paper).any(axis=0)
    return float(cols.mean()) >= frac


# Capitals are about as wide as they are tall (0.7-1.3 of the height over a word); a box whose letters look much
# narrower than that is not as tall as the letters in it.
CAPS_ADVANCE = 0.9
CAPS_TOO_TALL = 0.65
CAPS_TOO_FLAT = 2.5


def credible_height(line):
    """The glyph height of a line of capitals, corrected when it cannot be true for letters of that width: the box of a
    word set right under a picture can include a strip of the picture (26 px for letters of 8), or collapse to a pixel.
    Other lines keep their height."""
    h = line.get('glyph_height') or 0
    ws = [w for w in line.get('words') or [] if len(w['text']) >= 3]
    if not h or not ws or line.get('uppercase_ratio', 0) <= .6:
        return h
    adv = float(np.median([(w['bbox'][2] - w['bbox'][0]) / len(w['text']) for w in ws]))      # one stretched word: no matter
    if CAPS_TOO_TALL <= adv / h <= CAPS_TOO_FLAT:
        return h
    return round(adv / CAPS_ADVANCE, 1)


def tighten(line, height=None):
    """A line whose box is much taller than its letters (it reaches into the picture above it, or over the next line):
    the box is cut to the rows most of its words share.  ``height``: the credible glyph height, when the measured one
    was wrong; the foot of the letters is then the lower edge of the box, where the picture is not."""
    x1, y1, x2, y2 = line['bbox']
    h = height or line.get('glyph_height') or 0
    if not h:
        return line
    new = dict(line, glyph_height=h)
    if y2 - y1 <= 1.6 * h:
        return new
    if height and height < 0.8 * (line.get('glyph_height') or 0):
        new['bbox'] = [x1, int(round(y2 - 1.3 * h)), x2, y2]
        return new
    ws = [w['bbox'] for w in line.get('words') or [] if w['bbox'][3] - w['bbox'][1] <= 1.6 * h]
    if ws:
        t, b = float(np.median([w[1] for w in ws])), float(np.median([w[3] for w in ws]))
        if b - t >= 0.6 * h:
            new['bbox'] = [x1, max(y1, int(t) - 1), x2, min(y2, int(b) + 1)]
    return new


def _row_line(row):
    """The caption pieces of one printed row as one line: their words from left to right, a word read twice once."""
    if len(row) == 1:
        return row[0]
    row = sorted(row, key=lambda l: (-(l.get('confidence') or 0), l['bbox'][0]))
    words = []
    for w in (w for l in row for w in l.get('words') or []):
        a, b = w['bbox'][0], w['bbox'][2]
        if all(_ov(a, b, o['bbox'][0], o['bbox'][2]) < 0.5 * max(1, min(b - a, o['bbox'][2] - o['bbox'][0])) for o in words):
            words.append(w)
    words.sort(key=lambda w: w['bbox'][0])
    left = sorted(row, key=lambda l: l['bbox'][0])
    m = dict(left[0], words=words, word_count=len(words), joined_from=[l['text'] for l in left],
             text=' '.join(w['text'] for w in words) if words else ' '.join(l['text'] for l in left),
             confidence=round(float(np.mean([l.get('confidence') or 0 for l in row])), 1),
             glyph_height=round(float(np.median([l['glyph_height'] for l in row])), 1))
    m['bbox'] = [min(l['bbox'][0] for l in row), min(l['bbox'][1] for l in row),
                 max(l['bbox'][2] for l in row), max(l['bbox'][3] for l in row)]
    return m


def merge_overlapping(groups):
    """Caption line groups whose boxes lie over each other are one caption (a legend in several columns, a second row
    under the first): set apart they were printed on top of each other.  Lines in reading order, the pieces of one row
    as one line."""
    def box(g):
        return [min(l['bbox'][0] for l in g), min(l['bbox'][1] for l in g),
                max(l['bbox'][2] for l in g), max(l['bbox'][3] for l in g)]
    groups = [list(g) for g in groups]
    changed = True
    while changed:
        changed = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = box(groups[i]), box(groups[j])
                small = min((r[2] - r[0]) * (r[3] - r[1]) for r in (a, b))
                if small > 0 and _ov(a[0], a[2], b[0], b[2]) * _ov(a[1], a[3], b[1], b[3]) >= 0.4 * small:
                    groups[i] += groups.pop(j)
                    changed = True
                    break
            if changed:
                break
    for g in groups:
        rows = []
        for ln in sorted(g, key=lambda l: l['bbox'][1]):
            if rows and _same_row(rows[-1][0], ln):
                rows[-1].append(ln)
            else:
                rows.append([ln])
        g[:] = [_row_line(r) for r in rows]
    return groups


def _between(lines, a, b):
    """Another piece stands between ``a`` and ``b`` on their rows: the ink there is its own."""
    y1, y2 = min(a['bbox'][1], b['bbox'][1]), max(a['bbox'][3], b['bbox'][3])
    return any(l is not a and l is not b and _ov(l['bbox'][0], l['bbox'][2], a['bbox'][2], b['bbox'][0]) > 0
               and _ov(l['bbox'][1], l['bbox'][3], y1, y2) > 0.4 * (l['bbox'][3] - l['bbox'][1]) for l in lines)


def join_caption_rows(lines, figures, page=None):
    """Caption pieces on one row under (or over) one figure -> one line, left to right, when the gaps between them hold
    ink (``gap_has_ink``: letters the OCR dropped) or are narrow.  Side-by-side captions - under different figures, or
    under one wide picture with blank paper between them - stay apart.  Returns the new list (other lines unchanged,
    order by position)."""
    caps = [l for l in lines if l.get('type') == 'caption_line']
    rest = [l for l in lines if l.get('type') != 'caption_line']
    groups = []
    for ln in sorted(caps, key=lambda l: l['bbox'][0]):
        fi = figure_of(ln, figures)
        for g in groups:
            last = g['lines'][-1]
            if fi is not None and g['fig'] == fi and _same_row(ln, last) and not _between(caps, last, ln) and \
                    gap_has_ink(page, last, ln):
                g['lines'].append(ln)
                break
        else:
            groups.append({'fig': fi, 'lines': [ln]})
    out = list(rest)
    for g in groups:
        ls = g['lines']
        if len(ls) == 1:
            out.append(ls[0])
            continue
        ls.sort(key=lambda l: l['bbox'][0])
        m = dict(ls[0])
        m['bbox'] = [min(l['bbox'][0] for l in ls), min(l['bbox'][1] for l in ls),
                     max(l['bbox'][2] for l in ls), max(l['bbox'][3] for l in ls)]
        m['text'] = ' '.join(l['text'] for l in ls)
        m['words'] = [w for l in ls for w in l.get('words', [])]
        m['word_count'] = sum(l.get('word_count', 0) for l in ls)
        m['confidence'] = round(float(np.mean([l['confidence'] for l in ls])), 1)
        hs = [l['glyph_height'] for l in ls if l.get('glyph_height')]
        m['glyph_height'] = round(float(np.median(hs)), 1) if hs else ls[0].get('glyph_height', 0)
        m['joined_from'] = [l['text'] for l in ls]
        m['classification_reason'] = 'caption pieces on one row under one figure, joined'
        out.append(m)
    return sorted(out, key=lambda z: (z['bbox'][1], z['bbox'][0]))


def strip_for(page, bbox, hires=None, f=1.0, target=32.0):
    """The caption strip of ``bbox`` as a grey image enlarged so the glyphs are ~``target`` px tall, with a replicated
    border: (image, scale, (ox, oy)) - page = ox + x / scale."""
    import cv2
    x1, y1, x2, y2 = bbox
    h = max(4.0, y2 - y1)
    px, py = 8, max(4, int(round(0.6 * h)))
    src, k = (hires, f) if hires is not None and f > 1 else (page, 1.0)
    H, W = src.shape[:2]
    X1, Y1 = max(0, int((x1 - px) * k)), max(0, int((y1 - py) * k))
    X2, Y2 = min(W, int((x2 + px) * k)), min(H, int((y2 + py) * k))
    crop = src[Y1:Y2, X1:X2]
    if crop.size == 0:
        return None, 1.0, (0, 0)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
    s = float(min(4.0, max(2.0, target / h)))           # px per working px
    gray = cv2.resize(gray, None, fx=s / k, fy=s / k, interpolation=cv2.INTER_CUBIC if s > k else cv2.INTER_AREA)
    b = 12
    gray = cv2.copyMakeBorder(gray, b, b, b, b, cv2.BORDER_REPLICATE)
    return gray, s, (X1 / k - b / s, Y1 / k - b / s)


def reading_score(text, conf):
    """How believable an OCR reading of a caption is: its confidence, less for few letters and for junk characters."""
    t = text.strip()
    if not t:
        return -1.0
    letters = len(LETTER.findall(t))         # letters and figures (a caption number counts)
    junk = len(re.findall(r'[^\w\s,.;:()\-–\'"„“]', t))
    return float(conf) * min(1.0, letters / 6.0) - 8.0 * junk


def read_strip(page, bbox, lang, hires=None, f=1.0, ocr=None):
    """OCR of one caption strip (enlarged, ``--psm 7``): (text, mean confidence, words in page coordinates) or
    ('', 0, []).  ``ocr``: image -> tesseract data dict (for tests)."""
    img, s, (ox, oy) = strip_for(page, bbox, hires, f)
    if img is None:
        return '', 0.0, []
    if ocr is None:
        ocr = lambda im: typeface.image_data(im, lang, '--psm 7')
    d = ocr(img)
    words = []
    for i, t in enumerate(d['text']):
        t = typeface.clean((t or '').strip(), lang)
        try:
            c = float(d['conf'][i])
        except (TypeError, ValueError):
            c = -1
        if not t or c < 0:
            continue
        words.append({'text': t, 'conf': round(c, 1),
                      'bbox': [int(round(ox + d['left'][i] / s)), int(round(oy + d['top'][i] / s)),
                               int(round(ox + (d['left'][i] + d['width'][i]) / s)),
                               int(round(oy + (d['top'][i] + d['height'][i]) / s))]})
    if not words:
        return '', 0.0, []
    return ' '.join(w['text'] for w in words), round(float(np.mean([w['conf'] for w in words])), 1), words


def read_gap(page, bbox, lang, hires=None, f=1.0, ocr=None):
    """OCR of a hole in a text line (``--psm 7``), cut close so that the lines above and below stay out: its words in
    page coordinates, [] when it does not look like text (fewer than two letters or figures, or letters of an
    impossible width: a stain, a pencil stroke)."""
    import cv2
    src, k = (hires, f) if hires is not None and f > 1 else (page, 1.0)
    if ocr is None:
        ocr = lambda im: typeface.image_data(im, lang, '--psm 7')
    x1, x2, h = bbox[0], bbox[2], bbox[3] - bbox[1]
    best = (-1.0, [])
    for pad, tall, border in ((1, 48, 15), (3, 60, 15)):
        y1, y2 = bbox[1] - pad, bbox[3] + pad
        crop = src[max(0, int(y1 * k)):int(y2 * k), max(0, int(x1 * k)):int(x2 * k)]
        if crop.size == 0:
            return []
        gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
        s = tall / gray.shape[0]
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        d = ocr(cv2.copyMakeBorder(gray, border, border, border, border, cv2.BORDER_REPLICATE))
        words = []
        for i, t in enumerate(d['text']):
            t, c = typeface.clean((t or '').strip(), lang), float(d['conf'][i])
            if not t or c < 0 or not (LETTER.search(t) or t in ('-', '–', '—')):      # a dash between two years counts
                continue
            to = lambda v, o: int(round(o + (v - border) / (s * k)))
            words.append({'text': t, 'conf': round(c, 1),
                          'bbox': [max(x1, to(d['left'][i], x1)), bbox[1],
                                   min(x2, to(d['left'][i] + d['width'][i], x1)), bbox[3]]})
        n = sum(len(LETTER.findall(w['text'])) for w in words)
        wide = sum(w['bbox'][2] - w['bbox'][0] for w in words)
        if n >= 2 and 0.2 * h <= wide / sum(len(w['text']) for w in words) <= 1.2 * h:
            score = float(np.mean([w['conf'] for w in words]))
            if score > best[0]:
                best = (score, words)
    return best[1]


def reocr_line(line, page, lang, hires=None, f=1.0, ocr=None):
    """Read a caption line's strip again (``read_strip``); returns the line updated with the new reading when it
    scores better (``reading_score``), else the line unchanged."""
    text, conf, words = read_strip(page, line['bbox'], lang, hires, f, ocr)
    if not words:
        return line
    if reading_score(text, conf) <= reading_score(line['text'], line.get('confidence', 0)) + 2:
        return line
    new = dict(line, text=text, confidence=conf, words=words, word_count=len(words),
               ocr_first={'text': line['text'], 'confidence': line.get('confidence')}, reocr='caption strip, psm 7')
    chars = re.sub(r'[^A-Za-zÄÖÜäöüß]', '', text)
    new['uppercase_ratio'] = round(sum(c.isupper() for c in chars) / max(1, len(chars)), 2)
    return new


def is_junk_caption(line):
    """A short caption piece that even the re-read could not make sense of (a speck of the picture read as letters)."""
    t = line['text'].strip()
    return len(t) < 8 and reading_score(t, line.get('confidence', 0)) < 12


def drop_junk_in_figures(lines, figures, conf=50):
    """Lines (not captions) with low confidence that lie inside a figure or largely over it (at least 40 % of the line's
    box): the picture read as letters - typically a photo's bottom edge, uncovered where the figure's mask stops at a
    caption set right under it (``clip_mask``)."""
    out = []
    for ln in lines:
        x1, y1, x2, y2 = ln['bbox']
        area = max(1, (x2 - x1) * (y2 - y1))
        over = max([_ov(x1, x2, fx1, fx2) * _ov(y1, y2, fy1, fy2) / area for fx1, fy1, fx2, fy2 in figures] or [0])
        if over >= 0.4 and ln.get('type') != 'caption_line' and ln.get('confidence', 100) < conf:
            continue
        out.append(ln)
    return out
