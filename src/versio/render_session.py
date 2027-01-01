#!/usr/bin/env python3
"""The render preview of a project (no GUI toolkit, testable alone).

``RenderSession`` is what the GUI's render window works with: the book's ``document.json``, the project's translation,
render settings (``project.json`` -> ``render``) and human adjustments (``review/render_overrides.json``).  It keeps
the layout plan of the whole book (``layout.make_plan``) and draws any page from it at any scale
(``render.draw_page``), finds the block under a point, and stores adjustments and settings.  Layout and drawing only
need numpy, Pillow and the fonts, so they run in the GUI process (in a worker thread); the full-resolution render of
the book is a subprocess (``project.render_command``).
"""
import json
import threading
import time
from pathlib import Path

import added
from carry import keep_copy
import evenscale
import figure_edits as FE
import layout as L
import render as R
import block_joins
import moves as MV
import render_overrides as RO
import text_edits as TE
import unitmatch
from project import FONT_KEYS, ProjectError, _font_path, check_render, heading_sizes
from typeset import Fonts, font_set

CHECK_KINDS = ('collision', 'overflow', 'drift', 'blank', 'loose', 'tight', 'caption', 'note')
FIXED_KEYS = ('size_scale', 'tracking_em', 'word_space', 'anchor', 'max_width', 'max_height')


def settings_for_layout(r):
    """``project.json`` render settings -> ``layout.make_plan`` settings."""
    tr = str(r.get('tracking', 'auto')).strip()
    ind = str(r.get('paragraph_indent', '')).strip()
    return {'tracking': None if tr in ('', 'auto') else float(tr), 'size_scale': float(r.get('size_scale', 1.0)),
            'word_space': float(r.get('word_space', 1.0)), 'paragraph_indent_em': float(ind) if ind else None,
            'fitting': r.get('fitting') or 'both', 'added_pages': r.get('added_pages') or 'book'}


class RenderSession:
    def __init__(self, project):
        self.project = project
        self.doc = self.trans = self.plan = None
        self.trans_machine = None                  # translations.json as the translation wrote it
        self.text_edits = TE.empty()               # human corrections over it (review/text_edits.json)
        self.orphans = []                          # edits whose German no longer matches a unit
        self.edited = []                           # units with a human correction
        self.overrides = RO.empty()
        self.stale = []
        self.renumbered, self.untranslated = {}, []
        self.carried = []                          # adjustments moved to their block after a page was read again
        self.doc_pipeline = None                   # document.json as the pipeline wrote it
        self.figure_edits = FE.empty()             # illustrations removed / turned into text (review/figure_edits.json)
        self.figure_stale = []
        self.ink, self.ink_info = None, {}
        self._fonts, self._fonts_key, self._ink_key = None, None, None
        self.timings = {}
        self.lock = threading.RLock()          # layout and drawing run in worker threads: one at a time

    # ------------------------------------------------------------ loading
    def load(self):
        """Read the document, the translation and the adjustments.  Raises ProjectError when one is missing."""
        with self.lock:
            return self._load()

    def _load(self):
        p = self.project
        doc_file = p.book_dir() / 'document.json'
        if not doc_file.exists():
            raise ProjectError('no document.json yet in %s: run the pipeline first' % p.book_dir())
        if not p.translations_file.exists():
            raise ProjectError('no translation yet (%s): run the translation first' % p.translations_file)
        self.doc_pipeline = json.loads(doc_file.read_text(encoding='utf-8'))
        self.doc_pipeline['_dir'] = str(doc_file.parent)
        try:
            self.figure_edits = FE.load(p.figure_edits_file)
        except ValueError as e:
            raise ProjectError(str(e))
        self._apply_figure_edits()
        self.trans_machine = json.loads(p.translations_file.read_text(encoding='utf-8'))
        if not isinstance(self.trans_machine.get('units'), dict):
            raise ProjectError('%s has no "units"' % p.translations_file)
        self._align()
        try:
            self.text_edits = TE.load(p.text_edits_file)
        except ValueError as e:
            raise ProjectError(str(e))
        self._apply_text_edits()
        try:
            self.overrides = RO.load(p.overrides_file)
        except ValueError as e:
            raise ProjectError(str(e))
        self._follow_blocks()
        self.plan = None
        return self

    def _follow_blocks(self):
        """Adjustments of pages read again go to the block they were made for (``RO.carry``); a dated copy of the file is kept."""
        path, before = self.project.overrides_file, json.dumps(self.overrides)
        self.carried = RO.carry(self.doc, self.overrides)
        if self.carried and not self.project.finished:
            keep_copy(path)
        RO.remember(self.doc, self.overrides)
        if json.dumps(self.overrides) != before and not self.project.finished:
            RO.save(path, self.overrides)

    def _save_overrides(self, trial):
        RO.remember(self.doc, trial)
        RO.save(self.project.overrides_file, trial)
        self.overrides = trial

    # ------------------------------------------------------------ fonts, ink, layout
    @property
    def settings(self):
        return self.project.render_settings

    def fonts(self):
        r = self.settings
        specs = tuple(str(_font_path(str(r.get(k) or '').strip(), self.project.root)) if str(r.get(k) or '').strip() else None
                      for k in FONT_KEYS)
        key = specs + (font_set(r.get('font_set'), self.doc_pipeline),)
        if key != self._fonts_key or self._fonts is None:
            self._fonts = Fonts(*specs[:4], face=key[-1], f3=specs[4], f4=specs[5])
            self._fonts_key = key
        try:
            self._fonts.set_heading_scale(heading_sizes(r))
        except ProjectError:
            pass                                        # a bad value is refused when the settings are saved
        return self._fonts

    def _ink(self, fonts):
        spec = str(self.settings.get('ink', 'auto')).strip()
        if spec != 'auto':
            self.ink_info = {}
            return tuple(int(v) for v in spec.split(','))
        key = tuple(sorted(fonts.paths.items()))
        if key != self._ink_key or self.ink is None:
            from typecolour import match_ink
            ink, self.ink_info = match_ink(self.doc, fonts)
            self.ink = tuple(ink or R.measure_ink(self.doc) or R.INK)
            self._ink_key = key
        return self.ink

    def relayout(self):
        """Lay out the whole book with the current settings and adjustments -> the plan (also kept in ``plan``)."""
        with self.lock:
            return self._relayout()

    def _relayout(self):
        t0 = time.time()
        fonts = self.fonts()
        st = settings_for_layout(self.settings)
        st['blocks'], st['pages'], self.stale = RO.resolve(self.doc, self.overrides)
        plan = L.make_plan(self.doc, self.trans, fonts, st)
        t1 = time.time()
        plan['ink'] = list(self._ink(fonts))
        plan['report']['ink'] = plan['ink']
        self.timings = {'layout': t1 - t0, 'ink': time.time() - t1}
        self.plan = plan
        return plan

    def draw(self, pi, scale=None):
        """(rebuilt, original) images of page index ``pi`` at ``scale`` output px per working px (None: working size)."""
        with self.lock:
            if self.plan is None:
                self._relayout()
            r = self.settings
            return R.draw_page(self.doc, self.plan, pi, self.fonts(), r.get('background', 'paper'), tuple(self.plan['ink']),
                               'work', scale or 1.0, position=r.get('page_position') or 'original')

    def draw_added(self, pi, nth, scale=None):
        """The ``nth`` page added for text of page ``pi`` that has no place on it (``added.of``), as a picture."""
        with self.lock:
            return added.draw(self.doc, self.plan, added.of(self.plan, pi, nth), self.fonts(), self.plan['ink'], scale or 1.0,
                              self.settings.get('page_position') or 'original')

    def shift(self, pi, nth=0):
        """Where the rebuilt page puts page ``pi``'s content: (dx, dy) working px (0, 0 unless the page position is
        'centered').  ``nth``: that added page of it."""
        if nth:
            return added.frame(self.doc, added.of(self.plan, pi, nth), self.settings.get('page_position') or 'original')[:2]
        dx, dy, _, _ = R.page_frame(self.doc, pi, self.settings.get('page_position') or 'original', self.plan)
        return dx, dy

    def page_size(self, pi, nth=0):
        """(width, height) of the rebuilt page in working px, as ``draw`` and ``draw_added`` make it."""
        position = self.settings.get('page_position') or 'original'
        if nth:
            return added.frame(self.doc, added.of(self.plan, pi, nth), position)[2:]
        sheet = added.instead(self.plan, pi)
        return added.frame(self.doc, sheet, position)[2:] if sheet else R.page_frame(self.doc, pi, position, self.plan)[2:]

    # ------------------------------------------------------------ what the window shows
    def page_count(self):
        return len(self.doc['pages']) if self.doc else 0

    def page_label(self, pi, nth=0):
        p = self.doc['pages'][pi]
        sheet = added.of(self.plan, pi, nth)
        if sheet:
            return ('%s+ %s' % (p['page'], sheet['side'])).strip()
        return '%s%s' % (p['page'], (' ' + p['side']) if p.get('side') else '')

    def checks_for(self, pi):
        no = self.doc['pages'][pi]['page']
        return [c for c in (self.plan or {}).get('report', {}).get('checks', []) if c['page'] == no]

    def page_rows(self):
        """One row per page of the book as it is bound (``added.in_order``): page, side, body lines used / slots, size factor,
        letter-spacing change, check counts.  An added page (``nth`` > 0) has the number of the page its text comes from with a
        plus sign, and that page's fit; the checks stay with the page itself."""
        rows = []
        for pi, nth in added.in_order(self.plan, len(self.doc['pages'])):
            page = self.doc['pages'][pi]
            body = self.plan['pages'][pi].get('body') if self.plan else None
            counts = {k: 0 for k in CHECK_KINDS}
            sheet = added.of(self.plan, pi, nth)
            for c in self.checks_for(pi) if not sheet else ():
                counts[c['kind']] = counts.get(c['kind'], 0) + 1
            rows.append({'index': pi, 'nth': nth, 'page': '%s+' % page['page'] if sheet else page['page'],
                         'side': sheet['side'] if sheet else page.get('side', ''),
                         'lines': str(len(sheet['lines'])) if sheet else '%d/%d' % (body['used'], body['slots']) if body else '',
                         'size': body['size_factor'] if body else None, 'track': body['track_delta_em'] if body else None,
                         'adjusted': self.page_adjustment(pi) != {}, 'checks': counts})
        return rows

    def block_at(self, pi, x, y, rebuilt=False):
        """The text block or illustration (id) under the working-pixel point (x, y) of page ``pi``: the smallest one
        containing it (an illustration removed by hand can be selected too, to restore it).  ``rebuilt``: a point of the rebuilt
        page: there the text that is drawn under it counts first, as it can stand away from its place in the original (a
        paragraph that flows, a moved block)."""
        if rebuilt and (bid := self._drawn_at(pi, x, y)):
            return bid
        hits = []
        for b in self.doc['pages'][pi]['blocks']:
            x1, y1, x2, y2 = MV.shifted(b['bbox'], self.moved(pi, b['block_id'])) if rebuilt else b['bbox']
            if b['kind'] in ('text', 'figure', 'removed') and x1 - 3 <= x <= x2 + 3 and y1 - 3 <= y <= y2 + 3:
                hits.append(b)
        if not hits:
            return None
        return min(hits, key=lambda b: (b['bbox'][2] - b['bbox'][0]) * (b['bbox'][3] - b['bbox'][1]))['block_id']

    def lines_on(self, pi, nth=0):
        """The typeset lines of page ``pi``, or of its ``nth`` added page."""
        sheet = added.of(self.plan, pi, nth)
        return sheet['lines'] if sheet else self.plan['pages'][pi]['lines']

    def added_at(self, pi, nth, x, y):
        """(block, page index) of the text under a point of an added page - the block of page ``pi`` when the text has one there,
        else its first one in the book - or (None, None)."""
        for ln in self.lines_on(pi, nth):
            x1, y1, x2, y2 = L.line_box(ln, self.plan['ratios'])
            if x1 - 3 <= x <= x2 + 3 and y1 - 3 <= y <= y2 + 3:
                for k in [pi] + list(range(len(self.doc['pages']))):
                    b = next((b for b in self.doc['pages'][k]['blocks'] if b.get('unit_id') == ln['unit']), None)
                    if b:
                        return b['block_id'], k
        return None, None

    def _drawn_at(self, pi, x, y):
        """The block of page ``pi`` whose translation is drawn at a point of the rebuilt page, or None (nothing there, or the
        end of a paragraph that has no block on this page)."""
        size = lambda b: (b[2] - b[0]) * (b[3] - b[1])
        hits, seen = [], set()
        for b in self.doc['pages'][pi]['blocks'] if self.plan else ():
            uid = b.get('unit_id')
            if uid and uid not in seen:
                seen.add(uid)
                hits += [(size(g), uid) for g in self.landed_boxes(pi, b['block_id'])
                         if g[0] - 3 <= x <= g[2] + 3 and g[1] - 3 <= y <= g[3] + 3]
        if not hits:
            return None
        # a paragraph in two columns has two blocks: the nearer one
        away = lambda b: max(b['bbox'][0] - x, x - b['bbox'][2], 0) + max(b['bbox'][1] - y, y - b['bbox'][3], 0)
        return min((b for b in self.doc['pages'][pi]['blocks'] if b.get('unit_id') == min(hits)[1]), key=away)['block_id']

    def landed_boxes(self, pi, bid, nth=0):
        """Where the translation of block ``bid``'s unit is drawn on page ``pi``: boxes (working px) around its lines,
        one per run of lines in one column.  Body text flows, so this can be lines away from the block's place in the
        original (or nowhere on this page).  ``nth``: on that added page of page ``pi``."""
        b = self.block(pi, bid)
        uid = b.get('unit_id') if b else None
        if not uid or not self.plan:
            return []
        lines = sorted((ln for ln in self.lines_on(pi, nth) if ln['unit'] == uid), key=lambda ln: ln['baseline'])
        out = []
        if lines and lines[0].get('turn'):                # up or down the page: its lines stand side by side
            boxes = [L.line_box(ln, self.plan['ratios']) for ln in lines]
            return [[f(b[k] for b in boxes) for k, f in enumerate((min, min, max, max))]]
        for ln in lines:
            x1, y1, x2, y2 = L.line_box(ln, self.plan['ratios'])
            if out:
                g = out[-1]
                same_col = min(x2, g[2]) - max(x1, g[0]) > 0.3 * min(x2 - x1, g[2] - g[0])
                if same_col and y1 - g[3] < 1.5 * ln['size']:
                    out[-1] = [min(g[0], x1), min(g[1], y1), max(g[2], x2), max(g[3], y2)]
                    continue
            out.append([x1, y1, x2, y2])
        return out

    def landed_note(self, pi, bid, nth=0):
        """One line for the Block tab: where the block's translation is drawn on this page against the original."""
        b = self.block(pi, bid)
        if nth:
            return 'Drawn on this added page' if self.landed_boxes(pi, bid, nth) else 'Not drawn on this added page'
        boxes = self.landed_boxes(pi, bid)
        if not boxes:
            return 'Not drawn on this page (the text before it pushed it on; frame: its place in the original)'
        if b.get('turn'):
            return 'Runs %s the page, at its place in the original' % b['turn']
        pitch = (b.get('typography') or {}).get('line_pitch_px') or 20.0
        first = min(ln['baseline'] for ln in self.plan['pages'][pi]['lines'] if ln['unit'] == b['unit_id'])
        orig = (b.get('lines') or [{'bbox': b['bbox']}])[0]['bbox'][3]
        k = int(round((first - orig) / pitch))
        if k == 0:
            return 'Drawn at its place in the original'
        return 'Drawn %d line(s) %s than in the original' % (
            abs(k), 'lower' if k > 0 else 'higher')

    def frames(self, pi, bid):
        """The frame(s) of a block on the rebuilt page: the area its text may use when a size was set by hand, else the lines of its
        text; for a text that is not on this page its place in the original."""
        area = self.area(pi, bid)
        b = self.block(pi, bid)
        return [area] if area else self.landed_boxes(pi, bid) or ([MV.shifted(b['bbox'], self.moved(pi, bid))] if b else [])

    def below(self, pi, bid):
        """(what, px) of the nearest thing under the frame of a block: 'the illustration s1-ill-1', 'the text s1-reg-4', 'the foot of
        the sheet'."""
        page = self.doc['pages'][pi]
        x1, y1, x2, y2 = self.frames(pi, bid)[-1]
        found = []
        for o in page['blocks']:
            if o['block_id'] == bid or o['kind'] == 'removed' or o['block_id'] in self.plan['pages'][pi].get('dropped', ()):
                continue
            boxes = self.landed_boxes(pi, o['block_id']) if o.get('unit_id') and o['block_id'] not in self.plan['pages'][pi]['keep'] else \
                [MV.shifted(o['bbox'], self.moved(pi, o['block_id']))]
            what = {'figure': 'the illustration'}.get(o['kind'], 'the page number' if o.get('role') == 'page_mark' else 'the text' if
                                                      o['kind'] == 'text' else 'the printed piece')
            found += [('%s %s' % (what, o['block_id']), box[1] - y2) for box in boxes
                      if min(x2, box[2]) - max(x1, box[0]) > 1 and box[1] > y1 + 0.5 * (y2 - y1)]
        found.append(('the foot of the sheet', (page.get('height') or 1e9) - y2))
        what, gap = min(found, key=lambda f: f[1])
        return what, max(0, int(round(gap)))

    def stopped(self, pi, bid):
        """What keeps a block from getting the size or the lines asked for, in one sentence, or ''."""
        info = self.block_info(pi, bid)
        rep = (info or {}).get('report') or {}
        if not rep or info['body'] or rep.get('page_index', pi) != pi:
            return ''
        out, room = [], rep.get('room', rep.get('capacity', 0))
        if rep.get('asked', 0) > rep.get('capacity', 0):
            out.append('Room for %d of the %d lines asked for' % (rep['capacity'], rep['asked']))
        elif rep.get('lines', 0) > room and ('room' in rep or info['framed']):
            out.append('The text needs %d lines, there is room for %d' % (rep['lines'], room))
        if rep.get('shrink', 1.0) < 0.995 and info['adjustment']:
            asked = info['adjustment'].get('size_scale', 1.0)
            out.append('Size %.2f instead of %.2f, so that the text fits' % (asked * rep['shrink'], asked))
        if not out:
            return ''
        return '%s: %s is %d px below. Move that down (Move tab), or make this block wider.' % ((' '.join(o + '.' for o in out)[:-1],) + self.below(pi, bid))

    def block(self, pi, bid):
        return next((b for b in self.doc['pages'][pi]['blocks'] if b['block_id'] == bid), None)

    def block_info(self, pi, bid):
        """What the window shows about a block: role, unit, how it is set, its adjustment, the Polish text."""
        b = self.block(pi, bid)
        if b is None:
            return None
        pp = self.plan['pages'][pi] if self.plan else {}
        if b['kind'] in ('figure', 'removed'):
            return {'block': bid, 'role': b.get('role'), 'unit': None, 'figure': b['kind'],
                    'state': 'removed by hand (not drawn)' if b['kind'] == 'removed' else 'illustration (scan pixels)',
                    'body': False, 'framed': False, 'report': None, 'adjustment': {}, 'text': '', 'edited': False, 'lines_here': 0}
        uid = b.get('unit_id')
        unit = next((u for u in (self.plan or {}).get('report', {}).get('units', []) if u['unit'] == uid), None)
        body = unit is not None and unit.get('kind') == 'body'
        framed = unit is not None and unit.get('kind') == 'framed'
        state = 'kept (original pixels)' if bid in pp.get('keep', []) else \
            'dropped (scan noise)' if bid in pp.get('dropped', []) else \
            'body text' if body else 'body text in a frame of its own' if framed else ('set in its frame' if unit else 'not translated')
        if b.get('from_figure') and uid not in self.trans['units']:
            state = 'turned into text by hand; not translated yet (pixels kept): translate this page'
        role = 'heading' if unit is not None and unit.get('kind') == 'heading' else b.get('role')      # layout.with_headings
        return {'block': bid, 'role': role, 'unit': uid, 'state': state, 'body': body, 'framed': framed, 'report': unit,
                'figure': 'text' if b.get('from_figure') else None, 'joined': bool(b.get('joined_by')),
                'adjustment': self.block_adjustment(bid),
                'text': (self.trans['units'].get(uid) or {}).get('pl', '') if uid else '',
                'edited': bool((self.trans['units'].get(uid) or {}).get('edited')) if uid else False,
                'machine': self.has_machine(uid) if uid else False,
                'lines_here': sum(1 for ln in pp.get('lines', []) if ln.get('block') == bid)}

    # ------------------------------------------------------------ blocks joined by hand
    def join(self, bid, step):
        """Join block ``bid`` with the text block after (1) or before (-1) it, in the whole project (``block_joins.py``), then read and lay
        out the book again.  ``block_joins.JoinError``: they cannot be joined, nothing was changed."""
        return self._blocks_changed(lambda: block_joins.join(self.project, bid, step))

    def split(self, bid):
        """Take back the last join of block ``bid``; likewise."""
        return self._blocks_changed(lambda: block_joins.split(self.project, bid))

    def _blocks_changed(self, change):
        with self.lock:                        # nothing may be saved from the old state in between
            result = change()
            self._load()
            self._relayout()
            return result

    # ------------------------------------------------------------ human text corrections
    def _align(self):
        """Spreads read again since the translation: every text to the block it belongs to (``unitmatch``).  ``self.untranslated``:
        the units that have no translation of their own; their blocks show the original."""
        self.trans_machine, self.renumbered, self.untranslated = unitmatch.align(self.doc, self.trans_machine, self.doc_pipeline.get('_dir'))

    def _apply_text_edits(self):
        TE.follow(self.text_edits, self.trans_machine, self.doc)
        self.trans, self.edited, self.orphans = TE.apply(self.trans_machine, self.text_edits, self.doc)

    def text_of(self, uid):
        """(German, Polish as rendered, machine Polish, edited?) of a unit."""
        u = self.trans['units'].get(uid) or {}
        return (TE.german_of(uid, self.trans_machine['units'], self.doc), u.get('pl', ''),
                u.get('pl_machine', u.get('pl', '')), bool(u.get('edited')))

    def set_text(self, uid, pl):
        """Store a human correction of unit ``uid`` (the machine text again: the edit is removed) and save
        ``review/text_edits.json``.  -> warnings of the translation checks (``text_edits.warnings``)."""
        with self.lock:
            german, _, machine, _ = self.text_of(uid)
            if not german:
                raise ValueError('unit %s has no German text to attach the correction to' % uid)
            trial = json.loads(json.dumps(self.text_edits))
            TE.set_edit(trial, german, uid, pl, machine)
            TE.save(self.project.text_edits_file, trial)
            self.text_edits = trial
            self._apply_text_edits()
            self.plan = None
        return TE.warnings(pl)

    def has_machine(self, uid):
        """True when the translation (translations.json) has a text for unit ``uid``."""
        return bool(((self.trans_machine or {}).get('units', {}).get(uid) or {}).get('pl', '').strip())

    def translate_unit(self, uid, timeout=None):
        """Send one unit to the model the usual way (``translate.py --only``, the project's translation settings; the
        other units are kept), then read the translation again.  Runs in a worker thread.  Raises ProjectError with the
        end of translate.py's output when it fails."""
        import subprocess
        cmd = self.project.translate_command(units=[uid])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        tail = '\n'.join((r.stdout + r.stderr).strip().splitlines()[-6:])
        if r.returncode != 0:
            raise ProjectError('translate.py failed (exit %d):\n%s' % (r.returncode, tail))
        with self.lock:
            self.trans_machine = json.loads(self.project.translations_file.read_text(encoding='utf-8'))
            self._align()
            self._apply_text_edits()
            self.plan = None
        if not self.has_machine(uid):
            raise ProjectError('the model gave no translation for %s:\n%s' % (uid, tail))
        return self.trans['units'][uid]['pl']

    def revert_text(self, uid):
        _, _, machine, _ = self.text_of(uid)
        self.set_text(uid, machine)

    def remove_orphan(self, fp):
        with self.lock:
            trial = json.loads(json.dumps(self.text_edits))
            TE.remove(trial, fp)
            TE.save(self.project.text_edits_file, trial)
            self.text_edits = trial
            self._apply_text_edits()

    # ------------------------------------------------------------ adjustments
    def block_adjustment(self, bid):
        if bid not in self.overrides['blocks']:
            return {}
        b = next((b for p in self.doc['pages'] for b in p['blocks'] if b['block_id'] == bid), None)
        return RO.block_adjustment(self.overrides, b) if b else {}

    def page_adjustment(self, pi):
        return RO.page_adjustment(self.overrides, self.doc['pages'][pi])

    def set_block(self, pi, bid, **adj):
        """Set adjustments of a block (None removes a key) and save ``review/render_overrides.json``.  Raises ValueError
        for a bad value; nothing is changed then."""
        trial = json.loads(json.dumps(self.overrides))
        RO.set_block(trial, self.block(pi, bid), **adj)
        self._save_overrides(trial)

    def clear_block(self, pi, bid):
        """Back to the automatic setting (a move stays: the Move tab has its own way back)."""
        self.set_block(pi, bid, **{k: None for k in self.block_adjustment(bid) if k not in ('dx', 'dy')})

    # ------------------------------------------------------------ blocks moved by hand (moves.py)
    def moved(self, pi, bid):
        """(dx, dy) by which a block stands off its place on the rebuilt page."""
        if self.plan is None:
            return 0.0, 0.0
        b = self.block(pi, bid)
        flow = self.plan.get('flow_units', ())
        if b and b.get('unit_id') and b['unit_id'] in flow:
            bid = MV.flow_owners(self.doc['pages'][pi], {b['unit_id']})[b['unit_id']]
        return MV.offset(self.plan['pages'][pi], bid)

    def area(self, pi, bid):
        """The area [x1, y1, x2, y2] on the rebuilt page of a block whose size was set by hand, or None."""
        b = self.block(pi, bid)
        unit = next((u for u in (self.plan or {}).get('report', {}).get('units', []) if b and u['unit'] == b.get('unit_id')), {})
        if not unit.get('area') or unit.get('page_index') != pi:
            return None
        return MV.shifted(unit['area'], self.moved(pi, bid))

    def move_items(self, pi):
        return MV.items(self.doc, self.plan, pi, lambda ln: L.line_box(ln, self.plan['ratios'])) if self.plan else []

    def saved_moves(self, pi, ids):
        """{item id: (dx, dy) as saved}."""
        page = self.page_adjustment(pi)
        out = {}
        for i in ids:
            a = {'dx': page.get('body_dx'), 'dy': page.get('body_dy')} if i == MV.BODY else self.block_adjustment(i)
            out[i] = (a.get('dx') or 0, a.get('dy') or 0)
        return out

    def set_moves(self, pi, moves):
        """Save where items stand: {item id: (dx, dy) from their own place}.  Raises ValueError; nothing is changed then."""
        trial = json.loads(json.dumps(self.overrides))
        for i, (dx, dy) in moves.items():
            dx, dy = round(dx, 1) or None, round(dy, 1) or None
            if i == MV.BODY:
                RO.set_page(trial, self.doc['pages'][pi], body_dx=dx, body_dy=dy)
            else:
                RO.set_block(trial, self.block(pi, i), dx=dx, dy=dy)
        self._save_overrides(trial)

    def place(self):
        """Put the blocks of the finished layout where they are saved to be, and check it again.  -> the pages that changed."""
        with self.lock:
            blocks, pages, self.stale = RO.resolve(self.doc, self.overrides)
            changed = MV.place(self.doc, self.plan, blocks, pages)
            if changed:
                rep = self.plan['report']
                rep['checks'], rep['check_summary'] = L.check_plan(self.doc, self.plan)
            return changed

    def text_waits(self, pi):
        """Has something the running text of the page goes round been moved since the layout was made?  (The text itself and its notes
        in place are moved by ``place`` alone; for the lines to make way the book has to be laid out again.)"""
        if self.plan is None or not self.plan['pages'][pi].get('body'):
            return False
        laid, flow = self.plan['settings'].get('blocks', {}), set(self.plan.get('flow_units', ()))
        at = lambda a: (a.get('dx') or 0, a.get('dy') or 0)
        return any(at(laid.get(b['block_id'], {})) != at(self.block_adjustment(b['block_id'])) for b in self.doc['pages'][pi]['blocks']
                   if b.get('unit_id') not in flow)

    def set_page(self, pi, **adj):
        trial = json.loads(json.dumps(self.overrides))
        RO.set_page(trial, self.doc['pages'][pi], **adj)
        self._save_overrides(trial)

    def clear_page(self, pi):
        """Back to the automatic fit (``section_end`` stays: it has its own switch)."""
        self.set_page(pi, size_factor=None, track_delta_em=None)

    # ------------------------------------------------------------ illustrations (figure_edits.py)
    def _apply_figure_edits(self):
        doc = json.loads(json.dumps(self.doc_pipeline))
        self.figure_edits = FE.follow(doc, self.figure_edits)          # stored with the next decision
        self.figure_stale = FE.apply(doc, self.figure_edits)['stale']
        evenscale.even_out(doc)
        self.doc = doc

    def _store_figures(self, trial):
        FE.save(self.project.figure_edits_file, trial)
        self.figure_edits = trial
        self._apply_figure_edits()
        if self.trans_machine is not None:
            self._apply_text_edits()
        self.plan = None

    def pipeline_figure(self, pi, bid):
        """The illustration as stage 1 found it (also when it is removed or turned into text now)."""
        return next((b for b in self.doc_pipeline['pages'][pi]['blocks'] if b['block_id'] == bid), None)

    def figure_text(self, bid):
        """(role, text) a human gave an illustration turned into text, or None."""
        e = self.figure_edits['figures'].get(bid)
        if not e or e.get('action') != 'text':
            return None
        return e['role'], '\n'.join(ln['text'] for ln in e['lines'])

    def figure_turn(self, bid):
        """The direction of an illustration turned into text that runs up or down the page, or None."""
        return (self.figure_edits['figures'].get(bid) or {}).get('turn')

    def remove_figure(self, pi, bid):
        with self.lock:
            trial = json.loads(json.dumps(self.figure_edits))
            FE.set_remove(trial, self.doc_pipeline['pages'][pi], self.pipeline_figure(pi, bid))
            self._store_figures(trial)

    def figure_to_text(self, pi, bid, role, text, ocr_lines=None):
        """Raises ValueError (nothing changed) for an empty text or a bad role."""
        with self.lock:
            trial = json.loads(json.dumps(self.figure_edits))
            old = self.figure_edits['figures'].get(bid) or {}
            if ocr_lines is None and old.get('turn'):          # changed again: it still runs up or down the page
                ocr_lines = [dict(ln, turn=old['turn']) for ln in old['lines']]
            FE.set_text(trial, self.doc_pipeline['pages'][pi], self.pipeline_figure(pi, bid), role, text, ocr_lines)
            self._store_figures(trial)

    def restore_figure(self, pi, bid):
        with self.lock:
            trial = json.loads(json.dumps(self.figure_edits))
            FE.clear(trial, bid)
            self._store_figures(trial)

    def figure_crop(self, pi, bid, pad=6):
        """The scan's pixels of an illustration's area (working pixels; PIL image)."""
        from PIL import Image
        page = self.doc_pipeline['pages'][pi]
        img = Image.open(Path(self.doc_pipeline['_dir']) / page['image']).convert('RGB')
        x1, y1, x2, y2 = [int(round(v)) for v in self.pipeline_figure(pi, bid)['bbox']]
        return img.crop((max(0, x1 - pad), max(0, y1 - pad), x2 + pad, y2 + pad))

    def ocr_figure(self, pi, bid):
        """One-off OCR of an illustration's area -> [{'text', 'bbox'}] (lines, working pixels)."""
        page = self.doc_pipeline['pages'][pi]
        return FE.ocr_region(self.doc_pipeline, page, self.pipeline_figure(pi, bid),
                             lang=self.project.ocr_lang(), upscale=float(self.project.params.get('ocr_scale') or 2.0))

    # ------------------------------------------------------------ book settings
    def save_settings(self, new):
        """Validate and store book render settings in ``project.json``.  Raises ProjectError (nothing changed)."""
        r = dict(self.settings)
        r.update(new)
        check_render(r, self.project.root)
        self.project.render_settings.update(r)
        self.project.save()
        self.settings_changed()

    def settings_changed(self):
        """The settings in ``project`` are other ones now: laid out with them the next time."""
        self._fonts = None                            # fonts or ink may have changed
        self.plan = None


def output_files(project):
    """The files of the last full render (for the window's "show" button): (folder, [page PNGs], pdf or None)."""
    d = Path(project.render_dir)
    if not d.exists():
        return d, [], None
    pdf = sorted(d.glob('*.pdf'))
    return d, sorted(d.glob('page_*.png')), (pdf[0] if pdf else None)
