"""The line icons of the program: a small font (``assets/booktrans_icons.ttf``, made by ``assets/make_icon_font.py``).

As text they are sharp on every screen and take the colour of their widget.  The font is only registered for this program.
Where that is not possible, ``icon_font`` gives None and the bar shows letters instead.
"""
import ctypes as C
import sys
import tkinter.font as tkfont
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent.parent / 'assets' / 'booktrans_icons.ttf'
FAMILY = 'BookTrans Icons'
ARCS = 6                                             # pieces of the logo's arrow, so that a light can go along it
LOGO = ('logo_book', 'logo_left', 'logo_right', *('logo_arc%d' % k for k in range(1, ARCS + 1)), 'logo_head')
ICONS = {n: chr(0xE001 + k) for k, n in enumerate(
    ('pages', 'pipeline', 'correct', 'apply', 'translate', 'render', 'scans', 'glossary', 'settings', 'check',
     *LOGO))}
_registered = None


def _register():
    """Make the font known to this process.  -> done?"""
    path = str(FILE).encode()
    if not FILE.exists():
        return False
    if sys.platform == 'darwin':
        cf = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        ct = C.CDLL('/System/Library/Frameworks/CoreText.framework/CoreText')
        cf.CFURLCreateFromFileSystemRepresentation.restype = C.c_void_p
        cf.CFURLCreateFromFileSystemRepresentation.argtypes = [C.c_void_p, C.c_char_p, C.c_long, C.c_bool]
        ct.CTFontManagerRegisterFontsForURL.restype = C.c_bool
        ct.CTFontManagerRegisterFontsForURL.argtypes = [C.c_void_p, C.c_uint32, C.c_void_p]
        return bool(ct.CTFontManagerRegisterFontsForURL(cf.CFURLCreateFromFileSystemRepresentation(None, path, len(path), False), 1, None))
    if sys.platform == 'win32':
        return C.windll.gdi32.AddFontResourceExW(str(FILE), 0x10, None) > 0
    fc = C.CDLL('libfontconfig.so.1')
    fc.FcConfigAppFontAddFile.argtypes = [C.c_void_p, C.c_char_p]
    return bool(fc.FcConfigAppFontAddFile(None, path))


def icon_font(root, size):
    """A Tk font with the icons, ``size`` pixels high, or None."""
    global _registered
    if _registered is None:
        try:
            _registered = _register()
        except (OSError, AttributeError):
            _registered = False
    if not _registered:
        return None
    f = tkfont.Font(root=root, family=FAMILY, size=-size)
    return f if f.actual('family') == FAMILY else None
