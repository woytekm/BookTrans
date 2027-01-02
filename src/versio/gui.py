#!/usr/bin/env python3
"""Versio GUI: projects, environment check, the list of processed pages and their JSON.

    python gui.py                    # start empty: File > New project / Open project
    python gui.py PROJECT            # open a project (its folder or project.json)
    python gui.py --demo /tmp/demo   # make (or reuse) a synthetic demo project and open it

Stage A of docs/GUI.md.  The window is a viewer over the files the pipeline wrote: it never changes them.
The page list shows, per processed page, how many words ``ocrfix.py`` corrected (auto) or flagged (uncertain,
watch) and how many a human decided; the tabs show the page JSON in three views.  Double-click a page (or Return)
opens it in *Correct words*.  Before the first run it lists the scans, and a double click opens their settings.

Needs tkinter and Pillow's ImageTk (``python envcheck.py`` says what is missing).
"""
import argparse
import os
import gc
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from PIL import ImageTk   # noqa: F401
except ImportError as e:
    sys.exit('The GUI needs tkinter and Pillow with ImageTk (%s).\n'
             '  MacPorts:  sudo port install py%d%d-tkinter\n  Pillow:    pip install Pillow\n'
             'Check everything with:  python envcheck.py' % (e, sys.version_info[0], sys.version_info[1]))

from gui_correction import CorrectionScreen          # noqa: E402
from gui_dialogs import AboutDialog, ClearDataDialog, CommandDialog, EnvWindow, NewProjectDialog, change_input_dir   # noqa: E402
from gui_run import RunScreen, TranslateScreen                          # noqa: E402
from gui_widgets import (MAC, MOD, MOD_LABEL, MUTED, ROW_TINT, STATUS_COLORS, TREE_FG, JsonView, copy_to_clipboard,   # noqa: E402
                         CLASS_COLORS, SafePhoto, human_bytes, redraw_shown, reveal_in_file_manager, run_async)
import gui_theme                                       # noqa: E402
import gui_widgets                                     # noqa: E402
import gui_macos                                       # noqa: E402
import gui_zoom                                        # noqa: E402
from gui_foot import Fact, Foot                         # noqa: E402
from gui_pages import PagePicture                       # noqa: E402
from gui_projects import ProjectsScreen                # noqa: E402
from gui_rail import Rail                              # noqa: E402
from gui_recent import RecentProjects                  # noqa: E402
import carry                                           # noqa: E402
import forward                                         # noqa: E402
import ocr_decisions                                   # noqa: E402
import scan_settings                                   # noqa: E402
import spending                                        # noqa: E402
import unit_edits                                      # noqa: E402
import version                                         # noqa: E402
import workflow                                        # noqa: E402
from pageindex import DocIndex                       # noqa: E402
from project import Project, ProjectError, tiffs_in, write_json   # noqa: E402

RECENT_FILE = HOME_RECENT = Path.home() / '.versio_gui.json'
EARLIER_RECENT = Path.home() / '.booktrans_gui.json'      # its name before 0.148: read until the new one is written, never changed
# (tree column id, heading, width, anchor, key in the page row)
COLUMNS = [('page', 'Page', 44, 'e', 'page'), ('side', '', 26, 'center', 'side'), ('source', 'Scan', 84, 'w', 'source'),
           ('blocks', 'Texts', 46, 'e', 'text_blocks'), ('figs', 'Pictures', 60, 'e', 'figures'), ('auto', 'Auto', 52, 'e', 'auto'),
           ('uncertain', 'Uncertain', 84, 'e', 'uncertain'), ('watch', 'Watch', 60, 'e', 'watch'), ('human', 'Human', 64, 'e', 'human'),
           ('forward', 'Forward', 70, 'e', 'forward')]
SCAN = 'scan:'                  # row ids of scans not processed yet (pages have their number)
RUNS = {'pipeline': 'pipeline', 'ocrfix': 'apply', 'translate': 'translate'}     # mode of a run -> its screen
MESSAGE_SECONDS = 6                    # a new message covers what a run is doing for this long

TABS = [('page', 'Page'), ('model', 'Page model'), ('review', 'Review JSON'), ('marks', 'Marks')]
TAB_HELP = {
    'page': '',
    'model': 'The page as stored in document.json: geometry, typography, blocks and OCR lines (raw OCR, never edited).',
    'review': 'What Correct words lets you edit: the units on this page; change "text", keep "text_raw" as the OCR evidence.',
    'marks': 'Every automatic correction and open flag on this page, with the line and character range it was found at.',
}


ICON = HERE.parent.parent / 'assets' / 'versio_icon.png'
ICON_BUSY = ICON.with_name('versio_icon_busy.png')


def _mac_app_name(name='Versio'):
    """macOS: the menu bar shows the bundle name, "Python" for a script.  With PyObjC installed (optional) the name is
    changed before Tk starts the application; without it nothing happens."""
    if not MAC:
        return
    try:
        from Foundation import NSBundle
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info['CFBundleName'] = name
    except Exception:                                # no PyObjC, or a bundle that refuses: keep "Python"
        pass


def _icon_image(root, path):
    """Tk 8.6 reads the PNG.  In Versio.app the tile is brought to the size it has in Versio.icns (make_icon.make_icns),
    or the icon would grow in the Dock when it changes."""
    if not os.environ.get('VERSIO_APP'):
        return tk.PhotoImage(master=root, file=str(path))
    from PIL import Image, ImageTk
    with Image.open(path) as f:
        im = f.convert('RGBA')
    k = 824 / 864
    small = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    out = Image.new('RGBA', im.size, (0, 0, 0, 0))
    out.paste(small, ((im.width - small.width) // 2, (im.height - small.height) // 2))
    return ImageTk.PhotoImage(out, master=root)


def set_app_icon(root):
    """The Versio icon for every window (on macOS it is also the Dock icon), and the one with a stopwatch for
    ``gui_widgets.show_busy``.  -> the image or None."""
    try:
        icons = _icon_image(root, ICON), _icon_image(root, ICON_BUSY)
        if not os.environ.get('VERSIO_APP'):       # Versio.app has its icon already, drawn by macOS
            root.iconphoto(True, icons[0])
        root._app_icon, root._app_icons = icons[0], icons     # keep a reference: Tk forgets an image Python dropped
        return icons[0]
    except (tk.TclError, OSError):                   # no file or an old Tk: the default icon
        return None


def is_temporary(path):
    """True for a folder in one of the system's places for temporary files (tests, throwaway scripts)."""
    p = Path(path).resolve()
    return any(Path(t).resolve() in p.parents for t in (tempfile.gettempdir(), '/tmp', '/var/tmp'))


class MainWindow(tk.Tk):
    def __init__(self, project_path=None):
        _mac_app_name()
        super().__init__()
        set_app_icon(self)
        self.title('Versio %s' % version.__version__)
        self.geometry('1280x780')
        self.minsize(1020, 540)
        self.project = None
        self.index = None
        self.rows = []
        # Cyclic garbage (a closed window with its Tk variables and images) must be freed by the main thread: finalising
        # a tkinter Variable or image in the loading thread calls Tk from that thread and hangs.  So the collector is
        # off and the main loop runs it (also when a window is closed).
        gc.disable()
        self._gc_tick()
        self._sort = ('page', False)
        self._scan_of_page = None                # the scan of the selected page when the scan settings were shown last
        self._visit = None                       # the screen that was shown before the render window opened the scan settings, while they are shown
        self._build_style()
        self._build_menu()
        self._build_ui()
        self._menu_state()
        self.protocol('WM_DELETE_WINDOW', self.close_button)
        if MAC:
            self.createcommand('tk::mac::Quit', self.quit_app)
            self.createcommand('tk::mac::ShowAbout', self.show_about)     # Versio > About Versio
            self.createcommand('tk::mac::ShowPreferences', self.open_settings)       # Versio > Settings…
        self.show_welcome()
        if project_path:
            self.after(50, lambda: self.open_project(project_path))

    # ------------------------------------------------------------------ construction
    def _build_style(self):
        gui_theme.set_scheme(self, self.remembered('scheme', gui_widgets.DEFAULT_SCHEME))
        redraw_shown(self)

    def _build_menu(self):
        m = tk.Menu(self)
        self.config(menu=m)
        f = tk.Menu(m, tearoff=False)
        m.add_cascade(label='File', menu=f)
        f.add_command(label='New project…', accelerator='%s+N' % MOD_LABEL, command=self.new_project)
        f.add_command(label='Open project…', accelerator='%s+O' % MOD_LABEL, command=self.open_dialog)
        self.recent_menu = tk.Menu(f, tearoff=False, postcommand=self._fill_recent)
        f.add_cascade(label='Open recent', menu=self.recent_menu)
        f.add_separator()
        f.add_command(label='Close project', command=self.close_project)
        if not MAC:
            f.add_separator()
            f.add_command(label='Quit', accelerator='%s+Q' % MOD_LABEL, command=self.quit_app)
        p = tk.Menu(m, tearoff=False)
        m.add_cascade(label='Project', menu=p)
        p.add_command(label='Check environment…', accelerator='%s+E' % MOD_LABEL, command=self.check_env)
        p.add_command(label='Settings…', accelerator='%s+,' % MOD_LABEL, command=self.open_settings)
        p.add_command(label='Scan settings…', command=self.open_scans)
        p.add_command(label='Run pipeline…', accelerator='%s+Shift+R' % MOD_LABEL, command=self.run_pipeline)
        p.add_command(label='Apply corrections to the text…', accelerator='%s+Shift+O' % MOD_LABEL, command=self.rerun_ocrfix)
        p.add_command(label='Corrections set aside…', command=self.show_set_aside)
        p.add_command(label='Run translation…', accelerator='%s+Shift+T' % MOD_LABEL, command=self.run_translation)
        p.add_command(label='Render pages…', accelerator='%s+Shift+P' % MOD_LABEL, command=self.open_render)
        p.add_command(label='Translation prompt…', command=lambda: self.open_settings('prompt'))
        p.add_command(label='Glossary…', accelerator='%s+Shift+G' % MOD_LABEL, command=self.open_glossary)
        p.add_command(label='Pipeline command…', command=self.show_command)
        p.add_command(label='Reload from disk', accelerator='%s+R' % MOD_LABEL, command=self.reload)
        p.add_command(label='Show project folder', command=lambda: self.project and reveal_in_file_manager(self.project.root))
        p.add_separator()
        p.add_command(label='Clear project data…', command=self.clear_project)
        self.project_menu = p
        g = tk.Menu(m, tearoff=False)
        m.add_cascade(label='Page', menu=g)
        g.add_command(label='OCR correction for the selected page', accelerator='Return', command=self.open_correction)
        g.add_command(label='Settings of its scan…', command=lambda: self.open_scans(True))
        g.add_command(label='Find in JSON', accelerator='%s+F' % MOD_LABEL, command=self.find_in_json)
        self.page_menu = g
        v = tk.Menu(m, tearoff=False)
        m.add_cascade(label='View', menu=v)
        for k, (_name, title, command) in enumerate(self._places()):                     # the projects have 0, so that the others keep their numbers
            v.add_command(label=title.rstrip('\u2026'), accelerator='%s+%d' % (MOD_LABEL, k), command=command)
            self.bind_all('<%s-Key-%d>' % (MOD, k), lambda _e, c=command: c())
        v.add_separator()
        self.scheme_var = tk.StringVar(value=gui_widgets.scheme())
        colours = tk.Menu(v, tearoff=False)
        v.add_cascade(label='Colours', menu=colours)
        for name, title in gui_widgets.SCHEME_TITLES.items():
            colours.add_radiobutton(label=title, value=name, variable=self.scheme_var, command=lambda n=name: self.choose_scheme(n))
        h = tk.Menu(m, tearoff=False, name='help')
        m.add_cascade(label='Help', menu=h)
        h.add_command(label='Fraktur primer', command=self.open_primer)
        h.add_command(label='About Versio', command=self.show_about)
        self.bind_all('<%s-R>' % MOD, lambda _e: self.run_pipeline())
        self.bind_all('<%s-O>' % MOD, lambda _e: self.rerun_ocrfix())
        self.bind_all('<%s-T>' % MOD, lambda _e: self.run_translation())
        self.bind_all('<%s-P>' % MOD, lambda _e: self.open_render())
        self.bind_all('<%s-G>' % MOD, lambda _e: self.open_glossary())
        for key, fn in (('n', self.new_project), ('o', self.open_dialog), ('e', self.check_env), ('r', self.reload),
                        ('comma', self.open_settings), ('f', self._find_here)):
            self.bind_all('<%s-%s>' % (MOD, key), lambda _e, fn=fn: fn())
        self.bind('<Prior>', lambda _e: self._turn(-1))                   # PageUp / PageDown: the page or scan before / after
        self.bind('<Next>', lambda _e: self._turn(1))
        self.bind('<%s-s>' % MOD, lambda _e: self.current in self.screens and self.screens[self.current].save())     # this window only
        if not MAC:
            self.bind_all('<Control-q>', lambda _e: self.quit_app())

    def _places(self):
        """The entries of the bar at the left, in their order: (name, title, what it does)."""
        do = {'pipeline': self.run_pipeline, 'correct': self.correct_words, 'apply': self.rerun_ocrfix,
              'translate': self.run_translation, 'render': self.open_render}
        return [('projects', 'Projects', self.open_projects), ('pages', 'Pages', lambda: self.show_screen('pages')), *((k, t, do[k]) for k, t in workflow.TITLES),
                ('scans', 'Scan settings\u2026', self.open_scans), ('glossary', 'Glossary', self.open_glossary),
                ('settings', 'Settings', self.open_settings)]

    def _build_ui(self):
        places = self._places()
        self.rail = Rail(self, places[:2], places[2:7], places[7:9], places[9:])
        self.rail.pack(side='left', fill='y')
        self.rail.select('pages')
        self.screens, self.current = {}, 'pages'              # name -> Screen; the one that is shown ('pages': the page list)
        self.messages = {}                                    # name -> (text, level, when)
        self.run_window = None                                # the run screen that ran or was opened last
        self.viewer = None                                    # a finished project that is looked at (gui_render.ViewWindow)
        self._figures, self._next = [], None
        self.steps = {k: self.rail.buttons[k] for k, _t in workflow.TITLES}
        self.bind('<FocusIn>', lambda e: e.widget is self and self._fill_steps())     # back from another window
        main = ttk.Frame(self)
        main.pack(side='left', fill='both', expand=True)
        head = ttk.Frame(main, padding=(18, 4, 14, 10))
        head.pack(fill='x')
        self.name_lbl = ttk.Label(head, text='', font=('TkDefaultFont', 16, 'bold'))
        self.name_lbl.pack(side='left')
        self.screen_lbl = ttk.Label(head, text='', foreground=MUTED, font=('TkDefaultFont', 16))
        self.screen_lbl.pack(side='left', padx=(12, 8))
        self.foot = Foot(main)
        self.foot.pack(fill='x', side='bottom')
        self.stage = ttk.Frame(main)                          # one screen at a time
        self.stage.pack(fill='both', expand=True)
        main = self.stage

        self.welcome = ttk.Frame(main, padding=(18, 10))                      # instead of the pages while no project is open
        self.info_lbl = ttk.Label(self.welcome, text='', justify='left', wraplength=700)
        self.info_lbl.pack(anchor='w')
        wb = ttk.Frame(self.welcome)
        wb.pack(anchor='w', pady=16)
        ttk.Button(wb, text='New project\u2026', style='Accent.TButton', command=self.new_project).pack(side='left')
        ttk.Button(wb, text='Open project\u2026', command=self.open_dialog).pack(side='left', padx=8)
        self.recent = RecentProjects(self.welcome, self.open_project)
        self.recent.pack(anchor='w', fill='x', pady=(18, 0))

        pan = self.body = ttk.PanedWindow(main, orient='horizontal')
        lf = ttk.Frame(pan)
        pan.add(lf, weight=0)
        cols, self._dots = [c[0] for c in COLUMNS], {}
        self.tree = ttk.Treeview(lf, columns=cols, show='headings', selectmode='browse')
        for cid, label, width, anchor, _k in COLUMNS:
            self.tree.heading(cid, text=label, command=lambda c=cid: self._sort_by(c))
            if cid in CLASS_COLORS:                                          # the dot is the colour of the mark on the page
                self._dots[cid] = SafePhoto(gui_widgets.rounded_box((8, 8), CLASS_COLORS[cid], radius=4).crop((-4, 0, 8, 8)), master=self)
                self.tree.heading(cid, image=self._dots[cid])
            self.tree.column(cid, width=width, anchor=anchor, stretch=(cid == 'source'))
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        lf.rowconfigure(0, weight=1)
        lf.columnconfigure(0, weight=1)
        self.tree.tag_configure('attention', background=ROW_TINT['attention'], foreground=TREE_FG)
        self.tree.tag_configure('watch', background=ROW_TINT['watch'], foreground=TREE_FG)
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self._on_select())
        self.tree.bind('<Double-1>', lambda e: self.tree.identify_row(e.y) and self.open_row())
        self.tree.bind('<Return>', lambda _e: self.open_row())
        for ev in ('<Button-2>', '<Control-Button-1>') if MAC else ('<Button-3>',):       # Tk's right button on a Mac is 2
            self.tree.bind(ev, self._row_menu)

        rf = ttk.Frame(pan)
        pan.add(rf, weight=1)
        bar = ttk.Frame(rf, padding=(12, 0, 8, 4))
        bar.pack(fill='x')
        # the button is packed first: when the window is narrow it is the page title that gets cut, not the button
        self.open_btn = ttk.Button(bar, text='Correct this page\u2026', command=self.open_correction)
        self.open_btn.pack(side='right')
        self.page_lbl = ttk.Label(bar, text='', font=('TkDefaultFont', 12, 'bold'))
        self.page_lbl.pack(side='left')
        self.nb = ttk.Notebook(rf)
        self.nb.pack(fill='both', expand=True, padx=(8, 8), pady=(0, 2))
        self.picture = PagePicture(self.nb, self.open_row)
        self.nb.add(self.picture, text='Page')
        self.views = {}
        for key, label in TABS[1:]:
            v = JsonView(self.nb)
            self.views[key] = v
            self.nb.add(v, text=label)
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: self._tab_changed())

        # below the JSON tabs only: search, copy, what the tab is
        self.json_bar = ttk.Frame(rf, padding=(8, 4, 8, 0))
        row = ttk.Frame(self.json_bar)
        row.pack(fill='x')
        ttk.Button(row, text='Copy JSON', command=self.copy_json).pack(side='right')
        ttk.Label(row, text='Find').pack(side='left', padx=(0, 6))
        self.find_var = tk.StringVar()
        self.find_entry = ttk.Entry(row, textvariable=self.find_var, width=22)
        self.find_entry.pack(side='left')
        self.find_count = ttk.Label(row, text='', foreground=MUTED)
        self.find_count.pack(side='left', padx=8)
        self.find_var.trace_add('write', lambda *_a: self._find(True, keep=True))
        self.find_entry.bind('<Return>', lambda _e: self._find(True))
        self.find_entry.bind('<Shift-Return>', lambda _e: self._find(False))
        self.help_lbl = ttk.Label(self.json_bar, text='', foreground=MUTED, wraplength=500, justify='left')
        self.help_lbl.pack(fill='x', pady=(4, 0))
        self.json_bar.bind('<Configure>', lambda e: self.help_lbl.configure(wraplength=max(200, e.width - 20)))
        gui_zoom.install(self)
        self._watch_runs()

    # ------------------------------------------------------------------ the screens and the foot
    def _turn(self, step):
        if self.current in self.screens:
            self.screens[self.current].turn(step)

    def show_screen(self, name):
        """Show the page list ('pages') or a screen that was made (``self.screens``)."""
        if not self.project and name != 'projects':
            if self.current != 'pages':                        # from the projects to the start page
                self.show_welcome()
                self.refresh_foot()
            return
        self.foot.close_panel()
        self._visit = None
        if self.current != name and self.current in self.screens:
            self.screens[self.current].hidden()
        for w in (self.body, self.welcome, *self.screens.values()):
            w.pack_forget()
        self.current = name
        w = self.screens.get(name)
        self.screen_lbl.configure(text=w.TITLE if w else 'Pages')
        self._title()
        self.rail.select(name)
        if w is None:
            self.body.pack(fill='both', expand=True, padx=(8, 0))
            self.tree.focus_set()
        else:
            w.pack(fill='both', expand=True)
            w.focus_set()
            w.shown()
        self.refresh_foot()

    def _title(self):
        """The name of the open project at the top; the list of all projects is not a part of it."""
        here = self.project is not None and self.current != 'projects'
        self.name_lbl.configure(text='Project: ' + self.project.name if here else 'Versio', foreground=gui_widgets.TITLE if here else gui_widgets.FG)

    def open_projects(self):
        self._open_screen('projects', lambda: ProjectsScreen(self.stage, self))

    def _open_screen(self, name, make):
        """Show the screen ``name``, made with ``make()`` the first time."""
        if name not in self.screens:
            self.screens[name] = make()
        self.show_screen(name)
        if self.state() == 'iconic':
            self.deiconify()
        self.lift()                                            # asked for from another window
        return self.screens[name]

    def screen_gone(self, screen):
        """A screen was closed (``Screen.destroy``)."""
        name = next((k for k, w in self.screens.items() if w is screen), None)
        if name is None:
            return
        del self.screens[name]
        if self.run_window is screen:
            self.run_window = None
        if self.current == name and self.project:
            self.show_screen('pages')

    def active_run(self):
        """The run screen (or the window of the final render) whose program is running, or None."""
        for w in (self.run_window, getattr(getattr(self, 'render_window', None), 'run_window', None), getattr(self.viewer, 'run_window', None)):
            if w is not None and w.winfo_exists() and w.run is not None and w.run.running:
                return w
        return None

    def _running_step(self):
        """The step a program is working on now, or None."""
        w = self.active_run()
        return w.kind() if w and w.project is self.project else None        # (not that of a finished project)

    def refresh_foot(self):
        """The foot shows the figures and the message of the screen that is shown.  A run is seen from everywhere; a new message
        of the screen covers what it is doing for a few seconds."""
        screen, run = self.screens.get(self.current), self.active_run()
        self.foot.figures(screen.figures() if screen else self._figures if self.project else [Fact('version', 'Version', version.__version__)])
        text, level, when = self.messages.get(self.current, ('', None, 0))
        if not text and screen:
            text, level = screen.hint()
        if not text and not self.project and not screen:
            text = 'No project open: start a new one, or open one with a click' if self.recent.rows else 'No project open: start a new one, or open one'
        if screen and screen.passing:
            text, level = screen.passing, None
        elif run and (screen is run or time.monotonic() - when > MESSAGE_SECONDS):
            text, level = run.now(), None
        self.foot.say(text, level)
        self.foot.progress(bool(run) or getattr(self, '_busy_shown', False), run.progress.share if run and run.progress else None,
                           run.time_left() if run else '')
        n = self._next if self.project and self._next and self._next.key != self.current and self.current != 'projects' else None
        self.foot.next_step('%s: %s' % (n.title.rstrip('\u2026'), n.note) if n else '', self.rail.buttons[n.key].invoke if n else None)

    def _watch_runs(self, angle=90):
        """The arc on the icon of a running step turns; without a run this only looks twice a second."""
        now = self._running_step()
        for key, b in self.steps.items():
            b.turn(angle if key == now else None)
        self._ticks = getattr(self, '_ticks', 0) + 1
        if not now or self._ticks % 5 == 0:
            self.refresh_foot()
        self.after(80 if now else 500, self._watch_runs, (angle - 12) % 360)

    def step_hint(self, key):
        """What is to be done in a step, for the foot of its screen."""
        s = next((s for s in getattr(self, '_found', []) if s.key == key), None)
        if s is None or not s.note:
            return '', None
        return {'todo': ('To do: %s' % s.note, 'warn'), 'done': ('Up to date: %s' % s.note if s.note != 'up to date' else 'Up to date', 'ok'),
                'wait': ('Comes %s' % s.note, None)}.get(s.state, (s.note.capitalize(), None))

    def word_figures(self):
        """How many words of the book are marked, by kind."""
        if not self.rows:
            return []
        tot = {k: sum(r[k] for r in self.rows) for k in ('uncertain', 'watch', 'auto', 'human', 'forward')}
        facts = [Fact(k, k.capitalize(), n, 'warn' if k == 'uncertain' and n else None) for k, n in tot.items()]
        lost = sum(r['unaligned'] for r in self.rows)
        return facts + ([Fact('unaligned', 'Without a position', lost, 'warn')] if lost else [])      # not traced to their lines

    def translation_figures(self):
        return [f for f in self._figures if f.key in ('translated', 'flagged')]

    def selected_scan(self):
        return self._selected_scan()

    # ------------------------------------------------------------------ small helpers
    def status(self, text, level=None, screen=None):
        """A message in the foot, of the screen that is shown or of ``screen`` (seen when that one is shown)."""
        self.messages[screen or self.current] = text, level, time.monotonic()
        self.foot.note_down(text, level)
        self.refresh_foot()

    def _menu_state(self):
        on = 'normal' if self.project else 'disabled'
        for i in range(self.project_menu.index('end') + 1):
            if i != 0 and self.project_menu.type(i) != 'separator':   # "Check environment" works without a project
                self.project_menu.entryconfigure(i, state=on)
        for i in range(self.page_menu.index('end') + 1):
            self.page_menu.entryconfigure(i, state=on)
        self.open_btn.configure(state='normal' if self.project and self.index else 'disabled')
        for key, b in self.steps.items():
            b.set_state(on if key != 'correct' or self.index else 'disabled')
        for key in ('scans', 'glossary', 'settings'):
            self.rail.buttons[key].set_state(on)
        self._fill_steps()

    def _fill_steps(self):
        """What is done and what is next (workflow.py), under the names of the steps."""
        found = []
        if self.project:
            found = workflow.steps(self.project, self.index.doc if self.index else None,
                                   sum(r['uncertain'] for r in self.rows) if self.index else None)
        for key, b in self.steps.items():
            s = next((s for s in found if s.key == key), None)
            b.show(s.state if s else '', s.note if s else '')
        self._found = found
        self._next = next((s for s in found if s.state == 'todo'), None)
        self.refresh_foot()

    @staticmethod
    def _remembered():
        """What the program remembers between starts, for all projects: ``recent``, ``ask_outdated``."""
        f = EARLIER_RECENT if RECENT_FILE == HOME_RECENT and not RECENT_FILE.exists() else RECENT_FILE
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return d if isinstance(d, dict) else {}

    def _recent(self):
        try:
            return [p for p in self._remembered().get('recent', []) if (Path(p) / 'project.json').exists()]
        except TypeError:
            return []

    def remembered(self, key, default=None):
        return self._remembered().get(key, default)

    def remember(self, **values):
        write_json(RECENT_FILE, {**self._remembered(), **values})

    def choose_scheme(self, name):
        """The colours of the program, chosen in the menu: shown at once, remembered for all projects."""
        try:
            self.remember(scheme=name)
        except OSError as e:
            self.status('Could not remember this: %s' % e, 'warn')
        self.show_scheme(name)
        if 'settings' in self.screens:
            self.screens['settings'].vars['program', 'scheme'].set(name)

    def show_scheme(self, name):
        if name != gui_widgets.scheme():
            gui_theme.set_scheme(self, name)
            self.rail.draw()
            self.foot.draw()
            if getattr(self, 'primer', None) is not None and self.primer.winfo_exists():
                self.primer.recolour()
            if 'settings' in self.screens:
                self.screens['settings'].draw_lines_soon()
        self.scheme_var.set(gui_widgets.scheme())

    def _dont_ask_outdated(self):
        try:
            self.remember(ask_outdated=False)
        except OSError as e:
            self.status('Could not remember this: %s' % e, 'warn')
        if 'settings' in self.screens:
            self.screens['settings'].vars['program', 'ask_outdated'].set(False)

    def _remember(self, path):
        if RECENT_FILE == HOME_RECENT and is_temporary(path):   # a test project never pushes the user's own out of the list
            return
        rec = [str(path)] + [p for p in self._recent() if p != str(path)]
        try:
            self.know_project(path)
            self.remember(recent=rec[:8])
        except OSError:
            pass

    # ---- all projects, for the project manager
    def known_projects(self):
        """The folders of all projects, in the order they were made or added.  Before the first time: the recent ones."""
        known = self.remembered('projects')
        return [str(p) for p in (known if isinstance(known, list) else reversed(self._recent()))]

    def know_project(self, path):
        known = self.known_projects()
        if str(path) not in known or self.remembered('projects') is None:
            self.remember(projects=known + [str(path)] * (str(path) not in known))

    def forget_projects(self, paths):
        self.remember(projects=[p for p in self.known_projects() if p not in paths], recent=[p for p in self._recent() if p not in paths])

    def projects_moved(self, places):
        """``places``: {folder before: now}."""
        recent = self.remembered('recent', [])
        self.remember(projects=[places.get(p, p) for p in self.known_projects()], recent=[places.get(p, p) for p in recent])

    def clear_recent(self):
        """Empty the list of recent projects.  The projects themselves are not touched."""
        self.remember(projects=self.known_projects(), recent=[])           # (they stay in the project manager)
        self.recent.show([])

    def _fill_recent(self):
        self.recent_menu.delete(0, 'end')
        rec = self._recent()
        for p in rec:
            self.recent_menu.add_command(label=p, command=lambda p=p: self.open_project(p))
        if not rec:
            self.recent_menu.add_command(label='(none)', state='disabled')

    # ------------------------------------------------------------------ projects
    def show_welcome(self):
        self.current = 'pages'
        self._title()
        self.screen_lbl.configure(text='No project open')
        for w in self.screens.values():
            w.pack_forget()
        self.rail.select('pages')
        self.info_lbl.configure(text='A new project sets up a book: the folder with the scans, the folder for the result and the settings.\n'
                                     'An open project shows its pages here.')
        self.recent.show(self._recent())
        self.body.pack_forget()
        self.welcome.pack(fill='both', expand=True)
        self.picture.show_text('')
        for v in self.views.values():
            v.set_text('')
        self.help_lbl.configure(text='')

    def new_project(self):
        d = NewProjectDialog(self, initial_dir=str(self.project.root.parent) if self.project else str(Path.home()))
        self.wait_window(d)
        if d.project and self._can_close_windows():
            self.set_project(d.project)

    def open_dialog(self):
        d = filedialog.askdirectory(parent=self, title='Open project folder (the one with project.json)',
                                    initialdir=str(self.project.root.parent) if self.project else str(Path.home()))
        if d:
            self.open_project(d)

    def open_project(self, path):
        if not self._can_close_windows():
            return
        try:
            p = Project.load(path)
            if p.finished:
                self.know_project(p.root)
                self.open_projects()
                self.screens['projects'].finished_opened(str(p.root))
                return
            self.set_project(p)
        except ProjectError as e:
            messagebox.showerror('Cannot open project', str(e), parent=self)
            self.recent.show(self._recent())                     # one that is gone leaves the list

    def close_project(self, to='pages'):
        """``to``: 'projects' to stay on the project manager.  -> False when the user stays."""
        if not self._can_close_windows():
            return False
        self._close_windows()
        self.project, self.index, self.rows = None, None, []
        self.tree.delete(*self.tree.get_children())
        self.page_lbl.configure(text='')
        self._figures, self._next = [], None
        self.messages.clear()
        spending.use(None)
        self.show_welcome()
        if to == 'projects':
            self.open_projects()
        self.refresh_foot()
        self._menu_state()
        return True

    def set_project(self, proj):
        self._close_windows()
        self.project, self.index, self.rows = proj, None, []
        spending.use(proj.root)
        self.edits, self.stale_edits = unit_edits.empty(), []
        self.decisions = ocr_decisions.empty()
        self.tree.delete(*self.tree.get_children())
        self._figures = []
        self.messages.clear()
        self._remember(proj.root)
        self._menu_state()
        self.welcome.pack_forget()
        self.show_screen('pages')
        self._header()
        self.reload()

    def _header(self):
        p = self.project
        st = p.status()
        self._title()
        folder, home = p.input_dir, str(Path.home())
        short = lambda q: '~' + str(q)[len(home):] if str(q).startswith(home + os.sep) else str(q)
        facts = [Fact('pages', 'Pages', len(self.rows))] if self.rows else []
        if os.path.isdir(folder):
            facts.append(Fact('files', 'Scans', st['tiffs']))
        else:
            facts.append(Fact('files', 'Scans', 'folder not found', 'fail'))
        facts += self.word_figures()
        tr = p.load_translations()
        if tr:
            want = self._translatable()                     # translations of texts that are gone do not count
            done = sum(1 for k, u in tr.items() if (not want or k in want) and str(u.get('pl', '')).strip())
            flagged = sum(1 for u in tr.values() if u.get('flags'))
            facts.append(Fact('translated', 'Translated', '%d of %d' % (done, len(want)) if want else done, None, done / len(want) if want else None))
            if flagged:
                facts.append(Fact('flagged', 'Flagged', flagged, 'warn'))
        elif st['processed']:
            facts.append(Fact('translated', 'Translated', 'none yet'))
        facts.append(Fact('text', 'Text', ('OCR corrected' if st['corrected'] else 'raw OCR') if st['processed'] else 'not read yet'))
        facts.append(Fact('data', 'Project data', '\u2026'))
        if os.path.isdir(folder):
            facts.append(Fact('size', 'Size of the scans', human_bytes(st['tiff_bytes'])))
        facts += [Fact('folder', 'Folder of the scans', short(folder), None, None, True), Fact('root', 'Folder of the project', short(p.root), None, None, True)]

        def show(size):
            self._figures = [f._replace(value=human_bytes(size)) if f.key == 'data' and size is not None else f for f in facts]
            self.refresh_foot()

        def measured(size, _err):
            if self.project is p and self._header_no == no:             # not for a header drawn since
                self._data_size = (p, size)
                show(size)
        self._header_no = no = getattr(self, '_header_no', 0) + 1
        last = getattr(self, '_data_size', (None, None))
        show(last[1] if last[0] is p else None)                         # the last known size until it is measured
        run_async(self, p.data_bytes, measured)
        self._fill_steps()

    def _translatable(self):
        """Units translate.py would translate (translation_status translate), from the loaded document; empty = unknown."""
        ix = getattr(self, 'index', None)
        if not ix:
            return set()
        import translate
        return {u[0] for u in translate.collect(ix.doc) if u[4] == 'translate'}

    def reload(self):
        """Read document.json / document.corrected.json and ocr_review.json again (also after the pipeline ran)."""
        proj = self.project
        if proj is None:
            return
        keep = self._selected_page()
        self.status('Loading\u2026', None, 'pages')

        def work():
            if not proj.status()['processed']:
                return None
            doc, which = proj.load_document()
            try:
                edits = unit_edits.load_edits(proj.edits_file)
            except ValueError as e:
                raise ProjectError(str(e))
            try:
                decisions = ocr_decisions.load_decisions(proj.decisions_file)
            except ValueError as e:
                raise ProjectError(str(e))
            result = unit_edits.apply_edits(doc, edits)
            edits = unit_edits.rekey(edits, result)                              # likewise (written with the next edit)
            decisions, moved, stale_dec = ocr_decisions.remap(decisions, doc)    # unit numbers may have changed
            texts = carry.load_texts(proj.ocr_texts_file)
            c = carry.carry_edits(doc, edits, texts)                             # the scans were read again: see carry.py
            found = carry.carry_decisions(decisions, doc, texts, stale_dec)
            if c['carried']:
                carry.keep_copy(proj.edits_file)
                unit_edits.save_edits(proj.edits_file, edits)
            if moved or stale_dec:
                if stale_dec:
                    carry.keep_copy(proj.decisions_file)
                ocr_decisions.save_decisions(proj.decisions_file, decisions)
            ix = DocIndex(doc, proj.load_review(), proj.book_dir(), decisions=decisions, left=edits.get('left'))
            new = forward.learned(ix)                                            # pages read since: corrected often enough before
            if new['words']:
                unit_edits.store(doc, edits, new['texts'], new['forward'])
                unit_edits.save_edits(proj.edits_file, edits)
                ix.refresh()
            kept = carry.keep_texts(texts, doc, edits, decisions)
            if kept != texts:
                carry.save_texts(proj.ocr_texts_file, kept)
            stale = [k for k in edits['units'] if k.endswith('~stale')]
            self._carried = (len(c['carried']), len(found), forward.learned_summary(new))
            return which, ix, ix.page_rows(), edits, stale, decisions

        def done(res, err):
            if proj is not self.project:         # another project was opened while this one loaded
                return
            self._header()
            if err:
                self.index, self.rows = None, []
                self._fill_tree([])
                self.status('Cannot load the result: %s' % err, 'fail', 'pages')
                if self.current != 'pages':
                    self.status('Cannot load the result: %s' % err, 'fail')
                for v in self.views.values():
                    v.set_text('Cannot load the result:\n%s' % err)
                self.picture.show_text('Cannot load the result:\n%s' % err)
                self._menu_state()
                return
            if res is None:
                self.index, self.rows = None, []
                self._fill_scans()
                msg = ('No document.json yet in\n%s\n\nRun the pipeline first: Project › Run pipeline…\n\nA cover, a blank page or a '
                       'crooked scan? Double-click it in the list to set it up first (Project › Scan settings…).' % proj.book_dir())
                for v in self.views.values():
                    v.set_text(msg)
                self.picture.show_text(msg)
                self.page_lbl.configure(text='')
                self.help_lbl.configure(text='')
                self.status(*getattr(self, '_pending_status', None) or ('The scans are not read yet', None), screen='pages')
                self._pending_status = None
                self._menu_state()
                return
            which, self.index, self.rows, self.edits, self.stale_edits, self.decisions = res
            self._header()                       # again: the translation summary needs the loaded document
            self._fill_tree(self.rows, keep)
            if self.correction:
                self.correction.load()
            if 'scans' in self.screens:
                self.screens['scans'].book_changed()
            if 'settings' in self.screens:
                self.screens['settings'].refresh_sample()
            self._menu_state()
            if self.stale_edits:
                n = len(self.stale_edits)
                self.status('%d pages loaded.%s The edits of %d paragraph%s not (fully) applied, the OCR text changed: '
                            'Project › Corrections set aside.' % (len(self.rows), self._carried_text(), n,
                                                                  ' are' if n == 1 else 's are'), 'warn', 'pages')
            else:
                self.status('%d pages loaded.%s' % (len(self.rows), self._carried_text()), None, 'pages')

        run_async(self, work, done)

    def _carried_text(self):
        e, d, learned = self._carried
        return (' Carried over to the new OCR text: the edits of %d paragraph%s, %d word decision%s.' % (
            e, '' if e == 1 else 's', d, '' if d == 1 else 's') if e or d else '') + (' ' + learned if learned else '')

    def show_set_aside(self):
        """The corrections that are not applied because the OCR text changed; a double click selects the page."""
        if self.project is None or self.index is None:
            return None
        rows = carry.set_aside(self.index.doc, self.edits, self.decisions, carry.load_texts(self.project.ocr_texts_file))
        w = tk.Toplevel(self)
        w.title('Corrections set aside: %s' % self.project.name)
        w.geometry('980x460')
        f = ttk.Frame(w, padding=10)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='These corrections found no certain place after the scans were read again. Often the new text is '
                          'right already; where it is not, correct the word on its page. Double click: go to the page.'
                  if rows else 'Nothing is set aside: every correction is applied.', wraplength=940, justify='left').pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=(8, 0))
        cols = (('page', 'Page', 60), ('before', 'OCR read', 200), ('after', 'You wrote', 240), ('near', 'In the old text', 420))
        t = ttk.Treeview(box, columns=[c[0] for c in cols], show='headings')
        for name, label, width in cols:
            t.heading(name, text=label)
            t.column(name, width=width, stretch=name == 'near')
        ys = ttk.Scrollbar(box, orient='vertical', command=t.yview)
        t.configure(yscrollcommand=ys.set)
        ys.pack(side='right', fill='y')
        t.pack(side='left', fill='both', expand=True)
        for r in rows:
            pages = self.index.unit_pages(r['unit']) if r['unit'] else []
            t.insert('', 'end', values=(pages[0] if pages else '?', r['before'] or '(missing)', r['after'] or '(taken out)', r['near']))

        def go(_event=None):
            page = str(t.set(t.focus(), 'page')) if t.focus() else ''
            if self.tree.exists(page):
                self.tree.selection_set(page)
                self.tree.see(page)
        t.bind('<Double-1>', go)
        w.bind('<Escape>', lambda e: w.destroy())
        w.tree, w.go = t, go
        return w

    def commit_edits(self, changes, forward=None, left=()):
        """Store human texts (``{unit id: text}``) in ``review/unit_edits.json``, apply them to the loaded document and
        re-mark.  ``forward``: unit id -> its forward entries where they change, ``left``: words put back
        (``forward.carry``).  The file is written first: when that fails nothing has changed in memory.  -> number of units changed."""
        ix = self.index
        edits = json.loads(json.dumps(self.edits))
        unit_edits.record(ix.doc, edits, changes, forward, left)
        unit_edits.save_edits(self.project.edits_file, edits)
        self.edits = edits
        unit_edits.show(ix.doc, edits, changes)
        ix.left = edits.get('left', {})
        ix.refresh()
        self.rows = ix.page_rows()
        self._fill_tree(self.rows, self._selected_page())
        self._on_select()
        if self.correction:
            self.correction.load(keep_editor=True)
        return len(changes)

    def update_decisions(self, mutate):
        """Change the human decisions about OCR flags: ``mutate(decisions)`` edits a copy, the copy is written to
        ``review/ocr_decisions.json`` first, then the index re-marks.  The next pipeline run (``--resume``) applies them."""
        new = json.loads(json.dumps(self.decisions))
        mutate(new)
        ocr_decisions.stamp(new, {u['unit_id']: u for u in self.index.doc.get('units', [])})   # tie them to the OCR text
        if new == self.decisions:
            return False
        ocr_decisions.save_decisions(self.project.decisions_file, new)
        self.decisions = new
        self.index.set_decisions(new)
        self.rows = self.index.page_rows()
        self._fill_tree(self.rows, self._selected_page())
        self._on_select()
        if self.correction:
            self.correction.load(keep_editor=True)
        return True

    def why_not_change_blocks(self):
        """Why text blocks cannot be joined or split now (a run is going, unsaved corrections), or None."""
        w = self.active_run()
        if w is not None:
            return 'Wait until the running %s has finished.' % w.WHAT
        w = self.correction
        return 'Unsaved corrections on page %d: save them first (Correct words).' % w.page_no if w and w.dirty else None

    @property
    def correction(self):
        """The *Correct words* screen, or None while it was not opened."""
        return self.screens.get('correct')

    def _can_close_windows(self):
        """False when the user cancels because a program is running or something has unsaved changes."""
        w = self.active_run()
        if w is not None and not w.run.stopped and not messagebox.askyesno('%s is running' % w.WHAT.capitalize(), 'Stop the %s?' % w.WHAT,
                                                                           icon='warning', parent=self):
            return False
        w = getattr(self, 'render_window', None)
        if w is not None and w.winfo_exists() and not w._leave_text():
            return False
        return all(w.leave() for w in list(self.screens.values()))

    def _close_windows(self):
        gc.collect()
        w = getattr(self, 'render_window', None)
        if w is not None and w.winfo_exists():
            rw = getattr(w, 'run_window', None)
            if rw is not None and rw.winfo_exists() and rw.run is not None:
                rw.run.stop()
            w.destroy()
        self.render_window = None
        self.current = 'pages'
        for name, w in list(self.screens.items()):
            if name != 'projects':                 # those of all projects
                w.destroy()                        # a run belongs to the project that is being closed: it stops
        self.run_window = None

    # ------------------------------------------------------------------ the list
    def _fill_tree(self, rows, keep=None):
        self._fill_steps()
        self.tree.delete(*self.tree.get_children())
        col, rev = self._sort
        key = next(c[4] for c in COLUMNS if c[0] == col)
        for r in sorted(rows, key=lambda r: (r[key] if not isinstance(r[key], str) else r[key].lower()), reverse=rev):
            tag = ('attention',) if r['uncertain'] else (('watch',) if r['watch'] else ())
            self.tree.insert('', 'end', iid=str(r['page']), tags=tag, values=[r[c[4]] if r[c[4]] != 0 else '\u00b7' for c in COLUMNS])
        want = str(keep) if keep and self.tree.exists(str(keep)) else (self.tree.get_children() or [None])[0]
        if want:
            self.tree.selection_set(want)
            self.tree.see(want)
        else:
            self._on_select()

    def _fill_scans(self):
        """Before the first run: the scans of the input folder with their own settings."""
        keep = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        scans = tiffs_in(self.project.input_dir)
        for t in scans:
            s = scan_settings.describe(self.project.scans.get(t.stem))
            self.tree.insert('', 'end', iid=SCAN + t.stem, values=['', '', t.name + ('  ·  ' + s if s else '')])
        keep = [k for k in keep if self.tree.exists(k)]
        if keep:
            self.tree.selection_set(keep)

    def _sort_by(self, col):
        if self.index is None:                  # the scans are listed in their order
            return
        c, rev = self._sort
        self._sort = (col, not rev if c == col else False)
        self._fill_tree(self.rows, self._selected_page())

    def _selected_scan(self):
        """Stem of the scan the selected page comes from ('' without a selection): the run window suggests it for
        "redo"."""
        sel = self.tree.selection()
        if sel and sel[0].startswith(SCAN):
            return sel[0][len(SCAN):]
        n = self._selected_page()
        if n is None or self.index is None or n not in self.index.page_by_no:
            return ''
        t = self.index.page_by_no[n].get('source_tiff') or ''
        return Path(t).stem if t else ''

    def _selected_page(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel and not sel[0].startswith(SCAN) else None

    def _on_select(self):
        n = self._selected_page()
        if n is None or self.index is None:
            self.page_lbl.configure(text='')
            self._show_scan()
            return
        ix = self.index
        page = ix.page_by_no[n]
        self.page_lbl.configure(text='Page %d (%s)  ·  %s' % (n, page.get('side', ''), page.get('source_tiff') or ''))
        self.views['model'].set_json(ix.page_model(n))
        self.views['review'].set_json(ix.page_review(n))
        self.views['marks'].set_json(ix.page_marks_json(n))
        self.find_count.configure(text='')
        self.picture.show_page(ix.image_path(n) or '', ix.page_marks(n), (page.get('width'), page.get('height')) if page.get('width') else None)
        self._tab_changed()
        if self.find_var.get():
            self._find(True, keep=True)

    def _show_scan(self):
        """The selected scan itself, while it is not processed yet."""
        name = self._selected_scan() if self.project and self.index is None else ''
        path = next((t for t in tiffs_in(self.project.input_dir) if t.stem == name), None) if name else None
        if path is not None:
            self.page_lbl.configure(text=path.name)
            self.picture.show_page(path)

    # ------------------------------------------------------------------ JSON tabs
    def _current_key(self):
        return TABS[self.nb.index(self.nb.select())][0]

    def _tab_changed(self):
        key = self._current_key()
        self.help_lbl.configure(text=TAB_HELP[key] if self.index else '')
        if key == 'page':
            self.json_bar.pack_forget()
        else:
            self.json_bar.pack(fill='x', side='bottom', before=self.nb)

    def _find_here(self):
        if self.current in self.screens:
            self.screens[self.current].find()
        else:
            self.find_in_json()

    def find_in_json(self):
        if not self.project:
            return
        if self.current != 'pages':
            self.show_screen('pages')
        if self._current_key() == 'page':
            self.nb.select(1)
            self.update_idletasks()
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, 'end')

    def _find(self, forward, keep=False):
        needle = self.find_var.get()
        if not self.index or self._current_key() == 'page':
            return
        n = self.views[self._current_key()].find(needle, forward)
        self.find_count.configure(text=('%d matches' % n if n != 1 else '1 match') if needle and n else ('no match' if needle else ''))

    def copy_json(self):
        copy_to_clipboard(self, self.views[self._current_key()].get_text())
        self.status('JSON of the %s tab copied.' % dict(TABS)[self._current_key()])

    # ------------------------------------------------------------------ other windows
    def open_row(self):
        """Double click or Return in the list: the page's OCR correction, or the settings of a scan not processed yet."""
        if self.index is None:
            if self.tree.selection():
                self.open_scans(True)
        else:
            self.open_correction()

    def _row_menu(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        m = tk.Menu(self, tearoff=False)
        if self.index is not None:
            m.add_command(label='OCR correction…', command=self.open_correction)
        m.add_command(label='Scan settings…', command=lambda: self.open_scans(True))
        m.tk_popup(event.x_root, event.y_root)

    def open_scans(self, of_page=False, stem=None):
        """The settings of single scans.  ``of_page``: at the scan of the selected page, also when the screen was open at another one;
        else that happens only when another page was selected since.  ``stem``: at that scan (the render window asks for its own).
        -> False when that scan is not in the folder."""
        if not self.project:
            return
        if stem and stem not in {t.stem for t in tiffs_in(self.project.input_dir)}:
            return False
        if not tiffs_in(self.project.input_dir):
            messagebox.showinfo('Scan settings', 'No TIFF files in %s.' % self.project.input_dir, parent=self)
            return
        from gui_scans import ScanSettingsScreen
        here, new = self._selected_scan(), 'scans' not in self.screens
        before = self._visit or self.current
        at = stem or here
        w = self._open_screen('scans', lambda: ScanSettingsScreen(self.stage, self, self.project, [at], on_done=self._scans_changed))
        if not new and (stem or of_page or here != self._scan_of_page) and at in w.tiffs:
            w.select([at])
        self._scan_of_page = here
        if stem:
            self._visit = before

    def _scans_changed(self):
        if self.index is None:
            self._fill_scans()
        n = len(self.project.scans_to_redo())
        self.status('Scan settings saved. The next pipeline run applies them%s.' % (
            ' and redoes %d scan%s' % (n, '' if n == 1 else 's') if n else ''), 'ok')
        w = self.screens.get('pipeline')
        if w is not None and not w.running():
            w.refresh_input()

    def correct_words(self):
        """Step 2: the OCR correction of the selected page, or of the first page with uncertain words when the selected one
        has none."""
        if self.index is None:
            return
        row = {r['page']: r for r in self.rows}
        if self.correction is None and not row.get(self._selected_page(), {}).get('uncertain'):
            n = next((r['page'] for r in self.rows if r['uncertain']), None)
            if n is not None:
                self.select_page(n)
                self.update_idletasks()
        self.open_correction()

    def open_correction(self):
        """The *Correct words* screen at the selected page."""
        n = self._selected_page()
        if n is None or self.index is None:
            return
        w = self._open_screen('correct', lambda: CorrectionScreen(self.stage, self, n))
        if not w.go_to(n):
            self.select_page(w.page_no)

    def select_page(self, n):
        """Select page ``n`` in the list (the correction calls this when it moves through the pages)."""
        if self.tree.exists(str(n)):
            self.tree.selection_set(str(n))
            self.tree.see(str(n))

    def open_primer(self, word=''):
        """The window with the Fraktur letters; one that is open comes to the front and shows ``word``."""
        w = getattr(self, 'primer', None)
        if w is not None and w.winfo_exists():
            if word:
                w.set_word(word)
            w.lift()
        else:
            from gui_primer import PrimerWindow
            self.primer = PrimerWindow(self, word)
        self.primer.focus_set()

    def show_about(self):
        w = getattr(self, '_about', None)                    # one About window
        if w is not None and w.winfo_exists():
            w.lift()
            return
        self._about = AboutDialog(self, getattr(self, '_app_icon', None))

    def check_env(self):
        EnvWindow(self, project=self.project)

    def run_pipeline(self):
        self._open_run('pipeline')

    def run_translation(self, harvest=False):
        """translate.py with the project's translation settings -> translation/translations.json.  ``harvest``: the
        screen opens with "collect glossary candidates" ticked."""
        self._open_run('translate')
        if harvest and self.project:
            self.screens['translate'].v['harvest'].set(True)

    def open_settings(self, area=None):
        """The settings of the project, at ``area`` (``gui_settings.AREAS``) or where it was."""
        if not self.project:
            return
        from gui_settings import SettingsScreen
        w = self._open_screen('settings', lambda: SettingsScreen(self.stage, self, self.project, on_saved=self._settings_saved))
        if area:
            w.show(area)

    def _settings_saved(self, groups):
        """``groups``: what was stored on the settings screen.  What shows it follows."""
        if 'program' in groups:
            self.show_scheme(self.remembered('scheme', gui_widgets.DEFAULT_SCHEME))
        self._fill_steps()
        for name in RUNS.values():
            if name in self.screens:
                self.screens[name].settings_changed()
        w = getattr(self, 'render_window', None)
        if w is not None and w.winfo_exists() and 'render' in groups:
            w.settings_changed()
        if 'scans' in self.screens:
            self.screens['scans'].book_changed()
        if 'glossary' in self.screens and 'program' in groups:
            self.screens['glossary'].reload()

    def open_glossary(self):
        """The glossary: the central one, this book's layer, harvested candidates."""
        if self.project:
            from gui_glossary import GlossaryScreen
            self._open_screen('glossary', lambda: GlossaryScreen(self.stage, self, self.project))

    def rerun_ocrfix(self):
        """Stage 5 only (``ocrfix.py run`` with the saved edits and decisions) -> a fresh ``document.corrected.json``."""
        self._open_run('ocrfix')

    def _open_run(self, mode):
        """The screen of a run.  The pipeline and the OCR correction write document.corrected.json, the translation reads it, so
        only one of them runs at a time (``ProcessScreen._other_runs``)."""
        if not self.project:
            return
        unsaved = lambda: [self.correction.page_no] if self.correction and self.correction.dirty else []

        def make():
            if mode == 'translate':
                return TranslateScreen(self.stage, self, self.project, on_done=self._pipeline_done, unsaved=unsaved)
            return RunScreen(self.stage, self, self.project, on_done=self._pipeline_done, mode=mode, unsaved=unsaved,
                             redo=self._selected_scan() if mode == 'pipeline' else '', dont_ask=self._dont_ask_outdated)
        w = self._open_screen(RUNS[mode], make)
        if self.active_run() is None:
            self.run_window = w

    def _pipeline_done(self):
        self.reload()
        if 'glossary' in self.screens:
            self.screens['glossary'].reload()
        self._header()
        w = getattr(self, 'render_window', None)
        if w is not None and w.winfo_exists():
            w.reload()                       # a new document or translation: lay the book out again

    def open_render(self):
        """The render window (one per project): rebuilt pages, layout checks, book settings and adjustments."""
        if not self.project:
            return
        w = getattr(self, 'render_window', None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return
        from gui_render import RenderWindow
        page, first = self._selected_page(), (self.tree.get_children() or [None])[0]
        # the first row is selected by itself when a project opens: then the window opens where it was left
        self.render_window = RenderWindow(self, self.project, page=None if str(page) == first else page)

    def choose_input(self, parent):
        """Change the folder with the TIFF scans (Settings › Project; saved in project.json).  -> True when it was changed."""
        w = self.active_run()
        if w is not None:
            messagebox.showinfo('A run is in progress', 'Wait until the running %s has finished.' % w.WHAT, parent=parent)
            return False
        if not change_input_dir(parent, self.project):
            return False
        self._header()
        if self.index is None:
            self._fill_scans()
        if 'pipeline' in self.screens:
            self.screens['pipeline'].input_changed()
        self.status('Input folder: %s' % self.project.input_dir, 'ok')
        return True

    def clear_project(self):
        """Remove the results of processing (pipeline output, translation, rendered pages; optionally the translation
        cache and the review work) for a fresh start; the settings stay.  Not while a run is going."""
        if not self.project:
            return
        w = self.active_run()
        if w is not None:
            messagebox.showinfo('A run is in progress', 'Wait until the running %s has finished (or stop it).' % w.WHAT, parent=self)
            return
        d = ClearDataDialog(self, self.project)
        self.wait_window(d)
        if not d.result or not self._can_close_windows():
            return
        self._close_windows()
        try:
            removed = self.project.clear_data(d.result)
        except (OSError, ProjectError) as e:
            messagebox.showerror('Clear project data', str(e), parent=self)
            return
        msg = ('Cleared %s: %d item(s) removed. Settings kept; Run pipeline starts afresh.'
               % (', '.join(d.result), len(removed)), 'ok')
        self._pending_status = msg if 'pipeline' in d.result else None
        self.reload()
        self._header()
        if 'pipeline' not in d.result:
            self.status(*msg)

    def show_command(self):
        if self.project:
            CommandDialog(self, self.project)

    def _gc_tick(self):
        if not self.winfo_exists():
            return
        gc.collect()
        self.after(2000, self._gc_tick)

    def close_button(self):
        """The window is closed: the program ends.  But scan settings that the render window opened look like a window of their own:
        closing them leads back to it."""
        before, render = self._visit, getattr(self, 'render_window', None)
        if before is None or render is None or not render.winfo_exists():
            self.quit_app()
            return
        if self.screens['scans'].close():                      # asks about changes that are not saved
            self.show_screen(before if before in self.screens else 'pages')
            render.deiconify()
            render.lift()
            render.canvas.focus_set()

    def quit_app(self):
        if not self._can_close_windows():
            return
        self._close_windows()
        if self.viewer is not None and self.viewer.winfo_exists():
            self.viewer.destroy()
        gc.collect()
        gc.enable()
        self.destroy()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help='project folder or project.json')
    ap.add_argument('--demo', metavar='DIR', help='create a synthetic demo project in DIR (reused when it already is a project) and open it')
    ap.add_argument('--force', action='store_true', help='with --demo: replace DIR')
    a = ap.parse_args(argv)
    path = a.project
    if a.demo:
        d = Path(a.demo)
        if a.force or not (d / 'project.json').exists():
            from gui_demo import make_demo
            make_demo(d, force=a.force, translate=True)
        path = d
    w = MainWindow(path)
    w.after(1, lambda: gui_macos.to_front(w))                  # here and not in MainWindow: tests make windows too
    w.mainloop()


if __name__ == '__main__':
    main()
