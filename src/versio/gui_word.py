"""The word panel beside the page on the *Correct words* screen: the marked words of the page, corrected one after another.

From top to bottom: the word as it is printed, enlarged; its status in its colour; the word in a text box; the buttons; the candidates (or
what the OCR read); the marked words of the page as a list, with a switch for each class.  *Write* puts the word into its text block, saves
it and corrects the later same words of the book (``forward.py``); the word is seen in green for a moment, then the next word to check is
shown (``ONWARD``); *Mark as correct* accepts a flagged word as it is and goes on like *Next*;
*Previous* / *Next* go to the neighbouring marks of the page in reading order (classes switched off are skipped), and after the last one
*Next* goes on to the next page with a flagged word.  What came of it is said in the foot of the window.
"""
import tkinter as tk
from tkinter import ttk

from PIL import Image

from gui_widgets import (CANVAS_BG, CLASS_COLORS, CLASS_LABELS, FG, MOD, MUTED, TREE_FG, SafePhoto, release_pending_images, rounded_box,
                         wrapped)

ONWARD = 1000                        # ms a written word is shown in green before the next word to check
CROP = 66                            # px: the height of the picture of the word
SHORT = {'auto': 'automatic', 'uncertain': 'uncertain', 'watch': 'watch', 'human': 'by hand', 'forward': 'forward'}


def candidates_text(m):
    """What is known about a mark (``''`` when there is nothing to say)."""
    if m.get('cls') == 'forward':
        return 'The OCR read: %s\nCorrected like the same word before it.  Mark as correct confirms it.' % m['token']
    if m['kind'] == 'flag':
        cands = [str(c) for c in m.get('candidates') or [] if c and c != m['token']]
        s = 'Candidates: %s' % ', '.join(cands[:6]) if cands else ''
        d = m.get('decision') or ''
        if d.startswith('replaced:'):
            s += '%sYou decided: replace with „%s” (applied by the next pipeline run).' % ('\n' if s else '', d.split(':', 1)[1])
        return s
    if m.get('rule') == 'ligature' and m['cls'] == 'watch':
        return 'The OCR read: %s\nCorrected as a misread Fraktur ligature.  Mark as correct confirms it.' % m['token']
    return 'The OCR read: %s' % m['token'] if m.get('token') else ''


class WordPanel(ttk.Frame):
    """``win``: the ``CorrectionScreen``, which finds, writes and shows the words (``word_at``, ``write_word``, ...)."""

    def __init__(self, master, win):
        super().__init__(master, padding=(4, 8, 4, 0))
        self.win, self.mark, self.shown = win, None, None      # shown: the word in the text when the box was filled
        self._photo, self._marks, self._onward = None, [], None      # _onward: the timer of ONWARD, with its note
        self.crop = tk.Canvas(self, bg=CANVAS_BG, highlightthickness=0, height=CROP, width=200)
        self.crop.pack(fill='x')
        self.crop.bind('<Configure>', lambda _e: self._draw_word())
        top = ttk.Frame(self)
        top.pack(fill='x', pady=(6, 0))
        self.colour = tk.Label(top, text='\u25a0', font=('TkDefaultFont', 14))
        self.colour.pack(side='left')
        self.count = ttk.Label(top, text='', foreground=MUTED)
        self.count.pack(side='right')
        self.state_lbl = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.state_lbl.pack(side='left', padx=(4, 8))
        self.var = tk.StringVar(master=self)
        self.entry = ttk.Entry(self, textvariable=self.var, width=20, font=('TkDefaultFont', 16))
        self.entry.pack(fill='x', pady=(4, 6))
        b = ttk.Frame(self)
        b.pack(fill='x')
        self.write_btn = ttk.Button(b, style='Accent.TButton', text='Write', command=self.write)
        self.correct_btn = ttk.Button(b, text='Mark as correct', command=self.mark_correct)
        self.next_btn = ttk.Button(b, text='Next', command=lambda: self.go(1))
        self.prev_btn = ttk.Button(b, text='Previous', command=lambda: self.go(-1))
        self.write_btn.pack(side='left')
        self.correct_btn.pack(side='left', padx=6)
        self.next_btn.pack(side='right')
        self.prev_btn.pack(side='right', padx=(0, 6))
        self.message = wrapped(ttk.Label(self, text='', justify='left', foreground=FG))
        self.message.pack(fill='x', pady=(6, 0))
        ttk.Label(self, text='On this page', font=('TkDefaultFont', 12, 'bold')).pack(anchor='w', pady=(10, 2))
        sw = ttk.Frame(self)                                    # the legend is also the switch of each class
        sw.pack(fill='x', pady=(0, 4))
        for i, c in enumerate(('uncertain', 'watch', 'forward', 'auto', 'human')):
            cell = ttk.Frame(sw)
            cell.grid(row=i // 3, column=i % 3, sticky='w', padx=(0, 8))
            tk.Label(cell, text='\u25a0', fg=CLASS_COLORS[c], font=('TkDefaultFont', 14)).pack(side='left')
            ttk.Checkbutton(cell, text=c, variable=win.show[c], command=win._show_changed).pack(side='left')
        lf = ttk.Frame(self)
        lf.pack(fill='both', expand=True)
        self.list = ttk.Treeview(lf, columns=('what',), show='tree', selectmode='browse', height=3)
        self.list.column('#0', width=180)
        self.list.column('what', width=90, stretch=False)
        self.list.tag_configure('open', foreground=TREE_FG)
        self.list.tag_configure('done', foreground=MUTED)
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.list.yview)
        self.list.configure(yscrollcommand=ys.set)
        ys.pack(side='right', fill='y')
        self.list.pack(side='left', fill='both', expand=True)
        self._dots = {c: SafePhoto(rounded_box((8, 8), CLASS_COLORS[c], radius=4).crop((-2, 0, 12, 8)), master=self) for c in CLASS_COLORS}
        self.list.bind('<<TreeviewSelect>>', lambda _e: self._picked())
        for key, fn in (('<Return>', self.write), ('<KP_Enter>', self.write), ('<Escape>', self.clear),
                        ('<%s-Return>' % MOD, self.mark_correct),
                        ('<Up>', lambda: self.go(-1)), ('<Down>', lambda: self.go(1))):
            self.entry.bind(key, lambda _e, fn=fn: (fn(), 'break')[1])

    # ------------------------------------------------------------------ showing a mark
    def show(self, mark, note='', level=None):
        """Fill the panel for ``mark`` and point at its word on the page and in the text."""
        self._wait()
        self.mark = mark
        self._fill()
        self._status()
        self.win.say(note, level)
        self.win.show_mark(mark)
        primer = getattr(self.win.app, 'primer', None)
        if primer is not None and primer.winfo_exists() and self.shown:
            primer.set_word(self.shown)                         # the primer beside it follows
        self.entry.focus_set()

    def clear(self):
        """No word is chosen."""
        self._wait()
        self.mark = self.shown = None
        self.var.set('')
        self._status()
        self.win.select_mark(None)

    def _fill(self):
        cur = self.win.word_at(self.mark)
        self.shown = cur[1][cur[2]:cur[3]] if cur else None
        self.var.set(self.shown or '')
        self.entry.selection_range(0, 'end')
        self.entry.icursor('end')

    def _status(self):
        m, marks = self.mark, self._marks
        self.entry.configure(state='normal' if m else 'disabled')
        if m is None:
            self.colour.configure(foreground=MUTED)
            self.state_lbl.configure(text='No word chosen')
            self.message.configure(text='Click a marked word on the page or in the list.' if marks else 'No marked words here.')
            self.count.configure(text='%d' % len(marks) if marks else '')
        else:
            self.colour.configure(foreground=CLASS_COLORS[m['cls']])
            self.state_lbl.configure(text=CLASS_LABELS[m['cls']])
            s = candidates_text(m)
            if not self.shown:
                s = 'The word is not in the text any more.' + ('\n' + s if s else '')
            self.message.configure(text=s)
        i = self._place()
        if m is not None:
            self.count.configure(text='%s of %d' % ('\u2013' if i is None else i + 1, len(marks)))
        for btn, on in ((self.write_btn, self.shown), (self.correct_btn, m and self._open_flag()), (self.prev_btn, m and self.win.neighbour(m, -1)),
                        (self.next_btn, marks if m is None else self.win.neighbour(m, 1) or self.win.next_flagged_page() is not None)):
            btn.configure(state='normal' if on else 'disabled')
        self.list.selection_set(() if i is None else (str(i),))
        if i is not None:
            self.list.see(str(i))
        self._draw_word()

    def _place(self):
        """The row of the mark in the list, or None."""
        return next((k for k, x in enumerate(self._marks) if self.mark and self.win.same_mark(x, self.mark)), None)

    def _picked(self):
        sel = self.list.selection()
        if sel and int(sel[0]) != self._place():
            self.show(self._marks[int(sel[0])])

    def _draw_word(self):
        """The word on the page, enlarged, underlined in the colour of its class."""
        c, m, img = self.crop, self.mark, self.win._img
        c.delete('all')
        w = c.winfo_width()
        release_pending_images()
        self._photo = None
        if m is None or img is None or w < 40:
            return
        if not m['where']:
            c.create_text(w // 2, CROP // 2, text='The place of this word is not known', fill=MUTED)
            return
        x1, y1, x2, y2 = m['where'][0]['bbox']
        k = min(34 / max(1, y2 - y1), (w - 20) / max(1, x2 - x1), 6)
        cx, cy, dx, dy = (x1 + x2) / 2, (y1 + y2) / 2, w / 2 / k, CROP / 2 / k
        part = img.transform((w, CROP), Image.EXTENT, (cx - dx, cy - dy, cx + dx, cy + dy), Image.BICUBIC, fillcolor=CANVAS_BG)
        self._photo = SafePhoto(part, master=c)
        c.create_image(0, 0, image=self._photo, anchor='nw')
        c.create_line(w / 2 - (cx - x1) * k, CROP / 2 + (y2 - cy) * k + 6, w / 2 + (x2 - cx) * k, CROP / 2 + (y2 - cy) * k + 6,
                      width=3, fill=CLASS_COLORS[m['cls']])

    def _open_flag(self):
        return (self.mark['kind'] == 'flag' or self.mark['cls'] == 'forward' or self.win.is_ligature(self.mark)) and self.mark['cls'] != 'human' and bool(self.shown)

    def refresh(self):
        """The page was read again, or classes were switched: other marks, another status, or the mark is gone."""
        self._marks = self.win.word_marks()
        self.list.delete(*self.list.get_children())
        for i, m in enumerate(self._marks):
            at = self.win.word_at(m)
            self.list.insert('', 'end', iid=str(i), text=' ' + (at[1][at[2]:at[3]] if at else m.get('token') or ''), image=self._dots[m['cls']],
                             values=(SHORT[m['cls']],), tags=('open' if m['cls'] in ('uncertain', 'watch', 'forward') else 'done',))
        if self.mark is not None:
            m = next((x for x in self.win._marks if self.win.same_mark(x, self.mark)), None)
            if m is None:
                self.clear()
                return
            self.mark = m
            if self.var.get() == (self.shown or ''):            # nothing typed: follow the text
                self._fill()
        self._status()

    # ------------------------------------------------------------------ the buttons
    def write(self):
        """Put the word into the text block and save it; it turns green, and a moment later the next word to check is shown."""
        if not self.shown:
            return
        new = ' '.join(self.var.get().split())
        if self._onward and new == self.shown:                  # pressed again: no need to wait
            self._go_on()
            return
        self._wait()
        if new == self.shown:
            self.win.say('Nothing to write: the word was not changed.')
            return
        ok, text = self.win.write_word(self.mark, self.shown, new)
        if ok:
            self.shown = new
            self.var.set(new)
            self._status()
            self.win.show_mark(self.mark)
            self._onward = self.after(ONWARD, self._go_on), text
        self.win.say(text, 'ok' if ok else 'fail')

    def _wait(self):
        """Not on to the next word by itself: something else was done meanwhile."""
        if self._onward:
            self.after_cancel(self._onward[0])
            self._onward = None

    def _go_on(self):
        """After a written word: the next open flag of the page, or of a later page.  None left: it stays."""
        note = self._onward[1]
        self._wait()
        if self.mark is None or self._typed() or not self.win.words_in_use():
            return
        m = self.win.next_open(self.mark)
        if m is not None:
            self.show(m, note, 'ok')
        elif not self.win.next_page_word(note, 'ok'):
            self.win.say(note + '\nThat was the last word to check from here on.', 'ok')

    def destroy(self):
        self._wait()
        super().destroy()

    def mark_correct(self):
        """The flagged word needs no correction: it counts as decided from now on.  Then on to the next word."""
        if self.mark is None or not self._open_flag():
            return
        if self._typed():
            self.win.say('The word in the box was changed: Write keeps your word; to mark the printed one, restore it first.', 'warn')
            return
        ok, text = self.win.mark_correct(self.mark)
        self.win.say(text, 'ok' if ok else 'fail')
        if ok:
            self.go(1, text)                                    # nowhere to go: it stays, with the message

    def _typed(self):
        """The word in the box when it differs from the text, else ``''``."""
        t = ' '.join(self.var.get().split())
        return t if self.shown and t != self.shown else ''

    def go(self, delta, note=''):
        """The previous (-1) / next (+1) mark of the page; after the last one, the first open flag of the next page that has
        one.  No word chosen yet: the first one to check.  A typed word that was not written is dropped, and said so (else ``note``)."""
        if self.mark is None:
            if self._marks:
                self.show(next((m for m in self._marks if m['cls'] in ('uncertain', 'watch', 'forward')), self._marks[0]))
            return
        self._wait()
        typed = self._typed()
        note, level = ('Not written: \u201e%s\u201d' % typed, 'warn') if typed else (note, 'ok' if note else None)
        m = self.win.neighbour(self.mark, delta)
        if m is not None:
            self.show(m, note, level)
        elif delta > 0:
            self.win.next_page_word(note, level)
