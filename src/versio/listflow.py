#!/usr/bin/env python3
"""Where the entries of a table of contents go when the translation needs more lines than the print.

On such a page the form comes first: entries keep their size and the distance of their rows, and what stands below a longer one moves
down.  Neighbouring pages of this kind are one block (``nonstandard.runs``) and are laid out together:

1. the free space of the column is used: the paper below it, then the wider gaps, then a little of the distance of all rows (``CLOSER``);
2. what still has no room goes to the top of the next column, then of the next page of the block;
3. what is left after the last page stands on added pages (``added.py``), in the same columns.

A column whose entries all fit is not touched, and a row a human moved stays where it was put, as far as the row above it leaves room.
A row moves as a whole: title, author, dots and number.  Lines, dots and numbers that
change the page leave it in the plan: ``pages[].away`` (ids of numbers not drawn there) and, where they go, ``marks``
(``[{'page', 'block', 'at': [x, y]}]``, pictures of another page; also in the sheets of ``plan['added']``).
"""
import numpy as np

import added
import moves
import nonstandard

CLOSER = ((1.0, 1.0), (.8, 1.0), (.6, 1.0), (.6, .97), (.6, .94))      # what is kept of a wider gap, and of the distance of the rows
DEEPEST = .93                   # of the height of the sheet: no row stands lower, unless it was printed there
ROW = .5                        # two blocks that share this part of their height stand on one row


class Row:
    """What stands on one row of a column and moves together."""

    def __init__(self, pi, b):
        self.pi, self.blocks = pi, [b]
        self.top, self.foot = float(b['bbox'][1]), float(b['bbox'][3])
        self.lines, self.dots, self.marks, self.grown, self.at = [], [], [], 0.0, None
        self.gap = self.step = None                         # the paper above it in the print; from the row above to it
        self.x0, self.x9, self.carried = 0.0, 0.0, False    # left and right edge of its column; has left it
        self.under = False                                  # a picture or a rule stands between it and the row above: never higher
        self.hand = 0.0                                     # how far a human moved it down (``moves.place`` does that, later)

    @property
    def height(self):
        return self.foot - self.top + self.grown

    def shares(self, box):
        a, b = max(self.top, box[1]), min(self.foot, box[3])
        return b - a > ROW * min(self.foot - self.top, box[3] - box[1])

    def add(self, b):
        self.blocks.append(b)
        self.top, self.foot = min(self.top, b['bbox'][1]), max(self.foot, b['bbox'][3])

    def over_numbers(self, middle):
        """A word above the column of numbers (*page*), not an entry."""
        return not self.marks and all(not b.get('page_ref') and b['bbox'][0] > middle and b.get('line_count', 1) == 1 for b in self.blocks)

    @property
    def title(self):
        """A line between the entries: what follows it belongs to it."""
        return not self.marks and not any(b.get('page_ref') for b in self.blocks) and \
            any(b['role'] == 'heading' or b.get('anchor') == 'center' for b in self.blocks)


def rows_of(page, pp, pi, col, noise=()):
    """The rows of one column of a page, from the top down."""
    mine = [b for b in page['blocks'] if b['kind'] == 'text' and b['block_id'] not in noise and not b.get('turn') and (col is None or b.get('column') == col)]
    rows = []
    for b in sorted(mine, key=lambda b: b['bbox'][1]):
        row = next((r for r in reversed(rows) if r.shares(b['bbox'])), None)
        if row:
            row.add(b)
        else:
            rows.append(Row(pi, b))
    cols = page['layout'].get('columns') or []
    right = cols[col + 1]['left'] if col is not None and col + 1 < len(cols) else 1e9
    left = cols[col]['left'] - 20 if col else -1e9
    of = {b['block_id']: r for r in rows for b in r.blocks}
    owners = moves.number_owners(page)
    for b in page['blocks']:
        if b['kind'] == 'graphic' and b.get('role') == 'page_ref' and left <= (b['bbox'][0] + b['bbox'][2]) / 2 < right:
            mid = lambda r: abs(r.top + r.foot - b['bbox'][1] - b['bbox'][3]) / 2
            row = of.get(owners.get(b['block_id'])) or min((r for r in rows if mid(r) < r.foot - r.top), key=mid, default=None)
            if row:
                row.marks.append(b)
    for ln in pp['lines']:
        if ln['block'] in of:
            of[ln['block']].lines.append(ln)
    for d in pp.get('dots', []):
        if d['block'] in of:
            of[d['block']].dots.append(d)
    for bid, more in pp.get('grown', {}).items():
        if bid in of:
            of[bid].grown = max(of[bid].grown, more)
    for a, b in zip(rows, rows[1:]):
        b.gap, b.step = b.top - a.foot, b.top - a.top       # (boxes of slanted rows can overlap)
    return rows


def foot_of(page, rows, others):
    """How low the rows of a column may go."""
    h = page.get('height') or 1e9
    printed = max([r.foot for r in rows] + [0.0])
    limit = max(DEEPEST * h, printed + .5 * (h - printed))  # a page printed almost to its foot keeps half of that margin
    left, right = min(b['bbox'][0] for r in rows for b in r.blocks), max(b['bbox'][2] for r in rows for b in r.blocks + r.marks)
    step = float(np.median([b.top - a.top for a, b in zip(rows, rows[1:])])) if len(rows) > 1 else rows[0].height
    for b in others:
        # a page number or a picture below the column; a page number keeps its row wherever it stands
        across = min(right, b['bbox'][2]) - max(left, b['bbox'][0]) > 0 or b.get('role') == 'page_mark'
        if across and b['bbox'][1] >= printed - 1:
            limit = min(limit, max(printed, b['bbox'][1] - .5 * step))
    return limit


def _settle(rows, top, foot, kept, usual, pushed=False, closer=1.0):
    """``pushed``: something above the column needs its room.  ``at`` for the rows that fit between ``top`` and ``foot``.  -> how many"""
    y, n = None, 0
    for r in rows:
        gap = usual if r.gap is None else r.gap if r.gap <= usual else usual + kept * (r.gap - usual)
        gap -= (1 - closer) * (r.step or 0.0)
        at = top if y is None else y + gap
        if not r.carried:                                   # never higher than printed, or than a human put it
            own = r.top + r.hand
            at = own if y is None and not pushed else max(at, own) if closer == 1.0 or r.hand or r.under else at
        if at + r.height > foot + 1:
            break
        r.at, y, n = at, at + r.height, n + 1
    while 0 < n < len(rows) and rows[n - 1].title:          # a title is not left alone at the foot
        n -= 1
    return n


def arrange(doc, plan, settings, noise=()):
    """Move the rows of the blocks whose entries need more room than printed."""
    for run in nonstandard.runs(doc['pages']):
        if any(plan['pages'][pi].get('grown') for pi in run):
            _arrange(doc, plan, run, settings.get('added_pages') or 'book', noise, settings.get('blocks') or {})


def _usual(rows):
    gaps = [r.gap for r in rows if r.gap is not None]
    return float(np.median(gaps)) if gaps else .4 * (rows[0].foot - rows[0].top)


def _arrange(doc, plan, run, wish, noise, by_hand):
    places, carry = [], []
    for pi in run:
        page = doc['pages'][pi]
        cols = range(len(page['layout'].get('columns') or [])) if any('column' in b for b in page['blocks']) else [None]
        for c in cols:
            rows = rows_of(page, plan['pages'][pi], pi, c, noise)
            if rows:
                own = {id(b) for r in rows for b in r.blocks + r.marks}
                others = [b for b in page['blocks'] if id(b) not in own and b.get('role') != 'page_ref' and b['block_id'] not in noise
                          and (b['kind'] in ('figure', 'graphic'))]
                for a, r in zip([None] + rows, rows):
                    r.under = any((a.top if a else 0) < b['bbox'][3] <= r.top + .3 * (r.foot - r.top) and b.get('role') != 'page_mark'
                                  and (a is None or b['bbox'][1] > a.top) for b in others)
                # the title above the columns needs more lines: all of them begin lower
                push = max([plan['pages'][pi]['grown'].get(b['block_id'], 0.0) for b in page['blocks'] if c is not None and 'column' not in b
                            and b['kind'] == 'text' and b['bbox'][1] < rows[0].top] + [0.0]) if plan['pages'][pi].get('grown') else 0.0
                x = min(b['bbox'][0] for r in rows for b in r.blocks)
                right = max([b['bbox'][2] for r in rows for b in r.marks] or [b['bbox'][2] for r in rows for b in r.blocks])
                for r in rows:
                    r.x0, r.x9 = x, right
                    r.hand = float((by_hand.get(min(r.blocks, key=lambda b: b['bbox'][0])['block_id']) or {}).get('dy') or 0.0)
                places.append({'pi': pi, 'col': c, 'rows': rows, 'top': rows[0].top + push, 'push': push > 0, 'foot': foot_of(page, rows, others),
                               'usual': _usual(rows), 'x': x, 'right': right,
                               'head': next((k for k, r in enumerate(rows) if not r.over_numbers((x + right) / 2)), 0),
                               # a word over the numbers that is kept as printed
                               'under': max([b['bbox'][3] + 2 for b in page['blocks'] if b['kind'] == 'text' and b['block_id'] in noise and x < b['bbox'][0]
                                             and b['bbox'][1] < rows[0].foot and b['bbox'][3] > rows[0].top - 2 * (rows[0].foot - rows[0].top)] + [0.0])})
    for k, p in enumerate(places):
        for r in carry:
            r.carried = True
        if carry:
            p['rows'][p['head']].gap = carry[0].gap = None
            if not p['head']:
                p['top'] = max(p['top'], p['under'])
        rows = p['rows'][:p['head']] + carry + p['rows'][p['head']:]     # *page* above the numbers stays above them
        for kept, closer in CLOSER:
            n = _settle(rows, p['top'], p['foot'], kept, p['usual'], p['push'], closer)
            if n == len(rows):
                break
        if wish == 'none' and k == len(places) - 1 and n < len(rows):       # no added pages: below the last row, and said so
            n = _settle(rows, p['top'], 1e9, CLOSER[-1][0], p['usual'], p['push'])
            for r in rows:
                if r.at + r.height > p['foot'] + 1:
                    for ln in r.lines:
                        ln['overflow'] = True
        for r in rows[:n]:
            _put(plan, r, p['pi'], p['x'] - r.x0 if r.carried else 0.0, p['right'] - r.x9 if r.carried else 0.0)
        carry = rows[n:]
    if carry:
        _add(doc, plan, places, carry, wish)


def _moved(r, dx, dy, dr=None):
    """Lines and dots of a row moved; ``dr``: how far its number goes to the side, where that is not as far as the text."""
    dr = dx if dr is None else dr
    for ln in r.lines:
        ln['x'], ln['baseline'] = round(ln['x'] + dx, 2), round(ln['baseline'] + dy, 2)
    for d in r.dots:
        at = [[x + dx, y + dy] for x, y in d['at']]
        if len(at) > 1 and abs(dr - dx) > 1:                # as many as there is room for now
            pitch, end = at[1][0] - at[0][0], at[-1][0] + dr - dx
            at = [p for p in at if p[0] <= end + .3 * pitch]
            while at and at[-1][0] + pitch <= end + .3 * pitch:
                at.append([at[-1][0] + pitch, at[-1][1]])
        d['at'] = [[round(x, 1), round(y, 1)] for x, y in at]


def _take(plan, r):
    """Out of the page it was printed on.  -> the pictures of its numbers as ``marks``"""
    pp, out = plan['pages'][r.pi], []
    gone, lost = {id(ln) for ln in r.lines}, {id(d) for d in r.dots}
    pp['lines'] = [ln for ln in pp['lines'] if id(ln) not in gone]
    pp['dots'] = [d for d in pp.get('dots', []) if id(d) not in lost]
    for b in r.marks:
        box = b.get('crop_bbox') or b['bbox']
        pp.setdefault('away', []).append(b['block_id'])
        out.append({'page': r.pi, 'block': b['block_id'], 'at': [float(box[0]), float(box[1]) + pp.get('refs', {}).get(b['block_id'], 0.0)]})
    return out


def _put(plan, r, pi, dx, dr):
    """Row ``r`` at its place ``at`` on page ``pi``."""
    dy, pp = r.at - r.top - (0.0 if r.carried else r.hand), plan['pages'][pi]
    if not r.carried:
        if abs(dy) >= .05:
            _moved(r, 0.0, dy)
            for b in r.marks:
                refs = pp.setdefault('refs', {})
                refs[b['block_id']] = round(refs.get(b['block_id'], 0.0) + dy, 1)
        return
    marks = _take(plan, r)
    _moved(r, dx, dy, dr)
    for m in marks:
        m['at'] = [round(m['at'][0] + dr, 1), round(m['at'][1] + dy, 1)]
    pp['lines'] += r.lines
    pp['dots'] = pp.get('dots', []) + r.dots
    pp.setdefault('marks', []).extend(marks)


def _add(doc, plan, places, carry, wish):
    """Added pages after the last page of the block, with its columns."""
    pages, last = doc['pages'], places[-1]
    pi = last['pi']
    cols = [p for p in places if p['pi'] == pi]
    after = added.last_of_spread(pages, pi) if wish == 'book' else pi
    empty = added.empty_right(pages, plan['pages'], pi) if wish == 'book' else None
    sheets, count = [], len(carry)
    top, foot = min(p['top'] for p in cols), max(p['foot'] for p in cols)
    left = lambda k: (pages[k]['layout'].get('text_area') or [0])[0]
    while carry:
        first_one = empty is not None and not sheets
        for side in ['R'] if first_one else added.sides(pages[pi], wish):
            alike = [k for k in {p['pi'] for p in places} if (pages[k].get('side') or '') == side] or \
                [k for k, q in enumerate(pages) if (q.get('side') or '') == side and q['layout'].get('text_area')]
            like = min(alike, key=lambda k: abs(k - pi)) if alike else pi
            sheets.append({'after': after, 'source': pi, 'page': pages[pi]['page'], 'side': side, 'like': like, 'lines': [], 'dots': [], 'marks': [],
                           'number': added.number(pages, pi, like, side), **({'instead': empty} if first_one else {})})
        s = next(s for s in sheets if not s['lines'] and not s['marks'])
        shift = left(s['like']) - left(pi)
        for p in cols:
            if not carry:
                break
            for r in carry:
                r.carried = True
            carry[0].gap = None
            n = max(1, _settle(carry, top, foot, 1.0, p['usual']))          # a row higher than the sheet stands on it all the same
            for r in carry[:n]:
                r.at = top if r.at is None else r.at
                marks = _take(plan, r)
                dx, dr, dy = p['x'] - r.x0 + shift, p['right'] - r.x9 + shift, r.at - r.top
                _moved(r, dx, dy, dr)
                s['marks'] += [dict(m, at=[round(m['at'][0] + dr, 1), round(m['at'][1] + dy, 1)]) for m in marks]
                s['lines'] += r.lines
                s['dots'] += r.dots
            carry = carry[n:]
    plan['added'] = sorted((plan.get('added') or []) + sheets, key=lambda s: s['after'])
    plan['report']['warnings'].append('page %d: %d entr%s of the contents ha%s no place: on an added page' % (
        pages[pi]['page'], count, 'y' if count == 1 else 'ies', 's' if count == 1 else 've'))
