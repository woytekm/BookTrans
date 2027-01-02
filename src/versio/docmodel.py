#!/usr/bin/env python3
"""Nested document model: everything needed to recreate a page, in one JSON.

Built from the Stage 4 output (which already holds the Stage 1-3 data) plus the
deskewed page images.  Per page it gives

* ``layout``  - page size, paper colour, the text area and the column boxes;
* ``blocks``  - reading-ordered text blocks and figures, each with its box;
  * text block: ``role`` (paragraph / heading / caption / footnote_or_footer ...),
    OCR text, link to its translation ``unit_id`` (and ``continues_from`` /
    ``continues_to``), ``typography`` (glyph height, line pitch, alignment,
    first-line indent, gap above) and ``lines`` (box, text, confidence);
  * figure: ``file`` (cropped image, relative path) and the ids of its captions.

All coordinates are pixels of the deskewed page image ``image``.  Nothing here
depends on translation or rendering; the renderer will place translated unit
text into the block boxes and paste the figure files back.
"""
import json
import os
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

import log
from marks import find_marks
import areas
from captions import clip_mask

from imgutil import paper_color
from reading_order import same_line_order
import vertical

SCHEMA = '1.1'          # 1.1: lines may carry 'words' (text, bbox, conf) from stage 2
JUSTIFY_TOL = 6        # px: a line ends "on the edge" if within this of the column edge
FIG_PAD = 2            # px added around a figure crop


def _col_edges(paragraph_regions):
    x1 = [l['bbox'][0] for r in paragraph_regions for l in r['lines']]
    x2 = [l['bbox'][2] for r in paragraph_regions for l in r['lines']]
    if not x1:
        return None
    x1 = np.array(x1, float); x2 = np.array(x2, float)
    return (float(np.median(x1[x1 <= np.percentile(x1, 50)])),
            float(np.median(x2[x2 >= np.percentile(x2, 60)])))


def _alignment(region, L, R):
    ls = region['lines']
    if region['type'] == 'heading':
        c = (region['bbox'][0] + region['bbox'][2]) / 2
        if abs(c - (L + R) / 2) <= 8 and region['bbox'][0] - L > 12:
            return 'center'
    inner = ls[:-1]
    if len(inner) >= 3:
        on_edge = sum(abs(l['bbox'][2] - R) <= JUSTIFY_TOL for l in inner)
        return 'justified' if on_edge >= 0.6 * len(inner) else 'left'
    return None


def _typography(region, L, R, page_align):
    ls = region['lines']
    cy = [(l['bbox'][1] + l['bbox'][3]) / 2 for l in ls]
    t = {
        'glyph_height_px': round(float(np.median([l.get('glyph_height', 0) for l in ls])), 1),
        'relative_size': region.get('median_relative_size'),
        'line_pitch_px': round(float(np.median(np.diff(cy))), 1) if len(ls) > 1 else None,
        'style': region.get('style') or ls[0].get('style', 'unknown'),
        'uppercase_ratio': round(float(np.mean([l.get('uppercase_ratio', 0) for l in ls])), 2),
    }
    al = _alignment(region, L, R) if L is not None else None
    t['alignment'] = al or (page_align if region['type'] == 'paragraph' else 'left')
    t['alignment_measured'] = al is not None
    if L is not None and region['type'] == 'paragraph':
        t['first_line_indent_px'] = round(max(0.0, ls[0]['bbox'][0] - L), 1)
        t['last_line_shortfall_px'] = round(max(0.0, R - ls[-1]['bbox'][2]), 1)
    return t


def _nid(i):
    """Drop Stage 4's per-input prefix (``s1-``): a document is one input."""
    return i[3:] if i and i[:1] == 's' and i[1:2].isdigit() and i[2:3] == '-' else i


def _save_crop(page_img, full_img, f, bbox, path, holes=()):
    """Crop ``bbox`` (working px) from the full-resolution page when there is one; ``holes`` in it are blanked."""
    x1, y1, x2, y2 = bbox
    if full_img is not None:
        fh, fw = full_img.shape[:2]
        crop = full_img[max(0, int(round(y1 * f))):min(fh, int(round(y2 * f))),
                        max(0, int(round(x1 * f))):min(fw, int(round(x2 * f)))]
    else:
        f = 1.0
        crop = page_img[max(0, y1):y2, max(0, x1):x2]
    if holes:
        x, y = max(0, int(round(x1 * f))), max(0, int(round(y1 * f)))
        crop = areas.blank(crop, [[h[0] * f - x, h[1] * f - y, h[2] * f - x, h[3] * f - y] for h in holes], f)
    Image.fromarray(crop).save(path)


def _off_page(box, margins, w, h):
    """True when the middle of ``box`` lies in the ignored border of the page."""
    x, y = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    return x < margins[0] or y < margins[1] or x > w - margins[2] or y > h - margins[3]


def build_page(page, image_rel, page_img, fig_dir, unit_of, full_img=None, full_rel=None, keep_prefix=False,
               margins=None):
    """Return the nested model of one page; writes figure crops into ``fig_dir``.

    ``keep_prefix``: keep Stage 4's per-input prefix (``s3-``) in block ids, as a book made of
    several spreads needs unique ids; illustration ids then get the prefix as well.  ``margins``: stage 1's ignore
    margins (left, top, right, bottom); a mark outside them on a page of a spread is the table or the cover.
    """
    rid = (lambda i: i) if keep_prefix else _nid
    ipre = ('s%d-' % page['input_index']) if keep_prefix and page.get('input_index') else ''
    h, w = page['height'], page['width']
    f = float(page.get('scale') or 1.0)
    regions = page['regions']
    paras = [r for r in regions if r['type'] == 'paragraph' and not r.get('turn')]
    if not any(r['line_count'] > 1 or sum(c.isalpha() for c in r['text']) >= 3 for r in paras):       # the numbers of the pictures on a plate are no column of text
        paras = []
    edges = _col_edges(paras)
    contents = page.get('page_type') == 'contents'
    picture = page.get('page_type') == 'picture'   # the whole page is one figure: no page number, no rules
    if contents:                                   # the text column of a table of contents ends before the page numbers
        ents = [r for r in regions if r['type'] == 'contents_entry'] or [r for r in regions if r.get('lines')]
        if ents and page.get('page_numbers'):
            edges = (float(min(r['bbox'][0] for r in ents)), float(min(n[0] for n in page['page_numbers']) - 6))
    # two columns side by side, each with its own numbers (nonstandard.py)
    own_cols = [(float(a), float(b - 6)) for a, b, _ in page.get('columns') or []] if contents else []
    L, R = edges if edges else (None, None)
    def union(items):
        if not items:
            return None
        return [min(r['bbox'][0] for r in items), min(r['bbox'][1] for r in items),
                max(r['bbox'][2] for r in items), max(r['bbox'][3] for r in items)]
    text_like = [r for r in regions if r['type'] not in ('illustration', 'caption') and not r.get('turn')]
    area = union(text_like) or union([r for r in regions if r['type'] != 'illustration'])
    content_area = union(regions + page.get('illustrations', []) + [{'bbox': n} for n in page.get('page_numbers') or []])
    # page default alignment: majority of the measured paragraphs
    meas = [_alignment(r, L, R) for r in paras] if edges else []
    meas = [m for m in meas if m]
    page_align = max(set(meas), key=meas.count) if meas else 'left'

    blocks = []; fig_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(image_rel).stem
    figs = sorted(page.get('illustrations', []), key=lambda i: (i['bbox'][1], i['bbox'][0]))
    fig_of = {}
    for k, ill in enumerate(figs, 1):
        x1, y1, x2, y2 = ill['bbox']
        pad = 0 if ill.get('classification_reason') == 'stage1_marked' else FIG_PAD     # marked by hand: exactly that area
        x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
        x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
        # a caption set right against the picture: the crop stops above it (else the old caption's tops are pasted
        # back over the translation)
        over = [r for r in regions if r.get('marked') and r.get('area') and areas.crosses(r['area'], ill['bbox'])]
        holes = [r['area'] for r in over]              # text marked by hand on the picture: a hole in it, not its end
        x1, y1, x2, y2 = clip_mask([x1, y1, x2, y2], [r['bbox'] for r in regions if r['type'] != 'illustration' and r not in over and not r.get('turn')]
                                   + [list(n) for n in page.get('page_numbers') or []])
        x1, y1, x2, y2 = vertical.clear_of([x1, y1, x2, y2], [r['bbox'] for r in regions if r.get('turn') and r not in over])
        fn = '%s_fig_%02d.png' % (stem, k)
        # Cut from the full-resolution page when there is one (boxes are working-scale).
        log.debug('docmodel', 'cropping figure %s from %s' % (ill['object_id'], 'full-resolution page' if full_img is not None else 'page'))
        _save_crop(page_img, full_img, f, [x1, y1, x2, y2], fig_dir / fn, holes)
        fig_of[ill['object_id']] = {
            'block_id': ipre + ill['object_id'], 'kind': 'figure', 'role': 'illustration',
            'bbox': ill['bbox'], 'crop_bbox': [x1, y1, x2, y2],
            'file': 'figures/' + fn, 'detector': ill.get('classification_reason', '').replace('stage1_', ''),
            'captions': [],
            **({'holes': holes, 'solid': areas.solid_parts(page_img, [x1, y1, x2, y2], holes)} if holes else {}),
        }
    for r in sorted(regions, key=lambda r: (r['bbox'][1], r['bbox'][0])):
        if r['type'] == 'illustration':
            continue
        if own_cols and edges:
            L, R = own_cols[r['column']] if 'column' in r else (own_cols[0][0], own_cols[-1][1])
        b = {'block_id': rid(r['object_id']), 'kind': 'text', 'role': r['type'], 'bbox': r['bbox'],
             'text': r['text'], 'line_count': r['line_count'],
             'translation_status': r.get('translation_status'),
             **({'exclude_reason': r['exclude_reason']} if r.get('exclude_reason') else {}),
             'content_context': r.get('content_context'),
             'typography': _typography(vertical.turned_region(r, (w, h)), None, None, 'left') if r.get('turn') else _typography(r, L, R, page_align)}
        if r.get('turn'):                          # runs up or down the page (vertical.py)
            b['turn'] = r['turn']
        for key in ('anchor', 'page_ref', 'leader', 'column'):  # an entry of a table of contents
            if r.get(key) is not None:
                b[key] = r[key]
        if r.get('anchor') == 'center':
            b['typography'].update(alignment='center', alignment_measured=True)
        if r.get('note'):                          # a numbered footnote (note_match.py): never running text, whatever its size
            b['note'] = True
        if r.get('marked'):
            b['marked'] = True
            if areas.set_apart(r, figs):
                b['set_apart'] = True
        if r['lines'] and all(l.get('spaced') for l in r['lines']):      # letters printed far apart: kept so
            b['spaced'] = b['set_apart'] = True
        if r['object_id'] in unit_of:
            b['unit_id'] = unit_of[r['object_id']]
        for key in ('continues_from', 'continues_to'):
            if r.get(key):
                b[key] = rid(r[key])
        ids = r.get('associated_illustration_ids') or []
        if ids:
            b['figure_ids'] = [ipre + i for i in ids]
            for i in ids:
                if i in fig_of:
                    fig_of[i]['captions'].append(rid(r['object_id']))
        b['lines'] = [{'bbox': l['bbox'], 'text': l['text'], 'confidence': l.get('confidence'),
                       'glyph_height_px': l.get('glyph_height'),
                       'paragraph_start': l.get('paragraph_break', False),
                       **({'turn': l['turn']} if l.get('turn') else {}),
                       **({'words': l['words']} if l.get('words') else {})} for l in r['lines']]
        if r['lines'] and r['lines'][0].get('initial'):          # a large first letter (initials.py)
            b['initial'] = r['lines'][0]['initial']
        blocks.append(b)
    blocks += list(fig_of.values())
    layout_cols = [{'left': round(a, 1), 'right': round(b, 1)} for a, b in own_cols or ([edges] if edges else [])]
    for k, n in enumerate(page.get('page_numbers') or [], 1):      # the numbers of a table of contents: kept as printed
        box = [max(0, n[0] - 2), max(0, n[1] - 2), min(w, n[2] + 2), min(h, n[3] + 2)]
        fn = '%s_number_%02d.png' % (stem, k)
        _save_crop(page_img, full_img, f, box, fig_dir / fn)
        blocks.append({'block_id': ipre + 'p%d-number-%d' % (page['page'], k), 'kind': 'graphic', 'role': 'page_ref',
                       'bbox': box, 'crop_bbox': box, 'file': 'figures/' + fn})
    boxes = [b['bbox'] for b in blocks] + [b['leader']['bbox'] for b in blocks if b.get('leader')] \
        + [b['initial']['bbox'] for b in blocks if b.get('initial')]
    def marks_around(content):
        return [m for m in find_marks(page_img, boxes, content, layout_cols)
                if not (margins and page['side'] in ('L', 'R') and _off_page(m['bbox'], margins, w, h))]
    marks = [] if picture else marks_around(content_area)
    if not picture and not any(m['role'] == 'page_mark' for m in marks):
        # dirt that was read as text and left out is not where the page ends: the page number may stand above it
        real = [r for r in regions if r.get('exclude_reason') not in ('noise', 'unreadable')]
        if real and len(real) < len(regions):
            marks += [m for m in marks_around(union(real + page.get('illustrations', []))) if m['role'] == 'page_mark']
    for k, m in enumerate(marks, 1):
        fn = '%s_%s_%02d.png' % (stem, m['role'], k)
        _save_crop(page_img, full_img, f, m['bbox'], fig_dir / fn)
        blocks.append({'block_id': ipre + 'p%d-%s-%d' % (page['page'], m['role'], k), 'kind': 'graphic',
                       'role': m['role'], 'bbox': m['bbox'], 'crop_bbox': m['bbox'], 'file': 'figures/' + fn})
        log.debug('docmodel', 'found %s at %s' % (m['role'], m['bbox']))
    blocks.sort(key=lambda b: (b['bbox'][1], b['bbox'][0]))
    blocks = same_line_order(blocks)
    if own_cols:                                   # one column after the other; numbers and pictures where they stand
        half = (own_cols[0][1] + own_cols[1][0]) / 2
        blocks.sort(key=lambda b: b.get('column', -1) if b['kind'] == 'text' else int(b['bbox'][0] > half))
    for i, b in enumerate(blocks, 1):
        b['reading_order'] = i
    # vertical gap to the nearest block above that shares the column (>= 50 % horizontal overlap)
    for b in blocks:
        if b['kind'] != 'text' or b.get('turn'):
            continue
        x1, y1, x2, _ = b['bbox']; best = None
        for o in blocks:
            a1, _, a2, a4 = o['bbox']
            if o is b or a4 > y1 + 2:
                continue
            if max(0, min(x2, a2) - max(x1, a1)) >= 0.5 * min(x2 - x1, a2 - a1) and (best is None or a4 > best):
                best = a4
        if best is not None:
            b['typography']['gap_above_px'] = y1 - best
    return {
        'page': page['page'], 'side': page['side'],
        'image': image_rel, 'width': w, 'height': h,
        'scale': f, 'image_full': full_rel,
        'full_width': page.get('full_width'), 'full_height': page.get('full_height'),
        'source_x_offset': page['x_offset'], 'skew_deg': page.get('skew_deg'),
        'deskew': page.get('deskew'),
        'layout': {
            'paper_color_rgb': list(paper_color(page_img)),
            'text_area': area, 'content_area': content_area,
            'columns': layout_cols,
            'body_glyph_height_px': page.get('estimated_body_glyph_height'),
            'default_alignment': page_align,
        },
        'blocks': blocks,
        **({'type': page['page_type']} if contents or picture else {}), **({'class': page['class']} if contents and page.get('class') else {}),
        **({'no_readable_text': True} if page.get('no_readable_text') else {}),
    }


def _ignore_margins(s1_dir, page_no):
    """Stage 1's ignore margins of a page, or ``None`` (results made before they were stored)."""
    f = Path(s1_dir) / 'page_structure.json'
    if not f.exists():
        return None
    pages = json.loads(f.read_text(encoding='utf-8')).get('pages', [])
    return next((p.get('ignore_margins') for p in pages if p.get('page') == page_no), None)


def share_file(src, dst):
    """``dst`` becomes the same file as ``src`` (a hard link: one copy on the disk under two names, and deleting one name
    keeps the other), or a copy where the disk cannot do that.  An old ``dst`` is removed first, never written into: it
    may be another name of a stage's file.  Page images are never changed after stage 1, only replaced."""
    dst = Path(dst)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    try:
        os.link(str(Path(src).resolve()), str(dst))
    except (OSError, NotImplementedError, AttributeError):
        shutil.copy(src, dst)


PAGE_FILE = re.compile(r'(?:.*_)?page_\d\d_[LRPC](?:_full)?\.png')


def remove_old_page_images(doc, out_dir):
    """Delete images in ``pages/`` that no page of ``doc`` uses (a scan that became a single page or was left out).  Only
    names this module gives.  -> their names."""
    if not (Path(out_dir) / 'pages').is_dir():
        return []
    used = {Path(p[k]).name for p in doc['pages'] for k in ('image', 'image_full') if p.get(k)}
    old = [f for f in sorted((Path(out_dir) / 'pages').iterdir()) if PAGE_FILE.fullmatch(f.name) and f.name not in used]
    for f in old:
        f.unlink()
    return [f.name for f in old]


def build_document(units_doc, stage1_dir, out_dir, source_file, book=False):
    """Assemble ``document.json`` content; puts the page images in ``pages/`` (``share_file``), writes figures.

    ``book=True``: the pages come from several spreads (Stage 4 run over all of them). Every page
    then carries ``stage1_dir`` and ``source_tiff`` (set by the wrapper); pages are numbered
    consecutively across the book, image and figure files get the TIFF's name as prefix, and block ids
    keep their ``sN-`` prefix so they stay unique.
    """
    out_dir = Path(out_dir)
    (out_dir / 'pages').mkdir(parents=True, exist_ok=True)
    unit_of = {oid: u['unit_id'] for u in units_doc['units'] for oid in u['source_object_ids']}
    pages = []
    for n, page in enumerate(units_doc['pages'], 1):
        s1 = Path(page.get('stage1_dir') or stage1_dir)
        pre = (Path(page['source_tiff']).stem + '_') if book and page.get('source_tiff') else ''
        orig_no = page['page']
        if book:
            page = dict(page, page=n)
        name = pre + page['page_image']
        arr = np.asarray(Image.open(s1 / page['page_image']).convert('RGB'))
        share_file(s1 / page['page_image'], out_dir / 'pages' / name)
        full_arr = full_rel = None
        if page.get('page_image_full') and (s1 / page['page_image_full']).exists():
            full_rel = 'pages/' + pre + page['page_image_full']
            share_file(s1 / page['page_image_full'], out_dir / full_rel)
            full_arr = np.asarray(Image.open(out_dir / full_rel).convert('RGB'))
        pg = build_page(page, 'pages/' + name, arr, out_dir / 'figures', unit_of, full_arr, full_rel, keep_prefix=book,
                        margins=_ignore_margins(s1, orig_no))
        if book:
            pg.update({'source_tiff': Path(page['source_tiff']).name, 'spread': page.get('input_index'),
                       'page_in_spread': orig_no})
        pages.append(pg)
    units = []
    for u in units_doc['units']:
        d = {k: u[k] for k in ('unit_id', 'type', 'text', 'dehyphenated', 'joins')}
        d['source_block_ids'] = [(i if book else _nid(i)) for i in u['source_object_ids']]
        units.append(d)
    return {'schema_version': SCHEMA, 'source_file': str(source_file),
            'coordinate_system': 'pixels of each page image (deskewed, working scale); multiply by page.scale for page.image_full',
            'pages': pages, 'units': units,
            **({'notes': units_doc['notes']} if units_doc.get('notes') else {})}
