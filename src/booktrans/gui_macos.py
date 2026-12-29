"""Windows on macOS: the title bar in the colour of the window, so that no bar is seen (only the three buttons), and the
program in front when it starts (``to_front``).

Tk has no option for it, so AppKit is asked through its C interface.  Whatever fails here leaves the usual title bar.
Content up to the top edge (NSWindowStyleMaskFullSizeContentView) is not used: Tk 8.6 goes on counting from below the bar, so
positions on the screen are wrong by its height.
"""
import ctypes as C
import itertools
import sys
import tkinter as tk

_ids = itertools.count(1)


def _send(obj, name, *args, res=C.c_void_p, types=()):
    objc = C.CDLL('/usr/lib/libobjc.dylib')
    objc.sel_registerName.restype, objc.sel_registerName.argtypes = C.c_void_p, [C.c_char_p]
    return C.CFUNCTYPE(res, C.c_void_p, C.c_void_p, *types)(('objc_msgSend', objc))(obj, objc.sel_registerName(name.encode()), *args)


def _class(name):
    objc = C.CDLL('/usr/lib/libobjc.dylib')
    objc.objc_getClass.restype, objc.objc_getClass.argtypes = C.c_void_p, [C.c_char_p]
    return objc.objc_getClass(name.encode())


def _ns_window(top):
    """The NSWindow of a Tk window: found by a title that only it has for a moment."""
    title, mark = top.title(), 'booktrans-window-%d' % next(_ids)
    top.title(mark)
    try:
        windows = _send(_send(_class('NSApplication'), 'sharedApplication'), 'windows')
        for i in range(_send(windows, 'count', res=C.c_ulong)):
            w = _send(windows, 'objectAtIndex:', i, types=(C.c_ulong,))
            text = C.cast(_send(_send(w, 'title'), 'UTF8String'), C.c_char_p).value
            if text == mark.encode():
                return w
    finally:
        top.title(title)
    return None


def blend_title_bar(top, colour, dark, hide_title=False):
    """Give the title bar of ``top`` (shown already) the ``colour`` ('#rrggbb'); ``dark``: light buttons and text on it.  -> done?"""
    if sys.platform != 'darwin' or top.tk.call('tk', 'windowingsystem') != 'aqua':
        return False
    try:
        top.tk.call('::tk::unsupported::MacWindowStyle', 'appearance', top._w, 'darkaqua' if dark else 'aqua')
        w = _ns_window(top)
        if not w:
            return False
        rgb = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = _send(_class('NSColor'), 'colorWithSRGBRed:green:blue:alpha:', *rgb, 1.0, types=(C.c_double,) * 4)
        _send(w, 'setTitlebarAppearsTransparent:', True, types=(C.c_bool,), res=None)
        _send(w, 'setBackgroundColor:', c, types=(C.c_void_p,), res=None)
        _send(w, 'setTitleVisibility:', 1 if hide_title else 0, types=(C.c_long,), res=None)
        return True
    except (tk.TclError, OSError, AttributeError, C.ArgumentError):
        return False


def to_front(top, again=500):
    """Show ``top`` above the windows of the other programs and give it the keyboard, as a program just started should.

    macOS does that itself only for an app it started, and not when another program became active while Python was loading;
    a start from a terminal always stays behind.  At the first try macOS may show the window and leave the keyboard with the
    other program: tried once more after ``again`` ms, if needed.  -> done?"""
    if sys.platform != 'darwin' or top.tk.call('tk', 'windowingsystem') != 'aqua':
        return False
    try:
        top.update_idletasks()
        w = _ns_window(top)
        app = _send(_class('NSApplication'), 'sharedApplication')
        _send(app, 'activateIgnoringOtherApps:', True, types=(C.c_bool,), res=None)
        if w:
            _send(w, 'makeKeyAndOrderFront:', None, types=(C.c_void_p,), res=None)
            _send(w, 'orderFrontRegardless', res=None)
        if again:
            top.after(again, lambda: None if _send(app, 'isActive', res=C.c_bool) else to_front(top, 0))
        return bool(w)
    except (tk.TclError, OSError, AttributeError, C.ArgumentError):
        return False
