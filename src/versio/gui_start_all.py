"""The question before *Start all stages*: a table of what will be done again, what is done for the first time and what stays.

``scan_rows`` and ``text_rows`` make the rows (no window needed), ``StartAllDialog`` shows them.  A row is
``(what, how many or None, which or why, kind)``; the kind gives the colour: ``work`` for what is done again or anew,
``stay`` for what is left as it is, ``warn`` for what is probably not wanted."""
import json
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont, ttk

import spreads
from gui_widgets import LINE, MUTED, STATUS_COLORS

WHY = (('prompt', 'Translate again', 'last translated with another prompt'),
       ('model', 'Translate again', 'last translated with another model'),
       ('other', 'Translate again', 'other glossary entries, or another sentence before them'),
       ('new', 'Translate', 'no translation yet, or the German text changed'))


def scan_rows(project, stems, what, redo):
    """What the pipeline does with the scans ``stems``.  ``what``: the choice on the screen; ``redo``: the stems it names, with those
    whose settings changed."""
    out = [s for s in stems if (project.scans.get(s) or {}).get('leave_out')]
    book = [s for s in stems if s not in out]
    done = [s for s in book if spreads.spread_state(project.book_dir(), s) == 'done'] if len(stems) > 1 else \
        [s for s in book if project.status()['processed']]                  # (a single scan has its stages elsewhere)
    again = [s for s in done if what == 'scratch' or s in redo]
    rows = [('Read again', again, 'work'), ('Read for the first time', [s for s in book if s not in done], 'work'),
            ('Keep as they are', [s for s in done if s not in again], 'stay'), ('Left out of the book', out, 'stay')]
    return [(name, len(which), 'all' if len(which) == len(stems) else spreads.compact(which, stems), kind) for name, which, kind in rows if which], again


def texts_on(document, stems):
    """How many texts of the finished book stand, at least in part, on these scans."""
    try:
        doc = json.loads(Path(document).read_text(encoding='utf-8'))
        return len({b['unit_id'] for p in doc['pages'] if Path(str(p.get('source_tiff') or '')).stem in set(stems)
                    for b in p['blocks'] if b.get('unit_id')})
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def text_rows(outlook, rereads=0):
    """What the translation does with the texts as they are now (``Project.translation_outlook``).  ``rereads``: how many stand on scans
    that are read again (``texts_on``); which of them come out different is not known before."""
    if not outlook:
        return []
    rows = [(name, outlook[k], why, 'work') for k, name, why in WHY if outlook[k]]
    if outlook['ready']:
        rows.append(('Keep as they are', outlook['ready'], 'translated already, not sent', 'stay'))
    if rereads:
        rows.append(('May change', 'up to %d' % rereads, 'on the scans that are read again: translated again where the German text comes out different', 'warn'))
    return rows


class StartAllDialog(tk.Toplevel):
    """``sections``: [(title, rows)]; ``notes``: sentences below the table.  ``result``: True after *Start*."""

    WRAP = 400              # px: the last column

    def __init__(self, master, sections, notes=()):
        super().__init__(master)
        self.title('Start all stages?')
        self.transient(master)
        self.resizable(False, False)
        self.result = False
        self.cells = []                                     # [(what, how many, which)] as shown
        f = ttk.Frame(self, padding=18)
        f.pack(fill='both', expand=True)
        t = self.table = ttk.Frame(f)
        t.pack(fill='x')
        t.columnconfigure(2, weight=1)
        bold = tkfont.nametofont('TkDefaultFont').copy()
        bold.configure(weight='bold')
        self.bold = bold                                    # (a font lives as long as somebody holds it)
        r = 0
        for title, rows in sections:
            if not rows:
                continue
            ttk.Label(t, text=title, font=bold).grid(row=r, column=0, columnspan=3, sticky='w', pady=(14 if r else 0, 3))
            tk.Frame(t, height=1, background=LINE).grid(row=r + 1, column=0, columnspan=3, sticky='ew', pady=(0, 4))
            r += 2
            for what, many, which, kind in rows:
                many = '' if many is None else str(many)
                main = {'stay': MUTED, 'warn': STATUS_COLORS['warn']}.get(kind)
                colour = {'foreground': main} if main else {}
                ttk.Label(t, text=what, **colour).grid(row=r, column=0, sticky='nw', pady=2)
                ttk.Label(t, text=many, **({'font': bold} if kind == 'work' else {}), **colour).grid(row=r, column=1, sticky='ne', padx=(24, 20), pady=2)
                ttk.Label(t, text=which, wraplength=self.WRAP, justify='left', foreground=main or MUTED).grid(row=r, column=2, sticky='nw', pady=2)
                self.cells.append((what, many, which))
                r += 1
        self.notes = '\n\n'.join(notes)
        if notes:
            ttk.Label(f, text=self.notes, wraplength=640, justify='left').pack(anchor='w', pady=(16, 0))
        bar = ttk.Frame(f)
        bar.pack(fill='x', pady=(18, 0))
        self.cancel_btn = ttk.Button(bar, text='Cancel', command=self.destroy)
        self.cancel_btn.pack(side='right')
        self.start_btn = ttk.Button(bar, text='Start', style='Accent.TButton', command=self.ok)
        self.start_btn.pack(side='right', padx=6)
        self.bind('<Return>', lambda e: self.destroy() if self.focus_get() is self.cancel_btn else self.ok())
        self.bind('<Escape>', lambda e: self.destroy())
        self.geometry('+%d+%d' % (master.winfo_rootx() + 180, master.winfo_rooty() + 80))
        self.start_btn.focus_set()
        self.bind('<Map>', self._modal)

    def _modal(self, _event=None):
        """The screen waits for the answer (a grab is only possible once the window is on the screen)."""
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def ok(self):
        self.result = True
        self.destroy()
