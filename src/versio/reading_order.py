#!/usr/bin/env python3
"""Reading order of text regions that start on the same text line (no toolkit, testable alone).

Stage 2 orders a page's regions by their top, then their left edge.  Two regions whose first lines lie on the same
text line come out in the wrong order when the right one reaches further left further down: the Winterführer's page 3
has the run-in heading "4. Gefahren des Wintersports." (left) and the region that goes on to its right ("Die Ausübung
des") and wraps to the left margin below - the wrapping region came first, so the paragraph was read before its
heading.  ``same_line_order`` puts such a pair in the order of their first lines, left to right.
"""


def _first_line(item):
    ls = [ln for ln in (item.get('lines') or []) if ln.get('bbox')]
    return min(ls, key=lambda ln: (ln['bbox'][1], ln['bbox'][0]))['bbox'] if ls else item['bbox']


def same_line_order(items):
    """``items`` (regions or blocks with ``bbox`` and ``lines``, in top-then-left order) -> a new list where two
    neighbours whose first lines share a text line (tops within half a line height) are in the order of those first
    lines, left to right.  Everything else keeps its order."""
    out = list(items)
    changed = True
    while changed:
        changed = False
        for k in range(len(out) - 1):
            a, b = out[k], out[k + 1]
            fa, fb = _first_line(a), _first_line(b)
            h = min(fa[3] - fa[1], fb[3] - fb[1])
            if h > 0 and abs(fa[1] - fb[1]) <= 0.5 * h and fa[0] >= fb[2]:
                out[k], out[k + 1] = b, a
                changed = True
    return _turned_order(out)


def _turned_order(items):
    """The texts that run up or down the page (``turn``, vertical.py) in the order they are read when the page is turned: from the first
    line down, and from left to right those that stand beside each other.  They keep the places they have among the others."""
    out = list(items)
    for turn in ('up', 'down'):
        at = [i for i, r in enumerate(out) if r.get('turn') == turn]
        flat = [(r, [-r['bbox'][3], r['bbox'][0], -r['bbox'][1], r['bbox'][2]] if turn == 'up' else
                 [r['bbox'][1], -r['bbox'][2], r['bbox'][3], -r['bbox'][0]]) for r in (out[i] for i in at)]
        rows = []
        for r, b in sorted(flat, key=lambda e: e[1][1]):
            row = next((q for q in rows if min(b[3], q[0][1][3]) - max(b[1], q[0][1][1]) > .5 * min(b[3] - b[1], q[0][1][3] - q[0][1][1])), None)
            if row is None:
                rows.append([(r, b)])
            else:
                row.append((r, b))
        for i, (r, _) in zip(at, (e for row in rows for e in sorted(row, key=lambda e: e[1][0]))):
            out[i] = r
    return out
