#!/usr/bin/env python3
"""Run every analysis stage on one TIFF and write a self-contained result folder.

    python versio.py 0001.tif [-o output_root] [--lang auto] [--ocr-scale 2.0]

creates ``<output_root>/<tiff name>/``:

    document.json   nested document model (pages -> blocks -> lines, layout,
                    typography, figure links) + translation units
    pages/          deskewed page images (all coordinates refer to these)
    figures/        every detected illustration cropped to its own PNG
    debug/          diagnostic overlays
    stages/         raw JSON of stages 1-4 (s1..s4), for debugging
    document.corrected.json   copy of document.json with OCR-corrected unit texts (stage 5, ocrfix.py;
                    skipped when symspellpy or the dictionaries are missing, or with --no-ocrfix)
    ocr_corrections.json      every automatic OCR correction (before, after, rule, cost)
    ocr_review.json           words flagged for a human; ``ocrreview.py`` asks an LLM about them

Several TIFFs (or a folder of them) are processed as one book: ``python versio.py scans/ -o out``
writes ``<out>/<folder name>/`` with the same layout but one ``document.json`` for all spreads (pages
numbered consecutively, paragraphs joined across spread boundaries, one list of translation units),
and the per-spread stage files in ``stages/<tiff name>/``. ``--resume`` skips spreads whose stages 1-3
are already there (also for a single TIFF); ``--redo 0010,0012-0014`` throws away the stages of the listed spreads
and runs them again, keeping the others (after a detection fix, or new parameters for a few scans);
``--separate`` keeps one folder per TIFF instead.

The input may be an open-book spread (default, split at the gutter), a single
whole page (``--layout page``) or a crop of a page (``--layout crop``).
"""
import argparse
import os
import shutil
import subprocess
import sys
import json
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import block_joins                     # noqa: E402
import docmodel                        # noqa: E402
from docmodel import build_document   # noqa: E402
import evenscale                       # noqa: E402
from illustrations import edge_margins # noqa: E402
import log                             # noqa: E402
import nonstandard                     # noqa: E402
import scan_settings                   # noqa: E402
import spreads                         # noqa: E402
import typeface                        # noqa: E402


def run(cmd):
    # stderr is inherited, so the stages' progress lines appear live; stdout (a JSON
    # summary) is only shown when a stage fails.
    r = subprocess.run([sys.executable] + [str(c) for c in cmd], stdout=subprocess.PIPE, text=True)
    if r.returncode:
        sys.stderr.write(r.stdout[-2000:])
        raise SystemExit('stage failed (exit %d): %s' % (r.returncode, Path(str(cmd[0])).name))


def ocr_correct(out, suggest=False, aggressive=False, edits=None, decisions=None):
    """Stage 5: offline OCR correction of the units (ocrfix.py) -> document.corrected.json, ocr_corrections.json,
    ocr_review.json next to document.json.  Skipped (with the reason) when its requirements are missing."""
    import importlib.util
    if importlib.util.find_spec('symspellpy') is None:
        log.info('wrap', 'OCR correction skipped: pip install spylls symspellpy')
        return False
    if not (HERE.parent.parent / 'dictionaries' / 'de-100k.txt').exists():
        log.info('wrap', 'OCR correction skipped: dictionaries missing, run "python ocrfix.py fetch" once')
        return False
    log.info('wrap', '=== stage 5: OCR correction (ocrfix.py) ===')
    run([HERE / 'ocrfix.py', 'run', out / 'document.json'] + ([] if suggest else ['--no-suggest'])
        + (['--aggressive'] if aggressive else []) + (['--edits', edits] if edits else []) + (['--decisions', decisions] if decisions else []))
    return True


def type_of_book(lang, tiffs, out, keep):
    """``typeface.decide``, with a readable end when the OCR data are missing (nothing has been deleted yet)."""
    try:
        face = typeface.decide(lang, tiffs, out, keep)
        typeface.hint(face)
        return face
    except typeface.TypefaceError as e:
        raise SystemExit(str(e))


def write_document(doc, face, out, joins=None):
    """``document.json`` with the typeface of the original (``stages/typeface.json`` keeps it for ``--resume``) and with the text
    blocks joined by hand (``joins``: the file of ``block_joins.py``)."""
    doc['typeface'], doc['ocr_lang'] = face['typeface'], face['lang']
    typeface.store(face, out)
    block_joins.write_document(doc, out / 'document.json', joins)


def step(n, title):
    log.info('wrap', '=== stage %d/4: %s ===' % (n, title))


def readable(tiffs, scans):
    """The scans the typeface can be found from: not those kept as a picture."""
    return [t for t in tiffs if (scans.get(t.stem) or {}).get('picture') != 'all'] or tiffs


def read_scan(tiff, st, own, layout, lang, ocr_scale, scale, edge_margin, types=None):
    """Stages 1 to 3 of one scan, into the folder ``st``.  ``types``: what the pages beside it say its pages are (by page side)."""
    s1, s2, s3 = st / 's1', st / 's2', st / 's3'
    use = dict(own or {}, page_type=dict(types, **((own or {}).get('page_type') or {}))) if types else own
    step(1, 'page split, deskew, illustrations, text regions')
    run([HERE / 'stage1.py', tiff, '-o', s1, '--lang', lang, '--scale', scale, '--edge-margin', str(edge_margin)]
        + scan_settings.stage1_args(use, layout))
    step(2, 'OCR lines, captions, paragraphs')
    run([HERE / 'stage2.py', tiff, '--stage1-json', s1 / 'page_structure.json', '-o', s2,
         '--lang', lang, '--ocr-scale', ocr_scale])
    step(3, 'classification and illustration association')
    run([HERE / 'stage3.py', s2 / 'page_structure_stage2.json', '--stage1-json', s1 / 'page_structure.json', '-o', s3])
    spreads.stamp_reading(st, scan_settings.reading(own, layout))


NEIGHBOURS = 'neighbours.json'      # in a scan's folder of stages: its pages looked at again because of the page beside them


def look_at_neighbours(book, scans, out, lang, again, fresh):
    """Pages with a layout of their own come in blocks (``nonstandard.py``).  A page beside one, too short to be known by
    itself (the end of a table of contents), is looked at again and, when it is one too, its scan is read again as such
    (``again(tiff, types)``).  Each page is asked once; what a human set is left alone, and so are scans not in ``fresh`` (stems): finished
    before this run, they are kept."""
    pages = []                                       # [(scan, side, stage 1's record)] as they follow each other
    def load():
        files = [(t, out / 'stages' / t.stem / 's1' / 'page_structure.json') for t in book]
        pages[:] = [(t, 'P' if p['side'] == 'C' else p['side'], p) for t, f in files if f.exists()
                    for p in json.loads(f.read_text(encoding='utf-8'))['pages']]
    load()
    todo = True
    while todo:
        todo = False
        for k, (tiff, side, p) in enumerate(pages):
            near = [q for _, _, q in pages[max(0, k - 1):k] + pages[k + 1:k + 2]]
            own = scans.get(tiff.stem) or {}
            here = lambda a: side not in 'LR' or ('L' if a['box'][0] + a['box'][2] < 1 else 'R') == side
            drawn = any(a['kind'] == 'text' and here(a) for a in own.get('areas') or [])       # by hand: each would be one entry
            if tiff.stem not in fresh or p.get('page_type') or side in (own.get('page_type') or {}) or drawn \
                    or not any(q.get('page_type') == 'contents' for q in near):
                continue
            s1 = out / 'stages' / tiff.stem / 's1'
            note = s1.parent / NEIGHBOURS
            asked = json.loads(note.read_text(encoding='utf-8')) if note.exists() else {}
            if side in asked:
                continue
            picture = lambda name: np.asarray(Image.open(s1 / name).convert('RGB'))
            asked[side] = nonstandard.like_neighbour(picture(p['page_image']), p['side'], p.get('ignore_margins') or edge_margins(p['side']), lang,
                                                     (lambda: picture(p['page_image_full'])) if p.get('page_image_full') else None, p.get('scale') or 1.0,
                                                     [r['bbox'] for r in p.get('regions') or [] if r.get('type') == 'image_or_drawing'])
            if asked[side]:
                log.info('wrap', '%s %s: goes on with the contents of the page beside it, read again' % (tiff.name, side))
                again(tiff, {s: 'contents' for s, yes in asked.items() if yes})
            note.write_text(json.dumps(asked), encoding='utf-8')
            if asked[side]:
                load()
                todo = True
                break


def process(tiff, out_root, lang='deu', ocr_scale=2.0, scale='auto', layout='spread', resume=False, edge_margin='auto',
            redo=False, scans=None, joins=None):
    """One TIFF -> ``<out_root>/<tiff stem>/``.  With ``resume`` and stages 1-3 present they are kept and only stage 4
    and ``document.json`` are redone (as for a book); otherwise the folder is deleted and everything runs.  ``scans``:
    settings of single scans (``scan_settings.py``); a finished scan whose settings changed is redone."""
    own = (scans or {}).get(Path(tiff).stem)
    tiff = Path(tiff)
    out = Path(out_root) / tiff.stem
    st = out / 'stages'
    s1, s2, s3, s4 = (st / n for n in ('s1', 's2', 's3', 's4'))
    done = (s3 / 'page_structure_stage3.json').exists()
    log.info('wrap', 'input %s -> %s' % (tiff, out))
    face = type_of_book(lang, [tiff], out, resume and done and not redo)
    lang = face['lang']
    if resume and done and not redo and scan_settings.changed(st, own, layout):
        log.info('wrap', '%s: its settings changed (%s)' % (tiff.name, scan_settings.describe(own) or 'as the project'))
        redo = True
    if redo and done:
        log.info('wrap', '%s: --redo, running everything again' % tiff.name)
    if resume and done and not redo:
        log.info('wrap', '%s: stages 1-3 present, skipped (--resume)' % tiff.name)
    else:
        if resume:
            log.info('wrap', '%s: --resume, but stages 1-3 are not complete: running everything' % tiff.name)
        if out.exists():
            shutil.rmtree(out)
        read_scan(tiff, st, own, layout, lang, ocr_scale, scale, edge_margin)
    step(4, 'cross-page links and translation units')
    run([HERE / 'stage4.py', s3 / 'page_structure_stage3.json', '-o', s4])
    log.info('wrap', '=== building document.json and cropping figures ===')
    doc = build_document(json.loads((s4 / 'units.json').read_text(encoding='utf-8')), s1, out, tiff)
    write_document(doc, face, out, joins)
    log.info('wrap', 'wrote %s' % (out / 'document.json'))
    docmodel.remove_old_page_images(doc, out)
    collect_debug_images(out, [(st, '')])
    return out, doc


def collect_debug_images(out, stages):
    """The stages' overlays in one folder ``debug/`` (with ``--debug-images`` only).  ``stages``: (folder, name prefix)."""
    if not log.debug_images():
        return
    (out / 'debug').mkdir(exist_ok=True)
    for st, prefix in stages:
        for src in [f for s in ('s1', 's2', 's3') for f in sorted((st / s).glob('debug*.png'))]:
            docmodel.share_file(src, out / 'debug' / ('%s%s_%s' % (prefix, src.parent.name, src.name)))


def process_book(tiffs, out_root, name, lang='deu', ocr_scale=2.0, scale='auto', layout='spread', resume=False,
                 edge_margin='auto', redo=(), scans=None, joins=None, only_redo=False):
    """Several spreads -> one document (stage 4 runs over all of them, in the order given).  ``redo``: stems of
    spreads whose stages are thrown away and run again although they are finished (implies ``resume`` for the rest).
    ``scans``: settings of single scans (``scan_settings.py``): finished ones whose settings changed are redone too, and
    those left out are no part of the document (their stages stay).  ``only_redo``: new scans are not read but left for a later run
    (``spreads.not_in_book``)."""
    out = Path(out_root) / name
    scans = scans or {}
    if redo:
        resume = True
    # a scan keeps its number when another one is left out: block ids, and the human decisions tied to them, start with it
    book = [(k, t) for k, t in enumerate(tiffs, 1) if not (scans.get(t.stem) or {}).get('leave_out')]
    if not book:
        raise SystemExit('every scan is left out of the book (scan settings)')
    if len(book) < len(tiffs):
        log.info('wrap', 'left out of the book: %s' % ', '.join(t.name for t in tiffs if t not in [b for _, b in book]))
    if redo and only_redo:
        later = spreads.not_in_book(out, [t.stem for _, t in book], redo)
        if later:
            log.info('wrap', 'new, left for a later run: %s' % spreads.compact(later, [t.stem for t in tiffs]))
            book = [(k, t) for k, t in book if t.stem not in later]
    face = type_of_book(lang, readable([t for _, t in book], scans), out, resume)
    lang = face['lang']
    if out.exists() and not resume:
        shutil.rmtree(out)
    new = spreads.with_new_settings(out, [t.stem for _, t in book], scans, layout) if resume else []
    for stem in list(redo) + [s for s in new if s not in redo]:
        st = out / 'stages' / stem
        if st.exists():
            log.info('wrap', '%s: %s, its stages are deleted and run again' % (stem, '--redo' if stem in redo else
                     'its settings changed (%s)' % (scan_settings.describe(scans.get(stem)) or 'as the project')))
            shutil.rmtree(st)
    typeface.store(face, out)                        # at once: an interrupted run is continued with the same OCR data
    s4 = out / 'stages' / 's4'
    log.info('wrap', 'book %s: %d scans -> %s' % (name, len(book), out))
    s3_files, fresh = [], set()
    for k, (_, tiff) in enumerate(book, 1):
        own = scans.get(tiff.stem)
        st = out / 'stages' / tiff.stem
        s1, s2, s3 = st / 's1', st / 's2', st / 's3'
        done = (s3 / 'page_structure_stage3.json').exists()
        if resume and done:
            log.info('wrap', '[%d/%d] %s: stages 1-3 present, skipped (--resume)' % (k, len(book), tiff.name))
        else:
            log.info('wrap', '[%d/%d] %s%s' % (k, len(book), tiff.name, ' (%s)' % scan_settings.describe(own) if own else ''))
            read_scan(tiff, st, own, layout, lang, ocr_scale, scale, edge_margin)
            fresh.add(tiff.stem)
        s3_files.append(s3 / 'page_structure_stage3.json')
    look_at_neighbours([t for _, t in book], scans, out, lang,
                       lambda t, types: read_scan(t, out / 'stages' / t.stem, scans.get(t.stem), layout, lang, ocr_scale, scale, edge_margin, types), fresh)
    log.info('wrap', '=== stage 4: links between pages, translation units ===')
    run([HERE / 'stage4.py'] + s3_files + ['-o', s4]
        + (['--index', ','.join(str(k) for k, _ in book)] if len(book) < len(tiffs) else []))
    units_doc = json.loads((s4 / 'units.json').read_text(encoding='utf-8'))
    for pg in units_doc['pages']:                    # tell docmodel where each page's files are
        t = tiffs[pg['input_index'] - 1]
        pg['source_tiff'] = str(t)
        pg['stage1_dir'] = str(out / 'stages' / t.stem / 's1')
    log.info('wrap', '=== building document.json and cropping figures ===')
    doc = build_document(units_doc, None, out, name, book=True)
    write_document(doc, face, out, joins)
    log.info('wrap', 'wrote %s (%d pages, %d units)' % (out / 'document.json', len(doc['pages']), len(doc['units'])))
    docmodel.remove_old_page_images(doc, out)
    collect_debug_images(out, [(out / 'stages' / t.stem, t.stem + '_') for _, t in book])
    return out, doc


def expand_inputs(paths):
    """Files as given; a folder stands for its TIFFs in name order."""
    tiffs, folder = [], None
    for p in paths:
        if p.is_dir():
            found = sorted(f for f in p.iterdir() if f.suffix.lower() in ('.tif', '.tiff') and not f.name.startswith('.'))
            if not found:
                raise SystemExit('no .tif/.tiff files in %s' % p)
            tiffs += found; folder = p
        else:
            tiffs.append(p)
    return tiffs, folder


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs', nargs='+', type=Path, help='TIFF files and/or folders of TIFFs; several = one book (in name order for a folder, as given for files)')
    ap.add_argument('--version', action='version', version=__import__('version').version_string())
    ap.add_argument('--name', help='book folder name (default: the folder name, or first-last TIFF name)')
    ap.add_argument('--separate', action='store_true', help='several inputs: one result folder per TIFF instead of one book')
    ap.add_argument('--resume', action='store_true', help='book mode: skip spreads whose stages 1-3 are already in the output folder')
    ap.add_argument('--redo', default='', metavar='SCANS',
                    help='redo these spreads completely although they are finished, keep the others (implies --resume): '
                         'scan names or numbers, ranges allowed, e.g. "0010,0012-0014" or "10,12-14"')
    ap.add_argument('--only-redo', action='store_true', help='with --redo: do not read new scans, they stay out of the book until a later run')
    ap.add_argument('-o', '--output', type=Path, default=Path('output'))
    ap.add_argument('--lang', default='auto',
                    help='Tesseract language: auto (default) = deu or, for a book in Fraktur, deu_latf, found from a few scans '
                         '(typeface.py); or e.g. deu, deu_latf, deu+eng')
    ap.add_argument('--ocr-scale', type=float, default=2.0)
    ap.add_argument('--scale', default='auto',
                    help='full px per working px (auto = measured from the body line pitch; 1 = analyse as is). Larger scans are analysed downscaled; OCR and figures use full resolution')
    ap.add_argument('--edge-margin', default='auto',
                    help='px of the working page ignored at the outer side (book edge): auto = detect the stacked page edges, '
                         'or a number set by hand (0 = nothing)')
    ap.add_argument('--layout', choices=['spread', 'page', 'crop'], default='spread',
                    help='spread: open book split at the gutter (default); page: one whole page; crop: part of a page')
    ap.add_argument('--scan-settings', type=Path, metavar='FILE',
                    help='settings of single scans (page layout, keep as a picture, straighten, leave out): a project.json, '
                         'see scan_settings.py; finished scans whose settings changed are redone')
    ap.add_argument('--no-ocrfix', action='store_true', help='skip the OCR correction stage (ocrfix.py)')
    ap.add_argument('--aggressive-ocr-fix', action='store_true', help='OCR correction: change everything that has a candidate, flag only very uncertain words')
    ap.add_argument('--edits', type=Path, help='OCR correction: unit_edits.json of the GUI (human texts, applied after the automatic correction)')
    ap.add_argument('--decisions', type=Path, help='OCR correction: ocr_decisions.json of the GUI (flags accepted or replaced by a human)')
    ap.add_argument('--joins', type=Path, help='block_joins.json of the GUI: text blocks joined by hand into one paragraph')
    ap.add_argument('--ocr-suggest', action='store_true', help='OCR correction: also ask Hunspell for suggestions (slow, 3-8 s per hopeless word)')
    ap.add_argument('--translations', type=Path, help='translations JSON ({"units": {unit_id: {"pl": text}}}); if given, the pages are also rebuilt into <out>/<name>/render/')
    ap.add_argument('--background', choices=['paper', 'scan'], default='paper', help='for --translations: clean paper canvas or the scan with text wiped')
    ap.add_argument('--font', type=Path, help='regular serif TTF with Polish letters, or path@weight for a variable font (default: config/fonts.json, Crimson Text)')
    ap.add_argument('--font-set', choices=['auto', 'antiqua', 'fraktur'], default='auto',
                    help='default font when --font is not given: auto = by the typeface of the original')
    ap.add_argument('--bold-font', type=Path)
    ap.add_argument('--italic-font', type=Path)
    ap.add_argument('--f2-font', type=Path)
    ap.add_argument('--f3-font', type=Path)
    ap.add_argument('--f4-font', type=Path)
    ap.add_argument('--tracking', default='auto', help="letter-spacing for --translations: 'auto' fits it to the original line widths; a number in em fixes it; 0 = none")
    ap.add_argument('--size-scale', type=float, default=1.0, help='multiply the chosen font size')
    ap.add_argument('--word-space', type=float, default=1.0, help='multiply the natural word space')
    ap.add_argument('--debug-images', action='store_true', help='also write pictures of what each stage found (debug/; about 25 MB per scan)')
    ap.add_argument('-v', '--verbose', action='store_true', help='also print every region and every OCR line with its confidence')
    a = ap.parse_args()
    if a.edge_margin != 'auto':
        try:
            if not 0 <= float(a.edge_margin) <= 400:
                raise ValueError
        except ValueError:
            raise SystemExit('--edge-margin must be "auto" or a number of px between 0 and 400')
    os.environ.setdefault('VERSIO_T0', str(__import__('time').time()))
    if a.verbose:
        os.environ['VERSIO_VERBOSE'] = '1'
    if a.debug_images:
        os.environ['VERSIO_DEBUG_IMAGES'] = '1'
    tiffs, folder = expand_inputs(a.inputs)
    try:
        redo = spreads.select(a.redo, tiffs) if a.redo.strip() else []
    except spreads.SpreadError as e:
        raise SystemExit('--redo: %s' % e)                # before anything is deleted
    try:
        scans = scan_settings.load(a.scan_settings) if a.scan_settings else {}
    except scan_settings.ScanSettingsError as e:
        raise SystemExit('--scan-settings: %s' % e)
    if redo:
        a.resume = True
        log.info('wrap', 'redo: %s' % spreads.compact(redo, [t.stem for t in tiffs]))
    jobs = []                                         # (label, out, doc)
    if len(tiffs) > 1 and not a.separate:
        name = a.name or (folder.resolve().name if folder else '%s-%s' % (tiffs[0].stem, tiffs[-1].stem))
        out, doc = process_book(tiffs, a.output, name, a.lang, a.ocr_scale, a.scale, a.layout, a.resume, a.edge_margin,
                                redo, scans, a.joins, a.only_redo)
        jobs.append((name, out, doc))
    else:
        kept = [f for f in tiffs if not (scans.get(f.stem) or {}).get('leave_out')]
        if not kept:
            raise SystemExit('every scan is left out (scan settings)')
        for f in kept:
            out, doc = process(f, a.output, a.lang, a.ocr_scale, a.scale, a.layout, a.resume, a.edge_margin,
                               f.stem in redo, scans, a.joins)
            jobs.append((f.name, out, doc))
    for label, out, doc in jobs:
        for p in doc['pages']:
            nf = sum(b['kind'] == 'figure' for b in p['blocks'])
            nt = sum(b['kind'] == 'text' for b in p['blocks'])
            log.info('wrap', '%s page %d%s: %d text blocks, %d figures' % (label, p['page'], p['side'], nt, nf))
        log.info('wrap', 'done: %s (%d pages, %d units)' % (out, len(doc['pages']), len(doc['units'])))
        if not a.no_ocrfix and ocr_correct(out, a.ocr_suggest, a.aggressive_ocr_fix, a.edits, a.decisions):
            log.info('wrap', 'next: python ocrreview.py propose %s  (LLM proposals for the flags), then translate.py on document.corrected.json'
                     % (out / 'ocr_review.json'))
        if a.translations:
            from render import render, Fonts
            from typeset import font_set
            log.info('wrap', '=== page assembly (render.py) ===')
            doc['_dir'] = str(out)
            evenscale.even_out(doc)
            trans = json.loads(a.translations.read_text(encoding='utf-8'))
            names, rep = render(doc, trans, out / 'render', Fonts(a.font, a.bold_font, a.italic_font, a.f2_font, font_set(a.font_set, doc), a.f3_font, a.f4_font), a.background,
                               tracking=None if a.tracking == 'auto' else float(a.tracking),
                               size_scale=a.size_scale, word_space=a.word_space)
            for w in rep['warnings']:
                log.info('wrap', 'WARNING ' + w)
            log.info('wrap', 'rebuilt %d pages in %s' % (len(names), out / 'render'))
        print(out)

if __name__ == '__main__':
    main()
