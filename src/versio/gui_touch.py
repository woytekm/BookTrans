"""Two fingers on the touch pad of a Mac: the pinch, the double tap, and exact scrolling.

Tk 8.6 knows no pinch, and its wheel events only say "one line" for the smallest movement.  Both are taken from AppKit through its C
interface (as in ``gui_macos.py``): the view class of Tk gets the methods for the gestures, and its method for scrolling notes the
exact distance before Tk makes its event of it.  The methods are called from within Tk's event loop, where Tk must not be called
again: they only note what happened and write to a pipe, whose handler runs as an ordinary event.

Whatever fails here leaves the wheel events of Tk.  Windows sends a pinch as Ctrl + wheel, so nothing is needed there.
"""
import collections
import ctypes as C
import os
import sys
import time

from gui_macos import _class, _send

FRESH = 0.15                                          # seconds: an older note belongs to another movement
_kept = []                                            # the C functions must not be collected
_gestures = collections.deque()                       # ('pinch', factor) or ('tap', 0)
_scrolled = collections.deque(maxlen=200)             # (time, dx, dy) in points
_pipe = None


def _patch():
    """Give Tk's view class the methods.  -> done?"""
    global _pipe
    objc = C.CDLL('/usr/lib/libobjc.dylib')
    P = C.c_void_p
    kind = C.CFUNCTYPE(None, P, P, P)
    objc.sel_registerName.restype, objc.sel_registerName.argtypes = P, [C.c_char_p]
    objc.class_addMethod.restype, objc.class_addMethod.argtypes = C.c_bool, [P, P, kind, C.c_char_p]
    objc.class_getInstanceMethod.restype, objc.class_getInstanceMethod.argtypes = P, [P, P]
    objc.method_getImplementation.restype, objc.method_getImplementation.argtypes = P, [P]
    objc.class_replaceMethod.restype, objc.class_replaceMethod.argtypes = P, [P, P, kind, C.c_char_p]
    view = _class('TKContentView')
    if not view:
        return False
    r, w = os.pipe()
    os.set_blocking(r, False)
    os.set_blocking(w, False)
    _pipe = r

    def tell(what, value):
        _gestures.append((what, value))
        try:
            os.write(w, b'.')
        except OSError:                               # full: its handler is due anyway
            pass

    def magnify(_self, _cmd, event):
        tell('pinch', 1 + _send(event, 'magnification', res=C.c_double))

    def tap(_self, _cmd, event):
        tell('tap', 0)

    sel = lambda name: objc.sel_registerName(name)
    for name, fn in ((b'magnifyWithEvent:', magnify), (b'smartMagnifyWithEvent:', tap)):
        f = kind(fn)
        _kept.append(f)
        objc.class_replaceMethod(view, sel(name), f, b'v@:@')
    old = objc.class_getInstanceMethod(view, sel(b'scrollWheel:'))
    if old:
        before = kind(objc.method_getImplementation(old))

        def scroll(self, cmd, event):
            if _send(event, 'hasPreciseScrollingDeltas', res=C.c_bool):
                _scrolled.append((time.monotonic(), _send(event, 'scrollingDeltaX', res=C.c_double), _send(event, 'scrollingDeltaY', res=C.c_double)))
            before(self, cmd, event)
        f = kind(scroll)
        _kept.extend((f, before))
        objc.class_replaceMethod(view, sel(b'scrollWheel:'), f, b'v@:@')
    return True


def install(root, on_gesture):
    """``on_gesture(what, value)`` for each gesture, as an event of ``root``: 'pinch' with the factor, 'tap' (two fingers, twice).  -> done?"""
    if sys.platform != 'darwin' or root.tk.call('tk', 'windowingsystem') != 'aqua':
        return False
    try:
        if _pipe is None and not _patch():
            return False

        def read(_fd, _mask):
            try:
                os.read(_pipe, 4096)
            except BlockingIOError:
                pass
            factor = 1.0
            while _gestures:                          # several at once: one step
                what, value = _gestures.popleft()
                if what == 'pinch':
                    factor *= max(0.2, value)
                else:
                    on_gesture(what, value)
            if factor != 1.0:
                on_gesture('pinch', factor)
        root.tk.createfilehandler(_pipe, 2, read)     # 2: readable
        return True
    except (OSError, AttributeError, C.ArgumentError):
        return False


def scrolled():
    """For a wheel event: (dx, dy) in points moved since the last one, or None when it is not from a touch pad.  Tk makes two
    events of a slanting movement: the second gets (0, 0)."""
    now, dx, dy, touch = time.monotonic(), 0.0, 0.0, False
    for i, (t, x, y) in enumerate(_scrolled):
        if now - t < FRESH:
            touch = True
            dx, dy = dx + x, dy + y
            _scrolled[i] = t, 0.0, 0.0
    return (dx, dy) if touch else None
