"""The scan settings window: what is different about single scans of the book (``scan_settings.py``).

The list has all scans of the input folder, also those left out; the settings shown belong to the selected scans and are
changed for all of them at once.  The preview shows where a spread is divided, the straightened page, and which pages stay
pictures.  Dragging on it measures the tilt along a line of text, or marks an area as text or as a picture (``areas.py``);
thin dashed outlines are what the program found by itself; with *Strong markings* they are solid, one colour for each
kind of block, with a legend.  Nothing is stored before OK.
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
from gui_widgets import (AREA_COLORS, BLOCK_OUTLINE, CANVAS_BG, FG, FOUND_COLORS, MOD, MUTED, SELECT_OUTLINE, STATUS_COLORS, TREE_FG, SafePhoto,
                         bind_wheel, release_pending_images, run_async)
from project import ProjectError, tiffs_in

LAYOUT_TEXT = {'spread': 'spread', 'page': 'single page', 'crop': 'crop'}
PICTURE_TEXT = {'': 'no: read the text', 'all': 'yes, the whole scan', 'left': 'the left page', 'right': 'the right page'}
SIDE_TEXT = {'L': 'Left page', 'R': 'Right page', 'P': 'Page'}
MIXED = '(different)'
TYPE_TEXT = {'': 'automatic', 'text': 'text', 'contents': 'contents'}
TURN_TEXT = {'': 'runs: auto', 'across': 'runs across', 'up': 'runs up', 'down': 'runs down'}
FACE_TEXT = {'': 'font: as the book', 'antiqua': 'Antiqua', 'fraktur': 'Fraktur'}
ROLE_TEXT = {'': 'decide by itself', 'entry': 'entry', 'heading': 'heading', 'caption': 'caption', 'paragraph': 'paragraph', 'footnote': 'footnote'}
MODES = [('tilt', 'Measure tilt'), ('text', 'Mark text area'), ('picture', 'Mark picture area')]
MODE_HELP = {'tilt': 'Drag along a line of text to straighten the page.',
             'text': 'Drag a rectangle around one paragraph, heading or caption: it becomes one block. On a drawing it cuts a hole: '
                     'the text is translated and gone from the drawing. Click an area to select it.',
             'picture': 'Drag a rectangle around a picture or drawing: nothing in it is read. Click an area to select it.'}
CONTENTS_HELP = 'Drag a rectangle around one entry (all its lines, with or without the page number) or around a heading: what is in it ' \
                'stays together. Only entries the program divides wrongly need it. Click an area to select it.'
LEGEND = [('text', 'Text'), ('heading', 'Heading'), ('caption', 'Caption'), ('footnote', 'Footnote'), ('entry', 'Contents entry'),
          ('picture', 'Picture'), ('out', 'Not translated')]
LEGEND_MARKED = [('text', 'Marked by hand: text'), ('picture', 'Marked by hand: picture')]
ZOOMS = (1, 1.5, 2, 3, 4)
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


class ScanSettingsWindow(tk.Toplevel):
    def __init__(self, master, project, select=(), on_done=None):
        super().__init__(master)
        self.project, self.on_done = project, on_done
        self.title('Scan settings: %s' % project.name)
        self.geometry('1240x860')
        self.tiffs = {t.stem: t for t in tiffs_in(project.input_dir)}
        self.scans = copy.deepcopy(project.scans)
        self._saved = copy.deepcopy(self.scans)  # what is in project.json
        self.default = project.params['layout']
        self._current = []                       # the selected scans
        self._shown = None                       # (stem, image, fold) of the preview
        self._cache = {}
        self._loading = None
        self._filling = False
        self._drag = None
        self._geo = []                           # [(side, x, y, width, height)] of the pages on the canvas
        self._area = None                        # number of the selected area of the scan shown
        self._undo = []                          # [(stem, its settings before the last change of an area)]
        self._found = {}                         # stem -> what the program found (areas.found)
        self._final = None                       # the blocks of the finished book (areas.final_blocks), read when needed
        self._pages = {}                         # drawn pages by (stem, side, tilt, size)
        self._zoom = 0
        self._asking = False                     # Claude is looking at a scan
        self._build()
        self.update_idletasks()                  # never narrower than the list and the row of tools
        self.minsize(max(980, self.tree.master.winfo_reqwidth() + self.tools.winfo_reqwidth() + 60), 620)
        for stem in self.tiffs:
            self.tree.insert('', 'end', iid=stem)
            self._row(stem)
        sel = [s for s in select if s in self.tiffs] or list(self.tiffs)[:1]
        self.bind('<Escape>', lambda _e: self.close())
        self.protocol('WM_DELETE_WINDOW', self.close)
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        self._selected()

    # ------------------------------------------------------------------ construction
    def _build(self):
        bar = ttk.Frame(self, padding=(12, 6, 12, 10))
        bar.pack(side='bottom', fill='x')
        self.note = ttk.Label(bar, text='', foreground=MUTED, wraplength=820, justify='left')
        self.note.pack(side='left')
        ttk.Button(bar, text='Cancel', command=self.close).pack(side='right')
        self.ok_btn = ttk.Button(bar, style='Accent.TButton', text='OK', command=self.ok)
        self.ok_btn.pack(side='right', padx=6)

        pan = ttk.PanedWindow(self, orient='horizontal')
        pan.pack(fill='both', expand=True, padx=8, pady=(8, 0))
        lf = ttk.Frame(pan)
        pan.add(lf, weight=0)
        self.tree = ttk.Treeview(lf, columns=('settings',), selectmode='extended')
        self.tree.heading('#0', text='Scan')
        self.tree.heading('settings', text='Settings')
        self.tree.column('#0', width=120, stretch=False)
        self.tree.column('settings', width=220)
        self.tree.tag_configure('plain', foreground=MUTED)
        self.tree.tag_configure('set', foreground=TREE_FG)
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side='left', fill='both', expand=True)
        ys.pack(side='left', fill='y')
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self._selected())

        rf = ttk.Frame(pan, padding=(10, 0, 4, 0))
        pan.add(rf, weight=1)
        top = ttk.Frame(rf)
        top.pack(fill='x')
        self.prev_btn = ttk.Button(top, text='◀ Prev', width=7, command=lambda: self.go(-1))
        self.prev_btn.pack(side='left')
        self.next_btn = ttk.Button(top, text='Next ▶', width=7, command=lambda: self.go(1))
        self.next_btn.pack(side='left', padx=(4, 10))
        self.claude_btn = ttk.Button(top, text='Claude Help!', command=self.claude_help)
        self.claude_btn.pack(side='right')
        self.head = ttk.Label(top, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(side='left')
        self.pos_lbl = ttk.Label(top, text='', foreground=MUTED)
        self.pos_lbl.pack(side='left', padx=(10, 0))
        self.bind('<Prior>', lambda _e: self.go(-1))                      # PageUp / PageDown, as in OCR correction
        self.bind('<Next>', lambda _e: self.go(1))
        g = ttk.Frame(rf)
        g.pack(fill='x', pady=(6, 4))
        self.v_layout, self.v_picture, self.v_out = tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        self.v_tilt = {k: tk.StringVar() for k in S.SIDES}
        ttk.Label(g, text='Page layout').grid(row=0, column=0, sticky='w')
        self.layout_box = ttk.Combobox(g, textvariable=self.v_layout, state='readonly', width=24,
                                       values=[self._as_project()] + [LAYOUT_TEXT[x] for x in S.LAYOUTS])
        self.layout_box.grid(row=0, column=1, sticky='w', padx=(8, 20), pady=2)
        self.layout_box.bind('<<ComboboxSelected>>', lambda _e: self._set_layout())
        ttk.Label(g, text='Keep as a picture').grid(row=1, column=0, sticky='w')
        self.picture_box = ttk.Combobox(g, textvariable=self.v_picture, state='readonly', width=24)
        self.picture_box.grid(row=1, column=1, sticky='w', padx=(8, 20), pady=2)
        self.picture_box.bind('<<ComboboxSelected>>', lambda _e: self._set_picture())
        self.out_box = ttk.Checkbutton(g, text='Leave this scan out of the book', variable=self.v_out, command=self._set_out)
        self.out_box.grid(row=2, column=0, columnspan=2, sticky='w', pady=2)
        t = ttk.LabelFrame(g, text='Pages', padding=(8, 4))
        t.grid(row=0, column=2, rowspan=4, sticky='nw')
        self.tilt_rows, self.type_boxes = {}, {}
        self.v_type = {k: tk.StringVar() for k in S.SIDES}
        for col, text in ((1, 'Page type'), (2, 'Straighten (degrees)')):
            ttk.Label(t, text=text, foreground=MUTED).grid(row=0, column=col, sticky='w', padx=(8, 0))
        for i, side in enumerate(S.SIDES):
            lab = ttk.Label(t, text=SIDE_TEXT[side])
            e = ttk.Entry(t, textvariable=self.v_tilt[side], width=8)
            box = self.type_boxes[side] = ttk.Combobox(t, textvariable=self.v_type[side], state='readonly', width=11, values=list(TYPE_TEXT.values()))
            box.bind('<<ComboboxSelected>>', lambda _e, s=side: self._set_type(s))
            lab.grid(row=i + 1, column=0, sticky='w')
            box.grid(row=i + 1, column=1, sticky='w', padx=(8, 0), pady=1)
            e.grid(row=i + 1, column=2, sticky='w', padx=(8, 0), pady=1)
            e.bind('<Return>', lambda _e, s=side: self._set_tilt(s))
            e.bind('<FocusOut>', lambda _e, s=side: self._set_tilt(s))
            self.tilt_rows[side] = (lab, e)
        ttk.Label(t, text='Degrees: empty is measured by the pipeline; a rough\nvalue is enough, it is adjusted; 0 leaves the page as it is.',
                  foreground=MUTED, justify='left').grid(row=4, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.reset_btn = ttk.Button(g, text='As the project', command=self._reset)
        self.reset_btn.grid(row=3, column=0, columnspan=2, sticky='w', pady=(4, 0))
        self._build_tools(rf)
        cf = ttk.Frame(rf)
        cf.pack(fill='both', expand=True)
        cf.rowconfigure(0, weight=1)
        cf.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(cf, bg=CANVAS_BG, highlightthickness=0, cursor='crosshair')
        self.canvas.grid(row=0, column=0, sticky='nsew')
        ys = ttk.Scrollbar(cf, orient='vertical', command=self.canvas.yview)
        xs = ttk.Scrollbar(cf, orient='horizontal', command=self.canvas.xview)
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        self.canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        bind_wheel(self.canvas, self._wheel)
        self.canvas.bind('<Configure>', lambda _e: self._draw())
        for k in ('<Delete>', '<BackSpace>'):
            self.canvas.bind(k, lambda _e: self._delete_area())
        self.canvas.bind('<%s-z>' % MOD, lambda _e: self._undo_area())
        self.canvas.bind('<ButtonPress-1>', self._press)
        self.canvas.bind('<B1-Motion>', self._move)
        self.canvas.bind('<ButtonRelease-1>', self._release)

    def _build_tools(self, rf):
        t = self.tools = ttk.Frame(rf)
        t.pack(fill='x', pady=(2, 0))
        self.v_mode, self.v_found = tk.StringVar(value='tilt'), tk.BooleanVar(value=True)
        self.mode_btns = {}
        for m, text in MODES:
            self.mode_btns[m] = ttk.Radiobutton(t, text=text, value=m, variable=self.v_mode, command=self._mode_changed)
            self.mode_btns[m].pack(side='left', padx=(0, 10))
        ttk.Checkbutton(t, text='Show what was found', variable=self.v_found, command=self._found_changed).pack(side='left', padx=(6, 0))
        self.v_strong = tk.BooleanVar(value=self.master.remembered('strong_blocks') is True)
        self.strong_box = ttk.Checkbutton(t, text='Strong markings', variable=self.v_strong, command=self._strong_changed)
        self.strong_box.pack(side='left', padx=(10, 0))
        ttk.Button(t, text='+', width=2, command=lambda: self._set_zoom(1)).pack(side='right')
        self.zoom_lbl = ttk.Label(t, text='100%', width=6, anchor='center')
        self.zoom_lbl.pack(side='right')
        ttk.Button(t, text='\u2212', width=2, command=lambda: self._set_zoom(-1)).pack(side='right')
        a = ttk.Frame(rf)
        a.pack(fill='x', pady=(4, 2))
        self.area_lbl = ttk.Label(a, text='')
        self.v_role = tk.StringVar()
        self.role_box = ttk.Combobox(a, textvariable=self.v_role, state='disabled', width=16, values=list(ROLE_TEXT.values()))
        self.role_box.bind('<<ComboboxSelected>>', lambda _e: self._set_role())
        self.v_turn = tk.StringVar()
        self.turn_box = ttk.Combobox(a, textvariable=self.v_turn, state='disabled', width=10, values=list(TURN_TEXT.values()))
        self.turn_box.bind('<<ComboboxSelected>>', lambda _e: self._set_turn())
        self.v_face = tk.StringVar()
        self.face_box = ttk.Combobox(a, textvariable=self.v_face, state='disabled', width=13, values=list(FACE_TEXT.values()))
        self.face_box.bind('<<ComboboxSelected>>', lambda _e: self._set_face())
        self.read_btn = ttk.Button(a, text='Read now', width=8, command=self._read_now)
        self.del_btn = ttk.Button(a, text='Delete area', command=self._delete_area)
        self.undo_btn = ttk.Button(a, text='Undo', width=6, command=self._undo_area)
        for b in (self.undo_btn, self.del_btn, self.read_btn):            # from the right; a narrow window cuts the text, no button
            b.pack(side='right', padx=(6, 0))
        self.face_box.pack(side='right', padx=(4, 2))
        self.turn_box.pack(side='right', padx=(4, 0))
        self.role_box.pack(side='right', padx=(4, 0))
        self.area_lbl.pack(side='left')
        self.read_lbl = ttk.Label(rf, text=MODE_HELP['tilt'], foreground=MUTED, wraplength=880, justify='left')
        self.read_lbl.pack(fill='x', pady=(0, 4))
        self.legend = ttk.Frame(rf)
        rows = [(FOUND_COLORS[k], text) for k, text in LEGEND] + [(AREA_COLORS[k], text) for k, text in LEGEND_MARKED]
        for i, (color, text) in enumerate(rows):
            tk.Frame(self.legend, bg=color, width=22, height=4).grid(row=i // 5, column=i % 5 * 2, padx=(0, 6))
            ttk.Label(self.legend, text=text).grid(row=i // 5, column=i % 5 * 2 + 1, sticky='w', padx=(0, 16))
        self._show_legend()

    def _show_legend(self):
        on = self.v_found.get()
        self.strong_box.configure(state='normal' if on else 'disabled')
        if on and self.v_strong.get():
            self.legend.pack(fill='x', pady=(0, 6), after=self.read_lbl)
        else:
            self.legend.pack_forget()

    def _found_changed(self):
        self._show_legend()
        self._draw()

    def _strong_changed(self):
        self._found_changed()
        try:
            self.master.remember(strong_blocks=self.v_strong.get())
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
        self._area = self._shown = None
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
        self._note()

    def _note(self, text=None, level=None):
        if text is None:
            redo = [s for s in self.tiffs if not (self.scans.get(s) or {}).get('leave_out')
                    and (self._stage_dir(s) / 's3' / 'page_structure_stage3.json').exists()
                    and S.changed(self._stage_dir(s), self.scans.get(s), self.default)]
            text = 'The next pipeline run redoes %s: %s.' % ('1 scan' if len(redo) == 1 else '%d scans' % len(redo),
                                                             spreads.compact(redo, list(self.tiffs))) if redo else \
                   'Scans without settings are processed as the project says.'
        self.note.configure(text=text, foreground=STATUS_COLORS.get(level, MUTED))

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
                self._note(str(e), 'fail')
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

    def _fill_area(self):
        items = self._areas()
        if self._area is not None and self._area >= len(items):
            self._area = None
        a = items[self._area] if self._area is not None else None
        n = [sum(x['kind'] == k for x in items) for k in A.KINDS]
        self.area_lbl.configure(text='Area %d of %d: %s' % (self._area + 1, len(items), a['kind']) if a else
                                '%d text, %d picture area%s' % (n[0], n[1], '' if n[1] == 1 else 's') if items else 'No areas marked')
        text = a is not None and a['kind'] == 'text'
        self.v_role.set(ROLE_TEXT[a.get('role') or ''] if text else '')
        roles = A.PAGE_TYPES[self._type_at(a['box']) or 'text'] if text else ()
        self.role_box.configure(state='readonly' if text else 'disabled', values=[ROLE_TEXT[r] for r in ('',) + tuple(roles)])
        self.v_turn.set(TURN_TEXT[a.get('turn') or ''] if text else '')
        self.turn_box.configure(state='readonly' if text else 'disabled')
        alone = text and not (self._type_at(a['box']) == 'contents' and (a.get('role') or '') in ('', 'entry', 'heading'))
        self.v_face.set(FACE_TEXT[a.get('face') or ''] if text else '')              # entries are read with their whole table
        self.face_box.configure(state='readonly' if alone else 'disabled')
        self.read_btn.configure(state='normal' if text else 'disabled')
        self.del_btn.configure(state='normal' if a else 'disabled')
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
        self._area = select
        self._change('areas', items)
        self._refresh()

    def _set_role(self):
        items = copy.deepcopy(self._areas())
        role = {v: k for k, v in ROLE_TEXT.items()}[self.v_role.get()]
        items[self._area].pop('role', None)
        if role:
            items[self._area]['role'] = role
        self._set_areas(items, self._area)

    def _set_turn(self):
        items = copy.deepcopy(self._areas())
        turn = {v: k for k, v in TURN_TEXT.items()}[self.v_turn.get()]
        items[self._area].pop('turn', None)
        if turn:
            items[self._area]['turn'] = turn
        self._set_areas(items, self._area)

    def _set_face(self):
        items = copy.deepcopy(self._areas())
        face = {v: k for k, v in FACE_TEXT.items()}[self.v_face.get()]
        items[self._area].pop('face', None)
        if face:
            items[self._area]['face'] = face
        self._set_areas(items, self._area)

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
            self._note('This page is kept as a picture: areas on it have no effect.', 'warn')
            return
        box = self._to_scan(side, x1, y1, x2, y2)
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        old = self._areas()
        items = A.add(old, {'kind': self.v_mode.get(), 'box': box})
        self._set_areas(items, len(items) - 1)
        gone = len(old) + 1 - len(items)
        self.read_lbl.configure(foreground=MUTED, text='%d older area%s crossed the new one and %s replaced (Undo brings %s back).' % (
            gone, '' if gone == 1 else 's', 'was' if gone == 1 else 'were', 'it' if gone == 1 else 'them') if gone else
            self._help())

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
        old = [a for a in self._areas() if any(self._on_side(a, k, fold) for k in sides)]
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
        self.read_lbl.configure(text='%s was sent to Claude; the answer usually takes a few seconds.' % stem, foreground=MUTED)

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
        run_async(self.master, work, done)

    def _claude_answer(self, stem, fold, layout, sent, pages, res, err):
        if err:
            self.read_lbl.configure(text='Claude Help! did not work: %s' % err, foreground=STATUS_COLORS['fail'])
            return
        if (self.scans.get(stem) or {}) != sent or self.layout_of(stem) != layout:
            self.read_lbl.configure(text='Claude\u2019s answer for %s was dropped: its settings were changed meanwhile.' % stem,
                                    foreground=STATUS_COLORS['warn'])
            return
        new = copy.deepcopy(sent)
        tilt, types = dict(new.get('straighten') or {}), dict(new.get('page_type') or {})
        items = [a for a in new.get('areas') or [] if not any(self._on_side(a, k, fold) for k, _ in pages)]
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
                if b[2] > b[0] and b[3] > b[1]:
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
        self.read_lbl.configure(foreground=FG, text='%s: %s. %s' % (
            stem, '; '.join((['Claude suggests %d text and %d picture area%s' % (count['text'], count['picture'], '' if count['picture'] == 1 else 's')]
                             if any(count.values()) else []) + said),
            'Check it; nothing is stored before OK, Undo takes all of it back.' if new != sent else 'Nothing was changed.'))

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
        if self._area is None or self._areas()[self._area]['kind'] != 'text':
            return
        stem, area, fold = self._shown[0], dict(self._areas()[self._area]), self._shown[2]
        s = self.scans.get(stem) or {}
        mid = (area['box'][0] + area['box'][2]) / 2
        side = ('L' if mid < fold else 'R') if self.layout_of(stem) == 'spread' else 'P'
        lang, scale = self._lang(), float(self.project.params['ocr_scale'])
        self.read_btn.configure(state='disabled')
        self.read_lbl.configure(text='Reading\u2026', foreground=MUTED)

        def done(lines, err):
            if not self.winfo_exists():
                return
            self._fill_area()
            if self._current != [stem] or self._area is None or self._areas()[self._area] != area:
                return                                      # another area is selected by now, or this one was changed
            if err:
                self.read_lbl.configure(text='Cannot read it: %s' % err, foreground=STATUS_COLORS['fail'])
            elif not lines:
                self.read_lbl.configure(text='Nothing could be read here. Try a slightly larger area.', foreground=STATUS_COLORS['warn'])
            else:
                conf = sum(l['confidence'] for l in lines) / len(lines)
                turn = lines[0].get('turn')
                self.read_lbl.configure(text='Read (%d line%s%s, confidence %d%%): %s' % (
                    len(lines), '' if len(lines) == 1 else 's', ' running %s the page' % turn if turn else '', conf, ' / '.join(l['text'] for l in lines)), foreground=FG)
        run_async(self, lambda: A.read_now(self.tiffs[stem], area, lang, (s.get('straighten') or {}).get(side),
                                           self._stage_dir(stem), scale), done)

    # ------------------------------------------------------------------ the preview
    def _set_zoom(self, step):
        c = self.canvas
        old = ZOOMS[self._zoom]
        self._zoom = min(max(self._zoom + step, 0), len(ZOOMS) - 1)
        new = ZOOMS[self._zoom]
        if new == old:
            return
        W, H = c.winfo_width(), c.winfo_height()
        x, y = (c.canvasx(W / 2)) / (W * old), (c.canvasy(H / 2)) / (H * old)        # keep the middle where it is
        self.zoom_lbl.configure(text='%d%%' % (new * 100))
        self._draw()
        c.xview_moveto(max(0, x - .5 / new))
        c.yview_moveto(max(0, y - .5 / new))

    def _wheel(self, e, direction=None):
        if direction is None:
            direction = 1 if e.delta > 0 else -1
        if e.state & (0x4 | 0x8 if MOD == 'Command' else 0x4):
            self._set_zoom(direction)
        elif self._zoom:
            (self.canvas.xview_scroll if e.state & 0x1 else self.canvas.yview_scroll)(-direction * 3, 'units')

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
        self._photos, self._geo = [], []
        z = ZOOMS[self._zoom]
        c.configure(scrollregion=(0, 0, c.winfo_width() * z, c.winfo_height() * z))
        W, H = c.winfo_width() * z, c.winfo_height() * z
        if self._shown is None or W < 40 or H < 40:
            c.create_text(W // 2, H // 2, fill=MUTED, width=max(100, W - 40),
                          text=message or ('Select one scan to see it.' if len(self._current) != 1 else ''))
            return
        stem, im, fold = self._shown
        s = self.scans.get(stem) or {}
        spread = self.layout_of(stem) == 'spread'
        gap = 6 if spread else 0
        k = min((W - 16 - gap) / im.width, (H - 30) / im.height)
        x, y = (W - im.width * k - gap) / 2, 4
        for side, part in page_parts(im, fold, spread):
            tilt = (s.get('straighten') or {}).get(side) or 0
            size = (max(1, int(part.width * k)), max(1, int(part.height * k)))
            key = (stem, side, spread, tilt, size)
            photo = self._pages.get(key)
            if photo is None:
                part = part.resize(size, Image.LANCZOS)
                if tilt:
                    part = part.rotate(tilt, Image.BICUBIC, fillcolor=part.getpixel((part.width // 2, part.height // 2)))
                photo = SafePhoto(part, master=self)
                while len(self._pages) >= 2:
                    self._pages.pop(next(iter(self._pages)))
                self._pages[key] = photo
            self._photos.append(photo)
            c.create_image(x, y, image=photo, anchor='nw')
            self._geo.append((side, x, y, size[0], size[1]))
            what = 'left out' if s.get('leave_out') else 'picture' if S.picture_of(s, side) else ''
            if what:
                c.create_rectangle(x + 1, y + 1, x + size[0] - 1, y + size[1] - 1, outline=SELECT_OUTLINE, width=2)
            c.create_text(x + size[0] / 2, y + size[1] + 12, fill=FG if what else MUTED,
                          text=' · '.join(t for t in (SIDE_TEXT[side], what) if t))
            x += size[0] + gap
        self._draw_areas(stem, s)

    def _draw_areas(self, stem, s):
        c = self.canvas
        if s.get('leave_out') or s.get('picture') == 'all':
            return
        if self.v_found.get():
            if stem not in self._found:
                self._found[stem] = A.found(self._stage_dir(stem))
            for a in self._found[stem]:
                b = self._to_screen(a['box'])
                if b and self.v_strong.get():
                    c.create_rectangle(b[1] - 3, b[2] - 3, b[3] + 3, b[4] + 3, outline=FOUND_COLORS[self._class_of(stem, a)], width=2,
                                       tags='found')         # a little outside: a line of small print stays readable
                elif b:
                    c.create_rectangle(*b[1:], outline=AREA_COLORS['picture'] if a['kind'] == 'picture' else BLOCK_OUTLINE,
                                       dash=(3, 3), tags='found')
        for i, a in enumerate(s.get('areas') or []):
            b = self._to_screen(a['box'])
            if b:
                on = i == self._area
                c.create_rectangle(*b[1:], outline=SELECT_OUTLINE if on else AREA_COLORS[a['kind']], width=3 if on else 2, tags='area')
                c.create_text(b[1] + 3, b[2] - 2, anchor='sw', fill=AREA_COLORS[a['kind']], tags='area',
                              text=(a.get('role') or 'text') + {'up': ' \u2191', 'down': ' \u2193'}.get(a.get('turn'), '') if a['kind'] == 'text' else 'picture')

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

    def _release(self, e):
        self.canvas.delete('measure')
        d, self._drag = self._drag, None
        if not d or not self._shown:
            return
        side, x, y = d
        ex, ey = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        if abs(ex - x) < CLICK and abs(ey - y) < CLICK:             # a click selects the area under it
            hit = [i for i, a in enumerate(self._areas()) for b in [self._to_screen(a['box'])]
                   if b and b[1] <= x <= b[3] and b[2] <= y <= b[4]]
            size = lambda i: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(self._areas()[i]['box'])
            self._area = min(reversed(hit), key=size) if hit else None      # the text on a picture, not the picture
            self._refresh()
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
            self._note('That line is too steep for a line of text (up to %g°).' % S.MAX_TILT, 'warn')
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
        if self.on_done:
            self.on_done()
        return True

    def ok(self):
        if self.save():
            self.destroy()

    def close(self):
        """Cancel, Esc, the close button, and closing the project.  -> False when the user stays because of unsaved changes."""
        if self.unsaved():
            a = messagebox.askyesnocancel(
                'Unsaved changes', 'The scan settings and marked areas have changes that are not saved.\n\nSave them?\n\n'
                                   'No discards them, Cancel goes back to the window.', icon='warning', parent=self)
            if a is None or (a and not self.save()):
                return False
        self.destroy()
        return True
