"""The scan settings window: what is different about single scans of the book (``scan_settings.py``).

The list has all scans of the input folder, also those left out; the settings shown belong to the selected scans and are
changed for all of them at once.  The preview shows where a spread is divided, the straightened page, and which pages stay
pictures; dragging along a line of text on it measures the tilt.  Nothing is stored before OK.
"""
import copy
import math
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image

import scan_settings as S
import spreads
from gui_widgets import (CANVAS_BG, FG, MUTED, SELECT_OUTLINE, STATUS_COLORS, TREE_FG, SafePhoto, release_pending_images,
                         run_async)
from project import ProjectError, tiffs_in

LAYOUT_TEXT = {'spread': 'spread', 'page': 'single page', 'crop': 'crop'}
PICTURE_TEXT = {'': 'no: read the text', 'all': 'yes, the whole scan', 'left': 'the left page', 'right': 'the right page'}
SIDE_TEXT = {'L': 'Left page', 'R': 'Right page', 'P': 'Page'}
MIXED = '(different)'
PREVIEW = 900                      # px: the longer side of the copy the preview is drawn from
MIN_LINE = 40                      # px on screen: a shorter drag is a click


def read_preview(path):
    """(small image, fold as a fraction of the width) of a scan."""
    import numpy as np
    from stage1 import detect_gutter
    with Image.open(path) as im:
        im = im.convert('RGB')
        im.thumbnail((PREVIEW * 2, PREVIEW * 2), Image.BOX)
    fold = detect_gutter(np.asarray(im)) / im.width if im.width > 60 and im.height > 60 else 0.5
    im.thumbnail((PREVIEW, PREVIEW), Image.LANCZOS)
    return im, fold


def tilt_of(x0, y0, x1, y1):
    """Degrees a line drawn on the screen runs down to the right (drawn in either direction)."""
    if x1 < x0:
        x0, y0, x1, y1 = x1, y1, x0, y0
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


class ScanSettingsWindow(tk.Toplevel):
    def __init__(self, master, project, select=(), on_done=None):
        super().__init__(master)
        self.project, self.on_done = project, on_done
        self.title('Scan settings: %s' % project.name)
        self.geometry('1180x760')
        self.minsize(900, 560)
        self.tiffs = {t.stem: t for t in tiffs_in(project.input_dir)}
        self.scans = copy.deepcopy(project.scans)
        self.default = project.params['layout']
        self._shown = None                       # (stem, image, fold) of the preview
        self._cache = {}
        self._loading = None
        self._filling = False
        self._drag = None
        self._geo = []                           # [(side, x, y, width, height)] of the pages on the canvas
        self._build()
        for stem in self.tiffs:
            self.tree.insert('', 'end', iid=stem)
            self._row(stem)
        sel = [s for s in select if s in self.tiffs] or list(self.tiffs)[:1]
        self.bind('<Escape>', lambda _e: self.destroy())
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
        ttk.Button(bar, text='Cancel', command=self.destroy).pack(side='right')
        self.ok_btn = ttk.Button(bar, text='OK', command=self.ok)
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
        self.head = ttk.Label(rf, text='', font=('TkDefaultFont', 12, 'bold'))
        self.head.pack(anchor='w')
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
        t = ttk.LabelFrame(g, text='Straighten (degrees)', padding=(8, 4))
        t.grid(row=0, column=2, rowspan=3, sticky='nw')
        self.tilt_rows = {}
        for i, side in enumerate(S.SIDES):
            lab = ttk.Label(t, text=SIDE_TEXT[side])
            e = ttk.Entry(t, textvariable=self.v_tilt[side], width=8)
            lab.grid(row=i, column=0, sticky='w')
            e.grid(row=i, column=1, sticky='w', padx=(8, 0), pady=1)
            e.bind('<Return>', lambda _e, s=side: self._set_tilt(s))
            e.bind('<FocusOut>', lambda _e, s=side: self._set_tilt(s))
            self.tilt_rows[side] = (lab, e)
        ttk.Label(t, text='Empty: measured by the pipeline. To measure it yourself,\ndrag along a line of text in the picture.',
                  foreground=MUTED, justify='left').grid(row=0, column=2, rowspan=3, sticky='w', padx=(12, 0))
        self.reset_btn = ttk.Button(g, text='As the project', command=self._reset)
        self.reset_btn.grid(row=3, column=0, columnspan=2, sticky='w', pady=(4, 0))
        self.canvas = tk.Canvas(rf, bg=CANVAS_BG, highlightthickness=0, cursor='crosshair')
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _e: self._draw())
        self.canvas.bind('<ButtonPress-1>', self._press)
        self.canvas.bind('<B1-Motion>', self._move)
        self.canvas.bind('<ButtonRelease-1>', self._release)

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
        self._current = self.selected()
        self._fill()
        self._load()

    def layout_of(self, stem):
        return (self.scans.get(stem) or {}).get('layout') or self.default

    # ------------------------------------------------------------------ the controls
    def _fill(self):
        """Show the settings of the selected scans (``MIXED`` where they differ)."""
        sel = self._current
        get = lambda k: {(self.scans.get(s) or {}).get(k) or '' for s in sel}
        n = len(sel)
        self.head.configure(text='' if not n else sel[0] if n == 1 else '%d scans' % n)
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
        for side, (lab, e) in self.tilt_rows.items():
            show = side in sides or n != 1 and side == 'P'
            for w in (lab, e):
                w.grid() if show else w.grid_remove()
            e.configure(state='normal' if side in sides and not gone else 'disabled')
            v = (self.scans.get(sel[0], {}).get('straighten') or {}).get(side) if n == 1 else None
            self.v_tilt[side].set('' if v is None else '%g' % v)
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
        for s in self._current:
            self.scans.pop(s, None)
            self._row(s)
        self._refresh()

    def _refresh(self):
        self._fill()
        self._draw()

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

    # ------------------------------------------------------------------ the preview
    def _load(self):
        stem = self._current[0] if len(self._current) == 1 else None
        if stem is None:
            self._shown = None
            self._draw()
            return
        if stem in self._cache:
            self._shown = (stem,) + self._cache[stem]
            self._draw()
            return
        self._shown = None
        self._draw('Loading…')
        if self._loading:                         # one scan at a time; the last one selected is loaded next
            return
        self._loading = stem

        def done(res, err):
            if not self.winfo_exists():
                return
            self._loading = None
            if err is None:
                if len(self._cache) > 12:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[stem] = res
            if self._current == [stem]:
                if err:
                    self._draw('Cannot read %s: %s' % (self.tiffs[stem].name, err))
                    return
                self._shown = (stem,) + res
                self._draw()
            elif len(self._current) == 1:
                self._load()
        run_async(self, lambda: read_preview(self.tiffs[stem]), done)

    def _draw(self, message=None):
        """The pages of the scan side by side, straightened as set."""
        release_pending_images()
        c = self.canvas
        c.delete('all')
        self._photos, self._geo = [], []
        W, H = c.winfo_width(), c.winfo_height()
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
        cut = int(round(im.width * fold))
        parts = [('L', im.crop((0, 0, cut, im.height))), ('R', im.crop((cut, 0, im.width, im.height)))] if spread else [('P', im)]
        for side, part in parts:
            tilt = (s.get('straighten') or {}).get(side) or 0
            if tilt:
                part = part.rotate(tilt, Image.BICUBIC, fillcolor=part.getpixel((part.width // 2, part.height // 2)))
            size = (max(1, int(part.width * k)), max(1, int(part.height * k)))
            photo = SafePhoto(part.resize(size, Image.LANCZOS), master=self)
            self._photos.append(photo)
            c.create_image(x, y, image=photo, anchor='nw')
            self._geo.append((side, x, y, size[0], size[1]))
            what = 'left out' if s.get('leave_out') else 'picture' if S.picture_of(s, side) else ''
            if what:
                c.create_rectangle(x + 1, y + 1, x + size[0] - 1, y + size[1] - 1, outline=SELECT_OUTLINE, width=2)
            c.create_text(x + size[0] / 2, y + size[1] + 12, fill=FG if what else MUTED,
                          text=' · '.join(t for t in (SIDE_TEXT[side], what) if t))
            x += size[0] + gap

    def _side_at(self, x, y):
        for side, gx, gy, w, h in self._geo:
            if gx <= x <= gx + w and gy <= y <= gy + h:
                return side
        return None

    def _press(self, e):
        self._drag = None
        self.canvas.focus_set()                    # a number typed before is taken
        if self._shown and not (self.scans.get(self._shown[0]) or {}).get('leave_out'):
            side = self._side_at(e.x, e.y)
            if side:
                self._drag = (side, e.x, e.y)

    def _move(self, e):
        self.canvas.delete('measure')
        if self._drag:
            self.canvas.create_line(self._drag[1], self._drag[2], e.x, e.y, fill=SELECT_OUTLINE, width=2, tags='measure')

    def _release(self, e):
        self.canvas.delete('measure')
        d, self._drag = self._drag, None
        if not d or not self._shown or abs(e.x - d[1]) < MIN_LINE:
            return
        side, x, y = d
        stem = self._shown[0]
        old = dict((self.scans.get(stem) or {}).get('straighten') or {})
        new = (old.get(side) or 0) + tilt_of(x, y, e.x, e.y)       # the page on the screen is straightened by the old value
        if abs(new) > S.MAX_TILT:
            self._note('That line is too steep for a line of text (up to %g°).' % S.MAX_TILT, 'warn')
            return
        self._change('straighten', dict(old, **{side: round(new, 2)}))
        self._refresh()

    # ------------------------------------------------------------------ end
    def ok(self):
        if not self._commit_tilt():
            return
        gone = [s for s in self.tiffs if (self.scans.get(s) or {}).get('leave_out')]
        if self.tiffs and len(gone) == len(self.tiffs):
            messagebox.showerror('Scan settings', 'Every scan is left out: nothing would be left of the book.', parent=self)
            return
        try:
            self.project.set_scans(self.scans)
        except (ProjectError, OSError) as e:
            messagebox.showerror('Scan settings', str(e), parent=self)
            return
        self.destroy()
        if self.on_done:
            self.on_done()
