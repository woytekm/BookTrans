"""Large first letters at the start of a chapter: found on the page, read alone, joined to their word.

Two kinds: **dropped** (the letter reaches down beside two or more lines, which start right of it) and **raised** (it stands on the
line it begins and rises above it).  Read together with the text such a letter spoils it: Tesseract puts it into a wrong word, mixes
up the lines beside it, or loses the line; a raised one was even taken for a picture together with its whole line.  So stage 1
looks for them first (``find``), and both stages work on a copy of the page without them (``paint_over``).  Stage 2 puts the letter
back in front of the first word (``join``), and the paragraph notes it as ``initial``, which the rendering uses.

An initial is ink of its own, much taller than the letters of the text, that

* stands on the baseline of a line of ordinary letters which begins right behind it,
* has the next line begin below it, at the same left edge,
* has no text to the left of it, and no other large letter beside it (that is a heading),
* lies on clean paper (not in a photo),
* and is read as a letter.

Sizes are pixels of the working page (line pitch about ``PITCH``); ``outline`` is a polygon, because a letter with an arm (``T``,
``V``) can hang over the small letters behind it.
"""
import re

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

PITCH = 23                      # line pitch of the working page (scale.py)
MIN_H, MAX_H = 1.3, 6.0         # height of the letter in line pitches
MAX_W = 1.6                     # width : height
SMALL = (5, 21)                 # height of the ordinary letters
NEAR = 14                       # px between the letter and the line it begins
REACH = 260                     # px of that line that are looked at
ENOUGH = 6                      # ordinary letters on a line
WORD_GAP = 9                    # px: from here on the letter is a word of its own
SURE = 25                       # confidence of the letter, over four readings (its place on the page has told most already)
CLEAN = 14                      # spread of the brightness of the paper around it


def _pieces(gray):
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41 * 3, 25)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bw, 8)
    boxes = [(i, x, y, x + w, y + h) for i, (x, y, w, h, a) in enumerate(stats.tolist()) if i and a >= 12]
    return labels, boxes


def candidates(rgb, margins=(0, 0, 0, 0)):
    """What looks like an initial, by its place among the lines: [{bbox, lines, kind, outline, gap}]."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    ml, mt, mr, mb = margins
    labels, boxes = _pieces(gray)
    small = np.array([b[1:] for b in boxes if SMALL[0] <= b[4] - b[2] <= SMALL[1] and b[3] - b[1] <= 60] or [(0, 0, 0, 0)])
    sx1, sx2, sfoot = small[:, 0], small[:, 2], small[:, 3]

    def on_line(foot, a, b, tol=3):
        """The ordinary letters that stand on this baseline between two x."""
        return small[(abs(sfoot - foot) <= tol) & (sx1 >= a) & (sx2 <= b)]

    out = []
    for i, x1, y1, x2, y2 in boxes:
        h, w = y2 - y1, x2 - x1
        if not (MIN_H * PITCH <= h <= MAX_H * PITCH and .15 * h <= w <= MAX_W * h):
            continue
        if x1 < ml or y1 < mt or x2 > W - mr or y2 > H - mb:
            continue
        own = on_line(y2, x2 - w // 2, x2 + REACH)
        own = own[own[:, 0] > x1 + w // 3] if len(own) else own
        if len(own) < ENOUGH or own[:, 0].min() - x2 > NEAR:
            continue
        if len(on_line(y2, x1 - 3 * PITCH, x1)) > 1:                                     # not the start of its line
            continue
        if any(j != i and b1 > x1 and a1 < x2 + 2 * PITCH and a1 >= x1 + w // 2 and b2 - a2 >= .7 * h and abs(b2 - y2) <= .3 * h
               for j, a1, a2, b1, b2 in boxes):                                          # another large letter: a heading
            continue
        below = small[(sfoot > y2 + .6 * PITCH) & (sfoot < y2 + 1.5 * PITCH) & (sx1 >= x1 - PITCH) & (sx2 <= x1 + REACH)]
        if len(below) < ENOUGH or abs(below[:, 0].min() - x1) > .6 * PITCH:
            continue
        # the lines beside it: from its foot upwards
        beside = small[(sx1 > x2 - 2) & (sx2 <= x2 + REACH) & (sfoot <= y2 + 3) & (sfoot > y1)]
        lines = 1
        while True:
            foot = y2 - lines * PITCH
            row = beside[abs(beside[:, 3] - foot) <= .3 * PITCH]
            if foot - .4 * PITCH < y1 or len(row) < ENOUGH:
                break
            lines += 1
        first = y2 - (lines - 1) * PITCH                                                 # baseline of the first line
        over = first - 14 - y1                                                           # how far it rises above that line
        mine = np.isin(labels, [j for j, a1, a2, b1, b2 in boxes if j == i or
                                (a1 >= x1 - 2 and b1 <= x2 + 2 and a2 >= y1 - .4 * h and b2 <= y2 + 2 and
                                 (b2 <= y1 + 2 or (b1 - a1) * (b2 - a2) > 0 and labels[a2:b2, a1:b1].size and
                                  a1 < x1 + .8 * w and b2 <= y2 - .1 * h))]).astype(np.uint8)
        if not _on_paper(gray, labels, x1, y1, x2, y2):
            continue
        ys, xs = np.nonzero(mine)
        contours, _ = cv2.findContours(mine, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        line1 = on_line(first, x2 - w // 2, x2 + REACH, 5)
        out.append({'bbox': [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1], 'top': int(y1), 'foot': int(y2),
                    'lines': lines, 'kind': 'dropped' if lines > 1 and over < .8 * PITCH else 'raised', 'baseline': int(first),
                    'gap': int(line1[:, 0].min() - x2) if len(line1) else NEAR,
                    'outline': [cv2.approxPolyDP(c, .6, True).reshape(-1, 2).tolist() for c in contours]})
    return out


def _on_paper(gray, labels, x1, y1, x2, y2):
    """The ground around the letter is even and as bright as paper: a photo or a hatched drawing is not."""
    a, b = max(0, y1 - 4), max(0, x1 - 8)
    part, ink = gray[a:y2 + 4, b:x2 + 2], (labels[a:y2 + 4, b:x2 + 2] > 0).astype(np.uint8)
    ground = part[cv2.dilate(ink, np.ones((5, 5), np.uint8)) == 0]
    around = gray[max(0, y1 - 60):y2 + 60, max(0, x1 - 60):x2 + REACH]
    return ground.size >= 30 and ground.std() <= CLEAN and np.median(ground) >= .85 * np.percentile(around, 80)


def _mask(shape, outline, f=1.0, grow=0):
    m = np.zeros(shape[:2], np.uint8)
    pts = [np.round((np.array(p, float) + .5) * f - .5).astype(np.int32).reshape(-1, 1, 2) for p in outline]
    cv2.fillPoly(m, pts, 255)
    cv2.polylines(m, pts, True, 255, max(1, int(round((1 + 2 * grow) * f))))
    return m


def read(rgb, ini, lang, hires=None, f=1.0):
    """(letter, confidence) of an initial read alone, or ('', 0)."""
    img, f = (hires, f) if hires is not None and f > 1 else (rgb, 1.0)
    pad = 12
    x1, y1, x2, y2 = [int(round(v * f)) for v in ini['bbox']]
    x1, y1 = max(0, x1), max(0, y1)
    gray = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    mask = _mask(gray.shape, [[(x - x1 / f, y - y1 / f) for x, y in p] for p in ini['outline']], f, 1)
    paper = int(np.percentile(gray, 90))
    gray = np.where(mask > 0, gray, paper).astype(np.uint8)
    found = {}
    for height in (44, 70):
        g = cv2.resize(gray, None, fx=height / gray.shape[0], fy=height / gray.shape[0],
                       interpolation=cv2.INTER_AREA if gray.shape[0] > height else cv2.INTER_CUBIC)
        g = cv2.copyMakeBorder(g, 2 * pad, 2 * pad, 2 * pad, 2 * pad, cv2.BORDER_CONSTANT, value=paper)
        for psm in (10, 8):
            d = pytesseract.image_to_data(g, lang=lang, config='--psm %d' % psm, output_type=Output.DICT)
            for t, c in zip(d['text'], d['conf']):
                t = re.sub(r'[^\w]', '', str(t or ''))
                if len(t) == 1 and t.isalpha() and float(c) > 0:
                    t = t.upper() if t != '\u00df' else 'B'
                    found[t] = found.get(t, 0) + float(c) / 4
    if not found:
        return '', 0
    t = max(found, key=found.get)
    return t, round(found[t], 1)


def find(rgb, margins, lang, hires=None, f=1.0):
    """The initials of a page: ``candidates`` that can be read as a letter, with ``letter`` and ``confidence``.  ``hires``: a
    function giving the full-resolution page (``f`` x this one)."""
    out = []
    for ini in candidates(rgb, margins):
        letter, sure = read(rgb, ini, lang, hires() if hires else None, f)
        if sure >= SURE:
            out.append(dict(ini, letter=letter, confidence=sure))
    return out


def paint_over(img, found, f=1.0):
    """A copy of the page (``f`` x the working page) without its initials, in the colour of the paper around each."""
    if not found:
        return img
    img = img.copy()
    for ini in found:
        x1, y1, x2, y2 = [int(round(v * f)) for v in ini['bbox']]
        m = _mask(img.shape, ini['outline'], f, 1)
        part = img[max(0, y1):y2, max(0, x1):x2]
        img[m > 0] = np.percentile(part.reshape(-1, img.shape[2]), 85, axis=0).astype(np.uint8)
    return img


def join(lines, found):
    """Put every letter back in front of the line it begins; its lines start at the left edge of the letter again, so nothing
    takes them for indented.  The line gets ``initial``: letter, box, ``lines``, ``kind``, ``baseline``.  A word set in capitals
    after the letter (``D IESES``) is written as a word (``Dieses``), with ``capitals`` noted.  -> the initials that found no line."""
    lost = []
    for ini in found:
        x1, y1, x2, y2 = ini['bbox']
        beside = [l for l in lines if l['bbox'][0] >= x1 - 2 and l['bbox'][0] <= x2 + 2 * PITCH and
                  ini['baseline'] - 1.2 * PITCH < (l['bbox'][1] + l['bbox'][3]) / 2 < ini['foot'] + .2 * PITCH]
        if not beside:
            lost.append(ini)
            continue
        first = min(beside, key=lambda l: abs((l['bbox'][1] + l['bbox'][3]) / 2 - (ini['baseline'] - .3 * PITCH)))
        words = first['text'].split(' ')
        note = {k: ini[k] for k in ('letter', 'bbox', 'top', 'foot', 'baseline', 'lines', 'kind')}
        rest = words[0]
        apart = ini['gap'] >= WORD_GAP
        letters = re.sub(r'[^\W\d_]', '', rest) != rest and re.sub(r'[\W\d_]', '', rest)
        if letters and letters.isupper() and (len(letters) > 1 or len(words) > 1 and not apart):
            note['capitals'] = True
            rest = rest.lower()
        words[0] = ini['letter'] + (' ' if apart else '') + rest
        first['text'] = ' '.join(words)
        if first.get('words'):
            w = first['words'][0]
            if apart:
                first['words'].insert(0, {'text': ini['letter'], 'bbox': list(ini['bbox']), 'conf': ini['confidence']})
                first['words'][1] = dict(w, text=rest)
            else:
                first['words'][0] = dict(w, text=words[0], bbox=[x1, w['bbox'][1], w['bbox'][2], w['bbox'][3]])
        for l in beside:
            l['bbox'] = [x1] + list(l['bbox'][1:])
        first['initial'] = note
    return lost
