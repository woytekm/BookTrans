"""Text blocks joined by hand: one paragraph that the page analysis cut into pieces (no GUI toolkit, testable alone).

The render window's *Join to previous* / *Join to next* note a join in ``review/block_joins.json``::

    {"schema": "1.0", "joins": [{"a": {"page": "0170.tif#2", "text": "...", "box": [...]}, "b": {...}, "aside": {...}}]}

and ``document.json`` is written again with it, so that every later stage - OCR correction, translation, layout - finds one
paragraph and needs to know nothing about joins.  Pieces on one page become one block (the lines of both, the id of the
first); pieces on two pages stay two blocks of one unit, like a paragraph the pipeline itself found to go on overleaf.
The document as the pipeline made it is kept beside it (``BASE``): a join is taken back by leaving it out and applying the others
again.  ``versio.py --joins`` applies them to every new document.  A join is tied to the page and the text of its two pieces: when
the page is read again and the pieces are not there any more, it is *stale* and left out.

``change`` does all that follows a join in a project: the human texts of the pieces are put together, OCR correction runs again, the
two translations become one text that counts as "to be translated again".  What belonged to the pieces is kept with the
join (``aside``) and comes back when it is taken back.  Either everything is written or nothing.
"""
import copy
import difflib
import json
import os
import subprocess
from pathlib import Path

import numpy as np

import carry
import docmodel
import log
import ocr_decisions
import render_overrides as RO
import text_edits as TE
import unit_edits
import unitmatch
from stage4 import dehyphenate, ends_hyphen, join_pair, unit_lines

SCHEMA = '1.0'
BASE = 'document.unjoined.json'
SAME = 0.9                       # a piece read again is the same one when its text is this much alike
FLOWS = 0.5                      # of the narrower block: two blocks sharing this much of their width are in one column


class JoinError(ValueError):
    """The two blocks cannot be joined; the message is for the user."""


# ------------------------------------------------------------------ the file
def empty():
    return {'schema': SCHEMA, 'joins': []}


def load(path):
    """The joins, or none when there is no file.  Raises ``ValueError`` for a file that is not one."""
    p = Path(path)
    if not p.exists():
        return empty()
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError('cannot read %s: %s' % (p, e))
    if not isinstance(data, dict) or not isinstance(data.get('joins'), list):
        raise ValueError('%s is not a block joins file' % p)
    return data


def _write(path, data, indent=1):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding='utf-8')
    os.replace(str(tmp), str(p))


# ------------------------------------------------------------------ joining in a document
def _text(b):
    return '\n'.join(l.get('text', '') for l in b.get('lines') or [])


def _find(doc, bid):
    return next(((p, b) for p in doc['pages'] for b in p['blocks'] if b['block_id'] == bid), (None, None))


def _is_text(b):
    return b.get('kind') == 'text' and bool(b.get('lines')) and not b.get('from_figure')


def _shared(a, b):
    """The part of the narrower box's width that both boxes have."""
    return (min(a[2], b[2]) - max(a[0], b[0])) / max(1, min(a[2] - a[0], b[2] - b[0]))


def neighbour(doc, bid, step):
    """The text block after (``step`` 1) or before (-1) block ``bid`` -> its id: the next one of its column on the page, else the
    first (last) one of the next (previous) page that has text.  Running text skips footnotes.  Raises ``JoinError``."""
    page, block = _find(doc, bid)
    if block is None or not _is_text(block):
        raise JoinError('Only text blocks of the scan can be joined.')
    fits = lambda b: _is_text(b) and bool(b.get('turn')) == bool(block.get('turn')) and (block.get('note') or not b.get('note'))
    order = lambda p: sorted((b for b in p['blocks'] if fits(b)), key=lambda b: b['reading_order'])[::step]
    row = order(page)
    after = row[[b['block_id'] for b in row].index(bid) + 1:]
    for b in after:
        if _shared(b['bbox'], block['bbox']) >= FLOWS:
            return b['block_id']
    if after:
        return after[0]['block_id']
    k = doc['pages'].index(page) + step
    while 0 <= k < len(doc['pages']):
        row = order(doc['pages'][k])
        if row:
            return row[0]['block_id']
        k += step
    raise JoinError('There is no text block %s this one.' % ('after' if step > 0 else 'before'))


def _lines_together(a, b):
    """The lines of two blocks of one page in reading order: by their place when the blocks stand beside or into each other."""
    la, lb = copy.deepcopy(a['lines']), copy.deepcopy(b['lines'])
    if not a.get('turn') and a['bbox'][3] > b['bbox'][1] + 4 and b['bbox'][3] > a['bbox'][1] + 4:
        rows = []
        for ln in sorted(la + lb, key=lambda l: l['bbox'][1] + l['bbox'][3]):
            mid = (ln['bbox'][1] + ln['bbox'][3]) / 2
            if rows and mid < rows[-1][0]['bbox'][3] - 0.25 * (rows[-1][0]['bbox'][3] - rows[-1][0]['bbox'][1]):
                rows[-1].append(ln)
            else:
                rows.append([ln])
        lines = [ln for r in rows for ln in sorted(r, key=lambda l: l['bbox'][0])]
    else:
        lines = la + lb
    for ln in lines[1:]:
        ln['paragraph_start'] = False
    return lines


def _one_block(page, a, b):
    """``a`` with the lines of ``b``.  Kind and look are those of the piece with more text."""
    main = max((a, b), key=lambda x: len(_text(x)))
    lines = _lines_together(a, b)
    new = dict(copy.deepcopy(a), role=main['role'], lines=lines, line_count=len(lines), text='\n'.join(l['text'] for l in lines))
    new['bbox'] = [f(a['bbox'][k], b['bbox'][k]) for k, f in enumerate((min, min, max, max))]
    for key in ('content_context', 'spaced', 'set_apart', 'note'):
        new.pop(key, None)
        if key in main:
            new[key] = main[key]
    figs = main.get('figure_ids')
    new.pop('figure_ids', None)
    if figs:
        new['figure_ids'] = figs
    for f in page['blocks']:                                     # the pictures the pieces were captions of
        if a['block_id'] in f.get('captions', ()) or b['block_id'] in f.get('captions', ()):
            f['captions'] = [c for c in f['captions'] if c not in (a['block_id'], b['block_id'])]
            if f['block_id'] in (figs or ()):
                f['captions'].append(new['block_id'])
    t = new['typography'] = copy.deepcopy(main['typography'])
    if 'gap_above_px' in a['typography']:
        t['gap_above_px'] = a['typography']['gap_above_px']
    else:
        t.pop('gap_above_px', None)
    cols = (page.get('layout') or {}).get('columns')
    if not new.get('turn'):
        mids = [(l['bbox'][1] + l['bbox'][3]) / 2 for l in lines]
        if len(lines) > 1 and not t.get('line_pitch_px'):
            t['line_pitch_px'] = round(float(np.median(np.diff(mids))), 1)
        if cols:
            L, R = cols[0]['left'], cols[0]['right']
            al = docmodel._alignment({'lines': lines, 'type': new['role'], 'bbox': new['bbox']}, L, R)
            if al:
                t.update(alignment=al, alignment_measured=True)
            if new['role'] == 'paragraph':
                t['first_line_indent_px'] = round(max(0.0, lines[0]['bbox'][0] - L), 1)
                t['last_line_shortfall_px'] = round(max(0.0, R - lines[-1]['bbox'][2]), 1)
    return new


def unit_text(blocks):
    """The text of a unit made of these blocks (as ``stage4.build_units`` puts it together) -> (text, joins)."""
    text, joins = '', []
    for b in blocks:
        t, j = dehyphenate([l['text'] for l in unit_lines(b)])
        joins += j
        if text and t and ends_hyphen(text):
            text, rule = join_pair(text, t)
            joins.append({'rule': rule})
        else:
            text = (text + ' ' + t) if text and t else text or t
    return text, joins


def join_blocks(doc, first, second, n=None):
    """Make the blocks ``first`` and ``second`` one paragraph of ``doc`` (changed in place) -> the id of the block that has the
    beginning.  ``n``: the number of the join, noted in the block (``joined_by``).  Raises ``JoinError``."""
    (pa, a), (pb, b) = _find(doc, first), _find(doc, second)
    if a is None or b is None or a is b or not _is_text(a) or not _is_text(b):
        raise JoinError('Only two text blocks of the scan can be joined.')
    if (a.get('turn') or None) != (b.get('turn') or None):
        raise JoinError('One of the two texts runs up or down the page: they cannot be joined.')
    where = {id(p): i for i, p in enumerate(doc['pages'])}
    if (where[id(pa)], a['reading_order']) > (where[id(pb)], b['reading_order']):
        (pa, a), (pb, b) = (pb, b), (pa, a)
    ua, ub = a.get('unit_id'), b.get('unit_id')
    if ua and ua == ub and pa is not pb:
        raise JoinError('These two blocks are one paragraph already.')
    if not (ua or ub):
        raise JoinError('Neither of the two blocks is translated (taken for scan noise): nothing to join.')
    units = {u['unit_id']: u for u in doc['units']}
    ids = [i for u in dict.fromkeys(x for x in (ua, ub) if x) for i in units[u]['source_block_ids']]
    ids += [x['block_id'] for x in (a, b) if x['block_id'] not in ids]
    marks = sorted(set(a.get('joined_by', []) + b.get('joined_by', []) + ([] if n is None else [n])))
    keep, drop = (ua, ub) if ua else (ub, None)
    if pa is pb:
        new = _one_block(pa, a, b)
        new['joined_by'] = marks
        pa['blocks'] = [new if x is a else x for x in pa['blocks'] if x is not b]
        ids = [i for i in ids if i != b['block_id']]
        for i, x in enumerate(pa['blocks'], 1):
            x['reading_order'] = i
    else:
        role = max((a, b), key=lambda x: len(_text(x)))['role']
        for x in (a, b):
            x.update(role=role, joined_by=sorted(set(x.get('joined_by', []) + ([] if n is None else [n]))))
    place = {b['block_id']: (i, b['reading_order'], b) for i, p in enumerate(doc['pages']) for b in p['blocks']}
    ids.sort(key=lambda i: place[i][:2])
    blocks = [place[i][2] for i in ids]
    for k, x in enumerate(blocks):
        x['unit_id'] = keep
        x['translation_status'] = 'translate'
        x.pop('exclude_reason', None)
        for key, other in (('continues_from', k - 1), ('continues_to', k + 1)):
            x.pop(key, None)
            if 0 <= other < len(blocks):
                x[key] = blocks[other]['block_id']
    text, joins = unit_text(blocks)
    units[keep].update(text=text, joins=joins, dehyphenated=bool(joins), source_block_ids=ids, type=blocks[0]['role'])
    if drop and drop != keep:
        doc['units'] = [u for u in doc['units'] if u['unit_id'] != drop]
    return a['block_id']


# ------------------------------------------------------------------ the noted joins
def note(doc, bid):
    """How a piece is written down: its page, text and place."""
    p, b = _find(doc, bid)
    return {'page': RO.page_key(p), 'text': _text(b), 'box': [int(round(v)) for v in b['bbox']]}


def _locate(doc, piece):
    """The block a noted piece is now, or None: the same text on its page, or nearly the same after a new reading."""
    page = next((p for p in doc['pages'] if RO.page_key(p) == piece['page']), None)
    far = lambda b: sum(abs(x - y) for x, y in zip(b['bbox'], piece['box']))
    blocks = [b for b in (page or {'blocks': []})['blocks'] if _is_text(b)]
    same = [b for b in blocks if _text(b) == piece['text']]
    if not same:
        like = lambda b: difflib.SequenceMatcher(None, _text(b), piece['text'], autojunk=False).ratio()
        same = [b for b in blocks if like(b) >= SAME]
    return min(same, key=far)['block_id'] if same else None


def apply(doc, data):
    """Carry out the noted joins, in their order -> the numbers of those whose pieces are not there (any more)."""
    stale, done = [], 0
    for n, j in enumerate(data.get('joins', [])):
        a, b = _locate(doc, j['a']), _locate(doc, j['b'])
        try:
            if not a or not b:
                raise JoinError('not found')
            join_blocks(doc, a, b, n)
            done += 1
        except JoinError:
            stale.append(n)
    if done:
        doc['joined_blocks'] = done
    return stale


def write_document(doc, path, joins_file=None):
    """``document.json`` of a pipeline run, with the noted joins; the document without them is kept beside it."""
    path, base = Path(path), Path(path).with_name(BASE)
    data = load(joins_file) if joins_file else empty()
    plain = json.dumps(doc, ensure_ascii=False, indent=2)
    stale = apply(doc, data)
    if doc.get('joined_blocks'):
        base.write_text(plain, encoding='utf-8')
        log.info('wrap', '%d text blocks joined by hand' % doc['joined_blocks'])
        plain = json.dumps(doc, ensure_ascii=False, indent=2)
    elif base.exists():
        base.unlink()
    if stale:
        log.info('wrap', '%d joins of text blocks left out: their pieces are not on the page any more' % len(stale))
    path.write_text(plain, encoding='utf-8')
    return stale


# ------------------------------------------------------------------ in a project
def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _base(project):
    """(the document as it is, a copy without joins)."""
    f = project.book_dir() / 'document.json'
    doc = _read(f)
    if not doc.get('joined_blocks'):
        return doc, copy.deepcopy(doc)
    if not f.with_name(BASE).exists():
        raise JoinError('%s is missing: run the pipeline first (it can keep what is finished).' % BASE)
    return doc, _read(f.with_name(BASE))


def _correct(project):
    """OCR correction again, as after a pipeline run (when the project has it)."""
    if not project.files()['corrected'].exists():
        return
    if project.params['ocrfix'] == 'off':                        # the corrected copy of an earlier run is still in use
        raise JoinError('The OCR correction is switched off in the settings, but the book uses the text of an earlier one: '
                        'switch it on to change text blocks.')
    r = subprocess.run([str(c) for c in project.ocrfix_command()], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode:
        raise JoinError('The OCR correction failed:\n%s' % r.stdout.decode('utf-8', 'replace')[-800:])


class _Work:
    """The human work and the translation of a project while its blocks are joined or split."""

    def __init__(self, project):
        self.project = p = project
        self.doc, _ = p.load_document()
        self.edits = unit_edits.load_edits(p.edits_file)
        self.edits = unit_edits.rekey(self.edits, unit_edits.apply_edits(self.doc, self.edits))
        self.decisions, _, _ = ocr_decisions.remap(ocr_decisions.load_decisions(p.decisions_file), self.doc)
        self.polish = TE.load(p.text_edits_file)
        self.overrides = RO.load(p.overrides_file)
        self.trans = _read(p.translations_file) if p.translations_file.exists() else None
        if self.trans:
            self.trans, _, _ = unitmatch.align(self.doc, self.trans, p.book_dir())
        self.units = {u['unit_id']: u for u in self.doc['units']}
        self.changed = set()

    def keep_texts(self):
        """The OCR texts the corrections belong to, for ``carry``: edits and decisions go along to the new units by them."""
        f = self.project.ocr_texts_file
        carry.save_texts(f, carry.keep_texts(carry.load_texts(f), self.doc, self.edits, self.decisions))

    def join_edits(self, ua, ub, raw, uid):
        """The human texts of two units as one, when the new unit reads as one after the other -> what was put aside."""
        a, b = self.units.get(ua), self.units.get(ub)
        mine = {u: self.edits['units'][u] for u in (ua, ub) if u in self.edits['units'] and self.units.get(u, {}).get('ocr_edited')}
        if not mine or not a or not b:
            return {}
        ra, rb = unit_edits.raw_text(a), unit_edits.raw_text(b)
        if raw not in (ra + ' ' + rb, join_pair(ra, rb)[0] if ends_hyphen(ra) else None):
            return {}                                            # the lines lie into each other: carry places word by word
        ta, tb = a['text'], b['text']
        text = join_pair(ta, tb)[0] if ends_hyphen(ta) and ends_hyphen(ra) else ta + ' ' + tb
        new = {'base': unit_edits.text_hash({'text_raw': raw}), 'text': text, 'edited': max(e.get('edited', '') for e in mine.values())}
        off = len(raw) - len(rb)
        forward = list(mine.get(ua, {}).get('forward', [])) + [dict(f, offset=f['offset'] + off) for f in mine.get(ub, {}).get('forward', [])]
        if forward:
            new['forward'] = forward
        for u in mine:
            del self.edits['units'][u]
        self.edits['units'][uid] = new
        self.changed.add('edits')
        return {'edits': mine, 'edit': dict(new)}

    def take_adjustments(self, ids):
        """The adjustments made for the pieces (a size, a width) do not suit the whole: put aside, but for the first line's."""
        out = {}
        for k, bid in enumerate(ids):
            _, b = _find(self.doc, bid)
            if b is not None and RO.block_adjustment(self.overrides, b):
                out[bid] = self.overrides['blocks'].pop(bid)
                self.changed.add('overrides')
        return out

    def join_polish(self, ua, ub, uid, german):
        """One Polish text of two: it stands in until the whole paragraph is translated -> what was put aside."""
        units = (self.trans or {}).get('units', {})
        old = {u: units[u] for u in (ua, ub) if u and u in units}
        if not old:
            return {}
        aside, edits = {'translations': old}, {}
        for u, e in old.items():
            fp = TE.fingerprint(TE.german_of(u, units, self.doc))
            if fp in self.polish['edits']:
                edits[u] = fp
        parts = lambda pick: ' '.join(t for t in (str(pick(u) or '').strip() for u in (ua, ub) if u in old) if t)
        for u in old:
            del units[u]
        new = {k: v for k, v in old.get(ua, old.get(ub)).items() if k != 'flags'}
        units[uid] = dict(new, pl=parts(lambda u: old[u].get('pl')), source=german, old=True)
        self.changed.add('trans')
        if edits:
            text = parts(lambda u: self.polish['edits'][edits[u]]['pl'] if u in edits else old[u].get('pl'))
            aside['polish'] = {fp: self.polish['edits'].pop(fp) for fp in dict.fromkeys(edits.values())}
            aside['polished'] = {'fp': TE.set_edit(self.polish, german, uid, text), 'pl': text}
            self.changed.add('polish')
        return aside

    def give_back(self, aside, gone):
        """What was put aside when the pieces were joined.  ``gone``: the units the joined text had."""
        made = aside.get('edit')
        for u, e in list(self.edits['units'].items()):
            if made and e.get('base') == made['base'] and e.get('text') == made['text']:
                del self.edits['units'][u]
        put = lambda have, key, v: have.__setitem__(key if key not in have else key + '~stale', v)
        for u, e in aside.get('edits', {}).items():
            for k, x in list(self.edits['units'].items()):
                if k == u and x.get('base') != e.get('base'):    # the joined unit's own, changed since: carry places it
                    self.edits['units'][u + '~stale'] = self.edits['units'].pop(u)
            put(self.edits['units'], u, e)
            self.changed.add('edits')
        for bid, adj in aside.get('blocks', {}).items():
            self.overrides['blocks'][bid] = adj
            self.changed.add('overrides')
        made = aside.get('polished')
        if made and self.polish['edits'].get(made['fp'], {}).get('pl') == made['pl']:
            del self.polish['edits'][made['fp']]
        for fp, e in aside.get('polish', {}).items():
            self.polish['edits'].setdefault(fp, e)
            self.changed.add('polish')
        if aside.get('translations') and self.trans:
            units = self.trans['units']
            for u in gone:
                units.pop(u, None)
            for u, e in aside['translations'].items():
                while u in units:                                # numbers changed since: found again by its German text
                    u += '~'
                units[u] = e
            self.changed.add('trans')

    def save(self):
        p = self.project
        for key, path, data, write in (('edits', p.edits_file, self.edits, unit_edits.save_edits), ('polish', p.text_edits_file, self.polish, TE.save),
                                       ('overrides', p.overrides_file, self.overrides, RO.save), ('trans', p.translations_file, self.trans, _write)):
            if key in self.changed:
                write(path, data)
        self.changed.clear()


def _all_or_nothing(project, work):
    """Run ``work``; when it fails, every file it may have written is as before."""
    b = project.book_dir()
    files = [b / 'document.json', b / BASE, project.joins_file, project.edits_file, project.decisions_file, project.text_edits_file,
             project.text_edits_file.with_name('text_edits.json.bak'), project.overrides_file, project.translations_file,
             project.ocr_texts_file] + [project.files()[k] for k in ('corrected', 'review', 'corrections')]
    before = {f: f.read_bytes() if f.exists() else None for f in files}
    try:
        return work()
    except BaseException:
        for f, data in before.items():
            if data is None:
                f.unlink(missing_ok=True)
            elif not f.exists() or f.read_bytes() != data:
                f.write_bytes(data)
        raise


def _write_both(project, base, data):
    """The two documents and the joins file, from the document without joins.  -> (the new document, stale joins)"""
    f = project.book_dir() / 'document.json'
    doc = copy.deepcopy(base)
    stale = write_new(doc, base, f, data)
    if data['joins']:
        _write(project.joins_file, data)
    else:
        project.joins_file.unlink(missing_ok=True)
    return doc, stale


def write_new(doc, base, path, data):
    stale = apply(doc, data)
    if doc.get('joined_blocks'):
        _write(path.with_name(BASE), base, 2)
    else:
        path.with_name(BASE).unlink(missing_ok=True)
    _write(path, doc, 2)
    return stale


def join(project, bid, step):
    """Join block ``bid`` with the text block after (``step`` 1) or before (-1) it, in the whole project.
    -> ``{'block': the block that has the whole text, 'unit': its unit, 'with': the first words of the other piece}``."""
    now, base = _base(project)
    other = neighbour(now, bid, step)
    data = load(project.joins_file)
    a, b = (bid, other) if step > 0 else (other, bid)
    trial = copy.deepcopy(now)
    kept = join_blocks(trial, a, b)                              # refuses before anything is written
    uid = _find(trial, kept)[1]['unit_id']
    raw = next(u['text'] for u in trial['units'] if u['unit_id'] == uid)
    ua, ub = (_find(now, x)[1].get('unit_id') for x in (a, b))
    one_page = _find(now, a)[0] is _find(now, b)[0]
    words = _text(_find(now, other)[1]).split()

    def work():
        w = _Work(project)
        w.keep_texts()
        entry = {'a': note(now, a), 'b': note(now, b)}
        aside = {}
        if ua != ub:
            aside.update(w.join_edits(ua, ub, raw, uid))
        if one_page:
            blocks = w.take_adjustments((a, b))
            if blocks:
                aside['blocks'] = blocks
        w.save()
        data['joins'].append(entry)
        doc, stale = _write_both(project, base, data)
        if len(data['joins']) - 1 in stale:
            raise JoinError('The two blocks could not be joined.')
        _correct(project)
        if ua != ub:
            new = _read(project.files()['document']) if project.translation.get('source') == 'raw' else project.load_document()[0]
            aside.update(w.join_polish(ua, ub, uid, next(u['text'] for u in new['units'] if u['unit_id'] == uid)))
            w.save()
        if aside:
            entry['aside'] = aside
            _write(project.joins_file, data)
        return {'block': kept, 'unit': uid, 'with': ' '.join(words[:4]) + ('\u2026' if len(words) > 4 else '')}
    return _all_or_nothing(project, work)


def split(project, bid):
    """Take back the last join of block ``bid`` -> ``{'block': the block at its beginning}``."""
    now, base = _base(project)
    _, block = _find(now, bid)
    if block is None or not block.get('joined_by'):
        raise JoinError('This block was not joined by hand.')
    data = load(project.joins_file)
    n = max(block['joined_by'])
    if n >= len(data['joins']):
        raise JoinError('%s has changed: run the pipeline first (it can keep what is finished).' % project.joins_file.name)

    def work():
        w = _Work(project)
        w.keep_texts()
        entry = data['joins'].pop(n)
        w.give_back(entry.get('aside', {}), [block['unit_id']])
        w.save()
        doc, _ = _write_both(project, base, data)
        _correct(project)
        return {'block': _locate(doc, entry['a']) or bid}
    return _all_or_nothing(project, work)
