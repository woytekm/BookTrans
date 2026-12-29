"""Zooming and moving the page pictures: pinch, two fingers, double tap, wheel (gui_zoom.py, gui_touch.py)."""
import sys
import time
from types import SimpleNamespace as E

import pytest

import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
import gui_touch
import gui_zoom


@pytest.fixture(params=['pages', 'correct', 'scans'])
def view(edit_app, request):
    """(the picture's PageZoom, how to read the zoom) on each screen with a page."""
    a = edit_app
    a.deiconify()
    a.select_page(1)
    if request.param == 'pages':
        w = a.picture
        g.pump(a, lambda: w._pic)
    elif request.param == 'correct':
        a.open_correction()
        w = a.correction
        g.pump(a, lambda: w._pic and w.canvas.winfo_width() > 100)
    else:
        a.open_scans()
        w = a.screens['scans']
        g.pump(a, lambda: w._shown and w._geo and w.canvas.winfo_width() > 100)
    a.update()
    return a, w, w.zoomer


def _under(z, x, y):
    """What part of the picture is at a place of the window."""
    im, (ox, oy), _s = z.picture()
    return (z.canvas.canvasx(x) - ox) / im.width, (z.canvas.canvasy(y) - oy) / im.height


def _rest(a, z):
    g.pump(a, lambda: z._g is None and z._drawing is None)


def test_a_pinch_zooms_at_the_pointer(view):
    a, w, z = view
    x, y = z.canvas.winfo_width() * .55, z.canvas.winfo_height() * .45
    before, scale = _under(z, x, y), w._scale
    for _ in range(6):
        z.pinch(1.2, x, y)
    assert z.canvas.find_withtag('pinch') and w._scale == scale                                  # stretched, not drawn anew yet
    _rest(a, z)
    assert w._scale == pytest.approx(scale * 1.2 ** 6, rel=.01) and not z.canvas.find_withtag('pinch')
    after = _under(z, x, y)
    assert abs(after[0] - before[0]) < .01 and abs(after[1] - before[1]) < .01
    for _ in range(12):
        z.pinch(.8, x, y)
    _rest(a, z)
    assert w.zoom is None and w._scale == pytest.approx(scale)                                    # not smaller than the whole page


def test_a_pinch_goes_on_while_the_sharp_picture_is_drawn(view):
    a, w, z = view
    x, y, scale = z.canvas.winfo_width() / 2, z.canvas.winfo_height() / 2, w._scale
    z.pinch(1.5, x, y)
    z.canvas.after_cancel(z._due)
    late, z.apply = z.apply, lambda s: None                                                      # drawn in a thread: later
    z._rest()
    z.apply = late
    z.pinch(1.2, x, y)
    late(scale * 1.5)                                                                             # now it comes
    z.pinch(1.1, x, y)
    _rest(a, z)
    assert w._scale == pytest.approx(scale * 1.5 * 1.2 * 1.1, rel=.01)


def test_two_fingers_move_and_a_double_tap_shows_near_or_all(view):
    a, w, z = view
    z.tap(10, 10)
    assert w._scale > z.limits()[2] * 2
    z.zoom_to(w._scale)
    x, y = z.canvas.canvasx(0), z.canvas.canvasy(0)
    gui_touch._scrolled.append((time.monotonic(), -12.0, -20.0))
    z.wheel(E(delta=-1, state=0, x=5, y=5))
    assert (z.canvas.canvasx(0) - x, z.canvas.canvasy(0) - y) == (12, 20)                         # both directions, to the pixel
    z.wheel(E(delta=-1, state=1, x=5, y=5))                                                       # Tk's second event of the same movement
    assert (z.canvas.canvasx(0) - x, z.canvas.canvasy(0) - y) == (12, 20)
    z.tap(10, 10)
    assert w.zoom is None


def test_the_wheel_of_a_mouse(view):
    a, w, z = view
    gui_touch._scrolled.clear()
    scale = w._scale
    z.wheel(E(delta=1, state=4, x=50, y=50))                                                      # Ctrl
    assert w._scale == pytest.approx(scale * gui_zoom.STEP)
    z.zoom_to(z.limits()[2] * 3)
    y = z.canvas.canvasy(0)
    z.wheel(E(delta=-1, state=0, x=5, y=5))
    assert z.canvas.canvasy(0) > y


def test_a_picture_never_gets_too_large_for_the_memory(view):
    a, w, z = view
    z.zoom_to(1000)
    im = z.picture()[0]
    assert im.width * im.height < gui_zoom.LARGEST * 1.02


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS only')
def test_the_gestures_of_a_mac_arrive(edit_app):
    """A pinch made with CoreGraphics goes through the view of Tk to the function that was installed."""
    import ctypes as C
    from gui_macos import _class, _ns_window, _send
    a, got = edit_app, []
    assert gui_touch.install(a, lambda *x: got.append(x))
    cg, P = C.CDLL('/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices'), C.c_void_p
    cg.CGEventCreate.restype, cg.CGEventCreate.argtypes = P, [P]
    cg.CGEventSetType.argtypes = [P, C.c_uint32]
    cg.CGEventSetIntegerValueField.argtypes, cg.CGEventSetDoubleValueField.argtypes = [P, C.c_uint32, C.c_int64], [P, C.c_uint32, C.c_double]
    e = cg.CGEventCreate(None)
    cg.CGEventSetType(e, 29)
    cg.CGEventSetIntegerValueField(e, 110, 8)
    cg.CGEventSetIntegerValueField(e, 132, 2)
    cg.CGEventSetDoubleValueField(e, 113, .25)
    a.deiconify()
    a.update()
    event = _send(_class('NSEvent'), 'eventWithCGEvent:', e, types=(P,))
    _send(_send(_ns_window(a), 'contentView'), 'magnifyWithEvent:', event, types=(P,), res=None)
    g.pump(a, lambda: got)
    assert got == [('pinch', pytest.approx(1.25))]
