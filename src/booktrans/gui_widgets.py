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
SCHEMES = {
    'ink': dict(
        BG='#0c0c0c', PANEL='#242424', HOVER='#303030', OFF='#121212', FIELD='#171717', BORDER='#2d2d2d', LINE='#5a5956',
        FG='#ececea', MUTED='#9a9993', SEL_BG='#4a3228', SEL_FG='#fff8f4', CANVAS_BG='#050505',
        ACCENT='#d97757', ACCENT_HOVER='#e58b6d', ON_ACCENT='#1a0d07',
        OK='#7fb685', WARN='#e0a94a', FAIL='#ef7d74', TINT_ATTENTION='#3b1c1a', TINT_WATCH='#33290f', FIND_BG='#5d4e12', FIND_CUR_BG='#94530f',
        INFO_BG='#141414', STEP_BG='#1a1a1a', STEP_HOVER='#262626', STEP_NEXT='#da7858',
        JSON_KEY='#7fb4e6', JSON_STR='#90c997', JSON_NUM='#e5a663', JSON_LIT='#bd96dc'),
    'graphite': dict(
        BG='#1f1f1f', PANEL='#333334', HOVER='#3e3e40', OFF='#252525', FIELD='#282829', BORDER='#3a3a3b', LINE='#6a6a6c',
        FG='#e2e2e2', MUTED='#a3a3a3', SEL_BG='#1d4a75', SEL_FG='#ffffff', CANVAS_BG='#161616',
        ACCENT='#4ea1f3', ACCENT_HOVER='#6fb4f7', ON_ACCENT='#04182b',
        OK='#73c08a', WARN='#e2b04f', FAIL='#f58078', TINT_ATTENTION='#4a2528', TINT_WATCH='#453a1c', FIND_BG='#6b5a12', FIND_CUR_BG='#8f4f0c',
        INFO_BG='#262627', STEP_BG='#2c2c2d', STEP_HOVER='#373738', STEP_NEXT='#4fa2f4',
        JSON_KEY='#6db7fe', JSON_STR='#8fd694', JSON_NUM='#f0a860', JSON_LIT='#c893eb'),
    'paper': dict(
        BG='#faf8f3', PANEL='#e9e4d9', HOVER='#dfd9cb', OFF='#f3f0e8', FIELD='#fffefc', BORDER='#d8d2c4', LINE='#a39d8f',
        FG='#23221f', MUTED='#65625a', SEL_BG='#8f4427', SEL_FG='#fffffd', CANVAS_BG='#e4dfd3',
        ACCENT='#b5532f', ACCENT_HOVER='#9c4425', ON_ACCENT='#fffffe',
        OK='#2f7d46', WARN='#8a5b00', FAIL='#b83a30', TINT_ATTENTION='#f8dcd6', TINT_WATCH='#f7eac6', FIND_BG='#f6e27a', FIND_CUR_BG='#f3b45c',
        INFO_BG='#f1ede3', STEP_BG='#efebe1', STEP_HOVER='#e6e0d3', STEP_NEXT='#b6542f',
        JSON_KEY='#1f5f9e', JSON_STR='#2e7541', JSON_NUM='#96540f', JSON_LIT='#7a3fa3')}
SCHEME_TITLES = {'ink': 'Ink', 'graphite': 'Graphite', 'paper': 'Paper'}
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


def is_dark():
    return SCHEMES[_scheme]['BG'] < SCHEMES[_scheme]['FG']


use_scheme(DEFAULT_SCHEME)
SCHEME_NAMES = [*SCHEMES[DEFAULT_SCHEME], 'TREE_BG', 'TREE_FG', 'TREE_SEL_BG', 'TREE_SEL_FG', 'TEXT_BG', 'TEXT_FG', 'NOTE_FG']
# The colours from here on are the same in every scheme: they are seen on the page image.
# render window: outlines over the page image
CHECK_COLORS = {'collision': '#ff4d4d', 'overflow': '#ff8c1a', 'drift': '#c792ea', 'blank': '#6cb6ff',
                'loose': '#e6c229', 'tight': '#e6c229'}
AREA_COLORS = {'text': '#ffb02e', 'picture': '#c792ea'}                    # scan settings: areas marked by hand
# scan settings, strong markings: what the program found, by kind (areas.CLASSES); solid lines on paper, so darker than the others
FOUND_COLORS = {'text': '#1f6fd1', 'heading': '#d62f2f', 'caption': '#00897b', 'footnote': '#8d5524', 'entry': '#5b3fd6',
                'picture': '#d4149c', 'out': '#7d8288'}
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
    """With ``BOOKTRANS_DEBUG_EVENTS=1`` in the environment: print every mouse button and wheel event ``widget`` gets
    (type, button number, modifier state, wheel delta, position) and the Tk version, for diagnosing a platform."""
    if not os.environ.get('BOOKTRANS_DEBUG_EVENTS'):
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


def copy_to_clipboard(widget, text):
    widget.clipboard_clear()
    widget.clipboard_append(text)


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


class Legend(ttk.Frame):
    """The mark colours with their meaning (``short``: one word each, for narrow windows)."""

    SHORT = {'auto': 'auto', 'uncertain': 'uncertain', 'watch': 'watch', 'human': 'human', 'forward': 'forward'}

    def __init__(self, master, classes=('auto', 'uncertain', 'watch', 'human', 'forward'), short=False):
        super().__init__(master)
        for c in classes:
            tk.Label(self, text='\u25a0', fg=CLASS_COLORS[c], font=('TkDefaultFont', 14)).pack(side='left')
            ttk.Label(self, text=self.SHORT[c] if short else CLASS_LABELS[c]).pack(side='left', padx=(0, 12))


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


class InfoBar(tk.Frame):
    """One line of fields, each with a caption and one value.  The first field takes the room that is left and shortens its
    value in the middle; the others are as wide as their text, so that nothing ever wraps."""

    def __init__(self, master, on_first=None):
        super().__init__(master, background=INFO_BG)
        self.on_first = on_first                       # called on a click on the first value
        self.fields, self._full = {}, ''
        self._font = tkfont.nametofont('TkDefaultFont').copy()
        self._font.configure(size=11 if MAC else 9)

    def show(self, fields):
        """``fields``: [(key, caption, value, colour or None)]."""
        for w in self.winfo_children():
            w.destroy()
        self.fields = {}
        self._full = fields[0][2] if fields else ''
        # the last fields are packed first, from the right: in a narrow window it is the first one that gives way
        for k in range(len(fields) - 1, -1, -1):
            key, caption, value, colour = fields[k]
            f = tk.Frame(self, background=INFO_BG)
            f.pack(side='right' if k else 'left', fill='both' if not k else 'y', expand=not k)
            if k:
                tk.Frame(f, background=BG, width=2).pack(side='left', fill='y')
            tk.Label(f, text=caption, font=self._font, background=INFO_BG, foreground=MUTED, borderwidth=0).pack(side='left', padx=(8, 4), pady=6)
            v = tk.Label(f, text=value, font=self._font, background=INFO_BG, foreground=colour or FG, borderwidth=0, anchor='w')
            v.pack(side='left', padx=(0, 8), fill='x', expand=not k)
            if not k:
                v.configure(width=1)                   # its size comes from the bar, not from the text
                v.bind('<Configure>', lambda e: self._fit(e.width))
                if self.on_first:
                    v.configure(cursor='pointinghand' if MAC else 'hand2')
                    v.bind('<ButtonRelease-1>', lambda _e: self.on_first())
            self.fields[key] = v

    def _fit(self, width):
        v = next(reversed(self.fields.values()))       # the first field is made last
        text = shorten_middle(self._full, width - 2, self._font.measure)
        if v.cget('text') != text:
            v.configure(text=text)

    def value(self, key):
        """The whole value of a field ('' when there is no such field)."""
        if key not in self.fields:
            return ''
        return self._full if key == list(self.fields)[-1] else self.fields[key].cget('text')


class StepButton(tk.Canvas):
    """One step of the workflow row: its number and name, below them a mark and a short note.  The size never depends on the
    texts, so that a row of them (equal columns) looks even.  Works like a button: click, Tab with Return or space,
    ``invoke``, ``state``.  A canvas, for the rounded corners."""
    RADIUS = 8
    MARKS = {'done': '\u2713', 'todo': '\u25cf'}

    def __init__(self, master, number, text, command):
        super().__init__(master, background=BG, highlightthickness=0, borderwidth=0, takefocus=1, height=54, width=150)
        self.command, self._state, self._step, self._over, self._look = command, 'normal', '', False, None
        self.grid_propagate(False)
        small = tkfont.nametofont('TkDefaultFont').copy()
        small.configure(size=11 if MAC else 9)
        self._small = small
        self.columnconfigure(1, weight=1)
        for r in (0, 1):
            self.rowconfigure(r, weight=1, uniform='line')
        self.number = tk.Label(self, text=str(number), background=STEP_BG, foreground=MUTED, width=2, borderwidth=0)
        self.title = tk.Label(self, text=text, background=STEP_BG, foreground=FG, anchor='w', borderwidth=0)
        self.mark = tk.Label(self, background=STEP_BG, font=small, width=2, borderwidth=0)
        self.note = tk.Label(self, background=STEP_BG, foreground=MUTED, font=small, anchor='w', borderwidth=0)
        for w, r, c in ((self.number, 0, 0), (self.title, 0, 1), (self.mark, 1, 0), (self.note, 1, 1)):
            w.grid(row=r, column=c, sticky='sw' if r == 0 else 'nw',
                   padx=(7, 0) if c == 0 else (2, 7), pady=(5, 0) if r == 0 else (0, 5))      # clear of the frame
        for w in (self, self.number, self.title, self.mark, self.note):
            w.bind('<ButtonRelease-1>', self._released)
        self.bind('<Enter>', lambda _e: self._paint(True))
        self.bind('<Leave>', self._left)
        self.bind('<Configure>', lambda _e: self._draw())
        self.bind('<FocusIn>', lambda _e: self._draw())
        self.bind('<FocusOut>', lambda _e: self._draw())
        self.bind('<Return>', lambda _e: self.invoke())
        self.bind('<space>', lambda _e: self.invoke())

    def _left(self, e):
        """The pointer left the button; over one of its own texts it is still on it."""
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            self._paint(False)

    def _released(self, e):
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if 0 <= x < self.winfo_width() and 0 <= y < self.winfo_height():       # moved away before letting go: no click
            self.invoke()

    def invoke(self):
        if self._state != 'disabled':
            self.command()

    def show(self, step='', note=''):
        """``step``: 'done', 'todo' (the next one: framed), 'wait' or ''."""
        self._step = step
        self.mark.configure(text=self.MARKS.get(step, ''), foreground=STATUS_COLORS['ok'] if step == 'done' else STEP_NEXT)
        self.note.configure(text=note)
        self._draw()

    def _colour(self):
        return BG if self._state == 'disabled' else STEP_HOVER if self._over else STEP_BG

    def _draw(self):
        """The rounded box, as large as the widget is now."""
        framed, focus = self._step == 'todo', self.focus_get() is self
        size = max(self.winfo_width(), 2 * self.RADIUS), max(self.winfo_height(), 2 * self.RADIUS)
        look = size, self._colour(), STEP_NEXT if framed else LINE if focus else None, 2 if framed and focus else 1
        if look != self._look:
            self._look, self._box = look, SafePhoto(rounded_box(*look, radius=self.RADIUS), master=self)
            self.delete('frame')
            self.create_image(0, 0, image=self._box, anchor='nw', tags='frame')

    def _paint(self, over):
        self._over = over
        for w in (self.number, self.title, self.mark, self.note):
            w.configure(background=self._colour())
        self._draw()

    def set_state(self, state):
        self._state = state
        super().configure(takefocus=0 if state == 'disabled' else 1)
        self.title.configure(foreground=MUTED if state == 'disabled' else FG)
        self._paint(False)

    @property
    def state(self):
        return self._state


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
