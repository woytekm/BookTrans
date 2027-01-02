"""A table of what a run will do again, what it does for the first time and what stays: before *Start all stages*, and on the *Translate* screen.

``scan_rows``, ``text_rows`` and ``source_rows`` make the rows (no window needed), ``WorkTable`` shows them, ``WorkDialog`` asks with them.  A row is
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
    later = spreads.not_in_book(project.book_dir(), book, redo) if what in ('changed', 'redo') and len(stems) > 1 else []
    rows = [('Read again', again, 'work'), ('Read for the first time', [s for s in book if s not in done and s not in later], 'work'),
            ('New, left for later', later, 'stay'),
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


def text_rows(outlook, rereads=0, force=False):
    """What the translation does with the texts as they are now (``Project.translation_outlook``).  ``rereads``: how many stand on scans
    that are read again (``texts_on``); which of them come out different is not known before.  ``force``: the model is asked for all of them."""
    if not outlook:
        return []
    if force:
        return [('Translate again', outlook['total'], 'the whole book: stored answers are not used but replaced', 'work')]
    rows = [(name, outlook[k], why, 'work') for k, name, why in WHY if outlook[k]]
    if outlook['ready']:
        rows.append(('Keep as they are', outlook['ready'], 'translated already, not sent', 'stay'))
    if rereads:
        rows.append(('May change', 'up to %d' % rereads, 'on the scans that are read again: translated again where the German text comes out different', 'warn'))
    return rows


def source_rows(state):
    """What is wrong with the German text a translation would use (``Project.translation_source_state``)."""
    return {'raw': [('Raw OCR text', None, 'chosen in Settings › Translation: without the OCR correction and your edits', 'warn')],
            'missing': [('Not corrected yet', None, 'the raw OCR text would be translated. Run step 3, "Apply to text", first.', 'warn')],
            'old': [('Older than your edits', None, 'your latest edits would not be translated. Run step 3, "Apply to text", first.', 'warn')],
            }.get(state, [])


def resumed_note(outlook):
    return ['An earlier translation with the present prompt did not get to the end: this one goes on from there.'] \
        if outlook and outlook['resumed'] else []


class WorkTable(ttk.Frame):
    """``set(sections, notes)`` shows ``sections``: [(title, rows)], and ``notes``: sentences below the table.  ``wrap``: px of the last
    column."""

    def __init__(self, master, wrap=400, note_wrap=640, gaps=(24, 20)):
        super().__init__(master)
        self.wrap, self.note_wrap, self.gaps = wrap, note_wrap, gaps
        self.bold = tkfont.nametofont('TkDefaultFont').copy()       # (a font lives as long as somebody holds it)
        self.bold.configure(weight='bold')
        self.shown, self.cells, self.notes = None, [], ''           # cells: [(what, how many, which)] as shown
        self.columnconfigure(2, weight=1)

    def set(self, sections, notes=()):
        sections = [(title, rows) for title, rows in sections if rows]
        if self.shown == (sections, list(notes)):
            return
        self.shown = sections, list(notes)
        for w in self.winfo_children():
            w.destroy()
        self.cells, self.notes = [], '\n\n'.join(notes)
        r = 0
        for title, rows in sections:
            ttk.Label(self, text=title, font=self.bold).grid(row=r, column=0, columnspan=3, sticky='w', pady=(14 if r else 0, 3))
            tk.Frame(self, height=1, background=LINE).grid(row=r + 1, column=0, columnspan=3, sticky='ew', pady=(0, 4))
            r += 2
            for what, many, which, kind in rows:
                many = '' if many is None else str(many)
                main = {'stay': MUTED, 'warn': STATUS_COLORS['warn']}.get(kind)
                colour = {'foreground': main} if main else {}
                ttk.Label(self, text=what, **colour).grid(row=r, column=0, sticky='nw', pady=2)
                ttk.Label(self, text=many, **({'font': self.bold} if kind == 'work' else {}), **colour).grid(
                    row=r, column=1, sticky='ne', padx=self.gaps, pady=2)
                ttk.Label(self, text=which, wraplength=self.wrap, justify='left', foreground=main or MUTED).grid(row=r, column=2, sticky='nw', pady=2)
                self.cells.append((what, many, which))
                r += 1
        if notes:
            ttk.Label(self, text=self.notes, wraplength=self.note_wrap, justify='left').grid(
                row=r, column=0, columnspan=3, sticky='w', pady=(16 if r else 0, 0))
        if not self.winfo_children():                                # an empty frame would keep its last height
            tk.Frame(self, height=1).grid(row=0, column=0)


class WorkDialog(tk.Toplevel):
    """The question before a run, with a ``WorkTable``.  ``result``: True after the button ``start``."""

    def __init__(self, master, title, start, sections, notes=()):
        super().__init__(master)
        self.title(title)
        self.transient(master)
        self.resizable(False, False)
        self.result = False
        f = ttk.Frame(self, padding=18)
        f.pack(fill='both', expand=True)
        self.table = WorkTable(f)
        self.table.set(sections, notes)
        self.table.pack(fill='x')
        bar = ttk.Frame(f)
        bar.pack(fill='x', pady=(18, 0))
        self.cancel_btn = ttk.Button(bar, text='Cancel', command=self.destroy)
        self.cancel_btn.pack(side='right')
        self.start_btn = ttk.Button(bar, text=start, style='Accent.TButton', command=self.ok)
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
