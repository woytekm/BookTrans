"""The picture of the selected page in the main window, with the marks of the correction: the whole page, or nearer (``gui_zoom.py``)."""
import os
import tkinter as tk
from tkinter import ttk

from PIL import Image

from gui_correction import compose_marks
from gui_widgets import CANVAS_BG, MUTED, SafePhoto, release_pending_images, run_async
from gui_zoom import PageZoom

LARGEST = 2600                       # px: a scan is reduced to this after loading


def _load(path):
    with Image.open(path) as im:
        im.thumbnail((LARGEST, LARGEST))
        return im.convert('RGB')


class PagePicture(ttk.Frame):
    def __init__(self, master, on_open):
        super().__init__(master)
        self.canvas = tk.Canvas(self, background=CANVAS_BG, highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill='both', expand=True)
        self._img, self._photo, self._marks, self._text, self._want, self._have = None, None, [], '', None, None
        self._pic, self._at, self._scale, self._fit, self.zoom = None, (0, 0), 1.0, 1.0, None        # zoom None: the whole page
        self.zoomer = PageZoom(self.canvas, lambda: self._pic and (self._pic, self._at, self._scale), self._zoomed,
                               lambda: (self._fit, max(self._fit * 6, 1.0), self._fit))
        self.canvas.bind('<Configure>', lambda _e: self._draw())
        self.canvas.bind('<Double-1>', lambda _e: on_open())
        self.canvas.bind('<ButtonPress-1>', lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind('<B1-Motion>', lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))

    def _zoomed(self, scale):
        self.zoom = scale
        self._draw()

    def show_text(self, text):
        self._want = self._have = self._img = self._pic = self.zoom = None
        self._text = text
        self._draw()

    def show_page(self, path, marks=(), size=None):
        """``marks``: ``DocIndex.page_marks``, in the pixels of an image of ``size``."""
        try:
            want = str(path), os.stat(path).st_mtime
        except OSError:
            self.show_text('The picture of this page is missing:\n%s' % path)
            return
        self._marks, self._size, self._want = list(marks), size, want
        if want == self._have:
            self._draw()
            return

        def done(img, err):
            if want != self._want:                          # another page was selected meanwhile
                return
            if err:
                self.show_text('The picture cannot be read: %s' % err)
                return
            if self._have != want:
                self.zoom = None                            # another page: all of it first
            self._img, self._have, self._text = img, want, ''
            self._draw()
        run_async(self, lambda: _load(path), done)

    def _draw(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        c.delete('all')
        self._pic = None
        if w < 60 or h < 60:
            return
        if self._img is None:
            c.configure(scrollregion=(0, 0, w, h))
            if self._text:
                c.create_text(w // 2, h // 2, text=self._text, fill=MUTED, justify='center', width=w - 60)
            return
        im = self._img
        self._fit = min((w - 32) / im.width, (h - 32) / im.height)
        k = self._scale = self._fit if self.zoom is None else max(self.zoom, self._fit)
        size = max(1, int(im.width * k)), max(1, int(im.height * k))
        # compose_marks reckons in the pixels of the image: bring the marks to them
        s = im.width / self._size[0] if self._size else 1
        marks = self._marks if s == 1 else [{**m, 'where': [{**x, 'bbox': [v * s for v in x['bbox']]} for x in m['where']]} for m in self._marks]
        pic, _hits = compose_marks(im, size, marks)
        release_pending_images()
        self._photo = SafePhoto(pic, master=c)
        self._pic, self._at = pic, (max(0, (w - size[0]) // 2), max(0, (h - size[1]) // 2))
        c.create_image(*self._at, image=self._photo, anchor='nw')
        c.configure(scrollregion=(0, 0, max(w, size[0]), max(h, size[1])))
        self.zoomer.settle(self._at, size)
