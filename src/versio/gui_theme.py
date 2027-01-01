"""The look of the program: flat ttk controls in one of the colour schemes (``gui_widgets.SCHEMES``), changed while it runs.

The controls are drawn (rounded, no 3D edges) as small images that ttk stretches.  Changing the scheme repaints these images
and gives every widget that has a colour of the old scheme the same one of the new scheme.
"""
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

import gui_macos
import gui_widgets as gw

THEME = 'versio'
HERE = Path(__file__).resolve().parent
K = gw.K
PER_ROW = 4                                          # small pictures beside each other in the settings


def _check(on, disabled):
    fill = (gw.BORDER if disabled else gw.ACCENT) if on else gw.FIELD
    im = gw.rounded_box((22, 16), None, radius=0).resize((22 * K, 16 * K))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 16 * K - 1, 16 * K - 1), 4 * K, fill=fill, outline=fill if on else gw.LINE, width=K)
    if on:
        d.line([(4 * K, 8.4 * K), (7 * K, 11.4 * K), (12.2 * K, 5 * K)], fill=gw.MUTED if disabled else gw.ON_ACCENT, width=int(1.8 * K), joint='curve')
    return im.resize((22, 16), Image.LANCZOS)


def _radio(on, disabled):
    im = Image.new('RGBA', (22 * K, 16 * K), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if on:
        d.ellipse((0, 0, 16 * K - 1, 16 * K - 1), fill=gw.BORDER if disabled else gw.ACCENT)
        d.ellipse((5 * K, 5 * K, 11 * K - 1, 11 * K - 1), fill=gw.MUTED if disabled else gw.ON_ACCENT)
    else:
        d.ellipse((0, 0, 16 * K - 1, 16 * K - 1), fill=gw.FIELD, outline=gw.LINE, width=K)
    return im.resize((22, 16), Image.LANCZOS)


def _arrow(colour, size=(20, 16)):
    im = Image.new('RGBA', (size[0] * K, size[1] * K), (0, 0, 0, 0))
    x, y = size[0] / 2 - 2, size[1] / 2
    ImageDraw.Draw(im).line([((x - 4) * K, (y - 2) * K), (x * K, (y + 2) * K), ((x + 4) * K, (y - 2) * K)], fill=colour, width=int(1.5 * K), joint='curve')
    return im.resize(size, Image.LANCZOS)


def _tab(line):
    im = Image.new('RGBA', (24, 24), (0, 0, 0, 0))
    if line:
        ImageDraw.Draw(im).rectangle((8, 22, 15, 23), fill=line)
    return im


def _thumb(colour, across):
    return gw.rounded_box((10, 24) if across else (24, 10), colour, radius=3, inset=2)


def _pictures():
    """name -> image, in the present scheme."""
    b = (24, 24)
    return {
        'btn': gw.rounded_box(b, gw.PANEL), 'btn-over': gw.rounded_box(b, gw.HOVER), 'btn-down': gw.rounded_box(b, gw.BORDER),
        'btn-focus': gw.rounded_box(b, gw.PANEL, gw.LINE), 'btn-off': gw.rounded_box(b, gw.OFF),
        'acc': gw.rounded_box(b, gw.ACCENT), 'acc-over': gw.rounded_box(b, gw.ACCENT_HOVER), 'acc-focus': gw.rounded_box(b, gw.ACCENT, gw.FG),
        'icon': gw.rounded_box(b, None), 'icon-focus': gw.rounded_box(b, None, gw.LINE),
        'field': gw.rounded_box(b, gw.FIELD, gw.BORDER), 'field-focus': gw.rounded_box(b, gw.FIELD, gw.ACCENT), 'field-off': gw.rounded_box(b, gw.OFF, gw.BORDER),
        'arrow': _arrow(gw.MUTED), 'arrow-off': _arrow(gw.BORDER),
        'chk': _check(False, False), 'chk-on': _check(True, False), 'chk-off': _check(False, True), 'chk-on-off': _check(True, True),
        'rad': _radio(False, False), 'rad-on': _radio(True, False), 'rad-off': _radio(False, True), 'rad-on-off': _radio(True, True),
        'line': Image.new('RGBA', (1, 1), gw.BORDER), 'tab': _tab(None), 'tab-on': _tab(gw.ACCENT),
        'v': _thumb(gw.BORDER, True), 'v-over': _thumb(gw.LINE, True), 'v-none': _thumb(None, True),
        'h': _thumb(gw.BORDER, False), 'h-over': _thumb(gw.LINE, False), 'h-none': _thumb(None, False)}


def _make_elements(st, i):
    """The drawn parts of the controls, once per program; ``i``: name -> image."""
    box = dict(border=8, padding=(6, 3), sticky='nsew')
    st.element_create('Flat.button', 'image', i['btn'], ('disabled', i['btn-off']), ('pressed', i['btn-down']), ('active', i['btn-over']),
                      ('focus', i['btn-focus']), **box)
    st.element_create('Accent.button', 'image', i['acc'], ('disabled', i['btn-off']), ('pressed', i['acc-over']), ('active', i['acc-over']),
                      ('focus', i['acc-focus']), **box)
    st.element_create('Icon.button', 'image', i['icon'], ('disabled', i['icon']), ('pressed', i['btn-down']), ('active', i['btn-over']),
                      ('focus', i['icon-focus']), **box)
    st.element_create('Flat.field', 'image', i['field'], ('disabled', i['field-off']), ('focus', i['field-focus']), border=8, padding=(3, 2), sticky='nsew')
    st.element_create('Flat.line', 'image', i['line'], sticky='nsew')
    for name in ('Combobox.downarrow', 'Menubutton.indicator'):
        st.element_create(name, 'image', i['arrow'], ('disabled', i['arrow-off']), sticky='')
    for name, p in (('Checkbutton.indicator', 'chk'), ('Radiobutton.indicator', 'rad')):
        st.element_create(name, 'image', i[p], ('disabled', 'selected', i[p + '-on-off']), ('disabled', i[p + '-off']), ('selected', i[p + '-on']), sticky='w')
    st.element_create('Flat.tab', 'image', i['tab'], ('selected', i['tab-on']), border=(8, 4, 8, 3), sticky='nsew')
    for name, p, border in (('Vertical.Scrollbar.thumb', 'v', (0, 6)), ('Horizontal.Scrollbar.thumb', 'h', (6, 0))):
        st.element_create(name, 'image', i[p], ('disabled', i[p + '-none']), ('pressed', i[p + '-over']), ('active', i[p + '-over']),
                          border=border, sticky='nsew')


def _layouts(st):
    def nested(*names):
        head, rest = names[0], names[1:]
        return [(head, {'sticky': 'nswe', **({'children': nested(*rest)} if rest else {})})]
    st.layout('TButton', nested('Flat.button', 'Button.padding', 'Button.label'))
    st.layout('Accent.TButton', nested('Accent.button', 'Button.padding', 'Button.label'))
    st.layout('Icon.TButton', nested('Icon.button', 'Button.padding', 'Button.label'))
    st.layout('TMenubutton', [('Flat.button', {'sticky': 'nswe', 'children': [
        ('Menubutton.indicator', {'side': 'right', 'sticky': ''}), ('Menubutton.padding', {'expand': 1, 'sticky': 'we', 'children': [
            ('Menubutton.label', {'side': 'left', 'sticky': ''})]})]})])
    st.layout('TEntry', nested('Flat.field', 'Entry.padding', 'Entry.textarea'))
    st.layout('TCombobox', [('Flat.field', {'sticky': 'nswe', 'children': [
        ('Combobox.downarrow', {'side': 'right', 'sticky': 'ns'}), ('Combobox.padding', {'expand': 1, 'sticky': 'nswe', 'children': [
            ('Combobox.textarea', {'sticky': 'nswe'})]})]})])
    st.layout('TNotebook.Tab', nested('Flat.tab', 'Notebook.padding', 'Notebook.label'))
    for way in ('Horizontal', 'Vertical'):
        st.layout(way + '.TSeparator', nested('Flat.line'))
    st.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
        ('Vertical.Scrollbar.thumb', {'expand': 1, 'sticky': 'nswe'})]})])
    st.layout('Horizontal.TScrollbar', [('Horizontal.Scrollbar.trough', {'sticky': 'we', 'children': [
        ('Horizontal.Scrollbar.thumb', {'expand': 1, 'sticky': 'nswe'})]})])
    st.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
    st.layout('Treeview.Heading', [('Treeheading.cell', {'sticky': 'nswe'}), ('Treeheading.padding', {'sticky': 'nswe', 'children': [
        ('Treeheading.image', {'side': 'right', 'sticky': ''}), ('Treeheading.text', {'sticky': 'we'})]})])


def _colours(root, st):
    """The colours of the ttk styles, and of the Tk widgets that are made from now on (option database)."""
    root.configure(background=gw.BG)
    for pat, val in (('*Background', gw.BG), ('*Foreground', gw.FG), ('*selectBackground', gw.SEL_BG), ('*selectForeground', gw.SEL_FG),
                     ('*insertBackground', gw.FG), ('*highlightBackground', gw.BG), ('*activeBackground', gw.PANEL),
                     ('*activeForeground', gw.FG), ('*disabledForeground', gw.MUTED), ('*Text.background', gw.FIELD),
                     ('*Text.foreground', gw.FG), ('*Canvas.background', gw.CANVAS_BG), ('*Listbox.background', gw.FIELD),
                     ('*TCombobox*Listbox.background', gw.FIELD), ('*TCombobox*Listbox.foreground', gw.FG),
                     ('*TCombobox*Listbox.selectBackground', gw.SEL_BG), ('*TCombobox*Listbox.selectForeground', gw.SEL_FG)):
        root.option_add(pat, val)
    st.configure('.', background=gw.BG, foreground=gw.FG, fieldbackground=gw.FIELD, bordercolor=gw.BG, darkcolor=gw.BG,
                 lightcolor=gw.BG, troughcolor=gw.BG, insertcolor=gw.FG, selectbackground=gw.SEL_BG, selectforeground=gw.SEL_FG,
                 focuscolor=gw.LINE, borderwidth=0)
    st.map('.', foreground=[('disabled', gw.MUTED)], background=[])
    st.configure('TButton', background=gw.BG, foreground=gw.FG, padding=(6, 0), anchor='center')
    st.map('TButton', background=[], foreground=[('disabled', gw.MUTED)])
    st.configure('Accent.TButton', foreground=gw.ON_ACCENT)
    st.map('Accent.TButton', foreground=[('disabled', gw.MUTED)])
    st.configure('Icon.TButton', foreground=gw.MUTED, padding=(1, 0))
    st.map('Icon.TButton', foreground=[('disabled', gw.LINE), ('selected', gw.ACCENT), ('active', gw.FG)])
    st.configure('TMenubutton', background=gw.BG, foreground=gw.FG, padding=(6, 0))
    st.map('TMenubutton', background=[], foreground=[('disabled', gw.MUTED)])
    for w in ('TCheckbutton', 'TRadiobutton'):
        st.configure(w, background=gw.BG, foreground=gw.FG, padding=(0, 2))
        st.map(w, background=[], foreground=[('disabled', gw.MUTED)])
    st.configure('TEntry', foreground=gw.FG, insertcolor=gw.FG, padding=(3, 1))
    st.configure('TCombobox', foreground=gw.FG, selectbackground=gw.FIELD, selectforeground=gw.FG, padding=(3, 1))
    st.map('TCombobox', foreground=[('disabled', gw.MUTED), ('readonly', gw.FG)], fieldbackground=[],
           selectbackground=[('readonly', gw.FIELD)], selectforeground=[('disabled', gw.MUTED), ('readonly', gw.FG)])
    st.configure('TNotebook', background=gw.BG)
    st.configure('TNotebook.Tab', background=gw.BG, foreground=gw.MUTED, padding=(2, 2))
    st.map('TNotebook.Tab', background=[], foreground=[('selected', gw.FG), ('active', gw.FG)], expand=[], padding=[], lightcolor=[], bordercolor=[])
    st.configure('Treeview', rowheight=24, background=gw.TREE_BG, fieldbackground=gw.TREE_BG, foreground=gw.TREE_FG)
    st.configure('Treeview.Heading', background=gw.BG, foreground=gw.MUTED, padding=(4, 4))
    st.map('Treeview', background=[('selected', gw.TREE_SEL_BG)], foreground=[('selected', gw.TREE_SEL_FG)])
    st.map('Treeview.Heading', background=[], foreground=[('active', gw.FG)])
    for w in ('Vertical.TScrollbar', 'Horizontal.TScrollbar'):
        st.configure(w, background=gw.BG, troughcolor=gw.BG, bordercolor=gw.BG)
        st.map(w, background=[])
    st.configure('TPanedwindow', background=gw.BG)
    st.configure('Sash', sashthickness=6, gripcount=0, background=gw.BG, bordercolor=gw.BG, lightcolor=gw.BG)
    st.configure('TLabelframe', background=gw.BG, bordercolor=gw.BG, relief='flat')
    st.configure('TLabelframe.Label', background=gw.BG, foreground=gw.MUTED)


def _recolour(root, old, new):
    """Every widget that has a colour of the scheme ``old`` gets the same one of ``new``: its options, the items of a canvas,
    the tags of a text or a list.  Colours that belong to no scheme (marks on the page image) stay."""
    to = {a: b for a, b in zip(old, new) if a != b}
    tk_ = root.tk

    def change(get, put):
        opts = []
        for o in tk_.splitlist(get):
            o = tk_.splitlist(o)
            if len(o) == 5 and str(o[4]) in to:
                opts += [str(o[0]), to[str(o[4])]]
        if opts:
            tk_.call(*put, *opts)

    def walk(w):
        cls = tk_.call('winfo', 'class', w)
        if cls == 'Swatch':
            return
        change(tk_.call(w, 'configure'), (w, 'configure'))
        if cls == 'Canvas':
            for item in tk_.splitlist(tk_.call(w, 'find', 'all')):
                change(tk_.call(w, 'itemconfigure', item), (w, 'itemconfigure', item))
        elif cls in ('Text', 'Treeview'):
            for tag in tk_.splitlist(tk_.call(w, 'tag', 'names')):
                if cls == 'Text':
                    change(tk_.call(w, 'tag', 'configure', tag), (w, 'tag', 'configure', tag))
                else:
                    for o in ('-foreground', '-background'):
                        v = str(tk_.call(w, 'tag', 'configure', tag, o))
                        if v in to:
                            tk_.call(w, 'tag', 'configure', tag, o, to[v])
        for c in tk_.splitlist(tk_.call('winfo', 'children', w)):
            walk(str(c))
    walk('.')


def _tell_modules():
    """The modules of the program import the colours by name: give them the new ones."""
    for m in list(sys.modules.values()):
        f = getattr(m, '__file__', None)
        if m is not gw and f and Path(f).name.startswith('gui') and Path(f).resolve().parent == HERE:
            for name in gw.SCHEME_NAMES:
                if name in vars(m):
                    setattr(m, name, getattr(gw, name))


def _dress(top, tries=0):
    """The title bar of a window.  ``tries``: how often to look again while it is not on the screen yet."""
    try:
        if not top.winfo_exists() or top.wm_overrideredirect() or getattr(top, '_bar', None) == gw.scheme():
            return
        if top.winfo_viewable():
            gui_macos.blend_title_bar(top, gw.BG, gw.is_dark(), hide_title=isinstance(top, tk.Tk))
            top._bar = gw.scheme()
        elif tries:
            top.after(100, _dress, top, tries - 1)
    except tk.TclError:                              # closed meanwhile
        pass


def _shown(e):
    if isinstance(e.widget, (tk.Tk, tk.Toplevel)):
        _dress(e.widget, 20)


def set_scheme(root, name):
    """Show the whole program in a colour scheme: at the start (makes the theme) and at any later time.
    'clam' is the base on every system: the native macOS theme ignores most colours."""
    st = ttk.Style(root)
    old = gw.scheme_colours()
    gw.use_scheme(name)
    first = THEME not in st.theme_names()
    if first:
        root._theme_images = {k: ImageTk.PhotoImage(im, master=root) for k, im in _pictures().items()}
        st.theme_create(THEME, parent='clam')
        st.theme_use(THEME)
        _make_elements(st, root._theme_images)
        _layouts(st)
        root.bind_all('<Map>', _shown, add='+')
        root.after_idle(_dress, root, 50)            # the main window can be on the screen before this
    else:
        for k, im in _pictures().items():
            root._theme_images[k].paste(im)
    _colours(root, st)
    _tell_modules()
    if not first:
        _recolour(root, old, gw.scheme_colours())
        todo = [root]
        while todo:
            w = todo.pop()
            todo += w.winfo_children()
            if isinstance(w, (tk.Tk, tk.Toplevel)):
                _dress(w)
        root.event_generate('<<SchemeChanged>>')
    return st


class SchemePicker(ttk.Frame):
    """The colour schemes as small pictures of the window, with their names; ``variable`` has the chosen one."""

    def __init__(self, master, variable):
        super().__init__(master)
        self.variable, self.swatches = variable, {}
        for k, (name, s) in enumerate(gw.SCHEMES.items()):
            box = tk.Frame(self, class_='Swatch')                    # _recolour leaves it alone
            row, col = divmod(k, PER_ROW)
            box.grid(row=2 * row, column=col, padx=(0, 12), pady=(14 if row else 0, 0))
            c = tk.Canvas(box, width=128, height=78, highlightthickness=0, borderwidth=0, background=s['BG'], cursor='hand2')
            c.pack()
            c.create_rectangle(0, 0, 16, 80, fill=s['PANEL'], width=0)
            c.create_rectangle(28, 14, 100, 18, fill=s['FG'], width=0)
            c.create_rectangle(28, 28, 64, 32, fill=s['ACCENT'], width=0)
            c.create_rectangle(28, 42, 116, 44, fill=s['MUTED'], width=0)
            c.create_rectangle(28, 52, 92, 54, fill=s['MUTED'], width=0)
            c.create_rectangle(1, 1, 127, 77, outline=s['BORDER'], width=1, tags='edge')
            c.bind('<Button-1>', lambda _e, n=name: self.variable.set(n))
            self.swatches[name] = c
            ttk.Radiobutton(self, text=gw.SCHEME_TITLES[name], value=name, variable=variable).grid(row=2 * row + 1, column=col, sticky='w', pady=(6, 0))
        self._trace = variable.trace_add('write', lambda *_: self._mark())
        self._mark()

    def _mark(self):
        for name, c in self.swatches.items():
            if c.winfo_exists():
                on = name == self.variable.get()
                c.itemconfigure('edge', outline=gw.SCHEMES[name]['ACCENT' if on else 'BORDER'], width=2 if on else 1)
