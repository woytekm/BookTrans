"""Several pages at once in the render window, small, to look through the book for larger faults.

``PageSheet`` belongs to a ``gui_render.RenderWindow`` and draws on its canvas while ``grid`` is (rows, columns).  It starts at the
page of the window, or at the left page of its spread.  With two columns a left page is always in the left one and a right page in the
right one: a cell stays empty where a page stands alone.  Three columns cannot hold spreads side by side: there the pages follow each
other, and only the first one is never the second half of a spread.  The pages appear one after the other, as each is drawn.
A click selects a page, a double click opens it in the window (``RenderWindow.open_page``).

The rebuilt pages are shown, or the scans with the view *Original*; side by side they would be too small to see anything.
"""
import added
from gui_widgets import BLOCK_OUTLINE, CHECK_COLORS, FG, MUTED, SELECT_OUTLINE, SafePhoto, release_pending_images, run_async

GRIDS = ((2, 2), (2, 3), (3, 3))                     # rows, columns
SPACE, LABEL = 14, 18                                # px: around the pages, and for the number under each
SMALLEST = 0.05                                      # scale: a window that is just being opened has no size yet


def grid_of(value):
    """A grid as it was kept in the view of the project, or None."""
    return next((g for g in GRIDS if isinstance(value, (list, tuple)) and tuple(value) == g), None)


def spread_start(sides, i):
    """Row ``i``, or the one before when that is the left page of the same spread."""
    return i - 1 if i and sides[i] == 'R' and sides[i - 1] == 'L' else i


class PageSheet:
    def __init__(self, win, grid=None):
        self.win, self.grid = win, grid
        self.start = None                            # the row of the first page
        self.tiles = []                              # {'at': (pi, nth), 'box': (x, y, w, h), 'scale', 'photo'}
        self._plan = None                            # the layout they were drawn from

    def set(self, grid):
        self.grid, self.start, self.tiles, self._plan = grid, None, [], None

    @property
    def size(self):
        return self.grid[0] * self.grid[1]

    # ---------------------------------------------------------------- which pages, and where
    def _sides(self):
        """'L', 'R' or '' (a page alone) of every row of the book."""
        s = self.win.session
        out = []
        for pi, nth in self.win._rows():
            sheet = added.of(s.plan, pi, nth)
            side = sheet['side'] if sheet else s.doc['pages'][pi].get('side')
            out.append(side if side in ('L', 'R') else '')
        return out

    def _cells(self, start, sides):
        """[(row of the book, cell)] of the sheet that starts at ``start``."""
        out, cell = [], 0
        for i in range(start, len(sides)):
            if self.grid[1] == 2 and sides[i] and (sides[i] == 'R') != cell % 2:
                cell += 1                                                      # its own side: one cell stays empty
            if cell >= self.size:
                break
            out.append((i, cell))
            cell += 1
        return out

    def _here(self, sides):
        """The first row: as it was while the page of the window is on that sheet, else the page, or the left one of its spread."""
        place = self.win._place_of(self.win.pi, self.win.nth)
        if self.start is None or self.start >= len(sides) or place not in [i for i, _ in self._cells(self.start, sides)]:
            self.start = spread_start(sides, place)
        return self.start

    def span(self):
        """(first, last) row of the sheet."""
        sides = self._sides()
        cells = self._cells(self._here(sides), sides)
        return cells[0][0], cells[-1][0]

    def turn(self, way):
        """To the next sheet (1) or the one before (-1).  -> its first row, or None.  No page is left out between two sheets."""
        sides, (first, last) = self._sides(), self.span()
        if way > 0:
            if last + 1 >= len(sides):
                return None
            self.start = spread_start(sides, last + 1)
        else:
            if first == 0:
                return None
            fits = [i for i in range(max(0, first - self.size), first) if spread_start(sides, i) == i and self._cells(i, sides)[-1][0] >= first - 1]
            self.start = fits[0] if fits else spread_start(sides, first - 1)
        return self.start

    def kind(self):
        return 'original' if self.win.view.get() == 'original' else 'rebuilt'

    def holds(self, at):
        """The page is on the sheet that is shown, and that is up to date."""
        return self._plan is self.win.session.plan and any(t['at'] == at for t in self.tiles)

    def at(self, x, y):
        """The page at a point of the canvas, or None."""
        for t in self.tiles:
            x0, y0, w, h = t['box']
            if x0 <= x <= x0 + w and y0 <= y <= y0 + h + LABEL:
                return t['at']
        return None

    # ---------------------------------------------------------------- drawing
    def _lay(self, pages, cells):
        """The places of the pages, each in its cell: as large as the window allows, side by side in its middle."""
        (rows, cols), c = self.grid, self.win.canvas
        W, H = max(c.winfo_width(), 100), max(c.winfo_height(), 100)
        room = max(20, (W - SPACE * (cols + 1)) / cols), max(20, (H - SPACE * (rows + 1)) / rows - LABEL)
        sizes = [self.win._work_size(self.kind(), at) for at in pages]
        scales = [max(SMALLEST, min(room[0] / w, room[1] / h)) for w, h in sizes]
        drawn = [(round(w * k), round(h * k)) for (w, h), k in zip(sizes, scales)]
        wide, high = max(w for w, _ in drawn), max(h for _, h in drawn)
        left = (W - cols * wide - (cols - 1) * SPACE) / 2
        top = (H - rows * (high + LABEL) - (rows - 1) * SPACE) / 2
        out = []
        for cell, at, (w, h), k in zip(cells, pages, drawn, scales):
            row, col = divmod(cell, cols)
            x, y = left + col * (wide + SPACE) + (wide - w) / 2, top + row * (high + LABEL + SPACE) + (high - h) / 2
            out.append({'at': at, 'box': (round(x), round(y), w, h), 'scale': k, 'photo': None})
        return out, (W, H)

    def draw(self, gen):
        """Draw the sheet with the page of the window.  ``gen``: as long as it is the window's, nothing newer was asked for."""
        win, c = self.win, self.win.canvas
        rows = win._rows()
        sides = self._sides()
        on = self._cells(self._here(sides), sides)
        before = {(t['at'], t['box']): t['photo'] for t in self.tiles}
        self.tiles, (W, H) = self._lay([rows[i] for i, _ in on], [cell for _, cell in on])
        self._plan = win.session.plan
        c.delete('all')
        c.configure(scrollregion=(0, 0, W, H))
        for i, t in enumerate(self.tiles):
            x, y, w, h = t['box']
            c.create_rectangle(x, y, x + w, y + h, outline=MUTED, dash=(2, 4), tags=('empty%d' % i,))
            c.create_text(x + w / 2, y + h + 3, text=win.session.page_label(*t['at']), anchor='n', fill=MUTED, tags=('label%d' % i,))
            t['photo'] = before.get((t['at'], t['box']))                       # the old picture until the new one is there
            if t['photo'] is not None:
                c.create_image(x, y, image=t['photo'], anchor='nw', tags=('tile%d' % i,))
        release_pending_images()
        self.overlay()
        self._next(gen, 0, self.kind())

    def _next(self, gen, i, kind):
        win, s = self.win, self.win.session
        if i >= len(self.tiles):
            return
        t = self.tiles[i]
        (pi, nth), scale = t['at'], t['scale']

        def work():
            return s.draw_added(pi, nth, scale) if nth and kind == 'rebuilt' else s.draw(pi, scale)[kind == 'original']

        def done(img, err):
            if gen != win._gen or not win.winfo_exists():
                return
            if err is not None:                                                # the others can still be looked at
                win.status('Page %s cannot be drawn: %s' % (s.page_label(pi, nth), err), 'fail')
            else:
                c = win.canvas
                c.delete('tile%d' % i, 'empty%d' % i)
                release_pending_images()
                t['photo'] = SafePhoto(img, master=c)
                c.create_image(*t['box'][:2], image=t['photo'], anchor='nw', tags=('tile%d' % i,))
                c.tag_raise('overlay')
            self._next(gen, i + 1, kind)
        run_async(win, work, done)

    def overlay(self):
        """A frame around the page of the window; blocks that collide or do not fit, and all text blocks, where they are asked for."""
        win, c, s = self.win, self.win.canvas, self.win.session
        if self._plan is None or s.plan is None:
            return
        for i, t in enumerate(self.tiles):
            (x0, y0, w, h), (pi, nth), k = t['box'], t['at'], t['scale']
            here = t['at'] == (win.pi, win.nth)
            c.itemconfigure('label%d' % i, fill=FG if here else MUTED)
            if here:
                c.create_rectangle(x0 - 3, y0 - 3, x0 + w + 2, y0 + h + 2, outline=SELECT_OUTLINE, width=2, tags=('overlay',))
            if nth or added.instead(s.plan, pi):                               # the places of the blocks are those of the page itself
                continue
            rebuilt = self.kind() == 'rebuilt'
            sx, sy = s.shift(pi) if rebuilt else (0, 0)
            bad = {ch['block']: ch['kind'] for ch in reversed(s.checks_for(pi)) if ch.get('block') and ch['kind'] in ('collision', 'overflow')} \
                if win.show_checks.get() else {}
            for b in s.doc['pages'][pi]['blocks']:
                bid = b['block_id']
                col = CHECK_COLORS[bad[bid]] if bid in bad else BLOCK_OUTLINE if win.show_blocks.get() and b['kind'] == 'text' else None
                if col is None:
                    continue
                mx, my = s.moved(pi, bid) if rebuilt else (0, 0)
                x1, y1, x2, y2 = [(v + d) * k for v, d in zip(b['bbox'], (sx + mx, sy + my, sx + mx, sy + my))]
                c.create_rectangle(x0 + x1 - 1, y0 + y1 - 1, x0 + x2 + 1, y0 + y2 + 1, outline=col, width=2 if bid in bad else 1, tags=('overlay',))
