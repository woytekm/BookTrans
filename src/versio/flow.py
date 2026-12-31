"""Where the running text and what stands between it goes: every column is gone down once.

A page is a list of **items** in reading order: paragraphs that start on it, and **blocks**, things with a height of their own that
stand between paragraphs (a heading with its ornament, two short texts on one line).  Each follows the one above at the
gap it was printed with; a longer paragraph moves what follows down, a shorter one lets it come up.  Pictures, captions, page numbers
and notes are **obstacles**: they stay, and the lines go round or past them.

A paragraph that does not end on its page goes on on the next.  Before that, a page may be set a little closer or smaller
(``layout.page_fits``, the setting ``fitting``), and a few lines more than printed may stand at its foot when the sheet is free there.  What still has no
place on its page, and may not go on on the next because a heading or another chapter begins there, is the page's **excess**.
"""
import re

import numpy as np

import added
import first_letter
import footnotes
import layout as L
import moves
from typeset import is_blank, text_of, typeset

GAP_MIN = 0.2          # a space above a paragraph smaller than this part of a line is the unevenness of the scan
CLOSER = (1.0, 0.5)    # on a page that is too full, the spaces between paragraphs and headings are this part of the printed ones
MORE_LINES = 2.2       # the lines a full page may be longer than printed (a page that ends short: down to the usual foot)
SET_APART = 3          # what stands more lines than this below the text above it stays where it was printed
REST_MIN = 3           # the fewest lines of a paragraph that go on on the next page when it ended on this one in print
KEEP_WITH = 2          # lines of text that stay under a heading
COST_CLOSER = 30       # a page with closer spaces
COST_MORE = 3          # a line below the printed foot
COST_DEEP = 30         # ... where the last paragraph goes on on the next page anyway
COST_REST = 60         # the last few lines (up to SHORT_REST) of a paragraph on the next page that ended on this one in print
SHORT_REST = 5
COST_NOTE = 60         # the mark of a note goes to the next page, the note stays
COST_FAR = 100         # a heading that has to go past a picture


def _across(ln, mine, col, to):
    """x of a line in the column ``to`` of another page: as far from its edges as in its own column ``col``."""
    left = max(min(m['x'] for m in mine) - col[0], 0.0)
    right = max(col[1] - max(m['x'] + m['width'] for m in mine), 0.0)
    wider = (to[1] - to[0]) - (col[1] - col[0])
    return round(ln['x'] - col[0] + to[0] + wider * (left / (left + right) if left + right else 0.0), 2)


def _hits(a1, a2, b1, b2):
    return min(a2, b2) - max(a1, b1) > 0


class Page:
    """The columns of one page of the book, and what stands in them."""

    def __init__(self, flow, pi, bl):
        page, ids = flow.doc['pages'][pi], flow.body_ids
        self.pi, self.page = pi, page
        self.cols, ci = L.columns_of(bl, page['layout'].get('columns') or [])
        bl.sort(key=lambda b: (ci[b['block_id']], b['bbox'][1]))
        self.lines, self.pitch = self._printed(bl, ci)
        self.steps = self._steps()
        self.ok = bool(self.lines)
        if not self.ok:
            return
        gone = flow.plan_pages[pi].get('dropped', ())
        solid = [o for o in L.solid_blocks(page) if o['block_id'] not in ids and o['block_id'] not in gone]
        groups = self._groups(flow, bl, ci, solid)
        self.blocks = [g for g in groups if g['ids']]
        inside = {i for g in self.blocks for i in g['ids']}
        self.items = self._items(flow, bl, ci)
        self.ahead, self.goes_on_at = self._ahead(flow, bl)
        self.top = [min([ln['top'] for ln in self.lines if ln['col'] == c] + [g['top'] for g in self.blocks if g['col'] == c], default=None)
                    for c in range(len(self.cols))]
        self.foot = [max([ln['top'] for ln in self.lines if ln['col'] == c], default=None) for c in range(len(self.cols))]
        self.last = max(c for c, f in enumerate(self.foot) if f is not None)
        self.limit, self.deep = list(self.foot), list(self.foot)
        self._obstacles(flow, solid, inside)
        self._rows = {}

    # -- what was printed
    def _printed(self, bl, ci):
        """The printed lines of the running text [{block, top, col}], on an even grid, and their pitch."""
        real, steps = {}, []
        for b in bl:
            x1, x2 = self.cols[ci[b['block_id']]]
            real[b['block_id']] = [ln for ln in b.get('lines') or [] if not L._junk_line(ln, x2 - x1)]
            steps += [d for d in np.diff([ln['bbox'][1] for ln in real[b['block_id']]]) if 5 < d < 80]
        pp = [b['typography'].get('line_pitch_px') for b in bl if b['typography'].get('line_pitch_px')]
        usual = float(np.median(steps)) if steps else float(np.median(pp)) if pp else 22.0
        out = []
        for b in bl:
            mine = real[b['block_id']]
            if not mine and b.get('lines'):
                continue
            own = [d for d in np.diff([ln['bbox'][1] for ln in mine]) if 5 < d < 80]
            pitch = float(np.median(own)) if own else usual
            if abs(pitch - usual) > 0.15 * usual:
                pitch = usual
            out += [{'block': b['block_id'], 'top': t, 'pitch': pitch, 'col': ci[b['block_id']]} for t in L.line_tops(b, pitch, mine or None)]
        out.sort(key=lambda s: (s['col'], s['top']))
        kept = []
        for s in out:                                       # a region read twice, or two texts on one line: one line
            if not kept or kept[-1]['col'] != s['col'] or s['top'] - kept[-1]['top'] >= 0.5 * s['pitch']:
                kept.append(s)
        full = []
        for s in kept:                                      # a line missing inside a paragraph (two read as one)
            p = full[-1] if full else None
            if p and p['block'] == s['block'] and p['col'] == s['col']:
                step = s['top'] - p['top']
                n = int(round(step / s['pitch']))
                if 2 <= n <= 3 and abs(step - n * s['pitch']) <= 0.35 * s['pitch']:
                    full += [dict(p, top=p['top'] + step * k / n) for k in range(1, n)]
            full.append(s)
        full = L._even_grid(full, usual)
        near = [b['top'] - a['top'] for a, b in zip(full, full[1:]) if a['col'] == b['col'] and 0.5 * usual < b['top'] - a['top'] < 1.15 * usual]
        return full, float(np.median(near)) if near else usual

    def _steps(self):
        """{block: its own line distance}, where it differs from the page's."""
        out = {}
        for b in {ln['block'] for ln in self.lines}:
            tops = [ln['top'] for ln in self.lines if ln['block'] == b]
            own = [d for d in np.diff(tops) if 0.5 * self.pitch < d < 1.5 * self.pitch]
            step = float(np.median(own)) if len(own) >= 2 else self.pitch
            if 0.03 * self.pitch < abs(step - self.pitch) < 0.2 * self.pitch:
                out[b] = step
        return out

    def step(self, block):
        return self.steps.get(block, self.pitch)

    def _groups(self, flow, bl, ci, solid):
        """The blocks that move with the text: {ids, col, top, foot (printed), high (as set)}."""
        heads = flow.heads(self.page, bl, self.cols, ci)
        found = [{'members': [h], 'col': c} for c, _, h in heads]
        found += [{'members': row, 'col': self._col(row)} for row in flow.rows.get(self.pi, ())]
        taken = {m['block_id'] for g in found for m in g['members']}
        for o in solid:                                     # an ornament or rule right above or under a heading goes with it
            if o['kind'] != 'graphic' or o.get('role') == 'page_mark' or o['block_id'] in taken:
                continue
            for g in found:
                x1, y1, x2, y2 = self._box(g['members'])
                apart = max(y1 - o['bbox'][3], o['bbox'][1] - y2)
                a, b = min(y2, o['bbox'][3]), max(y1, o['bbox'][1])
                text_between = any(ln['col'] == g['col'] and a - 2 < ln['top'] + 0.4 * self.pitch < b + 2 for ln in self.lines)
                if apart < 2 * self.pitch and not text_between and _hits(x1, x2, o['bbox'][0], o['bbox'][2]):
                    g['members'].append(o)
                    taken.add(o['block_id'])
                    break
        for o in solid:                                     # a printed piece kept as it is, alone on its line: like a heading
            x1, y1, x2, y2 = o['bbox']
            if o['kind'] == 'figure' or o.get('role') in ('page_mark', 'caption', 'footnote_or_footer') or o['block_id'] in taken \
                    or o['kind'] == 'text' and o.get('unit_id') or y2 - y1 > 3 * self.pitch:
                continue
            c = self._col([o])
            mine = [ln['top'] for ln in self.lines if ln['col'] == c]
            near = any(p['block_id'] != o['block_id'] and p['bbox'][1] < y2 + 0.5 * self.pitch and p['bbox'][3] > y1 - 0.5 * self.pitch for p in solid)
            inside = any(a['unit_id'] == b['unit_id'] and a['bbox'][1] < y1 and b['bbox'][3] > y2 for a in bl for b in bl)      # a line of a paragraph
            if mine and min(mine) < y1 < max(mine) and not near and not inside and self._alone(c, o['bbox']) and x1 >= self.cols[c][0] - 2 * self.pitch \
                    and x2 <= self.cols[c][1] + 2 * self.pitch:
                found.append({'members': [o], 'col': c})
                taken.add(o['block_id'])
        found.sort(key=lambda g: (g['col'], self._box(g['members'])[1]))
        out = []
        for g in found:
            box = self._box(g['members'])
            grown = max([flow.grown(self.pi, m) for m in g['members']] + [0.0])
            if out and out[-1]['col'] == g['col'] and box[1] < out[-1]['foot'] + 0.3 * self.pitch:      # one unit of two headings
                p = out[-1]
                p['ids'] += [m['block_id'] for m in g['members']]
                p['foot'], p['grown'] = max(p['foot'], box[3]), max(p['grown'], grown)
                continue
            out.append({'ids': [m['block_id'] for m in g['members']], 'col': g['col'], 'top': float(box[1]), 'foot': float(box[3]),
                        'x1': box[0], 'x2': box[2], 'grown': grown,
                        'beside': any(o['block_id'] not in taken and _hits(box[1], box[3], o['bbox'][1], o['bbox'][3]) and
                                      _hits(*self.cols[g['col']], o['bbox'][0], o['bbox'][2]) for o in solid)})
        return out

    def _alone(self, c, box):
        """No printed line of column ``c`` stands beside ``box``."""
        return not any(ln['col'] == c and _hits(ln['top'] + 0.15 * self.pitch, ln['top'] + 0.65 * self.pitch, box[1], box[3]) for ln in self.lines)

    @staticmethod
    def _box(members):
        return (min(m['bbox'][0] for m in members), min(m['bbox'][1] for m in members), max(m['bbox'][2] for m in members),
                max(m['bbox'][3] for m in members))

    def _col(self, members):
        x1, _, x2, _ = self._box(members)
        return max(range(len(self.cols)), key=lambda c: L._overlap(x1, x2, *self.cols[c]))

    def _items(self, flow, bl, ci):
        """Paragraphs that start here and blocks, in reading order, each with the printed space above (``gap``, over normal leading)."""
        marks, seen = [], set()
        first = {}
        for k, ln in enumerate(self.lines):
            first.setdefault(ln['block'], k)
        for b in bl:
            u = b['unit_id']
            if u not in seen and flow.start.get(u) == self.pi:
                k = first.get(b['block_id'])
                marks.append((ci[b['block_id']], self.lines[k]['top'] if k is not None else b['bbox'][1], 1, {'unit': u, 'line': k}))
            seen.add(u)
        marks += [(g['col'], g['top'], 0, g) for g in self.blocks]
        out = []
        for c, y, text, it in sorted(marks, key=lambda m: m[:3]):
            above = [ln['top'] + self.step(ln['block']) for ln in self.lines if ln['col'] == c and ln['top'] < y - 0.4 * self.pitch]
            over = [g['foot'] for g in self.blocks if g['col'] == c and g is not it and g['foot'] <= y + 0.4 * self.pitch and g['top'] < y]
            at = max(above + over, default=None)
            gap = 0.0 if at is None else y - at
            if text and not (over and at == max(over)) and gap < GAP_MIN * self.pitch:
                gap = 0.0
            out.append(dict(it, col=c, gap=max(0.0, gap), first=at is None, y=y))
        return out

    def _ahead(self, flow, bl):
        """The headings printed above the text that goes on from the page before (a title under a picture, and below it the rest of the
        paragraph): they stay above it.  -> (items, (column, top) of the first line of that text or None)"""
        of = {b['block_id']: b['unit_id'] for b in bl}
        first = min(self.lines, key=lambda ln: (ln['col'], ln['top']))
        if flow.start.get(of.get(first['block']), self.pi) >= self.pi:
            return [], None
        at = (first['col'], first['top'])
        ahead = [it for it in self.items if 'ids' in it and (it['col'], it['top']) < at]
        return ahead, at if ahead else None

    # -- what is in the way
    def _obstacles(self, flow, solid, inside):
        self.stay = []                                      # (x1, y1, x2, y2, where the text goes on below, nothing beside it)
        p, page = self.pitch, self.page
        notes = {b['block_id'] for b in solid if b.get('role') == 'footnote_or_footer'}
        for o in solid:
            if o['block_id'] in inside:
                continue
            box, grown = o['bbox'], flow.grown(self.pi, o)
            x1, y1, x2, y2 = box
            under = min((ln['top'] for ln in self.lines if ln['top'] >= y2 - 0.3 * p and _hits(x1, x2, *self.cols[ln['col']])), default=None)
            on = under if under is not None and under - y2 < 2.5 * p else y2 + 0.3 * p
            floor = flow.floors.get((self.pi, o['block_id']))
            on = max(on + grown, floor or 0.0)
            alone = any(self._alone(c, box) for c, col in enumerate(self.cols) if _hits(x1, x2, *col))
            to = L.standing(o, flow.settings)               # moved by hand: the text leaves its new place free
            dx, dy = to[0] - x1, to[1] - y1
            if abs(dy) > 0.5 * p:
                on = y2 + grown + 0.3 * p
            self.stay.append((x1 + dx, y1 + dy, x2 + dx, max(y2 + grown, floor or 0.0) + dy, on + dy, alone))
        c, high = self.last, page.get('height') or 1e9
        x1, x2 = self.cols[c]
        foot = self.foot[c]
        size = flow.size0
        below = []
        for o in solid:
            y = L.standing(o, flow.settings)[1]
            if o['block_id'] in inside or o['bbox'][1] < foot + 0.5 * p or not (_hits(x1, x2, o['bbox'][0], o['bbox'][2]) or o.get('role') == 'page_mark'):
                continue
            if o['block_id'] in notes:
                y += self._note_room(solid, notes) - (footnotes.SPACE + 0.1) * p
            below.append(y - 0.3 * p)
        room = min(below + [0.97 * high]) - size            # the lowest place of a line
        more = sum(g['grown'] for g in self.blocks if g['col'] == c) + sum(max(0.0, flow.floors.get((self.pi, o['block_id']), 0.0) - foot) for o in solid)
        want = max(flow.usual_foot or 0.0, foot + MORE_LINES * p) + more
        self.limit[c] = max(foot, min(room, foot + more))    # the lowest line, and the lowest one on a page that is too full
        self.deep[c] = max(foot, min(room, want))
        ends = [it for it in self.items if it['col'] == c][-1:]
        if ends and 'ids' in ends[0]:                       # a heading at the foot: the text above it has the room down to it
            self.limit[c] = max(self.limit[c], ends[0]['foot'] + ends[0]['grown'] - p)
            self.deep[c] = max(self.limit[c], self.deep[c], min(room, self.limit[c] + MORE_LINES * p))

    def _note_room(self, solid, notes):
        """How far the notes of the page can move down."""
        mine = [o['bbox'] for o in solid if o['block_id'] in notes]
        foot = max(b[3] for b in mine)
        under = [o['bbox'][1] for o in solid if o['block_id'] not in notes and o['bbox'][1] > foot]
        return max(0.0, min(min(under + [0.97 * (self.page.get('height') or 1e9)]) - footnotes.CLEAR * self.pitch - foot, footnotes.SPACE * self.pitch))

    def row(self, c, y, pitch=None):
        """The place of a line at ``y`` or, when something is in the way, below it: (top, left, right)."""
        p, (left, right) = pitch or self.pitch, self.cols[c]
        side = max(6.0, 0.5 * p)
        for _ in range(60):
            x1, x2, on = left, right, None
            for ox1, oy1, ox2, oy2, below, alone in self.stay:
                if (y < below - 0.5 or not alone) and _hits(y + 0.05 * p, y + 0.87 * p, oy1, oy2) and _hits(x1, x2, ox1, ox2):
                    a, b = (max(x1, ox2 + side), x2) if (ox1 + ox2) / 2 < (x1 + x2) / 2 else (x1, min(x2, ox1 - side))
                    x1, x2 = a, b
                    if alone or x2 - x1 < 0.25 * (right - left):
                        on = max(below, oy2 - 0.1 * p, y + 1)
                        break
            if on is None:
                return y, x1, x2
            y = on
        return y, left, right

    def rows(self, c, y, pitch=None, deep=False):
        """Every place for a line from (column ``c``, ``y``) to the end of the page: [(top, left, right, column)]."""
        pitch = pitch or self.pitch
        key, limit = (c, round(y, 1), round(pitch, 2), deep), self.deep if deep else self.limit
        if key not in self._rows:
            out, at = [], y
            for k in range(c, len(self.cols)):
                if limit[k] is None:
                    continue
                at = y if k == c else self.top[k]
                while len(out) < 500:
                    t, x1, x2 = self.row(k, at, pitch)
                    if t > limit[k] + 0.2 * self.pitch:
                        break
                    out.append((t, x1, x2, k))
                    at = t + pitch
            self._rows[key] = out
        return self._rows[key]


class Flow:
    """The running text of the book, page by page."""

    def __init__(self, doc, tr, fonts, settings, chains, body_units, ratios, report, kind, plan_pages, feet=None, floors=None, framed=None,
                 rows=None):
        """``kind``: ``layout.body_type`` of the book.  ``plan_pages``: holds the lines of the headings, captions and notes already.
        ``feet`` {(page index, block): foot}: blocks a human made higher.  ``floors`` {(page index, block): y}: captions that reach
        into the text below; it starts there.  ``framed``: units set apart by ``layout._framed_unit``: here their lines only keep the
        room.  ``rows`` {page index: [[block, ...]]}: short texts side by side on one line."""
        self.doc, self.tr, self.fonts, self.settings, self.chains = doc, tr, fonts, settings, chains
        self.ratios, self.report, self.framed, self.plan_pages = ratios, report, framed or {}, plan_pages
        self.feet, self.floors, self.rows = feet or {}, floors or {}, rows or {}
        self.size0, self.track_em, self.indent = kind
        self.held = {u for u in self.framed if len(chains[u]) == 1}
        self.body_ids = {b['block_id'] for u in body_units for _, b in chains[u]}
        self.start = {u: chains[u][0][0] for u in body_units}
        self._rooms, self.added = {}, []
        self.usual_foot = None
        per_page = {}
        for u in body_units:
            for pi, b in chains[u]:
                per_page.setdefault(pi, []).append(b)
        ends = [max(L.line_tops(b)[-1] for b in bl) for bl in per_page.values()]
        if len(ends) >= 3:
            self.usual_foot = float(np.percentile(ends, 80))
        self.pages = {pi: p for pi, bl in sorted(per_page.items()) for p in (Page(self, pi, bl),) if p.ok}
        self.order = sorted(self.pages)
        rank = {it['unit']: (pi, k) for pi, p in self.pages.items() for k, it in enumerate(p.items) if 'unit' in it}
        self.units = sorted(body_units, key=lambda u: rank.get(u, (self.start[u], 1e9)))
        self.orig_carry = {}                                # lines of the paragraph that crosses out of a page in the original
        for u in body_units:
            fr = chains[u]
            for k, (pi, _) in enumerate(fr):
                later = sum(b['line_count'] for pj, b in fr[k + 1:] if pj > pi)
                if later:
                    self.orig_carry[pi] = later
        self.caps = {}
        self._heights()
        self.indents = {u: L.paragraph_indent(chains[u], settings, self.indent, self.size0) for u in body_units}
        self.cands = L.page_fits(settings)
        self.flowing = settings['fitting'] == 'overflow' and settings.get('added_pages') != 'none'     # headings go on on the next page with their text
        self.goes_on = {pi: self._goes_on(pi) for pi in self.order}
        self.notes = {pi: self._notes(pi) for pi in self.order}
        self._cache = fonts.typeset_cache
        if len(self._cache) > L.TYPESET_KEEP:
            self._cache.clear()

    # -- the pages
    def _goes_on(self, pi):
        """May text of page ``pi`` go on on the next one?  Where the original does it, and where the next page starts with running
        text; not where a chapter or only a line or two under a picture begins there."""
        k = self.order.index(pi) + 1
        if self.settings.get('added_pages') == 'none' and k < len(self.order) or self._cross(pi):
            return True
        if k == len(self.order):
            return False
        p = self.pages[self.order[k]]
        if self.flowing and (self.settings.get('added_pages') or 'book') == 'book' and len(p.lines) >= 3 and \
                p.pi <= added.last_of_spread(self.doc['pages'], pi):
            return True                                     # an added spread stands after the right page: the left one's text would be read too late
        return len(p.lines) >= 3 and 'unit' in (p.items or [{'unit': 0}])[0]

    def _notes(self, pi):
        """{mark: unit} of the notes at the foot of page ``pi`` whose mark is found once in the text of the page."""
        page, out = self.doc['pages'][pi], {}
        for b in page['blocks']:
            text = self.tr.get(b.get('unit_id'), {}).get('pl') if b.get('role') == 'footnote_or_footer' else None
            mark = footnotes.mark_of(text) if text else None
            if mark:
                out[mark] = b['unit_id']
        texts = {b['unit_id'] for b in page['blocks'] if b['block_id'] in self.body_ids}
        found = [m for u in texts for m in footnotes.marks_in(self.tr[u]['pl'])] if out else []
        return {m: u for m, u in out.items() if found.count(m) == 1}

    def heads(self, page, bl, cols, ci):
        """The headings of a page that part its text: [(column, top, block)].  Not one: a picture number under a picture taken
        for a heading, a run-in heading beside its text, a line inside a paragraph, a heading across several columns with text
        above it."""
        out = []
        for h in page['blocks']:
            if h['kind'] != 'text' or h['role'] != 'heading' or h.get('unit_id') not in self.chains or h['unit_id'] not in self.tr:
                continue
            x1, y1, x2, y2 = h['bbox']
            if re.match(r'\s*\d', h.get('text') or '') and L._caption_figure(page, h):
                continue
            if any(L._overlap(y1, y2, b['bbox'][1], b['bbox'][3]) > 0.3 * (y2 - y1) and
                   (b['bbox'][1] < y1 and b['bbox'][3] > y2 or not _hits(x1, x2, b['bbox'][0], b['bbox'][2])) for b in bl):
                continue
            over = [c for c, col in enumerate(cols) if _hits(x1, x2, *col)]
            if cols and not over or len(over) > 1 and any(b['bbox'][1] < y1 for b in bl):
                continue
            if any(a['unit_id'] == b['unit_id'] and a['bbox'][1] < y1 < b['bbox'][1] for a in bl for b in bl):
                continue                                    # a paragraph runs on past it
            out.append((over[0] if over else 0, y1, h))
        return out

    def grown(self, pi, block):
        """How much lower than printed the foot of a block set in its own place is."""
        bid, foot = block['block_id'], block['bbox'][3]
        high = max(0.0, self.feet.get((pi, bid), foot) - foot)
        mine = [ln for ln in self.plan_pages[pi]['lines'] if ln['block'] == bid]
        if block['kind'] != 'text' or not mine or (pi, bid) in self.floors:
            return high
        low = max(L.line_box(ln, self.ratios)[3] for ln in mine)
        return max(high, low - foot if low - foot > 0.4 * mine[0]['size'] else 0.0)

    def _heights(self):
        """Paragraphs whose height was set by hand (``max_height``)."""
        for pi, p in self.pages.items():
            for b in p.page['blocks']:
                high = self.settings['blocks'].get(b['block_id'], {}).get('max_height') if b['block_id'] in self.body_ids else None
                if not high:
                    continue
                more = L.lines_of_height(b, high) - (b.get('line_count') or 1)
                c = p.last
                fr = self.chains[b['unit_id']]
                if len(fr) > 1 and p.lines[-1]['block'] == b['block_id']:       # it goes on on the next page: more or fewer of its lines here
                    p.foot[c] = max(p.top[c], min(p.foot[c] + more * p.pitch, max(p.foot[c], self._free(p))))
                    p.limit[c] = p.deep[c] = p.foot[c] if more < 0 else max(p.limit[c], p.foot[c])
                elif len(fr) == 1 and more > 0:                                 # what stands below stays on the page
                    room = max(0, int((self._free(p) - p.foot[c]) / p.pitch + 0.2))
                    self.caps[b['unit_id']] = (b.get('line_count') or 1) + min(more, room)
                    p.limit[c] = max(p.limit[c], p.foot[c] + min(more, room) * p.pitch)
                    p.deep[c] = max(p.deep[c], p.limit[c])
                p._rows = {}

    def _free(self, p):
        """The lowest place for a line on page ``p`` when a human asks for more room."""
        c = p.last
        x1, x2 = p.cols[c]
        below = [y1 for ox1, y1, ox2, _, _, _ in p.stay if y1 > p.foot[c] + 0.5 * p.pitch and _hits(x1, x2, ox1, ox2)]
        return min(below + [0.97 * (p.page.get('height') or 1e9)]) - 0.3 * p.pitch - self.size0

    # -- one paragraph
    def _typeset(self, text, size, track, widths, indent):
        end = len(widths)                                   # equal widths at the end count once: one entry wherever the text starts
        while end > 1 and widths[end - 2] == widths[end - 1]:
            end -= 1
        widths = widths[:end]
        key = (text, round(size, 3), round(track, 3), widths, round(indent, 2), self.settings['word_space'])
        if key not in self._cache:
            M = L.M
            font = self.fonts.get('regular', size * M)
            wf = lambda n: (widths[n] if n < len(widths) else widths[-1]) * M
            self._cache[key] = typeset(text, font, None, indent * M, True, space_factor=self.settings['word_space'], track=track * M, widths=wf,
                                       fonts_for=lambda st: self.fonts.get(st, size * M), uniform=len(widths) == 1, same_from=len(widths) - 1)
        return self._cache[key]

    def _stand_in(self, uid, p, y, size, track):
        """(lines that keep the room of a paragraph with a frame of its own, lines the sheet has room for)."""
        own = next((b for q, b in self.chains[uid] if q == p.pi), None) or next(b for b in p.page['blocks'] if b['block_id'] == p.lines[0]['block'])
        key = (uid, p.pi, round(y, 1), round(size, 3), round(track, 3))
        if key not in self._rooms:
            self._rooms[key] = self.framed[uid](uid, (size, track / size, self.indent), at=(p.pi, own['block_id'], y))
        tall, free, grid, asked = self._rooms[key]
        if asked:
            count = max(min(asked[0], self.caps.get(uid, asked[0])), min(asked))
        else:
            count = max(1, int(np.ceil((tall - 0.2 * grid) / grid)))
        return '\n'.join('x' * count), free

    # -- one page
    def simulate(self, pi, cand, carry, pending, prev=None, closer=1.0, deep=False):
        """Set page ``pi``: the rest of a paragraph from the page before (``carry``), then what starts here.
        ``closer``: part of the spaces between paragraphs that stays; ``deep``: lines may stand below the printed foot.
        -> (cost, placed, new carry, started units, stats)."""
        f, dtrack, vis = cand
        p = self.pages[pi]
        size, lead = self.size0 * f, min(1.0, f)            # smaller type: the lines stand closer, too
        pitch = p.pitch * lead
        own = {b['unit_id']: b['block_id'] for b in reversed(p.page['blocks']) if b['block_id'] in self.body_ids}
        track = max(0.0, self.track_em + dtrack) * size
        k_next = self.order.index(pi) + 1
        nxt = self.pages[self.order[k_next]] if k_next < len(self.order) else None
        after = tuple(round(x2 - x1, 2) for _, x1, x2, _ in (nxt or p).rows(0, (nxt or p).top[0] if (nxt or p).top[0] is not None else 0.0)) \
            or (round(p.cols[-1][1] - p.cols[-1][0], 2),)
        queue = carry.get('queue') or [dict(carry, rest=True)] if carry else []
        waiting = {it.get('unit') for it in queue if not it.get('rest')}
        gone = [u for u in pending if self.start[u] < pi and u not in waiting]      # left over from a page before
        ahead = p.ahead if queue else []
        todo = ahead + queue + [{'unit': u, 'gap': 0.0, 'col': 0, 'late': True} for u in gone] + [it for it in p.items if not any(it is a for a in ahead)]
        here, cross = set(pending), self._cross(pi)
        ends_here = nxt is None or self.closes_section(pi) or not self.goes_on[pi]
        c = next(k for k, t in enumerate(p.top) if t is not None)
        y, blank_col = p.top[c], True                       # the next line; nothing set in this column yet
        placed, shift, started, moved = [], {}, [], []
        flows = self.flowing and not ends_here
        cost, breaks, used, new_carry, orphan, stopped, excess, tail = 0.0, 0, 0, None, None, False, [], []
        for n, it in enumerate(todo):
            if 'ids' in it and self.flowing:                # no room for it and two lines of its text: on the next page, or an added one
                at = self._place(p, c, y + (0.0 if blank_col else it['gap'] * closer), it) if it.get('moved') else \
                    max(it['top'], y + (it['gap'] * closer if not it['first'] else pitch)) if not blank_col and it['col'] == c else it['top']
                full = at + it['foot'] - it['top'] + it['grown'] + KEEP_WITH * pitch > (p.deep if deep else p.limit)[c] + 1.2 * pitch
                if full and it.get('moved') and c < p.last and p.top[c + 1] is not None:
                    c, blank_col = c + 1, True
                    at, full = self._place(p, c, p.top[c], it), False
                if full and (it.get('moved') or at > it['top'] + 0.5 * pitch) and (placed or moved):
                    if flows and self._can_move(p, todo[n:], here):
                        new_carry = self._queue(p, todo[n:], here)
                    else:
                        tail = [g for g in todo[n:] if 'ids' in g or g.get('rest') or g['unit'] in here]
                        started += [g['unit'] for g in tail if 'unit' in g and not g.get('rest')]
                        cost += L.COST_OVERFLOW * (1 + self._much(tail))
                    stopped = True
                    break
                if it.get('moved'):
                    moved.append((it, at, c))
                    y, blank_col = at + it['foot'] - it['top'] + it['grown'], False
                    continue
            if 'ids' in it:                                 # a heading: under the text above, or where it was printed
                if it['col'] != c or blank_col:
                    lower = it['col'] < c
                    c = max(c, it['col'])
                    at = it['top'] if it['first'] or not lower and blank_col and not placed else min(it['top'], (p.top[c] or 0) + it['gap'] + it['y'] - it['top'])
                    if lower:
                        cost += L.COST_OVERFLOW
                else:
                    at = y + it['gap'] * closer if not it['first'] else max(it['top'], y + pitch)
                if it['gap'] > SET_APART * p.pitch and y + 0.5 * pitch <= it['top'] and it['col'] == c:
                    at = it['top']
                if it['beside']:                            # printed beside a picture: it stays with it
                    at = max(at, it['top'])
                high = it['foot'] - it['top'] + it['grown']
                for x1, y1, x2, y2, _, _ in p.stay:         # not onto a picture; one printed under it stays under it
                    if _hits(it['x1'], it['x2'], x1, x2) and _hits(at, at + high, y1, y2) and not _hits(it['top'], it['foot'], y1, y2):
                        if it['top'] >= y1:
                            at = max(at, y2 + 0.3 * pitch)
                        cost += COST_FAR
                    elif _hits(it['x1'], it['x2'], x1, x2) and it['top'] >= y2 > at:
                        at = max(at, min(it['top'], y2 + 0.3 * pitch))
                dy = at - it['top']
                if abs(dy) > 0.02 * pitch:
                    for b in it['ids']:
                        shift[b] = dy
                    cost += L.COST_HEAD_MOVE * abs(dy) / pitch if not it['first'] else L.COST_ABOVE_HEAD * abs(dy) / pitch
                y, blank_col = at + high, False
                continue
            uid = it['unit']
            if not it.get('rest') and uid not in here:
                continue
            pitch = (p.step(own[uid]) if uid in own else p.pitch) * lead
            if stopped:
                break
            text = it['text'] if it.get('rest') else self.tr[uid]['pl'].strip()
            fresh = not it.get('rest')
            below = y
            if ahead and n == len(ahead) and not fresh and p.goes_on_at[0] == c:      # as far below the heading as it was printed
                y = self._under_heading(p, y, ahead[-1], closer)
            if fresh and not blank_col:
                apart = it['gap'] > SET_APART * p.pitch and y + 0.5 * pitch <= it['y'] and it['col'] == c
                y = it['y'] if apart and closer == 1.0 else y + it['gap'] * (closer if it['gap'] > 0.5 * pitch else 1.0)
            letter = first_letter.make(self.chains[uid], text, self.settings, self.fonts, self.ratios, size, pitch, self.size0) \
                if fresh and uid not in self.framed else None
            if letter and letter['lines'] == 1 and not blank_col:                    # a raised one needs its room under the text above
                y = max(y, below + letter['high'] - self.ratios['regular']['asc'] * size + 0.3 * pitch)
            rows = p.rows(c, y, pitch, deep)
            later = [g for g in todo[n + 1:] if 'ids' in g and g['col'] >= c and not g.get('moved')]     # headings that need their place below
            if later and later[0]['col'] == p.last and rows and not self.flowing:
                need_below = sum(g['foot'] - g['top'] + g['grown'] + g['gap'] * CLOSER[-1] for g in later)
                if 'unit' in todo[-1]:
                    need_below += KEEP_WITH * pitch
                rows = [r for r in rows if r[3] < p.last or r[0] + pitch + need_below <= (p.deep if deep else p.limit)[p.last] + 1.2 * pitch]
            widths = tuple(round(x2 - x1, 2) for _, x1, x2, _ in rows) + after
            free = 0
            if uid in self.framed and fresh and rows:
                text, free = self._stand_in(uid, p, rows[0][0], size, track)
            if letter:                                      # a large first letter: the lines beside it are shorter
                beside = [w - letter['width'] if i < letter['lines'] else w for i, w in enumerate(widths)]
                letter = letter if min(beside) > 0.25 * (p.cols[c][1] - p.cols[c][0]) else None
            if letter:
                lines, _ = self._typeset(letter['rest'], size, track, tuple(round(w, 2) for w in beside), letter['indent'])
            else:
                lines, _ = self._typeset(text, size, track, widths, self.indents[uid] if fresh else 0.0)
            need = [L.line_need(ln, size, pitch) for ln in lines]
            room = len(rows)
            while sum(need) > room and is_blank(lines[-1]):  # empty lines typed at the end stay behind at a page's foot
                lines, need = lines[:-1], need[:-1]
            if uid in self.held and room > 0 and sum(need) > room:
                cost += L.COST_OVERFLOW * max(0, sum(need) - max(room, free))
                lines, need = lines[:room], need[:room]
            rec = {'unit': uid, 'fresh': fresh, 'letter': letter}
            if sum(need) <= room:
                cut = len(lines)
            else:
                cut = got = 0
                while cut < len(lines) and got + need[cut] <= room:
                    got += need[cut]
                    cut += 1
                above = sum(not is_blank(ln) for ln in lines[:cut])
                if not above:
                    cut = 0
                elif fresh and above == 1:
                    cut, breaks, orphan = 0, breaks + 1, uid
                elif len(lines) - cut == 1 and cut >= 2:
                    cut, breaks = cut - 1, breaks + 1
                if cut and uid not in cross and 0 < len(lines) - cut < REST_MIN and cut >= 2 * REST_MIN:
                    cut = len(lines) - REST_MIN
            if letter and cut and room < letter['lines'] or letter and cut < len(lines) and sum(need[:cut]) < letter['lines']:
                cut, breaks, orphan = 0, breaks + 1, uid    # the letter is not parted from the lines beside it
            if cut:
                placed.append((rec, lines[:cut], need[:cut], rows))
                i = sum(need[:cut])
                used += i
                t, _, _, c = rows[i - 1]
                y, blank_col = t + pitch, False
                if letter:
                    y = max(y, rows[0][0] + letter['lines'] * pitch)
                if fresh:
                    started.append(uid)
            if cut < len(lines):
                rest = cut
                while rest < len(lines) - 1 and is_blank(lines[rest]):
                    rest += 1
                left = {'unit': uid, 'text': text_of(lines[rest:]) if cut or not fresh else text, 'fresh': bool(fresh and not cut), 'lines': len(lines) - rest}
                behind = [g for g in todo[n + 1:] if 'ids' in g]
                if behind and flows and self._can_move(p, todo[n:], here):
                    new_carry = self._queue(p, [dict(it, text=left['text'], rest=True) if not left['fresh'] else it] + todo[n + 1:], here, left['lines'])
                    stopped = True
                    break
                later = later or [g for g in behind if g.get('moved')]
                if later and self.settings.get('added_pages') != 'none':      # it may not go past the heading: all of the rest goes on a page of its own
                    tail = [left] + [g for g in todo[n + 1:] if 'ids' in g or g['unit'] in here]
                    started += [g['unit'] for g in tail if 'unit' in g and g['unit'] not in started and (g is not left or not cut)]
                    cost += L.COST_OVERFLOW * (left['lines'] + 1 + (self._much(tail[1:]) if self.flowing else 0))
                    stopped = True
                    break
                if later:
                    excess.append(left)
                    if fresh and not cut:
                        started.append(uid)
                    cost += L.COST_OVERFLOW * left['lines']
                    continue
                elif fresh and not cut and ends_here:
                    cost += L.COST_OVERFLOW * left['lines']
                if cut or not fresh:
                    new_carry = {'unit': uid, 'text': left['text'], 'lines': left['lines']}
                stopped = True
        items = [it['unit'] for it in todo if 'unit' in it and not it.get('rest') and it['unit'] in here]
        delayed = sum(1 for u in items if u not in started and u != orphan)
        last = [r for _, ls, need, rows in placed for r in [rows[sum(need) - 1]]]
        end = max(((r[3], r[0]) for r in last), default=(0, p.top[0] or 0.0))
        foot = p.foot[p.last]
        if end[0] == p.last or not stopped:
            low = end[1] if end[0] == p.last else p.top[p.last] - pitch
            if y - pitch > low and c == p.last:
                low = y - pitch
        else:
            low = foot
        blank = max(0, int(round((foot - low) / pitch))) if new_carry is None and not stopped else 0
        more = max(0, int(round((low - foot) / pitch)))
        carried = new_carry['lines'] if new_carry else 0
        crossing = self.orig_carry.get(pi, 0)
        change = (L.COST_CHANGE[0] * abs(f - prev[0]) + L.COST_CHANGE[1] * abs(dtrack - prev[1])) if prev else 0.0
        cost += (vis + change + L.COST_DELAY * delayed + L.COST_BLANK * blank + L.COST_BREAK * breaks + L.COST_CARRY * max(0, carried - crossing)
                 + (L.COST_OVERFLOW * carried if ends_here else 0) + (COST_DEEP if crossing else COST_MORE) * more
                 + (COST_REST if carried and new_carry['unit'] not in cross and carried <= SHORT_REST else 0)
                 + (COST_CLOSER if closer < 1.0 else 0)
                 + (COST_NOTE * sum(m in self.notes[pi] for m in footnotes.marks_in(new_carry['text'])) if carried and self.notes[pi] else 0))
        stats = {'size': size, 'track': track, 'size_factor': f, 'track_delta_em': dtrack, 'used': used, 'slots': len(p.lines), 'blank': blank,
                 'delayed': delayed, 'breaks': breaks, 'shift': shift, 'excess': excess, 'closer': closer, 'tail': tail, 'moved': moved}
        return cost, placed, new_carry, started, stats

    @staticmethod
    def _under_heading(p, y, head, closer):
        """The first line of the text that goes on from the page before, below the heading printed above it, which now ends at ``y``."""
        gap = max(0.0, p.goes_on_at[1] - head['foot']) if head['col'] == p.goes_on_at[0] else 0.0
        if closer == 1.0 and gap > SET_APART * p.pitch:
            return max(y, p.goes_on_at[1])
        return y + gap * (closer if gap > 0.5 * p.pitch else 1.0)

    # -- headings that go on on the next page (``fitting`` 'overflow')
    @staticmethod
    def _place(p, c, y, it):
        """The first place from ``y`` down where a moved heading has nothing in its way."""
        high, (x1, x2) = it['foot'] - it['top'], p.cols[c]
        for _ in range(60):
            on = [below for ox1, oy1, ox2, oy2, below, _ in p.stay if _hits(y, y + high, oy1, oy2) and _hits(x1, x2, ox1, ox2) and below > y]
            if not on:
                break
            y = max(on)
        return y

    def _can_move(self, p, items, here):
        """Not when a heading has an ornament or a kept piece of the scan with it, or a text has a frame of its own."""
        lines = {ln['block'] for ln in self.plan_pages[p.pi]['lines']}
        return all(it.get('moved') or set(it['ids']) <= lines if 'ids' in it else it['unit'] not in self.framed for it in items
                   if 'ids' in it or it.get('rest') or it['unit'] in here)

    def _much(self, items):
        """About how many lines the texts of ``items`` have."""
        return sum(len(it.get('text') or self.tr[it['unit']]['pl']) for it in items if 'unit' in it) / 65

    def _queue(self, p, items, here, lines=0):
        """A carry with everything that goes on on the next page, in order: texts, and headings with their page and column."""
        out = []
        for it in items:
            if 'ids' in it:
                out.append(it if it.get('moved') else dict(it, moved=True, source=p.pi, edges=p.cols[it['col']], first=False, beside=False, col=0))
            elif it.get('rest') or it['unit'] in here:
                out.append(dict(it, col=0, y=0.0, gap=0.0 if it.get('rest') else it['gap']))
        first = out[0]
        return {'unit': first.get('unit'), 'text': first.get('text', ''), 'lines': lines, 'queue': out}

    def _take(self, it):
        """The set lines of a moved heading, taken off the page it was printed on."""
        pp = self.plan_pages[it['source']]
        mine = [ln for ln in pp['lines'] if ln['block'] in it['ids']]
        pp['lines'] = [ln for ln in pp['lines'] if ln['block'] not in it['ids']]
        return mine

    def _cross(self, pi):
        """The units that go on after page ``pi`` in the original."""
        return {b['unit_id'] for b in self.pages[pi].page['blocks'] if b['block_id'] in self.body_ids and self.chains[b['unit_id']][-1][0] > pi}

    def page_adjustment(self, pi):
        return self.settings['pages'].get(pi) or self.settings['pages'].get(str(pi)) or {}

    def closes_section(self, pi):
        """True when the running text must end on page ``pi``: a human marked it so (``section_end``)."""
        return self.order.index(pi) + 1 < len(self.order) and bool(self.page_adjustment(pi).get('section_end'))

    def choose(self, pi, carry, pending, lookahead, prev=None):
        """The best fit for page ``pi``: (total cost, result).  With ``lookahead`` a fit is judged by its own cost and the best cost
        of the next page after it, so a page does not take a line the next page needs (or leave it one too many)."""
        k = self.order.index(pi)
        nxt = self.order[k + 1] if lookahead and k + 1 < len(self.order) else None
        adj = self.page_adjustment(pi)
        fits = self.cands
        if 'size_factor' in adj or 'track_delta_em' in adj:
            fits = [(float(adj.get('size_factor', 1.0)), float(adj.get('track_delta_em', 0.0)), 0)]
        # (least cost, fit, spaces, below the printed foot): as printed; a page that is too full also with lines below or closer spaces
        gaps = any(it['gap'] > 0.5 * self.pages[pi].pitch for it in self.pages[pi].items)
        cands = sorted([(c[2] + (COST_CLOSER if closer < 1.0 else 0) + (COST_MORE if deep else 0), c, closer, deep) for c in fits
                        for closer in (CLOSER if gaps else CLOSER[:1]) for deep in (False, True) if c[2] <= 10 or closer == 1.0],
                       key=lambda x: x[0])
        best, full = None, {}
        for ci, (_, cand, closer, deep) in enumerate(cands):
            if (closer < 1.0 or deep) and not full.get(cand, True):
                continue                                    # everything has room as printed
            res = self.simulate(pi, cand, carry, pending, prev, closer, deep)
            total = res[0]
            if closer == 1.0 and not deep:
                full[cand] = bool(res[2] or res[4]['delayed'] or res[4]['excess'] or res[4]['tail'] or res[4]['breaks'])
            if best is not None and total >= best[0]:
                continue
            if nxt is not None:
                total += self.choose(nxt, res[2], [u for u in pending if u not in res[3]], False, cand[:2])[0]
            if best is None or total < best[0]:
                best = (total, res)
            if ci + 1 < len(cands) and best[0] <= cands[ci + 1][0]:
                break
        return best

    # -- the book
    def _info(self, unit_info, u, st, pi):
        return unit_info.setdefault(u, {
            'unit': u, 'kind': 'body', 'lines': 0, 'size_px': round(st['size'], 2), 'tracking_px': round(st['track'], 2),
            'tracking_em': round(st['track'] / st['size'], 3), 'lines_original': sum(b['line_count'] for _, b in self.chains[u]),
            'hyphenated_lines': 0, 'relaxed_spacing': False, 'starts_on_page': self.doc['pages'][pi]['page'],
            'original_page': self.doc['pages'][self.start[u]]['page']})

    def _draw(self, pi, unit, line, st, top, x1, x2, block, overflow=False):
        self.plan_pages[pi]['lines'].append(L._plan_line(line, unit, block, 'paragraph', 'regular', st['size'], st['track'],
                                                         L._middle(line, x1, x1, x2), top + self.ratios['regular']['asc'] * st['size'], overflow=overflow))

    def run(self, unit_info):
        carry, pending, prev, warn = None, list(self.units), None, self.report['warnings'].append
        for k, pi in enumerate(self.order):
            p, pp = self.pages[pi], self.plan_pages[pi]
            _, placed, carry, started, st = self.choose(pi, carry, pending, lookahead=True, prev=prev)[1]
            prev = (st['size_factor'], st['track_delta_em'])
            for ln in pp['lines']:
                if ln['block'] in st['shift']:
                    ln['baseline'] = round(ln['baseline'] + st['shift'][ln['block']], 2)
            drawn = {ln['block'] for ln in pp['lines']}
            for b, dy in st['shift'].items():               # an ornament or a kept piece that goes with its heading
                if b not in drawn:
                    pp.setdefault('auto', {})[b] = [0.0, round(dy, 2)]
            for it, at, c in st['moved']:
                mine = self._take(it)
                near = min(p.lines, key=lambda s: abs(s['top'] - at))['block']
                pp['lines'] += [dict(ln, block=near, baseline=round(ln['baseline'] + at - it['top'], 2),
                                     x=_across(ln, [m for m in mine if m['block'] == ln['block']], it['edges'], p.cols[c])) for ln in mine]
            own = {b['unit_id']: b['block_id'] for b in reversed(p.page['blocks']) if b['block_id'] in self.body_ids}
            for rec, lines, need, rows in placed:
                j, letter = 0, rec['letter']
                if letter:
                    top, x1 = rows[letter['lines'] - 1][0], rows[0][1]
                    pp['lines'].append(first_letter.plan_line(letter, rec['unit'], own.get(rec['unit'], p.lines[0]['block']), x1,
                                                              top + self.ratios['regular']['asc'] * st['size']))
                for line, n in zip(lines, need):
                    j += n
                    if is_blank(line):
                        continue
                    top, x1, x2, _ = rows[j - 1]            # a heading line sits on the last of its places
                    x1 += letter['width'] if letter and j <= letter['lines'] else 0.0
                    near = min(p.lines, key=lambda s: abs(s['top'] - top))['block']
                    self._draw(pi, rec['unit'], line, st, top, x1, x2, own.get(rec['unit'], near))
                info = self._info(unit_info, rec['unit'], st, pi)
                info['lines'] += len(lines)
                info['hyphenated_lines'] += sum(ln['hyphen'] for ln in lines)
            pending = [u for u in pending if u not in started]
            pp['body'] = {'slots': st['slots'], 'used': st['used'], 'blank': st['blank'], 'size_px': round(st['size'], 2),
                          'tracking_em': round(st['track'] / st['size'], 3), 'size_factor': st['size_factor'], 'track_delta_em': st['track_delta_em'],
                          'delayed': st['delayed'], 'breaks': st['breaks']}
            no = p.page['page']
            if st['delayed'] and not self.flowing:
                warn('page %d: %d paragraph(s) that started here in the original start on a later page' % (no, st['delayed']))
            if st['blank'] > 1:
                warn('page %d: %d empty body line(s) at the foot' % (no, st['blank']))
            excess = list(st['excess'])
            if k + 1 == len(self.order) or self.closes_section(pi) or not self.goes_on[pi]:
                rest = pending if k + 1 == len(self.order) else [u for u in pending if self.start[u] <= pi]
                excess += [carry] if carry else []
                excess += [{'unit': u, 'text': self.tr[u]['pl'].strip(), 'fresh': True} for u in rest]
                carry, pending = None, [u for u in pending if u not in rest]
            excess = st['tail'] + excess
            if excess and self.settings.get('added_pages') != 'none' and \
                    (any(it.get('moved') for it in excess) or not any(it.get('unit') in self.framed for it in excess)):
                n, carry = self._add(pi, excess, st, unit_info)
                warn('page %d: %d line(s) have no place: they stand on an added page' % (no, n))
            elif excess:
                n = self._excess(pi, excess, st, unit_info)
                warn('page %d: %d line(s) do not fit before the end of the section: drawn below the text of this page' % (no, n)
                     if k + 1 < len(self.order) else 'body text needs %d more lines than the pages hold: overflow below the last frame' % n)

    def _excess(self, pi, excess, st, unit_info):
        """What has no place: below the last line of the page (flagged ``overflow``).  -> how many lines."""
        p = self.pages[pi]
        x1, x2 = p.cols[p.last]
        r = self.ratios['regular']['asc'] * st['size']
        y = max([p.foot[p.last]] + [ln['baseline'] - r for ln in self.plan_pages[pi]['lines'] if ln['role'] == 'paragraph'])
        n = 0
        for it in (it for it in excess if 'unit' in it):
            it = it if 'text' in it else dict(it, text=self.tr[it['unit']]['pl'].strip(), fresh=True)
            lines, _ = self._typeset(it['text'], st['size'], st['track'], (round(x2 - x1, 2),), self.indents[it['unit']] if it.get('fresh') else 0.0)
            for line in lines:
                n += L.line_need(line, st['size'], p.pitch)
                if not is_blank(line):
                    self._draw(pi, it['unit'], line, st, y + n * p.pitch, x1, x2, p.lines[-1]['block'], overflow=True)
            self._info(unit_info, it['unit'], st, pi)['lines'] += len(lines)
        return n

    def _add(self, pi, tail, st, unit_info):
        """Added pages (``added``) with what page ``pi`` has no place for.  A paragraph that went on on the next page in the
        original still does, with as many lines.  -> (lines set, carry)."""
        pages, pp = self.doc['pages'], self.plan_pages[pi]
        wish = self.settings.get('added_pages') or 'book'
        after = added.last_of_spread(pages, pi) if wish == 'book' else pi
        size, asc, cross = st['size'], self.ratios['regular']['asc'], self._cross(pi)
        sheets, n, carry, marks = [], 0, None, []
        empty = added.empty_right(pages, self.plan_pages, pi) if wish == 'book' else None

        def sheet():
            """Start the next sheet -> (its lines, model page, top, foot)."""
            if not any(not s['lines'] for s in sheets):
                first_one = empty is not None and not sheets                    # the empty right page beside this one
                for side in ['R'] if first_one else added.sides(pages[pi], wish):
                    m = added.model(self.pages, pages, pi, side)
                    sheets.append({'after': after, 'source': pi, 'page': pages[pi]['page'], 'side': side, 'like': m.pi, 'lines': [],
                                   'number': added.number(pages, pi, m.pi, side), **({'instead': empty} if first_one else {})})
            s = next(s for s in sheets if not s['lines'])
            m = self.pages[s['like']]
            c = next(k for k, t in enumerate(m.top) if t is not None)
            return s, m.cols[c], min(t for t in m.top if t is not None), max([m.foot[c], self.usual_foot or 0.0])
        s, (x1, x2), y, foot = sheet()

        first = True
        for k, it in enumerate(tail):
            if 'ids' in it:                                 # a heading, with the lines it was set in
                mine = self._take(it if it.get('moved') else dict(it, source=pi))
                if not mine:
                    continue
                y += 0.0 if first else it['gap']
                if y + it['foot'] - it['top'] + 3 * st['size'] > foot and not first:
                    s, (x1, x2), y, foot = sheet()
                of = {ln['block']: [m for m in mine if m['block'] == ln['block']] for ln in mine}
                s['lines'] += [dict(ln, baseline=round(ln['baseline'] + y - it['top'], 2), x=_across(ln, of[ln['block']], it.get('edges') or self.pages[pi].cols[it['col']], (x1, x2)))
                               for ln in mine]
                y, first = y + it['foot'] - it['top'] + it['grown'], False
                continue
            uid = it['unit']
            text, fresh = it.get('text', self.tr[uid]['pl'].strip()), it.get('fresh', 'text' not in it)
            pitch = self.pages[pi].pitch
            lines, _ = self._typeset(text, size, st['track'], (round(x2 - x1, 2),), self.indents[uid] if fresh else 0.0)
            back = self.orig_carry.get(pi, 0) if uid in cross and k == len(tail) - 1 else 0
            if back and len(lines) > back + 1:
                carry = {'unit': uid, 'text': text_of(lines[-back:]), 'lines': back}
                lines = lines[:-back]
            y += 0.0 if first else it.get('gap', 0.0)
            if fresh and len(lines) > 1 and not first and y <= foot + 0.2 * pitch < y + pitch:      # not its first line alone at the foot
                s, (x1, x2), y, foot = sheet()
            for line in lines:
                need = L.line_need(line, size, pitch)
                if y + (need - 1) * pitch > foot + 0.2 * pitch:
                    s, (x1, x2), y, foot = sheet()
                y += need * pitch
                if not is_blank(line):
                    s['lines'].append(L._plan_line(line, uid, self.chains[uid][0][1]['block_id'], 'paragraph', 'regular', size, st['track'],
                                                   L._middle(line, x1, x1, x2), y - pitch + asc * size))
                    n += 1
            first = False
            marks += footnotes.marks_in(text_of(lines))
            info = self._info(unit_info, uid, st, pi)
            info['lines'] += len(lines)
            info['hyphenated_lines'] += sum(ln['hyphen'] for ln in lines)
        for uid in [u for m, u in self.notes[pi].items() if m in marks]:       # a note goes with its mark
            mine = [ln for ln in pp['lines'] if ln['unit'] == uid]
            if mine:
                pp['lines'] = [ln for ln in pp['lines'] if ln['unit'] != uid]
                top = min(ln['baseline'] for ln in mine)
                y = max(y + (1 + footnotes.SPACE) * self.pages[pi].pitch, 0.0)
                col = self.pages[pi].cols[self.pages[pi].last]
                s['lines'] += [dict(ln, baseline=round(ln['baseline'] - top + y, 2), x=_across(ln, mine, col, (x1, x2))) for ln in mine]
                y += max(ln['baseline'] for ln in mine) - top
        self.added += sheets
        return n, carry
