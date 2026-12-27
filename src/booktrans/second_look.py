"""A picture without a caption: the program looks again at its foot (stage 2).

A caption can be missed in three ways: the box of a drawing reaches over it, so it stays part of the picture; no reading made
anything of it (small capitals set right against a photograph); or it was read together with the paragraph under it.  In a
book most pictures have a caption, so one without is worth a second reading: the strip at its foot, just below its edge and
just inside, is read alone.  Only a line that *begins* like a caption counts (``captions.begins``: ``Abb. 12``,
``52 LEOBSCHÜTZ``), with the short lines under it, on a page without running text also when it runs up or
down the page (``vertical.py``); everything else in the strip is the picture or the text below.

What is found is treated like a text area marked by hand as a caption (``areas.py``): read alone, never running text, a hole in the
picture where it lies on one.  Coordinates are working-scale page pixels.
"""
import re

import areas
import captions
import vertical

BELOW = 60                # px below the picture that are read
INSIDE = 90               # px of its foot, at most INSIDE_PART of its height
INSIDE_PART = .3
ASIDE = 60                # px to the right: a caption can be longer than its picture is wide
MIN_PICTURE = 100         # px: a smaller one is an ornament
MIN_LETTERS = 8
SURE = 55                 # mean confidence of the line with the number
SURE_MORE = 40            # ... and of the lines under it
MAX_LINES = 8
PAD = 3
ROOM = 2.4                # x the height of its letters: a caption with more room to a line has lines that were not read (a page that leans)


def _covered(a, b):
    """The part of box ``a`` that lies in ``b``."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h) / max(1, (a[2] - a[0]) * (a[3] - a[1]))


def _box(lines):
    return [min(l['bbox'][0] for l in lines), min(l['bbox'][1] for l in lines),
            max(l['bbox'][2] for l in lines), max(l['bbox'][3] for l in lines)]


def without_caption(pictures, caps, near):
    """The pictures no caption line touches within ``near`` px (``stage2.is_near``)."""
    from stage2 import is_near
    return [p for p in pictures if min(p[2] - p[0], p[3] - p[1]) >= MIN_PICTURE and not any(is_near(c, p, near) for c in caps)]


def caption_in(lines, picture, body, others):
    """The lines of ``lines`` (one reading of a strip) that are the caption of ``picture``, or [].  ``body``: the size of the running
    text of the page, None without any; ``others``: boxes of captions that are known already."""
    def small(l):
        return not body or l['glyph_height'] <= body * (1.15 if l.get('uppercase_ratio', 0) > .6 else .88)
    for ln in sorted(lines, key=lambda l: l['bbox'][1]):
        letters = len(re.findall(r'[^\W\d_]', ln['text']))
        if not captions.begins(ln['text']) or letters < MIN_LETTERS or ln['confidence'] < SURE or not small(ln):
            continue
        if any(_covered(ln['bbox'], o) > .3 for o in others) or not captions.under_picture(ln['bbox'], picture, BELOW, INSIDE):
            continue
        run = [ln]
        for l in sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0])):
            last = run[-1]
            high = max(ln['glyph_height'], 6)
            gap = l['bbox'][1] - last['bbox'][3]
            wide = min(l['bbox'][2] - l['bbox'][0], _box(run)[2] - _box(run)[0])
            over = min(l['bbox'][2], _box(run)[2]) - max(l['bbox'][0], _box(run)[0])
            if l in run or l['bbox'][1] <= last['bbox'][1] or not -.3 * high <= gap <= 1.2 * high or over < .5 * wide:
                continue
            if captions.begins(l['text']) and not re.match(r'\s*[A-Z][a-z]', l['text']) or not .65 <= l['glyph_height'] / high <= 1.5 or not small(l):
                continue
            if l['confidence'] < SURE_MORE or not re.search(r'[^\W\d_]{2}|\d\s?:\s?\d', l['text']) or len(run) == MAX_LINES:
                continue                          # the page number, specks
            run.append(l)
        return run
    return []


def _look(page, pic, lines, size, known, read):
    """Captions at the foot of the picture ``pic`` of a level page: lists of lines.  ``lines``: what was read already, as something
    else (a line of capitals taken for a heading or for the start of the paragraph below)."""
    H, W = page.shape[:2]
    x1, y1, x2, y2 = pic
    left, right, foot = max(0, x1 - 10), min(W, x2 + ASIDE), min(H, y2 + BELOW)
    inside = max(0, int(y2 - min(INSIDE, INSIDE_PART * (y2 - y1))))
    for got in (lambda: lines, lambda: read([left, int(y2 - 3), right, foot], 6), lambda: read([left, inside, right, foot], 11),
                lambda: read([left, inside, right, foot], 6)):
        found, lines_now = [], got()
        while one := caption_in(lines_now, pic, size, known + [_box(g) for g in found]):
            found.append(one)                     # (plans side by side can be one picture for the program)
        if found:
            return [_whole(one, left, right, foot, W, H, pic, size, known, read) for one in found]
    return []


def _whole(got, left, right, foot, W, H, pic, size, known, read):
    """A caption that goes on beyond the strip it was found in (under several pictures, in many lines), read again at its full width."""
    a, b, c, d = _box(got)
    high = max(got[0]['glyph_height'], 6)
    if c < min(right, W - 5) - 2 * high and d < foot - 2 * high:
        return got
    again = caption_in(read([max(0, int(a - high)), int(b - .5 * high), W, int(min(H, b + 2 * MAX_LINES * high))], 6), pic, size, known)
    length = lambda ls: sum(len(l['text']) for l in ls)
    return again if length(again) > length(got) else got


def find(page, pictures, lines, body, lang, scale=2.0, hires=None, f=1.0, others=(), read=None):
    """Captions of the ``pictures`` (boxes) that have none among ``lines`` (classified by stage 2): ``[(box, lines, turn)]``.  ``body``:
    the size of the text of the page; ``others``: boxes of text read apart (areas marked by hand, turned text).  ``read(page,
    full-size page, box, psm)`` -> lines (for tests)."""
    from stage2 import ocr_lines
    H, W = page.shape[:2]
    read = read or (lambda img, big, box, psm: ocr_lines(img, box, lang, context=0, scale=scale, hires=big, f=f, psm=psm))
    text = [l for l in lines if l['type'] in ('body_line', 'footnote_or_footer') and l['word_count'] >= 4]
    size = body if len(text) >= 3 else None
    known = [l['bbox'] for l in lines if l['type'] == 'caption_line'] + list(others)
    out = []
    for pic in without_caption(pictures, known, max(26, body * 2.2)):
        found, turn = _look(page, pic, [l for l in lines if l['type'] != 'caption_line'], size, known, lambda b, psm: read(page, hires, b, psm)), ''
        if not found and size is None and not known:      # a page of pictures printed sideways
            for turn in vertical.TURNS:
                side, big = vertical.turned_image(page, turn), vertical.turned_image(hires, turn) if hires is not None else None
                found = _look(side, vertical.to_turned(pic, (W, H), turn), [], None, [], lambda b, psm: read(side, big, b, psm))
                if found:
                    found = [vertical.lines_to_page(g, (W, H), turn) for g in found]
                    break
        for got in found:
            a, b, c, d = _box(got)
            box = [int(v) for v in (max(0, a - PAD), max(0, b - PAD), min(W, c + PAD), min(H, d + PAD))]
            alone = areas.read(page, box, lang, scale, hires, f, turn or 'across')
            good = alone and captions.begins(alone[0]['text']) and areas.score(alone) >= .9 * areas.score(got)
            best = alone if good else [dict(l) for l in got]
            if not _complete(best, turn):         # rather none, which is reported, than one with words missing
                continue
            out.append((box, best, turn))
            known.append(box)
    return out


def _complete(lines, turn):
    b = _box(lines)
    tall = b[2] - b[0] if turn else b[3] - b[1]
    return len(lines) == 1 or tall <= ROOM * len(lines) * max(6, sorted(l['glyph_height'] for l in lines)[len(lines) // 2])
