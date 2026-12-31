"""The recent projects on the start page: the list of *File › Open recent* with the names of the books, to be opened with a click."""
import json
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import ttk

import gui_widgets as gw

HIGH = 46


def name_of(path):
    """The name of the project in a folder; without a readable one, the name of the folder."""
    try:
        name = json.loads((Path(path) / 'project.json').read_text(encoding='utf-8')).get('name')
    except (OSError, ValueError, AttributeError):
        name = None
    return str(name) if name else Path(path).name


def short_path(path):
    home = str(Path.home())
    return '~' + str(path)[len(home):] if str(path).startswith(home + '/') else str(path)


class RecentRow(tk.Canvas):
    """One project: its name, below it its folder.  Works like a button: click, Tab with Return or space, ``invoke``."""

    def __init__(self, master, path, command):
        super().__init__(master, height=HIGH, width=640, background=gw.BG, highlightthickness=0, borderwidth=0, takefocus=1, cursor='hand2')
        self.path, self.name, self.command, self._over = path, name_of(path), command, False
        self.big = tkfont.nametofont('TkDefaultFont')
        self.small = self.big.copy()
        self.small.configure(size=11 if gw.MAC else 8)
        for ev, on in (('<Enter>', True), ('<Leave>', False), ('<FocusIn>', True), ('<FocusOut>', False)):
            self.bind(ev, lambda _e, on=on: self._point(on))
        self.bind('<ButtonRelease-1>', self._released)
        self.bind('<Return>', lambda _e: self.invoke())
        self.bind('<space>', lambda _e: self.invoke())
        self.bind('<Configure>', lambda _e: self.draw())

    def _point(self, on):
        self._over = on
        self.draw()

    def _released(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():       # moved away before letting go: no click
            self.invoke()

    def invoke(self):
        self.command(self.path)

    def draw(self):
        self.delete('all')
        width = self.winfo_width()
        if self._over:
            gw.rounded_ground(self, width, HIGH, gw.PANEL)
        for y, text, font, colour in ((15, self.name, self.big, gw.FG), (32, short_path(self.path), self.small, gw.MUTED)):
            self.create_text(10, y, text=gw.shorten_middle(text, width - 20, font.measure), font=font, fill=colour, anchor='w', tags='text')


class RecentProjects(ttk.Frame):
    """``show``: the folders, the last one first; nothing is seen when there are none."""

    def __init__(self, master, command):
        super().__init__(master)
        self.command, self.rows = command, []

    def show(self, paths):
        for w in self.winfo_children():
            w.destroy()
        self.rows = []
        if not paths:
            ttk.Frame(self, height=1).pack()                         # so that the space of the old list is given back
            return
        ttk.Label(self, text='Recent projects', foreground=gw.MUTED).pack(anchor='w', pady=(0, 6))
        for p in paths:
            r = RecentRow(self, p, self.command)
            r.pack(anchor='w', padx=(0, 0))
            self.rows.append(r)
