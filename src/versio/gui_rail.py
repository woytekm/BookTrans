"""The bar at the left of the main window: the screens and the steps of the work as line icons.

A mark on a step says how it stands (``workflow.steps``): a number (scans, words, texts or pages to do), a dot (the next step), a
tick (done), an arc that turns (running); an icon that is dimmed waits for an earlier step.  The name and the reason are
shown while the pointer is on it.
"""
import re
import tkinter as tk
import tkinter.font as tkfont

import gui_widgets as gw
from gui_icons import ICONS, icon_font

WIDTH, HEIGHT = 68, 46


def count_in(note):
    """The number a remark such as '33 uncertain' starts with, as shown on the icon ('' without one)."""
    m = re.match(r'(\d+) ', note)
    return '' if not m or m.group(1) == '0' else m.group(1) if len(m.group(1)) < 3 else '99+'


class RailButton(tk.Canvas):
    """One icon.  Works like a button: click, Tab with Return or space, ``invoke``, ``state``."""

    def __init__(self, rail, name, title, command, letter):
        super().__init__(rail, background=gw.RAIL, highlightthickness=0, borderwidth=0, takefocus=1, width=WIDTH, height=HEIGHT)
        self.rail, self.name, self.title, self.command, self.letter = rail, name, title, command, letter
        self._state, self._step, self.note, self._over, self.current, self._turn, self._badge = 'normal', '', '', False, False, None, None
        self.bind('<ButtonRelease-1>', self._released)
        self.bind('<Enter>', lambda _e: self._point(True))
        self.bind('<Leave>', lambda _e: self._point(False))
        self.bind('<FocusIn>', lambda _e: self._point(True))
        self.bind('<FocusOut>', lambda _e: self._point(False))
        self.bind('<Return>', lambda _e: self.invoke())
        self.bind('<space>', lambda _e: self.invoke())
        self.draw()

    def _released(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():       # moved away before letting go: no click
            self.invoke()

    def _point(self, on):
        self._over = on
        self.draw()
        self.rail.hint(self if on else None)

    def invoke(self):
        if self._state != 'disabled':
            self.rail.hint(None)
            self.command()

    def show(self, step='', note=''):
        """``step``: 'done', 'todo' (the next one), 'wait' or ''."""
        self._step, self.note = step, note
        self.draw()

    def set_state(self, state):
        self._state = state
        self.configure(takefocus=0 if state == 'disabled' else 1)
        self.draw()

    @property
    def state(self):
        return self._state

    def turn(self, angle):
        """The arc of a step that is running, at ``angle``; None: it is not running."""
        if angle != self._turn:
            self._turn = angle
            self.draw()

    def mark(self):
        """What the icon carries: 'run', a number, 'dot', 'tick' or ''."""
        if self._state == 'disabled':
            return ''
        if self._turn is not None:
            return 'run'
        if self._step == 'done':
            return 'tick'
        return count_in(self.note) if self._step in ('todo', '') and count_in(self.note) else 'dot' if self._step == 'todo' else ''

    def draw(self):
        self.delete('all')
        x, y = WIDTH // 2, HEIGHT // 2
        dim = self._state == 'disabled' or self._step == 'wait'
        colour = gw.FG if (self._over and self._state != 'disabled') or self.current else gw.LINE if dim else gw.MUTED
        if self.current:
            self.create_rectangle(0, 8, 3, HEIGHT - 8, fill=gw.ACCENT, width=0)
        font = self.rail.icons
        self.create_text(x, y, text=ICONS[self.name] if font else self.letter, font=font or self.rail.letters, fill=colour, tags='icon')
        mark = self.mark()
        if mark == 'run':
            self.create_oval(x - 19, y - 19, x + 19, y + 19, outline=gw.BORDER, width=2)
            self.create_arc(x - 19, y - 19, x + 19, y + 19, start=self._turn, extent=-100, style='arc', outline=gw.ACCENT, width=2)
        elif mark == 'tick':
            if font:
                self.create_text(x + 15, y + 11, text=ICONS['check'], font=self.rail.small_icons, fill=gw.OK)
        elif mark == 'dot':
            self._badge = gw.SafePhoto(gw.rounded_box((9, 9), gw.ACCENT, radius=4), master=self)
            self.create_image(x + 15, y - 12, image=self._badge)
        elif mark:
            w = max(17, self.rail.digits.measure(mark) + 9)
            self._badge = gw.SafePhoto(gw.rounded_box((w, 16), gw.ACCENT if self._step == 'todo' else gw.BORDER, radius=8), master=self)
            left = min(x + 4, WIDTH - w - 3)
            self.create_image(left, y - 20, image=self._badge, anchor='nw')
            self.create_text(left + w / 2, y - 12, text=mark, font=self.rail.digits, fill=gw.ON_ACCENT if self._step == 'todo' else gw.FG)


class Rail(tk.Frame):
    def __init__(self, master, screens, steps, tools, last):
        """Lists of (name, title, command): at the top, the steps, below them, at the foot.  ``self.buttons``: name -> button."""
        super().__init__(master, background=gw.RAIL, width=WIDTH)
        self.icons, self.small_icons = icon_font(self, 25), icon_font(self, 13)
        self.letters = tkfont.nametofont('TkDefaultFont').copy()
        self.digits = tkfont.nametofont('TkDefaultFont').copy()
        self.digits.configure(size=10 if gw.MAC else 8, weight='bold')
        self.buttons, self._hint, self._due = {}, None, None
        for k, group in enumerate((screens, steps, tools)):
            if k:
                tk.Frame(self, background=gw.BORDER, height=1, width=28).pack(pady=8)
            for name, title, command in group:
                self._add(name, title, command).pack(side='top')
        for name, title, command in reversed(last):
            self._add(name, title, command).pack(side='bottom', pady=(0, 6))

    def _add(self, name, title, command):
        b = self.buttons[name] = RailButton(self, name, title, command, str(len(self.buttons)) if self.buttons else '\u2261')
        return b

    def select(self, name):
        for n, b in self.buttons.items():
            b.current = n == name
            b.draw()

    def draw(self):
        for b in self.buttons.values():
            b.draw()

    def hint(self, button):
        """The name of ``button`` and how it stands, beside it, after a moment; None: away with it."""
        if self._due:
            self.after_cancel(self._due)
            self._due = None
        if self._hint is not None:
            self._hint.destroy()
            self._hint = None
        if button is not None:
            self._due = self.after(300, self._show_hint, button)

    def _show_hint(self, button):
        self._due = None
        top = self.winfo_toplevel()
        h = self._hint = tk.Frame(top, background=gw.PANEL, padx=11, pady=7)
        tk.Label(h, text=button.title, background=gw.PANEL, foreground=gw.FG, borderwidth=0).pack(anchor='w')
        if button.note:
            tk.Label(h, text=button.note, background=gw.PANEL, foreground=gw.MUTED, borderwidth=0).pack(anchor='w', pady=(2, 0))
        h.place(x=self.winfo_rootx() - top.winfo_rootx() + WIDTH - 2, y=button.winfo_rooty() - top.winfo_rooty() + HEIGHT // 2, anchor='w')
        h.lift()
