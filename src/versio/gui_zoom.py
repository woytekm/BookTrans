"""Zooming and moving the picture of a page, the same in every place that shows one.

- Touch pad: pinch to zoom at the pointer, two fingers to move in any direction, a double tap with two fingers for near / whole page
  (``gui_touch.py``).
- Mouse: Ctrl or Cmd + wheel to zoom at the pointer, wheel to move (with Shift: sideways).
  Where the owner gives ``turn``, a notch of the wheel turns the page when it cannot move further that way: at its top or
  bottom, or while all of it is shown.  The zoom stays; the next page starts at its top, the one before at its bottom.
- Buttons and keys: ``zoom_by``, around the middle.

While fingers move, the picture that is there is only stretched, which is quick; when they rest the page is drawn anew, sharp.
The owner of the canvas gives these functions:

``picture()``       -> (PIL image as it is drawn, its place (x, y) on the canvas, its scale), or None
``apply(scale)``    draw at this scale, None: the whole page; now or later, and call ``settle`` when the picture is in its place
``limits()``        -> (smallest, largest, that of the whole page)
``turn(delta)``     optional: go to the next page (1) or the one before (-1) -> was there one?
"""
import math
import tkinter as tk

from PIL import Image

import gui_touch
from gui_widgets import MAC, SafePhoto, bind_wheel

STEP = 1.25                                    # a click on + / -, a notch of the wheel
REST = 140                                     # ms without a movement: the fingers rest
LARGEST = 45e6                                 # px: a larger picture is not drawn (memory, time)
NEAR = 2.2                                     # times the whole page: what a double tap shows
_all = {}                                      # canvas path -> PageZoom


class PageZoom:
    def __init__(self, canvas, picture, apply, limits, turn=None):
        self.canvas, self.picture, self.apply, self.limits, self.turn = canvas, picture, apply, limits, turn
        self._g = None                         # the movement that is going on
        self.turned = None                     # (1 or -1, the picture of the page before): the wheel turned the page, its picture is on the way
        self._anchor = None                    # (fraction of the picture x, y, place in the window x, y) that stays where it is
        self._due = self._photo = self._drawing = None         # _drawing: a movement that ended, its sharp picture is on the way
        canvas.configure(xscrollincrement=1, yscrollincrement=1)
        bind_wheel(canvas, self.wheel)
        _all[str(canvas)] = self
        canvas.bind('<Destroy>', lambda _e: _all.pop(str(canvas), None), add='+')

    def _limits(self):
        lo, hi, fit = self.limits()
        im, _at, scale = self.picture()
        return lo, max(min(hi, scale * math.sqrt(LARGEST / (im.width * im.height))), fit), fit

    # ---------------------------------------------------------------- one step
    def _hold(self, x=None, y=None):
        """Keep what is at ``x``, ``y`` of the window (default: its middle) there.  -> the scale now, or None"""
        p = self.picture()
        if p is None:
            return None
        c = self.canvas
        x, y = c.winfo_width() / 2 if x is None else x, c.winfo_height() / 2 if y is None else y
        im, (ox, oy), scale = p
        inside = lambda v: min(1.0, max(0.0, v))
        self._anchor = inside((c.canvasx(x) - ox) / im.width), inside((c.canvasy(y) - oy) / im.height), x, y
        return scale

    def forget(self):
        """Another view comes: nothing of a movement in the old picture goes on."""
        if self._due is not None:
            self.canvas.after_cancel(self._due)
        self._due = self._g = self._anchor = self._drawing = self._photo = self.turned = None

    def zoom_to(self, scale, x=None, y=None):
        if scale is None:
            self._anchor = None
            self.apply(None)
        elif self._hold(x, y) is not None:
            lo, hi, _fit = self._limits()
            self.apply(max(lo, min(hi, scale)))

    def zoom_by(self, factor, x=None, y=None):
        p = self.picture()
        if p is not None:
            self.zoom_to(p[2] * factor, x, y)

    def settle(self, origin, size):
        """The picture was put on the canvas at ``origin``, ``size`` large, and the scroll region is set: scroll to what is held."""
        self._photo = self._drawing = None
        if self.turned is not None and self.picture()[0] is not self.turned[1]:
            way, self.turned = self.turned[0], None
            self.canvas.yview_moveto(0 if way > 0 else 1)
        if self._anchor is None:
            return
        (fx, fy, x, y), self._anchor = self._anchor, None
        c = self.canvas
        _x, _y, w, h = [float(v) for v in str(c.cget('scrollregion')).split()]
        c.xview_moveto(max(0, origin[0] + fx * size[0] - x) / max(w, 1))
        c.yview_moveto(max(0, origin[1] + fy * size[1] - y) / max(h, 1))
        if self._g is not None:                # the fingers went on meanwhile: go on with the new picture
            now = self._g['scale'] * self._g['s']
            scale = self._hold(x, y)
            self._g = {'im': self.picture()[0], 'scale': scale, 's': now / scale}
            self._stretch()

    # ---------------------------------------------------------------- fingers
    def pinch(self, factor, x, y):
        if self._g is None:
            if self._drawing is not None:
                self._g, self._drawing = self._drawing, None
            else:
                scale = self._hold(x, y)
                if scale is None:
                    return
                self._g = {'im': self.picture()[0], 'scale': scale, 's': 1.0}
        g = self._g
        _lo, hi, fit = self._limits()
        g['s'] = max(min(fit, g['scale']), min(hi, g['scale'] * g['s'] * factor)) / g['scale']
        self._stretch()
        if self._due is not None:
            self.canvas.after_cancel(self._due)
        self._due = self.canvas.after(REST, self._rest)

    def _stretch(self):
        c, im, s = self.canvas, self._g['im'], self._g['s']
        fx, fy, x, y = self._anchor
        W, H = c.winfo_width(), c.winfo_height()
        cut = []
        for f, at, size, room in ((fx, x, im.width, W), (fy, y, im.height, H)):
            full = size * s
            left = (room - full) / 2 if full <= room else min(0, max(room - full, at - f * full))
            a, b = max(0, left), min(room, left + full)
            cut.append((a, max(1, round(b - a)), max(0, (a - left) / s), min(size, (b - left) / s)))
        (x0, w, l, r), (y0, h, t, b) = cut
        c.delete('pinch')                      # before its photo goes
        self._photo = SafePhoto(im.resize((w, h), Image.BILINEAR, box=(l, t, r, b)), master=c)
        c.itemconfigure('all', state='hidden')
        c.create_image(c.canvasx(0) + x0, c.canvasy(0) + y0, image=self._photo, anchor='nw', tags='pinch')

    def _rest(self):
        self._due = None
        g, self._g = self._g, None
        if g is None:
            return
        scale = g['scale'] * g['s']
        if self.picture() is None or scale <= self.limits()[2] * 1.03:
            self._anchor = None
            self.apply(None)
        else:
            self._drawing = g
            self.apply(scale)

    def tap(self, x, y):
        p = self.picture()
        if p is not None:
            fit = self.limits()[2]
            self.zoom_to(fit * NEAR if p[2] <= fit * 1.03 else None, x, y)

    def move(self, dx, dy):
        """The page goes ``dx``, ``dy`` px to the right and down."""
        if self._g is None:
            self.canvas.xview_scroll(-round(dx), 'units')
            self.canvas.yview_scroll(-round(dy), 'units')

    def _whole(self):
        """All of the page is shown, or there is no picture that could be moved (several pages at once)."""
        p = self.picture()
        return not p or p[2] <= self.limits()[2] * 1.03

    def _at_edge(self, way):
        """The page cannot move further down (``way`` 1) or up (-1)."""
        if self.picture() is None:
            return False
        top, bottom = self.canvas.yview()
        near = 1.5 / max(1.0, float(str(self.canvas.cget('scrollregion')).split()[3]))          # px that rounding leaves
        return bottom >= 1 - near if way > 0 else top <= near

    # ---------------------------------------------------------------- the wheel, also two fingers
    def wheel(self, e, direction=None):
        fingers = gui_touch.scrolled()
        if direction is None:
            direction = 1 if e.delta > 0 else -1
        if e.state & (0x4 | 0x8 if MAC else 0x4):                                # Ctrl (Ctrl or Cmd on macOS): zoom
            if fingers is None:
                self.zoom_by(STEP if direction > 0 else 1 / STEP, e.x, e.y)
            elif fingers[1]:
                self.pinch(math.exp(max(-60, min(60, fingers[1])) * 0.008), e.x, e.y)
        elif fingers is not None:
            self.move(*fingers)
        elif self.turn and not e.state & 0x1 and self._whole():
            self.turn(-direction)
        elif self.turn and not e.state & 0x1 and self.turned is not None:
            pass                               # until the new page is there: its first lines are not to be skipped
        elif self.turn and not e.state & 0x1 and self._at_edge(-direction):
            before = self.picture()[0]
            if self.turn(-direction):
                self.turned = -direction, before
        else:
            way = direction * (60 * min(5, abs(e.delta)) if MAC else self.canvas.winfo_height() // 5)
            self.move(*((way, 0) if e.state & 0x1 else (0, way)))
        return 'break'


def gesture(root, what, value):
    """A pinch or a double tap: for the page under the pointer."""
    try:
        X, Y = root.winfo_pointerxy()
        w = root.winfo_containing(X, Y)
        z = _all.get(str(w)) if w is not None else None
        if z is not None:
            at = X - w.winfo_rootx(), Y - w.winfo_rooty()
            z.pinch(value, *at) if what == 'pinch' else z.tap(*at)
    except (tk.TclError, KeyError):                                              # a window that has just been closed
        pass


def install(root):
    return gui_touch.install(root, lambda what, value: gesture(root, what, value))
