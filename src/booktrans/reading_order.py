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
    return out
