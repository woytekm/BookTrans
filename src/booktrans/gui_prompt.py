"""The translation prompt of one project (Project > Translation prompt…, and *Prompt…* in the translation window).

Two texts go in front of every translation request: the prompt (who translates, what kind of book, which place names) and
the rules (form of the answer, punctuation, titles).  Both start as BookTrans's own; a text changed here is kept in the
project (``<project>/prompts/``) and used for this book only.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from gui_widgets import MOD, MUTED, STATUS_COLORS, mono_font

INTRO = {'prompt': 'Who translates and what the book is about: subject, region, place names, style.',
         'rules': 'How to answer: OCR errors, figure numbers, punctuation, titles in italics. BookTrans relies on some of these '
                  '(only the translation in the answer, <i>…</i> for titles): better add to them than remove.'}


class PromptWindow(tk.Toplevel):
    def __init__(self, master, project, on_saved=None):
        super().__init__(master)
        self.title('Translation prompt: %s' % project.name)
        self.geometry('880x600')
        self.minsize(640, 420)
        self.transient(master)
        self.project, self.on_saved = project, on_saved
        f = ttk.Frame(self, padding=12)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='These texts go in front of every translation request for this book. Other projects are not affected. The '
                          'glossary, the kind of text and the preceding sentence are added by BookTrans.',
                  wraplength=840, justify='left').pack(anchor='w')
        bar = ttk.Frame(f)
        bar.pack(fill='x', side='bottom', pady=(8, 0))
        ttk.Button(bar, text='Close', command=self.close).pack(side='right')
        self.save_btn = ttk.Button(bar, text='Save', command=self.save)
        self.save_btn.pack(side='right', padx=8)
        self.default_btn = ttk.Button(bar, text='Back to the default text', command=self.to_default)
        self.default_btn.pack(side='left')
        self.note = ttk.Label(f, text='', foreground=MUTED, wraplength=840, justify='left')
        self.note.pack(anchor='w', side='bottom', pady=(6, 0))
        self.nb = ttk.Notebook(f)
        self.nb.pack(fill='both', expand=True, pady=(10, 0))
        self.texts = {}
        for key, title in (('prompt', 'Prompt'), ('rules', 'Rules')):
            tab = ttk.Frame(self.nb, padding=8)
            self.nb.add(tab, text=title)
            ttk.Label(tab, text=INTRO[key], foreground=MUTED, wraplength=820, justify='left').pack(anchor='w', pady=(0, 6))
            ys = ttk.Scrollbar(tab, orient='vertical')
            t = tk.Text(tab, wrap='word', undo=True, font=mono_font(), padx=8, pady=6, height=8, yscrollcommand=ys.set)
            ys.configure(command=t.yview)
            ys.pack(side='right', fill='y')
            t.pack(side='left', fill='both', expand=True)
            t.insert('1.0', project.prompt_text(key))
            t.edit_reset()
            t.bind('<KeyRelease>', lambda _e: self._update())
            t.bind('<<Paste>>', lambda _e: self.after_idle(self._update))
            self.texts[key] = t
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: self._update())
        self.bind('<%s-s>' % MOD, lambda _e: self.save())
        self.protocol('WM_DELETE_WINDOW', self.close)
        self._update()

    def text(self, key):
        return self.texts[key].get('1.0', 'end').strip()

    @property
    def dirty(self):
        return any(self.text(k) != self.project.prompt_text(k) for k in self.texts)

    def _key(self):
        return list(self.texts)[self.nb.index('current')]

    def _update(self, saved=False):
        k = self._key()
        same = self.text(k) == self.project.default_prompt(k)
        what = 'BookTrans\'s default text.' if same else 'This book\'s own text.'
        if self.dirty:
            what += ' Not saved yet.'
        else:
            n = self.project.translated_otherwise()
            if saved:
                what = 'Saved. ' + what
            if n:
                what += (' %d text%s translated with another prompt: the next run of the whole book sends them to the model again. '
                         'To try it first, run the translation for one or two pages.' % (n, ' was' if n == 1 else 's were'))
        self.note.configure(text=what, foreground=STATUS_COLORS['warn' if self.dirty else 'ok' if saved else 'info'])
        self.default_btn.configure(state='disabled' if same else 'normal')
        self.save_btn.configure(state='normal' if self.dirty else 'disabled')

    def to_default(self):
        """The default text into the editor; Undo brings the own text back, and only Save keeps it."""
        t = self.texts[self._key()]
        t.edit_separator()
        t.replace('1.0', 'end-1c', self.project.default_prompt(self._key()))
        t.edit_separator()
        self._update()

    def save(self):
        """-> True when both texts are stored."""
        empty = [k for k in self.texts if not self.text(k)]
        if empty:
            messagebox.showerror('Translation prompt', 'The %s cannot be empty. "Back to the default text" brings '
                                                       'BookTrans\'s own back.' % empty[0], parent=self)
            return False
        try:
            for k in self.texts:
                self.project.save_prompt(k, self.text(k))
        except OSError as e:
            messagebox.showerror('Translation prompt', str(e), parent=self)
            return False
        self._update(saved=True)
        if self.on_saved:
            self.on_saved()
        return True

    def close(self):
        """-> False when the user stays because of unsaved changes."""
        if self.dirty:
            a = messagebox.askyesnocancel('Unsaved changes', 'Save the changed translation prompt?', parent=self)
            if a is None or (a and not self.save()):
                return False
        self.destroy()
        return True
