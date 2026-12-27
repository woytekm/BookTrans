"""The render window: the rebuilt pages next to the scan, the layout checks, book settings and adjustments.

One window per project (Project > Render pages…).  It works on a ``render_session.RenderSession``: the layout of the
whole book is computed in the GUI process, in a worker thread (a few seconds for a book), and a page is drawn at the
zoom on screen, so the text stays sharp.  Every change is saved at once: book settings in ``project.json``
(``render``), block and page adjustments in ``review/render_overrides.json``; then the book is laid out again and the
page redrawn.  *Render book…* runs ``render.py`` as a subprocess for the full-resolution pages and the PDF
(``project.render_command``) -> ``<project>/render/``.

Layout of the window: the page list (with the check counts of every page) on the left; the page in the middle
(rebuilt, original, or both side by side; click a text block to select it); on the right four tabs: *Book*
(fonts, letter-spacing, size, word space, indent, page fit, background, ink), *Page* (the page's fit, its checks),
*Move* (blocks given another place, ``gui_move.py``) and *Block* (the selected block: how it is set, its adjustments; its Polish text opens in a window, ``gui_textblock.py``).
"""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageColor

from gui_widgets import (bind_wheel, debug_events, BLOCK_OUTLINE, CANVAS_BG, CHECK_COLORS, MOD, MOD_LABEL, MUTED, NOTE_FG, SELECT_OUTLINE,
                         ADJUSTED_OUTLINE, SEL_BG, SEL_FG, STATUS_COLORS, TEXT_BG, TEXT_FG, SafePhoto,
                         release_pending_images, reveal_in_file_manager, run_async)
import added
import render_overrides
import view_state
from added import ADDED_PAGES
from project import BACKGROUNDS, FONT_KEYS, FONT_SETS, PAGE_POSITIONS, RESOLUTIONS, ProjectError
from figure_edits import ROLES as FE_ROLES
from render_session import CHECK_KINDS, RenderSession, output_files
from gui_move import MoveTab
from gui_textblock import TextBlockWindow
from typeset import DEFAULT_EXTRA, EXTRA_FONTS, LIBRARY, default_fonts, default_fonts_file, font_spec

FLOW_WAIT = 1200         # ms without another move before the text goes round a moved picture
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 1.25, 0.15, 4.0
GAP = 16                                             # px between original and rebuilt in the side-by-side view
FIELD_MIN, HINT_WRAP = 100, 160     # px: a field beside a hint, and the width at which the hint goes on on a new line
VIEWS = (('both', 'Side by side'), ('rebuilt', 'Rebuilt'), ('original', 'Original'))
PAGE_COLUMNS = (('page', 'Page', 44, 'e'), ('side', '', 22, 'center'), ('lines', 'Lines', 52, 'e'),
                ('fit', 'Fit', 70, 'w'), ('checks', 'Checks', 110, 'w'))
LEFT_W, RIGHT_W = 300, 390                           # initial widths of the page list and the tabs
CHECK_SHORT = {'collision': 'hit', 'overflow': 'over', 'drift': 'drift', 'blank': 'empty', 'loose': 'loose', 'tight': 'tight'}
ANCHORS = ('', 'left', 'right', 'center')
FIRST_LINES = ('',) + render_overrides.FIRST_LINES


def _num(text, what):
    t = str(text).strip().replace(',', '.')
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        raise ValueError('%s must be a number (or empty)' % what)


def fit_text(body):
    if not body:
        return ''
    parts = []
    if body['size_factor'] != 1.0:
        parts.append('size %.3g' % body['size_factor'])
    if body['track_delta_em']:
        parts.append('ls %+.2f' % body['track_delta_em'])
    return ', '.join(parts) or 'base'


def checks_text(counts):
    return ' '.join('%s %d' % (CHECK_SHORT[k], counts[k]) for k in CHECK_KINDS if counts.get(k))


class FigureTextDialog(tk.Toplevel):
    """Turn an illustration into text: the area of the scan, the role, the text (one line per line of the original;
    prefilled by a one-off OCR).  ``result``: (role, text) or None."""

    def __init__(self, master, bid, crop, role, text):
        super().__init__(master)
        self.title('Illustration %s as text' % bid)
        self.transient(master)
        self.result = None
        f = ttk.Frame(self, padding=10)
        f.pack(fill='both', expand=True)
        if crop is not None:
            k = min(1.0, 560 / max(1, crop.width), 260 / max(1, crop.height))
            if k < 1.0:
                crop = crop.resize((max(1, int(crop.width * k)), max(1, int(crop.height * k))), Image.LANCZOS)
            self._photo = SafePhoto(crop, master=self)
            ttk.Label(f, image=self._photo).pack(anchor='w', pady=(0, 8))
        rf = ttk.Frame(f)
        rf.pack(fill='x')
        ttk.Label(rf, text='Set as').pack(side='left', padx=(0, 6))
        self.role = tk.StringVar(value=role)
        ttk.Combobox(rf, textvariable=self.role, values=FE_ROLES, state='readonly', width=10).pack(side='left')
        ttk.Label(f, text='German text, one line per line of the original (read by OCR: correct it):',
                  foreground=MUTED).pack(anchor='w', pady=(8, 2))
        self.text = tk.Text(f, wrap='none', height=8, width=64, bg=TEXT_BG, fg=TEXT_FG, insertbackground=TEXT_FG,
                            relief='flat', padx=6, pady=4, undo=True)
        self.text.pack(fill='both', expand=True)
        self.text.insert('1.0', text)
        bf = ttk.Frame(f)
        bf.pack(anchor='e', pady=(8, 0))
        ttk.Button(bf, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(bf, text='OK', command=self._ok).pack(side='right', padx=6)
        self.bind('<Escape>', lambda _e: self.destroy())
        self.text.focus_set()
        self.grab_set()
        self.wait_window(self)

    def _ok(self):
        t = self.text.get('1.0', 'end').strip()
        if not t:
            messagebox.showerror('Illustration', 'The text is empty: Cancel keeps the illustration.', parent=self)
            return
        self.result = (self.role.get(), t)
        self.destroy()


FONT_DEFAULT = '(default)'           # in the font lists: an empty setting


class RenderWindow(tk.Toplevel):
    def __init__(self, app, project, page=None):
        super().__init__(app)
        self.app, self.project = app, project
        self.title('Render: %s' % project.name)
        self.minsize(900, 560)
        self.session = RenderSession(project)
        self.pi = 0
        self._want_page = page or True         # page number to open at (selected in the main window); True: where it was left
        self._sashes_set = False
        self._opened_with, self._last = page, view_state.load(project)      # how the window was left, in this project
        last = self._last
        self.geometry(view_state.on_screen(last.get('window'), self.winfo_screenwidth(), self.winfo_screenheight()) or '1500x940')
        self.view = tk.StringVar(value=last.get('view') if last.get('view') in dict(VIEWS) else 'both')
        self.show_blocks = tk.BooleanVar(value=last.get('blocks') is True)
        self.show_checks = tk.BooleanVar(value=last.get('checks') is not False)
        zoom = view_state.number(last.get('zoom'))
        self.zoom = None if zoom is None else max(ZOOM_MIN, min(ZOOM_MAX, zoom))      # None: fit the window; else display px per working px
        self._scroll = last.get('scroll') if zoom is not None else None
        self._scale = 1.0
        self._img = self._photo = None
        self._panels = []                      # [(kind, x offset in the image, (dx, dy) content shift in working px)]
        self._origin = (0, 0)
        self.sel = None                        # selected block id
        self._translating = False              # a unit is being sent to the model
        self.text_window = None                # the text of the selected block (gui_textblock.py)
        self.text_geometry = view_state.on_screen(last.get('text_window'), self.winfo_screenwidth(), self.winfo_screenheight())
        self._flow_job, self._flow_pages = None, set()
        self._gen = 0                          # bumps with every layout / draw request: stale results are ignored
        self._busy = False
        self._redraw_job = None
        self._press = None
        self._build()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.after(80, self._initial_sashes)
        self.bind('<Prior>', lambda _e: self.go(-1))
        self.bind('<Next>', lambda _e: self.go(1))
        self.reload()

    # ------------------------------------------------------------------ construction
    def _build(self):
        top = ttk.Frame(self, padding=(10, 8, 10, 4))
        top.pack(fill='x')
        self.prev_btn = ttk.Button(top, text='◀ Prev', width=7, command=lambda: self.go(-1))
        self.prev_btn.pack(side='left')
        self.next_btn = ttk.Button(top, text='Next ▶', width=7, command=lambda: self.go(1))
        self.next_btn.pack(side='left', padx=(4, 10))
        self.head = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(side='left')
        self.render_btn = ttk.Button(top, text='Render book…', command=self.render_book)
        self.render_btn.pack(side='right')
        ttk.Button(top, text='Output folder', command=self.show_output).pack(side='right', padx=6)
        ttk.Button(top, text='Reload', command=self.reload).pack(side='right')

        bar = ttk.Frame(self, padding=(10, 0, 10, 4))
        bar.pack(fill='x')
        for key, label in VIEWS:
            ttk.Radiobutton(bar, text=label, value=key, variable=self.view, command=self.redraw).pack(side='left', padx=(0, 8))
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=8)
        ttk.Button(bar, text='−', width=3, command=lambda: self.zoom_by(1 / ZOOM_STEP)).pack(side='left')
        ttk.Button(bar, text='+', width=3, command=lambda: self.zoom_by(ZOOM_STEP)).pack(side='left', padx=4)
        ttk.Button(bar, text='Fit', width=4, command=lambda: self.set_zoom(None)).pack(side='left')
        ttk.Button(bar, text='100%', width=5, command=lambda: self.set_zoom(1.0)).pack(side='left', padx=4)
        self.zoom_lbl = ttk.Label(bar, text='', foreground=MUTED, width=10)
        self.zoom_lbl.pack(side='left', padx=6)
        ttk.Checkbutton(bar, text='blocks', variable=self.show_blocks, command=self._overlay).pack(side='left', padx=(8, 0))
        ttk.Checkbutton(bar, text='checks', variable=self.show_checks, command=self._overlay).pack(side='left', padx=(8, 0))
        self.hint_lbl = ttk.Label(bar, text='', foreground=MUTED)
        self.hint_lbl.pack(side='right')

        pan = ttk.PanedWindow(self, orient='horizontal')
        pan.pack(fill='both', expand=True, padx=10, pady=(0, 4))
        self.pan = pan
        lf = ttk.Frame(pan)
        pan.add(lf, weight=0)
        self.tree = ttk.Treeview(lf, columns=[c[0] for c in PAGE_COLUMNS], show='headings', selectmode='browse', height=20)
        for cid, label, width, anchor in PAGE_COLUMNS:
            self.tree.heading(cid, text=label)
            self.tree.column(cid, width=width, anchor=anchor, stretch=(cid == 'checks'))
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        lf.rowconfigure(0, weight=1)
        lf.columnconfigure(0, weight=1)
        self.tree.tag_configure('warn', foreground=STATUS_COLORS['warn'])
        self.tree.tag_configure('fail', foreground=STATUS_COLORS['fail'])
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self._tree_select())

        mid = ttk.Frame(pan)
        pan.add(mid, weight=1)
        self.canvas = tk.Canvas(mid, bg=CANVAS_BG, highlightthickness=0)
        cy = ttk.Scrollbar(mid, orient='vertical', command=self.canvas.yview)
        cx = ttk.Scrollbar(mid, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=cy.set, xscrollcommand=cx.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        cy.grid(row=0, column=1, sticky='ns')
        cx.grid(row=1, column=0, sticky='ew')
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        c = self.canvas
        c.bind('<Configure>', lambda _e: self._schedule_redraw() if self.zoom is None else self._place())
        c.bind('<ButtonPress-1>', self._press_event)
        c.bind('<B1-Motion>', self._motion_event)
        c.bind('<ButtonRelease-1>', self._release_event)
        bind_wheel(c, self._wheel)
        debug_events(c, 'render canvas')
        c.bind('<Enter>', lambda _e: c.focus_set())
        for key, fn in (('plus', lambda: self.zoom_by(ZOOM_STEP)), ('equal', lambda: self.zoom_by(ZOOM_STEP)),
                        ('minus', lambda: self.zoom_by(1 / ZOOM_STEP)), ('0', lambda: self.set_zoom(None)),
                        ('1', lambda: self.set_zoom(1.0))):
            c.bind('<Key-%s>' % key, lambda _e, fn=fn: fn())     # '<1>' alone would be a mouse click

        rf = ttk.Frame(pan, width=380)
        pan.add(rf, weight=0)
        self.nb = ttk.Notebook(rf)
        self.nb.pack(fill='both', expand=True)
        self._build_book_tab()
        self._build_page_tab()
        self._build_block_tab()
        self.move_tab = MoveTab(self)
        self.nb.add(self.move_tab, text='Move')
        tab = self._last.get('tab')
        if tab in self._tabs():
            self.nb.select(self._tabs().index(tab))
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: self._tab_changed())
        self._tab_changed()

        sb = ttk.Frame(self, padding=(10, 2, 10, 6))
        sb.pack(fill='x')
        self.status_lbl = ttk.Label(sb, text='', foreground=MUTED)
        self.status_lbl.pack(side='left')

    def _tabs(self):
        return [self.nb.tab(t, 'text') for t in self.nb.tabs()]

    def _view_now(self):
        """What is remembered of the window for this project (``view_state.py``)."""
        out = dict(self._last, view=self.view.get(), zoom=self.zoom, blocks=self.show_blocks.get(), checks=self.show_checks.get(),
                   tab=self._tabs()[self.nb.index('current')], opened_with=self._opened_with, text_window=self.text_geometry)
        if self.session.doc is not None and self._want_page is None:
            out['page'], out['page_no'] = render_overrides.page_key(self.session.doc['pages'][self.pi]), self.session.doc['pages'][self.pi]['page']
        if self.winfo_viewable():                                 # the sizes of a hidden window say nothing
            out['window'] = self.geometry()
            if self._sashes_set:
                out['left'], out['right'] = self.pan.sashpos(0), self.pan.winfo_width() - self.pan.sashpos(1)
            if self._photo is not None:
                out['scroll'] = [round(self.canvas.xview()[0], 4), round(self.canvas.yview()[0], 4)]
        return out

    def _keep_view(self):
        try:
            now = self._view_now()
        except tk.TclError:                                       # half gone already
            return
        if now != self._last:
            self._last = now
            view_state.save(self.project, now)

    def _tab_changed(self):
        self.move_tab.shown()
        self.hint_lbl.configure(text=self.move_tab.HINT if self.move_tab.active() else
                                'click: select a block   drag: scroll   %s + wheel: zoom   PageUp/Down: pages' % MOD_LABEL)
        self._overlay()

    def _initial_sashes(self, tries=40):
        """The page list and the tabs at their initial widths; the page gets the rest."""
        try:
            w = self.pan.winfo_width()
            if w < self.winfo_width() - 40 or w < 200:            # not laid out yet
                if tries:
                    self.after(80, self._initial_sashes, tries - 1)
                return
            left, right = (max(120, int(view_state.number(self._last.get(k)) or usual)) for k, usual in (('left', LEFT_W), ('right', RIGHT_W)))
            if w <= left + right + 200:
                left, right = LEFT_W, RIGHT_W
            if w > left + right + 200:
                self.pan.sashpos(0, left)
                self.pan.sashpos(1, w - right)
            self._sashes_set = True
        except tk.TclError:
            pass

    def _row(self, f, r, label, widget, hint='', span=1):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', padx=(0, 8), pady=2)
        widget.grid(row=r, column=1, columnspan=span, sticky='we', pady=2)
        if hint:
            f.columnconfigure(1, minsize=FIELD_MIN)         # in a narrow panel the hint is cut off, not the field
            ttk.Label(f, text=hint, foreground=MUTED, wraplength=HINT_WRAP, justify='left').grid(row=r, column=2, sticky='w', padx=(6, 0))

    def _pair(self, f, r, label, make, label2, make2, hint=''):
        """Two short fields in one row; ``make(parent)`` builds each."""
        box = ttk.Frame(f)
        make(box).pack(side='left')
        ttk.Label(box, text=label2).pack(side='left', padx=(12, 6))
        make2(box).pack(side='left')
        if hint:
            ttk.Label(box, text=hint, foreground=MUTED).pack(side='left', padx=(6, 0))
        self._row(f, r, label, box, span=2)

    def _build_book_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text='Book')
        r = self.project.render_settings
        self.bv = {k: tk.StringVar(value=str(r.get(k, ''))) for k in
                   ('font_set', *FONT_KEYS, 'tracking', 'size_scale', 'word_space', 'paragraph_indent',
                    'heading_sizes', 'background', 'ink', 'resolution', 'output_dpi', 'page_position', 'added_pages')}
        self.bv_fit = tk.BooleanVar(value=bool(r.get('page_fit', True)))
        f.columnconfigure(1, weight=1)
        row = 0
        self._row(f, row, 'Font set', ttk.Combobox(f, textvariable=self.bv['font_set'], values=FONT_SETS,
                                                       state='readonly', width=8), 'auto: as the original'); row += 1
        self.font_boxes = {}
        for key, label in (('font', 'Default font'), ('bold_font', 'Bold'), ('italic_font', 'Italic')) + tuple(
                (k + '_font', name) for k, name in EXTRA_FONTS.items()):
            box = ttk.Frame(f)
            kinds = {'font': ('regular',), 'bold_font': ('bold',), 'italic_font': ('italic',)}.get(
                key, ('bold', 'regular', 'italic'))
            cb = ttk.Combobox(box, textvariable=self.bv[key], width=20, values=[FONT_DEFAULT] + [n for k in kinds for n in LIBRARY[k]])
            cb.pack(side='left', fill='x', expand=True)
            cb.bind('<<ComboboxSelected>>', lambda _e, k=key: self._pick_font(k))
            self.font_boxes[key] = cb
            ttk.Button(box, text='…', width=3, command=lambda k=key: self._browse_font(k)).pack(side='left', padx=(4, 0))
            self._row(f, row, label, box, span=2)
            row += 1
        try:
            names = tuple(font_spec(default_fonts(k)['regular'])[0].rsplit('/', 1)[-1] for k in FONT_SETS[1:])
        except ValueError as e:
            names = ('unreadable: %s' % e, '?')
        ttk.Label(f, text='Default font blank = by the font set (antiqua: %s, fraktur: %s, from %s); bold / italic blank = the same family; '
                               'alt fonts blank = %s' % (names + (default_fonts_file().name, ', '.join(DEFAULT_EXTRA.values()))), foreground=MUTED, wraplength=330, justify='left'
                  ).grid(row=row, column=0, columnspan=3, sticky='w', pady=(0, 6))
        row += 1
        entry = lambda key, width: lambda p: ttk.Entry(p, textvariable=self.bv[key], width=width)
        choice = lambda key, values, width: lambda p: ttk.Combobox(p, textvariable=self.bv[key], values=values, state='readonly', width=width)
        self._pair(f, row, 'Letter-spacing', entry('tracking', 6), 'Paragraph indent', entry('paragraph_indent', 6), 'em'); row += 1
        self._pair(f, row, 'Size ×', entry('size_scale', 6), 'Word space ×', entry('word_space', 6)); row += 1
        self._row(f, row, 'H1 … H8 ×', ttk.Entry(f, textvariable=self.bv['heading_sizes'], width=30), span=2); row += 1
        ttk.Checkbutton(f, text='fit size and letter-spacing per page', variable=self.bv_fit).grid(
            row=row, column=0, columnspan=3, sticky='w', pady=2); row += 1
        self._pair(f, row, 'Background', choice('background', BACKGROUNDS, 6), 'Ink', entry('ink', 10), 'auto or R,G,B'); row += 1
        self._pair(f, row, 'Final resolution', choice('resolution', RESOLUTIONS, 6), 'Output DPI', entry('output_dpi', 6)); row += 1
        self._row(f, row, 'Page position', ttk.Combobox(f, textvariable=self.bv['page_position'], values=PAGE_POSITIONS,
                                                        state='readonly', width=9), 'original: print; centered: PDF'); row += 1
        self._row(f, row, 'Added pages', ttk.Combobox(f, textvariable=self.bv['added_pages'], values=ADDED_PAGES,
                                                      state='readonly', width=9), 'for text with no place: a spread, one page, none'); row += 1
        bb = ttk.Frame(f)
        bb.grid(row=row, column=0, columnspan=3, sticky='w', pady=(10, 4)); row += 1
        self.book_apply = ttk.Button(bb, text='Apply', command=self.apply_book)
        self.book_apply.pack(side='left')
        ttk.Button(bb, text='Revert', command=self._fill_book).pack(side='left', padx=6)
        self.book_info = ttk.Label(f, text='', foreground=MUTED, wraplength=330, justify='left')
        self.book_info.grid(row=row, column=0, columnspan=3, sticky='w', pady=(6, 0))
        row += 1
        er = ttk.Frame(f)
        er.grid(row=row, column=0, columnspan=3, sticky='w', pady=(10, 0))
        self.edits_lbl = ttk.Label(er, text='', foreground=MUTED, wraplength=250, justify='left')
        self.edits_lbl.pack(side='left')
        self.orphans_btn = ttk.Button(er, text='Show\u2026', command=self.show_orphans, state='disabled')
        self.orphans_btn.pack(side='left', padx=6)

    def _build_page_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text='Page')
        f.columnconfigure(1, weight=1)
        self.page_info = ttk.Label(f, text='', wraplength=330, justify='left')
        self.page_info.grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        self.pv_size = tk.StringVar()
        self.pv_track = tk.StringVar()
        self._row(f, 1, 'Size factor', ttk.Entry(f, textvariable=self.pv_size, width=10), 'blank = automatic')
        self._row(f, 2, 'Letter-spacing ±', ttk.Entry(f, textvariable=self.pv_track, width=10), 'em; blank = automatic')
        pb = ttk.Frame(f)
        pb.grid(row=3, column=0, columnspan=3, sticky='w', pady=(8, 10))
        ttk.Button(pb, text='Apply', command=self.apply_page).pack(side='left')
        ttk.Button(pb, text='Automatic', command=self.clear_page).pack(side='left', padx=6)
        self.pv_end = tk.BooleanVar()
        ttk.Checkbutton(f, text='Text ends on this page (the next text page starts a new chapter)',
                        variable=self.pv_end, command=self.toggle_section_end).grid(row=4, column=0, columnspan=3,
                                                                                     sticky='w', pady=(0, 10))
        ttk.Label(f, text='Checks on this page', font=('TkDefaultFont', 11, 'bold')).grid(row=5, column=0, columnspan=3, sticky='w')
        box = ttk.Frame(f)
        box.grid(row=6, column=0, columnspan=3, sticky='nsew', pady=(4, 0))
        f.rowconfigure(6, weight=1)
        self.checks = ttk.Treeview(box, columns=('kind', 'detail'), show='headings', selectmode='browse', height=10)
        self.checks.heading('kind', text='Kind')
        self.checks.heading('detail', text='Detail')
        self.checks.column('kind', width=74, stretch=False)
        self.checks.column('detail', width=260)
        ys = ttk.Scrollbar(box, orient='vertical', command=self.checks.yview)
        self.checks.configure(yscrollcommand=ys.set)
        self.checks.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        for k, col in CHECK_COLORS.items():
            self.checks.tag_configure(k, foreground=col)
        self.checks.bind('<<TreeviewSelect>>', lambda _e: self._check_select())

    def _build_block_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text='Block')
        f.columnconfigure(1, weight=1)
        self.block_info = ttk.Label(f, text='Click a text block or an illustration on the page.', wraplength=330, justify='left')
        self.block_info.grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        self.kv = {k: tk.StringVar() for k in ('size_scale', 'tracking_em', 'word_space', 'anchor', 'max_width', 'max_height', 'first_line')}
        self.kv_keep = tk.BooleanVar(value=False)
        self.block_entries = []
        for r, (key, label, hint) in enumerate((('size_scale', 'Font size ×', '0.5 … 1.5'),
                                                ('tracking_em', 'Letter-spacing', 'em, fixed'),
                                                ('word_space', 'Word space ×', '0.5 … 3'),
                                                ('max_width', 'Block width ×', '0.2 … 3'),
                                                ('max_height', 'Block height ×', '2 = twice the lines')), 1):
            e = ttk.Entry(f, textvariable=self.kv[key], width=10)
            self.block_entries.append(e)
            self._row(f, r, label, e, hint)
        cb = ttk.Combobox(f, textvariable=self.kv['anchor'], values=ANCHORS, state='readonly', width=8)
        self.block_entries.append(cb)
        self._row(f, 6, 'Alignment', cb, 'blank = as detected')
        self.first_line = ttk.Combobox(f, textvariable=self.kv['first_line'], values=FIRST_LINES, state='disabled', width=8)
        self._row(f, 7, 'First line', self.first_line, 'body text; blank = as printed')
        self.keep_btn = ttk.Checkbutton(f, text='keep the original (do not set the translation)', variable=self.kv_keep)
        self.keep_btn.grid(row=8, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.block_note = ttk.Label(f, text='', foreground=NOTE_FG, wraplength=330, justify='left')
        self.block_note.grid(row=9, column=0, columnspan=3, sticky='w', pady=(4, 0))
        ttk.Label(f, text='Illustration', font=('TkDefaultFont', 11, 'bold')).grid(row=10, column=0, columnspan=3,
                                                                                  sticky='w', pady=(8, 0))
        fb = ttk.Frame(f)
        fb.grid(row=11, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.fig_remove = ttk.Button(fb, text='Remove', width=14, command=self.toggle_figure)
        self.fig_remove.pack(side='left')
        self.fig_text = ttk.Button(fb, text='Turn into text\u2026', width=14, command=self.figure_to_text)
        self.fig_text.pack(side='left', padx=6)
        kb = ttk.Frame(f)
        kb.grid(row=12, column=0, columnspan=3, sticky='w', pady=(8, 8))
        self.block_apply = ttk.Button(kb, text='Apply', width=14, command=self.apply_block)
        self.block_apply.pack(side='left')
        self.block_clear = ttk.Button(kb, text='Clear', width=14, command=self.clear_block)
        self.block_clear.pack(side='left', padx=6)
        ttk.Label(f, text='Text', font=('TkDefaultFont', 11, 'bold')).grid(row=13, column=0, columnspan=3, sticky='w', pady=(8, 0))
        self.text_btn = ttk.Button(f, text='Format text block\u2026', width=20, command=self.open_text)
        self.text_btn.grid(row=14, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self._block_state()

    # ------------------------------------------------------------------ status, loading, layout
    def status(self, text, level='info'):
        self.status_lbl.configure(text=text, foreground=STATUS_COLORS.get(level, MUTED))
        if self._text_window():
            self.text_window.status(text, level)

    def reload(self):
        """Read the document, translation and adjustments again and lay out the book."""
        if not self._leave_text():
            return
        self.move_tab.reset()
        self._gen += 1
        gen = self._gen
        self.status('Loading and laying out the book…')
        self._busy = True

        def work():
            self.session.load()
            return self.session.relayout()

        def done(_res, err):
            if gen != self._gen or not self.winfo_exists():
                return
            self._busy = False
            if err is not None:
                self._error(err)
                return
            if self._want_page is not None:
                self.pi = self._first_page()
                self._want_page = None
            self.pi = min(self.pi, self.session.page_count() - 1)
            self._after_layout()
        run_async(self, work, done)

    def _first_page(self):
        """The page the window opens at: the last one, unless another page was selected in the main window since."""
        pages = self.session.doc['pages']
        if self._want_page not in (True, self._last.get('opened_with')):
            return next((i for i, p in enumerate(pages) if p['page'] == self._want_page), 0)
        for same in (lambda p: render_overrides.page_key(p) == self._last.get('page'), lambda p: p['page'] == self._last.get('page_no')):
            for i, p in enumerate(pages):
                if same(p):
                    return i
        return 0

    def _error(self, err):
        msg = str(err) if isinstance(err, (ProjectError, ValueError, OSError)) else '%s: %s' % (type(err).__name__, err)
        self.status(msg, 'fail')
        self.canvas.delete('all')
        w, h = max(self.canvas.winfo_width(), 200), max(self.canvas.winfo_height(), 200)
        self.canvas.create_text(w // 2, h // 2, text=msg, fill=STATUS_COLORS['fail'], width=w - 40, justify='center')

    def relayout(self, message='Laying out the book…'):
        self._gen += 1
        gen = self._gen
        self.status(message)
        self._busy = True

        def done(_res, err):
            if gen != self._gen or not self.winfo_exists():
                return
            self._busy = False
            if err is not None:
                self._error(err)
                return
            self._after_layout()
        run_async(self, self.session.relayout, done)

    def _after_layout(self):
        s = self.session
        s.place()                                    # moved while the book was being laid out
        rep = s.plan['report']
        n = len(rep.get('checks', []))
        t = s.timings
        msg = 'Laid out %d pages in %.1f s' % (s.page_count(), t.get('layout', 0) + t.get('ink', 0))
        if s.stale:
            msg += '; %d adjustment(s) not applied (the OCR text changed): %s' % (len(s.stale), '; '.join(s.stale[:3]))
        msg += '; %d check(s) in the book' % n
        if s.untranslated:
            msg = '%d text(s) read again since the translation show the original: run the translation. ' % len(s.untranslated) + msg
        if s.carried:
            msg += '; %d adjustment(s) followed their block (the page was read again)' % len(s.carried)
        self.status(msg, 'warn' if s.stale or s.untranslated else 'info')
        self._fill_tree()
        self._fill_book()
        self._fill_edits_row()
        self.show_page(self.pi)

    def moved(self):
        """Blocks of the page have another place (Move tab): its checks and its picture, without a new layout."""
        self._fill_tree()
        if self.tree.exists(str(self.pi)):
            self.tree.selection_set(str(self.pi))
            self.tree.see(str(self.pi))
        self._fill_page_tab()
        self._fill_block_tab()
        self._schedule_redraw(10)
        if self.session.text_waits(self.pi):
            self._flow_pages.add(self.pi)
            self._schedule_flow()

    def _schedule_flow(self):
        """A picture was moved: when the moving has stopped for a moment, the text goes round its new place."""
        if self._flow_job is not None:
            self.after_cancel(self._flow_job)
        self._flow_job = self.after(FLOW_WAIT, self._flow_again)

    def _flow_again(self):
        self._flow_job = None
        if self._busy or self.move_tab.moving():
            self._schedule_flow()
            return
        waits, self._flow_pages = self._flow_pages, set()
        if any(self.session.text_waits(pi) for pi in waits):
            self.relayout('The text makes way…')

    def _fill_tree(self):
        rows = self.session.page_rows()
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            body = self.session.plan['pages'][r['index']].get('body')
            c = r['checks']
            tag = 'fail' if c.get('collision') or c.get('overflow') else ('warn' if c.get('drift') or c.get('blank') else '')
            fit = fit_text(body) + (' *' if r['adjusted'] else '')
            self.tree.insert('', 'end', iid=str(r['index']), values=(r['page'], r['side'], r['lines'], fit,
                                                                      checks_text(c)), tags=(tag,) if tag else ())

    def _fill_book(self):
        r = self.project.render_settings
        for k, v in self.bv.items():
            v.set(str(r.get(k, '')))
        self.bv_fit.set(bool(r.get('page_fit', True)))
        s = self.session
        if s.plan is None:
            return
        f = s.fonts()
        info = ['Fonts: %s' % ', '.join('%s %s' % (k, font_spec(v)[0].rsplit('/', 1)[-1]) for k, v in f.paths.items())]
        if s.ink_info:
            ii = s.ink_info
            info.append('Ink %s: shade %.2f of the scan’s ink %s, darkness %.3f (scan %.3f)%s' % (
                ','.join(map(str, s.plan['ink'])), ii.get('k', 0), ','.join(map(str, ii.get('hue', []))),
                ii.get('darkness_set', 0), ii.get('darkness_scan', 0), ('; ' + ii['note']) if ii.get('note') else ''))
        else:
            info.append('Ink %s (fixed)' % ','.join(map(str, s.plan['ink'])))
        bodies = [p['body'] for p in s.plan['pages'] if p.get('body')]
        if bodies:
            base = bodies[0]['size_px'] / bodies[0]['size_factor']
            info.append('Body: base size %.1f px; per-page fit used on %d of %d pages' % (
                base, sum(1 for b in bodies if b['size_factor'] != 1.0 or b['track_delta_em']), len(bodies)))
        self.book_info.configure(text='\n'.join(info))

    def _pick_font(self, key):
        """A font chosen from the list shows at once."""
        if self.bv[key].get() == FONT_DEFAULT:
            self.bv[key].set('')
        self.apply_book()

    def _browse_font(self, key):
        fn = filedialog.askopenfilename(parent=self, title='Font file', filetypes=[('Fonts', '*.ttf *.otf'), ('All files', '*')])
        if fn:                                      # a font picked from the disk shows at once; a typed one waits for Apply
            self.bv[key].set(fn)
            self.apply_book()

    # ------------------------------------------------------------------ pages
    def go(self, delta):
        if self.session.doc is None:
            return
        n = self.pi + delta
        if 0 <= n < self.session.page_count():
            self.show_page(n)

    def _tree_select(self):
        sel = self.tree.selection()
        if sel and int(sel[0]) != self.pi:
            self.show_page(int(sel[0]), from_tree=True)

    def show_page(self, pi, from_tree=False):
        s = self.session
        if pi != self.pi:
            if not self._leave_text():
                if self.tree.exists(str(self.pi)):
                    self.tree.selection_set(str(self.pi))
                return
            self.move_tab.page_left()
            self.sel = None
            self.pi = pi
        if not from_tree and self.tree.exists(str(pi)):
            self.tree.selection_set(str(pi))
            self.tree.see(str(pi))
        if s.plan is None:                                   # being laid out: shown when that is done
            return
        self.prev_btn.configure(state='normal' if pi > 0 else 'disabled')
        self.next_btn.configure(state='normal' if pi < s.page_count() - 1 else 'disabled')
        page = s.doc['pages'][pi]
        self.head.configure(text='Page %s   (%d of %d)%s' % (s.page_label(pi), pi + 1, s.page_count(),
                                                          '   source %s' % page['source_tiff'] if page.get('source_tiff') else ''))
        self._fill_page_tab()
        self._fill_block_tab()
        self.move_tab.refresh()
        self.redraw()

    def _fill_page_tab(self):
        s = self.session
        body = s.plan['pages'][self.pi].get('body')
        adj = s.page_adjustment(self.pi)
        if body:
            txt = ('Body text: %d of %d lines, %d empty at the foot%s.\nSize %.1f px (factor %.3g), letter-spacing %.3f em '
                   '(%+.2f).%s' % (body['used'], body['slots'], body['blank'],
                                   ', %d paragraph(s) pushed to a later page' % body['delayed'] if body['delayed'] else '',
                                   body['size_px'], body['size_factor'], body['tracking_em'], body['track_delta_em'],
                                   '\nAdjusted by hand.' if ('size_factor' in adj or 'track_delta_em' in adj)
                                   else '\nChosen automatically.'))
        else:
            txt = 'No body text on this page (plates, captions only).'
        more = sum(len(a['lines']) for a in added.shown_with(s.plan, self.pi))
        if more:
            txt += '\n%d line(s) have no place here: they stand on an added page with the same number, shown beside this one.' % more
        self.page_info.configure(text=txt)
        self.pv_size.set('' if 'size_factor' not in adj else str(adj['size_factor']))
        self.pv_track.set('' if 'track_delta_em' not in adj else str(adj['track_delta_em']))
        self.pv_end.set(bool(adj.get('section_end')))
        self.checks.delete(*self.checks.get_children())
        for i, c in enumerate(s.checks_for(self.pi)):
            self.checks.insert('', 'end', iid=str(i), values=(c['kind'], c['detail']), tags=(c['kind'],))

    def _selected_check(self):
        sel = self.checks.selection()
        checks = self.session.checks_for(self.pi) if self.session.plan else []
        return checks[int(sel[0])] if sel and int(sel[0]) < len(checks) else None

    def _check_select(self):
        c = self._selected_check()
        if c is None:
            return
        if c.get('block'):
            if c['block'] != self.sel and not self._leave_text():
                return
            self.sel = c['block']
            self._fill_block_tab()
        self._overlay()

    # ------------------------------------------------------------------ drawing
    def _work_size(self):
        p = self.session.doc['pages'][self.pi]
        if p.get('width') and p.get('height'):
            return p['width'], p['height']
        with Image.open('%s/%s' % (self.session.doc['_dir'], p['image'])) as im:
            return im.size

    def _fit_scale(self):
        w, h = self._work_size()
        n = 2 if self.view.get() == 'both' else 1
        if self.view.get() != 'original':
            n += len(added.shown_with(self.session.plan, self.pi))
        cw, ch = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        return max(ZOOM_MIN, min((cw - 8 - GAP * (n - 1)) / (w * n), (ch - 8) / h))

    def _schedule_redraw(self, delay=120):
        if self._redraw_job is not None:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(delay, self.redraw)

    def redraw(self):
        """Draw the current page at the current zoom (in a worker thread) and show it."""
        self._redraw_job = None
        s = self.session
        if s.plan is None or self._busy:                     # a layout on its way draws the page itself; a draw request now
            return                                           # would make its result look stale
        scale = self._fit_scale() if self.zoom is None else self.zoom
        view = self.view.get()
        pi = self.pi
        self._gen += 1
        gen = self._gen

        def work():
            rebuilt, orig = s.draw(pi, scale)
            sh = s.shift(pi)
            more = s.draw_added(pi, scale) if view != 'original' else []
            if more:                                         # text without a place on the page: the added page beside it
                wide = Image.new('RGB', (rebuilt.width + sum(GAP + m.width for m in more), max(m.height for m in [rebuilt] + more)),
                                 ImageColor.getrgb(CANVAS_BG))
                x = 0
                for m in [rebuilt] + more:
                    wide.paste(m, (x, 0))
                    x += m.width + GAP
                rebuilt = wide
            if view == 'rebuilt':
                return rebuilt, [('rebuilt', 0, sh)]
            if view == 'original':
                return orig, [('original', 0, (0.0, 0.0))]
            img = Image.new('RGB', (orig.width + GAP + rebuilt.width, max(orig.height, rebuilt.height)),
                            ImageColor.getrgb(CANVAS_BG))
            img.paste(orig, (0, 0))
            img.paste(rebuilt, (orig.width + GAP, 0))
            return img, [('original', 0, (0.0, 0.0)), ('rebuilt', orig.width + GAP, sh)]

        def done(res, err):
            if gen != self._gen or not self.winfo_exists():
                return
            if err is not None:
                self._error(err)
                return
            self._img, self._panels = res
            self._scale = scale
            release_pending_images()
            self._photo = SafePhoto(self._img, master=self.canvas)
            self.zoom_lbl.configure(text='%d%%%s' % (round(scale * 100), ' (fit)' if self.zoom is None else ''))
            self._place()
            self._keep_view()
        run_async(self, work, done)

    def _place(self):
        c = self.canvas
        if self._photo is None:
            return
        iw, ih = self._photo.width(), self._photo.height()
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        self._origin = (max(0, (w - iw) // 2), max(0, (h - ih) // 2))
        c.delete('all')
        c.create_image(self._origin[0], self._origin[1], image=self._photo, anchor='nw', tags=('page',))
        c.configure(scrollregion=(0, 0, max(w, iw), max(h, ih)))
        if self._scroll and self.winfo_viewable():                # the first picture: scrolled as the last one was
            at, self._scroll = self._scroll, None
            if isinstance(at, list) and len(at) == 2 and all(view_state.number(v) is not None for v in at):
                c.xview_moveto(at[0])
                c.yview_moveto(at[1])
        self._overlay()

    def _overlay(self):
        """Outlines over the page: all text blocks (optional), blocks with checks, adjusted blocks, the selection."""
        c = self.canvas
        c.delete('overlay')
        s = self.session
        if self._photo is None or s.plan is None:
            return
        page = s.doc['pages'][self.pi]
        boxes = {b['block_id']: b['bbox'] for b in page['blocks']}
        bad = {}
        if self.show_checks.get():
            for ch in s.checks_for(self.pi):          # loose / tight lines are listed (Page tab), not outlined
                if ch.get('block') and ch['kind'] in ('collision', 'overflow'):
                    bad.setdefault(ch['block'], ch['kind'])
            if ch_sel := self._selected_check():
                if ch_sel.get('block'):
                    bad[ch_sel['block']] = ch_sel['kind']
        adjusted = {b for b in boxes if s.block_adjustment(b)}
        moving = self.move_tab.active()
        sel = None if moving else self.sel
        frames = s.frames(self.pi, sel) if sel in boxes else []
        for kind, off, (sx, sy) in self._panels:
            ox, oy = self._origin[0] + off, self._origin[1]
            if kind == 'rebuilt' and sel in boxes:
                # the selection on the rebuilt page: one frame, the area of its text (body text flows, it can land
                # lines away from its place in the original, which is marked on the scan)
                for box in frames:
                    x1, y1, x2, y2 = [(v + d) * self._scale for v, d in zip(box, (sx, sy, sx, sy))]
                    c.create_rectangle(ox + x1 - 3, oy + y1 - 2, ox + x2 + 3, oy + y2 + 2, outline=SELECT_OUTLINE,
                                       width=2, tags=('overlay',))
            for bid, box in boxes.items():
                blk = s.block(self.pi, bid)
                col, width = None, 1
                if bid == sel and kind == 'rebuilt':
                    continue                          # drawn above
                if bid == sel:
                    col, width = SELECT_OUTLINE, 2
                elif bid in bad:
                    col, width = CHECK_COLORS[bad[bid]], 2
                elif bid in adjusted:
                    col = ADJUSTED_OUTLINE
                elif self.show_blocks.get() and blk['kind'] == 'text':
                    col = BLOCK_OUTLINE
                if col is None:
                    continue
                mx, my = s.moved(self.pi, bid) if kind == 'rebuilt' else (0, 0)
                x1, y1, x2, y2 = [(v + d) * self._scale for v, d in zip(box, (sx + mx, sy + my, sx + mx, sy + my))]
                c.create_rectangle(ox + x1 - 2, oy + y1 - 2, ox + x2 + 2, oy + y2 + 2, outline=col, width=width,
                                   tags=('overlay',))
        if moving:
            self.move_tab.overlay()

    # ------------------------------------------------------------------ zoom and mouse
    def set_zoom(self, value):
        self.zoom = None if value is None else max(ZOOM_MIN, min(ZOOM_MAX, value))
        self._schedule_redraw(30)

    def zoom_by(self, factor):
        self.set_zoom(self._scale * factor)

    def _wheel(self, e, direction=None):
        if direction is None:
            direction = 1 if e.delta > 0 else -1
        if e.state & (0x4 | 0x8 if MOD == 'Command' else 0x4):
            self.zoom_by(ZOOM_STEP if direction > 0 else 1 / ZOOM_STEP)
        else:
            self.canvas.yview_scroll(-direction * 3, 'units')

    def _press_event(self, e):
        self.canvas.focus_set()
        if self.move_tab.active():
            self.move_tab.press(e)
            return
        self._press = (e.x, e.y)
        self.canvas.scan_mark(e.x, e.y)

    def _motion_event(self, e):
        if self.move_tab.active():
            self.move_tab.motion(e)
        elif self._press is not None:
            self.canvas.scan_dragto(e.x, e.y, gain=1)

    def _release_event(self, e):
        if self.move_tab.active():
            self.move_tab.release(e)
            return
        if self._press is None:
            return
        moved = max(abs(e.x - self._press[0]), abs(e.y - self._press[1]))
        self._press = None
        if moved > 8:                                  # a drag (panning), not a click
            return
        try:
            pt = self.to_work(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
            if pt is None:
                self.status('Click on the page image to select a block.')
                return
            bid = self.session.block_at(self.pi, *pt, rebuilt=self.panel_at(self.canvas.canvasx(e.x)) == 'rebuilt')
            if bid is None:
                self.status('No block at %d, %d (page pixels).' % pt)
            self.select_block(bid)
        except Exception as err:                        # shown, not only printed to the terminal
            self.status('Selecting the block failed: %s: %s' % (type(err).__name__, err), 'fail')
            raise

    def panel_at(self, x):
        """'original' or 'rebuilt': the page image at the canvas x."""
        return next((kind for kind, off, _ in reversed(self._panels) if x - self._origin[0] >= off), 'original')

    def to_work(self, x, y):
        """Canvas point -> working-pixel point of the page (None outside the page images)."""
        if self._img is None:
            return None
        x -= self._origin[0]
        y -= self._origin[1]
        for kind, off, (sx, sy) in reversed(self._panels):
            if x >= off:
                wx, wy = (x - off) / self._scale - sx, y / self._scale - sy
                w, h = self._work_size()
                return (wx, wy) if 0 <= wx <= w and 0 <= wy <= h else None
        return None

    # ------------------------------------------------------------------ blocks
    def select_block(self, bid):
        if bid != self.sel and not self._leave_text():
            return
        self.sel = bid
        self._fill_block_tab()
        if self.session.plan is not None:
            self._overlay()
        if bid:
            self.nb.select(2)

    def _block_state(self, info=None):
        ok = info is not None and bool(info['unit'])
        for e in self.block_entries:
            e.configure(state=('readonly' if isinstance(e, ttk.Combobox) else 'normal') if ok else 'disabled')
        self.first_line.configure(state='readonly' if ok and (info['body'] or info['framed']) else 'disabled')
        self.keep_btn.configure(state='normal' if ok else 'disabled')
        self.block_apply.configure(state='normal' if ok else 'disabled')
        self.block_clear.configure(state='normal' if ok and set(info['adjustment']) - {'dx', 'dy'} else 'disabled')
        self.text_btn.configure(state='normal' if ok else 'disabled')
        fig = info.get('figure') if info else None
        self.fig_remove.configure(state='normal' if fig else 'disabled',
                                  text='Restore' if fig in ('removed', 'text') else 'Remove')
        self.fig_text.configure(state='normal' if fig else 'disabled',
                                text='Edit text\u2026' if fig == 'text' else 'Turn into text\u2026')

    def _fill_block_tab(self):
        info = self.session.block_info(self.pi, self.sel) if self.sel else None
        for v in self.kv.values():
            v.set('')
        self.kv_keep.set(False)
        self.block_note.configure(text='')
        if info is None:
            self.block_info.configure(text='Click a text block or an illustration on the page.')
            self._block_state(None)
            self._text_refresh()
            return
        rep = info['report'] or {}
        lines = ['%s   (%s)' % (info['block'], info['role']), 'Unit %s: %s' % (info['unit'] or '–', info['state'])]
        if rep:
            lines.append('Size %.1f px, letter-spacing %.3f em; %d line(s) of %d%s' % (
                rep.get('size_px', 0), rep.get('tracking_em', 0), rep.get('lines', 0),
                rep.get('capacity', rep.get('lines_original', 0)), ' in the original' if info['body'] else ' in the frame'))
            if info['body'] and rep.get('starts_on_page') != rep.get('original_page'):
                lines.append('Starts on page %s (page %s in the original)' % (rep['starts_on_page'], rep['original_page']))
            if info['body']:
                lines.append(self.session.landed_note(self.pi, info['block']))
        self.block_info.configure(text='\n'.join(lines))
        adj = info['adjustment']
        for k in self.kv:
            if k in adj:
                self.kv[k].set(str(adj[k]))
        self.kv_keep.set(bool(adj.get('keep_original')))
        if info.get('figure') in ('figure', 'removed'):
            self.block_note.configure(text='An illustration. Text taken for a drawing: Remove it (the text around it gets '
                                           'its full width; type the missing words in OCR correction) or Turn it into '
                                           'text (a heading, paragraph or caption of its own, then translate the page).')
        elif info.get('figure') == 'text':
            self.block_note.configure(text='Turned into text by hand (Edit text… to change it, Restore for the '
                                           'illustration). Translate this page for a new text.')
        elif info['body']:
            self.block_note.configure(text='Body text flows through the page. A size, spacing, width, height or '
                                           'alignment typed here gives this paragraph a frame of its own.')
        elif stop := self.session.stopped(self.pi, self.sel):
            self.block_note.configure(text=stop)
        elif info['framed']:
            self.block_note.configure(text='In a frame of its own, the text around it makes way. Clear puts it back into the flow.')
        elif not info['unit']:
            self.block_note.configure(text='Not translated (no unit): its pixels are kept or dropped as scan noise.')
        self._block_state(info)
        self._text_refresh()

    # ------------------------------------------------------------------ text corrections
    def text_info(self):
        """``block_info`` of the selected block when it is a text with a unit, else None."""
        info = self.session.block_info(self.pi, self.sel) if self.sel and self.session.doc else None
        return info if info and info['unit'] else None

    def _text_window(self):
        w = self.text_window
        return w if w is not None and w.winfo_exists() else None

    def _text_refresh(self):
        if self._text_window():
            self.text_window.refresh()

    def _leave_text(self):
        """Before another block or page: an unsaved text in the text window is asked about.  -> False to stay."""
        w = self._text_window()
        return w is None or w.leave()

    def open_text(self):
        """The translation of the selected block with its formatting, in a window of its own."""
        if self.text_info() is None:
            return
        if self._text_window():
            self.text_window.deiconify()
            self.text_window.lift()
            self.text_window.text.focus_set()
        else:
            self.text_window = TextBlockWindow(self)

    def text_changed(self, message):
        self.relayout(message)
        self._fill_edits_row()

    def translate_unit(self, uid):
        """Send the unit to the model (the project's translation settings) and show its translation."""
        self._translating = True
        self._text_refresh()
        self.status('Translating %s with the model (%s)…' % (uid, self.project.translation.get('provider', '')))

        def done(_res, err):
            self._translating = False
            if not self.winfo_exists():
                return
            if err is not None:
                self._fill_block_tab()
                msg = str(err) if isinstance(err, (ProjectError, OSError)) else '%s: %s' % (type(err).__name__, err)
                self.status('Translation of %s failed' % uid, 'fail')
                messagebox.showerror('Translate', msg, parent=self._text_window() or self)
                return
            self.relayout('%s translated; laying out the book…' % uid)
            self._fill_block_tab()
            self._fill_edits_row()
        run_async(self, lambda: self.session.translate_unit(uid), done)

    def _fill_edits_row(self):
        s = self.session
        if s.trans is None:
            return
        n, o = len(s.edited), len(s.orphans)
        self.edits_lbl.configure(text='%d block(s) corrected by hand%s' % (
            n, '; %d correction(s) no longer match their German' % o if o else ''),
            foreground=NOTE_FG if o else MUTED)
        self.orphans_btn.configure(state='normal' if o else 'disabled')

    def show_orphans(self):
        """Corrections whose German text changed (OCR fixed, pipeline run again): their text, to copy or delete."""
        s = self.session
        if not s.orphans:
            return
        w = tk.Toplevel(self)
        w.title('Corrections that match no block')
        w.transient(self)
        t = tk.Text(w, wrap='word', width=80, height=20, bg=TEXT_BG, fg=TEXT_FG, relief='flat', padx=8, pady=6)
        t.pack(fill='both', expand=True, padx=10, pady=(10, 4))
        t.insert('1.0', 'The German text of these blocks changed after they were corrected, so the corrections are not '
                        'used.  Copy what you still need into the block (Block tab, Format text block…), then delete them.\n\n')
        for e in s.orphans:
            t.insert('end', '%s (saved %s, was unit %s):\n%s\n\n' % (e['fingerprint'], e.get('saved', '?'),
                                                                        e.get('unit', '?'), e.get('pl', '')))
        b = ttk.Frame(w)
        b.pack(fill='x', padx=10, pady=(0, 10))

        def delete_all():
            if not messagebox.askyesno('Delete', 'Delete these %d correction(s)?' % len(s.orphans), parent=w):
                return
            for e in list(s.orphans):
                s.remove_orphan(e['fingerprint'])
            self._fill_edits_row()
            w.destroy()
        ttk.Button(b, text='Close', command=w.destroy).pack(side='right')
        ttk.Button(b, text='Delete them', command=delete_all).pack(side='right', padx=6)

    # ------------------------------------------------------------------ apply
    def _saved(self, what):
        self.relayout('%s saved; laying out the book…' % what)

    def apply_block(self):
        if not self.sel:
            return
        info = self.session.block_info(self.pi, self.sel)
        try:
            adj = {'keep_original': True if self.kv_keep.get() else None}
            for k, what in (('size_scale', 'Font size'), ('tracking_em', 'Letter-spacing'), ('word_space', 'Word space'),
                            ('max_width', 'Block width'), ('max_height', 'Block height')):
                adj[k] = _num(self.kv[k].get(), what)
            adj['anchor'] = self.kv['anchor'].get() or None
            if info['body'] or info['framed']:
                adj['first_line'] = self.kv['first_line'].get() or None
            self.session.set_block(self.pi, self.sel, **adj)
        except (ValueError, OSError) as e:
            messagebox.showerror('Block adjustment', str(e), parent=self)
            return
        self._saved('Block %s' % self.sel)

    # ------------------------------------------------------------------ illustrations
    def _figure_done(self, what):
        self._saved(what)
        self._fill_block_tab()

    def toggle_figure(self):
        info = self.session.block_info(self.pi, self.sel) if self.sel else None
        if info and info.get('figure') in ('removed', 'text'):
            if self._leave_text():
                self.restore_figure()
        elif info and info.get('figure') == 'figure':
            self.remove_figure()

    def remove_figure(self):
        if not self.sel:
            return
        try:
            self.session.remove_figure(self.pi, self.sel)
        except (ValueError, OSError) as e:
            messagebox.showerror('Illustration', str(e), parent=self)
            return
        self._figure_done('Illustration %s removed' % self.sel)

    def restore_figure(self):
        if not self.sel:
            return
        try:
            self.session.restore_figure(self.pi, self.sel)
        except (ValueError, OSError) as e:
            messagebox.showerror('Illustration', str(e), parent=self)
            return
        self._figure_done('Illustration %s restored' % self.sel)

    def figure_to_text(self):
        if not self.sel:
            return
        bid, pi = self.sel, self.pi
        given = self.session.figure_text(bid)
        ocr = None
        if given is None:
            self.configure(cursor='watch'); self.update_idletasks()
            try:
                ocr = self.session.ocr_figure(pi, bid)
            except Exception as e:                       # no Tesseract, unreadable image: type the text by hand
                self.status('OCR of the illustration failed (%s): type the text.' % e, 'warn')
                ocr = []
            finally:
                self.configure(cursor='')
        try:
            crop = self.session.figure_crop(pi, bid)
        except Exception:
            crop = None
        role, text = given if given else ('heading' if ocr and len(ocr) <= 2 else 'paragraph',
                                          '\n'.join(ln['text'] for ln in ocr or []))
        res = FigureTextDialog(self, bid, crop, role, text).result
        if res is None:
            return
        try:
            self.session.figure_to_text(pi, bid, res[0], res[1], ocr)
        except (ValueError, OSError) as e:
            messagebox.showerror('Illustration', str(e), parent=self)
            return
        self._figure_done('Illustration %s is now a %s: translate page %s for its Polish text' % (
            bid, res[0], self.session.page_label(pi)))

    def clear_block(self):
        if not self.sel:
            return
        try:
            self.session.clear_block(self.pi, self.sel)
        except (ValueError, OSError) as e:
            messagebox.showerror('Block adjustment', str(e), parent=self)
            return
        self._saved('Block %s reset' % self.sel)

    def apply_page(self):
        try:
            size = _num(self.pv_size.get(), 'Size factor')
            track = _num(self.pv_track.get(), 'Letter-spacing')
            if size is None and track is not None:
                size = 1.0
            if track is None and size is not None:
                track = 0.0
            self.session.set_page(self.pi, size_factor=size, track_delta_em=track)
        except (ValueError, OSError) as e:
            messagebox.showerror('Page adjustment', str(e), parent=self)
            return
        self._saved('Page %s' % self.session.page_label(self.pi))

    def toggle_section_end(self):
        on = bool(self.pv_end.get())
        try:
            self.session.set_page(self.pi, section_end=True if on else None)
        except (ValueError, OSError) as e:
            messagebox.showerror('Page adjustment', str(e), parent=self)
            return
        self._saved('Page %s: %s' % (self.session.page_label(self.pi),
                                     'text ends here' if on else 'text runs on to the next page'))

    def clear_page(self):
        try:
            self.session.clear_page(self.pi)
        except (ValueError, OSError) as e:
            messagebox.showerror('Page adjustment', str(e), parent=self)
            return
        self._saved('Page %s automatic' % self.session.page_label(self.pi))

    def book_values(self):
        v = {k: var.get().strip() for k, var in self.bv.items()}
        v['page_fit'] = self.bv_fit.get()
        v['tracking'] = v['tracking'] or 'auto'
        v['ink'] = v['ink'] or 'auto'
        for k in ('size_scale', 'word_space', 'output_dpi'):   # numbers in project.json, not strings
            try:
                v[k] = float(v[k].replace(',', '.'))
            except ValueError:
                pass                                       # check_render names the field
        return v

    def apply_book(self):
        try:
            self.session.save_settings(self.book_values())
        except (ProjectError, ValueError) as e:
            messagebox.showerror('Book settings', str(e), parent=self)
            return
        self._saved('Book settings')

    # ------------------------------------------------------------------ full render
    def render_book(self):
        from gui_run import RenderRunWindow
        w = getattr(self, 'run_window', None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return
        self.run_window = RenderRunWindow(self, self.project, pages=str(self.session.doc['pages'][self.pi]['page'])
                                          if self.session.doc else '')

    def show_output(self):
        d, pngs, pdf = output_files(self.project)
        if not d.exists():
            messagebox.showinfo('No output yet', 'Nothing rendered yet: use Render book… (writes %s).' % d, parent=self)
            return
        reveal_in_file_manager(d)

    def close(self):
        if not self._leave_text():
            return False
        self.move_tab.flush()
        self._gen += 1
        if getattr(self.app, 'render_window', None) is self:
            self.app.render_window = None
        self.destroy()
        return True

    def destroy(self):
        if self._photo is not None:
            self._keep_view()
        self._photo = None
        self._img = None
        super().destroy()
