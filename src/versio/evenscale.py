"""One scale for the pages of a book.

Stage 1 measures from the lines of text how much larger a scan is than its working copy (``scale.py``).  A scan with hardly
any text (pictures, a title page) has nothing to measure and gets the scale its resolution suggests.  That is near, not
equal: its working copy comes out some 10 % larger than those of its neighbours, and so did the finished page, with wider
margins and larger pictures.

``even_out(doc)`` gives such pages the scale of the others, in memory, for the layout and the drawing: all measures of the
page in working px, and ``scale``.  Nothing has to be read again.  Only where it at least halves the difference between the
height of the page and that of the others: in a book scanned page by page at different zooms the scale of another scan says
nothing.

A scan can also be measured wrongly: a list in small print with close lines looks like a page of text that was scanned smaller, and came out
a quarter too large.  When a scan is as high as the others of its book and only its scale is another (by more than ``WRONG``), the sheet
was the same and the measure is wrong (``mistaken``).
"""
import statistics

REF_DPI, MIN_WORK_HEIGHT = 135.0, 1250      # as in scale.py (which needs OpenCV; a test compares them)
BOXES = ('bbox', 'crop_bbox', 'figure_bbox', 'holes', 'solid', 'text_area', 'content_area')         # (lists of) x1, y1, x2, y2
NUMBERS = ('baseline', 'foot', 'top', 'left', 'right', 'pitch')      # besides all *_px
WRONG, SAME_SHEET = 0.08, 0.03       # a measured scale this far from the book's is an error when the sheet is as high as the others, within this
MIN_MEASURED = 4                 # pages: fewer do not say what the scale of the book is


def measured(page):
    """False for a page whose scale is what stage 1 takes when there are no lines to measure (``scale.estimate_scale``):
    from the resolution (whole tens of dpi), from the least height of a working copy, or 1."""
    f = float(page.get('scale') or 1.0)
    whole = lambda x: abs(x - round(x)) < 1e-6
    if f == 1.0 or whole(f * REF_DPI / 10):
        return False
    return not (whole(f * MIN_WORK_HEIGHT) and abs((page.get('height') or 0) - MIN_WORK_HEIGHT) <= 0.02 * MIN_WORK_HEIGHT)


def mistaken(page, book, height):
    """A page with a measured scale that cannot be right: with the scale of the ``book`` it is as high as the others (``height``)."""
    k = float(page['scale']) / book
    return abs(k - 1) > WRONG and abs(page['height'] * k / height - 1) <= SAME_SHEET


def _times(x, k):
    return [_times(v, k) for v in x] if isinstance(x, list) else x if x is None else int(round(x * k)) if isinstance(x, int) else round(x * k, 2)


def _resize(x, k):
    if isinstance(x, list):
        for v in x:
            _resize(v, k)
    elif isinstance(x, dict):
        for key, v in x.items():
            if key in BOXES or (key in NUMBERS or key.endswith('_px')) and isinstance(v, (int, float)):
                x[key] = _times(v, k)
            elif key != 'deskew':                    # how the scan was straightened: about the scan as it was read
                _resize(v, k)


def even_out(doc):
    """Changes ``doc``; -> the numbers of the pages it gave another scale.  A block of theirs keeps ``read_bbox``, its place as
    read: what a human stored refers to that (``render_overrides.py``)."""
    pages = doc.get('pages') or []
    known = [float(p['scale']) for p in pages if p.get('scale') and measured(p)]
    if len(known) < MIN_MEASURED or not all(p.get('height') and p.get('width') for p in pages):
        return []
    book, height = statistics.median(known), statistics.median(p['height'] for p in pages if measured(p))
    out = []
    for p in pages:
        if p.get('evened') or not p.get('scale') or measured(p) and not mistaken(p, book, height):
            continue
        k = float(p['scale']) / book
        if abs(k - 1) < 0.005 or abs(p['height'] * k - height) > 0.5 * abs(p['height'] - height):
            continue
        _resize(p.get('layout'), k)
        for b in p['blocks']:
            read = list(b['bbox'])
            _resize(b, k)
            b['read_bbox'] = read
        p['width'], p['height'] = int(round(p['width'] * k)), int(round(p['height'] * k))
        p['scale'], p['evened'] = book, k
        out.append(p['page'])
    return out


def working_image(img, page):
    """``img``, the stored working copy of ``page``, in the size of the page's measures."""
    size = (page.get('width'), page.get('height'))
    return img.resize(size) if page.get('evened') and img.size != size else img
