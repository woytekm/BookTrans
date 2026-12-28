"""The raised numbers of footnotes, read from the page images.

OCR loses them: ``Idzikowski¹⁶`` comes out as ``Idzikowski"``.  In print they are clear, small signs that stand above the
line.  This module finds them by their place (``pieces``) and reads every sign with a small network of its own
(``note_digits.npz``, numpy only; how it was made: ``tools/note_digits``).  What the signs mean - which number belongs to
which note, what is a quotation mark after all - is decided over the whole book in ``note_match.py``.

``read_scan`` keeps the result beside the stages of a scan (``notes.json``), so the images are looked at once."""
import json
import os
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

VERSION = 1                    # another number: every page is looked at again
MIN_XH = 16                    # px of the image: smaller letters have no legible raised numbers
NONE = 10                      # the class "not a digit"


# ------------------------------------------------------------------ one sign
def features(crop, extra):
    """A grey crop (dark on light) of one sign -> vector: directions of its edges, its picture, its proportions, its place."""
    g = 255 - cv2.normalize(crop, None, 0, 255, cv2.NORM_MINMAX)
    h, w = g.shape
    z = 28 / h
    w2 = max(2, min(28, int(round(w * z))))
    r = cv2.resize(g, (w2, 28), interpolation=cv2.INTER_AREA if z < 1 else cv2.INTER_LINEAR)
    c = np.zeros((32, 32), np.uint8)
    x = (32 - w2) // 2
    c[2:30, x:x + w2] = r
    f = c.astype(np.float32)
    gx, gy = np.zeros_like(f), np.zeros_like(f)
    gx[:, 1:-1] = f[:, 2:] - f[:, :-2]
    gy[1:-1] = f[2:] - f[:-2]
    way = (np.mod(np.arctan2(gy, gx), 2 * np.pi) / (2 * np.pi) * 8).astype(int) % 8
    hist = np.zeros((8, 8, 8), np.float32)
    yy, xx = np.mgrid[0:32, 0:32]
    np.add.at(hist, (way, yy // 4, xx // 4), np.hypot(gx, gy))
    hist = np.stack([cv2.GaussianBlur(q, (3, 3), .7) for q in hist])
    hist = np.sqrt(hist / (hist.sum() + 1e-6)).ravel()
    small = cv2.GaussianBlur(cv2.resize(c, (16, 16), interpolation=cv2.INTER_AREA), (3, 3), 0).ravel() / 255.
    return np.concatenate([1.5 * hist, .12 * small, [w / h], extra]).astype(np.float32)


def place(h, up, w, over, near):
    """The place of a sign as numbers: height, space below it and width in x-heights, letters over or right behind it."""
    return np.array([2 * h, 1.5 * up, 2 * w, 2. * over, 2. * near], np.float32)


@lru_cache(maxsize=1)
def network():
    with np.load(Path(__file__).with_name('note_digits.npz')) as f:
        return {k: f[k].astype(np.float32) for k in f.files}


def classify(vectors, net=None):
    """-> for every vector the probabilities of 0 ... 9 and of "no digit"."""
    n = net or network()
    hidden = np.maximum(0, (np.asarray(vectors) - n['mean']) / n['spread'] @ n['w1'] + n['b1'])
    q = hidden @ n['w2'] + n['b2']
    q = np.exp(q - q.max(1, keepdims=True))
    return q / q.sum(1, keepdims=True)


# ------------------------------------------------------------------ a line of text
def pieces(image, box, glyph):
    """The raised signs of one text line.  ``box`` and ``glyph`` (height of its letters) in px of ``image`` (grey).
    -> (x-height, [sign], [all pieces as (x1, y1, x2, y2)], base line as a function of x), or None."""
    x1, y1, x2, y2 = box
    left, top = max(0, int(x1 - 2 * glyph)), max(0, int(y1 - .4 * glyph))
    c = image[top:int(y2 + .25 * glyph), left:int(x2 + 2 * glyph)]
    if c.size == 0 or c.shape[0] < 10:
        return None
    _, ink = cv2.threshold(cv2.GaussianBlur(c, (3, 3), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, label, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    all_ = [tuple(int(v) for v in s) + (i,) for i, s in enumerate(stats) if i and s[4] > .004 * glyph * glyph]
    letters = [s for s in all_ if .4 * glyph < s[3] < 1.4 * glyph and s[2] < 2.5 * glyph]
    if len(letters) < 3:
        return None
    feet, xs = np.array([s[1] + s[3] for s in letters]), np.array([s[0] for s in letters])
    ok = abs(feet - np.percentile(feet, 60)) < .2 * glyph
    if ok.sum() < 3:
        return None
    fit = np.polyfit(xs[ok], feet[ok], 1) if ok.sum() > 6 and np.ptp(xs[ok]) > 6 * glyph else (0, np.median(feet[ok]))
    xh = float(np.median([s[3] for s, o in zip(letters, ok) if o]))
    paper = int(np.percentile(c, 80))
    all_ = mended([s[:5] + ((s[5],),) for s in all_], xh, lambda x: np.polyval(fit, x))
    out = []
    for s in all_:
        x, y, w, h, _, i = s
        base = np.polyval(fit, x)
        up = (base - (y + h)) / xh
        if not (up > .2 and .4 < h / xh < 1.15 and .1 < w / xh < 1.0):
            continue
        others = [o for o in all_ if o is not s and o[4] > .02 * xh * xh and not is_bracket(o, xh)]
        over = any(o[0] < x + w - 1 and o[0] + o[2] > x + 1 for o in others)
        near = any(-1 <= o[0] - x - w < .12 * xh and o[1] + o[3] > base - .12 * xh and o[3] > .5 * xh for o in others)
        mask = np.isin(label[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3], i).astype(np.uint8)
        mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
        mask = mask[min(3, y):, min(3, x):][:h, :w]
        crop = np.where(mask > 0, c[y:y + h, x:x + w], paper).astype(np.uint8)
        out.append({'box': (left + x, top + y, left + x + w, top + y + h), 'crop': crop, 'over': bool(over), 'near': bool(near),
                    'place': place(h / xh, up, w / xh, over, near)})
    every = [(left + s[0], top + s[1], left + s[0] + s[2], top + s[1] + s[3]) for s in all_]
    return xh, sorted(out, key=lambda s: s['box'][0]), every, lambda x: top + np.polyval(fit, x - left)


def mended(signs, xh, base):
    """A thin stroke breaks in print (the foot of a 2, the neck of a 5): raised pieces that stand on top of each other are one
    sign.  ``signs``: (x, y, width, height, area, numbers of the pieces)."""
    out = []
    for s in sorted(signs, key=lambda s: s[1]):
        for k, o in enumerate(out):
            x1, y1, x2, y2 = min(s[0], o[0]), min(s[1], o[1]), max(s[0] + s[2], o[0] + o[2]), max(s[1] + s[3], o[1] + o[3])
            both = min(s[0] + s[2], o[0] + o[2]) - max(s[0], o[0])
            if both > .5 * min(s[2], o[2]) and s[1] - o[1] - o[3] < .2 * xh and y2 - y1 < .95 * xh and x2 - x1 < .8 * xh and y2 < base(x1) - .2 * xh:
                out[k] = (x1, y1, x2 - x1, y2 - y1, s[4] + o[4], o[5] + s[5])
                break
        else:
            out.append(s)
    return out


def is_bracket(s, xh):
    """A closing bracket: taller than the letters and thin.  ``s``: (x, y, width, height, ...)."""
    return s[3] > 1.15 * xh and s[2] < .6 * s[3]


def groups(signs, xh):
    """Signs that stand together (``1`` ``6``), as lists."""
    out = []
    for s in signs:
        b = s['box']
        last = out[-1][-1]['box'] if out else None
        if last and -.1 * xh < b[0] - last[2] < .55 * xh and abs(b[1] - last[1]) < .3 * xh and (
                abs((b[3] - b[1]) - (last[3] - last[1])) < .3 * xh or abs(b[1] - last[1]) < .12 * xh and b[3] - b[1] > .45 * xh and last[3] - last[1] > .45 * xh):
            out[-1].append(s)
        else:
            out.append([s])
    return out


def read_page(image, page):
    """All raised groups of a page (stage 3 JSON) with what stands around them: ``[{region, line, start, box, xh, probs, ...}]``.
    ``probs``: per sign the probabilities of the digits and of "none".  Boxes are px of the page (as in the JSON)."""
    if image is None or not page.get('height'):
        return []
    k = image.shape[0] / page['height']
    out, seen = [], []
    for r in page['regions']:
        if r.get('type') not in ('paragraph', 'footnote_or_footer') or r.get('turn'):
            continue
        for i, line in enumerate(r.get('lines') or []):
            glyph = (line.get('glyph_height') or 14) * k
            got = pieces(image, [v * k for v in line['bbox']], glyph)
            if not got or got[0] < MIN_XH or not got[1]:
                continue
            xh, signs, every, base = got
            for s, p in zip(signs, classify([features(s['crop'], s['place']) for s in signs])):
                s['p'] = p
            for g in groups(signs, xh):
                g = trimmed(g)
                x1, y1 = g[0]['box'][0], min(s['box'][1] for s in g)
                x2, y2 = g[-1]['box'][2], max(s['box'][3] for s in g)
                if any(abs(x1 - a) < 5 and abs(y1 - b) < 5 for a, b in seen):        # (the lines of two regions can overlap)
                    continue
                if any(s['over'] or s['near'] for s in g) and min(s['p'][:NONE].max() for s in g) < .9:
                    continue
                seen.append((x1, y1))
                beside = [e for e in every if e[2] <= x1 + 2 and not any(e == s['box'] for s in g)]
                # (letters left of it on its own printed line: the OCR can take two lines for one)
                before = [e for e in beside if e[3] - e[1] > .5 * xh and abs(e[3] - base(e[0])) < .4 * xh]
                close = [e for e in beside if x1 - e[2] < 1.1 * xh]
                after = sorted(e for e in every if e[0] >= x2 - 2)
                bracket = next((e for e in after if e[0] - x2 < .5 * xh and is_bracket((0, 0, e[2] - e[0], e[3] - e[1]), xh)), None)
                end = bracket[2] if bracket else x2
                stop = next((e for e in after if -2 <= e[0] - end < .9 * xh and .1 * xh < e[3] - e[1] < .6 * xh and e[2] - e[0] < .4 * xh
                             and e[1] > base(e[0]) - .5 * xh and abs(e[3] - base(e[0])) < .4 * xh), None)
                if stop and any(e != stop and -2 <= e[0] - stop[2] < .35 * xh and e[1] > base(e[0]) - .5 * xh for e in after):
                    stop = None                                     # two of them: the quotation mark that opens the next word
                out.append({'region': r.get('object_id'), 'line': i, 'box': [round(float(v) / k, 1) for v in (x1, y1, x2, y2)], 'xh': round(xh / k, 1),
                            'start': bool(x1 < line['bbox'][0] * k + .6 * xh or not before), 'bracket': bracket is not None,
                            'stop': '' if stop is None else ',' if stop[3] > base(stop[0]) + .13 * xh else '.',
                            'dot': any(e[3] - e[1] < .45 * xh and e[1] > base(e[0]) - .45 * xh and x1 - e[2] < .7 * xh for e in close),
                            'quote': any(.3 * xh < e[3] - e[1] < .75 * xh and e[3] < base(e[0]) - .8 * xh and e[1] > y1 - .5 * xh and x1 - e[2] < .6 * xh
                                         and e[2] - e[0] < .6 * xh for e in beside),
                            'probs': [[round(float(v), 4) for v in s['p']] for s in g]})
    return out


def trimmed(g):
    """A group without the quotation marks in front of the number (``“⁴``)."""
    g = list(g)
    while len(g) > 1 and g[0]['p'][NONE] > .6 and (g[1]['p'][NONE] > .6 or len(g) > 2 or g[0]['box'][3] - g[0]['box'][1] < .8 * (g[1]['box'][3] - g[1]['box'][1])):
        g.pop(0)
    return g


# ------------------------------------------------------------------ a scan, kept
def read_scan(stage3, use_cache=True):
    """The raised groups of all pages of a scan: ``{page number: [...]}``.  ``stage3``: its stage 3 JSON; the page images are
    those of stage 1 beside it.  A scan without them (an old project, a test) has none."""
    cv2.setNumThreads(1)
    stage3 = Path(stage3)
    kept = stage3.parent.parent / 'notes.json'
    st = stage3.stat()
    key = [VERSION, st.st_mtime_ns, st.st_size]
    if use_cache:
        try:
            d = json.loads(kept.read_text(encoding='utf-8'))
            if d['key'] == key:
                return {int(n): v for n, v in d['pages'].items()}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    out, images = {}, stage3.parent.parent / 's1'
    for page in json.loads(stage3.read_text(encoding='utf-8'))['pages']:
        name = page.get('page_image_full') or page.get('page_image')
        if not name or not (images / name).exists():
            return {}
        out[page['page']] = read_page(cv2.imread(str(images / name), cv2.IMREAD_GRAYSCALE), page)
    if use_cache:
        tmp = kept.with_name('notes.json.tmp')
        tmp.write_text(json.dumps({'key': key, 'pages': out}), encoding='utf-8')
        os.replace(tmp, kept)
    return out
