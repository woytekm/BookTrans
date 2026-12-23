"""The word window: correct the marked words of a page one after another.

Opened by a click on a mark in the OCR correction window.  From top to bottom: the word's status in its colour, the word
in a text box, a line with the candidates (or what the OCR read), and the buttons.  *Write* puts the word into its text
block and saves it, and the window stays; *Previous* / *Next* go to the neighbouring marks of the page in reading order
(classes switched off in the correction window are skipped); *Close* leaves without writing.
"""
import tkinter as tk
from tkinter import ttk

from gui_widgets import CLASS_COLORS, CLASS_LABELS, MUTED, NOTE_FG, STATUS_COLORS


def candidates_text(m):
    """The message at the bottom of the window for a mark (``''`` when there is nothing to say)."""
    if m['kind'] == 'flag':
        cands = [str(c) for c in m.get('candidates') or [] if c and c != m['token']]
        s = 'Candidates: %s' % ', '.join(cands[:6]) if cands else ''
        d = m.get('decision') or ''
        if d.startswith('replaced:'):
            s += '%sYou decided: replace with „%s” (applied by the next pipeline run).' % ('\n' if s else '', d.split(':', 1)[1])
        return s
    return 'The OCR read: %s' % m['token'] if m.get('token') else ''


class WordWindow(tk.Toplevel):
    """``win``: the ``CorrectionWindow``, which finds, writes and shows the words (``word_at``, ``write_word``, ...)."""

    def __init__(self, win, mark):
        super().__init__(win)
        self.win, self.mark, self.shown = win, mark, None      # shown: the word in the text when the box was filled
        self.title('Word – page %d' % win.page_no)
        self.resizable(False, False)
        self.transient(win)
        body = ttk.Frame(self, padding=(12, 10))
        body.pack(fill='both', expand=True)
        top = ttk.Frame(body)
        top.pack(fill='x')
        self.colour = tk.Label(top, text='■', font=('TkDefaultFont', 14))
        self.colour.pack(side='left')
        self.state_lbl = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.state_lbl.pack(side='left', padx=(4, 16))
        self.count = ttk.Label(top, text='', foreground=MUTED)
        self.count.pack(side='right')
        self.var = tk.StringVar(master=self)
        self.entry = ttk.Entry(body, textvariable=self.var, width=36, font=('TkDefaultFont', 16))
        self.entry.pack(fill='x', pady=(8, 8))
        bb = ttk.Frame(body)
        bb.pack(fill='x')
        self.prev_btn = ttk.Button(bb, text='Previous', command=lambda: self.go(-1))
        self.prev_btn.pack(side='left')
        self.next_btn = ttk.Button(bb, text='Next', command=lambda: self.go(1))
        self.next_btn.pack(side='left', padx=6)
        self.close_btn = ttk.Button(bb, text='Close', command=self.destroy)
        self.close_btn.pack(side='right')
        self.write_btn = ttk.Button(bb, text='Write', command=self.write)
        self.write_btn.pack(side='right', padx=6)
        self.result = ttk.Label(body, text='', wraplength=400, justify='left')
        self.result.pack(fill='x', pady=(8, 0))
        self.message = ttk.Label(body, text='', wraplength=400, justify='left')
        self.message.pack(fill='x', pady=(2, 0))
        for key, fn in (('<Return>', self.write), ('<KP_Enter>', self.write), ('<Escape>', self.destroy),
                        ('<Up>', lambda: self.go(-1)), ('<Down>', lambda: self.go(1))):
            self.entry.bind(key, lambda _e, fn=fn: (fn(), 'break')[1])
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.show(mark)
        self.update_idletasks()                                 # over the text pane: the page stays visible
        x = win.winfo_rootx() + max(0, (win.winfo_width() - self.winfo_reqwidth()) // 2)
        self.geometry('+%d+%d' % (x, win.editor.winfo_rooty() + 10))

    # ------------------------------------------------------------------ showing a mark
    def show(self, mark, note=''):
        """Fill the window for ``mark`` and point at its word on the page and in the text."""
        self.mark = mark
        self._fill()
        self._status()
        self._say(note, NOTE_FG)
        self.win.show_mark(mark)
        self.entry.focus_set()

    def _fill(self):
        cur = self.win.word_at(self.mark)
        self.shown = cur[1][cur[2]:cur[3]] if cur else None
        self.var.set(self.shown or '')
        self.entry.selection_range(0, 'end')
        self.entry.icursor('end')
        self.write_btn.configure(state='normal' if self.shown else 'disabled')

    def _status(self):
        m = self.mark
        self.colour.configure(foreground=CLASS_COLORS[m['cls']])
        self.state_lbl.configure(text=CLASS_LABELS[m['cls']])
        s = candidates_text(m)
        if not self.shown:
            s = 'The word is not in the text any more.' + ('\n' + s if s else '')
        self.message.configure(text=s)
        marks = self.win.word_marks()
        i = next((k for k, x in enumerate(marks) if self.win.same_mark(x, m)), None)
        self.count.configure(text='%s of %d' % ('–' if i is None else i + 1, len(marks)))
        for btn, d in ((self.prev_btn, -1), (self.next_btn, 1)):
            btn.configure(state='normal' if self.win.neighbour(m, d) else 'disabled')

    def _say(self, text, colour):
        self.result.configure(text=text, foreground=colour)

    def refresh(self):
        """The correction window read its page again: the mark may have another status, or be gone."""
        m = next((x for x in self.win._marks if self.win.same_mark(x, self.mark)), None)
        if m is None:
            self.destroy()
            return
        self.mark = m
        if self.var.get() == (self.shown or ''):                # nothing typed: follow the text
            self._fill()
        self._status()

    # ------------------------------------------------------------------ the buttons
    def write(self):
        """Put the word into the text block and save it; the window stays on the word."""
        if not self.shown:
            return
        new = ' '.join(self.var.get().split())
        if new == self.shown:
            self._say('Nothing to write: the word was not changed.', MUTED)
            return
        ok, text = self.win.write_word(self.mark, self.shown, new)
        if ok:
            self.shown = new
            self.var.set(new)
            self._status()
            self.win.show_mark(self.mark)
        self._say(text, STATUS_COLORS['ok' if ok else 'fail'])

    def go(self, delta):
        """The previous (-1) / next (+1) mark of the page.  A typed word that was not written is dropped, and said so."""
        m = self.win.neighbour(self.mark, delta)
        if m is None:
            return
        typed = ' '.join(self.var.get().split())
        self.show(m, 'Not written: „%s”' % typed if self.shown and typed != self.shown else '')

    def destroy(self):
        if self.win.word_win is self:
            self.win.word_win = None
            self.win.select_mark(None)
        super().destroy()
