"""The foot of the window: everything that reports is here, in two rows, each on a ground of its own colour
(``FOOT_BG`` of the scheme), with the logo at the right.

Row 1: the figures of the screen that is shown (``Fact``).  Row 2: what happens, coloured when it is a warning or an error; at the
right the progress of the program that runs, or the next step.  A click opens all figures and the last messages as text to copy, a right
click copies the message or the figure under the pointer.

``Foot`` only draws what it is told (``figures``, ``say``, ``progress``, ``next_step``); ``gui.MainWindow`` decides what that is.
"""
import collections
import time
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

import gui_widgets as gw
from gui_icons import ARCS, FILE, ICONS, icon_font

# level: None, 'ok', 'warn', 'fail'.  share: 0 to 1, drawn as a small bar.  more: only in the list that a click opens
Fact = collections.namedtuple('Fact', 'key label value level share more', defaults=(None, None, False))
ROW, SIZE, GAP = 26, 64, 3                            # height of a line, of the logo; between the two lines
FRAME = 40                                           # ms between two pictures of the wheel and the logo
STEP = 14                                            # degrees the wheel turns from one to the next
MEMORY = 40                                          # messages that are kept


class Logo(tk.Canvas):
    """The logo.  ``run``: the left page lights up, then the arrow from its start to its head, then the right page."""
    # part -> (its colour, how bright it is at rest, when its light begins, in seconds)
    PARTS = {'logo_book': ('LOGO_BOOK', 0.72, None), 'logo_left': ('LOGO_LEFT', 0.8, 0.0),
             **{'logo_arc%d' % (k + 1): ('LOGO_ARROW', 0.72, 0.5 + 0.11 * k) for k in range(ARCS)},
             'logo_head': ('LOGO_ARROW', 0.72, 0.5 + 0.11 * ARCS), 'logo_right': ('LOGO_RIGHT', 0.8, 1.35)}
    RISE, FALL, ROUND, DIM = 0.4, 1.2, 3.1, 0.34        # seconds up, down and for all of it; brightness of a part that waits
    LEVELS = 8                                          # pictures of the glow around a part, from faint to strong

    def __init__(self, master, size=SIZE):
        super().__init__(master, width=size, height=size, highlightthickness=0, borderwidth=0, background=gw.BG)
        self.size, self.at, self._glows = size, None, {}
        self.font = icon_font(self, size - 6)
        self.draw()

    def light(self, name):
        """How much a part is lit by the animation now, 0 to 1."""
        start = self.PARTS[name][2]
        if self.at is None or start is None:
            return 0.0
        t = self.at % self.ROUND - start
        x = t / self.RISE if t < self.RISE else 1 - (t - self.RISE) / self.FALL
        x = min(max(x, 0.0), 1.0)
        return x * x * (3 - 2 * x)                      # begins and ends softly

    def _look(self, name):
        """-> the colour of a part and the picture of its glow ('' for none)."""
        key, rest, start = self.PARTS[name]
        colour, on = getattr(gw, key), self.light(name)
        bright = rest if self.at is None or start is None else self.DIM + (1 - self.DIM) * on
        return gw.mix(gw.BG, colour, bright), self._glow(name, colour, round(on * self.LEVELS))

    def _glow(self, name, colour, level):
        if not level:
            return ''
        if (name, level) not in self._glows:
            em = self.size - 6
            m = Image.new('L', (self.size, self.size), 0)
            ImageDraw.Draw(m).text((3, 3), ICONS[name], font=ImageFont.truetype(str(FILE), em), fill=255, anchor='la')
            m = m.filter(ImageFilter.GaussianBlur(2.6)).point(lambda v, k=level / self.LEVELS: min(210, int(v * 1.7 * k)))
            im = Image.new('RGBA', m.size, colour)
            im.putalpha(m)
            self._glows[name, level] = ImageTk.PhotoImage(im, master=self)
        return self._glows[name, level]

    def draw(self):
        """All of it anew, in the colours of the scheme."""
        self.configure(background=gw.BG)
        self.delete('all')
        self._glows = {}
        if self.font is None:
            return
        c = self.size / 2
        for name in self.PARTS:                         # the glow is below all lines
            self.create_image(c, c, tags='glow_' + name)
        for name in self.PARTS:
            self.create_text(c, c, text=ICONS[name], font=self.font, tags=name)
        self._paint()

    def _paint(self):
        if self.font is not None:
            for name in self.PARTS:
                colour, glow = self._look(name)
                self.itemconfigure(name, fill=colour)
                self.itemconfigure('glow_' + name, image=glow)

    def step(self):
        self.at = (self.at or 0) + FRAME / 1000
        self._paint()

    def rest(self):
        if self.at is not None:
            self.at = None
            self._paint()


def draw_wheel(c, x, y, turned):
    """The wheel that turns while something runs; its left edge at ``x``, its middle at ``y``."""
    c.create_oval(x, y - 6, x + 12, y + 6, outline=gw.CANVAS_BG, width=2)
    c.create_arc(x, y - 6, x + 12, y + 6, start=-turned, extent=100, style='arc', outline=gw.ACCENT, width=2, tags='wheel')


class Wheel(tk.Canvas):
    """The wheel of the foot for a status line without a foot, in front of ``text``: there from ``start`` until ``busy()`` is false."""

    def __init__(self, master, text, busy):
        super().__init__(master, width=16, height=16, highlightthickness=0, borderwidth=0, background=gw.BG)
        self.text, self.busy, self.turned, self._due = text, busy, 0, None

    def start(self):
        if self._due is None:
            self.configure(background=gw.BG)                  # the colours may be others since
            self.delete('all')
            draw_wheel(self, 2, 8, self.turned)
            self.pack(side='left', padx=(0, 6), before=self.text)
            self._due = self.after(FRAME, self._turn)

    def _turn(self):
        self._due = None
        if not self.busy():
            self.pack_forget()
            return
        self.turned = (self.turned + STEP) % 360
        self.itemconfigure('wheel', start=-self.turned)
        self._due = self.after(FRAME, self._turn)


class Foot(tk.Frame):
    def __init__(self, master, logo=True):
        super().__init__(master, background=gw.BG)
        self.font = tkfont.nametofont('TkDefaultFont').copy()
        self.font.configure(size=12 if gw.MAC else 9)
        self.logo = Logo(self) if logo else None
        if logo:
            self.logo.pack(side='right', padx=(10, 12), pady=(2, 3))
        self.facts, self.text, self.level = [], '', None
        self.history = collections.deque(maxlen=MEMORY)       # (time, text, level)
        self.share, self.note, self.next = None, '', None
        self.busy, self._wheel, self._due, self._panel = False, 0, None, None
        self.top = tk.Canvas(self, height=ROW, highlightthickness=0, borderwidth=0, background=gw.BG)
        self.top.pack(fill='x', padx=(8, 0), pady=(6, GAP))
        self.row = tk.Canvas(self, height=ROW, highlightthickness=0, borderwidth=0, background=gw.BG)
        self.row.pack(fill='x', padx=(8, 0), pady=(0, 6))
        for c in (self.top, self.row):
            c.bind('<Configure>', lambda _e: self.draw())
            c.bind('<ButtonRelease-1>', self._clicked)
        self.hidden, self._places = 0, []                     # figures that did not fit; (left, right, figure) of the others
        gw.copy_menu(self.top, lambda e: [('Copy \u201c%s\u201d' % shorten(v, 300, self.font.measure), v) for v in [self.figure_at(e.x)]]
                     + [('Copy everything', self.as_text())])
        gw.copy_menu(self.row, lambda _e: [('Copy message', self.text), ('Copy everything', self.as_text())])

    # ---------------------------------------------------------------- what is shown
    def figures(self, facts):
        facts = [f if isinstance(f, Fact) else Fact(*f) for f in facts]
        if facts != self.facts:
            self.facts = facts
            self._draw_top()
            self._fill_panel()

    def value(self, key):
        """What the figure ``key`` says ('' when there is none)."""
        return next((str(f.value) for f in self.facts if f.key == key), '')

    def figure_at(self, x):
        """The value of the figure at ``x`` of the first row ('' beside them)."""
        return next((str(f.value) for left, right, f in self._places if left <= x <= right), '')

    def as_text(self):
        """All figures, the message and the messages before it, one in a line."""
        past = ['%s  %s' % (when, text) for when, text, _level in reversed(self.history)]
        return '\n'.join(['%s: %s' % (f.label, f.value) for f in self.facts] + [self.text] * bool(self.text)
                         + ['', 'Messages'] * bool(past) + past)

    def note_down(self, text, level=None):
        """Keep a message in the list that a click opens."""
        if text and (not self.history or self.history[-1][1:] != (text, level)):
            self.history.append((time.strftime('%H:%M'), text, level))
            self._fill_panel()

    def say(self, text, level=None):
        if (text, level) != (self.text, self.level):
            self.text, self.level = text, level
            self._draw_row()

    def progress(self, busy, share=None, note=''):
        """``share``: 0 to 1, None: not known (only the wheel turns); ``note``: beside the bar, such as the time that is left."""
        if (busy, share, note) != (self.busy, self.share, self.note):
            self.busy, self.share, self.note = busy, share, note
            self._draw_row()
        if busy and self._due is None:
            self._due = self.after(FRAME, self._turn)

    def next_step(self, text='', command=None):
        if (text, command) != (self.next or ('', None)):
            self.next = (text, command) if text else None
            self._draw_row()

    def _turn(self):
        self._due = None
        if not self.busy:
            if self.logo:
                self.logo.rest()
            return
        self._wheel = (self._wheel + STEP) % 360
        if self.winfo_viewable():
            self.row.itemconfigure('wheel', start=-self._wheel)
            if self.logo:
                self.logo.step()
        self._due = self.after(FRAME, self._turn)

    # ---------------------------------------------------------------- drawing
    def draw(self):
        for w in (self, self.top, self.row):
            w.configure(background=gw.BG)
        self._draw_top()
        self._draw_row()
        if self.logo:
            self.logo.draw()

    def _draw_top(self):
        c, x, y = self.top, 10, ROW // 2
        c.delete('all')
        gw.rounded_ground(c, max(c.winfo_width(), 1), ROW, gw.FOOT_BG)
        width, shown = max(c.winfo_width(), 1), [f for f in self.facts if not f.more]
        room, self.hidden, self._places = self.font.measure('+99') + 14, 0, []
        for k, f in enumerate(shown):
            value = str(f.value)
            w = self.font.measure(f.label) + 6 + self.font.measure(value) + (46 if f.share is not None else 0)
            if x + w > width - (room if k < len(shown) - 1 else 0):
                self.hidden = len(shown) - k
                c.create_text(x, y, text='+%d' % self.hidden, anchor='w', font=self.font, fill=gw.ACCENT, tags='more')
                break
            self._places.append((x, x + w, f))
            c.create_text(x, y, text=f.label, anchor='w', font=self.font, fill=gw.MUTED, tags='label')
            x += self.font.measure(f.label) + 6
            if f.share is not None:
                self._bar(c, x, y, 38, 4, f.share)
                x += 46
            c.create_text(x, y, text=value, anchor='w', font=self.font, fill=gw.STATUS_COLORS[f.level] if f.level else gw.FG, tags='value')
            x += self.font.measure(value) + 20

    @staticmethod
    def _bar(c, x, y, w, h, share):
        c.create_line(x, y, x + w, y, width=h, capstyle='round', fill=gw.CANVAS_BG, tags='bar')
        if share > 0:
            c.create_line(x, y, x + max(1, w * min(share, 1)), y, width=h, capstyle='round', fill=gw.ACCENT, tags='done')

    def _draw_row(self):
        c, y = self.row, ROW // 2
        c.delete('all')
        width = max(c.winfo_width(), 1)
        gw.rounded_ground(c, width, ROW, gw.TINT_ATTENTION if self.level == 'fail' else gw.FOOT_BG)
        right = width - 10
        if self.busy:
            if self.note:
                c.create_text(right, y, text=self.note, anchor='e', font=self.font, fill=gw.MUTED)
                right -= self.font.measure(self.note) + 12
            if self.share is not None:
                c.create_text(right, y, text='%d%%' % (100 if self.share >= 1 else min(99, round(self.share * 100))), anchor='e', font=self.font, fill=gw.FG, tags='percent')
                right -= self.font.measure('100%') + 10
                w = min(200, width // 5)
                self._bar(c, right - w, y, w, 6, self.share)
                right -= w + 16
        elif self.next:
            c.create_text(right, y, text=self.next[0], anchor='e', font=self.font, fill=gw.FG, tags='next')
            right -= self.font.measure(self.next[0]) + 6
            c.create_text(right, y, text='Next', anchor='e', font=self.font, fill=gw.MUTED, tags='next')
            right -= self.font.measure('Next') + 16
        x, colour = 10, gw.STATUS_COLORS.get(self.level, gw.MUTED) if self.level else gw.MUTED
        if self.busy:
            draw_wheel(c, x, y, self._wheel)
            x += 21
        elif self.text and self.level:
            c.create_oval(x, y - 3, x + 7, y + 4, width=0, fill=colour, tags='dot')
            x += 15
        c.create_text(x, y, text=shorten(self.text, right - x, self.font.measure), anchor='w', font=self.font,
                      fill=colour if self.level else gw.FG, tags='text')

    # ---------------------------------------------------------------- the list a click opens
    def _clicked(self, e):
        if e.widget is self.row and self.next and not self.busy and 'next' in self.row.gettags('current'):
            self.next[1]()
        elif self._panel is None:
            self.open_panel()
        else:
            self.close_panel()

    def open_panel(self):
        top = self.winfo_toplevel()
        p = self._panel = tk.Frame(top, background=gw.PANEL, padx=14, pady=10)
        t = self._list = tk.Text(p, background=gw.PANEL, foreground=gw.FG, font=self.font, relief='flat', borderwidth=0, highlightthickness=0,
                                 wrap='word', selectbackground=gw.SEL_BG, selectforeground=gw.SEL_FG, spacing1=2, spacing3=2, cursor='xterm')
        t.pack(fill='both', expand=True)
        t.bind('<Escape>', lambda _e: self.close_panel())
        gw.copy_menu(t, lambda _e: [('Copy', t.get('sel.first', 'sel.last') if t.tag_ranges('sel') else ''), ('Copy everything', self.as_text())])
        self._fill_panel()
        x, y = self.winfo_rootx() - top.winfo_rootx() + 10, self.winfo_rooty() - top.winfo_rooty()
        p.place(x=x, y=y - 4, anchor='sw', width=min(720, self.winfo_width() - 20), height=min(360, y - 60))
        p.lift()
        t.focus_set()

    def close_panel(self):
        if self._panel is not None:
            self._panel.destroy()
            self._panel = None

    def _fill_panel(self):
        if self._panel is None:
            return
        t = self._list
        tab = max([self.font.measure(f.label) for f in self.facts] + [60]) + 24
        t.configure(state='normal', tabs=(tab,))
        t.delete('1.0', 'end')
        t.tag_configure('line', lmargin2=tab)                 # a long value goes on below itself
        t.tag_configure('muted', foreground=gw.MUTED)
        for level in ('ok', 'warn', 'fail'):
            t.tag_configure(level, foreground=gw.STATUS_COLORS[level])
        for f in self.facts:
            t.insert('end', '%s\t' % f.label, ('muted', 'line'), '%s\n' % f.value, (f.level or 'line', 'line'))
        if self.history:
            t.insert('end', '\nMessages\n', 'muted')
        for when, text, level in reversed(self.history):
            t.insert('end', '%s\t' % when, ('muted', 'line'), text + '\n', (level or 'line', 'line'))
        t.configure(state='disabled')


def shorten(text, width, measure):
    """``text`` cut at the end (…) to at most ``width`` pixels."""
    text = ' '.join(text.split())
    if measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        n = (lo + hi + 1) // 2
        lo, hi = (n, hi) if measure(text[:n].rstrip() + '\u2026') <= width else (lo, n - 1)
    return text[:lo].rstrip() + '\u2026' if lo else ''
