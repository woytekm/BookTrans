"""The Fraktur primer: a window with the printed letters, to keep beside *Correct words*.

At the top a word typed in ordinary letters is shown in the types of three printed books, to compare it with the page.  Below, the letters:
capitals, small letters, ligatures, and those easily taken for each other.  A click on a letter tells how to recognise it and shows words
with it from the book that is open.
"""
import tkinter as tk
from tkinter import ttk

from PIL import Image

import gui_widgets as gw
import primer
from gui_widgets import SafePhoto, ScrollFrame, release_pending_images, run_async, wrapped

LETTER, TILE = ('TkDefaultFont', 15, 'bold'), 0.5             # the ordinary letter; size of the pictures in the lists
TABS = (('Capitals', primer.CAPITALS), ('Small letters', primer.SMALL), ('Ligatures', primer.LIGATURES), ('Digits', primer.DIGITS))
WORD_W = 255                                                  # px: the widest a word at the top may be
WORD_H = 30                                                   # px: height of the words from the book
ABOUT_LIGATURES = ('Two letters cast as one piece of type. ch, ck, \u017ft and tz stay together even in s p a c e d words. Which others there are '
                   'depends on the typeface: "apart" marks a book that sets two single letters. Other books also have \u017f\u017fi, \u017fl, \u017fp, ffi, '
                   'ffl, tt and others, built the same way.')


class PrimerWindow(tk.Toplevel):
    """``app``: the main window; its open book gives the examples."""

    def __init__(self, app, word=''):
        super().__init__(app, background=gw.BG)
        self.app, self.label, self._pics, self._wanted = app, None, {}, 0
        self.title('Fraktur primer')
        self.geometry('860x740')
        self.minsize(620, 480)
        top = ttk.Frame(self, padding=(16, 12, 16, 6))
        top.pack(fill='x')
        line = ttk.Frame(top)
        line.grid(row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(line, text='A word in Fraktur').pack(side='left', padx=(0, 10))
        self.var = tk.StringVar(master=self)
        self.entry = ttk.Entry(line, textvariable=self.var, width=24)
        self.entry.pack(side='left')
        self.word_rows = {}
        for i, kind in enumerate(primer.BOOKS):
            self.word_rows[kind] = ttk.Label(top)
            self.word_rows[kind].grid(row=1, column=i, sticky='w')
            ttk.Label(top, text=primer.TYPES[kind], foreground=gw.MUTED, font=('TkDefaultFont', 11)).grid(row=2, column=i, sticky='w')
            top.columnconfigure(i, weight=1, uniform='type')
        ttk.Label(top, text='The letters below stand in the same order; the last one is from a typeface of today.',
                  foreground=gw.MUTED).grid(row=3, column=0, columnspan=3, sticky='w', pady=(8, 0))

        self.detail = ttk.Frame(self, padding=(16, 8, 16, 12))
        self.detail.pack(side='bottom', fill='x')
        self.name_lbl = ttk.Label(self.detail, text='', font=('TkDefaultFont', 26, 'bold'), width=3)
        self.name_lbl.grid(row=0, column=0, rowspan=2, sticky='nw')
        self.note_lbl = wrapped(ttk.Label(self.detail, text='', justify='left'))
        self.note_lbl.grid(row=0, column=1, sticky='ew')
        self.book_lbl = ttk.Label(self.detail, text='', foreground=gw.MUTED)
        self.book_lbl.grid(row=1, column=1, sticky='w', pady=(6, 2))
        self.examples = ttk.Frame(self.detail, height=WORD_H + 24)
        self.examples.grid(row=2, column=0, columnspan=2, sticky='ew')
        self.examples.grid_propagate(False)
        self.detail.columnconfigure(1, weight=1)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill='both', expand=True, padx=12)
        self.tiles = {}                                       # (tab, letter) -> its frame
        for title, labels in TABS:
            self._letters(title, labels)
        self._confused()
        self.var.trace_add('write', lambda *_: self.show_word())
        self.bind('<Escape>', lambda _e: self.destroy())
        self.set_word(word)
        self.show('\u017f')

    # ------------------------------------------------------------------ the lists
    def _pic(self, kind, label, paper):
        """The picture of a letter in the colours of the interface, or None."""
        key = kind, label, paper
        if key not in self._pics:
            im = primer.letter(kind, label)
            if im is not None:
                im = im.resize((max(1, round(im.width * TILE)), round(im.height * TILE)), Image.LANCZOS)
                im = SafePhoto(primer.tinted(im, gw.FG, paper), master=self)
            self._pics[key] = im
        return self._pics[key]

    def _tab(self, title):
        f = ScrollFrame(self.nb)
        self.nb.add(f, text=title)
        return f.inner

    def _letters(self, title, labels):
        box = self._tab(title)
        row = 0
        if title == 'Ligatures':
            wrapped(ttk.Label(box, text=ABOUT_LIGATURES, justify='left', foreground=gw.MUTED)).grid(row=0, column=0, columnspan=4, sticky='ew',
                                                                                                 padx=8, pady=(8, 2))
            row = 1
        n = 3 if title in ('Ligatures', 'Capitals') else 4
        for i, label in enumerate(labels):
            self.tiles[title, label] = t = self._tile(box, label)
            t.grid(row=row + i // n, column=i % n, sticky='nsew', padx=4, pady=4)
        for c in range(n):
            box.columnconfigure(c, weight=1, uniform='tile')

    def _tile(self, box, label):
        f = tk.Frame(box, background=gw.PANEL, cursor='hand2')
        tk.Label(f, text=label, font=LETTER, background=gw.PANEL, foreground=gw.ACCENT, width=2).pack(side='left', padx=(6, 2))
        for kind in primer.TYPES:
            pic = self._pic(kind, label, gw.PANEL)
            if pic is None:
                continue
            one = tk.Frame(f, background=gw.PANEL)
            one.pack(side='left', padx=4)
            tk.Label(one, image=pic, background=gw.PANEL, borderwidth=0).pack()
            if len(label) > 1:
                tk.Label(one, text='one' if primer.is_one(kind, label) else 'apart', background=gw.PANEL, foreground=gw.MUTED,
                         font=('TkDefaultFont', 10)).pack()
        self._clickable(f, label)
        return f

    def _clickable(self, widget, label):
        widget.bind('<Button-1>', lambda _e: self.show(label))
        for w in widget.winfo_children():
            self._clickable(w, label)

    def _confused(self):
        box = self._tab('Easily confused')
        for r, (labels, text) in enumerate(primer.CONFUSED):
            row = ttk.Frame(box)
            row.grid(row=2 * r, column=0, sticky='w', padx=4, pady=(8, 0))
            for label in labels:
                self._tile(row, label).pack(side='left', padx=(0, 6))
            wrapped(ttk.Label(box, text=text, justify='left')).grid(row=2 * r + 1, column=0, sticky='ew', padx=8, pady=(2, 6))
        box.columnconfigure(0, weight=1)

    # ------------------------------------------------------------------ a word
    def set_word(self, word):
        """Show a word, for instance the one that is being corrected."""
        self.var.set(''.join(c for c in word if c.isalnum() or c in ' -') or 'Kunstgeschichte')

    def show_word(self):
        word = self.var.get().strip()[:40]
        self._words = {}
        for kind, lbl in self.word_rows.items():
            im = primer.compose(word, kind)
            k = min(0.6, WORD_W / im.width)
            im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
            self._words[kind] = SafePhoto(primer.tinted(im, gw.FG, gw.BG), master=self)
            lbl.configure(image=self._words[kind])

    # ------------------------------------------------------------------ one letter
    def show(self, label):
        """What is known about a letter, and words with it from the open book."""
        self.label = label
        self.name_lbl.configure(text=label)
        self.note_lbl.configure(text=primer.NOTES.get(label, ''))
        for w in self.examples.winfo_children():
            w.destroy()
        self._wanted += 1
        index, turn = self.app.index, self._wanted
        if index is None or not self.app.project or self.app.project.typeface() != 'fraktur':
            self.book_lbl.configure(text='Open a book in Fraktur to see words with this letter from it.')
            return
        self.book_lbl.configure(text='Looking for it in this book\u2026')
        page = self.app._selected_page() or 1
        run_async(self, lambda: pictures(index, label, page), lambda res, err: self._found(turn, res, err))

    def _found(self, turn, res, err):
        if turn != self._wanted or not self.winfo_exists():
            return                                            # another letter was chosen meanwhile
        release_pending_images()
        self._examples = []
        self.book_lbl.configure(text='In this book:' if res else 'Not found in this book.' if err is None else 'The pages could not be read: %s' % err)
        for text, page, im in res or ():
            photo = SafePhoto(im, master=self)
            self._examples.append(photo)
            f = ttk.Frame(self.examples)
            f.pack(side='left', padx=(0, 14))
            ttk.Label(f, image=photo).pack()
            ttk.Label(f, text='%s  (p. %d)' % (text, page), foreground=gw.MUTED, font=('TkDefaultFont', 11)).pack()

    def recolour(self):
        """Another colour scheme: the pictures are made anew."""
        word, label, tab = self.var.get(), self.label, self.nb.index('current')
        self._pics = {}
        for t in self.nb.tabs():
            self.nb.nametowidget(t).destroy()
        self.tiles = {}
        for title, labels in TABS:
            self._letters(title, labels)
        self._confused()
        self.nb.select(tab)
        self.set_word(word)
        self.show(label)


def pictures(index, label, page):
    """Words with a letter, cut from the pages of the book -> [(word, page, picture)].  Runs in a thread."""
    out, sheets = [], {}
    for n, text, (x1, y1, x2, y2) in primer.words_with(index, label, page):
        if n not in sheets:
            with Image.open(index.image_path(n)) as im:
                sheets[n] = im.convert('RGB')
        part = sheets[n].crop((max(0, x1 - 4), max(0, y1 - 5), x2 + 4, y2 + 5))
        k = WORD_H / part.height
        out.append((text, n, part.resize((max(1, round(part.width * k)), WORD_H), Image.LANCZOS)))
    return out
