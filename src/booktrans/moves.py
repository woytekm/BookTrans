"""Blocks moved by hand (no GUI toolkit, testable alone).

A human can give a block another place on the rebuilt page: ``dx`` / ``dy`` (working px) in its adjustment
(``render_overrides.py``); the running text of a page moves as one piece (``body_dx`` / ``body_dy`` of the page), as its
paragraphs flow from page to page.  A move is applied to the finished layout: the block goes exactly there, nothing else gives
way, and the book need not be laid out again.  What belongs to a block goes with it: the dots and the page number of an entry
of a table of contents.

``place`` can be called again with other moves for the same plan; every page of the plan then says in ``moved`` what stands how
far from its place: ``{block id or BODY: [dx, dy]}``.
"""
BODY = 'body'                    # the running text of a page, as an item


def offset(plan_page, key):
    """(dx, dy) by which a block (or ``BODY``) of a page of the plan is moved."""
    return tuple(plan_page.get('moved', {}).get(key, (0.0, 0.0)))


def shifted(box, d):
    return [box[0] + d[0], box[1] + d[1], box[2] + d[0], box[3] + d[1]]


def number_owners(page):
    """{block id of a printed page number: block id of the entry it belongs to} of a table of contents."""
    numbers = [b for b in page['blocks'] if b['kind'] == 'graphic' and b.get('role') == 'page_ref']
    out = {}
    for b in page['blocks'] if numbers else ():
        if b['kind'] == 'text' and b.get('page_ref'):
            x1, y1, x2, y2 = b['page_ref']['bbox']
            x, y = (x1 + x2) / 2, (y1 + y2) / 2
            n = next((n for n in numbers if n['bbox'][0] <= x <= n['bbox'][2] and n['bbox'][1] <= y <= n['bbox'][3]), None)
            if n:
                out.setdefault(n['block_id'], b['block_id'])
    return out


def place(doc, plan, blocks, pages):
    """Put the blocks of the plan where a human wants them.  ``blocks`` / ``pages``: the adjustments in use
    (``render_overrides.resolve``).  -> the indexes of the pages that changed."""
    flow = set(plan.get('flow_units', ()))
    changed = []
    for pi, (page, pp) in enumerate(zip(doc['pages'], plan['pages'])):
        new = {}
        for b in page['blocks']:
            adj = blocks.get(b['block_id'])
            if adj and (adj.get('dx') or adj.get('dy')):
                new[b['block_id']] = [float(adj.get('dx') or 0), float(adj.get('dy') or 0)]
        adj = pages.get(pi) or {}
        if adj.get('body_dx') or adj.get('body_dy'):
            new[BODY] = [float(adj.get('body_dx') or 0), float(adj.get('body_dy') or 0)]
        refs = pp.get('refs', {})                       # numbers that follow an entry with more lines than printed
        if new or refs:
            for n, owner in number_owners(page).items():
                dx, dy = new.get(owner, (0.0, 0.0))
                dy += refs.get(n, 0.0)
                new.pop(n, None)
                if dx or dy:
                    new[n] = [dx, dy]
        old = pp.get('moved', {})
        if new == old:
            continue
        changed.append(pi)

        def step(key):
            a, b = old.get(key, (0.0, 0.0)), new.get(key, (0.0, 0.0))
            return b[0] - a[0], b[1] - a[1]
        for ln in pp['lines']:
            dx, dy = step(BODY if ln['unit'] in flow else ln['block'])
            if dx or dy:
                ln['x'], ln['baseline'] = round(ln['x'] + dx, 2), round(ln['baseline'] + dy, 2)
        for row in pp.get('dots', []):
            dx, dy = step(row['block'])
            if dx or dy:
                row['at'] = [[round(x + dx, 1), round(y + dy, 1)] for x, y in row['at']]
        if new:
            pp['moved'] = new
        else:
            pp.pop('moved', None)
    return changed


def _around(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def items(doc, plan, pi, line_box):
    """What can be moved on page ``pi``: ``[{'id', 'label', 'home', 'at', 'parts', 'move'}]`` in reading order.  ``home``: the
    box in the original; ``at``: the box around it on the rebuilt page now, ``parts``: the boxes it is made of (for clicks);
    ``move``: (dx, dy).  ``line_box(line)`` -> the box of a line of the plan."""
    from render import shown_as_scanned
    page, pp = doc['pages'][pi], plan['pages'][pi]
    if shown_as_scanned(page):
        return []
    flow, owners, keep = set(plan.get('flow_units', ())), number_owners(page), set(pp.get('keep', []))
    drawn = {}
    for ln in pp['lines']:
        drawn.setdefault(BODY if ln['unit'] in flow else ln['block'], []).append(list(line_box(ln)))
    for row in pp.get('dots', []):
        xs, ys = [p[0] for p in row['at']], [p[1] for p in row['at']]
        drawn.setdefault(row['block'], []).append([min(xs), min(ys) - 6, max(xs), max(ys) + 2])
    for b in page['blocks']:
        bid = b['block_id']
        if b['kind'] in ('figure', 'graphic') or bid in keep:
            drawn.setdefault(owners.get(bid, bid), []).append(shifted(b.get('crop_bbox') or b['bbox'], offset(pp, bid)))
    out = []
    body = [b['bbox'] for b in page['blocks'] if b.get('unit_id') in flow and b['block_id'] not in keep]
    if BODY in drawn:
        out.append({'id': BODY, 'label': 'running text of the page', 'home': _around(body or drawn[BODY])})
    for b in page['blocks']:
        if b['block_id'] in drawn:
            label = {'figure': 'illustration', 'graphic': 'page number' if b.get('role') == 'page_ref' else 'printed mark'}.get(
                b['kind'], str(b.get('role') or 'text').replace('_', ' '))
            out.append({'id': b['block_id'], 'label': label, 'home': list(b.get('crop_bbox') or b['bbox'])})
    for it in out:
        it.update(parts=drawn[it['id']], at=_around(drawn[it['id']]), move=offset(pp, it['id']))
    return sorted(out, key=lambda it: (it['home'][1], it['home'][0]))


def hit(found, x, y, home=False):
    """The id of the smallest item under a point (``home``: of the original page), or None."""
    size = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    on = [(size(b), it['id']) for it in found for b in ([it['home']] if home else it['parts'])
          if b[0] - 3 <= x <= b[2] + 3 and b[1] - 3 <= y <= b[3] + 3]
    return min(on)[1] if on else None


def beside(found, chosen, above):
    """The ids of the chosen items and of all that stand above (or below) them."""
    mid = lambda it: (it['at'][1] + it['at'][3]) / 2
    ys = [mid(it) for it in found if it['id'] in chosen]
    if not ys:
        return list(chosen)
    return [it['id'] for it in found if it['id'] in chosen or (mid(it) <= max(ys) if above else mid(it) >= min(ys))]
