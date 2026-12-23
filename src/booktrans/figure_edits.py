#!/usr/bin/env python3
"""Human decisions about illustrations (no GUI toolkit, testable alone).

Stage 1 sometimes takes text for a drawing (dense or faint print, a heading in a large face): those words are never
read by the OCR, and the renderer pastes them as German pixels.  OCR is not run on drawings automatically - many real
drawings carry letters, labels and annotations - so a human decides, in the render window, per illustration:

* ``remove``  the drawing is not drawn and is no obstacle any more: the text that wrapped around it gets its full width
  (a human then types the missing words into the paragraph, in OCR correction);
* ``text``    the drawing becomes a text block (heading, paragraph or caption) with a text the human confirmed (from a
  one-off OCR of that area, ``ocr_region``); it gets its own unit, ``h-<block id>``, which is translated like any other.

The decisions live in ``review/figure_edits.json`` of the project::

    {"schema": "1.0",
     "figures": {"s12-p1-ill-1": {"base": "<sha1 of page and box>", "action": "text", "role": "heading",
                                  "lines": [{"text": "A. Allgemeines.", "bbox": [200, 110, 470, 148]}]},
                 "s11-p1-ill-1": {"base": "...", "action": "remove"}}}

``apply`` puts them on a document (render window, ``render.py``, ``translate.py``; after ``ocrfix``: the hand-typed text
is not corrected again).  ``base`` ties a decision to the page and the box stage 1 found: when a re-run finds the
drawing elsewhere (or not at all) the decision is *stale* and not applied.
"""
import hashlib
import json
import os
import re
from pathlib import Path

SCHEMA = '1.0'
ROLES = ('heading', 'paragraph', 'caption')
UNIT_PREFIX = 'h-'
KEEP_HYPHEN = {'und', 'oder', 'bis', 'sowie', 'als', 'wie'}   # "Riesen- und Isergebirge": not a broken word


def empty():
    return {'schema': SCHEMA, 'figures': {}}


def _page_key(page):
    if page.get('source_tiff'):
        return '%s#%s' % (page['source_tiff'], page.get('page_in_spread', page.get('side', '')))
    return 'page %s' % page['page']


def figure_hash(page, block):
    """What a decision is tied to: the page and the drawing's box (block ids are reused on a re-run)."""
    box = block.get('figure_bbox') or block['bbox']
    return hashlib.sha1(('%s|%s' % (_page_key(page), ','.join(str(int(round(v))) for v in box))).encode()).hexdigest()


def load(path):
    p = Path(path)
    if not p.exists():
        return empty()
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError('cannot read %s: %s' % (p, e))
    if not isinstance(data, dict) or not isinstance(data.get('figures', {}), dict):
        raise ValueError('%s is not a figure edits file' % p)
    data.setdefault('figures', {})
    return data


def save(path, data):
    """Atomic write (human work)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


def check(entry):
    """Validate one decision (without ``base``); raises ValueError with a readable message."""
    act = entry.get('action')
    if act == 'remove':
        extra = set(entry) - {'action', 'base'}
    elif act == 'text':
        if entry.get('role') not in ROLES:
            raise ValueError('role must be one of %s' % ', '.join(ROLES))
        lines = entry.get('lines')
        if not isinstance(lines, list) or not lines:
            raise ValueError('the text is empty')
        for ln in lines:
            if not isinstance(ln, dict) or not str(ln.get('text', '')).strip():
                raise ValueError('every line needs a text')
            b = ln.get('bbox')
            if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b) and b[2] > b[0] and b[3] > b[1]):
                raise ValueError('every line needs a box [x1, y1, x2, y2]')
        extra = set(entry) - {'action', 'base', 'role', 'lines'}
    else:
        raise ValueError('action must be "remove" or "text"')
    if extra:
        raise ValueError('unknown key(s): %s' % ', '.join(sorted(extra)))
    return entry


def set_remove(data, page, block):
    data['figures'][block['block_id']] = {'action': 'remove', 'base': figure_hash(page, block)}
    return data


def set_text(data, page, block, role, text, ocr_lines=None):
    """Turn the drawing into text.  ``text``: the human's text, one line per line of the original; ``ocr_lines``: the
    boxes the one-off OCR found ([{'bbox': ...}, ...]) - used when the human kept their number, otherwise the lines
    share the drawing's height evenly."""
    entry = {'action': 'text', 'role': role, 'lines': line_boxes(text, block.get('figure_bbox') or block['bbox'], ocr_lines)}
    check(entry)
    data['figures'][block['block_id']] = dict(entry, base=figure_hash(page, block))
    return data


def clear(data, block_id):
    data['figures'].pop(block_id, None)
    return data


def line_boxes(text, bbox, ocr_lines=None):
    texts = [t.strip() for t in str(text).splitlines() if t.strip()]
    if not texts:
        return []
    boxes = [list(map(float, ln['bbox'])) for ln in (ocr_lines or []) if ln.get('bbox')]
    if len(boxes) != len(texts):
        x1, y1, x2, y2 = map(float, bbox)
        h = (y2 - y1) / len(texts)
        boxes = [[x1, y1 + k * h, x2, y1 + (k + 1) * h] for k in range(len(texts))]
    return [{'text': t, 'bbox': [round(v, 1) for v in b]} for t, b in zip(texts, boxes)]


def joined(lines):
    """The unit text of the lines: joined with spaces, a word hyphenated at a line end joined again ("Riesen- und"
    keeps its hyphen)."""
    out = ''
    for t in (ln['text'].strip() for ln in lines):
        if out.endswith('-') and len(out) > 1 and out[-2].isalpha() and t[:1].islower() \
                and t.split()[0].strip(',.;') not in KEEP_HYPHEN:
            out = out[:-1] + t
        else:
            out = (out + ' ' + t) if out else t
    return out


# ---------------------------------------------------------------- applying
def _text_block(fig, entry, unit_id):
    lines = entry['lines']
    hs = sorted(ln['bbox'][3] - ln['bbox'][1] for ln in lines)
    gh = hs[len(hs) // 2] * 0.72                     # glyph height from the line box (cap + descender ≈ 1.4 × x)
    tops = [ln['bbox'][1] for ln in lines]
    pitch = (tops[-1] - tops[0]) / (len(tops) - 1) if len(tops) > 1 else None
    letters = [c for ln in lines for c in ln['text'] if c.isalpha()]
    upper = sum(c.isupper() for c in letters) / len(letters) if letters else 0.0
    x1 = min(ln['bbox'][0] for ln in lines); y1 = min(ln['bbox'][1] for ln in lines)
    x2 = max(ln['bbox'][2] for ln in lines); y2 = max(ln['bbox'][3] for ln in lines)
    out_lines = []
    for k, ln in enumerate(lines):
        words, bx = [], ln['bbox']
        toks = ln['text'].split()
        n = sum(len(t) for t in toks) + max(0, len(toks) - 1)
        x = bx[0]
        for t in toks:
            w = (bx[2] - bx[0]) * len(t) / max(1, n)
            words.append({'text': t, 'bbox': [round(x, 1), bx[1], round(x + w, 1), bx[3]], 'conf': 100.0})
            x += w + (bx[2] - bx[0]) / max(1, n)
        out_lines.append({'bbox': list(bx), 'text': ln['text'], 'confidence': 100.0, 'glyph_height_px': round(gh, 1),
                          'paragraph_start': k == 0, 'words': words})
    return {'block_id': fig['block_id'], 'kind': 'text', 'role': entry['role'], 'bbox': [x1, y1, x2, y2],
            'text': '\n'.join(ln['text'] for ln in lines), 'line_count': len(lines), 'translation_status': 'translate',
            'content_context': 'page_text',
            'typography': {'glyph_height_px': round(gh, 1), 'relative_size': 1.0, 'line_pitch_px': pitch,
                           'style': 'unknown', 'uppercase_ratio': round(upper, 2),
                           'alignment': 'center' if entry['role'] == 'heading' else 'left', 'alignment_measured': False},
            'unit_id': unit_id, 'lines': out_lines, 'reading_order': fig.get('reading_order'),
            'from_figure': {k: fig[k] for k in ('bbox', 'crop_bbox', 'file', 'role', 'kind') if k in fig},
            'figure_bbox': fig['bbox']}


def _insert_unit(doc, pi, block, unit):
    """Put the new unit where it is read: after the unit of the text block just above it on the page (same column
    side), else before the first unit of this or a later page."""
    units = doc['units']
    idx = {u['unit_id']: k for k, u in enumerate(units)}
    page = doc['pages'][pi]
    cx = (block['bbox'][0] + block['bbox'][2]) / 2
    above = [b for b in page['blocks'] if b['kind'] == 'text' and b.get('unit_id') in idx and b is not block
             and b['bbox'][1] < block['bbox'][1] and b['bbox'][0] <= cx <= b['bbox'][2]]
    if above:
        at = max(idx[b['unit_id']] for b in above) + 1
    else:
        later = [idx[b['unit_id']] for p in doc['pages'][pi:] for b in p['blocks']
                 if b['kind'] == 'text' and b.get('unit_id') in idx]
        at = min(later) if later else len(units)
    units.insert(at, unit)


def apply(doc, data):
    """Apply the decisions to ``doc`` in place.  -> ``{'removed': [...], 'text': [...], 'stale': [...]}``.
    Idempotent: a document that already carries a decision is left as it is."""
    res = {'removed': [], 'text': [], 'stale': []}
    figs = (data or {}).get('figures', {})
    if not figs:
        return res
    where = {}
    for pi, p in enumerate(doc['pages']):
        for k, b in enumerate(p['blocks']):
            where[b['block_id']] = (pi, k)
    for bid, entry in figs.items():
        hit = where.get(bid)
        if hit is None:
            res['stale'].append(bid)
            continue
        pi, k = hit
        page = doc['pages'][pi]
        b = page['blocks'][k]
        done = b['kind'] == 'removed' or b.get('from_figure')
        if not done and (b['kind'] != 'figure' or entry.get('base') not in (None, figure_hash(page, b))):
            res['stale'].append(bid)
            continue
        try:
            check({kk: v for kk, v in entry.items() if kk != 'base'})
        except ValueError:
            res['stale'].append(bid)
            continue
        if done:
            res['removed' if b['kind'] == 'removed' else 'text'].append(bid)
            continue
        fx1, fy1, fx2, fy2 = b['bbox']
        for o in page['blocks']:                    # bits of the same text read as untranslatable scraps: they go too
            if o['kind'] == 'text' and not o.get('unit_id') and fx1 - 3 <= o['bbox'][0] and o['bbox'][2] <= fx2 + 3 \
                    and fy1 - 3 <= o['bbox'][1] and o['bbox'][3] <= fy2 + 3:
                o['inside_removed'] = bid
        if entry['action'] == 'remove':
            b['figure_kind'], b['kind'] = b['kind'], 'removed'
            b['figure_bbox'] = b['bbox']
            res['removed'].append(bid)
        else:
            uid = UNIT_PREFIX + bid
            nb = _text_block(b, entry, uid)
            page['blocks'][k] = nb
            text = joined(entry['lines'])
            unit = {'unit_id': uid, 'type': 'caption' if entry['role'] == 'caption' else 'paragraph', 'text': text,
                    'text_raw': text, 'dehyphenated': False, 'joins': [], 'source_block_ids': [bid],
                    'ocr_corrections': [], 'added_by_hand': True}
            doc['units'] = [u for u in doc.get('units', []) if u['unit_id'] != uid]
            _insert_unit(doc, pi, nb, unit)
            res['text'].append(bid)
    return res


# ---------------------------------------------------------------- one-off OCR of a drawing
def ocr_region(doc, page, block, lang='deu', upscale=2.0):
    """Read the drawing's area once (when a human asks): -> [{'text', 'bbox'}] in working pixels, one per line."""
    import pytesseract
    from pytesseract import Output
    from PIL import Image
    import typeface
    base = Path(doc.get('_dir', '.'))
    f = float(page.get('scale') or 1.0)
    if page.get('image_full') and (base / page['image_full']).exists():
        img, s = Image.open(base / page['image_full']), f
    else:
        img, s = Image.open(base / page['image']), 1.0
    x1, y1, x2, y2 = block.get('figure_bbox') or block['bbox']
    pad = 4
    box = [int(max(0, (x1 - pad) * s)), int(max(0, (y1 - pad) * s)), int((x2 + pad) * s), int((y2 + pad) * s)]
    crop = img.convert('L').crop(box)
    k = upscale if s < 1.5 else 1.0
    if k != 1.0:
        crop = crop.resize((int(crop.width * k), int(crop.height * k)), Image.LANCZOS)
    typeface.use(lang)
    d = pytesseract.image_to_data(crop, lang=lang, config='--psm 6', output_type=Output.DICT)
    lines = {}
    for i, t in enumerate(d['text']):
        t = typeface.clean((t or '').strip(), lang)
        if not t or float(d['conf'][i]) < 0:
            continue
        key = (d['block_num'][i], d['par_num'][i], d['line_num'][i])
        bx = [d['left'][i], d['top'][i], d['left'][i] + d['width'][i], d['top'][i] + d['height'][i]]
        bx = [box[0] / s + bx[0] / k / s, box[1] / s + bx[1] / k / s, box[0] / s + bx[2] / k / s, box[1] / s + bx[3] / k / s]
        ln = lines.setdefault(key, {'words': [], 'bbox': bx})
        ln['words'].append(t)
        lb = ln['bbox']
        ln['bbox'] = [min(lb[0], bx[0]), min(lb[1], bx[1]), max(lb[2], bx[2]), max(lb[3], bx[3])]
    out = [{'text': re.sub(r'\s+', ' ', ' '.join(v['words'])), 'bbox': [round(c, 1) for c in v['bbox']]}
           for _, v in sorted(lines.items(), key=lambda kv: kv[1]['bbox'][1])]
    return [ln for ln in out if ln['text']]
