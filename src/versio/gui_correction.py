"""The *Correct words* screen: the OCR correction, one page at a time.

The page image (the deskewed page the pipeline made from the TIFF; the TIFF itself is never touched) is shown fitted
to the window with every mark of the page drawn on it in the colour of its class: blue = corrected automatically,
red = uncertain, amber = watch, green = decided by a human, light green = corrected like an
earlier word (``forward.py``).  Hovering over a mark shows what it is.  Positions are
exact (Tesseract word boxes) for documents of schema 1.1, and estimated for older ones; estimated marks are
drawn as outlines only.

Beside it are two tabs.  *Words* (``gui_word.py``): the marked words of the page and the one that is being corrected; a click on a mark
shows it there.  *Text of the page*: the *review JSON*: the units (paragraphs) with ``text_raw`` (what the OCR read) and
``text`` (the corrected text).  Only ``text`` may be edited; *Save* checks the JSON, stores the changed texts as
edits (``unit_edits.py``, ``review/unit_edits.json``) and re-marks the page.
"""
import difflib
import json
import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw

import caption_tools
import claude_page
import forward
import ocr_decisions
import unit_edits
from gui_foot import Fact
from gui_icons import page_buttons, zoom_buttons
from gui_screen import Screen
from gui_word import WordPanel
from gui_widgets import (debug_events, CANVAS_BG, CLASS_COLORS, CLASS_LABELS, FIND_CUR_BG, MAC, MOD, MOD_LABEL, MUTED, NOTE_FG, SEL_BG,
                         FIND_BG, SEL_FG, STATUS_COLORS, TEXT_BG, TEXT_FG, WORD_OUTLINE, SafePhoto, mono_font, release_pending_images,
                         run_async, wrapped)
from gui_zoom import PageZoom

ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 1.25, 0.1, 6.0       # a click on + / - multiplies by this; limits of the scale
FLAGGED = ('uncertain', 'watch')                     # the classes of a flag nobody has decided yet
PAD = 2                      # px around a mark box (page pixels, before scaling)


def _rgb(hexcol):
    return tuple(int(hexcol[i:i + 2], 16) for i in (1, 3, 5))


def compose_marks(img, size, marks, show=None):
    """The page image resized to ``size`` with the marks drawn on it.  -> ``(RGB image, hits)``.

    ``marks``: ``DocIndex.page_marks`` entries; a mark is drawn once per fragment of ``where`` (a word split
    over two lines gets two boxes).  ``show``: set of classes to draw (default all).  ``hits``: a list of
    ``(x1, y1, x2, y2, mark)`` in the coordinates of the returned image, for hover tests.  The page image and the
    boxes are in the same pixels (``DocIndex`` boxes are page coordinates); ``img`` may be larger or smaller."""
    sx, sy = size[0] / img.width, size[1] / img.height
    base = img.resize(size, Image.LANCZOS).convert('RGBA')
    over = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    hits = []
    order = {'auto': 0, 'human': 1, 'forward': 2, 'watch': 3, 'uncertain': 4}          # the ones to check end up on top
    for m in sorted(marks, key=lambda m: order.get(m['cls'], 0)):
        if show is not None and m['cls'] not in show:
            continue
        r, g, b = _rgb(CLASS_COLORS[m['cls']])
        for w in m['where']:
            x1, y1, x2, y2 = w['bbox']
            box = [int((x1 - PAD) * sx), int((y1 - PAD) * sy), int((x2 + PAD) * sx), int((y2 + PAD) * sy)]
            fill = 70 if w['exact'] else 0                                # an estimated position: outline only
            d.rectangle(box, fill=(r, g, b, fill), outline=(r, g, b, 235), width=2)
            hits.append((box[0], box[1], box[2], box[3], m))
    return Image.alpha_composite(base, over).convert('RGB'), hits


def describe_mark(m):
    """One line for the hover text."""
    what = CLASS_LABELS.get(m['cls'], m['cls'])
    if m['kind'] in ('auto', 'human'):
        s = '%s:  %s  \u2192  %s' % (what, m['token'], m['after'])
        if m.get('rule'):
            s += '   [%s]' % m['rule']
        if m['cls'] == 'forward':
            s += '  \u2192  %s   (like the word you corrected before)' % m['now']
        if m['kind'] == 'auto' and m['cls'] == 'human':
            s += '   confirmed' if m.get('decision') else '   then changed by hand'
    else:
        s = '%s:  %s' % (what, m['token'])
        if m['cls'] == 'forward':
            return s + '  \u2192  %s   (like the word you corrected before)' % m['after']
        if m.get('reason'):
            s += '   (%s)' % m['reason']
        if m.get('candidates'):
            s += '   candidates: %s' % ', '.join(str(c) for c in m['candidates'][:4])
        if m.get('decision'):
            d = m['decision']
            s += '   \u2192 you decided: ' + ('accepted as it is' if d == 'accepted' else 'the word is accepted everywhere' if d == 'word accepted'
                                           else 'replace with %s' % d.split(':', 1)[1])
    return s


class CorrectionScreen(Screen):
    NAME, TITLE = 'correct', 'Correct words'

    def __init__(self, master, app, page_no):
        super().__init__(master, app)
        self.page_no = page_no
        self._photo = self._pic = None
        self._img = None
        self._marks, self._hits, self._origin = [], [], (0, 0)
        self.zoom = None                                     # None: the page fitted to the window; else display px per page px
        self._scale = 1.0                                    # the scale in use
        self._orig = None                                    # the review JSON (dict) the editor was filled from
        self._press = None
        self._selected = None                                # the mark of the word panel (outlined on the page)
        self._asking = False                                 # Claude is reading this page
        self._claude_note = None                             # what Claude did, shown while its change is unsaved
        self._carried = ''                                   # what the last save corrected further on in the book
        self._confirmed = {}                                 # flag key -> word that Claude confirmed; accepted by Save
        self._matches, self._cur = [], -1
        self.show = {c: tk.BooleanVar(value=True) for c in CLASS_COLORS}

        top = ttk.Frame(self, padding=(18, 0, 14, 8))
        top.pack(fill='x')
        self.prev_btn, self.next_btn = page_buttons(top, self.go)
        self.prev_btn.pack(side='left')
        self.next_btn.pack(side='left', padx=(2, 10))
        self.save_btn = ttk.Button(top, style='Accent.TButton', text='Save', command=self.save)
        self.save_btn.pack(side='right')
        self.revert_btn = ttk.Button(top, text='Revert', command=self.revert)
        self.revert_btn.pack(side='right', padx=6)
        self.accept_btn = ttk.Menubutton(top, text='Accept as is')
        am = tk.Menu(self.accept_btn, tearoff=False)
        am.add_command(label='all watch words on this page', command=lambda: self.accept_page(('watch',)))
        am.add_command(label='all uncertain and watch words on this page', command=lambda: self.accept_page(('uncertain', 'watch')))
        self.accept_btn.configure(menu=am)
        self.accept_btn.pack(side='right')
        self.caption_btn = ttk.Button(top, text='Captions\u2026', command=self.open_captions)
        self.caption_btn.pack(side='right', padx=6)
        self.claude_btn = ttk.Button(top, text='Claude Help!', command=self.claude_help)
        self.claude_btn.pack(side='right')
        self.primer_btn = ttk.Button(top, text='Fraktur\u2026', command=lambda: app.open_primer(self.words.shown or ''))
        self.primer_btn.pack(side='right', padx=6)
        self.head = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(side='left')

        pan = ttk.PanedWindow(self, orient='horizontal')
        pan.pack(fill='both', expand=True, padx=(18, 8))
        left = ttk.Frame(pan)
        pan.add(left, weight=1)
        zb = ttk.Frame(left, padding=(0, 6, 8, 2))
        zb.pack(side='bottom', fill='x')
        for b in zoom_buttons(zb, lambda: self.zoom_by(1 / ZOOM_STEP), lambda: self.zoom_by(ZOOM_STEP), self.zoom_fit, lambda: self.set_zoom(1.0)):
            b.pack(side='left', padx=(0, 2))
        ttk.Label(zb, text='pinch or %s + wheel: zoom   drag: move' % MOD_LABEL, foreground=MUTED).pack(side='left', padx=(8, 0))
        box = ttk.Frame(left, padding=(0, 0, 8, 0))
        box.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(box, bg=CANVAS_BG, highlightthickness=0, width=300, height=200)
        ys = ttk.Scrollbar(box, orient='vertical', command=self.canvas.yview)
        xs = ttk.Scrollbar(box, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)

        self.nb = ttk.Notebook(pan, width=350)
        pan.add(self.nb, weight=0)
        self.words = WordPanel(self.nb, self)
        self.nb.add(self.words, text='Words')
        ef = self.text_tab = ttk.Frame(self.nb, padding=(4, 8, 4, 0))
        self.nb.add(ef, text='Text of the page')
        wrapped(ttk.Label(ef, text='Review JSON: edit only the "text" values, compare with the page.', justify='left')).pack(fill='x', pady=(0, 6))
        fb = ttk.Frame(ef)
        fb.pack(fill='x', pady=(0, 2))
        ttk.Label(fb, text='Find').pack(side='left', padx=(0, 4))
        self.find_var = tk.StringVar()
        self.find_entry = ttk.Entry(fb, textvariable=self.find_var, width=14)
        self.find_entry.pack(side='left')
        ttk.Button(fb, text='\u25b2', width=2, command=lambda: self.find_next(-1)).pack(side='left', padx=(6, 2))
        ttk.Button(fb, text='\u25bc', width=2, command=lambda: self.find_next(1)).pack(side='left')
        self.find_count = ttk.Label(fb, text='', foreground=MUTED)
        self.find_count.pack(side='left', padx=8)
        wrapped(ttk.Label(ef, text='Enter: next   Shift+Enter: previous   %s+F: here   Esc: back to the text' % MOD_LABEL,
                          foreground=MUTED, justify='left')).pack(fill='x', pady=(0, 4))
        wrap = ttk.Frame(ef)
        wrap.pack(fill='both', expand=True)
        self.editor = tk.Text(wrap, wrap='word', undo=True, maxundo=-1, font=mono_font(), bg=TEXT_BG, fg=TEXT_FG,
                              insertbackground=TEXT_FG, selectbackground=SEL_BG, selectforeground=SEL_FG, relief='flat',
                              borderwidth=0, padx=6, pady=4, highlightthickness=0, height=8, width=20)
        ey = ttk.Scrollbar(wrap, orient='vertical', command=self.editor.yview)
        self.editor.configure(yscrollcommand=ey.set)
        self.editor.grid(row=0, column=0, sticky='nsew')
        ey.grid(row=0, column=1, sticky='ns')
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.editor.tag_configure('found', background=FIND_BG)
        self.editor.tag_configure('claude', background=FIND_BG)
        self.editor.tag_configure('locate', background=FIND_CUR_BG)
        self.editor.tag_configure('current', background=FIND_CUR_BG)
        self.editor.tag_raise('sel')
        self.find_var.trace_add('write', lambda *_: self._find_update(jump=True))
        self.find_entry.bind('<Return>', lambda _e: self.find_next(1))
        self.find_entry.bind('<Shift-Return>', lambda _e: self.find_next(-1))
        self.find_entry.bind('<Escape>', lambda _e: self.editor.focus_set())
        self.editor.bind('<<Modified>>', self._modified)

        c = self.canvas
        self.zoomer = PageZoom(c, lambda: self._pic and (self._pic, self._origin, self._scale), self._zoomed,
                               lambda: (min(ZOOM_MIN, self._fit_scale()), ZOOM_MAX, self._fit_scale()))
        c.bind('<Configure>', lambda _e: self._draw() if self.zoom is None else self._place())
        c.bind('<Motion>', self._hover)
        c.bind('<Leave>', lambda _e: self.point_at(''))
        c.bind('<ButtonPress-1>', self._press_event)
        c.bind('<B1-Motion>', lambda e: c.scan_dragto(e.x, e.y, gain=1))
        c.bind('<ButtonRelease-1>', self._release_event)
        for ev in (('<Button-2>', '<Control-Button-1>') if MAC else ('<Button-3>',)):      # right click: decide about a flag
            c.bind(ev, self._popup)
        debug_events(c, 'correction canvas')
        # the keys must not fire while typing in the editor: they are bound to the canvas side only
        for key, fn in (('plus', lambda: self.zoom_by(ZOOM_STEP)), ('equal', lambda: self.zoom_by(ZOOM_STEP)),
                        ('minus', lambda: self.zoom_by(1 / ZOOM_STEP)), ('0', self.zoom_fit), ('1', lambda: self.set_zoom(1.0))):
            c.bind('<Key-%s>' % key, lambda _e, fn=fn: fn())   # '<1>' alone would be a mouse click
        c.bind('<KP_Add>', lambda _e: self.zoom_by(ZOOM_STEP))
        c.bind('<KP_Subtract>', lambda _e: self.zoom_by(1 / ZOOM_STEP))
        c.bind('<Enter>', self._entered)
        self.load()

    # ------------------------------------------------------------------ the screen
    def turn(self, step):
        self.go(step)

    def find(self):
        self.nb.select(self.text_tab)
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, 'end')

    def shown(self):
        (self.words.entry if self.words.mark else self.canvas).focus_set()

    def _entered(self, _e):
        """The pointer comes over the page: its keys work, unless something is being typed beside it."""
        if getattr(self.focus_get(), 'winfo_class', str)() not in ('TEntry', 'Text'):
            self.canvas.focus_set()

    def figures(self):
        row = next((r for r in self.app.rows if r['page'] == self.page_no), None)
        if row is None:
            return []
        page = self.app.index.page_by_no.get(self.page_no) or {}
        facts = [Fact(k, k.capitalize(), row[k], 'warn' if k == 'uncertain' and row[k] else None)
                 for k in ('uncertain', 'watch', 'auto', 'human', 'forward')]
        drawn = [m for m in self._marks if m['where']]
        estimated = sum(1 for m in drawn if not all(w['exact'] for w in m['where']))
        if len(drawn) < len(self._marks):
            facts.append(Fact('unaligned', 'Without a position', len(self._marks) - len(drawn), 'warn'))
        if estimated:
            facts.append(Fact('estimated', 'Position estimated', '%d (outlines)' % estimated))
        if self._img is not None:
            facts.append(Fact('zoom', 'Zoom', '%d%%%s' % (round(self._scale * 100), ' (fit)' if self.zoom is None else '')))
        return facts + [Fact('left', 'Uncertain in the book', sum(r['uncertain'] for r in self.app.rows)),
                        Fact('source', 'Scan', page.get('source_tiff') or '\u2013')]

    def hint(self):
        if self.dirty:
            return 'Unsaved changes.  Save: %s+S' % MOD_LABEL, 'warn'
        if self.words.mark is None:
            return 'Click a marked word to correct it', None
        return 'Return: write \u00b7 %s+Return: mark as correct \u00b7 \u2191 \u2193: other words \u00b7 Esc: none' % MOD_LABEL, None

    def leave(self):
        return self._confirm_leave()

    # ------------------------------------------------------------------ loading and pages
    @property
    def dirty(self):
        return bool(self.editor.edit_modified())

    def _pages(self):
        ix = self.app.index
        return sorted(ix.page_by_no) if ix else []

    def load(self, keep_editor=False):
        """(Re)read the page from the main window's index.  ``keep_editor``: leave what is being typed in the editor
        alone when it has unsaved changes."""
        ix = self.app.index
        n = self.page_no
        page = ix.page_by_no.get(n) if ix else None
        if page is None:
            self.head.configure(text='Page %d: not in the document any more' % n)
            self._img, self._marks, self._orig = None, [], None
            self._set_editor(None)
            self._nav_state()
            self._draw()
            self.words.refresh()
            return
        self.head.configure(text='Page %d of %d%s' % (n, len(ix.page_by_no), ' (%s)' % page['side'] if page.get('side') else ''))
        self._marks = ix.page_marks(n)
        self._orig = ix.page_review(n)
        if not (keep_editor and self.dirty):
            self._set_editor(self._orig)
        path = ix.image_path(n)
        try:
            self._img = Image.open(path).convert('RGB')
            self._error = ''
        except (OSError, AttributeError) as e:
            self._img, self._error = None, 'Cannot open the page image:\n%s\n%s' % (path, e)
        self._nav_state()
        self._draw()
        self.words.refresh()

    def _nav_state(self):
        pages = self._pages()
        i = pages.index(self.page_no) if self.page_no in pages else -1
        self.prev_btn.configure(state='normal' if i > 0 else 'disabled')
        self.next_btn.configure(state='normal' if 0 <= i < len(pages) - 1 else 'disabled')

    def go(self, delta):
        """Show the previous (-1) / next (+1) page."""
        pages = self._pages()
        if self.page_no not in pages:
            return
        i = pages.index(self.page_no) + delta
        if not 0 <= i < len(pages):
            return
        self.go_to(pages[i])

    def go_to(self, n):
        """Show page ``n``.  -> False when it is not: the user cancelled because of unsaved changes, or Claude is reading."""
        if n == self.page_no:
            return True
        if self._asking:
            self.say('Claude is still reading page %d: wait for the answer.' % self.page_no, 'warn')
            return False
        if not self._confirm_leave():
            return False
        self.words.clear()
        self.page_no = n
        self.app.select_page(n)
        self.say('')
        self._set_editor(None)
        self.load()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.app.refresh_foot()
        return True

    # ------------------------------------------------------------------ the editor
    def _set_editor(self, review):
        self._confirmed = {}
        self.editor.configure(state='normal')
        self.editor.delete('1.0', 'end')
        if review is not None:
            self.editor.insert('1.0', json.dumps(review, ensure_ascii=False, indent=1))
        self.editor.edit_reset()
        self.editor.edit_modified(False)
        self.editor.tag_remove('locate', '1.0', 'end')
        self._find_update(jump=False)
        self.save_btn.configure(state='normal' if review is not None else 'disabled')
        self.revert_btn.configure(state='normal' if review is not None else 'disabled')

    # ------------------------------------------------------------------ find in the editor text
    def _collect(self):
        """All matches of the search text (case-insensitive) as ``[(start, end)]``, tagged ``found``."""
        ed = self.editor
        ed.tag_remove('found', '1.0', 'end')
        self._matches = []
        needle = self.find_var.get()
        if not needle:
            return
        n = tk.IntVar(master=ed)
        pos = '1.0'
        while len(self._matches) < 5000:
            pos = ed.search(needle, pos, stopindex='end', nocase=True, count=n)
            if not pos or n.get() == 0:
                break
            end = '%s+%dc' % (pos, n.get())
            ed.tag_add('found', pos, end)
            self._matches.append((pos, end))
            pos = end

    def _find_update(self, jump):
        """The search text changed (or the editor was refilled): re-highlight; ``jump``: go to the first match at or after the cursor."""
        self.editor.tag_remove('current', '1.0', 'end')
        self._collect()
        if not self.find_var.get():
            self.find_count.configure(text='')
        elif not self._matches:
            self.find_count.configure(text='no match', foreground=NOTE_FG)
        elif jump:
            here = self.editor.index('insert')
            self._goto(next((i for i, (a, _b) in enumerate(self._matches) if self.editor.compare(a, '>=', here)), 0))
        else:
            self.find_count.configure(text='%d match%s' % (len(self._matches), '' if len(self._matches) == 1 else 'es'), foreground=MUTED)

    def find_next(self, direction=1):
        """Next (1) / previous (-1) match after the cursor, wrapping around.  Matches are collected again first: the text
        may have been edited since the last search."""
        self._collect()
        if not self._matches:
            self.find_count.configure(text='no match' if self.find_var.get() else '', foreground=NOTE_FG)
            return
        ed, here = self.editor, self.editor.index('insert')
        if direction > 0:
            i = next((k for k, (a, _b) in enumerate(self._matches) if ed.compare(a, '>', here)), 0)
        else:
            i = next((k for k in range(len(self._matches) - 1, -1, -1) if ed.compare(self._matches[k][0], '<', here)),
                     len(self._matches) - 1)
        self._goto(i)

    def _goto(self, i):
        a, b = self._matches[i]
        ed = self.editor
        ed.tag_remove('current', '1.0', 'end')
        ed.tag_add('current', a, b)
        ed.tag_remove('locate', '1.0', 'end')
        ed.mark_set('insert', a)
        ed.see(a)
        self.find_count.configure(text='%d of %d' % (i + 1, len(self._matches)), foreground=MUTED)

    def _modified(self, _e=None):
        if self.editor.edit_modified():                      # Tk sends <<Modified>> late: it must not hide Claude's note
            self.say(self._claude_note or '', 'warn' if self._claude_note else None)
        else:
            self._claude_note = None

    def check(self):
        """Validate the editor text.  -> ``(changes, errors)`` (see ``unit_edits.validate_review``)."""
        if self._orig is None:
            return {}, ['no page loaded']
        return unit_edits.validate_review(self._orig, self.editor.get('1.0', 'end-1c'))

    def save(self, corrected=None, later=True):
        """Store the changed texts; -> True when the editor is in a saved state afterwards.  ``corrected``: ``(mark, new
        word)`` of a word just written by hand; with ``later`` the later same words are corrected with it (``forward.py``)."""
        changes, errors = self.check()
        if errors:
            self.say('Not saved: ' + '   '.join(errors[:3]), 'fail')
            return False
        confirmed = self._confirmed                              # reloading the page forgets them
        if not changes and confirmed:
            return self._accept_confirmed(confirmed, '')
        if not changes:
            self.editor.edit_modified(False)
            self.say('Nothing to save: no "text" was changed.')
            return True
        try:
            self.editor.edit_modified(False)                     # so that load(keep_editor=True) refreshes this editor
            carried, note = {'texts': {}, 'forward': {}, 'left': ()}, ''
            if corrected:
                m, new = corrected
                carried = forward.carry(self.app.index, m, new, changes, [], later)
                note = forward.summary(carried, new, back=new == forward.form(m))
            n = self.app.commit_edits({**changes, **carried['texts']}, carried['forward'], carried['left'])
            note = '  '.join(s for s in (note, self._learned(changes)) if s)
        except (OSError, ValueError, KeyError) as e:
            self.editor.edit_modified(True)
            self.say('Not saved: %s' % e, 'fail')
            return False
        saved = 'Saved %d unit%s to review/unit_edits.json.' % (n, '' if n == 1 else 's') + ('  ' + note if note else '')
        self._carried = note
        self.say(saved, 'ok')
        return self._accept_confirmed(confirmed, saved + '  ') if confirmed else True

    def _learned(self, units):
        """The words of these units were decided by a human: those corrected the same way often enough become a rule for the
        later marked words (``forward.learned``).  -> what was done, or ``''``."""
        words = {forward.form(m) for m in self.app.index.all_marks() if m['unit'] in units and m['cls'] == 'human'}
        typed = self.check()[0] if self.editor.edit_modified() else {}      # not saved yet: its save would undo ours
        r = forward.learned(self.app.index, words, typed)
        if r['words']:
            self.app.commit_edits(r['texts'], r['forward'])
        return forward.learned_summary(r)

    def _accept_confirmed(self, confirmed, saved):
        """Accept the flags Claude confirmed (flag key -> word), as far as they are still open and the text still has that
        word.  -> True when the editor is in a saved state afterwards."""
        keys = [k for k, uid, s, e, text in self._open_flags() if confirmed.get(k) == text[s:e]]
        def mutate(d):
            for k in keys:
                ocr_decisions.resolve(d, k, ocr_decisions.ACCEPT)
        self.editor.edit_modified(False)
        try:
            self.app.update_decisions(mutate)
        except (OSError, ValueError) as e:
            self._confirmed = confirmed
            self.editor.edit_modified(True)
            self.say('%sThe words Claude confirmed were not saved: %s' % (saved, e), 'fail')
            return False
        self._confirmed = {}
        self.say('%s%d word%s confirmed by Claude accepted as they are (review/ocr_decisions.json).' % (
            saved, len(keys), '' if len(keys) == 1 else 's'), 'ok')
        return True

    def _open_flags(self):
        """The undecided flags of the page in the text as it stands in the editor: ``[(key, unit id, start, end, unit text)]``."""
        out = []
        for m in sorted(self._marks, key=self._order):
            if m['kind'] == 'flag' and m['cls'] in FLAGGED and not m.get('decision') and m.get('key'):
                at = self.word_at(m)
                if at is not None:
                    out.append((m['key'], at[0], at[2], at[3], at[1]))
        return out

    def revert(self):
        """Throw away the unsaved changes in the editor."""
        if self._orig is not None:
            self._set_editor(self._orig)

    def _confirm_leave(self):
        if not self.dirty:
            return True
        a = messagebox.askyesnocancel('Unsaved changes', 'Page %d has unsaved changes.\n\nSave them?' % self.page_no, parent=self)
        if a is None:
            return False
        return self.save() if a else True

    def show_in_text(self, mark):
        self.nb.select(self.text_tab)
        self.locate(mark)
        self.editor.focus_set()

    def locate(self, mark):
        """Put the cursor on the word of ``mark`` in the editor text, as it is spelled now (``unit_edits.word_range``)."""
        if self._orig is None:
            return False
        text = self.editor.get('1.0', 'end-1c')
        at = text.find('"unit_id": %s' % json.dumps(mark['unit']))
        key = text.find('"text": "', at) if at >= 0 else -1
        if key < 0:
            return False
        start = key + len('"text": "')
        needle = self._pipeline_word(mark)
        if not needle:
            return False
        end = text.find('",\n', start)                          # end of this unit's "text" value (the next key follows)
        end = len(text) if end < 0 else end
        try:
            value = json.loads('"%s"' % text[start:end])         # the text as typed in the editor, unescaped
        except ValueError:                                       # a half-typed escape: search in the raw editor text
            value = None
        unit = self.app.index.units.get(mark['unit']) if self.app.index else None
        if value is not None and unit is not None:
            r = unit_edits.word_range(unit, mark['offset'], needle, value)       # also finds an edited word
            if r is None or r[0] == r[1]:                        # the word is gone: its place, or the paragraph
                pos, n = start + (len(json.dumps(value[:r[0]], ensure_ascii=False)) - 2 if r else 0), 0
            else:
                pos = start + len(json.dumps(value[:r[0]], ensure_ascii=False)) - 2
                n = len(json.dumps(value[r[0]:r[1]], ensure_ascii=False)) - 2
        else:
            enc = json.dumps(needle, ensure_ascii=False)[1:-1]
            pos = text.find(enc, start, end)
            pos, n = (start, 0) if pos < 0 else (pos, len(enc))
        self.editor.tag_remove('locate', '1.0', 'end')
        a, b = '1.0+%dc' % pos, '1.0+%dc' % (pos + max(n, 1))
        self.editor.tag_add('locate', a, b)
        self.editor.mark_set('insert', a)
        self.editor.see(a)
        return True

    # ------------------------------------------------------------------ zoom
    def _fit_scale(self):
        c = self.canvas
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        return min(w / self._img.width, h / self._img.height) if self._img is not None else 1.0

    def _zoomed(self, value):
        self.zoom = value
        self._draw()

    def set_zoom(self, value):
        """``value``: display pixels per page pixel (clamped); ``None``: fit the page to the window."""
        if self._img is not None:
            self.zoomer.zoom_to(value)

    def zoom_by(self, factor):
        self.set_zoom(self._scale * factor)

    def zoom_fit(self):
        self.set_zoom(None)

    # ------------------------------------------------------------------ drawing
    def _draw(self):
        """Render the page with its marks at the current scale and put it on the canvas."""
        c = self.canvas
        if self._img is None:
            c.delete('all')
            w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
            c.create_text(w // 2, h // 2, text=getattr(self, '_error', '') or 'No image', fill=STATUS_COLORS['fail'], justify='center')
            self._pic = None
            c.configure(scrollregion=(0, 0, w, h))
            return
        self._scale = self._fit_scale() if self.zoom is None else self.zoom
        size = (max(1, int(self._img.width * self._scale)), max(1, int(self._img.height * self._scale)))
        shown = {k for k, v in self.show.items() if v.get()}
        img, self._hits = compose_marks(self._img, size, self._marks, shown)
        release_pending_images()
        self._photo = SafePhoto(img, master=self.canvas)      # explicit master: tkinter's default root may be another
        self._pic = img
        self._place()
        self.app.refresh_foot()

    def _place(self):
        """Position the rendered image: centred when smaller than the window, scrollable when larger."""
        c = self.canvas
        if self._img is None or self._photo is None:
            return
        iw, ih = self._photo.width(), self._photo.height()
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        self._origin = (max(0, (w - iw) // 2), max(0, (h - ih) // 2))
        c.delete('all')
        c.create_image(self._origin[0], self._origin[1], image=self._photo, anchor='nw')
        c.configure(scrollregion=(0, 0, max(w, iw), max(h, ih)))
        self.zoomer.settle(self._origin, (iw, ih))
        self._outline()

    def _mark_at(self, e):
        x, y = self.canvas.canvasx(e.x) - self._origin[0], self.canvas.canvasy(e.y) - self._origin[1]
        found = [m for (x1, y1, x2, y2, m) in self._hits if x1 <= x <= x2 and y1 <= y <= y2]
        return found[-1] if found else None          # the last one is drawn on top

    # ------------------------------------------------------------------ decisions about flags
    def menu_for(self, m):
        """The actions for a mark: ``[(label, callable)]`` (``None`` is a separator)."""
        items = [('Find in the text', lambda: self.show_in_text(m))]
        if m['cls'] == 'forward':
            return items + [None, ('Confirm \u201e%s\u201d' % m['now'], lambda: self.mark_correct(m)),
                            ('Put \u201e%s\u201d back here' % forward.form(m), lambda: self.put_back(m))]
        if self.is_ligature(m):
            if m.get('decision'):
                return items + [None, ('Undo my decision', lambda: self.decide(m, None))]
            return items + [None, ('Confirm \u201e%s\u201d' % m['after'], lambda: self.mark_correct(m))] if m['cls'] == 'watch' else items
        if m['kind'] != 'flag':
            return items
        items.append(None)
        if m.get('decision'):
            items.append(('Undo my decision', lambda: self.decide(m, None)))
            if m['decision'] == 'word accepted':
                items.append(("Stop accepting \u201e%s\u201d everywhere" % m['token'], lambda: self.accept_everywhere(m, False)))
            return items
        items.append(('Accept as it is', lambda: self.decide(m, ocr_decisions.ACCEPT)))
        for c in m.get('candidates', [])[:4]:
            if c and c != m['token']:
                items.append(('Replace with \u201e%s\u201d' % c, lambda c=c: self.decide(m, c)))
        items.append(('Accept \u201e%s\u201d everywhere' % m['token'], lambda: self.accept_everywhere(m, True)))
        return items

    def _popup(self, e):
        m = self._mark_at(e)
        if m is None:
            return
        menu = tk.Menu(self, tearoff=False)
        for it in self.menu_for(m):
            if it is None:
                menu.add_separator()
            else:
                menu.add_command(label=it[0], command=it[1])
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _decided(self, text):
        self.say(text + '  Stored in review/ocr_decisions.json; the next pipeline run (Run pipeline with --resume) '
                                          'applies it to the corrected document.', 'ok')

    def _update(self, mutate, message):
        try:
            changed = self.app.update_decisions(mutate)
        except (OSError, ValueError) as e:
            self.say('Not saved: %s' % e, 'fail')
            return False
        if changed:
            self._decided(message)
        return changed

    def decide(self, m, resolution):
        """Accept the flag as it is (``ocr_decisions.ACCEPT``), replace its word, or (``None``) take the decision back."""
        key = m['key']
        if resolution is None:
            return self._update(lambda d: ocr_decisions.unresolve(d, key), 'Decision taken back.')
        if self.is_ligature(m):
            return self._update(lambda d: ocr_decisions.resolve(d, key, resolution), '\u201e%s\u201d is confirmed.' % resolution)
        what = 'accepted as it is' if resolution == ocr_decisions.ACCEPT else 'to be replaced with \u201e%s\u201d' % resolution
        ok = self._update(lambda d: ocr_decisions.resolve(d, key, resolution), '\u201e%s\u201d %s.' % (m['token'], what))
        if ok and resolution != ocr_decisions.ACCEPT:
            note = self._learned({m['unit']})
            if note:
                self.say('%s  %s' % (self.said, note), 'ok')
        return ok

    def accept_everywhere(self, m, on=True):
        w = m['token']
        if on:
            return self._update(lambda d: ocr_decisions.accept_word(d, w), '\u201e%s\u201d is accepted everywhere.' % w)
        return self._update(lambda d: ocr_decisions.forget_word(d, w), '\u201e%s\u201d is no longer accepted everywhere.' % w)

    def accept_page(self, classes):
        """Accept every still open flag of this page whose class is in ``classes`` as it is."""
        flags = {m['key']: m for m in self._marks if (m['kind'] == 'flag' or self.is_ligature(m)) and m['cls'] in classes
                 and not m.get('decision')}
        if not flags:
            self.say('No open %s words on this page.' % ' or '.join(classes))
            return False
        if 'uncertain' in classes and not messagebox.askyesno(
                'Accept uncertain words', 'Accept %d flagged words (%d uncertain) on page %d as they are?\n\n'
                'Uncertain words are the strong candidates for a mistake; accept them only after comparing with the page.' % (
                    len(flags), sum(m['cls'] == 'uncertain' for m in flags.values()), self.page_no), icon='warning', parent=self):
            return False
        def mutate(d):
            for k, m in flags.items():
                ocr_decisions.resolve(d, k, m['after'] if self.is_ligature(m) else ocr_decisions.ACCEPT)
        return self._update(mutate, '%d words accepted as they are.' % len(flags))

    def _hover(self, e):
        m = self._mark_at(e)
        self.point_at(describe_mark(m) if m else '')

    def _press_event(self, e):
        self._press = (e.x, e.y)
        self.canvas.focus_set()
        self.canvas.scan_mark(e.x, e.y)

    def _release_event(self, e):
        """A click (the pointer hardly moved) on a mark shows it in the word panel; a drag only moved the page."""
        if self._press is None or abs(e.x - self._press[0]) > 4 or abs(e.y - self._press[1]) > 4:
            return
        m = self._mark_at(e)
        if m is not None:
            self.open_word(m)

    # ------------------------------------------------------------------ the word panel (gui_word.WordPanel)
    def open_word(self, m, note='', level=None):
        """Mark ``m`` in the word panel."""
        self.nb.select(self.words)
        self.words.show(m, note, level)

    @staticmethod
    def same_mark(a, b):
        return all(a[k] == b[k] for k in ('unit', 'offset', 'length', 'kind'))      # the marks are rebuilt on every save

    @staticmethod
    def is_ligature(m):
        """A Fraktur ligature the program corrected (``ocrfix.LIGATURES``): marked until a human confirms the word."""
        return m['kind'] == 'auto' and m.get('rule') == 'ligature' and bool(m.get('key'))

    @staticmethod
    def _pipeline_word(m):
        """How the pipeline's text spells the word: the corrected word of a correction; of a flag, still the OCR word."""
        return m['after'] if m['kind'] in ('auto', 'human') and m.get('after') else m.get('token')

    def _order(self, m):
        units = [u['unit_id'] for u in self._orig['units']] if self._orig else []
        return (units.index(m['unit']) if m['unit'] in units else len(units), m['offset'], m['length'], m['kind'])

    def word_marks(self):
        """The marks of the page in reading order, without the classes that are switched off."""
        return sorted((m for m in self._marks if self.show[m['cls']].get()), key=self._order)

    def neighbour(self, m, delta):
        """The next (+1) / previous (-1) visible mark of the page, or ``None``.  ``m`` itself may be hidden by now."""
        here = self._order(m)
        if delta > 0:
            return next((x for x in self.word_marks() if self._order(x) > here), None)
        return next((x for x in reversed(self.word_marks()) if self._order(x) < here), None)

    def next_open(self, m):
        """The next open flag (uncertain or watch, unless switched off) after ``m`` on the page, or ``None``."""
        here = self._order(m)
        return next((x for x in self.word_marks() if x['cls'] in FLAGGED and self._order(x) > here), None)

    def words_in_use(self):
        """The word panel is what the person sees: neither another screen nor the text of the page."""
        return self.app.current == self.NAME and self.nb.select() == str(self.words)

    def next_flagged_page(self):
        """The next page of the book with an open flag (uncertain or watch, unless switched off), or ``None``."""
        classes = [c for c in FLAGGED if self.show[c].get()]
        return next((r['page'] for r in sorted(self.app.rows, key=lambda r: r['page'])
                     if r['page'] > self.page_no and any(r[c] for c in classes)), None)

    def next_page_word(self, note='', level=None):
        """On to the first open flag of the next page that has one.  -> False when there is none, or the page was not left."""
        n = self.next_flagged_page()
        if n is None or not self.go_to(n):
            return False
        flags = [m for m in self.word_marks() if m['cls'] in FLAGGED]
        if flags:
            self.open_word(flags[0], '%sContinued on page %d.' % (note + '   ' if note else '', n), level)
        return True

    def mark_correct(self, m):
        """The flagged word is right as it is (like *Accept as it is* in the right-click menu); a word corrected forward is
        confirmed and counts as corrected by hand.  -> ``(ok, message)``."""
        if m['cls'] == 'forward':
            unit = self.app.index.units[m['unit']]
            try:
                self.app.commit_edits({m['unit']: unit['text']},
                                      {m['unit']: [e for e in unit.get('ocr_forward', []) if e['offset'] != m['offset']]})
                note = self._learned({m['unit']})
            except (OSError, ValueError, KeyError) as e:
                self.say('Not saved: %s' % e, 'fail')
                return False, 'Not saved: %s' % e
            text = '\u201e%s\u201d is confirmed.' % m['now'] + ('\n' + note if note else '')
            self.say(text, 'ok')
            return True, text
        if self.is_ligature(m):
            return self.decide(m, m['after']), self.said
        if not self.decide(m, ocr_decisions.ACCEPT):
            return False, self.said or 'Not saved.'
        return True, '\u201e%s\u201d is marked as correct.' % m['token']

    def _show_changed(self):
        self._draw()
        self.words.refresh()

    def word_at(self, m):
        """The word of a mark in the text as it stands in the editor -> ``(unit id, unit text, start, end)`` or ``None``."""
        try:
            units = {u['unit_id']: u['text'] for u in json.loads(self.editor.get('1.0', 'end-1c'))['units']}
            text = units[m['unit']]
            r = unit_edits.word_range(self.app.index.units[m['unit']], m['offset'], self._pipeline_word(m) or '', text)
        except (ValueError, KeyError, TypeError, AttributeError):          # half-typed JSON, or the page is gone
            return None
        if r is None:
            return None
        s, e = r
        while e > s and text[e - 1].isspace():                   # "B. " of an added space after an abbreviation
            e -= 1
        while s < e and text[s].isspace():
            s += 1
        return m['unit'], text, s, e

    def put_back(self, m):
        """Undo one forward correction: the word as it was, open again and not corrected forward any more.  The later ones stay."""
        ok, text = self.write_word(m, m['now'], forward.form(m), carry=False)
        self.say(text, 'ok' if ok else 'fail')
        return ok

    def write_word(self, m, shown, new, carry=True):
        """Replace the word of a mark, which read ``shown`` when it was offered, and save; for a marked word also the later
        same words of the book (``carry``, see ``forward.py``).  -> ``(ok, message)``."""
        if not new:
            return False, 'Not written: the box is empty.  To take a word out, delete it in the text of the page.'
        cur = self.word_at(m)
        if cur is None:
            return False, 'Not written: the word was not found in the text (is the JSON of the text valid?).'
        uid, text, s, _e = cur
        k = unit_edits.nearest_word(text, shown, s)
        if k is None:
            return False, 'Not written: the text has changed, \u201e%s\u201d is not in it any more.' % shown
        self._replace_editor(caption_tools.apply_to_review(self.editor.get('1.0', 'end-1c'),
                                                           {uid: text[:k] + new + text[k + len(shown):]}))
        if not self.save((m, new) if m['kind'] != 'human' else None, carry):
            return False, self.said
        return True, 'Written: \u201e%s\u201d \u2192 \u201e%s\u201d' % (shown, new) + ('\n' + self._carried if self._carried else '')

    def show_mark(self, m):
        """Outline the mark on the page (scrolled into view) and put the cursor on its word in the text."""
        self.select_mark(m)
        self.locate(m)
        if not m['where'] or self._photo is None:
            return
        c, (x1, y1, x2, y2) = self.canvas, m['where'][0]['bbox']
        for lo, hi, size, off, view, move in ((x1, x2, self._photo.width(), self._origin[0], c.xview(), c.xview_moveto),
                                              (y1, y2, self._photo.height(), self._origin[1], c.yview(), c.yview_moveto)):
            a, b = (lo * self._scale + off) / (size + 2 * off), (hi * self._scale + off) / (size + 2 * off)
            if a < view[0] or b > view[1]:
                move(max(0.0, (a + b) / 2 - (view[1] - view[0]) / 2))

    def select_mark(self, m):
        self._selected = m
        self._outline()

    def _outline(self):
        c = self.canvas
        c.delete('selected')
        if self._selected is None or self._photo is None:
            return
        for w in self._selected['where']:
            x1, y1, x2, y2 = [v * self._scale for v in w['bbox']]
            ox, oy = self._origin
            c.create_rectangle(ox + x1 - 6, oy + y1 - 6, ox + x2 + 6, oy + y2 + 6, outline=WORD_OUTLINE, width=3, tags='selected')

    # ------------------------------------------------------------------ Claude reads the page (claude_page.py)
    def _editor_texts(self):
        """Unit id -> text as it stands in the editor; ``None`` when the JSON there is not valid."""
        try:
            return {u['unit_id']: u['text'] for u in json.loads(self.editor.get('1.0', 'end-1c'))['units']}
        except (ValueError, KeyError, TypeError):
            return None

    def claude_help(self):
        """Send the page image and its paragraphs to Claude; the answer goes into the editor as an unsaved change."""
        if self._asking or self._orig is None or self._img is None:
            return
        if self.check()[1]:
            self.say('Claude was not asked: the review JSON has an error; fix it or press Revert first.', 'fail')
            return
        sent, ix, n, project = self._editor_texts(), self.app.index, self.page_no, self.app.project
        parts = claude_page.page_parts(ix, n, sent)
        if not parts:
            messagebox.showinfo('Claude Help!', 'Page %d has no text paragraphs, so there is nothing Claude could correct.\n\n'
                                'Claude fills in the text of the paragraphs the pipeline found; it cannot add new ones yet.' % n,
                                parent=self)
            return
        words = claude_page.flagged_words(parts, [f[:4] for f in self._open_flags()])
        t = project.translation
        model = str(t.get('model') or '').strip() if t.get('provider') == 'claude-code' else ''
        lang, timeout = project.ocr_lang(), t.get('timeout') or 600
        self._asking = True
        self.claude_btn.configure(state='disabled', text='Claude reads…')
        self.say('Page %d was sent to Claude; the answer usually takes less than a minute.' % n)

        def done(answer, error):
            if self.winfo_exists():
                self._asking = False
                self.claude_btn.configure(state='normal', text='Claude Help!')
                self._claude_answer(parts, sent, words, answer, error)
        run_async(self.app, lambda: claude_page.ask(ix, n, parts, lang, model, timeout, words=words), done)

    def _claude_answer(self, parts, sent, words, answer, error):
        now = self._editor_texts()
        if error is None and now is None:
            error = 'the review JSON was changed and is not valid any more'
        if error is not None:
            self.say('Claude Help! did not work: %s' % error, 'fail')
            return
        changes, skipped = claude_page.merge(parts, answer, sent, now)
        if changes:
            self._replace_editor(caption_tools.apply_to_review(self.editor.get('1.0', 'end-1c'), changes))
            for uid, new in changes.items():
                self._tag_changes(uid, now[uid], new)
            first = self.editor.tag_nextrange('claude', '1.0')
            if first:
                self.nb.select(self.text_tab)
                self.editor.see(first[0])
        s = 'Claude changed %d of %d paragraphs (highlighted).  Compare with the page, then Save; Revert drops them.' % (
            len(changes), len(parts)) if changes else 'Claude read %d paragraphs and changed nothing.' % len(parts)
        s += self._judge_words(words, answer)
        if skipped:
            s += '  Left alone, because you edited them meanwhile: %s.' % ', '.join(skipped)
        lost = answer['missing']
        if lost:
            s += '  Printed outside all paragraphs, not filled in: %s%s' % (', '.join(lost[:12]), ' … (%d)' % len(lost) if len(lost) > 12 else '')
        if self._confirmed:                                      # something to save, also when no text was changed
            self.editor.edit_modified(True)
        self._claude_note = s if changes or self._confirmed else None
        self.say(s, 'warn' if changes or self._confirmed or skipped or lost else None)
        self.words.refresh()

    def _judge_words(self, words, answer):
        """Keep the flagged words Claude confirmed for Save.  -> what to say about the flagged words."""
        if not words:
            return ''
        confirmed, differs, unread = claude_page.judge(words, answer)
        here = {k: text[s:e] for k, _uid, s, e, text in self._open_flags()}
        same = lambda w: here.get(w['key']) == w['word']         # not when the text was changed there, by Claude or by hand
        self._confirmed = {w['key']: w['word'] for w in confirmed if same(w)}
        left = ['%s (Claude reads %s)' % (w['word'], answer['words'][w['n']][0]) for w in differs if same(w)]
        left += [w['word'] for w in unread if same(w)]
        s = '  Flagged words: %d of %d confirmed, accepted when you Save.' % (len(self._confirmed), len(words))
        if left:
            s += '  Still to check: %s%s.' % (', '.join(left[:12]), ' … (%d)' % len(left) if len(left) > 12 else '')
        return s

    def _tag_changes(self, uid, old, new):
        """Highlight the words of a unit's new text that differ from the old one."""
        text = self.editor.get('1.0', 'end-1c')
        at = text.find('"unit_id": %s' % json.dumps(uid))
        key = text.find('"text": "', at) if at >= 0 else -1
        if key < 0:
            return
        start = key + len('"text": "')
        a, b = [list(re.finditer(r'\S+', t)) for t in (old, new)]
        pos = lambda k: '1.0+%dc' % (start + len(json.dumps(new[:k], ensure_ascii=False)) - 2)
        for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, [m.group() for m in a], [m.group() for m in b],
                                                             autojunk=False).get_opcodes():
            if tag != 'equal' and j2 > j1:
                self.editor.tag_add('claude', pos(b[j1].start()), pos(b[j2 - 1].end()))

    # ------------------------------------------------------------------ captions
    def open_captions(self):
        """The caption helper for this page (``CaptionDialog``)."""
        if self._img is None or self._orig is None:
            return
        caps = caption_tools.caption_units(self._orig, self.app.index.page_by_no[self.page_no])
        if not caps:
            messagebox.showinfo('Captions', 'Page %d has no captions.' % self.page_no, parent=self)
            return
        CaptionDialog(self, caps)

    def apply_caption_texts(self, changes):
        """Put caption texts (unit id -> text) into the review JSON in the editor; Save stores them."""
        try:
            new = caption_tools.apply_to_review(self.editor.get('1.0', 'end-1c'), changes)
        except ValueError as e:
            messagebox.showerror('Captions', str(e), parent=self)
            return False
        self._replace_editor(new)
        self.say('%d caption text(s) changed in the review JSON: Save to keep them.' % len(changes), 'warn')
        return True

    def _replace_editor(self, new):
        """Another review JSON in the editor, as an unsaved change."""
        self._claude_note = None
        top = self.editor.yview()[0]
        self.editor.delete('1.0', 'end')
        self.editor.insert('1.0', new)
        self.editor.yview_moveto(top)
        self.editor.edit_modified(True)
        self._modified()

    def destroy(self):
        self._photo = self._pic = None               # freed here, in the main thread, not by a later garbage collection
        self._img = None
        super().destroy()


class CaptionDialog(tk.Toplevel):
    """Captions of one page, one at a time: the caption enlarged, its text, *Read again* (the caption strip alone,
    enlarged, as one text line), *Join with next* (for a caption the OCR cut into pieces: the next piece's unit is
    emptied) and *Apply* (the texts go into the page's review JSON; the window's Save keeps them)."""

    def __init__(self, win, caps):
        super().__init__(win)
        self.win, self.caps = win, caps
        self.texts = [c['text'] for c in caps]
        self.i = 0
        self._photo = None
        self.title('Captions – page %d' % win.page_no)
        self.geometry('820x560')
        self.transient(win.winfo_toplevel())
        lst = ttk.Frame(self, padding=(10, 8))
        lst.pack(fill='x')
        self.listbox = tk.Listbox(lst, height=min(6, len(caps)), exportselection=False, font=mono_font())
        self.listbox.pack(fill='x')
        self.listbox.bind('<<ListboxSelect>>', lambda _e: self._select())
        self.canvas = tk.Canvas(self, bg=CANVAS_BG, highlightthickness=0, height=160)
        self.canvas.pack(fill='x', padx=10)
        self.raw = ttk.Label(self, text='', foreground=MUTED, wraplength=780, justify='left', padding=(10, 6, 10, 0))
        self.raw.pack(fill='x')
        ttk.Label(self, text='Caption text (as printed, German):', padding=(10, 6, 10, 2)).pack(fill='x')
        self.text = tk.Text(self, height=3, wrap='word', font=mono_font(), bg=TEXT_BG, fg=TEXT_FG,
                            insertbackground=TEXT_FG, relief='flat', padx=6, pady=4)
        self.text.pack(fill='x', padx=10)
        self.text.bind('<KeyRelease>', lambda _e: self._store())
        bb = ttk.Frame(self, padding=(10, 8))
        bb.pack(fill='x')
        ttk.Button(bb, text='Read again', command=self.read_again).pack(side='left')
        self.join_btn = ttk.Button(bb, text='Join with next', command=self.join_next)
        self.join_btn.pack(side='left', padx=6)
        ttk.Button(bb, text='OCR text', command=self.restore).pack(side='left')
        ttk.Button(bb, text='Close', command=self.destroy).pack(side='right')
        ttk.Button(bb, style='Accent.TButton', text='Apply', command=self.apply).pack(side='right', padx=6)
        self.status = ttk.Label(self, text='Read again: OCR of this caption alone, enlarged.  Join with next: for a '
                                           'caption cut into pieces (the next piece is emptied and not translated).',
                                foreground=MUTED, wraplength=780, justify='left', padding=(10, 0, 10, 8))
        self.status.pack(fill='x')
        self._fill_list()
        self.listbox.selection_set(0)
        self._select()

    def _fill_list(self):
        self.listbox.delete(0, 'end')
        for c, t in zip(self.caps, self.texts):
            mark = '*' if t != c['text'] else ' '
            self.listbox.insert('end', '%s %s  %s' % (mark, c['unit_id'], t or '(empty)'))

    def _select(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        self.i = sel[0]
        c = self.caps[self.i]
        img = self.win._img
        box = caption_tools.row_box(c, self.caps, img.width)
        z_img, _ = caption_tools.zoomed(img, box, width=max(200, self.canvas.winfo_width() or 780), turn=c.get('turn'))
        if z_img.height > 300:
            z_img = z_img.resize((int(z_img.width * 300 / z_img.height), 300))
        self._photo = SafePhoto(z_img, master=self.canvas)
        self.canvas.configure(height=z_img.height)
        self.canvas.delete('all')
        self.canvas.create_image(0, 0, image=self._photo, anchor='nw')
        self.raw.configure(text='OCR read: %s' % c['text_raw'])
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', self.texts[self.i])
        self.join_btn.configure(state='normal' if self.i < len(self.caps) - 1 else 'disabled')

    def _store(self):
        self.texts[self.i] = self.text.get('1.0', 'end-1c').strip()
        self._refresh_row()

    def _refresh_row(self):
        c, t = self.caps[self.i], self.texts[self.i]
        self.listbox.delete(self.i)
        self.listbox.insert(self.i, '%s %s  %s' % ('*' if t != c['text'] else ' ', c['unit_id'], t or '(empty)'))
        self.listbox.selection_set(self.i)

    def read_again(self):
        c = self.caps[self.i]
        self.configure(cursor='watch'); self.update_idletasks()
        try:
            text, conf = caption_tools.read_again(self.win._img, c['bbox'], self.win.app.project.ocr_lang(), turn=c.get('turn'))
        except Exception as e:                       # tesseract missing or failing: say so, keep the text
            self.status.configure(text='Read again failed: %s' % e, foreground=NOTE_FG)
            return
        finally:
            self.configure(cursor='')
        if not text:
            self.status.configure(text='Read again found no text.', foreground=NOTE_FG)
            return
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)
        self._store()
        self.status.configure(text='Read again (confidence %.0f): check it against the picture, then Apply.' % conf,
                              foreground=MUTED)

    def join_next(self):
        try:
            self.texts = caption_tools.join_texts(self.texts, self.i)
        except ValueError as e:
            self.status.configure(text=str(e), foreground=NOTE_FG)
            return
        self._fill_list()
        self.listbox.selection_set(self.i)
        self._select()
        self.status.configure(text='Joined with %s (now empty): Read again often fixes the whole line.'
                                   % self.caps[self.i + 1]['unit_id'], foreground=MUTED)

    def restore(self):
        self.texts[self.i] = self.caps[self.i]['text']
        self._select(); self._refresh_row()

    def apply(self):
        changes = {c['unit_id']: t for c, t in zip(self.caps, self.texts) if t != c['text']}
        if not changes:
            self.status.configure(text='Nothing changed.', foreground=MUTED)
            return
        if self.win.apply_caption_texts(changes):
            self.destroy()

    def destroy(self):
        self._photo = None
        super().destroy()
