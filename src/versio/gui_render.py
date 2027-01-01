"""The render window: the rebuilt pages next to the scan, the layout checks, book settings and adjustments.

One window per project (Project > Render pages…).  It works on a ``render_session.RenderSession``: the layout of the
whole book is computed in the GUI process, in a worker thread (a few seconds for a book), and a page is drawn at the
zoom on screen, so the text stays sharp.  Every change is saved at once, in ``review/render_overrides.json``; then the
book is laid out again and the page redrawn, and so it is when the settings of the book (*Settings…*,
``gui_settings.py``) were changed.  *Render book…* runs ``render.py`` as a subprocess for the full-resolution pages and
the PDF (``project.render_command``) -> ``<project>/render/``.

Layout of the window: the page list (with the check counts of every page) on the left; the page in the middle
(rebuilt, original, or both side by side; click a text block to select it), or several pages at once (``gui_sheet.py``); on the right three tabs: *Page*
(the page's fit, its checks, what the whole book is set with), *Move* (blocks given another place, ``gui_move.py``) and *Block* (the selected block: how it is set, its adjustments; its Polish text opens in a window, ``gui_textblock.py``).
"""
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageColor

from gui_widgets import (debug_events, BLOCK_OUTLINE, CANVAS_BG, CHECK_COLORS, MOD_LABEL, MUTED, NOTE_FG, SELECT_OUTLINE,
                         ADJUSTED_OUTLINE, SEL_BG, SEL_FG, STATUS_COLORS, TEXT_BG, TEXT_FG, FactTable, SafePhoto, copy_menu,
                         release_pending_images, reveal_in_file_manager, run_async)
import added
import render_overrides
import vertical
import view_state
from project import ProjectError
from figure_edits import ROLES as FE_ROLES
from render_session import CHECK_KINDS, RenderSession, output_files
from gui_foot import Wheel
from gui_icons import page_buttons, sheet_buttons, zoom_buttons
from gui_move import MoveTab
from gui_sheet import GRIDS, PageSheet, grid_of
from gui_zoom import PageZoom
from gui_textblock import TextBlockWindow
from typeset import EXTRA_FONTS, font_spec

FLOW_WAIT = 1200         # ms without another move before the text goes round a moved picture
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 1.25, 0.15, 4.0
GAP = 16                                             # px between original and rebuilt in the side-by-side view
FIELD_MIN, HINT_WRAP = 100, 160     # px: a field beside a hint, and the width at which the hint goes on on a new line
VIEWS = (('both', 'Side by side'), ('rebuilt', 'Rebuilt'), ('original', 'Original'))
PAGE_COLUMNS = (('page', 'Page', 44, 'e'), ('side', '', 22, 'center'), ('lines', 'Lines', 52, 'e'),
                ('fit', 'Fit', 70, 'w'), ('checks', 'Checks', 110, 'w'))
LEFT_W, RIGHT_W = 300, 390                           # initial widths of the page list and the tabs
VIEW_LEFT_W = 110                                    # of the page list where nothing is edited
CHECK_SHORT = {'collision': 'hit', 'overflow': 'over', 'drift': 'drift', 'blank': 'empty', 'loose': 'loose', 'tight': 'tight', 'caption': 'caption', 'note': 'note'}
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


def row_id(pi, nth=0):
    """The row of a page in the page list: '209', and '209+1', '209+2' for the pages added for its text."""
    return '%d+%d' % (pi, nth) if nth else str(pi)


def checks_text(counts):
    return ' '.join('%s %d' % (CHECK_SHORT[k], counts[k]) for k in CHECK_KINDS if counts.get(k))


FONT_NAMES = dict({'regular': 'Default font', 'bold': 'Bold', 'italic': 'Italic'}, **EXTRA_FONTS)


def font_text(spec):
    """The file name of a font without its folder and ending, with the weight of a variable one."""
    path, weight = font_spec(spec)
    return Path(path).stem + (' %g' % weight if weight else '')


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
        ttk.Button(bf, style='Accent.TButton', text='OK', command=self._ok).pack(side='right', padx=6)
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


class RenderWindow(tk.Toplevel):
    EDIT = True                                # False: only to look at (ViewWindow)

    def __init__(self, app, project, page=None):
        super().__init__(app)
        self.app, self.project = app, project
        self.title('%s: %s' % ('Render' if self.EDIT else 'Finished', project.name))
        self.minsize(900, 560)
        self.session = RenderSession(project)
        self.pi = 0
        self.nth = 0                           # 0: the page itself; 1, 2 …: that page added for its text (added.of)
        self._want_page = page or True         # page number to open at (selected in the main window); True: where it was left
        self._sashes_set = False
        self._opened_with, self._last = page, view_state.load(project)      # how the window was left, in this project
        last = self._last
        self.geometry(view_state.on_screen(last.get('window'), self.winfo_screenwidth(), self.winfo_screenheight()) or '1500x940')
        self.view = tk.StringVar(value=last.get('view') if last.get('view') in dict(VIEWS) else 'both')
        self.show_blocks = tk.BooleanVar(value=self.EDIT and last.get('blocks') is True)
        self.show_checks = tk.BooleanVar(value=self.EDIT and last.get('checks') is not False)
        zoom = view_state.number(last.get('zoom'))
        self.zoom = None if zoom is None else max(ZOOM_MIN, min(ZOOM_MAX, zoom))      # None: fit the window; else display px per working px
        self._scroll = last.get('scroll') if zoom is not None else None
        self._scale = 1.0
        self._img = self._photo = None
        self._drawn = None                     # (pi, nth) of the picture on the canvas
        self._panels = []                      # [(kind, x offset in the image, (dx, dy) content shift in working px)]
        self._origin = (0, 0)
        self.sel = None                        # selected block id
        self._translating = False              # a unit is being sent to the model
        self._joining = False                  # two blocks are being joined or split
        self._say = self._select_after = None  # after that: a sentence for the status line, the block to select
        self.text_window = None                # the text of the selected block (gui_textblock.py)
        self.text_geometry = view_state.on_screen(last.get('text_window'), self.winfo_screenwidth(), self.winfo_screenheight())
        self._flow_job, self._flow_pages = None, set()
        self.sheet = PageSheet(self, grid_of(last.get('sheet')))      # several pages at once, while it has a grid
        self._gen = 0                          # bumps with every layout / draw request: stale results are ignored
        self._busy = False
        self._loading = self._new_settings = False      # reading the files; the settings were changed meanwhile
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
        self.prev_btn, self.next_btn = page_buttons(top, self.go)
        self.prev_btn.pack(side='left')
        self.next_btn.pack(side='left', padx=(2, 10))
        self.head = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(side='left')
        self.render_btn = ttk.Button(top, style='Accent.TButton', text='Render book…' if self.EDIT else 'Make PDF…', command=self.render_book)
        self.render_btn.pack(side='right')
        ttk.Button(top, text='Output folder', command=self.show_output).pack(side='right', padx=6)
        if self.EDIT:
            ttk.Button(top, text='Reload', command=self.reload).pack(side='right')
            ttk.Button(top, text='Settings…', command=lambda: self.app.open_settings('fonts')).pack(side='right', padx=6)
        self.scan_btn = ttk.Button(top, text='Scan settings…', command=self.open_scan, state='disabled')      # with one page: _sheet_changed

        bar = ttk.Frame(self, padding=(10, 0, 10, 4))
        bar.pack(fill='x')
        self.view_btns = {key: ttk.Radiobutton(bar, text=label, value=key, variable=self.view, command=self.redraw) for key, label in VIEWS}
        for b in self.view_btns.values():
            b.pack(side='left', padx=(0, 8))
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=8)
        for b in zoom_buttons(bar, lambda: self.zoom_by(1 / ZOOM_STEP), lambda: self.zoom_by(ZOOM_STEP), lambda: self.set_zoom(None),
                              lambda: self.set_zoom(1.0)):
            b.pack(side='left', padx=(0, 2))
        self.sheet_btns = sheet_buttons(bar, self.show_sheet, GRIDS)
        for b in self.sheet_btns.values():
            b.pack(side='left', padx=(0, 2))
        self.zoom_lbl = ttk.Label(bar, text='', foreground=MUTED, width=10)
        self.zoom_lbl.pack(side='left', padx=6)
        for text, var in (('blocks', self.show_blocks), ('checks', self.show_checks)) if self.EDIT else ():
            ttk.Checkbutton(bar, text=text, variable=var, command=self._overlay).pack(side='left', padx=(8, 0))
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
        c.bind('<Configure>', lambda _e: self._schedule_redraw() if self.zoom is None or self.sheet.grid else self._place())
        c.bind('<ButtonPress-1>', self._press_event)
        c.bind('<Double-ButtonPress-1>', self._double_event)
        c.bind('<B1-Motion>', self._motion_event)
        c.bind('<ButtonRelease-1>', self._release_event)
        self.zoomer = PageZoom(c, lambda: self._img and self._photo and (self._img, self._origin, self._scale), self._zoomed,
                               lambda: (ZOOM_MIN, ZOOM_MAX, self._fit_scale()), turn=self._turn)
        debug_events(c, 'render canvas')
        c.bind('<Enter>', lambda _e: c.focus_set())
        for key, fn in (('plus', lambda: self.zoom_by(ZOOM_STEP)), ('equal', lambda: self.zoom_by(ZOOM_STEP)),
                        ('minus', lambda: self.zoom_by(1 / ZOOM_STEP)), ('0', lambda: self.set_zoom(None)),
                        ('1', lambda: self.set_zoom(1.0))):
            c.bind('<Key-%s>' % key, lambda _e, fn=fn: fn())     # '<1>' alone would be a mouse click

        rf = ttk.Frame(pan, width=380)                     # (without editing it is there, but never seen)
        if self.EDIT:
            pan.add(rf, weight=0)
        else:
            self.tree.configure(displaycolumns=('page', 'side'))
        self.nb = ttk.Notebook(rf)
        self.nb.pack(fill='both', expand=True)
        self._build_page_tab()
        self._build_block_tab()
        self.move_tab = MoveTab(self)
        self.nb.add(self.move_tab, text='Move')
        tab = self._last.get('tab')
        if self.EDIT and tab in self._tabs():
            self.nb.select(self._tabs().index(tab))
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: self._tab_changed())
        self._sheet_changed()

        sb = ttk.Frame(self, padding=(10, 2, 10, 6))
        sb.pack(fill='x')
        self.status_lbl = ttk.Label(sb, text='', foreground=MUTED)
        self.status_lbl.pack(side='left')
        copy_menu(self.status_lbl, lambda _e: [('Copy message', str(self.status_lbl.cget('text')))])
        self.wheel = Wheel(sb, self.status_lbl, lambda: self._busy or self._translating)

    def _tabs(self):
        return [self.nb.tab(t, 'text') for t in self.nb.tabs()]

    def _view_now(self):
        """What is remembered of the window for this project (``view_state.py``)."""
        out = dict(self._last, view=self.view.get(), zoom=self.zoom, sheet=list(self.sheet.grid) if self.sheet.grid else None, blocks=self.show_blocks.get(), checks=self.show_checks.get(),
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
        if not self.EDIT:
            return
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
                                'double click: open a page   PageUp/Down, wheel: more pages' if self.sheet.grid and not self.EDIT else
                                'drag: move   pinch or %s + wheel: zoom   PageUp/Down, wheel at the edge: pages' % MOD_LABEL if not self.EDIT else
                                'double click: open a page   click: select it   PageUp/Down, wheel: more pages' if self.sheet.grid else
                                'click: select   drag: move   pinch or %s + wheel: zoom   PageUp/Down, wheel at the edge: pages' % MOD_LABEL)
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
            if not self.EDIT:
                self.pan.sashpos(0, VIEW_LEFT_W)
                self._sashes_set = True
                return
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
        ttk.Button(pb, style='Accent.TButton', text='Apply', command=self.apply_page).pack(side='left')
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
        ttk.Label(f, text='Whole book', font=('TkDefaultFont', 11, 'bold')).grid(row=7, column=0, columnspan=3, sticky='w', pady=(10, 0))
        self.book_info = FactTable(f)
        self.book_info.grid(row=8, column=0, columnspan=3, sticky='w', pady=(4, 0))
        er = ttk.Frame(f)
        er.grid(row=9, column=0, columnspan=3, sticky='w', pady=(6, 0))
        self.edits_lbl = ttk.Label(er, text='', foreground=MUTED, wraplength=250, justify='left')
        self.edits_lbl.pack(side='left')
        self.orphans_btn = ttk.Button(er, text='Show\u2026', command=self.show_orphans, state='disabled')
        self.orphans_btn.pack(side='left', padx=6)
        self.checks.bind('<<TreeviewSelect>>', lambda _e: self._check_select())

    def _build_block_tab(self):
        f = self.block_tab = ttk.Frame(self.nb, padding=10)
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
        self.block_apply = ttk.Button(kb, style='Accent.TButton', text='Apply', width=14, command=self.apply_block)
        self.block_apply.pack(side='left')
        self.block_clear = ttk.Button(kb, text='Clear', width=14, command=self.clear_block)
        self.block_clear.pack(side='left', padx=6)
        ttk.Label(f, text='Text', font=('TkDefaultFont', 11, 'bold')).grid(row=13, column=0, columnspan=3, sticky='w', pady=(8, 0))
        self.text_btn = ttk.Button(f, text='Format text block\u2026', width=20, command=self.open_text)
        self.text_btn.grid(row=14, column=0, columnspan=3, sticky='w', pady=(4, 0))
        ttk.Label(f, text='One paragraph in pieces', font=('TkDefaultFont', 11, 'bold')).grid(row=15, column=0, columnspan=3, sticky='w', pady=(8, 0))
        jb = ttk.Frame(f)
        jb.grid(row=16, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.join_prev = ttk.Button(jb, text='Join to previous', width=14, command=lambda: self.join_block(-1))
        self.join_prev.pack(side='left')
        self.join_next = ttk.Button(jb, text='Join to next', width=14, command=lambda: self.join_block(1))
        self.join_next.pack(side='left', padx=6)
        self.split_btn = ttk.Button(f, text='Split again', width=14, command=self.split_block)
        self.split_btn.grid(row=17, column=0, columnspan=3, sticky='w', pady=(4, 0))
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
        self._busy = self._loading = True
        self.wheel.start()

        def work():
            self.session.load()
            return self.session.relayout()

        def done(_res, err):
            if gen != self._gen or not self.winfo_exists():
                return
            self._busy = self._loading = False
            if err is not None:
                self._error(err)
                return
            if self._want_page is not None:
                self.pi = self._first_page()
                self._want_page = None
            self.pi = min(self.pi, self.session.page_count() - 1)
            self._after_layout()
            if self._new_settings:
                self.settings_changed()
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
        self.wheel.start()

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
        if self._say:
            msg, self._say = self._say + ' ' + msg, None
        self.status(msg, 'warn' if s.stale or s.untranslated else 'info')
        self._fill_tree()
        self._fill_book()
        self._fill_edits_row()
        want, self._select_after = self._select_after, None
        at = next((i for i, p in enumerate(s.doc['pages']) if any(b['block_id'] == want for b in p['blocks'])), None) if want else None
        if at is not None and at != self.pi:
            self.pi, self.nth = at, 0                        # joined to a block of another page: that is where it begins
        self.show_page(self.pi, self.nth)
        if at is not None:
            self.select_block(want)

    def moved(self):
        """Blocks of the page have another place (Move tab): its checks and its picture, without a new layout."""
        self._fill_tree()
        self._select_row()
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
            tag = 'fail' if c.get('collision') or c.get('overflow') else ('warn' if c.get('drift') or c.get('blank') or c.get('caption') or c.get('note') else '')
            fit = fit_text(body) + (' *' if r['adjusted'] else '')
            self.tree.insert('', 'end', iid=row_id(r['index'], r['nth']), values=(r['page'], r['side'], r['lines'], fit,
                                                                      checks_text(c)), tags=(tag,) if tag else ())

    def _fill_book(self):
        s = self.session
        if s.plan is None:
            return
        info = [(FONT_NAMES.get(k, k), font_text(v)) for k, v in s.fonts().paths.items()]
        if s.ink_info:
            ii = s.ink_info
            info += [('Ink', '%s (%.2f × the scan’s %s)' % (','.join(map(str, s.plan['ink'])), ii.get('k', 0), ','.join(map(str, ii.get('hue', []))))),
                     ('Darkness', '%.3f (scan %.3f)%s' % (ii.get('darkness_set', 0), ii.get('darkness_scan', 0),
                                                          ('; ' + ii['note']) if ii.get('note') else ''))]
        else:
            info.append(('Ink', '%s (fixed)' % ','.join(map(str, s.plan['ink']))))
        bodies = [p['body'] for p in s.plan['pages'] if p.get('body')]
        if bodies:
            base = bodies[0]['size_px'] / bodies[0]['size_factor']
            info += [('Text size', '%.1f px' % base),
                     ('Fitted', '%d of %d pages' % (sum(1 for b in bodies if b['size_factor'] != 1.0 or b['track_delta_em']), len(bodies)))]
        self.book_info.set(info)

    # ------------------------------------------------------------------ pages
    def go(self, delta):
        if self.session.doc is None:
            return
        rows = self._rows()
        if self.sheet.grid:
            n = self.sheet.turn(delta)
            if n is not None:
                self.show_page(*rows[n])
            return
        n = self._place_of(self.pi, self.nth) + delta
        if 0 <= n < len(rows):
            self.show_page(*rows[n])

    def _turn(self, delta):
        """``go`` for the wheel.  -> is it another page now?"""
        before = self.pi, self.nth
        self.go(delta)
        return (self.pi, self.nth) != before

    # ------------------------------------------------------------------ several pages at once
    def show_sheet(self, grid):
        """Show ``grid`` (rows, columns) pages, from the spread of the page on."""
        if grid == self.sheet.grid:
            return
        self.move_tab.flush()
        self.canvas.delete('all')                            # before its pictures go
        self._img = self._photo = self._drawn = None
        self._panels = []
        self._set_sheet(grid)

    def _leave_sheet(self, zoom=None):
        """Only the selected page again, at ``zoom`` (None: all of it)."""
        self.canvas.delete('all')
        self.zoom, self._scroll = zoom, None
        self._set_sheet(None)

    def _set_sheet(self, grid):
        self._gen += not self._busy                          # what is being drawn is for the other view; a layout goes on
        self.zoomer.forget()
        self.sheet.set(grid)
        self._sheet_changed()
        self.show_page(self.pi, self.nth)

    def _sheet_changed(self):
        grid = self.sheet.grid
        for g, b in self.sheet_btns.items():
            b.state(['selected' if g == grid else '!selected'])
        self.view_btns['both'].configure(state='disabled' if grid else 'normal')         # too small to see anything
        if grid or not self.EDIT:
            self.scan_btn.pack_forget()                      # which of the pages it means would not be clear
        else:
            self.scan_btn.pack(side='right')
        for b, way in ((self.prev_btn, 'Previous'), (self.next_btn, 'Next')):
            b.title = '%s page%s' % (way, 's' if grid else '')
        self._tab_changed()

    def open_page(self, pi, nth=0):
        """A page of the sheet alone, as large as the window."""
        if (pi, nth) != (self.pi, self.nth):
            self.show_page(pi, nth)
        if (pi, nth) == (self.pi, self.nth):                 # else a text with changes was not left
            self._leave_sheet()

    def open_scan(self):
        """*Scan settings* in the main window, at the scan of this page."""
        name = self.session.doc['pages'][self.pi]['source_tiff']
        if self.app.open_scans(stem=Path(name).stem) is False:
            self.status('The scan %s is not in the folder of the scans.' % name, 'fail')

    def _tree_select(self):
        sel = self.tree.selection()
        if sel and sel[0] != row_id(self.pi, self.nth):
            pi, _, nth = sel[0].partition('+')
            self.show_page(int(pi), int(nth or 0), from_tree=True)

    def _rows(self):
        """[(page index, nth added page of it or 0)] as the pages follow each other in the book."""
        return added.in_order(self.session.plan, self.session.page_count())

    def _place_of(self, pi, nth):
        """The row of a page: its own, else (an added page that is gone, an empty page that took text) the one in its place."""
        rows = self._rows()
        if (pi, nth) not in rows:
            taken = added.instead(self.session.plan, pi)
            pi, nth = next(((p, n) for p, n in rows if taken and added.of(self.session.plan, p, n) is taken), (pi, 0))
        return rows.index((pi, nth))

    def _select_row(self):
        row = row_id(self.pi, self.nth)
        if self.tree.exists(row):
            self.tree.selection_set(row)
            self.tree.see(row)

    def show_page(self, pi, nth=0, from_tree=False):
        s = self.session
        if s.plan is not None:
            pi, nth = self._rows()[self._place_of(pi, nth)]
        if (pi, nth) != (self.pi, self.nth):
            if pi != self.pi:
                if not self._leave_text():
                    self._select_row()
                    return
                self.sel = None
            self.move_tab.page_left()
            self.pi, self.nth = pi, nth
        if not from_tree:
            self._select_row()
        if s.plan is None:                                   # being laid out: shown when that is done
            return
        at, count = self._place_of(pi, nth), len(self._rows())
        first, last = self.sheet.span() if self.sheet.grid else (at, at)
        self.prev_btn.configure(state='normal' if first > 0 else 'disabled')
        self.next_btn.configure(state='normal' if last < count - 1 else 'disabled')
        page = s.doc['pages'][pi]
        self.head.configure(text='Page %s   (%d of %d)%s' % (s.page_label(pi, nth), at + 1, count,
                                                          '   source %s' % page['source_tiff'] if page.get('source_tiff') else ''))
        self.scan_btn.configure(state='normal' if page.get('source_tiff') else 'disabled')
        self._fill_page_tab()
        self._fill_block_tab()
        self.move_tab.refresh()
        if self.sheet.grid and self.sheet.holds((pi, nth)):
            self._overlay()                                  # another page of the same sheet
            self._keep_view()
        else:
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
        sheet = added.of(s.plan, self.pi, self.nth)
        own = s.page_label(self.pi)
        more = sum(len(a['lines']) for a in added.shown_with(s.plan, self.pi))
        if sheet:
            txt = ('Added page: %d line(s) that page %s has no place for.' % (len(sheet['lines']), own) if sheet['lines'] else
                   'Added page, empty: the other side of the added sheet.')
            if 'instead' in sheet:
                txt += ' It takes the place of page %s, which is empty in the original.' % s.page_label(sheet['instead'])
            txt += '\nThe values below are those of page %s.' % own
        elif more:
            txt += '\n%d line(s) have no place here: they stand on an added page, %s+ in the list.' % (more, s.doc['pages'][self.pi]['page'])
        self.page_info.configure(text=txt)
        self.pv_size.set('' if 'size_factor' not in adj else str(adj['size_factor']))
        self.pv_track.set('' if 'track_delta_em' not in adj else str(adj['track_delta_em']))
        self.pv_end.set(bool(adj.get('section_end')))
        self.checks.delete(*self.checks.get_children())
        for i, c in enumerate(self._checks_here()):
            self.checks.insert('', 'end', iid=str(i), values=(c['kind'], c['detail']), tags=(c['kind'],))

    def _checks_here(self):
        """The checks of the shown page; those of a page are not repeated on the pages added after it."""
        return self.session.checks_for(self.pi) if self.session.plan and not self.nth else []

    def _selected_check(self):
        sel = self.checks.selection()
        checks = self._checks_here()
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
    def _work_size(self, kind='original', at=None):
        pi, nth = at or (self.pi, self.nth)
        if kind == 'rebuilt' and self.session.plan:             # all pages of the book have one size when they are centred
            w, h = self.session.page_size(pi, nth)
            if w and h:
                return w, h
        sheet = added.of(self.session.plan, pi, nth) if kind == 'rebuilt' else None
        p = self.session.doc['pages'][sheet['like'] if sheet else pi]
        if p.get('width') and p.get('height'):
            return p['width'], p['height']
        with Image.open('%s/%s' % (self.session.doc['_dir'], p['image'])) as im:
            return im.size

    def _fit_scale(self):
        view = self.view.get()
        sizes = [self._work_size(kind) for kind in (('original', 'rebuilt') if view == 'both' else (view,))]
        cw, ch = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        return max(ZOOM_MIN, min((cw - 8 - GAP * (len(sizes) - 1)) / sum(w for w, _ in sizes), (ch - 8) / max(h for _, h in sizes)))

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
        if self.sheet.grid:
            self._gen += 1
            self.zoom_lbl.configure(text='%d pages' % self.sheet.size)
            self.sheet.draw(self._gen)
            self._keep_view()
            return
        scale = self._fit_scale() if self.zoom is None else self.zoom
        view = self.view.get()
        pi, nth = self.pi, self.nth
        self._gen += 1
        gen = self._gen

        def work():
            rebuilt, orig = s.draw(pi, scale) if not nth or view != 'rebuilt' else (None, None)
            if nth:                                          # an added page, beside the scan its text comes from
                rebuilt = s.draw_added(pi, nth, scale)
            sh = s.shift(pi, nth)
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
                self.zoomer.turned = None
                self._error(err)
                return
            self._img, self._panels = res
            self._drawn = pi, nth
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
        self.zoomer.settle(self._origin, (iw, ih))
        self._overlay()

    def _overlay(self):
        """Outlines over the page: all text blocks (optional), blocks with checks, adjusted blocks, the selection."""
        c = self.canvas
        c.delete('overlay')
        s = self.session
        if self.sheet.grid:
            self.sheet.overlay()
            return
        if self._photo is None or s.plan is None:
            return
        page = s.doc['pages'][self.pi]
        boxes = {b['block_id']: b['bbox'] for b in page['blocks']}
        bad = {}
        if self.show_checks.get():
            for ch in self._checks_here():            # loose / tight lines are listed (Page tab), not outlined
                if ch.get('block') and ch['kind'] in ('collision', 'overflow'):
                    bad.setdefault(ch['block'], ch['kind'])
            if ch_sel := self._selected_check():
                if ch_sel.get('block'):
                    bad[ch_sel['block']] = ch_sel['kind']
        adjusted = {b for b in boxes if s.block_adjustment(b)}
        moving = self.move_tab.active()
        sel = None if moving else self.sel
        frames = [] if sel not in boxes else s.landed_boxes(self.pi, sel, self.nth) if self.nth else s.frames(self.pi, sel)
        for kind, off, (sx, sy) in self._panels:
            ox, oy = self._origin[0] + off, self._origin[1]
            if kind == 'rebuilt' and sel in boxes:
                # the selection on the rebuilt page: one frame, the area of its text (body text flows, it can land
                # lines away from its place in the original, which is marked on the scan)
                for box in frames:
                    x1, y1, x2, y2 = [(v + d) * self._scale for v, d in zip(box, (sx, sy, sx, sy))]
                    c.create_rectangle(ox + x1 - 3, oy + y1 - 2, ox + x2 + 3, oy + y2 + 2, outline=SELECT_OUTLINE,
                                       width=2, tags=('overlay',))
            if kind == 'rebuilt' and self.nth:
                continue                              # the places of the blocks are those of the page itself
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
    def _zoomed(self, value):
        if self.sheet.grid:
            return
        self.zoom = value
        self._schedule_redraw(30)

    def set_zoom(self, value):
        """``value``: display pixels per working pixel (clamped); ``None``: the whole page."""
        if self.sheet.grid:
            self._leave_sheet(value)
        elif value is None or self._photo is None:
            self._zoomed(None if value is None else max(ZOOM_MIN, min(ZOOM_MAX, value)))
        else:
            self.zoomer.zoom_to(value)

    def zoom_by(self, factor):
        if not self.sheet.grid:
            self.set_zoom(self._scale * factor)
        elif factor > 1:                               # larger than several pages: one page
            self._leave_sheet()

    def _double_event(self, e):
        if not self.sheet.grid:
            self._press_event(e)
            return
        self._press = None
        at = self.sheet.at(e.x, e.y)
        if at is not None:
            self.open_page(*at)

    def _press_event(self, e):
        self.canvas.focus_set()
        if self.move_tab.active():
            self.move_tab.press(e)
            return
        self._press = (e.x, e.y)
        if self.sheet.grid:
            return
        self.canvas.scan_mark(e.x, e.y)

    def _motion_event(self, e):
        if self.move_tab.active():
            self.move_tab.motion(e)
        elif self._press is not None and not self.sheet.grid:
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
        if self.sheet.grid:
            at = self.sheet.at(e.x, e.y)
            if at is not None and self.session.plan is not None:
                self.show_page(*at)
            return
        if not self.EDIT:
            return
        try:
            pt = self.to_work(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
            if pt is None:
                self.status('Click on the page image to select a block.')
                return
            rebuilt = self.panel_at(self.canvas.canvasx(e.x)) == 'rebuilt'
            if rebuilt and self.nth:
                bid, at = self.session.added_at(self.pi, self.nth, *pt)
                if bid is not None and at != self.pi:
                    self.status('This text belongs to page %s: select it there.' % self.session.page_label(at))
                    return
            else:
                bid = self.session.block_at(self.pi, *pt, rebuilt=rebuilt)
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
                w, h = self._work_size(kind)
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
            self.nb.select(self.block_tab)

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
        text = info is not None and not fig and not self._joining
        for b in (self.join_prev, self.join_next):
            b.configure(state='normal' if text else 'disabled')
        self.split_btn.configure(state='normal' if text and info.get('joined') else 'disabled')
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
                lines.append(self.session.landed_note(self.pi, info['block'], self.nth))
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
        self.wheel.start()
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

    # ------------------------------------------------------------------ one paragraph in pieces
    def join_block(self, step):
        """The selected block and the text block after (1) or before (-1) it become one paragraph, in the whole project."""
        self._change_blocks(lambda bid: self.session.join(bid, step), 'Joining the blocks',
                            lambda r: 'Joined with "%s". The two translations stand one after the other until this text is translated again '
                                      '(Format text block\u2026 or Translate). Split again takes it back.' % r['with'])

    def split_block(self):
        """Take back the last join of the selected block."""
        self._change_blocks(self.session.split, 'Splitting the block', lambda _r: 'The two blocks are apart again.')

    def _change_blocks(self, work, doing, said):
        if not self.sel or self._joining or self._translating or self._busy or not self._leave_text():
            return
        why = self.app.why_not_change_blocks()
        if why:
            messagebox.showinfo('Join blocks', why, parent=self)
            return
        bid = self.sel
        self._joining = True
        self._fill_block_tab()
        self.move_tab.reset()
        self._gen += 1
        self._busy = self._loading = True
        self.wheel.start()
        self.status('%s: the text is corrected and laid out again\u2026' % doing)

        def done(r, err):
            self._joining = False
            if not self.winfo_exists():
                return
            self._busy = self._loading = False
            if err is not None and self.session.plan is None:
                self._error(err)                             # the new state cannot be read
                return
            if err is not None:
                self._fill_block_tab()
                msg = str(err) if isinstance(err, (ProjectError, ValueError, OSError)) else '%s: %s' % (type(err).__name__, err)
                self.status('Nothing was changed: %s' % msg, 'warn')
                return
            self._say = said(r)
            self._select_after = r['block']
            self.app.reload()                                # the page views and the OCR correction
            self._after_layout()
            if self._new_settings:
                self.settings_changed()
        run_async(self, lambda: work(bid), done)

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
        turn = next((ln['turn'] for ln in ocr or [] if ln.get('turn')), None) or self.session.figure_turn(bid)
        if crop is not None and turn:
            crop = vertical.turned_picture(crop, turn)
        role, text = given if given else ('caption' if turn else 'heading' if ocr and len(ocr) <= 2 else 'paragraph',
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

    def settings_changed(self):
        """The settings of the book were stored (settings window): show them."""
        w = getattr(self, 'run_window', None)
        if w is not None and w.winfo_exists():
            w.settings_changed()
        self._new_settings = self._loading
        if self._loading or self.session.doc is None:        # after the loading; or nothing to lay out
            return
        self.session.settings_changed()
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
                                          if self.session.doc else '', own=self.EDIT)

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
        if self._photo is not None or self.sheet.tiles:
            self._keep_view()
        self._photo = None
        self.sheet.set(None)
        self._img = None
        super().destroy()


class ViewWindow(RenderWindow):
    """A finished project: its pages, to be turned and zoomed, and the PDF.  Nothing of the project is changed, not even what is
    remembered of the window.  ``on_close`` is called when it was closed."""
    EDIT = False

    def __init__(self, app, project, on_close=None):
        self._on_close = on_close
        super().__init__(app, project)

    def _leave_text(self):
        return True

    def close(self):
        w = getattr(self, 'run_window', None)
        if w is not None and w.winfo_exists():
            if w.running() and not messagebox.askyesno('Render is running', 'Stop making the PDF and close this window?', parent=self):
                return False
            w.destroy()
        self._gen += 1
        self.destroy()
        if self._on_close:
            self._on_close()
        return True
