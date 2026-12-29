#!/usr/bin/env python3
"""Collects the letters of the Fraktur primer (src/booktrans/gui_primer.py) from printed pages.

    collect.py read OUT NAME PAGE...     read page pictures with Tesseract (model frak2021, which keeps the long and the round s apart)
    collect.py cut OUT NAME              cut the letters out of the pages read, choose the most typical one of each
    collect.py sheet OUT NAME...         write assets/fraktur_letters.png and .json from the letters of these books
    collect.py add NAME LETTER PAGE WORD X1 Y1 X2 Y2     put one letter into the finished sheet, cut from a word at this place of a page picture:
                                         for rare letters that ``cut`` did not find or left out (x); has to be done again after ``sheet``.  Letters
                                         printed as one: E|x|i|ſt|e|n|z

A word is used only when its separate ink shapes match its letters one to one.  Where a word has fewer shapes than letters, the widths say
which letters are printed as one: that is how the ligatures of a typeface are found.  All cells have the same height of the small letters and
the same baseline, so that words can be set from them.  Needs numpy, scipy, Pillow, for ``read`` also pytesseract."""
import collections
import itertools
import json
import os
import pickle
import string
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
XH, UP, DOWN = 40, 52, 38                   # px: height of the small letters, room above them and below the baseline
SMALL = set('aceimnoruvwx')                 # letters that show the height of the small letters
LIGATURES = ('ch', 'ck', 'ſt', 'tz', 'ſſ', 'ſi', 'ff', 'fi', 'fl', 'ft', 'll')
MARKS = '.,;:-⸗„“”"()»«!?'
LABELS = list(string.ascii_uppercase + 'ÄÖÜ' + string.ascii_lowercase + 'ſßäöü' + string.digits) + list(LIGATURES)
MISREAD = {('springer', 'c'), ('koeniger', 'c'), ('helmigk', 'x')}      # looked at: another letter, or a bad print
DRAWN = '/System/Library/Fonts/Supplemental/STIXTwoMath.otf'            # its Fraktur letters (SIL Open Font License), for comparison
SAMPLE = 70                                 # so many prints of a letter are compared


def read(out, name, pages, processes=4):
    os.environ['OMP_THREAD_LIMIT'] = '1'
    os.environ.setdefault('TESSDATA_PREFIX', str(ROOT / 'tessdata'))
    import pytesseract

    def one(page):
        im = Image.open(page).convert('L')
        k = min(1, 3300 / im.height)
        d = pytesseract.image_to_data(im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS), lang='frak2021', config='--psm 3',
                                      output_type=pytesseract.Output.DICT)
        words = [(t, float(c), [int(v / k) for v in (x, y, x + w, y + h)])
                 for t, c, x, y, w, h in zip(d['text'], d['conf'], d['left'], d['top'], d['width'], d['height']) if t.strip()]
        base = out / ('%s_%s' % (name, Path(page).stem))
        im.save(str(base) + '.png')
        Path(str(base) + '.json').write_text(json.dumps(words, ensure_ascii=False), encoding='utf-8')
    with ThreadPoolExecutor(processes) as pool:
        list(pool.map(one, pages))


def threshold(a):
    """Otsu's: the grey value that parts ink and paper best."""
    h = np.bincount(a.ravel(), minlength=256).astype(float)
    p, m = h.cumsum(), (h * np.arange(256)).cumsum()
    with np.errstate(all='ignore'):
        return int(np.nanargmax((m[-1] * p / p[-1] - m) ** 2 / (p * (p[-1] - p))))


class Word:
    def __init__(self, page, text, top, height, grey, labels, shapes):
        self.page, self.text, self.top, self.height = page, text, top, height
        self.grey, self.labels, self.shapes = grey, labels, shapes              # shapes: [x1, x2, y1, y2, {labels}]


def shapes_of(grey, height):
    """The separate pieces of ink from left to right; dots are joined with what is below them."""
    ink = grey <= min(threshold(grey) + 8, 170)
    labels, n = ndimage.label(ink, np.ones((3, 3)))
    area = ndimage.sum(ink, labels, range(1, n + 1)) if n else []
    found = sorted([s[1].start, s[1].stop, s[0].start, s[0].stop, {i + 1}] for i, s in enumerate(ndimage.find_objects(labels))
                   if area[i] >= max(6, height * height * 0.002))
    out = []
    for k in found:
        for o in out:
            over, narrow = min(o[1], k[1]) - max(o[0], k[0]), min(o[1] - o[0], k[1] - k[0])
            above = k[3] <= o[2] + 2 or o[3] <= k[2] + 2
            if over > 0.45 * narrow and (above or over > 0.85 * narrow):
                o[:] = [min(o[0], k[0]), max(o[1], k[1]), min(o[2], k[2]), max(o[3], k[3]), o[4] | k[4]]
                break
        else:
            out.append(k)
    return labels, sorted(out, key=lambda o: o[0] + o[1])


def words_of(out, name):
    for f in sorted(out.glob(name + '_*.json')):
        page = np.asarray(Image.open(f.with_suffix('.png')))
        for text, conf, (x1, y1, x2, y2) in json.loads(f.read_text(encoding='utf-8')):
            t = text.rstrip(MARKS)
            end, h = len(text) - len(t), y2 - y1
            grey = page[max(0, y1 - 4):y2 + 4, max(0, x1 - 4):x2 + 4]
            if conf < 88 or not t.isalnum() or h > 260 or grey.size < 400:
                continue
            labels, shapes = shapes_of(grey, h)
            if len(shapes) > end:
                yield Word(f.stem, t, max(0, y1 - 4), h, grey, labels, shapes[:-end] if end else shapes)


def small(word, letters):
    """(top, baseline) of the small letters of a word, or None."""
    k = [s for s, q in zip(word.shapes, letters) if q in SMALL]
    return (float(np.median([s[2] for s in k])), float(np.median([s[3] for s in k]))) if len(k) > 1 else None


def groupings(text, n):
    """All ways to read ``text`` as ``n`` shapes of one to three letters."""
    def rec(i, spare):
        if i == len(text):
            if not spare:
                yield []
            return
        for g in range(1, min(3, spare + 1, len(text) - i) + 1):
            for rest in rec(i + g, spare - g + 1):
                yield [text[i:i + g]] + rest
    return rec(0, len(text) - n)


def cell(word, shape, size):
    """One letter in black on white at the common size and baseline."""
    k = XH / (size[1] - size[0])
    x1, x2, y1, y2, own = shape
    grey = word.grey.astype(float)
    paper, black = np.percentile(grey, 85), np.percentile(grey, 3)
    grey = np.where(ndimage.binary_dilation(np.isin(word.labels, list(own)), iterations=2), grey, paper)
    grey = np.clip((grey - black) / (paper - black) * 255, 0, 255)
    top = int(max(0, y1 - 3))
    part = Image.fromarray(grey[top:y2 + 3, max(0, x1 - 3):x2 + 3].astype('uint8'))
    part = part.resize((max(1, round(part.width * k)), max(1, round(part.height * k))), Image.LANCZOS)
    out = Image.new('L', (part.width, UP + XH + DOWN), 255)
    out.paste(part, (0, round(UP + XH - (size[1] - top) * k)))
    return out


def typical(cells):
    """The number of the print that is most like the others."""
    wide = np.median([c.width for c in cells])
    a = np.array([255.0 - np.asarray(c.resize((32, 64))) for c in cells]).reshape(len(cells), -1)
    a /= np.linalg.norm(a, axis=1, keepdims=True) + 1
    return int((np.median(a @ a.T, axis=1) - 0.3 * np.abs(np.array([c.width for c in cells]) / wide - 1)).argmax())


def cut(out, name):
    words = list(words_of(out, name))
    plain = [w for w in words if len(w.shapes) == len(w.text)]
    lines = collections.defaultdict(list)                   # page -> [(top, baseline)] of its words, for words that do not show it
    for w in plain:
        s = small(w, w.text)
        if s and s[1] > s[0]:
            lines[w.page].append((w.top + s[0], w.top + s[1]))

    def size_of(w, letters):
        s = small(w, letters)
        if s:
            return s
        near = [(a, b) for a, b in lines[w.page] if abs(b - w.top - 0.75 * w.height) < 0.35 * w.height]
        return (float(np.median([a for a, _ in near])) - w.top, float(np.median([b for _, b in near])) - w.top) if near else None
    width = collections.defaultdict(list)
    for w in plain:
        s = size_of(w, w.text)
        if s and s[1] > s[0]:
            for shape, q in zip(w.shapes, w.text):
                width[q].append((shape[1] - shape[0]) / (s[1] - s[0]))
    width = {q: float(np.median(v)) for q, v in width.items()}
    prints, joined, apart = collections.defaultdict(list), collections.Counter(), collections.Counter()
    for w in words:
        n = len(w.shapes)
        if not 0 <= len(w.text) - n <= 4 or len(w.text) > 16 or any(q not in width for q in w.text):
            continue
        have, best = np.array([s[1] - s[0] for s in w.shapes], float), None
        for g in itertools.islice(groupings(w.text, n), 3000):
            want = np.array([sum(width[q] for q in part) for part in g])
            off = np.abs(want / want.sum() * have.sum() - have) / have.mean()
            if best is None or off.max() + off.mean() < best[0]:
                best = off.max() + off.mean(), off.max(), g
        if best is None or best[1] > 0.42:
            continue
        g, s = best[2], size_of(w, best[2])
        if not s or s[1] - s[0] < 14:
            continue
        for shape, part in zip(w.shapes, g):
            joined[part] += len(part) > 1
            prints[part].append((w, shape, s))
        for a, b, x, y in zip(g, g[1:], w.shapes, w.shapes[1:]):
            if a + b in LIGATURES:                          # two letters side by side: this typeface has no such ligature
                apart[a + b] += 1
                prints[a, b].append((w, [x[0], y[1], min(x[2], y[2]), max(x[3], y[3]), x[4] | y[4]], s))
    result = {}
    for label in LABELS:
        one = len(label) == 1 or joined[label] >= max(3, apart[label])
        p = prints.get(label if one else tuple(label)) or []
        if p and (name, label) not in MISREAD:
            cells = [cell(*x) for x in p[::max(1, len(p) // SAMPLE)][:SAMPLE]]
            result[label] = {'image': cells[typical(cells)], 'prints': len(p), 'one': one}
    (out / (name + '.pkl')).write_bytes(pickle.dumps(result))
    print(name, len(words), 'words;', ' '.join('%s %d%s' % (q, r['prints'], '' if r['one'] else ' apart') for q, r in result.items()))


def drawn():
    """The letters of a typeface of today: Mathematical Fraktur, in which some capitals have code points of their own."""
    odd = {'C': 'ℭ', 'H': 'ℌ', 'I': 'ℑ', 'R': 'ℜ', 'Z': 'ℨ'}
    font = ImageFont.truetype(DRAWN, 400)
    k = XH / -font.getbbox('\U0001d535', anchor='ls')[1]           # its x
    font = ImageFont.truetype(DRAWN, round(400 * k * 4))
    for q in string.ascii_letters:
        c = odd.get(q) or chr((0x1d504 if q.isupper() else 0x1d51e) + (ord(q.upper()) - 65))
        x1, _, x2, _ = font.getbbox(c, anchor='ls')
        im = Image.new('L', (x2 - x1 + 8, 4 * (UP + XH + DOWN)), 255)
        ImageDraw.Draw(im).text((4 - x1, 4 * (UP + XH)), c, font=font, fill=0, anchor='ls')
        yield q, {'image': im.resize((im.width // 4, UP + XH + DOWN), Image.LANCZOS), 'prints': 0, 'one': True}


def sheet(out, names):
    rows = [(n, pickle.loads((out / (n + '.pkl')).read_bytes())) for n in names] + [('drawn', dict(drawn()))]
    high = UP + XH + DOWN
    data = {'x_height': XH, 'baseline': UP + XH, 'height': high, 'types': {}}
    pic = Image.new('L', (max(sum(r['image'].width + 2 for r in cells.values()) for _, cells in rows), high * len(rows)), 255)
    for i, (name, cells) in enumerate(rows):
        x, places = 0, {}
        for label, r in cells.items():
            pic.paste(r['image'], (x, i * high))
            places[label] = [x, r['image'].width] + ([] if r['one'] else ['apart'])
            x += r['image'].width + 2
        data['types'][name] = {'row': i, 'letters': places}
    pic.quantize(16).save(ROOT / 'assets/fraktur_letters.png', optimize=True)
    (ROOT / 'assets/fraktur_letters.json').write_text(json.dumps(data, ensure_ascii=False, indent=0).replace('\n', ''), encoding='utf-8')
    print(pic.size, (ROOT / 'assets/fraktur_letters.png').stat().st_size, 'bytes')


def add(name, label, page, text, box):
    x1, y1, x2, y2 = box
    grey = np.asarray(Image.open(page).convert('L'))[max(0, y1):y2, max(0, x1):x2]
    labels, shapes = shapes_of(grey, y2 - y1)
    parts = text.split('|') if '|' in text else list(text)
    if len(shapes) != len(parts) or parts.count(label) != 1:
        sys.exit('%d shapes for the %d letters of %s' % (len(shapes), len(parts), text))
    w = Word(page, text, 0, y2 - y1, grey, labels, shapes)
    # the baseline and the height of the small letters come from the others: x itself goes below the line
    size = small(w, ['' if q == label else q for q in parts])
    if not size:
        sys.exit('%s has too few small letters to measure' % text)
    im = cell(w, shapes[parts.index(label)], size)
    f = ROOT / 'assets/fraktur_letters'
    data, old = json.loads(f.with_suffix('.json').read_text(encoding='utf-8')), Image.open(f.with_suffix('.png')).convert('L')
    t = data['types'][name]
    if label in t['letters']:
        sys.exit('%s has this letter' % name)
    x = max(a + b for a, b, *_ in t['letters'].values()) + 2
    pic = Image.new('L', (max(old.width, x + im.width), old.height), 255)
    pic.paste(old, (0, 0))
    pic.paste(im, (x, t['row'] * data['height']))
    t['letters'][label] = [x, im.width]
    pic.quantize(16).save(f.with_suffix('.png'), optimize=True)
    f.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False, indent=0).replace('\n', ''), encoding='utf-8')
    print(name, label, im.size, pic.size)


if __name__ == '__main__':
    what, folder, *rest = sys.argv[1:]
    if what == 'add':
        add(folder, rest[0], rest[1], rest[2], [int(v) for v in rest[3:7]])
        sys.exit()
    folder = Path(folder)
    if what == 'read':
        folder.mkdir(parents=True, exist_ok=True)
        read(folder, rest[0], rest[1:])
    elif what == 'cut':
        cut(folder, rest[0])
    else:
        sheet(folder, rest)
