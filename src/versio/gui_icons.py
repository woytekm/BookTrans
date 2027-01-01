"""The line icons of the program: a small font (``assets/versio_icons.ttf``, made by ``assets/make_icon_font.py``).

As text they are sharp on every screen and take the colour of their widget.  The font is only registered for this program.
Where that is not possible, ``icon_font`` gives None and the bar shows letters instead.

``IconButton`` is a button with such an icon and no box, for the pages and the zoom.
"""
import ctypes as C
import sys
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import ttk

import gui_widgets as gw

FILE = Path(__file__).resolve().parent.parent.parent / 'assets' / 'versio_icons.ttf'
FAMILY = 'Versio Icons'
ARCS = 6                                             # pieces of the logo's arrow, so that a light can go along it
LOGO = ('logo_book', 'logo_left', 'logo_right', *('logo_arc%d' % k for k in range(1, ARCS + 1)), 'logo_head')
ICONS = {n: chr(0xE001 + k) for k, n in enumerate(
    ('pages', 'pipeline', 'correct', 'apply', 'translate', 'render', 'scans', 'glossary', 'settings', 'check',
     'back', 'forward', 'zoom_out', 'zoom_in', 'zoom_fit', 'zoom_full', 'sheet_2x2', 'sheet_2x3', 'sheet_3x3', *LOGO, 'projects'))}
PLAIN = {'back': '\u25c0', 'forward': '\u25b6', 'zoom_out': '\u2212', 'zoom_in': '+', 'zoom_fit': 'Fit', 'zoom_full': '100%',
         'sheet_2x2': '2\u00d72', 'sheet_2x3': '2\u00d73', 'sheet_3x3': '3\u00d73'}      # without the font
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


BUTTON_ICON = 20                                     # px


class IconButton(ttk.Button):
    """A button that is only an icon, like those of the bar at the left; its name (and key) is shown while the pointer is on it."""

    def __init__(self, master, icon, title, command, key=''):
        root = master.winfo_toplevel().nametowidget('.')
        if not hasattr(root, '_button_icons'):                       # one font for all, kept as long as the program
            root._button_icons = icon_font(root, BUTTON_ICON)
        font = root._button_icons
        super().__init__(master, text=ICONS[icon] if font else PLAIN[icon], command=command, style='Icon.TButton', takefocus=1)
        if font:
            ttk.Style(root).configure('Icon.TButton', font=font)
        else:
            self.configure(width=max(2, len(PLAIN[icon])))
        self.icon, self.title, self.key, self._due, self._hint = icon, title, key, None, None
        self.bind('<Enter>', lambda _e: self._soon(), add='+')
        for ev in ('<Leave>', '<ButtonPress>', '<Unmap>', '<Destroy>'):
            self.bind(ev, lambda _e: self._away(), add='+')

    def _soon(self):
        self._away()
        self._due = self.after(500, self._show)

    def _away(self):
        if self._due:
            self.after_cancel(self._due)
        if self._hint is not None:
            self._hint.destroy()
        self._due = self._hint = None

    def _show(self):
        self._due = None
        top = self.winfo_toplevel()
        h = self._hint = tk.Frame(top, background=gw.PANEL, padx=9, pady=5)
        tk.Label(h, text=self.title, background=gw.PANEL, foreground=gw.FG, borderwidth=0).pack(side='left')
        if self.key:
            tk.Label(h, text=self.key, background=gw.PANEL, foreground=gw.MUTED, borderwidth=0).pack(side='left', padx=(8, 0))
        h.update_idletasks()
        x = min(max(4, self.winfo_rootx() - top.winfo_rootx()), top.winfo_width() - h.winfo_reqwidth() - 4)
        y, high = self.winfo_rooty() - top.winfo_rooty(), h.winfo_reqheight()
        below = y + self.winfo_height() + 4
        h.place(x=x, y=below if below + high < top.winfo_height() - 60 else y - high - 4)        # at the foot of a view: above it
        h.lift()


def page_buttons(master, go, what='page'):
    """-> (back, forward): to the previous and the next page or scan."""
    return (IconButton(master, 'back', 'Previous ' + what, lambda: go(-1), 'Page up'),
            IconButton(master, 'forward', 'Next ' + what, lambda: go(1), 'Page down'))


def sheet_buttons(master, show, grids):
    """-> {(rows, columns): button} for several pages at once."""
    return {g: IconButton(master, 'sheet_%dx%d' % g, '%d pages at once' % (g[0] * g[1]), lambda g=g: show(g)) for g in grids}


def zoom_buttons(master, smaller, larger, fit, full=None):
    """-> the buttons of the zoom, from left to right."""
    out = [IconButton(master, 'zoom_out', 'Smaller', smaller), IconButton(master, 'zoom_in', 'Larger', larger),
           IconButton(master, 'zoom_fit', 'Fit the whole page', fit)]
    return out + ([IconButton(master, 'zoom_full', 'Actual size (100%)', full)] if full else [])
