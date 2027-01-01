#!/usr/bin/env python3
"""Human adjustments of the rebuilt pages (no GUI toolkit, testable alone).

The automatic layout (``layout.py``) should get most pages right; where it does not, a human can adjust a block or
a page.  The adjustments live apart from the pipeline output, in ``review/render_overrides.json`` of the project::

    {"schema": "1.0",
     "blocks": {"s1-p50-cap-2": {"base": "<sha1 of the block's OCR text>", "size_scale": 0.95, "anchor": "center"}},
     "pages":  {"0001.tif#1":   {"base": "<sha1 of the page's OCR text>", "size_factor": 0.97, "track_delta_em": -0.01}}}

Block adjustments (any text block; a paragraph of body text with one of the first six leaves the flow for a frame of its own;
``first_line`` is for body text only):

* ``size_scale``   multiplies the fitted font size of the block (0.5 ... 1.5)
* ``tracking_em``  fixed letter-spacing in em instead of the fitted one (0 ... 1)
* ``word_space``   multiplies the natural word space (0.5 ... 3)
* ``anchor``       ``left`` / ``right`` / ``center`` instead of the detected one
* ``max_width``    the width of the text, as a factor of the frame width (0.2 ... 3), instead of 1.0 ... 1.3 as needed; not over the sheet's edge
* ``max_height``   the height of the frame, as a factor (0.2 ... 5): how many lines it has room for, x those printed;
                 what stands below makes way as far as the sheet is free
* ``first_line``   ``indent`` / ``flush``: the first line of a paragraph of body text, instead of as in the original; ``letter raised``,
                   ``letter 2 lines`` … ``letter 4 lines``: it begins with a large letter (``first_letter.py``)
* ``keep_original`` true: keep the scan's pixels of this block, do not set the translation
* ``dx``, ``dy``   moved by hand, working px to the right and down (any block, illustrations and printed marks too; ``moves.py``)

Page adjustments (the body text of a page): ``size_factor`` (0.8 ... 1.2) and ``track_delta_em`` (-0.05 ... 0.05)
replace the automatic per-page fit (see ``layout.page_fits``).  ``section_end`` true: the body text ends on this page
(the next text page starts a new chapter); what does not fit goes on an added page instead of running on - for a
table of contents before a blank page, say.  Not detected automatically.  ``body_dx``, ``body_dy``: the running text moved by hand.

``base`` ties an adjustment to the OCR text it was made for.  Block ids come from the pipeline's regions and stay the
same on a re-run as long as the page is detected the same way; when the text under an id changes, the adjustment is
*stale* and not applied (``resolve`` lists it).  Pages are keyed by their TIFF and position in it (``source_tiff#n``),
or by the page number for a single TIFF without that information.

``was`` (written by ``remember``): the text, page and place of the block, the text of the page.  When a page is read again and the text
or the id of a block changes a little, ``carry`` finds the block by them and moves the adjustment to it.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path

import first_letter

SCHEMA = '1.0'
BLOCK_KEYS = {'size_scale': (0.5, 1.5), 'tracking_em': (0.0, 1.0), 'word_space': (0.5, 3.0), 'max_width': (0.2, 3.0), 'max_height': (0.2, 5.0),
              'dx': (-5000, 5000), 'dy': (-5000, 5000)}
ANCHORS = ('left', 'right', 'center')
FIRST_LINES = ('indent', 'flush') + tuple(first_letter.BY_HAND)
PAGE_KEYS = {'size_factor': (0.8, 1.2), 'track_delta_em': (-0.05, 0.05), 'body_dx': (-5000, 5000), 'body_dy': (-5000, 5000)}
ALIKE = 0.6                      # an adjustment follows its block when old and new text share this much ...
NEAR = 0.5                       # ... and their places overlap by this part of the smaller one
MOVED_FAR = 25                   # px: a picture found this far from where it was when it was adjusted is another one


def _place(b):
    """Where the block was read, whatever scale the page got afterwards (``evenscale.py``)."""
    return b.get('read_bbox') or b['bbox']


def empty():
    return {'schema': SCHEMA, 'blocks': {}, 'pages': {}}


def _sha(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def block_hash(block):
    """Hash of what the OCR read in a block (its line texts)."""
    return _sha('\n'.join(l.get('text', '') for l in block.get('lines') or []) or block.get('text', ''))


def page_key(page):
    if page.get('source_tiff'):
        return '%s#%s' % (page['source_tiff'], page.get('page_in_spread', page.get('side', '')))
    return 'page %s' % page['page']


def page_hash(page):
    return _sha('\n'.join(block_hash(b) for b in page['blocks'] if b.get('kind') == 'text' and not b.get('from_figure')))


def load(path):
    """The overrides file, or an empty set when there is none.  Raises ``ValueError`` for a file that is not one."""
    p = Path(path)
    if not p.exists():
        return empty()
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError('cannot read %s: %s' % (p, e))
    if not isinstance(data, dict) or not isinstance(data.get('blocks', {}), dict) or not isinstance(data.get('pages', {}), dict):
        raise ValueError('%s is not a render overrides file' % p)
    data.setdefault('blocks', {}); data.setdefault('pages', {})
    return data


def save(path, data):
    """Atomic write (a crash must not leave half a file: this is human work)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(p))


def check_block(adj):
    """Validate a block adjustment (without ``base``); raises ValueError with a readable message."""
    for k, v in adj.items():
        if k in BLOCK_KEYS:
            lo, hi = BLOCK_KEYS[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError('%s must be a number from %g to %g' % (k, lo, hi))
        elif k == 'anchor':
            if v not in ANCHORS:
                raise ValueError('anchor must be one of %s' % ', '.join(ANCHORS))
        elif k == 'first_line':
            if v not in FIRST_LINES:
                raise ValueError('first_line must be one of %s' % ', '.join(FIRST_LINES))
        elif k == 'keep_original':
            if not isinstance(v, bool):
                raise ValueError('keep_original must be true or false')
        elif k not in ('base', 'at', 'was'):
            raise ValueError('unknown block adjustment "%s"' % k)
    return adj


def check_page(adj):
    for k, v in adj.items():
        if k in PAGE_KEYS:
            lo, hi = PAGE_KEYS[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError('%s must be a number from %g to %g' % (k, lo, hi))
        elif k == 'section_end':
            if not isinstance(v, bool):
                raise ValueError('section_end must be true or false')
        elif k not in ('base', 'was'):
            raise ValueError('unknown page adjustment "%s"' % k)
    return adj


def _valid(adj, base):
    """The values of a stored adjustment, {} when it is stale: made for another text under the same id."""
    return {k: v for k, v in adj.items() if k not in ('base', 'was')} if adj.get('base') in (None, base) else {}


def _elsewhere(adj, block):
    """A picture has no text to tie an adjustment to: its place (``at``) says whether it is still the same one."""
    return 'at' in adj and any(abs(a - b) > MOVED_FAR for a, b in zip(adj['at'], _place(block)))


def block_adjustment(data, block):
    adj = data['blocks'].get(block['block_id'], {})
    return {} if _elsewhere(adj, block) else {k: v for k, v in _valid(adj, block_hash(block)).items() if k != 'at'}


def page_adjustment(data, page):
    return _valid(data['pages'].get(page_key(page), {}), page_hash(page))


def set_block(data, block, **adj):
    """Set (merge) adjustments of ``block``; a value None removes that key; no keys left removes the entry.  A stale entry
    is replaced, not merged: that would bring it back to life for a text it was not made for."""
    cur = block_adjustment(data, block)
    cur.update(adj)
    cur = {k: v for k, v in cur.items() if v is not None}
    check_block(cur)
    if cur:
        data['blocks'][block['block_id']] = dict(cur, base=block_hash(block), **(
            {} if block.get('kind', 'text') == 'text' else {'at': [int(round(v)) for v in _place(block)]}))
    else:
        data['blocks'].pop(block['block_id'], None)
    return data


def set_page(data, page, **adj):
    key = page_key(page)
    cur = page_adjustment(data, page)
    cur.update(adj)
    cur = {k: v for k, v in cur.items() if v is not None}
    check_page(cur)
    if cur:
        data['pages'][key] = dict(cur, base=page_hash(page))
    else:
        data['pages'].pop(key, None)
    return data


# ------------------------------------------------------------------ pages read again
def _text(block):
    return '\n'.join(l.get('text', '') for l in block.get('lines') or []) or block.get('text', '')


def _page_text(page):
    return '\n'.join(_text(b) for b in page['blocks'] if b.get('kind') == 'text' and not b.get('from_figure'))


def _alike(a, b):
    a, b = ' '.join(a.split()), ' '.join(b.split())
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def _overlap(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    small = min((o[2] - o[0]) * (o[3] - o[1]) for o in (a, b))
    return w * h / small if w > 0 and h > 0 and small > 0 else 0.0


def remember(doc, data):
    """Note with every adjustment in force what it was made for (``was``), so that ``carry`` can find it.  -> True when something
    was added."""
    added = False
    for p in doc['pages']:
        for b in p['blocks']:
            adj = data['blocks'].get(b['block_id'])
            if adj and adj.get('base') in (None, block_hash(b)) and not _elsewhere(adj, b):
                was = {'page': page_key(p), 'box': [int(round(v)) for v in _place(b)], 'kind': b.get('kind', 'text'), 'text': _text(b)}
                if adj.get('was') != was:
                    adj['was'], adj['base'], added = was, block_hash(b), True
        adj = data['pages'].get(page_key(p))
        if adj and adj.get('base') in (None, page_hash(p)) and 'was' not in adj:
            adj['was'], adj['base'], added = {'text': _page_text(p)}, page_hash(p), True
    return added


def carry(doc, data):
    """Adjustments whose block was read again: to the block with nearly the same text at nearly the same place of the same page
    (a picture: the same place).  Not where two blocks would do, nor onto a block with an adjustment of its own.
    Changes ``data``; -> the ids and page keys that were carried."""
    pages, moved = {page_key(p): p for p in doc['pages']}, []
    blocks = {b['block_id']: b for p in doc['pages'] for b in p['blocks']}

    def in_force(bid):
        adj, b = data['blocks'].get(bid), blocks.get(bid)
        return bool(adj and b) and adj.get('base') in (None, block_hash(b)) and not _elsewhere(adj, b)
    loose = {i: data['blocks'].pop(i) for i in list(data['blocks']) if not in_force(i)}
    for bid, adj in list(loose.items()):
        was = adj.get('was') or {}
        found = []
        for b in (pages.get(was.get('page')) or {'blocks': []})['blocks']:
            if b.get('kind', 'text') != was.get('kind') or in_force(b['block_id']) or _overlap(_place(b), was['box']) < NEAR:
                continue
            like = _alike(was['text'], _text(b)) if b.get('kind', 'text') == 'text' else _overlap(_place(b), was['box'])
            if like >= ALIKE:
                found.append((like, b))
        found.sort(key=lambda f: -f[0])
        if not found or len(found) > 1 and found[1][0] > found[0][0] - 0.1:
            continue
        b = found[0][1]
        del loose[bid]
        adj.update(base=block_hash(b), **({'at': [int(round(v)) for v in _place(b)]} if 'at' in adj else {}))
        data['blocks'][b['block_id']] = adj
        moved.append(bid)
    for bid, adj in loose.items():                  # no place found: kept, not applied
        while bid in data['blocks']:
            bid += '~'
        data['blocks'][bid] = adj
    for key, adj in data['pages'].items():
        p = pages.get(key)
        if p and adj.get('base') not in (None, page_hash(p)) and adj.get('was') and _alike(adj['was']['text'], _page_text(p)) >= ALIKE:
            adj.update(base=page_hash(p), was={'text': _page_text(p)})
            moved.append(key)
    if moved:
        remember(doc, data)
    return moved


def resolve(doc, data):
    """-> (blocks: {block_id: adj}, pages: {page index: adj}, stale: [description]) for ``layout.make_plan``."""
    blocks, pages, stale = {}, {}, []
    by_id = {b['block_id']: b for p in doc['pages'] for b in p['blocks']}
    for bid, adj in (data or {}).get('blocks', {}).items():
        b = by_id.get(bid)
        if b is None or adj.get('base') not in (None, block_hash(b)):
            stale.append('block %s: %s' % (bid, 'not in the document' if b is None else 'its OCR text changed'))
            continue
        if _elsewhere(adj, b):
            stale.append('block %s: another picture stands there now' % bid)
            continue
        blocks[bid] = {k: v for k, v in adj.items() if k not in ('base', 'at', 'was')}
    keys = {page_key(p): (i, p) for i, p in enumerate(doc['pages'])}
    for key, adj in (data or {}).get('pages', {}).items():
        hit = keys.get(key)
        if hit is None or adj.get('base') not in (None, page_hash(hit[1])):
            stale.append('page %s: %s' % (key, 'not in the document' if hit is None else 'its OCR text changed'))
            continue
        pages[hit[0]] = {k: v for k, v in adj.items() if k not in ('base', 'was')}
    return blocks, pages, stale
