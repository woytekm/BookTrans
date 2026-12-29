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

from PIL import ImageTk

MAC = sys.platform == 'darwin'
MOD = 'Command' if MAC else 'Control'          # key modifier of the shortcuts
MOD_LABEL = 'Cmd' if MAC else 'Ctrl'

# Mark classes (pageindex.CLASSES): one colour each, used by the legend, the page list and, later, the page image.
CLASS_COLORS = {'auto': '#1f6fd1', 'uncertain': '#d62f2f', 'watch': '#e69f00', 'human': '#1f8f43',
                'forward': '#8ee07f'}
CLASS_LABELS = {'auto': 'corrected automatically', 'uncertain': 'uncertain: please check',
                'watch': 'watch: probably fine', 'human': 'decided by a human',
                'forward': 'forward autocorrect: please check'}
# The whole GUI is dark.  One palette; nothing else in the GUI hard-codes a colour (a test checks that).
BG, PANEL, FIELD, BORDER = '#1e1f22', '#2b2d30', '#26282b', '#43464b'     # window, buttons/headings, entries/lists/text, lines
FG, MUTED, SEL_BG, SEL_FG = '#e4e6e8', '#9ea3a8', '#2f5d9a', '#ffffff'    # text, secondary text, selection
CANVAS_BG = '#141518'                                                      # behind the page image
STATUS_COLORS = {'ok': '#6fcf7f', 'warn': '#f0b040', 'fail': '#ff7b72', 'info': MUTED}
ROW_TINT = {'attention': '#4a2528', 'watch': '#4a3e1c'}                    # rows of the page list: uncertain words / watch only
TREE_BG, TREE_FG, TREE_SEL_BG, TREE_SEL_FG = FIELD, FG, SEL_BG, SEL_FG     # list widgets
TEXT_BG, TEXT_FG = FIELD, FG
NOTE_FG = '#f0b040'                                                        # remarks such as "positions estimated"
FIND_BG, FIND_CUR_BG = '#6b5a12', '#a35d10'                                # search matches in a JSON view
# render window: outlines over the page image
CHECK_COLORS = {'collision': '#ff4d4d', 'overflow': '#ff8c1a', 'drift': '#c792ea', 'blank': '#6cb6ff',
                'loose': '#e6c229', 'tight': '#e6c229'}
AREA_COLORS = {'text': '#ffb02e', 'picture': '#c792ea'}                    # scan settings: areas marked by hand
# scan settings, strong markings: what the program found, by kind (areas.CLASSES); solid lines on paper, so darker than the others
FOUND_COLORS = {'text': '#1f6fd1', 'heading': '#d62f2f', 'caption': '#00897b', 'footnote': '#8d5524', 'entry': '#5b3fd6',
                'picture': '#d4149c', 'out': '#7d8288'}
INFO_BG = '#35383c'                                                        # main window: the bar with the facts of the project
STEP_BG, STEP_HOVER, STEP_NEXT = '#35383c', '#41454a', '#6ea8fe'           # main window: a step, mouse over it, frame of the next one
BLOCK_OUTLINE, SELECT_OUTLINE, ADJUSTED_OUTLINE = '#5a6f8a', '#33d17a', '#2fa8d6'

JSON_TOKEN = re.compile(r'(?P<key>"(?:[^"\\]|\\.)*"(?=\s*:))|(?P<str>"(?:[^"\\]|\\.)*")'
                        r'|(?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<lit>\btrue\b|\bfalse\b|\bnull\b)')
JSON_COLORS = {'key': '#6cb6ff', 'str': '#8fd694', 'num': '#f0a860', 'lit': '#c792ea'}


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


def apply_dark_theme(root):
    """Dark ttk and Tk styling for the whole application (call once, right after the root window exists).

    The 'clam' theme is used on every platform: the native macOS theme ignores most colour settings, which is how a
    light list with light text came about.  Tk widgets that are created later (Text, Canvas, Toplevel, Listbox and the
    drop-down list of a Combobox) take their colours from the option database set here."""
    st = ttk.Style(root)
    if 'clam' in st.theme_names():
        st.theme_use('clam')
    root.configure(background=BG)
    for pat, val in (('*Background', BG), ('*Foreground', FG), ('*selectBackground', SEL_BG), ('*selectForeground', SEL_FG),
                     ('*insertBackground', FG), ('*highlightBackground', BG), ('*activeBackground', PANEL),
                     ('*activeForeground', FG), ('*disabledForeground', MUTED), ('*Text.background', FIELD),
                     ('*Text.foreground', FG), ('*Canvas.background', CANVAS_BG), ('*Listbox.background', FIELD),
                     ('*TCombobox*Listbox.background', FIELD), ('*TCombobox*Listbox.foreground', FG),
                     ('*TCombobox*Listbox.selectBackground', SEL_BG), ('*TCombobox*Listbox.selectForeground', SEL_FG)):
        root.option_add(pat, val)
    st.configure('.', background=BG, foreground=FG, fieldbackground=FIELD, bordercolor=BORDER, darkcolor=BG,
                 lightcolor=BG, troughcolor=BG, insertcolor=FG, selectbackground=SEL_BG, selectforeground=SEL_FG,
                 focuscolor=BORDER)
    st.map('.', foreground=[('disabled', MUTED)])
    st.configure('TButton', background=PANEL, foreground=FG, bordercolor=BORDER, padding=(10, 3))
    st.map('TButton', background=[('pressed', SEL_BG), ('active', '#383b40'), ('disabled', BG)],
           foreground=[('disabled', MUTED)])
    for w in ('TCheckbutton', 'TRadiobutton'):
        st.configure(w, background=BG, foreground=FG, indicatorbackground=FIELD, indicatorforeground=FG)
        st.map(w, background=[('active', BG)], indicatorbackground=[('selected', SEL_BG), ('pressed', PANEL)])
    st.configure('TEntry', fieldbackground=FIELD, foreground=FG, insertcolor=FG, bordercolor=BORDER)
    st.configure('TCombobox', fieldbackground=FIELD, background=PANEL, foreground=FG, arrowcolor=FG, bordercolor=BORDER,
                 selectbackground=FIELD, selectforeground=FG)
    st.map('TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', FG)],
           background=[('active', '#383b40')], selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', FG)])
    st.configure('TNotebook', background=BG, bordercolor=BORDER)
    st.configure('TNotebook.Tab', background=PANEL, foreground=MUTED, padding=(12, 4), bordercolor=BORDER)
    st.map('TNotebook.Tab', background=[('selected', FIELD)], foreground=[('selected', FG)])
    st.configure('Treeview', rowheight=22, background=TREE_BG, fieldbackground=TREE_BG, foreground=TREE_FG, bordercolor=BORDER)
    st.configure('Treeview.Heading', background=PANEL, foreground=FG, bordercolor=BORDER, relief='flat')
    st.map('Treeview', background=[('selected', TREE_SEL_BG)], foreground=[('selected', TREE_SEL_FG)])
    st.map('Treeview.Heading', background=[('active', '#383b40')])
    st.configure('TScrollbar', background=PANEL, troughcolor=BG, arrowcolor=FG, bordercolor=BORDER)
    st.map('TScrollbar', background=[('active', '#4a4d52')])
    st.configure('TPanedwindow', background=BG)
    st.configure('Sash', sashthickness=6, background=BORDER)
    st.configure('TSeparator', background=BORDER)
    st.configure('TLabelframe', background=BG, bordercolor=BORDER)
    st.configure('TLabelframe.Label', background=BG, foreground=FG)
    return st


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
    RADIUS = 5
    MARKS = {'done': '\u2713', 'todo': '\u25cf'}

    def __init__(self, master, number, text, command):
        super().__init__(master, background=BG, highlightthickness=0, borderwidth=0, takefocus=1, height=54, width=150)
        self.command, self._state, self._step, self._over = command, 'normal', '', False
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
        """The rounded frame, as large as the widget is now."""
        self.delete('frame')
        framed = self._step == 'todo'
        line = 2 if framed or self.focus_get() is self else 1
        x, r = line / 2, self.RADIUS
        X, Y = self.winfo_width() - 1 - x, self.winfo_height() - 1 - x
        pts = [x + r, x, X - r, x, X, x, X, x + r, X, Y - r, X, Y, X - r, Y, x + r, Y, x, Y, x, Y - r, x, x + r, x, x]
        pts = [v for k in range(0, len(pts), 2) for v in pts[k:k + 2] * (1 if (pts[k] in (x, X) and pts[k + 1] in (x, Y)) else 2)]
        self.create_polygon(pts, smooth=True, fill=self._colour(), width=line, tags='frame',
                            outline=FG if self.focus_get() is self else STEP_NEXT if framed else BORDER)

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
