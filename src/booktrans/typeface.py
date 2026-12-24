#!/usr/bin/env python3
"""Is the book printed in Fraktur or in Antiqua?  Decides the OCR data and the default font of the rebuilt pages.

    python typeface.py fetch                # download the Fraktur data of Tesseract into ../../tessdata/ (13 MB, once)
    python typeface.py detect scans/        # what the pipeline would decide for these scans

``booktrans.py --lang auto`` asks once per book: from a few scans spread over the book the two densest text areas are read
with both models (``deu``: Antiqua, ``deu_latf``: Fraktur), and the model that reads clearly more words with confidence wins.
On the wrong typeface a model still returns text, but it is unsure of it.  Scans without text (plates, blank pages) have
no vote.  The answer is kept in ``stages/typeface.json`` of the book, so that ``--resume`` never mixes the two.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import log   # noqa: E402

ANTIQUA, FRAKTUR = 'antiqua', 'fraktur'
TYPEFACES = (ANTIQUA, FRAKTUR)
LANGS = {ANTIQUA: 'deu', FRAKTUR: 'deu_latf'}
AUTO = 'auto'
FILE = 'typeface.json'
DATA_DIR = HERE.parent.parent / 'tessdata'          # git-ignored; used when the installed Tesseract lacks a language
SOURCE = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/deu_latf.traineddata'
SHA256 = '429b8c33d37e1a4823a2bb082a644ff13e252f735b7945e08a518d22ddcc459e'
FETCH_HINT = 'cd src/booktrans && python typeface.py fetch'

PATCH = (560, 230)       # a text area, in px of the working page (about ten lines)
PATCHES = 2              # areas read per scan
BATCH, MAX_SCANS = 3, 9  # scans are read in batches until there is enough text
MIN_GLYPHS = 60          # an area with fewer letters is not read
GOOD_CONF = 80           # a word read with at least this confidence counts
ENOUGH = 800             # well-read letters that settle the question
MIN_EVIDENCE = 100       # with fewer the typeface stays unknown
RATIO = 1.2              # Fraktur: its model reads at least this many times the letters (measured: at least 1.4; Antiqua at most 1.0)
UNSURE_CONF = 74         # mean confidence of the Antiqua model alone (measured per book: Antiqua 77-90, Fraktur 52-70)


class TypefaceError(Exception):
    """The scans cannot be read as asked (data of a language missing); the message is shown as is."""


# ------------------------------------------------------------------ languages
def is_fraktur(lang):
    """Does this Tesseract language (or one of ``a+b``) stand for Fraktur?"""
    return any(p.endswith('_latf') or p.endswith('_frak') or p.lower() == 'fraktur' for p in str(lang or '').split('+'))


def of_lang(lang):
    return FRAKTUR if is_fraktur(lang) else ANTIQUA


def clean(text, lang):
    """OCR text of a Fraktur model in today's letters: the long s becomes ``s`` (dictionary, translation and search know
    only that), and ``<``, which the model writes for the ligature ch, becomes ``ch``.  Other languages: unchanged."""
    if not is_fraktur(lang) or not text:
        return text
    return text.replace('ſ', 's').replace('c<', 'ch').replace('<', 'ch')


# ------------------------------------------------------------------ Tesseract's data
def installed():
    """(data folder or None, languages) of the Tesseract that would run now."""
    import pytesseract
    from envcheck import parse_langs
    try:
        r = subprocess.run([pytesseract.pytesseract.tesseract_cmd, '--list-langs'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TypefaceError('Tesseract does not run: %s' % e)
    return parse_langs(r.stdout) if r.returncode == 0 else (None, [])


def local_langs():
    """Languages whose data lie in the program's own folder (links to installed ones do not count)."""
    return sorted(p.name[:-len('.traineddata')] for p in DATA_DIR.glob('*.traineddata') if p.is_file() and not p.is_symlink())


def missing(lang):
    """The languages of ``lang`` that neither Tesseract nor the program's folder has."""
    have = set(installed()[1]) | set(local_langs())
    return [p for p in lang.split('+') if p not in have]


def use(lang):
    """Make ``lang`` readable for Tesseract in this process and its children.  Nothing changes when the installed
    Tesseract has it.  Else the program's folder is used, with links to the installed languages, because Tesseract
    takes all its languages from one folder.  Raises TypefaceError when the data are nowhere."""
    folder, have = installed()
    need = [p for p in lang.split('+') if p not in have]
    if not need:
        return
    lost = [p for p in need if p not in local_langs()]
    if lost:
        raise TypefaceError('Tesseract has no data for %s.%s' % (', '.join(lost), (
            ' Download them once: %s' % FETCH_HINT) if LANGS[FRAKTUR] in lost else ''))
    for name in have if folder else []:
        src, dst = Path(folder) / (name + '.traineddata'), DATA_DIR / (name + '.traineddata')
        if dst.is_symlink() and not dst.exists():
            dst.unlink()                                # the installation it pointed to is gone
        if src.is_file() and not dst.exists():
            try:
                dst.symlink_to(src)
            except FileExistsError:                     # another run was faster
                pass
    os.environ['TESSDATA_PREFIX'] = str(DATA_DIR)


def fetch(url=SOURCE, sha256=SHA256):
    """Download the Fraktur data; a file that is not the expected one is refused."""
    dst = DATA_DIR / (LANGS[FRAKTUR] + '.traineddata')
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log.info('fetch', url)
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise TypefaceError('the downloaded file is not the expected one (checksum differs); nothing was stored')
    tmp = dst.with_name(dst.name + '.tmp')
    tmp.write_bytes(data)
    os.replace(str(tmp), str(dst))
    log.info('fetch', 'done: %s (%.1f MB)' % (dst, len(data) / 1048576.0))
    return dst


# ------------------------------------------------------------------ detection
def text_areas(gray, count=PATCHES):
    """The densest text areas of a working page: ``[(x, y)]`` of their upper left corners."""
    import cv2
    import numpy as np
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    n, _, st, mid = cv2.connectedComponentsWithStats(bw, 8)
    letter = (st[:, 3] >= 6) & (st[:, 3] <= 26) & (st[:, 2] <= 40) & (st[:, 4] >= 6)
    letter[0] = False                                   # the background
    dots = np.zeros(gray.shape, np.float32)
    dots[mid[letter, 1].astype(int), mid[letter, 0].astype(int)] = 1
    w, h = PATCH
    density = cv2.boxFilter(dots, -1, (w, h), normalize=False, borderType=cv2.BORDER_CONSTANT)
    out = []
    while len(out) < count:
        y, x = np.unravel_index(np.argmax(density), density.shape)
        if density[y, x] < MIN_GLYPHS:
            break
        out.append((max(0, int(x) - w // 2), max(0, int(y) - h // 2)))
        density[max(0, y - h):y + h, max(0, x - w):x + w] = 0
    return out


def read_scan(tiff, langs):
    """``{lang: [letters, letters read well, letters x confidence]}`` of the scan's text areas."""
    import cv2
    import pytesseract
    from scale import estimate_scale
    from stage1 import load_rgb, scan_dpi
    full = load_rgb(tiff)
    f, _ = estimate_scale(full, None, dpi=scan_dpi(tiff))
    f = max(1.0, f)
    gray = cv2.cvtColor(full, cv2.COLOR_RGB2GRAY)
    page = cv2.resize(gray, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA) if f > 1 else gray
    out = {lang: [0, 0, 0.0] for lang in langs}
    for x, y in text_areas(page):
        a = gray[int(y * f):int((y + PATCH[1]) * f), int(x * f):int((x + PATCH[0]) * f)]
        a = cv2.resize(a, None, fx=2 / f, fy=2 / f, interpolation=cv2.INTER_AREA if f > 2 else cv2.INTER_CUBIC)
        for lang, r in out.items():
            d = pytesseract.image_to_data(a, lang=lang, config='--psm 6', output_type=pytesseract.Output.DICT)
            for t, c in zip(d['text'], d['conf']):
                k = sum(ch.isalpha() for ch in str(t))
                if k >= 4:
                    r[0] += k
                    r[1] += k if float(c) >= GOOD_CONF else 0
                    r[2] += k * max(0.0, float(c))
    return out


def pick(n, most=MAX_SCANS):
    """Which of ``n`` scans to read, in this order: spread over the book, the middle first (covers and plates are at the ends)."""
    out = []
    for f in (0.5, 0.3, 0.7, 0.2, 0.4, 0.6, 0.8, 0.1, 0.9) if n > most else [i / n for i in range(n)]:
        k = min(n - 1, int(f * n + 1e-9))
        if k not in out:
            out.append(k)
    return out[:most]


def judge(total):
    """Totals per language -> 'fraktur', 'antiqua', None (too little text), or 'missing' (looks like Fraktur, but the
    Fraktur model is not there to confirm it)."""
    a, b = total[LANGS[ANTIQUA]], total.get(LANGS[FRAKTUR])
    if b is None:
        if a[0] < MIN_EVIDENCE:
            return None
        return ANTIQUA if a[2] / a[0] >= UNSURE_CONF else 'missing'
    if max(a[1], b[1]) < MIN_EVIDENCE:
        return None
    return FRAKTUR if b[1] > RATIO * a[1] else ANTIQUA


def detect(tiffs, read=read_scan):
    """The typeface of a book -> ``{'typeface', 'lang', 'found', 'scans', 'read'}``.  Raises TypefaceError when it looks
    like Fraktur and the Fraktur data are missing."""
    langs = [LANGS[ANTIQUA]] + ([] if missing(LANGS[FRAKTUR]) else [LANGS[FRAKTUR]])
    use('+'.join(langs))
    total, used = {lang: [0, 0, 0.0] for lang in langs}, []
    order = [tiffs[i] for i in pick(len(tiffs))]
    log.info('type', 'Fraktur or Antiqua? Reading samples of up to %d scans' % len(order))
    before = os.environ.get('OMP_THREAD_LIMIT')
    os.environ['OMP_THREAD_LIMIT'] = '1'                # several Tesseracts run side by side
    try:
        with ThreadPoolExecutor(BATCH) as ex:
            for i in range(0, len(order), BATCH):
                for t, r in zip(order[i:i + BATCH], ex.map(lambda p: read(p, langs), order[i:i + BATCH])):
                    used.append(Path(t).name)
                    for lang in langs:
                        total[lang] = [x + y for x, y in zip(total[lang], r[lang])]
                if max(v[1] for v in total.values()) >= ENOUGH:
                    break
    finally:
        if before is None:
            os.environ.pop('OMP_THREAD_LIMIT', None)
        else:
            os.environ['OMP_THREAD_LIMIT'] = before
    found = judge(total)
    info = {k: {'letters': v[0], 'well_read': v[1], 'confidence': round(v[2] / v[0], 1) if v[0] else 0} for k, v in total.items()}
    log.info('type', '%s; %s' % (', '.join(used), '; '.join('%s reads %d of %d letters well' % (k, v['well_read'], v['letters'])
                                                            for k, v in info.items())))
    if found == 'missing':
        raise TypefaceError('The book looks like Fraktur, and the Fraktur data of Tesseract are not installed. Download them once: '
                            '%s   (or choose the OCR language deu to read it as Antiqua)' % FETCH_HINT)
    face = found or ANTIQUA
    log.info('type', {FRAKTUR: 'the book is set in Fraktur', ANTIQUA: 'the book is set in Antiqua'}[face] if found
             else 'too little text to tell: taken for Antiqua')
    return {'typeface': face, 'lang': LANGS[face], 'found': bool(found), 'scans': used, 'read': info}


# ------------------------------------------------------------------ the book's answer
def load(book):
    """``stages/typeface.json`` of a result folder, or {}."""
    try:
        d = json.loads((Path(book) / 'stages' / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and d.get('typeface') in TYPEFACES and d.get('lang') else {}


def decide(lang, tiffs, book, keep=False):
    """The answer for a run with ``--lang lang``: a named language decides itself; ``auto`` is detected, or with
    ``keep`` (``--resume``) taken from the earlier run.  Nothing is written here."""
    if lang != AUTO:
        use(lang)
        return {'typeface': of_lang(lang), 'lang': lang, 'found': False, 'chosen': True}
    old = load(book) if keep else {}
    if old and not old.get('chosen'):                   # a language set by hand is no finding
        log.info('type', 'typeface of the earlier run: %s (%s)' % (old['typeface'], old['lang']))
        use(old['lang'])
        return old
    d = detect(tiffs)
    use(d['lang'])
    return d


def store(answer, book):
    p = Path(book) / 'stages' / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('fetch', help='download the Fraktur data of Tesseract')
    p = sub.add_parser('detect', help='Fraktur or Antiqua?')
    p.add_argument('inputs', nargs='+', type=Path, help='TIFF files and/or folders')
    a = ap.parse_args()
    try:
        if a.cmd == 'fetch':
            fetch()
        else:
            from booktrans import expand_inputs
            print(json.dumps(detect(expand_inputs(a.inputs)[0]), ensure_ascii=False, indent=1))
    except (TypefaceError, OSError) as e:
        raise SystemExit(str(e))


if __name__ == '__main__':
    main()
