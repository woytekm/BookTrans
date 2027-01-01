"""The *Scan settings* screen: what is different about single scans of the book (``scan_settings.py``).

The list has all scans of the input folder, also those left out; the settings shown belong to the selected scans and are
changed for all of them at once.  The preview shows where a spread is divided, the straightened page, and which pages stay
pictures.  Dragging on it measures the tilt along a line of text, or marks an area as text or as a picture (``areas.py``);
thin dashed outlines are what the program found by itself: a click selects such a block, too, and a change of its settings makes it an area; with *Strong markings* they are solid, one colour for each
kind of block, with a legend.  Nothing is stored before *Save*; until then the changes stay here, also while another screen is shown.
"""
import copy
import json
import math
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image

import areas as A
import claude_areas
import scan_settings as S
import spreads
from gui_foot import Fact
from gui_icons import page_buttons, zoom_buttons
from gui_screen import Screen
from gui_widgets import (AREA_COLORS, BLOCK_OUTLINE, CANVAS_BG, FG, FOUND_COLORS, MOD, MOD_LABEL, MUTED, SELECT_OUTLINE, STATUS_COLORS, TREE_FG,
                         SafePhoto, ScrollFrame, release_pending_images, run_async, wrapped)
from gui_zoom import STEP, PageZoom
from project import ProjectError, tiffs_in

LAYOUT_TEXT = {'spread': 'spread', 'page': 'single page', 'crop': 'crop'}
PICTURE_TEXT = {'': 'no: read the text', 'all': 'yes, the whole scan', 'left': 'the left page', 'right': 'the right page'}
SIDE_TEXT = {'L': 'Left page', 'R': 'Right page', 'P': 'Page'}
MIXED = '(different)'
TYPE_TEXT = {'': 'automatic', 'text': 'text', 'contents': 'contents'}
TURN_TEXT = {'': 'runs: auto', 'across': 'runs across', 'up': 'runs up', 'down': 'runs down'}
FACE_TEXT = {'': 'font: as the book', 'antiqua': 'Antiqua', 'fraktur': 'Fraktur'}
PICTURE_KIND = 'picture'
ROLE_TEXT = {'': 'decide by itself', 'entry': 'entry', 'heading': 'heading', 'caption': 'caption', 'paragraph': 'paragraph', 'footnote': 'footnote'}
CLASS_TEXT = {'text': 'paragraph', 'heading': 'heading', 'caption': 'caption', 'footnote': 'footnote', 'entry': 'entry', 'picture': PICTURE_KIND,
              'out': 'not translated'}         # areas.block_class, in the words of the list above
MODES = [('tilt', 'Measure tilt'), ('text', 'Mark text'), ('picture', 'Mark picture')]
MODE_HELP = {'tilt': 'Drag along a line of text to straighten the page. Click a block to see and change its settings.',
             'text': 'Drag a rectangle around one paragraph, heading or caption: it becomes one block. On a drawing it cuts a hole: '
                     'the text is translated and gone from the drawing. Click a block to see and change its settings.',
             'picture': 'Drag a rectangle around a picture or drawing: nothing in it is read. Click a block to see and change its settings.'}
CONTENTS_HELP = 'Drag a rectangle around one entry (all its lines, with or without the page number) or around a heading: what is in it ' \
                'stays together. Only entries the program divides wrongly need it. Click an area to select it.'
LEGEND = [('text', 'Text'), ('heading', 'Heading'), ('caption', 'Caption'), ('footnote', 'Footnote'), ('entry', 'Contents entry'),
          ('picture', 'Picture'), ('out', 'Not translated')]
LEGEND_MARKED = [('text', 'Marked by hand: text'), ('picture', 'Marked by hand: picture'), ('invalid', 'Invalid: not in the book')]
PREVIEW = 2600                     # px: the longer side of the copy the preview is drawn from
CLICK = 5                          # px on screen: less than this in both directions is a click, not a drag
MIN_LINE = 40                      # px on screen: a shorter drag is a click


def read_preview(path):
    """(small image, fold as a fraction of the width) of a scan."""
    import numpy as np
    from stage1 import detect_gutter
    with Image.open(path) as im:
        im = im.convert('RGB')
        im.thumbnail((PREVIEW, PREVIEW), Image.BOX)
    small = im.copy()
    small.thumbnail((1800, 1800), Image.BOX)
    fold = detect_gutter(np.asarray(small)) / small.width if small.width > 60 and small.height > 60 else 0.5
    return im, fold


def page_to_scan(side, fold, w, h, tilt, x1, y1, x2, y2):
    """A rectangle on a straightened page of ``w`` x ``h`` px as a box of the scan (fractions), cut at the page's edges."""
    lo, hi = {'L': (0, fold), 'R': (fold, 1)}.get(side, (0, 1))
    x1, x2 = sorted((min(max(x1, 0), w), min(max(x2, 0), w)))
    y1, y2 = sorted((min(max(y1, 0), h), min(max(y2, 0), h)))
    cx, cy = turned((x1 + x2) / 2, (y1 + y2) / 2, w, h, -tilt)
    bw, bh = x2 - x1, y2 - y1
    fx = lambda v: round(min(max(lo + v / w * (hi - lo), lo), hi), 5)
    fy = lambda v: round(min(max(v / h, 0), 1), 5)
    return [fx(cx - bw / 2), fy(cy - bh / 2), fx(cx + bw / 2), fy(cy + bh / 2)]


def page_parts(im, fold, spread):
    """The pages of a preview: [(side, image)]."""
    if not spread:
        return [('P', im)]
    cut = int(round(im.width * fold))
    return [('L', im.crop((0, 0, cut, im.height))), ('R', im.crop((cut, 0, im.width, im.height)))]


def _short(text, most=400):
    return text if len(text) <= most else text[:most].rsplit(' ', 1)[0] + ' \u2026'


def tilt_of(x0, y0, x1, y1):
    """Degrees a line drawn on the screen runs down to the right (drawn in either direction)."""
    if x1 < x0:
        x0, y0, x1, y1 = x1, y1, x0, y0
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def turned(x, y, w, h, degrees):
    """Where the point of a ``w`` x ``h`` page is after the page was straightened by ``degrees`` (as ``Image.rotate``)."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    dx, dy = x - w / 2, y - h / 2
    return w / 2 + dx * c + dy * s, h / 2 - dx * s + dy * c


class ScanSettingsScreen(Screen):
    NAME, TITLE = 'scans', 'Scan settings'

    def __init__(self, master, app, project, select=(), on_done=None):
        super().__init__(master, app)
        self.project, self.on_done = project, on_done
        self.scans = copy.deepcopy(project.scans)
        self._saved = copy.deepcopy(self.scans)  # what is in project.json
        self._current = []                       # the selected scans
        self._shown = None                       # (stem, image, fold) of the preview
        self._cache = {}
        self._loading = None
        self._drag = None
        self._geo = []                           # [(side, x, y, width, height)] of the pages on the canvas
        self._area = None                        # number of the selected area of the scan shown
        self._block = None                       # or the selected block the program found (one of self._found)
        self._undo = []                          # [(stem, its settings before the last change of an area)]
        self._found = {}                         # stem -> what the program found (areas.found)
        self._final = None                       # the blocks of the finished book (areas.final_blocks), read when needed
        self._drawn = None                       # (what it shows, the pages as one image, its photo, [(side, x, width)])
        self._at, self._scale, self._fit = (0, 0), 1.0, 1.0
        self.zoom = None                         # None: the whole scan; else display px per px of the preview
        self._redo = []                          # the scans the next pipeline run reads again
        self._asking = False                     # Claude is looking at a scan
        self.tiffs, self._files, self.default = {}, None, None
        self._build()
        self._fill_list()
        self.select([s for s in select if s in self.tiffs] or list(self.tiffs)[:1])

    def _fill_list(self):
        """The scans in the folder and the layout of the project, as they are now.  -> whether something is new"""
        tiffs = {t.stem: t for t in tiffs_in(self.project.input_dir)}
        files = {s: t.stat().st_mtime for s, t in tiffs.items()}
        if files == self._files and self.default == self.project.params['layout']:
            return False
        self.tiffs, self._files, self.default = tiffs, files, self.project.params['layout']
        self._cache.clear()
        self._drawn = None
        self.layout_box.configure(values=[self._as_project()] + [LAYOUT_TEXT[x] for x in S.LAYOUTS])
        self.tree.delete(*self.tree.get_children())
        for stem in self.tiffs:
            self.tree.insert('', 'end', iid=stem)
            self._row(stem)
        return True

    def select(self, stems):
        if stems:
            self.tree.selection_set(stems)
            self.tree.see(stems[0])
        self._selected()

    def shown(self):
        """The folder of the scans or the layout of the project may have been changed meanwhile."""
        keep = self._current
        if self._fill_list():
            self.select([s for s in keep if s in self.tiffs] or list(self.tiffs)[:1])

    def book_changed(self):
        """The pipeline ran: what it found is another."""
        self._found, self._final, self._block = {}, None, None
        self._fill_list()
        for stem in self.tiffs:
            self._row(stem)
        self._count_redo()
        self._draw()

    def turn(self, step):
        self.go(step)

    def figures(self):
        if not self.tiffs:
            return []
        facts, n = [Fact('unsaved', 'Not saved', 'changes', 'warn')] if self.scans != self._saved else [], len(self._current)
        if n == 1:
            items = (self.scans.get(self._current[0]) or {}).get('areas') or []
            valid, invalid = A.split(items)
            facts += [Fact('text', 'Text areas', sum(a['kind'] == 'text' for a in valid)),
                      Fact('picture', 'Picture areas', sum(a['kind'] == 'picture' for a in valid))]
            if invalid:
                facts.append(Fact('invalid', 'Invalid', len(invalid)))
            if self._shown:
                facts.append(Fact('zoom', 'Zoom', '%d%%' % round(100 * self._scale / self._fit) if self.zoom else 'whole scan'))
        out = sum(1 for s in self.tiffs if (self.scans.get(s) or {}).get('leave_out'))
        return facts + [Fact('scans', 'Scans', len(self.tiffs)), Fact('own', 'With settings', sum(1 for s in self.tiffs if s in self.scans)),
                        Fact('out', 'Left out', out), Fact('redo', 'To read again', len(self._redo), 'warn' if self._redo else None)]

    def hint(self):
        redo = 'The next pipeline run redoes %s: %s' % ('1 scan' if len(self._redo) == 1 else '%d scans' % len(self._redo),
                                                        spreads.compact(self._redo, list(self.tiffs))) if self._redo else ''
        if self.scans != self._saved:
            return 'Not saved yet (%s+S).%s' % (MOD_LABEL, '  ' + redo if redo else ''), 'warn'
        return redo or 'Scans without settings are processed as the project says', None

    # ------------------------------------------------------------------ construction
    def _build(self):
        top = ttk.Frame(self, padding=(18, 0, 14, 8))
        top.pack(fill='x')
        self.prev_btn, self.next_btn = page_buttons(top, self.go, 'scan')
        self.prev_btn.pack(side='left')
        self.next_btn.pack(side='left', padx=(2, 10))
        self.save_btn = ttk.Button(top, style='Accent.TButton', text='Save', command=self.save)
        self.save_btn.pack(side='right')
        self.revert_btn = ttk.Button(top, text='Revert', command=self.revert)
        self.revert_btn.pack(side='right', padx=6)
        self.claude_btn = ttk.Button(top, text='Claude Help!', command=self.claude_help)
        self.claude_btn.pack(side='right')
        self.head = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(side='left')
        self.pos_lbl = ttk.Label(top, text='', foreground=MUTED)
        self.pos_lbl.pack(side='left', padx=(10, 0))

        pan = ttk.PanedWindow(self, orient='horizontal')
        pan.pack(fill='both', expand=True, padx=(8, 0))
        lf = ttk.Frame(pan)
        pan.add(lf, weight=0)
        self.tree = ttk.Treeview(lf, columns=('settings',), selectmode='extended')
        self.tree.heading('#0', text='Scan')
        self.tree.heading('settings', text='Settings')
        self.tree.column('#0', width=74, stretch=False)
        self.tree.column('settings', width=88)
        self.tree.tag_configure('plain', foreground=MUTED)
        self.tree.tag_configure('set', foreground=TREE_FG)
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self.selected() != self._current and self._selected())

        mid = ttk.Frame(pan, padding=(8, 0, 4, 0))
        pan.add(mid, weight=1)
        self._build_tools(mid)
        cf = ttk.Frame(mid)
        cf.pack(fill='both', expand=True)
        cf.rowconfigure(0, weight=1)
        cf.columnconfigure(0, weight=1)
        c = self.canvas = tk.Canvas(cf, bg=CANVAS_BG, highlightthickness=0, cursor='crosshair', width=300, height=200)
        c.grid(row=0, column=0, sticky='nsew')
        ys = ttk.Scrollbar(cf, orient='vertical', command=c.yview)
        xs = ttk.Scrollbar(cf, orient='horizontal', command=c.xview)
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        c.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.zoomer = PageZoom(c, lambda: self._shown and self._geo and (self._drawn[1], self._at, self._scale), self._zoomed,
                               lambda: (self._fit, max(self._fit * 4, 1.5), self._fit))
        c.bind('<Configure>', lambda _e: self._draw())
        for k in ('<Delete>', '<BackSpace>'):
            c.bind(k, lambda _e: self._delete_area())
        c.bind('<%s-z>' % MOD, lambda _e: self._undo_area())
        c.bind('<ButtonPress-1>', self._press)
        c.bind('<B1-Motion>', self._move)
        c.bind('<ButtonRelease-1>', self._release)
        side = self.side = ScrollFrame(pan, width=296)
        pan.add(side, weight=0)
        p = ttk.Frame(side.inner, padding=(6, 0, 12, 10))
        p.pack(fill='both', expand=True)
        p.columnconfigure(1, weight=1)
        self._build_side(p)

    def _build_side(self, p):
        """The panel at the right: the scan, its pages, the selected area, what was found."""
        def title(r, text, above=16):
            ttk.Label(p, text=text, font=('TkDefaultFont', 12, 'bold')).grid(row=r, column=0, columnspan=2, sticky='w', pady=(above, 4))

        def choice(r, label, var, command, values=(), **kw):
            ttk.Label(p, text=label, foreground=MUTED).grid(row=r, column=0, sticky='w', padx=(0, 8))
            box = ttk.Combobox(p, textvariable=var, state='readonly', width=14, values=values, **kw)
            box.grid(row=r, column=1, sticky='we', pady=2)
            box.bind('<<ComboboxSelected>>', lambda _e: command())
            return box
        self.v_layout, self.v_picture, self.v_out = tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        title(0, 'This scan', 0)
        self.layout_box = choice(1, 'Page layout', self.v_layout, self._set_layout)
        self.picture_box = choice(2, 'Keep as picture', self.v_picture, self._set_picture)
        self.out_box = ttk.Checkbutton(p, text='Leave this scan out of the book', variable=self.v_out, command=self._set_out)
        self.out_box.grid(row=3, column=0, columnspan=2, sticky='w', pady=2)
        self.reset_btn = ttk.Button(p, text='As the project', command=self._reset)
        self.reset_btn.grid(row=4, column=0, columnspan=2, sticky='w', pady=(4, 0))

        title(5, 'Pages')
        t = ttk.Frame(p)
        t.grid(row=6, column=0, columnspan=2, sticky='we')
        self.v_tilt = {k: tk.StringVar() for k in S.SIDES}
        self.v_type = {k: tk.StringVar() for k in S.SIDES}
        self.tilt_rows, self.type_boxes = {}, {}
        for col, text in ((1, 'Page type'), (2, 'Straighten')):
            ttk.Label(t, text=text, foreground=MUTED).grid(row=0, column=col, sticky='w', padx=(8, 0))
        for i, side in enumerate(S.SIDES):
            lab = ttk.Label(t, text=SIDE_TEXT[side])
            e = ttk.Entry(t, textvariable=self.v_tilt[side], width=6)
            box = self.type_boxes[side] = ttk.Combobox(t, textvariable=self.v_type[side], state='readonly', width=8, values=list(TYPE_TEXT.values()))
            box.bind('<<ComboboxSelected>>', lambda _e, s=side: self._set_type(s))
            lab.grid(row=i + 1, column=0, sticky='w')
            box.grid(row=i + 1, column=1, sticky='w', padx=(8, 0), pady=1)
            e.grid(row=i + 1, column=2, sticky='w', padx=(8, 0), pady=1)
            e.bind('<Return>', lambda _e, s=side: self._set_tilt(s))
            e.bind('<FocusOut>', lambda _e, s=side: self._set_tilt(s))
            self.tilt_rows[side] = (lab, e)
        wrapped(ttk.Label(p, text='Degrees: empty is measured by the pipeline; a rough value is enough, it is adjusted; 0 leaves the page '
                                  'as it is.', foreground=MUTED, justify='left')).grid(row=7, column=0, columnspan=2, sticky='we', pady=(4, 0))

        title(8, 'Selected block')
        self.area_lbl = wrapped(ttk.Label(p, text='', justify='left'))
        self.area_lbl.grid(row=9, column=0, columnspan=2, sticky='we', pady=(0, 2))
        self.v_role, self.v_turn, self.v_face, self.v_invalid = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        self.role_box = choice(10, 'Kind', self.v_role, self._set_role, list(ROLE_TEXT.values()))
        self.turn_box = choice(11, 'Direction', self.v_turn, self._set_turn, list(TURN_TEXT.values()))
        self.face_box = choice(12, 'Font', self.v_face, self._set_face, list(FACE_TEXT.values()))
        self.invalid_box = ttk.Checkbutton(p, text='Invalid block: not part of the book', variable=self.v_invalid, command=self._set_invalid)
        self.invalid_box.grid(row=13, column=0, columnspan=2, sticky='w', pady=(4, 0))
        b = ttk.Frame(p)
        b.grid(row=14, column=0, columnspan=2, sticky='w', pady=(6, 0))
        self.read_btn = ttk.Button(b, text='Read now', command=self._read_now)
        self.del_btn = ttk.Button(b, text='Delete area', command=self._delete_area)
        self.undo_btn = ttk.Button(b, text='Undo', command=self._undo_area)
        for x in (self.read_btn, self.del_btn, self.undo_btn):
            x.pack(side='left', padx=(0, 6))

        title(15, 'Blocks')
        self.found_box = ttk.Checkbutton(p, text='Show what was found', variable=self.v_found, command=self._found_changed)
        self.found_box.grid(row=16, column=0, columnspan=2, sticky='w')
        self.v_strong = tk.BooleanVar(value=self.app.remembered('strong_blocks') is True)
        self.strong_box = ttk.Checkbutton(p, text='Strong markings, a colour for each kind', variable=self.v_strong, command=self._strong_changed)
        self.strong_box.grid(row=17, column=0, columnspan=2, sticky='w', pady=2)
        self.legend = ttk.Frame(p)
        rows = [(FOUND_COLORS[k], text) for k, text in LEGEND] + [(AREA_COLORS[k], text) for k, text in LEGEND_MARKED]
        for i, (color, text) in enumerate(rows):
            r, col = (i // 2, i % 2 * 2) if i < 6 else (i - 3, 0)               # the long names have a row of their own
            tk.Frame(self.legend, bg=color, width=18, height=4).grid(row=r, column=col, padx=(0, 6))
            ttk.Label(self.legend, text=text).grid(row=r, column=col + 1, columnspan=1 if i < 6 else 3, sticky='w', padx=(0, 12))
        self._show_legend()

    def _build_tools(self, mid):
        """Under the scan: what a drag does, the zoom, and in words what the tool does or what was read."""
        self.v_mode, self.v_found = tk.StringVar(value='tilt'), tk.BooleanVar(value=True)
        self.read_lbl = wrapped(ttk.Label(mid, text=MODE_HELP['tilt'], foreground=MUTED, justify='left'))
        self.read_lbl.pack(side='bottom', fill='x', pady=(0, 4))
        t = self.tools = ttk.Frame(mid)
        t.pack(side='bottom', fill='x', pady=(6, 4))
        self.mode_btns = {}
        for m, text in MODES:
            self.mode_btns[m] = ttk.Radiobutton(t, text=text, value=m, variable=self.v_mode, command=self._mode_changed)
            self.mode_btns[m].pack(side='left', padx=(0, 4))
        for b in reversed(zoom_buttons(t, lambda: self.zoomer.zoom_by(1 / STEP), lambda: self.zoomer.zoom_by(STEP), lambda: self.zoomer.zoom_to(None))):
            b.pack(side='right', padx=(2, 0))

    def _show_legend(self):
        on = self.v_found.get()
        self.strong_box.configure(state='normal' if on else 'disabled')
        if on and self.v_strong.get():
            self.legend.grid(row=18, column=0, columnspan=2, sticky='w', pady=(6, 0))
        else:
            self.legend.grid_remove()

    def _found_changed(self):
        self._show_legend()
        if not self.v_found.get():
            self._block = None
        self._draw()

    def _strong_changed(self):
        self._found_changed()
        try:
            self.app.remember(strong_blocks=self.v_strong.get())
        except OSError:                                                    # the tick still holds for this window
            pass

    def _class_of(self, stem, area):
        if self._final is None:
            try:
                self._final = A.final_blocks(self.project.load_document()[0])
            except (ProjectError, KeyError, TypeError):                    # not finished yet: what the scan's stages say
                self._final = {}
        return A.block_class(area, self._final.get((stem, area['id'])))

    def _as_project(self):
        return 'as the project (%s)' % LAYOUT_TEXT[self.default]

    # ------------------------------------------------------------------ the list
    def _row(self, stem):
        s = self.scans.get(stem)
        text = S.describe(s)
        if not (s or {}).get('layout') and not (s or {}).get('leave_out'):
            made = S.made_layout(self._stage_dir(stem))        # read with another layout before settings were noted
            if made and made != self.default:
                text = ', '.join(x for x in ('(read as %s)' % LAYOUT_TEXT[made], text) if x)
        self.tree.item(stem, text=stem, values=(text,), tags=('set' if s else 'plain',))

    def _stage_dir(self, stem):
        b = self.project.book_dir() / 'stages'
        return b if len(self.tiffs) == 1 else b / stem

    def selected(self):
        return [s for s in self.tree.selection()]

    def _selected(self):
        self._commit_tilt()
        self._area = self._block = self._shown = None
        self._current = self.selected()
        self.read_lbl.configure(text=self._help(), foreground=MUTED)
        self._fill()
        self._load()

    def _neighbour(self, step):
        """The scan before the first or after the last selected one, or None."""
        stems = list(self.tiffs)
        at = [stems.index(s) for s in self._current]
        i = (min(at) if step < 0 else max(at)) + step if at else 0
        return stems[i] if 0 <= i < len(stems) else None

    def go(self, step):
        """Show the previous (-1) or next (1) scan; zoom and marking tool stay.  Not past degrees that are no number."""
        stem = self._neighbour(step)
        if stem is None or not self._commit_tilt():
            return
        self.tree.selection_set(stem)
        self.tree.see(stem)
        self._selected()

    def layout_of(self, stem):
        return (self.scans.get(stem) or {}).get('layout') or self.default

    # ------------------------------------------------------------------ the controls
    def _fill(self):
        """Show the settings of the selected scans (``MIXED`` where they differ)."""
        sel = self._current
        get = lambda k: {(self.scans.get(s) or {}).get(k) or '' for s in sel}
        n = len(sel)
        self.head.configure(text='' if not n else sel[0] if n == 1 else '%d scans' % n)
        self.pos_lbl.configure(text='scan %d of %d' % (list(self.tiffs).index(sel[0]) + 1, len(self.tiffs)) if n == 1 else '')
        for b, step in ((self.prev_btn, -1), (self.next_btn, 1)):
            b.configure(state='normal' if self._neighbour(step) else 'disabled')
        on = 'readonly' if n else 'disabled'
        lay, pic, out = get('layout'), get('picture'), get('leave_out')
        self.v_layout.set('' if not n else MIXED if len(lay) > 1 else LAYOUT_TEXT.get(next(iter(lay)), self._as_project()))
        spread = n and all(self.layout_of(s) == 'spread' for s in sel)
        self.picture_box.configure(values=[PICTURE_TEXT[k] for k in ('', 'all') + (('left', 'right') if spread else ())])
        self.v_picture.set('' if not n else MIXED if len(pic) > 1 else PICTURE_TEXT[next(iter(pic))])
        self.v_out.set(out == {True})
        gone = out == {True}
        for w in (self.layout_box, self.picture_box):
            w.configure(state='disabled' if gone else on)
        self.out_box.configure(state='normal' if n else 'disabled')
        self.reset_btn.configure(state='normal' if any(s in self.scans for s in sel) else 'disabled')
        sides = S.sides_of(self.layout_of(sel[0])) if n == 1 else ()
        alike = {S.sides_of(self.layout_of(s)) for s in sel}
        shown = next(iter(alike)) if len(alike) == 1 else ('P',)          # a page type can be set for many scans at once
        for side, (lab, e) in self.tilt_rows.items():
            show, box = side in shown, self.type_boxes[side]
            types = {((self.scans.get(s) or {}).get('page_type') or {}).get(side, '') for s in sel}
            self.v_type[side].set('' if len(alike) != 1 else MIXED if len(types) > 1 else TYPE_TEXT[next(iter(types))])
            free = len(alike) == 1 and show and not gone and not any(S.picture_of(self.scans.get(s), side) for s in sel)
            box.configure(state='readonly' if free else 'disabled')
            for w in (lab, box, e):
                w.grid() if show else w.grid_remove()
            e.configure(state='normal' if side in sides and not gone else 'disabled')
            v = (self.scans.get(sel[0], {}).get('straighten') or {}).get(side) if n == 1 else None
            self.v_tilt[side].set('' if v is None else '%g' % v)
        self._fill_area()
        self._count_redo()
        self.say('')

    def _count_redo(self):
        self._redo = [s for s in self.tiffs if not (self.scans.get(s) or {}).get('leave_out')
                      and (self._stage_dir(s) / 's3' / 'page_structure_stage3.json').exists()
                      and S.changed(self._stage_dir(s), self.scans.get(s), self.default)]

    def _tell(self, text, level=None):
        """The answer to something asked for: in the foot, and in full below the scan."""
        self.read_lbl.configure(text=text, foreground=STATUS_COLORS[level] if level else FG)
        self.say(text, level)

    def _change(self, key, value, stems=None):
        """Set (``value`` empty: remove) one setting of the selected scans."""
        for stem in (self._current if stems is None else stems):
            s = dict(self.scans.get(stem) or {})
            s.pop(key, None)
            if value:
                s[key] = value
            if key == 'layout' and (s.get('layout') or self.default) != 'spread' and s.get('picture'):
                s['picture'] = 'all'                   # the half of a spread is no choice for a single page
            if s:
                self.scans[stem] = s
            else:
                self.scans.pop(stem, None)
            self._row(stem)

    def _set_layout(self):
        self._change('layout', {v: k for k, v in LAYOUT_TEXT.items()}.get(self.v_layout.get(), ''))
        self._refresh()

    def _set_picture(self):
        self._change('picture', {v: k for k, v in PICTURE_TEXT.items()}.get(self.v_picture.get(), ''))
        self._refresh()

    def _set_out(self):
        self._change('leave_out', self.v_out.get())
        self._refresh()

    def _reset(self):
        if len(self._current) == 1:
            self._remember()
        self._area = None
        for s in self._current:
            self.scans.pop(s, None)
            self._row(s)
        self._refresh()

    def _refresh(self):
        self._fill()
        self._draw()

    def _set_type(self, side):
        value = {v: k for k, v in TYPE_TEXT.items()}.get(self.v_type[side].get())
        if value is None:
            return
        if len(self._current) == 1:
            self._remember()
        for stem in self._current:
            types = dict((self.scans.get(stem) or {}).get('page_type') or {})
            types.pop(side, None)
            self._change('page_type', dict(types, **{side: value}) if value else types, [stem])
        self._refresh()
        self._mode_changed()

    def _type_at(self, box):
        """The page type set for the page an area lies on."""
        types = (self.scans.get(self._shown[0]) or {}).get('page_type') or {}
        side = next(k for k in S.sides_of(self.layout_of(self._shown[0])) if self._on_side({'box': box}, k, self._shown[2]))
        return types.get(side, '')

    def _help(self):
        """What the chosen tool does, on the pages of the scan selected."""
        types = (self.scans.get(self._current[0]) or {}).get('page_type') or {} if len(self._current) == 1 else {}
        return CONTENTS_HELP if self.v_mode.get() == 'text' and 'contents' in types.values() else MODE_HELP[self.v_mode.get()]

    def _set_tilt(self, side):
        """Take the degrees from the entry.  -> False when they are not usable (said in the note)."""
        cur = getattr(self, '_current', []) if self.winfo_exists() else []
        if len(cur) != 1 or side not in S.sides_of(self.layout_of(cur[0])):
            return True
        stem, text = cur[0], self.v_tilt[side].get().strip().replace(',', '.').rstrip('°').strip()
        tilt = dict((self.scans.get(stem) or {}).get('straighten') or {})
        old = dict(tilt)
        if text:
            try:
                tilt.update(S.check({'straighten': {side: text}})['straighten'])
            except S.ScanSettingsError as e:
                self.say(str(e), 'fail')
                return False
        else:
            tilt.pop(side, None)
        if tilt != old:
            self._change('straighten', tilt)
            self._refresh()
        return True

    def _commit_tilt(self):
        return all([self._set_tilt(s) for s in S.SIDES])

    # ------------------------------------------------------------------ marked areas
    def _areas(self):
        return (self.scans.get(self._shown[0]) or {}).get('areas') or [] if self._shown else []

    def _mode_changed(self):
        self.read_lbl.configure(text=self._help(), foreground=MUTED)

    def _blocks(self):
        """What the program found on the scan shown, without what an area speaks for already and pages kept as pictures."""
        if not self._shown or not self.v_found.get():
            return []
        stem, s = self._shown[0], self.scans.get(self._shown[0]) or {}
        if s.get('leave_out') or s.get('picture') == 'all':
            return []
        if stem not in self._found:
            self._found[stem] = A.found(self._stage_dir(stem))
        sides, items = S.sides_of(self.layout_of(stem)), s.get('areas') or []
        return [b for b in self._found[stem] if not A.covered(b, items)
                and not any(S.picture_of(s, k) and self._on_side(b, k, self._shown[2]) for k in sides)]

    def _kind_of(self, block):
        """The role an area needs to be what the found ``block`` is now ('' when the program should decide)."""
        cls = self._class_of(self._shown[0], block)
        if cls == 'text':
            return 'paragraph' if block['type'] == 'paragraph' else ''
        return cls if cls in A.ALL_ROLES else ''

    def _as_area(self, block):
        """The found ``block`` as an area with the settings it has now."""
        a = A.from_found(block, [b['box'] for b in self._found.get(self._shown[0], []) if b is not block] + [x['box'] for x in self._areas()])
        if a['kind'] == 'text':
            a.update({k: v for k, v in (('role', self._kind_of(block)), ('turn', block.get('turn'))) if v})
        return a

    def _chosen(self):
        """The selected block as an area: one marked by hand, or what a found one would become; or None."""
        if self._area is not None and self._area < len(self._areas()):
            return self._areas()[self._area]
        return self._as_area(self._block) if self._block is not None and self._shown else None

    def _what(self, a):
        """The line above the settings: which block this is."""
        items = self._areas()
        if self._area is not None:
            return 'Area %d of %d: %s' % (self._area + 1, len(items), 'invalid' if a.get('invalid') else a['kind'])
        if self._block is not None:
            n, conf = len(self._block.get('lines') or []), self._block.get('confidence')
            said = ['%d line%s' % (n, '' if n == 1 else 's')] if n else []
            return 'Found by the program: %s' % ', '.join([CLASS_TEXT[self._class_of(self._shown[0], self._block)]] + said + (
                ['read %d%% sure' % round(conf)] if conf is not None else []))
        valid, invalid = A.split(items)
        n = [sum(x['kind'] == k for x in valid) for k in A.KINDS]
        return '%d text, %d picture area%s%s' % (n[0], n[1], '' if n[1] == 1 else 's', ', %d invalid' % len(invalid) if invalid else '') if items else \
            'Click a block on the scan' if self._blocks() else 'No areas marked'

    def _fill_area(self):
        if self._area is not None and self._area >= len(self._areas()):
            self._area = None
        if self._area is not None or not self._shown or self._block is not None and not any(b is self._block for b in self._blocks()):
            self._block = None
        a = self._chosen()
        self.area_lbl.configure(text=self._what(a))
        invalid = a is not None and bool(a.get('invalid'))
        text = a is not None and a['kind'] == 'text'
        type_ = (self._type_at(a['box']) or ('contents' if self._in_contents(self._block) else 'text')) if a else 'text'
        self.v_role.set('' if not a else PICTURE_KIND if not text else CLASS_TEXT['out'] if self._block is not None and
                        self._class_of(self._shown[0], self._block) == 'out' else ROLE_TEXT[a.get('role') or ''])
        self.role_box.configure(state='readonly' if a and not invalid else 'disabled',
                                values=[ROLE_TEXT[r] for r in ('',) + tuple(A.PAGE_TYPES[type_])] + [PICTURE_KIND] if a else [])
        self.v_turn.set(TURN_TEXT[a.get('turn') or ''] if text else '')
        self.turn_box.configure(state='readonly' if text and not invalid else 'disabled')
        alone = text and not invalid and not (type_ == 'contents' and (a.get('role') or '') in ('', 'entry', 'heading'))
        self.v_face.set(FACE_TEXT[a.get('face') or ''] if text else '')              # entries are read with their whole table
        self.face_box.configure(state='readonly' if alone else 'disabled')
        self.v_invalid.set(invalid)
        self.invalid_box.configure(state='normal' if a else 'disabled')
        self.read_btn.configure(state='normal' if text and not invalid else 'disabled')
        self.del_btn.configure(state='normal' if self._area is not None else 'disabled')
        self.claude_btn.configure(state='normal' if self._shown and not self._asking and self._pages_to_ask() else 'disabled')
        self.undo_btn.configure(state='normal' if self._undo and self._current == [self._undo[-1][0]] else 'disabled')

    def _remember(self):
        self._undo.append((self._current[0], copy.deepcopy(self.scans.get(self._current[0]))))

    def _undo_area(self):
        if not self._undo or self._current != [self._undo[-1][0]]:
            return
        stem, s = self._undo.pop()
        if s:
            self.scans[stem] = s
        else:
            self.scans.pop(stem, None)
        self._area = None
        self._row(stem)
        self._refresh()

    def _set_areas(self, items, select=None):
        self._remember()
        self._area, self._block = select, None
        self._change('areas', items)
        self._refresh()

    def _in_contents(self, block):
        """Whether a found block is an entry of a table of contents the program recognised by itself."""
        return bool(block) and block['type'] == 'contents_entry' and not self._type_at(block['box'])

    def _alter(self, change):
        """``change(area)`` for the selected block.  One the program found becomes an area with what it is now, and the change."""
        items = copy.deepcopy(self._areas())
        if self._area is not None:
            change(items[self._area])
            items[self._area].pop('found', None)
            self._set_areas(items, self._area)
        elif self._block is not None:
            block, new = self._block, self._as_area(self._block)
            change(new)
            items = A.add(items, new)
            self._set_areas(items, len(items) - 1)
            if self._in_contents(block) and new['kind'] == 'text':
                self._type_contents(block)

    def _type_contents(self, block):
        """An area on a table of contents stays part of it only when the page is set to be one."""
        side = next(k for k in S.sides_of(self.layout_of(self._shown[0])) if self._on_side(block, k, self._shown[2]))
        self._change('page_type', dict((self.scans.get(self._shown[0]) or {}).get('page_type') or {}, **{side: 'contents'}))
        self._refresh()
        self._tell('The page type was set to contents as well, so that the block stays in its table.')

    def _set_key(self, key, value):
        self._alter(lambda a: a.update({key: value}) if value else a.pop(key, None))

    def _set_role(self):
        said = self.v_role.get()
        role = {v: k for k, v in ROLE_TEXT.items()}.get(said, '')

        def change(a):
            a['kind'] = 'picture' if said == PICTURE_KIND else 'text'
            a.pop('role', None)
            if said == PICTURE_KIND:
                a.pop('turn', None)
                a.pop('face', None)
            elif role:
                a['role'] = role
        self._alter(change)

    def _set_turn(self):
        self._set_key('turn', {v: k for k, v in TURN_TEXT.items()}[self.v_turn.get()])

    def _set_face(self):
        self._set_key('face', {v: k for k, v in FACE_TEXT.items()}[self.v_face.get()])

    def _set_invalid(self):
        """The tick: the book does without the selected block.  Without it an area is what it was, a found block is found again."""
        items = copy.deepcopy(self._areas())
        if self._area is not None:
            a = items[self._area]
            if self.v_invalid.get():
                a['invalid'] = True
            elif a.get('found'):
                del items[self._area]
                self._set_areas(items)
                return
            else:
                a.pop('invalid', None)
            self._set_areas(items, self._area)
        elif self._block is not None:
            self._set_areas(items + [dict(A.from_found(self._block, [b['box'] for b in self._blocks() if b is not self._block]), invalid=True, found=True)],
                            len(items))

    def _delete_area(self):
        if self._area is not None:
            self._set_areas([a for i, a in enumerate(self._areas()) if i != self._area])

    def _tilt(self, side):
        return ((self.scans.get(self._shown[0]) or {}).get('straighten') or {}).get(side) or 0

    def _to_screen(self, box):
        """A box of the scan (fractions) on the canvas: (side, x1, y1, x2, y2), or None."""
        fold = self._shown[2]
        mid = (box[0] + box[2]) / 2
        for side, gx, gy, w, h in self._geo:
            lo, hi = {'L': (0, fold), 'R': (fold, 1)}.get(side, (0, 1))
            if lo <= mid <= hi:
                bw, bh = (box[2] - box[0]) / (hi - lo) * w, (box[3] - box[1]) * h
                cx, cy = turned((mid - lo) / (hi - lo) * w, (box[1] + box[3]) / 2 * h, w, h, self._tilt(side))
                return side, gx + cx - bw / 2, gy + cy - bh / 2, gx + cx + bw / 2, gy + cy + bh / 2
        return None

    def _to_scan(self, side, x1, y1, x2, y2):
        """The opposite: a rectangle on a page of the canvas as a box of the scan, cut at the page's edges."""
        gx, gy, w, h = next(g[1:] for g in self._geo if g[0] == side)
        return page_to_scan(side, self._shown[2], w, h, self._tilt(side), x1 - gx, y1 - gy, x2 - gx, y2 - gy)

    def _add_area(self, side, x1, y1, x2, y2):
        if S.picture_of(self.scans.get(self._shown[0]), side):
            self.say('This page is kept as a picture: areas on it have no effect.', 'warn')
            return
        box = self._to_scan(side, x1, y1, x2, y2)
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        old = self._areas()
        items = A.add(old, {'kind': self.v_mode.get(), 'box': box})
        self._set_areas(items, len(items) - 1)
        gone = len(old) + 1 - len(items)
        self._tell('%d older area%s crossed the new one and %s replaced (Undo brings %s back).' % (
            gone, '' if gone == 1 else 's', 'was' if gone == 1 else 'were', 'it' if gone == 1 else 'them')) if gone else self._mode_changed()

    # ------------------------------------------------------------------ Claude looks at the scan (claude_areas.py)
    def _pages_to_ask(self):
        """The pages of the scan shown that are read at all."""
        s = self.scans.get(self._shown[0]) or {}
        return [] if s.get('leave_out') else [k for k in S.sides_of(self.layout_of(self._shown[0])) if not S.picture_of(s, k)]

    def _on_side(self, area, side, fold):
        mid = (area['box'][0] + area['box'][2]) / 2
        return side == 'P' or (side == 'L') == (mid < fold)

    def claude_help(self):
        """Straighten the pages of the scan shown and let Claude suggest their areas; they become marked areas, not stored yet."""
        if self._asking or not self._shown or not self._commit_tilt():
            return
        stem, im, fold = self._shown
        sides = self._pages_to_ask()
        old = [a for a in A.split(self._areas())[0] if any(self._on_side(a, k, fold) for k in sides)]
        if not sides or old and not messagebox.askyesno(
                'Claude Help!', 'This scan has %d marked area%s. Replace %s with what Claude suggests?\n\nUndo brings %s back.' % (
                    len(old), '' if len(old) == 1 else 's', *(('it', 'it') if len(old) == 1 else ('them', 'them'))), parent=self):
            return
        sent = copy.deepcopy(self.scans.get(stem) or {})
        layout = self.layout_of(stem)
        pages = [(k, p) for k, p in page_parts(im, fold, layout == 'spread') if k in sides]
        t = self.project.translation
        model = str(t.get('model') or '').strip() if t.get('provider') == 'claude-code' else ''
        timeout = float(t.get('timeout') or 600)
        self._asking = True
        self.claude_btn.configure(state='disabled', text='Claude looks\u2026')
        self._tell('%s was sent to Claude; the answer usually takes a few seconds.' % stem)

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(2) as ex:
                return list(ex.map(lambda p: claude_areas.suggest(p[1], (sent.get('straighten') or {}).get(p[0]), model, timeout), pages))

        def done(res, err):
            if not self.winfo_exists():
                return
            self._asking = False
            self.claude_btn.configure(text='Claude Help!')
            self._fill_area()
            self._claude_answer(stem, fold, layout, sent, pages, res, err)
        run_async(self.app, work, done)

    def _claude_answer(self, stem, fold, layout, sent, pages, res, err):
        if err:
            self._tell('Claude Help! did not work: %s' % err, 'fail')
            return
        if (self.scans.get(stem) or {}) != sent or self.layout_of(stem) != layout:
            self._tell('Claude\u2019s answer for %s was dropped: its settings were changed meanwhile.' % stem, 'warn')
            return
        new = copy.deepcopy(sent)
        tilt, types = dict(new.get('straighten') or {}), dict(new.get('page_type') or {})
        items = [a for a in new.get('areas') or [] if a.get('invalid') or not any(self._on_side(a, k, fold) for k, _ in pages)]
        invalid = A.split(items)[1]                # what a human took out of the book stays out
        said, count = [], {'text': 0, 'picture': 0}
        for (side, part), r in zip(pages, res):
            where = '' if side == 'P' else SIDE_TEXT[side].lower() + ' '
            if r['tilt'] is not None:
                tilt[side] = r['tilt']
                said.append('%sstraightened by %g\u00b0' % (where, r['tilt']))
            found = [a for a in r['areas'] if a['kind'] == 'picture' or types.get(side) != 'contents']      # a type set by hand stays
            if side not in types and (r['page'] == 'contents' or found and r['page'] not in claude_areas.LISTS):
                types[side] = 'contents' if r['page'] == 'contents' else 'text'
                said.append('%spage type: %s' % (where, types[side]))
            if types.get(side) == 'contents':
                said.append('%sthe program divides the contents into entries; mark only those it gets wrong' % (where and where + '\u2013 '))
            elif r['page'] in claude_areas.LISTS:
                said.append('%sis %s; it is read as ordinary text%s' % (where or 'this ', 'an index' if r['page'] == 'index' else 'a table of contents',
                                                                        ' for now' if r['page'] == 'index' else ', as set'))
            elif not found:
                said.append('%snothing to mark' % where)
            w, h = part.size
            for a in found:
                b = a['box']
                b = page_to_scan(side, fold, w, h, tilt.get(side) or 0, b[0] * w, b[1] * h, b[2] * w, b[3] * h)
                if b[2] > b[0] and b[3] > b[1] and not any(A.part_in(b, x['box']) >= A.SAME for x in invalid):
                    items.append(dict(a, box=b))
                    count[a['kind']] += 1
        for key, value in (('straighten', tilt), ('page_type', types), ('areas', items)):
            new.pop(key, None)
            if value:
                new[key] = value
        if new != sent:
            self._undo.append((stem, sent))
            if new:
                self.scans[stem] = new
            else:
                self.scans.pop(stem, None)
            self._row(stem)
        if self._current == [stem]:
            self._area = None
            self._fill()
            self._draw()
        self._tell('%s: %s. %s' % (
            stem, '; '.join((['Claude suggests %d text and %d picture area%s' % (count['text'], count['picture'], '' if count['picture'] == 1 else 's')]
                             if any(count.values()) else []) + said),
            'Check it; nothing is stored before Save, Undo takes all of it back.' if new != sent else 'Nothing was changed.'))

    def _lang(self):
        """The OCR language of the book: the project's, or what the pipeline found."""
        lang = self.project.params['lang']
        if lang == 'auto':
            try:
                lang = json.loads((self.project.book_dir() / 'stages' / 'typeface.json').read_text(encoding='utf-8'))['lang']
            except (OSError, ValueError, KeyError, TypeError):
                lang = 'deu'
        return lang

    def _read_now(self):
        """Read the selected text area as the pipeline will, and show the text; nothing is changed."""
        area = self._chosen()
        if area is None or area['kind'] != 'text' or area.get('invalid'):
            return
        stem, area, fold = self._shown[0], dict(area), self._shown[2]
        s = self.scans.get(stem) or {}
        mid = (area['box'][0] + area['box'][2]) / 2
        side = ('L' if mid < fold else 'R') if self.layout_of(stem) == 'spread' else 'P'
        lang, scale = self._lang(), float(self.project.params['ocr_scale'])
        self.read_btn.configure(state='disabled')
        self._tell('Reading\u2026')

        def done(lines, err):
            if not self.winfo_exists():
                return
            self._fill_area()
            if self._current != [stem] or self._chosen() != area:
                return                                      # another area is selected by now, or this one was changed
            if err:
                self._tell('Cannot read it: %s' % err, 'fail')
            elif not lines:
                self._tell('Nothing could be read here. Try a slightly larger area.', 'warn')
            else:
                conf = sum(l['confidence'] for l in lines) / len(lines)
                turn = lines[0].get('turn')
                self._tell('Read (%d line%s%s, confidence %d%%): %s' % (
                    len(lines), '' if len(lines) == 1 else 's', ' running %s the page' % turn if turn else '', conf, ' / '.join(l['text'] for l in lines)))
        run_async(self, lambda: A.read_now(self.tiffs[stem], area, lang, (s.get('straighten') or {}).get(side),
                                           self._stage_dir(stem), scale), done)

    # ------------------------------------------------------------------ the preview
    def _zoomed(self, scale):
        self.zoom = scale
        self._draw()
        self.app.refresh_foot()

    def _load(self):
        stem = self._current[0] if len(self._current) == 1 else None
        if stem is None:
            self._shown = None
            self._draw()
            return
        if stem in self._cache:
            self._shown = (stem,) + self._cache[stem]
            self._draw()
            self._read_ahead()
            return
        self._shown = None
        self._draw('Loading…')
        if self._loading:                         # one scan at a time; the last one selected is loaded next
            return
        self._fetch(stem)

    def _read_ahead(self):
        """Load the next scan while the present one is looked at."""
        stem = self._neighbour(1) if len(self._current) == 1 else None
        if stem and stem not in self._cache and not self._loading:
            self._fetch(stem)

    def _fetch(self, stem):
        self._loading = stem

        def done(res, err):
            if not self.winfo_exists():
                return
            self._loading = None
            if err is None:
                if len(self._cache) > 5:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[stem] = res
            if self._current == [stem]:
                if err:
                    self._draw('Cannot read %s: %s' % (self.tiffs[stem].name, err))
                    return
                self._shown = (stem,) + res
                self._draw()
                self._read_ahead()
            elif len(self._current) == 1 and self._shown is None:
                self._load()
        run_async(self, lambda: read_preview(self.tiffs[stem]), done)

    def _draw(self, message=None):
        """The pages of the scan side by side, straightened as set."""
        release_pending_images()
        self._fill_area()
        c = self.canvas
        c.delete('all')
        self._geo = []
        W, H = c.winfo_width(), c.winfo_height()
        if self._shown is None or W < 40 or H < 40:
            c.configure(scrollregion=(0, 0, W, H))
            c.create_text(W // 2, H // 2, fill=MUTED, width=max(100, W - 40),
                          text=message or ('Select one scan to see it.' if len(self._current) != 1 else ''))
            return
        stem, im, fold = self._shown
        s = self.scans.get(stem) or {}
        spread = self.layout_of(stem) == 'spread'
        gap = 6 if spread else 0
        self._fit = max(0.01, min((W - 16 - gap) / im.width, (H - 30) / im.height))
        k = self._scale = self._fit if self.zoom is None else max(self.zoom, self._fit)
        tilts = {side: (s.get('straighten') or {}).get(side) or 0 for side in S.SIDES}
        key = stem, spread, tilts, k
        if self._drawn is None or self._drawn[0] != key:
            parts, x = [], 0
            for side, part in page_parts(im, fold, spread):
                part = part.resize((max(1, int(part.width * k)), max(1, int(part.height * k))), Image.LANCZOS)
                if tilts[side]:
                    part = part.rotate(tilts[side], Image.BICUBIC, fillcolor=part.getpixel((part.width // 2, part.height // 2)))
                parts.append((side, x, part))
                x += part.width + gap
            pic = Image.new('RGB', (x - gap, parts[0][2].height), CANVAS_BG)
            for _side, x, part in parts:
                pic.paste(part, (x, 0))
            self._drawn = key, pic, SafePhoto(pic, master=self), [(side, x, part.width) for side, x, part in parts]
        pic, photo, sides = self._drawn[1:]
        ox, oy = self._at = max(8, (W - pic.width) // 2), max(4, (H - 26 - pic.height) // 2)
        c.configure(scrollregion=(0, 0, max(W, pic.width + 16), max(H, pic.height + 30)))
        c.create_image(ox, oy, image=photo, anchor='nw')
        for side, x, width in sides:
            x += ox
            self._geo.append((side, x, oy, width, pic.height))
            what = 'left out' if s.get('leave_out') else 'picture' if S.picture_of(s, side) else ''
            if what:
                c.create_rectangle(x + 1, oy + 1, x + width - 1, oy + pic.height - 1, outline=SELECT_OUTLINE, width=2)
            c.create_text(x + width / 2, oy + pic.height + 12, fill=FG if what else MUTED,
                          text=' \u00b7 '.join(t for t in (SIDE_TEXT[side], what) if t))
        self.zoomer.settle(self._at, pic.size)
        self._draw_areas(stem, s)

    def _draw_areas(self, stem, s):
        c = self.canvas
        if s.get('leave_out') or s.get('picture') == 'all':
            return
        if self.v_found.get():
            for a in self._blocks():
                b = self._to_screen(a['box'])
                if b and a is self._block:
                    c.create_rectangle(b[1] - 3, b[2] - 3, b[3] + 3, b[4] + 3, outline=SELECT_OUTLINE, width=3, tags='found')
                elif b and self.v_strong.get():
                    c.create_rectangle(b[1] - 3, b[2] - 3, b[3] + 3, b[4] + 3, outline=FOUND_COLORS[self._class_of(stem, a)], width=2,
                                       tags='found')         # a little outside: a line of small print stays readable
                elif b:
                    c.create_rectangle(*b[1:], outline=AREA_COLORS['picture'] if a['kind'] == 'picture' else BLOCK_OUTLINE,
                                       dash=(3, 3), tags='found')
        for i, a in enumerate(s.get('areas') or []):
            b = self._to_screen(a['box'])
            if b:
                on, what = i == self._area, 'invalid' if a.get('invalid') else a['kind']
                color = AREA_COLORS[what]
                c.create_rectangle(*b[1:], outline=SELECT_OUTLINE if on else color, width=3 if on else 2, tags='area')
                if what == 'invalid':                          # crossed out
                    c.create_line(b[1], b[2], b[3], b[4], fill=color, tags='area')
                    c.create_line(b[1], b[4], b[3], b[2], fill=color, tags='area')
                c.create_text(b[1] + 3, b[2] - 2, anchor='sw', fill=color, tags='area',
                              text=(a.get('role') or 'text') + {'up': ' \u2191', 'down': ' \u2193'}.get(a.get('turn'), '') if what == 'text' else what)

    def _side_at(self, x, y):
        for side, gx, gy, w, h in self._geo:
            if gx <= x <= gx + w and gy <= y <= gy + h:
                return side
        return None

    def _press(self, e):
        self._drag = None
        self.canvas.focus_set()                    # a number typed before is taken
        if self._shown and not (self.scans.get(self._shown[0]) or {}).get('leave_out'):
            x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
            side = self._side_at(x, y)
            if side:
                self._drag = (side, x, y)

    def _move(self, e):
        self.canvas.delete('measure')
        if self._drag:
            draw = self.canvas.create_line if self.v_mode.get() == 'tilt' else self.canvas.create_rectangle
            draw(self._drag[1], self._drag[2], self.canvas.canvasx(e.x), self.canvas.canvasy(e.y), width=2, tags='measure',
                 **{'fill' if self.v_mode.get() == 'tilt' else 'outline': SELECT_OUTLINE})

    def _pick(self, x, y):
        """Select the smallest block at a place of the canvas: the text on a picture, not the picture; an area before a found block."""
        hit = [(i, None, a['box']) for i, a in reversed(list(enumerate(self._areas())))] + [(None, b, b['box']) for b in self._blocks()]
        hit = [h for h in hit for b in [self._to_screen(h[2])] if b and b[1] <= x <= b[3] and b[2] <= y <= b[4]]
        size = lambda h: (h[2][2] - h[2][0]) * (h[2][3] - h[2][1])
        self._area, self._block, _ = min(hit, key=size) if hit else (None, None, None)
        self._refresh()
        lines = self._block.get('lines') if self._block is not None else None
        self.read_lbl.configure(text='Read: %s' % _short(' / '.join(lines)) if lines else self._help(), foreground=FG if lines else MUTED)

    def _release(self, e):
        self.canvas.delete('measure')
        d, self._drag = self._drag, None
        if not d or not self._shown:
            return
        side, x, y = d
        ex, ey = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        if abs(ex - x) < CLICK and abs(ey - y) < CLICK:             # a click selects what is under it
            self._pick(x, y)
            return
        if self.v_mode.get() != 'tilt':
            if abs(ex - x) >= CLICK and abs(ey - y) >= CLICK:
                self._add_area(side, x, y, ex, ey)
            return
        if abs(ex - x) < MIN_LINE:
            return
        stem = self._shown[0]
        old = dict((self.scans.get(stem) or {}).get('straighten') or {})
        new = (old.get(side) or 0) + tilt_of(x, y, ex, ey)       # the page on the screen is straightened by the old value
        if abs(new) > S.MAX_TILT:
            self.say('That line is too steep for a line of text (up to %g°).' % S.MAX_TILT, 'warn')
            return
        self._change('straighten', dict(old, **{side: round(new, 2)}))
        self._refresh()

    # ------------------------------------------------------------------ end
    def unsaved(self):
        """Whether something is set here that is not in project.json (a number just typed counts, also an unusable one)."""
        return not self._commit_tilt() or self.scans != self._saved

    def save(self):
        """Store the settings in project.json.  -> False when that is not possible (said to the user)."""
        if not self._commit_tilt():
            return False
        gone = [s for s in self.tiffs if (self.scans.get(s) or {}).get('leave_out')]
        if self.tiffs and len(gone) == len(self.tiffs):
            messagebox.showerror('Scan settings', 'Every scan is left out: nothing would be left of the book.', parent=self)
            return False
        try:
            self.project.set_scans(self.scans)
        except (ProjectError, OSError) as e:
            messagebox.showerror('Scan settings', str(e), parent=self)
            return False
        self._saved = copy.deepcopy(self.scans)
        self._count_redo()
        self.say('')
        if self.on_done:
            self.on_done()
        return True

    def revert(self):
        """Back to the settings that are stored."""
        if not self.unsaved():
            return
        if not messagebox.askyesno('Revert', 'Drop all changes of the scan settings and marked areas since the last Save?', icon='warning', parent=self):
            return
        self.scans, self._undo, self._area = copy.deepcopy(self._saved), [], None
        for stem in self.tiffs:
            self._row(stem)
        self._refresh()

    def leave(self):
        """-> False when the user stays because of changes that are not saved."""
        if not self.unsaved():
            return True
        a = messagebox.askyesnocancel(
            'Unsaved changes', 'The scan settings and marked areas have changes that are not saved.\n\nSave them?\n\n'
                               'No discards them, Cancel goes back to the scan settings.', icon='warning', parent=self)
        return a is not None and (not a or self.save())
