"""The picture of the selected page in the main window: fitted to the space, with the marks of the correction window."""
import os
import tkinter as tk
from tkinter import ttk

from PIL import Image

from gui_correction import compose_marks
from gui_widgets import CANVAS_BG, MUTED, SafePhoto, release_pending_images, run_async

LARGEST = 1800                       # px: a scan is reduced to this after loading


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
        self._scale = 1.0
        self.canvas.bind('<Configure>', lambda _e: self._draw())
        self.canvas.bind('<Double-1>', lambda _e: on_open())

    def show_text(self, text):
        self._want = self._have = self._img = None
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
            self._img, self._have, self._text = img, want, ''
            self._draw()
        run_async(self, lambda: _load(path), done)

    def _draw(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        c.delete('all')
        if w < 60 or h < 60:
            return
        if self._img is None:
            if self._text:
                c.create_text(w // 2, h // 2, text=self._text, fill=MUTED, justify='center', width=w - 60)
            return
        im = self._img
        k = min((w - 32) / im.width, (h - 32) / im.height)
        size = max(1, int(im.width * k)), max(1, int(im.height * k))
        # compose_marks reckons in the pixels of the image: bring the marks to them
        s = im.width / self._size[0] if self._size else 1
        marks = self._marks if s == 1 else [{**m, 'where': [{**x, 'bbox': [v * s for v in x['bbox']]} for x in m['where']]} for m in self._marks]
        pic, _hits = compose_marks(im, size, marks)
        release_pending_images()
        self._photo = SafePhoto(pic, master=c)
        c.create_image(w // 2, h // 2, image=self._photo)
