"""The *Move* tab of the render window: give one or several blocks of a page another place (``moves.py``).

While the tab is in front the mouse belongs to it: a click selects (Shift adds or removes), a drag moves the selection on the
rebuilt page, a drag that starts beside every block draws a frame that selects, the arrow keys move by 1 px (Shift: 10).  Moves are
saved at once with the other adjustments (``review/render_overrides.json``) and put on the finished layout, so only the page is
drawn again, not the book laid out.
"""
import tkinter as tk
from tkinter import messagebox, ttk

import moves as MV
from gui_widgets import MOD, MOD_LABEL, MUTED, SELECT_OUTLINE

DRAG = 4                         # px on screen: less is a click
WAIT = 250                       # ms after the last arrow key before the move is saved and drawn


def _px(v):
    return ('%+.1f' % v).rstrip('0').rstrip('.') if v else '0'


def moved_text(move):
    """(0, -46) -> '46 px up'."""
    dx, dy = move
    out = ['%s px %s' % (_px(abs(v)).lstrip('+'), words[v > 0]) for v, words in ((dx, ('left', 'right')), (dy, ('up', 'down'))) if v]
    return ', '.join(out) or 'at its original place'


class MoveTab(ttk.Frame):
    HINT = 'click: select   Shift + click: add   drag: move, or draw a frame   arrows: 1 px, Shift 10 px'

    def __init__(self, win):
        super().__init__(win.nb, padding=10)
        self.win = win
        self.sel = []                          # ids of the selected items of the page
        self.items = []
        self.undo_stack = []                   # [(page index, {id: (dx, dy) before})]
        self._drag = None                      # {'kind': 'move'|'frame', 'from': canvas point, 'to':, 'hit':, 'shift':, 'moved':}
        self._nudge = [0, 0]                   # arrow keys not saved yet
        self._job = None
        self.columnconfigure(0, weight=1)
        self.info = ttk.Label(self, text='', wraplength=350, justify='left')
        self.info.grid(row=0, column=0, sticky='w', pady=(0, 8))

        def row(r, *buttons):
            f = ttk.Frame(self)
            f.grid(row=r, column=0, sticky='w', pady=3)
            out = []
            for text, width, cmd in buttons:
                b = ttk.Button(f, text=text, width=width, command=cmd)
                b.pack(side='left', padx=(0, 6))
                out.append(b)
            return out
        ttk.Label(self, text='Selection', font=('TkDefaultFont', 11, 'bold')).grid(row=1, column=0, sticky='w', pady=(4, 0))
        self.above_btn, self.below_btn = row(2, ('+ All above', 14, lambda: self.extend(True)), ('+ All below', 14, lambda: self.extend(False)))
        self.all_btn, self.none_btn = row(3, ('Whole page', 14, self.select_all), ('None', 14, lambda: self.select([])))
        ttk.Label(self, text='Move by', font=('TkDefaultFont', 11, 'bold')).grid(row=4, column=0, sticky='w', pady=(12, 0))
        f = ttk.Frame(self)
        f.grid(row=5, column=0, sticky='w', pady=3)
        self.amount = tk.StringVar(value='10')
        self.amount_entry = ttk.Entry(f, textvariable=self.amount, width=6)
        self.amount_entry.pack(side='left', padx=(0, 4))
        ttk.Label(f, text='pixels of the page').pack(side='left')
        cross = ttk.Frame(self)                            # the directions around the way back
        cross.grid(row=6, column=0, sticky='w', pady=(6, 3))

        def key(text, r, col, cmd):
            b = ttk.Button(cross, text=text, width=8, command=cmd)
            b.grid(row=r, column=col, padx=3, pady=3)
            return b
        self.way_btns = [key(text, r, col, lambda d=(col - 1, r - 1): self.move_by_amount(*d)) for text, r, col in (
            ('\u2190 Left', 1, 0), ('\u2192 Right', 1, 2), ('\u2191 Up', 0, 1), ('\u2193 Down', 2, 1))]
        self.home_btn = key('Reset', 1, 1, self.back_home)
        self.undo_btn = key('Undo', 3, 1, self.undo)
        self.undo_btn.grid(pady=(12, 3))
        ttk.Label(self, foreground=MUTED, wraplength=350, justify='left',
                  text='Reset: back to the original place. Undo: takes back the last move. A block goes exactly where you put it; nothing else gives way. The dots and the page number of a contents '
                       'entry go with it. %s+Z on the page: undo.' % MOD_LABEL
                  ).grid(row=8, column=0, sticky='w', pady=(12, 0))
        c = win.canvas
        for key, d in (('Left', (-1, 0)), ('Right', (1, 0)), ('Up', (0, -1)), ('Down', (0, 1))):
            c.bind('<%s>' % key, lambda _e, d=d: self.nudge(*d))
            c.bind('<Shift-%s>' % key, lambda _e, d=d: self.nudge(10 * d[0], 10 * d[1]))
        c.bind('<%s-z>' % MOD, lambda _e: self.undo() if self.active() else None)
        self.refresh()

    # ------------------------------------------------------------------ state
    def active(self):
        return self.win.nb.select() == str(self) and not self.win.sheet.grid          # among several pages nothing is moved

    def shown(self):
        """The tab in front changed."""
        if self.active():
            ids = [it['id'] for it in self.items]
            if not self.sel and self.win.sel in ids:
                self.select([self.win.sel])
        else:
            self._drag = None
            self.flush()

    def reset(self):
        """The book is read again: what was selected or could be undone may be gone."""
        self.flush()
        self.sel, self.items, self.undo_stack, self._drag = [], [], [], None

    def moving(self):
        """In the middle of a drag, or of steps with the keys that are not saved yet."""
        return self._drag is not None or any(self._nudge)

    def page_left(self):
        self.flush()
        self.sel, self._drag = [], None

    def refresh(self):
        """The items of the page and the state of the controls."""
        s = self.win.session
        self.items = s.move_items(self.win.pi) if s.plan is not None and not self.win.nth else []
        ids = {it['id'] for it in self.items}
        self.sel = [i for i in self.sel if i in ids]
        self._state()

    def _state(self):
        chosen = [it for it in self.items if it['id'] in self.sel]
        if not self.items:
            text = 'Nothing to move on this page.' if self.win.session.plan is not None else ''
        elif not chosen:
            text = 'Click a block on the page, or draw a frame around several.'
        else:
            text = chosen[0]['label'].capitalize() if len(chosen) == 1 else '%d blocks selected' % len(chosen)
            places = {it['move'] for it in chosen}
            text += ': ' + (moved_text(places.pop()) if len(places) == 1 else 'moved by different amounts')
        self.info.configure(text=text)
        on = lambda yes: 'normal' if yes else 'disabled'
        for w in (self.above_btn, self.below_btn, self.none_btn, self.amount_entry, *self.way_btns):
            w.configure(state=on(chosen))
        self.all_btn.configure(state=on(self.items))
        self.home_btn.configure(state=on(any(it['move'] != (0.0, 0.0) for it in chosen)))
        self.undo_btn.configure(state=on(self.undo_stack))

    # ------------------------------------------------------------------ selection
    def select(self, ids):
        self.flush()
        self.sel = list(ids)
        self._state()
        self.win._overlay()

    def select_all(self):
        self.select([it['id'] for it in self.items])

    def extend(self, above):
        self.flush()
        self.select(MV.beside(self.items, self.sel, above))

    # ------------------------------------------------------------------ mouse and keys
    def _point(self, e):
        """The mouse on the canvas and on the page: (canvas x, y, panel, page x, page y)."""
        w = self.win
        x, y = w.canvas.canvasx(e.x), w.canvas.canvasy(e.y)
        kind = w.panel_at(x)
        off, (sx, sy) = next(((o, sh) for k, o, sh in w._panels if k == kind), (0, (0, 0)))
        return x, y, kind, (x - w._origin[0] - off) / w._scale - sx, (y - w._origin[1]) / w._scale - sy

    def press(self, e):
        self.flush()
        if not self.items or not self.win._panels:
            return
        x, y, kind, px, py = self._point(e)
        on = MV.hit(self.items, px, py, home=kind == 'original')
        shift = bool(e.state & 0x1)
        drags = on is not None and kind == 'rebuilt' and not shift
        if drags and on not in self.sel:
            self.select([on])
        self._drag = {'kind': 'move' if drags else 'frame', 'from': (x, y), 'to': (x, y), 'hit': on, 'shift': shift,
                      'panel': kind, 'moved': False}

    def motion(self, e):
        d = self._drag
        if d is None:
            return
        d['to'] = (self.win.canvas.canvasx(e.x), self.win.canvas.canvasy(e.y))
        d['moved'] = d['moved'] or max(abs(a - b) for a, b in zip(d['from'], d['to'])) >= DRAG
        if d['moved']:
            self.overlay()

    def _delta(self):
        """How far the selection is being moved and not saved yet, in page px."""
        d = self._drag
        if d and d['kind'] == 'move' and d['moved']:
            return tuple(int(round((b - a) / self.win._scale)) for a, b in zip(d['from'], d['to']))
        return tuple(self._nudge)

    def release(self, e):
        if self._drag is None:
            return
        self.motion(e)
        d = self._drag
        if not d['moved']:
            self._drag = None
            if d['shift'] and d['hit'] is not None:
                self.select([i for i in self.sel if i != d['hit']] if d['hit'] in self.sel else self.sel + [d['hit']])
            elif not d['shift']:
                self.select([d['hit']] if d['hit'] is not None else [])
        elif d['kind'] == 'move':
            delta = self._delta()
            self._drag = None
            self.move(*delta)
        else:
            self._drag = None
            self.select(self._framed(d))

    def _framed(self, d):
        w = self.win
        off, (sx, sy) = next((o, sh) for k, o, sh in w._panels if k == d['panel'])
        xs, ys = zip(d['from'], d['to'])
        x1, x2 = sorted((x - w._origin[0] - off) / w._scale - sx for x in xs)
        y1, y2 = sorted((y - w._origin[1]) / w._scale - sy for y in ys)
        box = lambda it: it['home'] if d['panel'] == 'original' else it['at']
        inside = [it['id'] for it in self.items if x1 < (box(it)[0] + box(it)[2]) / 2 < x2 and y1 < (box(it)[1] + box(it)[3]) / 2 < y2]
        return self.sel + [i for i in inside if i not in self.sel] if d['shift'] else inside

    def nudge(self, dx, dy):
        if not self.active() or not self.sel or self._drag:
            return None
        self._nudge = [self._nudge[0] + dx, self._nudge[1] + dy]
        if self._job is not None:
            self.after_cancel(self._job)
        self._job = self.after(WAIT, self.flush)
        self.overlay()
        return 'break'

    def flush(self):
        """Save what the arrow keys have moved."""
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        d, self._nudge = self._nudge, [0, 0]
        if any(d):
            self.move(*d)

    # ------------------------------------------------------------------ moving
    def move(self, dx, dy):
        """Move the selection by so many page px from where it is."""
        if self.sel and (dx or dy):
            now = self.win.session.saved_moves(self.win.pi, self.sel)
            self._put({i: (x + dx, y + dy) for i, (x, y) in now.items()}, now)
        else:
            self.win._overlay()

    def move_by_amount(self, right, down):
        """A direction button: (1, 0) is to the right, (0, -1) up, by the typed pixels."""
        self.flush()
        try:
            n = float(self.amount.get().strip().replace(',', '.'))
        except ValueError:
            n = 0
        if not 0 < n < 5000:                               # nan too
            messagebox.showerror('Move', 'Type how many pixels to move, for example 23. The button gives the direction.', parent=self.win)
            return
        self.move(n * right, n * down)

    def back_home(self):
        self.flush()
        self._put({i: (0, 0) for i in self.sel}, self.win.session.saved_moves(self.win.pi, self.sel))

    def undo(self):
        self.flush()
        if not self.undo_stack:
            return
        pi, before = self.undo_stack.pop()
        if (pi, 0) != (self.win.pi, self.win.nth):
            self.win.show_page(pi)
            if self.win.pi != pi:                          # a text with changes was not left
                self.undo_stack.append((pi, before))
                return
        self.sel = list(before)
        self._put(before)

    def _put(self, moves, before=None):
        w = self.win
        try:
            w.session.set_moves(w.pi, moves)
        except (ValueError, OSError) as e:
            messagebox.showerror('Move', str(e), parent=w)
            w._overlay()
            return
        if before is not None:
            self.undo_stack.append((w.pi, before))
        if w._busy or w.session.plan is None:              # the layout on its way takes it along
            self._state()
            return
        w.session.place()
        w.moved()
        self.refresh()
        w._overlay()

    # ------------------------------------------------------------------ drawing
    def overlay(self):
        """The selection, where it would stand now, and the frame being drawn."""
        w, c = self.win, self.win.canvas
        c.delete('move')
        dx, dy = self._delta()
        for kind, off, (sx, sy) in w._panels:
            ox, oy = w._origin[0] + off, w._origin[1]
            for it in self.items:
                if it['id'] in self.sel:
                    box, d = (it['home'], (sx, sy)) if kind == 'original' else (it['at'], (sx + dx, sy + dy))
                    x1, y1, x2, y2 = [v * w._scale for v in MV.shifted(box, d)]
                    c.create_rectangle(ox + x1 - 3, oy + y1 - 2, ox + x2 + 3, oy + y2 + 2, outline=SELECT_OUTLINE,
                                       width=1 if kind == 'original' else 2, tags=('overlay', 'move'))
        d = self._drag
        if d and d['kind'] == 'frame' and d['moved']:
            c.create_rectangle(*d['from'], *d['to'], outline=SELECT_OUTLINE, dash=(3, 3), tags=('overlay', 'move'))
