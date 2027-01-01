"""The text window: the translation of one text block, its formatting, and the German original.

Opened by *Format text block…* in the *Block* tab of the render window.  It stays open and follows the block selected on the
page; a text that was changed and not saved is asked about before another block or page is shown.
"""
import re
import tkinter as tk
from tkinter import messagebox, ttk

from gui_widgets import MOD, MOD_LABEL, MUTED, SEL_BG, SEL_FG, STATUS_COLORS, TEXT_BG, TEXT_FG, copy_menu
from typeset import EXTRA_FONTS, HTAGS, TAG as TAG_RE, strip_tags

MARKS = (('i', 'Italic'), ('b', 'Bold'), ('sp', 'Spaced'), ('sp2', 'Wide'), ('sup', 'Sup'), ('c', 'Centre'), ('', 'Plain'))
FONTS = (('font', 'Default font'), *EXTRA_FONTS.items())


def _trim(text):
    """A text without spaces after it.  Spaces before it and new lines around it are kept: they show on the page."""
    return text.rstrip(' \t')


class TextBlockWindow(tk.Toplevel):
    """``win``: the ``RenderWindow``, which knows the selected block (``text_info``), lays out and translates."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.uid = None                                         # the unit in the window
        self.loaded = ''                                        # its text as it is saved
        self.transient(win)
        body = ttk.Frame(self, padding=12)
        body.pack(fill='both', expand=True)
        self.head = ttk.Label(body, text='', font=('TkDefaultFont', 11, 'bold'))
        self.head.grid(row=0, column=0, sticky='w')
        self.markup_btns = []
        for row, (label, marks) in enumerate((('Mark selection:', MARKS), ('Font:', FONTS), ('Heading size:', [(t, t.upper()) for t in HTAGS])), 1):
            f = ttk.Frame(body)
            f.grid(row=row, column=0, sticky='w', pady=(6, 0) if row == 1 else (2, 0))
            ttk.Label(f, text=label, foreground=MUTED, width=13).pack(side='left')
            for tag, name in marks:
                bt = ttk.Button(f, text=name, width=(6, 9, 3)[row - 1], command=lambda t=tag: self.mark_selection(t))
                bt.pack(side='left', padx=(0, 2))
                self.markup_btns.append(bt)
        self.text = tk.Text(body, wrap='word', width=60, height=10, bg=TEXT_BG, fg=TEXT_FG, selectbackground=SEL_BG,
                            selectforeground=SEL_FG, insertbackground=TEXT_FG, relief='flat', state='disabled', padx=8, pady=6,
                            undo=True, font=('TkDefaultFont', 14))
        self.text.grid(row=4, column=0, sticky='nsew', pady=(8, 0))
        bb = ttk.Frame(body)
        bb.grid(row=5, column=0, sticky='we', pady=(8, 0))
        self.save_btn = ttk.Button(bb, style='Accent.TButton', text='Save text', command=self.save)
        self.save_btn.pack(side='left')
        self.revert_btn = ttk.Button(bb, text='Machine translation', width=18, command=self.revert)
        self.revert_btn.pack(side='left', padx=6)
        ttk.Button(bb, text='Close', command=self.close).pack(side='right')
        ttk.Label(body, text='German original', foreground=MUTED).grid(row=6, column=0, sticky='w', pady=(10, 0))
        self.german = tk.Text(body, wrap='word', width=60, height=6, bg=TEXT_BG, fg=MUTED, relief='flat', state='disabled',
                              padx=8, pady=6)
        self.german.grid(row=7, column=0, sticky='nsew', pady=(2, 0))
        self.result = ttk.Label(body, text='', foreground=MUTED, justify='left', wraplength=600)
        self.result.grid(row=8, column=0, sticky='we', pady=(8, 0))
        copy_menu(self.result, lambda _e: [('Copy message', str(self.result.cget('text')))])
        body.columnconfigure(0, weight=1)
        body.rowconfigure(4, weight=3, minsize=90)
        body.rowconfigure(7, weight=1, minsize=50)
        body.bind('<Configure>', lambda e: self.result.configure(wraplength=max(200, e.width - 30)))
        self.bind('<Escape>', lambda _e: self.close())
        for key in ('s', 'Return'):
            self.text.bind('<%s-%s>' % (MOD, key), lambda _e: (self.save(), 'break')[1])
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh()
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), max(self.winfo_reqheight(), 540)
        self.minsize(w, 380)
        x = win.winfo_rootx() + max(0, win.winfo_width() - w - 20)       # over the tabs, the page stays in sight
        y = win.winfo_rooty() + max(0, win.winfo_height() - h - 60)
        self.geometry(win.text_geometry or '%dx%d+%d+%d' % (w, h, x, y))
        self.text.focus_set()

    # ------------------------------------------------------------------ the block shown
    def current(self):
        return _trim(self.text.get('1.0', 'end-1c'))

    def unsaved(self):
        return self.uid is not None and self.current() != _trim(self.loaded)

    def refresh(self):
        """Show the block selected in the render window; a text being typed for the same block stays."""
        info = self.win.text_info()
        uid = info['unit'] if info else None
        self.title('Text block %s – page %s' % (info['block'], self.win.session.page_label(self.win.pi)) if info else 'Text block')
        typing = uid is not None and uid == self.uid and self.unsaved()
        if uid is None or uid != self.uid or not typing and self.current() != _trim(info['text']):
            self.text.configure(state='normal')
            self.text.delete('1.0', 'end')
            self.text.insert('1.0', info['text'] if info else '')
            self.text.edit_reset()
        if not typing:
            self.loaded = info['text'] if info else ''
        self.uid = uid
        self.german.configure(state='normal')
        self.german.delete('1.0', 'end')
        self.german.insert('1.0', self.win.session.text_of(uid)[0] if uid else '')
        self.german.configure(state='disabled')
        self.head.configure(text='Click a text block on the page.' if not info else
                            'Translation (corrected by hand; Enter = new line)' if info.get('edited') else
                            'Translation (machine; edit and Save text to correct it; Enter = new line)')
        for w in [self.text, self.save_btn] + self.markup_btns:
            w.configure(state='normal' if info else 'disabled')
        untranslated = info is not None and not info.get('machine')
        self.revert_btn.configure(text='Translate' if untranslated else 'Machine translation',
                                  state='normal' if info and (info.get('edited') or untranslated) and not self.win._translating
                                  else 'disabled')

    def status(self, text, level='info'):
        self.result.configure(text=text, foreground=STATUS_COLORS.get(level, MUTED))

    def leave(self):
        """Before another block is shown or the window closes: asks about an unsaved text.  -> False to stay."""
        if not self.unsaved():
            return True
        a = messagebox.askyesnocancel(
            'Unsaved text', 'The text of this block has changes that are not saved.\n\nSave them?\n\n'
                            'No discards them, Cancel goes back to the text.', icon='warning', parent=self)
        if a is None or a and not self.save():
            return False
        self.uid = None                                         # what is shown next is read again
        return True

    def close(self):
        if not self.leave():
            return False
        self.destroy()
        return True

    def destroy(self):
        if self.winfo_exists() and self.winfo_ismapped():
            self.win.text_geometry = self.geometry()            # opens there again
        super().destroy()

    # ------------------------------------------------------------------ the buttons
    def save(self):
        """The text as a human correction (review/text_edits.json), then lay out.  -> True when it was stored."""
        if not self.uid:
            return False
        pl = self.current()
        if not strip_tags(pl).strip():
            self.status('An empty text would remove the block\'s translation: use "keep the original" (Block tab) or Machine '
                        'translation instead.', 'warn')
            return False
        try:
            warn = self.win.session.set_text(self.uid, pl)
        except (ValueError, OSError) as e:
            messagebox.showerror('Text block', str(e), parent=self)
            return False
        self.loaded = pl
        self.win.text_changed('Text of %s saved%s; laying out the book…' % (
            self.uid, ' (check: %s)' % ', '.join(warn) if warn else ''))
        return True

    def revert(self):
        """Back to the machine translation; a block that has none (a drawing turned into text) is translated."""
        info = self.win.text_info()
        if not info or not self.uid:
            return
        if not info.get('machine'):
            if self.leave():
                self.win.translate_unit(info['unit'])
            return
        try:
            self.win.session.revert_text(self.uid)
        except (ValueError, OSError) as e:
            messagebox.showerror('Text block', str(e), parent=self)
            return
        uid, self.uid = self.uid, None
        self.win.text_changed('%s is back to the machine translation; laying out the book…' % uid)
        self.refresh()

    def mark_selection(self, tag):
        """Wrap the selected text in ``<tag>…</tag>`` (i, b, sp, sp2, f2 to f4, sup, c, h1…h8), or with ``''`` remove the markup tags
        inside the selection; another heading size or typeface replaces the one that is there;
        ``'font'`` puts the words back in the default font and leaves their other markings.  A heading size, *Centre*, *Default font* and *Plain* go
        for the whole text when nothing is selected.  The text is not saved: *Save text* shows it on the page."""
        t = self.text
        if str(t.cget('state')) != 'normal':
            return
        try:
            a, b = t.index('sel.first'), t.index('sel.last')
        except tk.TclError:
            if tag and tag not in ('c', 'font') + HTAGS or not self.current():
                self.status('Select some words of the translation first, then choose the marking.')
                return
            a, b = '1.0', t.index('end-1c')
        sel = t.get(a, b)
        if tag == 'c' or tag in HTAGS:                          # one size, centred once
            sel = re.sub('</?(?:%s)>' % ('c' if tag == 'c' else 'h[1-8]'), '', sel)
        if tag == 'font':
            self._default_font(a, b, sel)
            return
        if tag in EXTRA_FONTS:                                  # one typeface
            sel = re.sub('</?(?:%s)>' % '|'.join(EXTRA_FONTS), '', sel)
        head, sel, tail = re.fullmatch(r'(\n*)(.*?)(\n*)', sel, re.S).groups()       # new lines around it stay outside the tags
        new = head + (TAG_RE.sub('', sel) if not tag else '<%s>%s</%s>' % (tag, sel, tag)) + tail
        t.delete(a, b)
        t.insert(a, new)
        t.tag_remove('sel', '1.0', 'end')
        t.tag_add('sel', a, '%s + %d chars' % (a, len(new)))
        self.status('Marked; press Save text (%s+S) to lay it out (tags: <i> italic, <b> bold, <sp> spaced, <sp2> wide, <f2> <f3> <f4> alt font 1 to 3, '
                    '<sup> superscript, <c> centred, <h1>…<h8> heading size, both on their own line).' % MOD_LABEL)

    def _default_font(self, a, b, sel):
        """The words from ``a`` to ``b`` without an alternative font, also in the middle of words that have one: its tags (and
        what is open inside them) are closed before the words and opened again after them."""
        t = self.text
        before, after = t.get('1.0', a), t.get(b, 'end-1c')
        open_ = []
        for m in TAG_RE.finditer(before):
            name = m.group(1)
            if not m.group(0).startswith('</'):
                open_.append(name)
            elif name in open_:
                del open_[len(open_) - 1 - open_[::-1].index(name)]
        k = next((i for i, name in enumerate(open_) if name in EXTRA_FONTS), len(open_))
        inner = open_[k:]
        keep = [n for n in inner if n not in EXTRA_FONTS]
        opened, closed = (lambda ns: ''.join('<%s>' % n for n in ns)), (lambda ns: ''.join('</%s>' % n for n in reversed(ns)))

        def clean(s):                                           # pairs with nothing between them
            old = None
            while old != s:
                old, s = s, re.sub(r'<(\w+)></\1>', '', s)
            return s
        sel = re.sub('</?(?:%s)>' % '|'.join(EXTRA_FONTS), '', sel)
        before, after = clean(before + closed(inner) + opened(keep)), clean(closed(keep) + opened(inner) + after)
        t.delete('1.0', 'end')
        t.insert('1.0', before + sel + after)
        t.tag_add('sel', '1.0 + %d chars' % len(before), '1.0 + %d chars' % len(before + sel))
        self.status('Default font again; press Save text (%s+S) to lay it out.' % MOD_LABEL)
