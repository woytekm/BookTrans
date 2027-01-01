"""Shared Tk pieces: colours, a read-only JSON viewer with search, background work, small helpers.

Needs tkinter (system package; MacPorts: ``sudo port install py3NN-tkinter``) and Pillow's ImageTk.
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

MAC = sys.platform == 'darwin'
MOD = 'Command' if MAC else 'Control'          # key modifier of the shortcuts
MOD_LABEL = 'Cmd' if MAC else 'Ctrl'

# Mark classes (pageindex.CLASSES): one colour each, used by the legend, the page list and, later, the page image.
CLASS_COLORS = {'auto': '#1f6fd1', 'uncertain': '#d62f2f', 'watch': '#e69f00', 'human': '#1f8f43',
                'forward': '#8ee07f'}
CLASS_LABELS = {'auto': 'corrected automatically', 'uncertain': 'uncertain: please check',
                'watch': 'watch: probably fine', 'human': 'decided by a human',
                'forward': 'forward autocorrect: please check'}
# Colour schemes.  Nothing else in the GUI hard-codes a colour (a test checks that).  gui_theme.set_scheme changes the scheme while
# the program runs by replacing colours, so within a scheme each name needs a colour of its own.
# TITLE (the name of the project) goes with ACCENT, in softness and strength, but has another hue.
# FOOT_BG, the ground of the two status lines, is as quiet as PANEL but has a hue of its own beside that of the scheme.
SCHEMES = {
    'ink': dict(
        RAIL='#010101', BG='#0c0c0c', PANEL='#242424', HOVER='#303030', OFF='#121212', FIELD='#171717', BORDER='#2d2d2d', LINE='#5a5956',
        FG='#ececea', MUTED='#9a9993', SEL_BG='#4a3228', SEL_FG='#fff8f4', CANVAS_BG='#050505',
        ACCENT='#d97757', ACCENT_HOVER='#e58b6d', ON_ACCENT='#1a0d07', TITLE='#86c5c1',
        OK='#7fb685', WARN='#e0a94a', FAIL='#ef7d74', TINT_ATTENTION='#3b1c1a', TINT_WATCH='#33290f', FIND_BG='#5d4e12', FIND_CUR_BG='#94530f',
        INFO_BG='#141414', FOOT_BG='#2b1e1a', LOGO_BOOK='#cbcac6', LOGO_LEFT='#eddc9a', LOGO_RIGHT='#8fcaf0', LOGO_ARROW='#8385f5',
        JSON_KEY='#7fb4e6', JSON_STR='#90c997', JSON_NUM='#e5a663', JSON_LIT='#bd96dc'),
    'graphite': dict(
        RAIL='#181818', BG='#1f1f1f', PANEL='#333334', HOVER='#3e3e40', OFF='#252525', FIELD='#282829', BORDER='#3a3a3b', LINE='#6a6a6c',
        FG='#e2e2e2', MUTED='#a3a3a3', SEL_BG='#1d4a75', SEL_FG='#ffffff', CANVAS_BG='#161616',
        ACCENT='#4ea1f3', ACCENT_HOVER='#6fb4f7', ON_ACCENT='#04182b', TITLE='#e6b795',
        OK='#73c08a', WARN='#e2b04f', FAIL='#f58078', TINT_ATTENTION='#4a2528', TINT_WATCH='#453a1c', FIND_BG='#6b5a12', FIND_CUR_BG='#8f4f0c',
        INFO_BG='#262627', FOOT_BG='#29333e', LOGO_BOOK='#cccccd', LOGO_LEFT='#ecdb98', LOGO_RIGHT='#92cbf2', LOGO_ARROW='#8f91f5',
        JSON_KEY='#6db7fe', JSON_STR='#8fd694', JSON_NUM='#f0a860', JSON_LIT='#c893eb'),
    'sage': dict(
        RAIL='#232525', BG='#2b2d2d', PANEL='#3d4040', HOVER='#474a4a', OFF='#303333', FIELD='#343737', BORDER='#464949', LINE='#7b7f7e',
        FG='#edefee', MUTED='#b0b4b2', SEL_BG='#46614e', SEL_FG='#fdfdfc', CANVAS_BG='#202222',
        ACCENT='#9cc4a4', ACCENT_HOVER='#b0d2b7', ON_ACCENT='#132117', TITLE='#e2b1bf',
        OK='#83cf9a', WARN='#e8b95c', FAIL='#f7958e', TINT_ATTENTION='#4c3434', TINT_WATCH='#453f2d', FIND_BG='#6b5c1c', FIND_CUR_BG='#8a5217',
        INFO_BG='#323535', FOOT_BG='#36453a', LOGO_BOOK='#d4d4d4', LOGO_LEFT='#eedd9c', LOGO_RIGHT='#96cdf3', LOGO_ARROW='#9b9df7',
        JSON_KEY='#8cc4f4', JSON_STR='#9bd8a2', JSON_NUM='#efb578', JSON_LIT='#cda6ee'),
    'sand': dict(
        RAIL='#252423', BG='#2e2d2b', PANEL='#403e3c', HOVER='#4a4845', OFF='#343230', FIELD='#383634', BORDER='#494744', LINE='#7f7c78',
        FG='#f0eeeb', MUTED='#b5b2ad', SEL_BG='#6b5739', SEL_FG='#fdfdfc', CANVAS_BG='#222120',
        ACCENT='#d3b68e', ACCENT_HOVER='#dfc6a4', ON_ACCENT='#241a0c', TITLE='#a3bfe0',
        OK='#83cf9a', WARN='#e8b95c', FAIL='#f7958e', TINT_ATTENTION='#4c3434', TINT_WATCH='#453f2d', FIND_BG='#6b5c1c', FIND_CUR_BG='#8a5217',
        INFO_BG='#353331', FOOT_BG='#4a4033', LOGO_BOOK='#d4d4d4', LOGO_LEFT='#eedd9c', LOGO_RIGHT='#96cdf3', LOGO_ARROW='#9a9cf6',
        JSON_KEY='#8ec2f0', JSON_STR='#a0d6a0', JSON_NUM='#eeb880', JSON_LIT='#cfa9ea'),
    'ocean': dict(
        RAIL='#0f1b28', BG='#142231', PANEL='#22374b', HOVER='#2b435a', OFF='#182939', FIELD='#1a2c3d', BORDER='#2c4156', LINE='#5b7690',
        FG='#dde7f0', MUTED='#96aabc', SEL_BG='#2a587f', SEL_FG='#f7fbff', CANVAS_BG='#0c1620',
        ACCENT='#7fb4dc', ACCENT_HOVER='#99c5e6', ON_ACCENT='#0a1a28', TITLE='#e8c3a4',
        OK='#82c29a', WARN='#dfb566', FAIL='#f0938c', TINT_ATTENTION='#46303b', TINT_WATCH='#3f3b2f', FIND_BG='#66591f', FIND_CUR_BG='#8a551a',
        INFO_BG='#1b2e40', FOOT_BG='#1a3c47', LOGO_BOOK='#ccd3da', LOGO_LEFT='#ecdc9e', LOGO_RIGHT='#93cbee', LOGO_ARROW='#8e93f6',
        JSON_KEY='#84bef0', JSON_STR='#96d0a2', JSON_NUM='#e6b073', JSON_LIT='#c3a3e6'),
    'indigo': dict(
        RAIL='#14162a', BG='#1a1d35', PANEL='#2c3052', HOVER='#373c63', OFF='#1f233d', FIELD='#222642', BORDER='#353a5a', LINE='#686e9a',
        FG='#e2e4f3', MUTED='#a2a6c5', SEL_BG='#414a8e', SEL_FG='#fafaff', CANVAS_BG='#101224',
        ACCENT='#98a3ee', ACCENT_HOVER='#aeb7f4', ON_ACCENT='#10132e', TITLE='#edbcab',
        OK='#85c3a0', WARN='#e0b76a', FAIL='#f29794', TINT_ATTENTION='#4a2c44', TINT_WATCH='#423b36', FIND_BG='#685a22', FIND_CUR_BG='#8c541d',
        INFO_BG='#23273f', FOOT_BG='#372d55', LOGO_BOOK='#cfd1dc', LOGO_LEFT='#eddda1', LOGO_RIGHT='#98c8f2', LOGO_ARROW='#8384fa',
        JSON_KEY='#8fbdf5', JSON_STR='#98d1a8', JSON_NUM='#e8b27a', JSON_LIT='#caa8ee'),
    'lagoon': dict(
        RAIL='#0d1e22', BG='#12272c', PANEL='#1f3b42', HOVER='#294950', OFF='#162d33', FIELD='#183137', BORDER='#2a464d', LINE='#587c84',
        FG='#dbe9ea', MUTED='#93aeb2', SEL_BG='#1f5d68', SEL_FG='#f5fefe', CANVAS_BG='#0a181b',
        ACCENT='#72bfc4', ACCENT_HOVER='#8dced2', ON_ACCENT='#062023', TITLE='#e6bda8',
        OK='#86c795', WARN='#ddb765', FAIL='#ee938a', TINT_ATTENTION='#453236', TINT_WATCH='#3b3d2a', FIND_BG='#5f5a1e', FIND_CUR_BG='#87571a',
        INFO_BG='#193339', FOOT_BG='#1c384c', LOGO_BOOK='#cbd5d5', LOGO_LEFT='#eadc9c', LOGO_RIGHT='#8fcfe6', LOGO_ARROW='#8a90f4',
        JSON_KEY='#7fc3e4', JSON_STR='#9bd29d', JSON_NUM='#e4b171', JSON_LIT='#c2a6e2'),
    'dusk': dict(
        RAIL='#1b1829', BG='#221f33', PANEL='#38334f', HOVER='#443e5f', OFF='#28243b', FIELD='#2a2640', BORDER='#403a59', LINE='#756d96',
        FG='#e8e4f1', MUTED='#ada6c3', SEL_BG='#58498a', SEL_FG='#fcfaff', CANVAS_BG='#15121f',
        ACCENT='#b5a1e3', ACCENT_HOVER='#c6b6ec', ON_ACCENT='#1a1230', TITLE='#e6c59f',
        OK='#8ac4a0', WARN='#e2b86e', FAIL='#f39a98', TINT_ATTENTION='#502e44', TINT_WATCH='#473d38', FIND_BG='#6b5a24', FIND_CUR_BG='#8c531f',
        INFO_BG='#2b2741', FOOT_BG='#432d4b', LOGO_BOOK='#d2cfda', LOGO_LEFT='#eedda4', LOGO_RIGHT='#9cc8f0', LOGO_ARROW='#8b86f8',
        JSON_KEY='#96bdf2', JSON_STR='#9ad1aa', JSON_NUM='#e9b37e', JSON_LIT='#cfaaee'),
    'paper': dict(
        RAIL='#ece8df', BG='#faf8f3', PANEL='#e9e4d9', HOVER='#dfd9cb', OFF='#f3f0e8', FIELD='#fffefc', BORDER='#d8d2c4', LINE='#a39d8f',
        FG='#23221f', MUTED='#65625a', SEL_BG='#8f4427', SEL_FG='#fffffd', CANVAS_BG='#e4dfd3',
        ACCENT='#b5532f', ACCENT_HOVER='#9c4425', ON_ACCENT='#fffffe', TITLE='#1d6a70',
        OK='#2f7d46', WARN='#8a5b00', FAIL='#b83a30', TINT_ATTENTION='#f8dcd6', TINT_WATCH='#f7eac6', FIND_BG='#f6e27a', FIND_CUR_BG='#f3b45c',
        INFO_BG='#f1ede3', FOOT_BG='#f5e8dd', LOGO_BOOK='#8a877f', LOGO_LEFT='#a37a12', LOGO_RIGHT='#2b7fb0', LOGO_ARROW='#4a46c4',
        JSON_KEY='#1f5f9e', JSON_STR='#2e7541', JSON_NUM='#96540f', JSON_LIT='#7a3fa3')}
SCHEME_TITLES = {'ink': 'Ink', 'graphite': 'Graphite', 'sage': 'Sage', 'sand': 'Sand', 'ocean': 'Ocean', 'indigo': 'Indigo', 'lagoon': 'Lagoon', 'dusk': 'Dusk', 'paper': 'Paper'}
DEFAULT_SCHEME = 'ink'
STATUS_COLORS, ROW_TINT, JSON_COLORS = {}, {}, {}        # remarks; rows of the page list with uncertain words / watch only; JSON view
_scheme = None


def use_scheme(name):
    """Set the colours below to those of a scheme (an unknown name: the default).  For widgets that exist: gui_theme.set_scheme."""
    global _scheme
    _scheme = name if name in SCHEMES else DEFAULT_SCHEME
    c, g = SCHEMES[_scheme], globals()
    g.update(c)
    # other names for some of them: list widgets, text fields, remarks such as "positions estimated"
    g.update(TREE_BG=c['FIELD'], TREE_FG=c['FG'], TREE_SEL_BG=c['SEL_BG'], TREE_SEL_FG=c['SEL_FG'], TEXT_BG=c['FIELD'], TEXT_FG=c['FG'],
             NOTE_FG=c['WARN'])
    STATUS_COLORS.update(ok=c['OK'], warn=c['WARN'], fail=c['FAIL'], info=c['MUTED'])
    ROW_TINT.update(attention=c['TINT_ATTENTION'], watch=c['TINT_WATCH'])
    JSON_COLORS.update(key=c['JSON_KEY'], str=c['JSON_STR'], num=c['JSON_NUM'], lit=c['JSON_LIT'])


def scheme():
    return _scheme


def scheme_colours():
    return list(SCHEMES[_scheme].values())


def mix(a, b, t):
    """The colour between ``a`` (t = 0) and ``b`` (t = 1)."""
    return '#%02x%02x%02x' % tuple(round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))


def is_dark():
    return SCHEMES[_scheme]['BG'] < SCHEMES[_scheme]['FG']


use_scheme(DEFAULT_SCHEME)
SCHEME_NAMES = [*SCHEMES[DEFAULT_SCHEME], 'TREE_BG', 'TREE_FG', 'TREE_SEL_BG', 'TREE_SEL_FG', 'TEXT_BG', 'TEXT_FG', 'NOTE_FG']
# The colours from here on are the same in every scheme: they are seen on the page image.
# render window: outlines over the page image
CHECK_COLORS = {'collision': '#ff4d4d', 'overflow': '#ff8c1a', 'drift': '#c792ea', 'blank': '#6cb6ff',
                'loose': '#e6c229', 'tight': '#e6c229'}
AREA_COLORS = {'text': '#ffb02e', 'picture': '#c792ea', 'invalid': '#e5484d'}     # scan settings: areas marked by hand
# scan settings, strong markings: what the program found, by kind (areas.CLASSES); solid lines on paper, so darker than the others
FOUND_COLORS = {'text': '#1f6fd1', 'heading': '#d62f2f', 'caption': '#00897b', 'footnote': '#8d5524', 'entry': '#5b3fd6',
                'picture': '#d4149c', 'out': '#7d8288'}
WORD_OUTLINE = '#000001'                                                    # correct words: around the chosen one
BLOCK_OUTLINE, SELECT_OUTLINE, ADJUSTED_OUTLINE = '#5a6f8a', '#33d17a', '#2fa8d6'

JSON_TOKEN = re.compile(r'(?P<key>"(?:[^"\\]|\\.)*"(?=\s*:))|(?P<str>"(?:[^"\\]|\\.)*")'
                        r'|(?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<lit>\btrue\b|\bfalse\b|\bnull\b)')


def mono_font(delta=0):
    f = tkfont.nametofont('TkFixedFont').copy()
    f.configure(size=(12 if MAC else 10) + delta)
    return f


def bind_wheel(widget, handler):
    """Scroll-wheel events to ``handler(event, direction=None)``: ``<MouseWheel>`` everywhere, and buttons 4 / 5 only on
    X11, where they are the wheel.  On macOS (aqua) and Windows buttons 4 / 5 are other buttons, and binding them made a
    click zoom the page on some Tk builds."""
    widget.bind('<MouseWheel>', handler, add='+')
    if widget.tk.call('tk', 'windowingsystem') == 'x11':
        widget.bind('<Button-4>', lambda e: handler(e, 1), add='+')
        widget.bind('<Button-5>', lambda e: handler(e, -1), add='+')


def debug_events(widget, name):
    """With ``VERSIO_DEBUG_EVENTS=1`` in the environment: print every mouse button and wheel event ``widget`` gets
    (type, button number, modifier state, wheel delta, position) and the Tk version, for diagnosing a platform."""
    if not os.environ.get('VERSIO_DEBUG_EVENTS'):
        return
    print('[events] %s: Tk %s, windowing system %s' % (name, widget.tk.call('info', 'patchlevel'),
                                                        widget.tk.call('tk', 'windowingsystem')), flush=True)

    def show(e):
        print('[events] %s: %s num=%s state=0x%x delta=%s x=%s y=%s' % (
            name, e.type, getattr(e, 'num', '?'), int(e.state) if str(e.state).isdigit() else 0,
            getattr(e, 'delta', '?'), e.x, e.y), flush=True)
    tag = 'debug_events_%s' % id(widget)                 # its own bind tag: seen before the widget's own bindings
    widget.bindtags((tag,) + tuple(widget.bindtags()))
    for seq in ('<ButtonPress>', '<ButtonRelease>', '<MouseWheel>', '<B1-Motion>'):
        widget.bind_class(tag, seq, show)


BUSY_AFTER = 0.8       # seconds: shorter work in a thread does not change the app icon


def show_busy(widget, running, after=0.0, poll_ms=300):
    """The app icon has a stopwatch while ``running()`` is true, from ``after`` seconds on (several jobs: until the last one
    ends).  The main window watches the job itself, so it does not matter whether the window that started it is still open."""
    root = widget._root()
    icons = getattr(root, '_app_icons', None)            # (idle, busy), see gui.set_app_icon
    if icons is None:
        return
    jobs = root.__dict__.setdefault('_busy_jobs', [])
    jobs.append((running, time.monotonic() + after))

    def update():
        jobs[:] = [j for j in jobs if j[0]()]
        now = any(time.monotonic() >= due for _, due in jobs)
        if now != getattr(root, '_busy_shown', False):
            root._busy_shown = now
            root.iconphoto(True, icons[now])

    def watch():
        update()
        root._busy_watch = root.after(poll_ms, watch) if jobs else None
    if getattr(root, '_busy_watch', None) is None:
        watch()
    else:
        update()


def run_async(widget, fn, done, poll_ms=60):
    """Run ``fn()`` in a thread; call ``done(result, error)`` in the Tk thread.  Tk is never touched from the thread.
    Work that takes longer than a moment shows on the app icon."""
    q = queue.Queue()

    def work():
        try:
            q.put((fn(), None))
        except Exception as e:                  # reported to the caller, not swallowed
            q.put((None, e))

    def poll():
        try:
            res, err = q.get_nowait()
        except queue.Empty:
            widget.after(poll_ms, poll)
            return
        done(res, err)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    widget.after(poll_ms, poll)
    show_busy(widget, t.is_alive, BUSY_AFTER)


def reveal_in_file_manager(path):
    path = str(path)
    try:
        if MAC:
            subprocess.Popen(['open', path])
        elif sys.platform.startswith('win'):
            subprocess.Popen(['explorer', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except OSError:
        pass


K = 4                                   # drawn this many times larger, then reduced: smooth corners


def rounded_box(size, fill, line=None, width=1, radius=6, inset=0):
    """Image of a rounded box; what is outside its corners stays transparent."""
    w, h = size
    im = Image.new('RGBA', (w * K, h * K), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((inset * K, inset * K, (w - inset) * K - 1, (h - inset) * K - 1), radius * K,
                                         fill=fill, outline=line, width=width * K if line else 0)
    return im.resize(size, Image.LANCZOS)


def rounded_ground(canvas, w, h, colour, r=9):
    """A rounded box over a whole canvas, below what is drawn after it."""
    pts = [(0, r), (0, r), (0, 0), (r, 0), (r, 0), (w - r, 0), (w - r, 0), (w, 0), (w, r), (w, r),
           (w, h - r), (w, h - r), (w, h), (w - r, h), (w - r, h), (r, h), (r, h), (0, h), (0, h - r), (0, h - r)]
    return canvas.create_polygon([v for p in pts for v in p], smooth=True, width=0, fill=colour, tags='ground')


def copy_to_clipboard(widget, text):
    widget.clipboard_clear()
    widget.clipboard_append(text)


def copy_menu(widget, items):
    """A right click on ``widget`` offers to copy what it says.  ``items(event)`` -> [(label, text)]; without a text there is no menu."""
    def show(event):
        m = tk.Menu(widget, tearoff=False)
        for label, text in items(event):
            if text:
                m.add_command(label=label, command=lambda t=text: copy_to_clipboard(widget, t))
        if m.index('end') is not None:
            m.tk_popup(event.x_root, event.y_root)
        return 'break'

    for ev in ('<Button-2>', '<Control-Button-1>') if MAC else ('<Button-3>',):       # Tk's right button on a Mac is 2
        widget.bind(ev, show)
    if MAC:
        widget.bind('<Control-ButtonRelease-1>', lambda _e: 'break')                  # not a click as well


def redraw_shown(root):
    """Every widget of the program draws itself when it comes to be shown.  Tk on the Mac leaves that out for widgets that were
    hidden (another tab, another area of the settings): they stayed empty until the mouse went over them."""
    def draw(w):
        try:
            if w.winfo_ismapped():
                w.event_generate('<Expose>')
        except tk.TclError:                                   # gone meanwhile
            pass
    root.bind_all('<Map>', lambda e: hasattr(e.widget, 'after_idle') and e.widget.after_idle(draw, e.widget), add='+')


class FactTable(ttk.Frame):
    """A small table to read: names at the left, what they are at the right."""

    def __init__(self, master, wrap=230):
        super().__init__(master)
        self.wrap, self.rows = wrap, []
        self.columnconfigure(1, weight=1)

    def set(self, rows):
        """``rows``: [(name, value)]."""
        rows = [(str(a), str(b)) for a, b in rows]
        if rows == self.rows:
            return
        for w in self.winfo_children():
            w.destroy()
        self.rows = rows
        for r, (name, value) in enumerate(rows):
            ttk.Label(self, text=name, foreground=MUTED).grid(row=r, column=0, sticky='nw', padx=(0, 12), pady=1)
            ttk.Label(self, text=value, wraplength=self.wrap, justify='left').grid(row=r, column=1, sticky='nw', pady=1)


def human_bytes(n):
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return '%d %s' % (n, unit) if unit == 'B' else '%.1f %s' % (n, unit)
        n /= 1024.0


class JsonView(ttk.Frame):
    """Read-only monospace text with JSON colouring and a search that highlights every match."""

    def __init__(self, master, font=None):
        super().__init__(master)
        self.text = tk.Text(self, wrap='none', undo=False, state='disabled', font=font or mono_font(), bg=TEXT_BG, fg=TEXT_FG,
                            insertbackground=TEXT_FG, relief='flat', borderwidth=0, padx=6, pady=4, highlightthickness=0,
                            selectbackground=SEL_BG, selectforeground=SEL_FG)
        ys = ttk.Scrollbar(self, orient='vertical', command=self.text.yview)
        xs = ttk.Scrollbar(self, orient='horizontal', command=self.text.xview)
        self.text.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.text.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        for name, col in JSON_COLORS.items():
            self.text.tag_configure(name, foreground=col)
        self.text.tag_configure('found', background=FIND_BG)
        self.text.tag_configure('current', background=FIND_CUR_BG)
        self.text.tag_raise('sel')
        self._needle, self._cur = '', None

    def set_text(self, s, highlight=False):
        t = self.text
        t.configure(state='normal')
        t.delete('1.0', 'end')
        t.insert('1.0', s)
        if highlight:
            for ln, line in enumerate(s.split('\n'), 1):
                for m in JSON_TOKEN.finditer(line):
                    t.tag_add(m.lastgroup, '%d.%d' % (ln, m.start()), '%d.%d' % (ln, m.end()))
        t.configure(state='disabled')
        t.tag_remove('found', '1.0', 'end')
        t.tag_remove('current', '1.0', 'end')
        self._cur = None
        t.yview_moveto(0)

    def set_json(self, obj):
        self.set_text(json.dumps(obj, ensure_ascii=False, indent=2), highlight=True)

    def get_text(self):
        return self.text.get('1.0', 'end-1c')

    def find(self, needle, forward=True):
        """Highlight all matches (case-insensitive) and move to the next/previous one (wrapping around).
        A new needle starts at the top.  -> number of matches."""
        t = self.text
        t.tag_remove('found', '1.0', 'end')
        t.tag_remove('current', '1.0', 'end')
        if needle != self._needle:
            self._needle, self._cur = needle, None
        if not needle:
            return 0
        count, idx = 0, '1.0'
        while count < 5000:
            pos = t.search(needle, idx, stopindex='end', nocase=True)
            if not pos:
                break
            idx = '%s+%dc' % (pos, len(needle))
            t.tag_add('found', pos, idx)
            count += 1
        if not count:
            return 0
        if forward:
            pos = t.search(needle, '%s+1c' % self._cur if self._cur else '1.0', stopindex='end', nocase=True) \
                or t.search(needle, '1.0', stopindex='end', nocase=True)
        else:
            pos = t.search(needle, self._cur or 'end', stopindex='1.0', backwards=True, nocase=True) \
                or t.search(needle, 'end', stopindex='1.0', backwards=True, nocase=True)
        if pos:
            t.tag_add('current', pos, '%s+%dc' % (pos, len(needle)))
            t.see(pos)
            self._cur = pos
        return count


class CopyText(tk.Text):
    """Text to read that can be selected and copied (a label's cannot): wraps to its width and is as high as its lines.
    Used like a label: ``configure(text=…, foreground=…)``, ``cget('text')``."""

    def __init__(self, master, text='', foreground=None, **kw):
        bg = ttk.Style(master).lookup('TFrame', 'background') or master.winfo_toplevel().cget('bg')
        super().__init__(master, height=1, width=10, wrap='word', relief='flat', bd=0, highlightthickness=0, padx=0, pady=0, bg=bg,
                         font='TkDefaultFont', cursor='xterm', takefocus=0, selectbackground=SEL_BG, selectforeground=SEL_FG,
                         state='disabled', **kw)
        self._text, self._width = '', 0
        self.bind('<Button-1>', lambda e: self.focus_set())            # Cmd/Ctrl+C goes to the widget with the focus
        self.bind('<Configure>', self._resized)
        self.configure(text=text, **({'foreground': foreground} if foreground else {}))

    def configure(self, cnf=None, **kw):
        text = kw.pop('text', None)
        if text is not None and text != self._text:                    # the same text again keeps the selection
            self._text = text
            super().configure(state='normal')
            self.delete('1.0', 'end')
            self.insert('1.0', text)
            super().configure(state='disabled')
            self._fit()
        return super().configure(cnf, **kw) if cnf or kw or text is None else None

    config = configure

    def cget(self, key):
        return self._text if key == 'text' else super().cget(key)

    def _resized(self, event):
        if event.width != self._width:
            self._width = event.width
            self._fit()

    def _fit(self):
        if self._width > 1:
            n = self.count('1.0', 'end', 'update', 'displaylines')
            n = n[-1] if isinstance(n, tuple) else n
            super().configure(height=max(1, n or 1))


def wrapped(label):
    """A label that breaks its lines at the width it gets.  -> the label (pack it with ``fill='x'``)."""
    label.bind('<Configure>', lambda e: label.configure(wraplength=max(60, e.width - 2)))
    return label


class ScrollFrame(ttk.Frame):
    """``inner``: a frame as wide as this one; higher than it, it is scrolled."""

    def __init__(self, master, width=200, height=100):
        super().__init__(master)
        self.canvas = tk.Canvas(self, background=BG, highlightthickness=0, borderwidth=0, width=width, height=height)
        self.bar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set, yscrollincrement=20)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.inner = ttk.Frame(self.canvas)
        self._item = self.canvas.create_window(0, 0, window=self.inner, anchor='nw')
        self.canvas.bind('<Configure>', lambda _e: self._fit())
        self.inner.bind('<Configure>', lambda _e: self._fit())
        self.bind_all('<MouseWheel>', self._wheel, add='+')

    def _fit(self):
        w, h, need = self.canvas.winfo_width(), self.canvas.winfo_height(), self.inner.winfo_reqheight()
        self.canvas.itemconfigure(self._item, width=w)
        self.canvas.configure(scrollregion=(0, 0, w, max(h, need)))
        if need > h + 1 and not self.bar.winfo_manager():
            self.bar.pack(side='right', fill='y', before=self.canvas)
        elif need <= h + 1 and self.bar.winfo_manager():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, e):
        if not self.winfo_exists() or not str(e.widget).startswith(str(self.inner)) or not self.bar.winfo_manager() \
                or getattr(e.widget, 'winfo_class', str)() in ('Text', 'Treeview', 'TCombobox'):
            return
        self.canvas.yview_scroll(-e.delta if abs(e.delta) < 30 else -e.delta // 40, 'units')


def shorten_middle(text, width, measure):
    """``text`` cut in the middle (…) to at most ``width`` pixels; the end, which tells folders apart, gets the larger part."""
    if measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:                                     # the most characters that fit
        n = (lo + hi + 1) // 2
        head = n // 4
        if measure(text[:head] + '\u2026' + text[len(text) - (n - head):]) <= width:
            lo = n
        else:
            hi = n - 1
    head = lo // 4
    return text[:head] + '\u2026' + text[len(text) - (lo - head):] if lo else '\u2026'


# ---------------------------------------------------------------- images
# Python may finalise a PhotoImage in *any* thread (cyclic garbage is collected by whichever thread happens to allocate).
# PhotoImage.__del__ calls Tk, and a Tk call from a worker thread while the main thread is busy hangs: the loading thread of
# the main window hung in a test exactly like that.  A SafePhoto freed off the main thread is parked and released by the
# main thread (``release_pending_images``) the next time it draws.
_PENDING_IMAGES = []


class SafePhoto(ImageTk.PhotoImage):
    def __del__(self):
        if threading.current_thread() is threading.main_thread():
            ImageTk.PhotoImage.__del__(self)
        else:
            _PENDING_IMAGES.append(self)             # resurrected: Python calls __del__ only once per object


def release_pending_images():
    """Free the images that were finalised in another thread (call from the main thread)."""
    while _PENDING_IMAGES:
        ImageTk.PhotoImage.__del__(_PENDING_IMAGES.pop())
