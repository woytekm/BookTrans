"""Two long words cut from the scan, to compare fonts with (the Fonts settings): one in capitals and one in small letters; and the same
words in the fonts of the new edition (``in_fonts``).

Toolkit-free; ``samples`` does it all.  ``choose`` picks the words from a page chosen at random, ``cut`` makes the pictures.  Fraktur is not
set in capitals (such words in a Fraktur book are in another typeface, as in its imprint), and some books have none: ``set_capitals`` then
sets a word of the text from capital letters cut from the beginnings of other words.  Where that fails a word with a capital letter stands in.
"""
import json
import random
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

import wordstore
from typeset import load_font
from pageindex import line_words_ok

CAPITALS, SMALL, INITIAL, SET = 'capitals', 'small', 'initial', 'set'       # INITIAL and SET stand in for CAPITALS
LEAST = {CAPITALS: 7, SMALL: 9, INITIAL: 9}                      # letters
GERMAN = set('abcdefghijklmnopqrstuvwxyzäöüßſ')
SURE = 90                                                        # of the OCR: a word read well is printed well
BODY = ('paragraph', 'heading')                                  # rather than captions and notes, which can have a type of their own
ENOUGH = 5                                                       # pages with such words in the running text
PAGES = 10                                                       # that capital letters are taken from: a second or two
PRINTS = 3                                                       # of a letter, at least: one that was misread is outvoted
WORDS = 'OBERSCHLESIEN', 'mittelalterlich'                         # in the fonts, before the book has been read
LARGEST = 26                                                     # px: of the letters in the samples of the fonts
HIGH, WIDE = 44, 440                                             # px: of a picture, at most


def kind_of(text):
    if not text or not set(text.lower()) <= GERMAN:              # half a letter at a cut edge is read as a foreign one
        return None
    k = CAPITALS if text.isupper() else SMALL if text.islower() else INITIAL if text[1:].islower() else None
    return k if k and len(text) >= LEAST[k] else None


def words(index):
    """kind -> {page: [(in the running text, word, box)]}"""
    out = {CAPITALS: {}, SMALL: {}, INITIAL: {}}
    for n, page in index.page_by_no.items():
        for b in page.get('blocks', []):
            for ln in b.get('lines', []):
                if ln.get('turn') or not line_words_ok(ln):
                    continue
                for w in ln['words']:
                    text = w['text'].strip('.,;:!?()„“”"»«')
                    kind = kind_of(text)
                    if kind and w.get('conf', 0) >= SURE:
                        out[kind].setdefault(n, []).append((b.get('role') in BODY, text, w['bbox']))
    for pages in out.values():                                   # the running text only, where a book has enough of it
        body = {n: [w for w in ws if w[0]] for n, ws in pages.items() if any(w[0] for w in ws)}
        if len(body) >= ENOUGH:
            pages.clear()
            pages.update(body)
    return out


def choose(index, fraktur=False, other_than=(), rng=random):
    """[(kind, page, word, box)]: capitals (or what stands in for them), then small letters; from one page where there is such a page.
    ``other_than``: pages shown last, not taken again while there are others."""
    found = words(index)

    def pick(pages):
        return rng.choice(sorted(set(pages) - set(other_than)) or sorted(pages))
    first = INITIAL if fraktur or not found[CAPITALS] else CAPITALS
    both = set(found[first]) & set(found[SMALL])
    page = pick(both) if both else None
    out = []
    for kind in (first, SMALL):
        if found[kind]:
            n = page or pick(found[kind])
            _, text, box = max(found[kind][n], key=lambda w: len(w[1]))
            out.append((kind, n, text, box))
    return out


def full_page(index, page):
    """(picture of the page at its full size, where that is kept; its px per px of the boxes)"""
    p = index.page_by_no[page]
    path = index.image_path(page)
    if p.get('image_full') and index.base_dir and (index.base_dir / p['image_full']).exists():
        path = index.base_dir / p['image_full']
    with Image.open(path) as im:
        im = im.convert('RGB')
    return im, im.width / p['width']


def part_of(im, k, box, pad=3):
    x1, y1, x2, y2 = box
    return im.crop((max(0, round((x1 - pad) * k)), max(0, round((y1 - pad) * k)),
                    min(im.width, round((x2 + pad) * k)), min(im.height, round((y2 + pad) * k))))


def shown(im):
    k = min(HIGH / im.height, WIDE / im.width)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)


def cut(index, page, box):
    """The word as a picture."""
    return shown(part_of(*full_page(index, page), box))


# ---------------------------------------------------------------- a word in capitals that the book does not have
def first_letter(im, count):
    """The first letter of a word of ``count`` letters as (ink 0 to 1, its top above the baseline, the height of the word's small letters).
    None unless what follows is as many separate pieces of ink as letters: then none is torn or joined to the next."""
    import cv2
    grey = np.asarray(im.convert('L'))
    h, paper, black = grey.shape[0], np.percentile(grey, 85), np.percentile(grey, 3)
    limit = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0]
    for faint in (0.6, 0.45, 0.3, 0.15, 0):                      # with the thin strokes, as long as they do not join the letters
        ink = (grey <= limit + faint * max(0, paper - limit)).astype('uint8')
        _, marks, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        every = sorted((x, y, x + w, y + t, i) for i, (x, y, w, t, area) in enumerate(stats[1:], 1) if area > 0.002 * h * h)
        found = [c for c in every if c[3] - c[1] > 0.25 * h]
        if not found:
            continue
        a = found[0]                                             # some types print a letter in pieces: E and its inner stroke
        own = [a] + [c for c in every if c != a and min(a[2], c[2]) - max(a[0], c[0]) > 0.7 * (c[2] - c[0]) and c[3] > a[1] and c[1] < a[3]]
        rest = [c for c in found if c not in own]
        if len(rest) + 1 == count > 3:
            break
    else:
        return None
    x1, y1, x2, y2 = min(c[0] for c in own), min(c[1] for c in own), max(c[2] for c in own), max(c[3] for c in own)
    base, small = float(np.median([c[3] for c in rest])), float(np.median([c[3] - c[1] for c in rest]))
    if abs(y2 - base) < 0.2 * small:                             # it stands on the line
        base = y2
    if x1 == 0 or y1 == 0 or not 1.1 * small < base - y1 < 2.4 * small or x2 - x1 > 2.6 * small:
        return None
    near = cv2.dilate(np.isin(marks, [c[4] for c in own]).astype('uint8'), np.ones((3, 3), 'uint8'))[y1:y2, x1:x2]
    return np.clip((paper - grey[y1:y2, x1:x2]) / max(1.0, paper - black), 0, 1) * near, base - y1, small


def _shapes(prints):
    import cv2
    a = np.array([cv2.resize(g[0].astype('float32'), (24, 32), interpolation=cv2.INTER_AREA).ravel() for g in prints])
    return a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-6)


def typical(prints):
    """Of several prints of a letter the one most like the others."""
    a = _shapes(prints)
    off = sum(np.abs(v / np.median(v) - 1) for v in (np.array([g[0].shape[1] for g in prints], float), np.array([g[1] for g in prints], float),
                                                     np.array([g[0].mean() for g in prints])))
    return prints[int((np.median(a @ a.T, axis=1) - off).argmax())]


def alphabet(letters):
    """letter -> its typical print, of the letters with enough prints.  Left out are a letter whose prints are of two shapes, as where the OCR
    reads many U as A, and one that looks like another with more prints (N read as R).  I and J are one letter in Fraktur."""
    ready = {}
    for q in sorted((q for q in letters if len(letters[q]) >= PRINTS), key=lambda q: (-len(letters[q]), q)):
        g = typical(letters[q])
        one = _shapes([g])[0]
        like = _shapes(letters[q]) @ one
        if np.mean(like < 0.8 * np.median(like)) <= 0.25 and not any({q, o} != {'I', 'J'} and np.median(_shapes(letters[o]) @ one) >= np.median(_shapes(letters[o]) @ _shapes([ready[o]])[0]) - 0.03
                   for o in ready):
            ready[q] = g
    return ready


def doubted(index):
    """The words that the OCR correction had doubts about (*Untermarkt* read as *Antermarkt*): their letters can be other ones."""
    try:
        found = json.loads((index.base_dir / wordstore.NAME).read_text(encoding='utf-8'))['words']
        return {w for w, doubt in found.items() if doubt}
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return set()


def set_capitals(index, other_than=(), rng=random):
    """(page, word, picture): a long word of the text with many different letters, in capitals of the book, or None."""
    pages, unsure = {}, doubted(index)
    for n, page in index.page_by_no.items():
        ws = [(w['text'], w['bbox']) for b in page.get('blocks', []) if b.get('role') == 'paragraph'
              for ln in b.get('lines', []) if line_words_ok(ln) and not ln.get('turn') for w in ln['words'] if w.get('conf', 0) >= SURE]
        ws = [(t, box) for t, box in ws if len(t) > 3 and t.isalpha() and t[1:].islower() and t not in unsure]
        if len(ws) > 20:
            pages[n] = ws
    order = sorted(set(pages) - set(other_than)) or sorted(pages)
    rng.shuffle(order)
    letters, tints, words, ready = {}, {}, {}, {}
    for start in range(0, min(len(order), 3 * PAGES), PAGES):    # more pages where the first ones have too few capitals
        some = order[start:start + PAGES]
        with ThreadPoolExecutor(4) as pool:
            opened = list(pool.map(lambda n: full_page(index, n), some))
        for n, (im, k) in zip(some, opened):
            for text, box in pages[n]:
                if text[0].isupper():
                    part = part_of(im, k, box)
                    got = first_letter(part, len(text))
                    if got:
                        letters.setdefault(text[0], []).append(got)
                        tints.setdefault(n, part)
        if not letters:
            continue
        size = float(np.median([g[2] for gs in letters.values() for g in gs]))
        ready = alphabet({q: [g for g in gs if abs(g[2] / size - 1) < 0.15] for q, gs in letters.items()})       # the size of the running text
        for n in tints:
            for text, _ in pages[n]:
                up = text.upper()
                if 9 <= len(text) <= 15 and set(up) <= set(ready) - set('ÄÖÜ'):          # their dots are pieces of their own
                    words.setdefault(up, n)
        if len(words) >= 6:
            break
    words = {w: n for w, n in words.items() if set(w) <= set(ready)}         # more prints can show that a letter was misread
    if not words:
        return None
    word = rng.choice(sorted(words, key=lambda w: (-len(set(w)), w))[:6])
    glyphs, gap = [ready[q] for q in word], round(0.16 * size)
    up, down = max(g[1] for g in glyphs), max(g[0].shape[0] - g[1] for g in glyphs)
    pad = round(0.3 * size)
    ink = np.zeros((round(up + down) + 2 * pad + 1, sum(g[0].shape[1] + gap for g in glyphs) - gap + 2 * pad))
    x = pad
    for g, top, _ in glyphs:
        y = round(pad + up - top)
        ink[y:y + g.shape[0], x:x + g.shape[1]] = np.maximum(ink[y:y + g.shape[0], x:x + g.shape[1]], g)
        x += g.shape[1] + gap
    look = np.asarray(tints[words[word]]).reshape(-1, 3)
    bright = look.sum(axis=1)
    paper, black = np.median(look[bright >= np.percentile(bright, 60)], axis=0), np.median(look[bright <= np.percentile(bright, 4)], axis=0)
    return words[word], word, shown(Image.fromarray((paper + (black - paper) * ink[..., None]).round().astype('uint8')))


def samples(index, fraktur=False, other_than=(), rng=random):
    """[(kind, page, word, picture)]: capitals, then small letters."""
    found = choose(index, fraktur, other_than, rng)
    made = None if any(f[0] == CAPITALS for f in found) else set_capitals(index, other_than, rng)
    return ([(SET, *made)] if made else []) + [(kind, n, text, cut(index, n, box)) for kind, n, text, box in found if not made or kind == SMALL]


def in_fonts(words, specs, width, ink, paper):
    """[picture or None]: the words in each of the fonts (``typeset.load_font``), all at one size so that they can be compared: the largest at
    which every line is within ``width``.  None for a font that cannot be read."""
    text = '   '.join(words)

    def load(size):
        out = []
        for spec in specs:
            try:
                out.append(load_font(spec, size) if spec else None)
            except (OSError, ValueError):
                out.append(None)
        return out
    longest = max([f.getlength(text) for f in load(100) if f] or [1])
    size = max(8, min(LARGEST, int(100 * (width - 4) / longest)))
    out = []
    for f in load(size):
        im = None
        if f:
            im = Image.new('RGB', (min(width, round(f.getlength(text)) + 4), round(1.3 * size)), paper)
            ImageDraw.Draw(im).text((2, round(0.96 * size)), text, font=f, fill=ink, anchor='ls')
        out.append(im)
    return out
