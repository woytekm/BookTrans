"""The translation prompt of one project: the editor in *Settings › Prompt* (``gui_settings.py``).

Two texts go in front of every translation request: the prompt (who translates, what kind of book, which place names) and
the rules (form of the answer, punctuation, titles).  Both start as BookTrans's own; a text changed here is kept in the
project (``<project>/prompts/``) and used for this book only.
"""
import tkinter as tk
from tkinter import ttk

from gui_widgets import MUTED, STATUS_COLORS, mono_font

INTRO = {'prompt': 'Who translates and what the book is about: subject, region, place names, style.',
         'rules': 'How to answer: OCR errors, figure numbers, punctuation, titles in italics. BookTrans relies on some of these '
                  '(only the translation in the answer, <i>…</i> for titles): better add to them than remove.'}


class PromptEditor(ttk.Frame):
    """``on_change()`` is called when a text was edited."""

    def __init__(self, master, project, on_change=None):
        super().__init__(master)
        self.project, self.on_change = project, on_change
        ttk.Label(self, text='These texts go in front of every translation request for this book. Other projects are not affected. The '
                             'glossary, the kind of text and the preceding sentence are added by BookTrans.',
                  wraplength=620, justify='left').pack(anchor='w')
        bar = ttk.Frame(self)
        bar.pack(fill='x', side='bottom', pady=(6, 0))
        self.default_btn = ttk.Button(bar, text='Back to the default text', command=self.to_default)
        self.default_btn.pack(side='left')
        self.note = ttk.Label(self, text='', foreground=MUTED, wraplength=620, justify='left')
        self.note.pack(anchor='w', side='bottom', pady=(6, 0))
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill='both', expand=True, pady=(8, 0))
        self.texts = {}
        for key, title in (('prompt', 'Prompt'), ('rules', 'Rules')):
            tab = ttk.Frame(self.nb, padding=8)
            self.nb.add(tab, text=title)
            ttk.Label(tab, text=INTRO[key], foreground=MUTED, wraplength=600, justify='left').pack(anchor='w', pady=(0, 6))
            ys = ttk.Scrollbar(tab, orient='vertical')
            t = tk.Text(tab, wrap='word', undo=True, font=mono_font(), padx=8, pady=6, width=60, height=10, yscrollcommand=ys.set)
            ys.configure(command=t.yview)
            ys.pack(side='right', fill='y')
            t.pack(side='left', fill='both', expand=True)
            t.bind('<KeyRelease>', lambda _e: self.edited())
            for ev in ('<<Paste>>', '<<Cut>>', '<<Undo>>', '<<Redo>>'):
                t.bind(ev, lambda _e: self.after_idle(self.edited))
            self.texts[key] = t
        self.revert()
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: self.refresh())

    def text(self, key):
        return self.texts[key].get('1.0', 'end').strip()

    @property
    def dirty(self):
        return any(self.text(k) != self.project.prompt_text(k) for k in self.texts)

    def _key(self):
        return list(self.texts)[self.nb.index('current')]

    def edited(self):
        self.refresh()
        if self.on_change:
            self.on_change()

    def refresh(self):
        """Whose text it is, and what is translated with another one."""
        k = self._key()
        same = self.text(k) == self.project.default_prompt(k)
        what = 'BookTrans\'s default text.' if same else 'This book\'s own text.'
        if self.dirty:
            what += ' Not saved yet.'
        else:
            n = self.project.translated_otherwise()
            if n:
                what += (' %d text%s translated with another prompt: the next run of the whole book sends them to the model again. '
                         'To try it first, run the translation for one or two pages.' % (n, ' was' if n == 1 else 's were'))
        self.note.configure(text=what, foreground=STATUS_COLORS['warn' if self.dirty else 'info'])
        self.default_btn.configure(state='disabled' if same else 'normal')

    def to_default(self):
        """The default text into the editor; Undo brings the own text back, and only Apply keeps it."""
        t = self.texts[self._key()]
        t.edit_separator()
        t.replace('1.0', 'end-1c', self.project.default_prompt(self._key()))
        t.edit_separator()
        self.edited()

    def revert(self):
        """The stored texts."""
        for k, t in self.texts.items():
            if self.text(k) != self.project.prompt_text(k):
                t.replace('1.0', 'end', self.project.prompt_text(k))
                t.edit_reset()
        self.refresh()

    def problem(self):
        """Why the texts cannot be stored, or ''."""
        empty = [k for k in self.texts if not self.text(k)]
        return 'The %s cannot be empty. "Back to the default text" brings BookTrans\'s own back.' % empty[0] if empty else ''

    def save(self):
        for k in self.texts:
            self.project.save_prompt(k, self.text(k))
