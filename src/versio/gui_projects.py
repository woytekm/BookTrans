"""The project manager: all projects, the ongoing and the finished ones, with what was done, what it took and where it is.

The screen is there without an open project, too.  Everything that takes time (measuring, moving, clearing, making page images again) is done
in a thread; for the long ones ``Work`` shows how far it is, with a button to stop.  What is done is in ``projects.py``.

A finished project is not opened in the main window.  It can be looked at, rendered as a PDF, and reopened.
"""
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import gui_widgets as gw
import page_images
import projects as PM
import spending
from gui_foot import Fact, Foot
from gui_recent import name_of, short_path
from gui_screen import Screen
from gui_widgets import (MUTED, SEL_BG, SEL_FG, STATUS_COLORS, TEXT_BG, TEXT_FG, TITLE, CopyText, ScrollFrame, human_bytes, reveal_in_file_manager,
                         run_async)
from progress import about
from project import Project, ProjectError

NOTE_WAIT = 800                  # ms after the last key until a note is stored


class Work(tk.Toplevel):
    """A window while something long is done: ``job(tell)`` runs in a thread; ``tell(done, all)`` moves the bar and is False once *Stop* was
    pressed.  ``run()`` waits for the end -> what ``job`` gave; its error is raised."""

    def __init__(self, master, title, text, stop='Stop'):
        super().__init__(master)
        self.title(title)
        self.transient(master.winfo_toplevel())
        self.resizable(False, False)
        self._stop, self._now, self._end, self._since = threading.Event(), (0, 0), None, None
        f = ttk.Frame(self, padding=(20, 16))
        f.pack(fill='both', expand=True)
        ttk.Label(f, text=text, wraplength=440, justify='left').pack(anchor='w')
        self.bar = tk.Canvas(f, width=440, height=12, background=gw.BG, highlightthickness=0, borderwidth=0)
        self.bar.pack(anchor='w', pady=(14, 6))
        Foot._bar(self.bar, 4, 6, 432, 6, 0)
        row = ttk.Frame(f)
        row.pack(fill='x')
        self.note = ttk.Label(row, text='starting\u2026', foreground=MUTED)
        self.note.pack(side='left')
        self.stop_btn = ttk.Button(row, text=stop, command=self.stop)
        self.stop_btn.pack(side='right')
        self.protocol('WM_DELETE_WINDOW', self.stop)
        self.bind('<Escape>', lambda _e: self.stop())

    def tell(self, done, every):
        if self._since is None:
            self._since = time.monotonic(), done
        self._now = done, every
        return not self._stop.is_set()

    def stop(self):
        self._stop.set()
        self.stop_btn.configure(state='disabled')
        self.note.configure(text='stopping\u2026')

    def run(self, job):
        run_async(self, lambda: job(self.tell), self._done)
        self._show()
        self.grab_set()
        self.wait_window(self)
        res, err = self._end
        if err is not None:
            raise err
        return res

    def _show(self):
        done, every = self._now
        if every and not self._stop.is_set():
            self.bar.delete('all')
            Foot._bar(self.bar, 4, 6, 432, 6, done / every)
            t0, first = self._since
            left = (time.monotonic() - t0) / (done - first) * (every - done) if done - first > 0 and time.monotonic() - t0 > 2 else None
            self.note.configure(text='%d %%%s' % (100 * done / every, ', ' + about(left) if left is not None else ''))
        self._job = self.after(200, self._show)

    def _done(self, res, err):
        self.after_cancel(self._job)
        self._end = res, err
        self.destroy()


class MoveDialog(tk.Toplevel):
    """Another place or name for a folder.  ``result``: the new path, or None."""

    def __init__(self, master, what, old):
        super().__init__(master)
        self.title('Move or rename')
        self.transient(master.winfo_toplevel())
        self.resizable(False, False)
        self.old, self.result = Path(old), None
        f = ttk.Frame(self, padding=(20, 16))
        f.pack(fill='both', expand=True)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=what, font=('TkDefaultFont', 13, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        self.name, self.place = tk.StringVar(value=self.old.name), tk.StringVar(value=str(self.old.parent))
        ttk.Label(f, text='Name').grid(row=1, column=0, sticky='w', padx=(0, 10), pady=3)
        e = ttk.Entry(f, textvariable=self.name, width=56)
        e.grid(row=1, column=1, sticky='we', pady=3)
        ttk.Label(f, text='In the folder').grid(row=2, column=0, sticky='w', padx=(0, 10), pady=3)
        ttk.Entry(f, textvariable=self.place, width=56).grid(row=2, column=1, sticky='we', pady=3)
        ttk.Button(f, text='Browse\u2026', command=self._browse).grid(row=2, column=2, padx=(6, 0))
        ttk.Label(f, text='The folder is moved with everything in it. All projects that use it, and the list of recent projects, are changed to '
                          'the new place.', foreground=MUTED, wraplength=520, justify='left').grid(row=3, column=0, columnspan=3, sticky='w', pady=(8, 0))
        bar = ttk.Frame(f)
        bar.grid(row=4, column=0, columnspan=3, sticky='e', pady=(14, 0))
        self.ok = ttk.Button(bar, text='Move', style='Accent.TButton', command=self._ok)
        ttk.Button(bar, text='Cancel', command=self.destroy).pack(side='right')
        self.ok.pack(side='right', padx=8)
        for v in (self.name, self.place):
            v.trace_add('write', lambda *_a: self._state())
        self._state()
        self.bind('<Return>', lambda _e: self._ok())
        self.bind('<Escape>', lambda _e: self.destroy())
        e.focus_set()

    def _browse(self):
        d = filedialog.askdirectory(parent=self, title='Folder to move it to', initialdir=self.place.get(), mustexist=True)
        if d:
            self.place.set(d)

    def path(self):
        name, place = self.name.get().strip(), self.place.get().strip()
        return Path(place).expanduser() / name if name and place else None

    def _state(self):
        new = self.path()
        self.ok.configure(state='normal' if new is not None and str(new) != str(self.old) else 'disabled',
                          text='Rename' if new is not None and new.parent == self.old.parent else 'Move')

    def _ok(self):
        if str(self.ok.cget('state')) == 'normal':
            self.result = self.path()
            self.destroy()


class ClearFinishedDialog(tk.Toplevel):
    """What is removed from a finished project, what stays.  ``result``: None, or {'images': whether the page images go}."""

    def __init__(self, master, project, sizes):
        super().__init__(master)
        self.title('Clear project data')
        self.transient(master.winfo_toplevel())
        self.resizable(False, False)
        self.sizes, self.result = sizes, None
        f = ttk.Frame(self, padding=(20, 16))
        f.pack(fill='both', expand=True)
        say = lambda text, **kw: ttk.Label(f, text=text, wraplength=520, justify='left', **kw)
        say(project.name, font=('TkDefaultFont', 13, 'bold')).pack(anchor='w')
        say('These stay: the translation, all JSON files with your corrections, the cut-out illustrations and the PDF. '
            'The scans are not touched.').pack(anchor='w', pady=(6, 0))
        say('Removed for good: test pictures of the program, comparisons with the scans%s.' % (
            ', and the pages drawn for the PDF' if any(f.name.startswith('page_') for f in sizes['files']) else '')).pack(anchor='w', pady=(6, 0))
        self.keep = tk.BooleanVar(value=False)
        box = ttk.Checkbutton(f, text='Keep page images, so it can still be rendered without the scans  (%s)' % human_bytes(sizes['images']),
                              variable=self.keep, command=self._say)
        box.pack(anchor='w', pady=(14, 0))
        say('Without them, rendering or reopening the project makes them again from the scans, so the scans have to stay as they are. Each image '
            'is made again once before it is removed, and one that does not come out the same is kept.', foreground=MUTED).pack(anchor='w', padx=(24, 0))
        self.gone = say('')
        self.gone.pack(anchor='w', pady=(14, 0))
        self.warn = say('', foreground=STATUS_COLORS['warn'])
        self.warn.pack(anchor='w')
        if not sizes['scans_there']:                                          # they could not be made again
            self.keep.set(True)
            box.configure(state='disabled')
            self.warn.configure(text='The scans are not in their folder: the page images have to stay.')
        bar = ttk.Frame(f)
        bar.pack(anchor='e', pady=(14, 0))
        ttk.Button(bar, text='Cancel', command=self.destroy).pack(side='right')
        self.ok = ttk.Button(bar, text='Clear', command=self._ok)
        self.ok.pack(side='right', padx=8)
        self.bind('<Escape>', lambda _e: self.destroy())
        self._say()

    def freed(self):
        return self.sizes['other'] + (0 if self.keep.get() else self.sizes['images'])

    def _say(self):
        self.gone.configure(text='Frees %s.' % human_bytes(self.freed()) if self.freed() else 'There is nothing to remove.')
        self.ok.configure(state='normal' if self.freed() else 'disabled')

    def _ok(self):
        self.result = {'images': not self.keep.get()}
        self.destroy()


class ProjectsTab(ttk.Frame):
    """One of the two lists, and at the right what is known of the selected project."""

    def __init__(self, master, screen, finished):
        super().__init__(master, padding=(0, 10, 0, 0))
        self.screen, self.finished = screen, finished
        self.root_shown, self._note_job, self._filling = None, None, False
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        lf = ttk.Frame(self)
        lf.grid(row=0, column=0, sticky='ns', padx=(0, 18))
        lf.rowconfigure(0, weight=1)
        self.list = ttk.Treeview(lf, columns=('work', 'size'), selectmode='browse')
        for c, text, width, anchor in (('#0', 'Project', 310, 'w'), ('work', 'Work', 130, 'w'), ('size', 'Disk', 76, 'e')):
            self.list.heading(c, text=text, anchor=anchor)
            self.list.column(c, width=width, anchor=anchor, stretch=False)
        self.list.tag_configure('gone', foreground=MUTED)
        self.list.tag_configure('open', foreground=TITLE)                     # as its name at the top of the window
        ys = ttk.Scrollbar(lf, orient='vertical', command=self.list.yview)
        self.list.configure(yscrollcommand=ys.set)
        self.list.grid(row=0, column=0, sticky='ns')
        ys.grid(row=0, column=1, sticky='ns')
        self.list.bind('<<TreeviewSelect>>', lambda _e: self._selected())
        self.list.bind('<Double-1>', lambda e: self.list.identify_row(e.y) and self.main())
        self.list.bind('<Return>', lambda _e: self.main())

        self.scroll = ScrollFrame(self, width=420)
        self.scroll.grid(row=0, column=1, sticky='nsew')
        self.empty = ttk.Label(self.scroll.inner, foreground=MUTED, wraplength=420, justify='left', text=(
            'No finished projects. Move to finished, in the list of the ongoing ones, puts a project here.' if finished else
            'No projects yet. Every new project appears here; Add existing\u2026 brings in one that was made before.'))
        d = self.detail = ttk.Frame(self.scroll.inner)
        d.columnconfigure(1, weight=1)
        self.title = ttk.Label(d, text='', font=('TkDefaultFont', 14, 'bold'))
        self.title.grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        self.now = ttk.Label(d, text='', foreground=TITLE)
        self.now.grid(row=0, column=2, sticky='e', padx=(10, 8), pady=(0, 8))
        self.values = {}
        for r, (key, name) in enumerate((('work', 'Work'), ('pages', 'Pages'), ('texts', 'Texts'), ('spent', 'Cost of translation'),
                                         ('pdf', 'PDF'), ('disk', 'Disk space'), ('dates', 'Dates'), ('input', 'Scans'), ('root', 'Project folder')), 1):
            ttk.Label(d, text=name, foreground=MUTED).grid(row=r, column=0, sticky='nw', padx=(0, 16), pady=4)
            v = self.values[key] = CopyText(d)
            v.grid(row=r, column=1, sticky='we', pady=4)
        self.move_btns = {k: ttk.Button(d, text='Move or rename\u2026', command=lambda k=k: self.move(k)) for k in ('input', 'root')}
        self.move_btns['input'].grid(row=8, column=2, padx=(10, 8), pady=3, sticky='ne')
        self.move_btns['root'].grid(row=9, column=2, padx=(10, 8), pady=3, sticky='ne')
        ttk.Label(d, text='Notes', foreground=MUTED).grid(row=10, column=0, sticky='nw', padx=(0, 16), pady=(12, 4))
        self.notes = tk.Text(d, height=6, width=30, wrap='word', bg=TEXT_BG, fg=TEXT_FG, insertbackground=TEXT_FG, relief='flat', font='TkDefaultFont',
                             highlightthickness=0, padx=8, pady=6, undo=True, selectbackground=SEL_BG, selectforeground=SEL_FG)
        self.notes.grid(row=10, column=1, columnspan=2, sticky='we', padx=(0, 8), pady=(12, 4))
        self.notes.bind('<<Modified>>', self._typed)
        self.notes.bind('<FocusOut>', lambda _e: self.store_notes())
        bar = ttk.Frame(d)
        bar.grid(row=11, column=0, columnspan=3, sticky='w', pady=(16, 0))
        last = ttk.Frame(d)
        last.grid(row=12, column=0, columnspan=3, sticky='w', pady=(8, 8))
        self.buttons = {}
        rows = ((('render', 'Render\u2026', self.view), ('pdf', 'Open PDF', self.open_pdf), ('reopen', 'Reopen', self.reopen)),
                (('clear', 'Clear project data\u2026', self.clear), ('folder', 'Show folder', self.show_folder), ('forget', 'Remove from list', self.forget))) \
            if finished else \
            ((('open', 'Open', self.open), ('pdf', 'Open PDF', self.open_pdf), ('finish', 'Move to finished', self.finish)),
             (('folder', 'Show folder', self.show_folder), ('forget', 'Remove from list', self.forget)))
        for frame, buttons in zip((bar, last), rows):
            for k, text, command in buttons:
                b = self.buttons[k] = ttk.Button(frame, text=text, command=command, **({'style': 'Accent.TButton'} if k in ('open', 'render') else {}))
                b.pack(side='left', padx=(0, 8))
        self.main = self.view if finished else self.open

    # ---------------------------------------------------------------- the list
    @property
    def root(self):
        s = self.list.selection()
        return s[0] if s else None

    def fill(self, roots, want=None):
        self.store_notes()
        want = want or self.root
        self._filling = True
        self.list.delete(*self.list.get_children())
        for r in roots:
            self.list.insert('', 'end', iid=r, text=name_of(r))
            self.row(r)
        self._filling = False
        rows = self.list.get_children()
        if rows:
            self.list.selection_set(want if want in rows else rows[0])
            self.list.see(want if want in rows else rows[0])
        self._selected()

    def row(self, root):
        """What the list says of a project, when it is known."""
        if not self.list.exists(root):
            return
        s = self.screen.known.get(root)
        gone = not (Path(root) / 'project.json').exists()
        self.list.item(root, text=('\u25cf ' if self.screen.is_open(root) else '') + name_of(root), values=('not found', '') if gone else (PM.work_done(s), human_bytes(s['bytes'])) if isinstance(s, dict) else ('\u2026', ''),
                       tags=('gone',) if gone else ('open',) if self.screen.is_open(root) else ())

    def _selected(self):
        if self._filling:
            return
        if self.root != self.root_shown:
            self.store_notes()
        self.show()
        self.screen.app.refresh_foot()

    # ---------------------------------------------------------------- one project
    def show(self):
        root = self.root
        if root is None:
            self.root_shown = None
            self.detail.pack_forget()
            self.empty.pack(anchor='w', pady=10)
            return
        self.empty.pack_forget()
        self.detail.pack(fill='both', expand=True)
        s = self.screen.known.get(root)
        gone = not (Path(root) / 'project.json').exists()
        known = isinstance(s, dict) and not gone
        here = self.screen.is_open(root)
        self.title.configure(text=name_of(root), foreground=TITLE if here else TEXT_FG)
        self.now.configure(text='\u25cf Open now' if here else '')
        if not self.finished:
            self.buttons['open'].configure(text='Go to its pages' if here else 'Open')
        say = lambda k, text, level=None: self.values[k].configure(text=text, foreground=STATUS_COLORS[level] if level else TEXT_FG)
        for k in self.values:
            say(k, '' if gone else '\u2026')
        say('root', short_path(root))
        if gone:
            say('work', 'The folder is not there. If it was moved by hand, add it again at its new place with Add existing\u2026', 'warn')
        elif isinstance(s, str):
            say('work', s, 'fail')
        elif known:
            say('work', PM.work_done(s).capitalize().replace('pdf', 'PDF'))
            say('pages', '%d, from %d scan%s' % (s['pages'], s['scans'], '' if s['scans'] == 1 else 's') if s['pages'] else '%d scans, not read yet' % s['scans'])
            say('texts', '%d of %d translated' % (s['translated'], s['texts']) if s['texts'] else '\u2013')
            say('spent', s['spent'] + (' (price of the tokens; on a Claude subscription not billed)' if '$' in s['spent'] else ''))
            say('pdf', human_bytes(s['pdf_bytes']) if s['pdf'] else 'not made yet')
            say('disk', '%s, and %s of scans' % (human_bytes(s['bytes']), human_bytes(s['scan_bytes']))
                + ('. The page images were removed.' if s['missing'] else ''))
            say('dates', 'Begun %s%s' % (s['created'] or 'before they were noted', ', finished %s' % s['finished'] if s['finished'] else ''))
            say('input', short_path(s['input']) + ('' if s['input_there'] else '\nThe folder is not there.'), None if s['input_there'] else 'warn')
        for k, b in {**self.buttons, **self.move_btns}.items():
            on = k == 'forget' or not gone and (k in ('open', 'folder', 'finish', 'root') or known and {
                'pdf': s['pdf'], 'render': s['processed'] and s['translated'], 'input': s['input_there']}.get(k, True))
            b.configure(state='normal' if on else 'disabled')
        self._show_notes(root, gone)

    def _show_notes(self, root, gone):
        if root == self.root_shown:                                            # being typed: left alone
            return
        self.root_shown = root
        text = ''
        if not gone:
            try:
                text = self.screen.project(root).notes
            except ProjectError:
                gone = True
        self.notes.configure(state='normal')
        self.notes.delete('1.0', 'end')
        self.notes.insert('1.0', text)
        self.notes.edit_reset()
        self.notes.edit_modified(False)
        if gone:
            self.notes.configure(state='disabled')

    def _typed(self, _e):
        if self.notes.edit_modified():
            if self._note_job:
                self.after_cancel(self._note_job)
            self._note_job = self.after(NOTE_WAIT, self.store_notes)

    def store_notes(self):
        if self._note_job:
            self.after_cancel(self._note_job)
            self._note_job = None
        root = self.root_shown
        if root is None or not self.notes.edit_modified():
            return
        try:
            self.screen.project(root).set_notes(self.notes.get('1.0', 'end'))
            self.notes.edit_modified(False)
        except (OSError, ProjectError) as e:
            self.screen.say('The note could not be stored: %s' % e, 'fail')

    # ---------------------------------------------------------------- what the buttons do
    def open(self):
        if self.root and str(self.buttons['open'].cget('state')) == 'normal':
            self.store_notes()
            if self.screen.is_open(self.root):                                 # opened again it would lose what its screens show
                self.screen.app.show_screen('pages')
            else:
                self.screen.app.open_project(self.root)

    def view(self):
        if self.root and str(self.buttons['render'].cget('state')) == 'normal':
            self.screen.view(self.root)

    def open_pdf(self):
        s = self.screen.known.get(self.root)
        if isinstance(s, dict) and s['pdf']:
            reveal_in_file_manager(s['pdf'])

    def show_folder(self):
        reveal_in_file_manager(self.root)

    def finish(self):
        self.screen.finish(self.root)

    def reopen(self):
        self.screen.reopen(self.root)

    def clear(self):
        self.screen.clear(self.root)

    def forget(self):
        self.screen.forget(self.root)

    def move(self, which):
        self.screen.move(self.root, which)


class ProjectsScreen(Screen):
    NAME, TITLE = 'projects', 'Projects'

    def __init__(self, master, app):
        super().__init__(master, app)
        self.known = {}                          # folder -> projects.summary, or why it cannot be read
        self._round = 0
        f = ttk.Frame(self, padding=(18, 0, 14, 4))
        f.pack(fill='both', expand=True)
        self.nb = ttk.Notebook(f)
        self.nb.place(x=0, y=0, relwidth=1, relheight=1)
        self.tabs = [ProjectsTab(self.nb, self, done) for done in (False, True)]
        for t in self.tabs:
            self.nb.add(t, text='')
        bar = ttk.Frame(f)
        bar.place(relx=1, y=0, anchor='ne')
        self.add_btn = ttk.Button(bar, text='Add existing\u2026', command=self.add)
        self.add_btn.pack(side='right')
        ttk.Button(bar, text='New project\u2026', command=app.new_project).pack(side='right', padx=8)
        self.nb.bind('<<NotebookTabChanged>>', lambda _e: app.refresh_foot())

    @property
    def tab(self):
        return self.tabs[self.nb.index('current')]

    def project(self, root):
        """The project in a folder; the open one, or the one that is looked at, as its window has it: neither writes over the other."""
        v = self.app.viewer
        for p in (self.app.project, v.project if v is not None and v.winfo_exists() else None):
            if p is not None and str(p.root) == str(root):
                return p
        return Project.load(root)

    def is_open(self, root):
        return self.app.project is not None and str(self.app.project.root) == str(root)

    def shown(self):
        self.refresh()

    def refresh(self, want=None):
        """The lists anew, then what is known of each project, measured again."""
        ongoing, finished = [], []
        for r in self.app.known_projects():
            try:
                done = bool(self.project(r).finished)
            except ProjectError:
                done = self.tabs[1].list.exists(r)             # not to be read now: it stays where it was
            (finished if done else ongoing).append(r)
        for t, roots, name in zip(self.tabs, (ongoing, finished), ('Ongoing', 'Finished')):
            self.nb.tab(t, text='%s (%d)' % (name, len(roots)))
            t.fill(roots, want if want in roots else None)
        self._round += 1
        self._measure(list(dict.fromkeys(([want] if want in ongoing + finished else []) + ongoing + finished)), self._round)

    def _measure(self, roots, no, per_token=None, first=True):
        """One project after the other, so that the disk is not asked for all of them at once."""
        if not roots or no != self._round:
            return
        root, every = roots[0], self.app.known_projects()

        def work():
            rate = spending.rate(every) if first else per_token
            try:
                return rate, PM.summary(root, rate)
            except (ProjectError, OSError, ValueError, KeyError, TypeError) as e:
                return rate, str(e)

        def done(res, err):
            if not self.winfo_exists() or no != self._round:
                return
            rate, s = res if err is None else (per_token, str(err))
            self.known[root] = s
            for t in self.tabs:
                t.row(root)
                if t.root == root:
                    t.show()
            self.app.refresh_foot()
            self._measure(roots[1:], no, rate, False)
        run_async(self, work, done)

    def figures(self):
        here = [self.known.get(r) for r in self.tab.list.get_children()]
        here = [s for s in here if isinstance(s, dict)]
        return [Fact('projects', 'Projects', len(self.tab.list.get_children())), Fact('pages', 'Pages', sum(s['pages'] for s in here)),
                Fact('data', 'Project data', human_bytes(sum(s['bytes'] for s in here))),
                Fact('size', 'Size of the scans', human_bytes(sum(s['scan_bytes'] for s in here)))]

    def hint(self):
        p = self.app.project
        return 'A double click %s the project%s' % ('shows' if self.tab.finished else 'opens', '. Open now: %s' % p.name if p else ''), None

    def leave(self):
        for t in self.tabs:
            t.store_notes()
        return True

    # ---------------------------------------------------------------- what can be done
    def _busy(self, root):
        """True, with a message, while a program is running: it may read or write what would be moved or removed."""
        w = self.app.active_run()
        if w is not None:
            messagebox.showinfo('A run is in progress', 'Wait until the running %s has finished (or stop it).' % w.WHAT, parent=self)
            return True
        v = self.app.viewer
        if v is not None and v.winfo_exists() and str(v.project.root) == str(root):
            v.close()
        return False

    def _set_aside(self, root):
        """The project is closed when it is the open one.  -> (whether to go on, whether it was open)."""
        p = self.app.project
        if p is None or str(p.root) != str(root):
            return True, False
        return self.app.close_project(to='projects') is not False, True

    def add(self):
        d = filedialog.askdirectory(parent=self, title='Folder of a project (the one with project.json)', mustexist=True)
        if not d:
            return
        try:
            root = str(Project.load(d).root)
        except ProjectError as e:
            messagebox.showerror('Add existing', str(e), parent=self)
            return
        # one that was moved by hand takes the place of its entry that leads nowhere
        gone = [r for r in self.app.known_projects() if r != root and not Path(r).exists() and Path(r).name == Path(root).name]
        self.app.forget_projects(gone)
        self.app.know_project(root)
        self.refresh(root)
        self._front(root)

    def finished_opened(self, root):
        """A finished project was to be opened (from the list of recent ones, or by its folder)."""
        self.refresh(root)
        self._front(root)
        self.say('%s is finished: look at it with Render\u2026, or Reopen it to work on it' % name_of(root))

    def _front(self, root):
        for t in self.tabs:
            if t.list.exists(root):
                self.nb.select(t)

    def forget(self, root):
        if messagebox.askyesno('Remove from list?', '%s is only taken off this list. Its files stay where they are:\n\n%s\n\nRemove it from the list?' % (
                name_of(root), root), parent=self):
            self.app.forget_projects([root])
            self.known.pop(root, None)
            self.refresh()

    def finish(self, root):
        if self._busy(root):
            return
        on, _was = self._set_aside(root)
        if not on:
            return
        self._mark(root, True, 'moved to the finished projects')

    def _mark(self, root, finished, said):
        try:
            p = self.project(root)
            p.set_finished(finished)
        except (OSError, ProjectError) as e:
            messagebox.showerror('Projects', str(e), parent=self)
            return
        self.refresh(root)
        self._front(root)
        self.say('%s: %s' % (p.name, said), 'ok')

    def reopen(self, root):
        """Back to the ongoing ones.  The page images are made again first: every step of the work needs them."""
        if self._busy(root) or self.images_ready(root, 'Reopen') is None:
            return
        self._mark(root, False, 'is an ongoing project again')

    def images_ready(self, root, what):
        """Make the page images again when they were removed, after a question.  -> the names of those that were made, None: not ready."""
        p = self.project(root)
        gone = page_images.missing(p.book_dir())
        if not gone:
            return []
        scans = page_images.scans_gone(p.book_dir(), p.input_dir)
        if scans:
            messagebox.showerror(what, 'The page images of this project were removed, and they can only be made again from the scans. %d of them '
                                       'are not in %s: %s%s' % (len(scans), p.input_dir, ', '.join(scans[:5]), '\u2026' if len(scans) > 5 else ''), parent=self)
            return None
        need = self._size_of(p, gone)
        if not messagebox.askokcancel(what, 'The original image data of this project was removed when it was cleared. It has to be made again from the '
                                            'scans, which needs about %s on the disk.\n\nText, layout, translation and corrections stay as they are.'
                                      % human_bytes(need), icon='warning', parent=self):
            return None
        try:
            res = Work(self, 'Restoring page images', 'The page images of %s are made again from %d scan%s.' % (
                p.name, len(gone), '' if len(gone) == 1 else 's')).run(lambda tell: page_images.restore(p.book_dir(), p.input_dir, tell))
        except page_images.Stopped:
            self.say('Stopped. The images that were made stay; the next time the rest is made.', 'warn')
            self.refresh(root)
            return None
        except OSError as e:
            messagebox.showerror(what, 'The page images could not be made: %s' % e, parent=self)
            return None
        if res['failed']:
            why = sorted(set(res['failed'].values()))
            messagebox.showerror(what, '%d page image%s could not be made again:\n\n%s' % (
                len(res['failed']), '' if len(res['failed']) == 1 else 's', '\n'.join(why[:8]) + ('\n\u2026' if len(why) > 8 else '')), parent=self)
            self.refresh(root)
            return None
        return res['made']

    @staticmethod
    def _size_of(p, gone):
        """About what the images need: three bytes for a pixel, a little less for paper."""
        n = 0
        for name, folder in gone:
            for page, f, _other in page_images.pages_of(p.book_dir(), name, folder)[1]:
                n += 0 if f.exists() else page['full_width'] * page['full_height'] * 2.7
        return n

    def view(self, root):
        """A finished project in the render window without anything that edits."""
        v = self.app.viewer
        if v is not None and v.winfo_exists():
            if str(v.project.root) == str(root):
                v.deiconify()
                v.lift()
                return
            if not v.close():
                return
        made = self.images_ready(root, 'Render')
        if made is None:
            return
        from gui_render import ViewWindow
        try:
            p = Project.load(root)
        except ProjectError as e:
            messagebox.showerror('Render', str(e), parent=self)
            return
        self.app.viewer = ViewWindow(self.app, p, on_close=lambda: self._viewed(root, made))

    def _viewed(self, root, made):
        """The window was closed: page images that were only made for it can go again."""
        self.app.viewer = None
        if made and messagebox.askyesno('Remove the page images again?', 'They were made again to render this project. Removing them frees the space; '
                                                                         'they can be made again at any time.\n\nRemove them?', parent=self):
            p = Project.load(root)
            try:
                Work(self, 'Removing page images', 'The page images of %s are removed.' % p.name).run(
                    lambda tell: page_images.remove(p.book_dir(), p.input_dir, tell, trusted=made))
            except page_images.Stopped:
                pass
            except OSError as e:
                messagebox.showerror('Page images', str(e), parent=self)
        self.refresh(root)

    def clear(self, root):
        if self._busy(root):
            return
        try:
            p = self.project(root)
            sizes = PM.clearable(p)
        except (OSError, ProjectError) as e:
            messagebox.showerror('Clear project data', str(e), parent=self)
            return
        here = page_images.removable(p.book_dir())[0]
        sizes['scans_there'] = not here or any(page_images.scan_file(p.input_dir, page_images.pages_of(p.book_dir(), n, d)[0]).is_file() for n, d in here)
        d = ClearFinishedDialog(self, p, sizes)
        d.grab_set()
        self.wait_window(d)
        if d.result is None:
            return
        before = p.data_bytes()
        try:
            res = Work(self, 'Clear project data', 'Each page image of %s is made again once and compared, then removed.' % p.name if d.result['images'] else
                       'Files of %s are removed.' % p.name).run(lambda tell: PM.clear_finished(p, d.result['images'], tell))
        except page_images.Stopped:
            self.say('Stopped. Nothing was removed.', 'warn')
            return
        except (OSError, ProjectError) as e:
            messagebox.showerror('Clear project data', str(e), parent=self)
            self.refresh(root)
            return
        kept = res['kept']
        self.refresh(root)
        self.say('%s: %s freed%s' % (p.name, human_bytes(before - p.data_bytes()), '. %d page image%s stayed: %s' % (
            len(kept), '' if len(kept) == 1 else 's', ', '.join(sorted(set(kept.values())))) if kept else ''), 'warn' if kept else 'ok')

    def move(self, root, which):
        if self._busy(root):
            return
        self.tab.store_notes()
        try:
            p = self.project(root)
        except ProjectError as e:
            messagebox.showerror('Move', str(e), parent=self)
            return
        old = p.input_dir if which == 'input' else str(p.root)
        d = MoveDialog(self, 'Folder with the scans' if which == 'input' else 'Folder of the project', old)
        d.grab_set()
        self.wait_window(d)
        if d.result is not None:
            self.move_to(root, old, d.result)

    def move_to(self, root, old, new):
        every = self.app.known_projects()
        open_one = str(self.app.project.root) if self.app.project is not None else None
        touched = [r for r in every if PM.inside(r, old) or self._uses(r, old)]
        v = self.app.viewer
        if v is not None and v.winfo_exists() and str(v.project.root) in touched:
            v.close()
        again = open_one in touched
        if again and self.app.close_project(to='projects') is False:
            return
        places = dict(zip(every, every))
        try:
            places = dict(zip(every, Work(self, 'Moving', '%s is moved to %s.' % (Path(old).name, new)).run(
                lambda tell: PM.move_folder(old, new, every, tell))))
        except page_images.Stopped:
            self.say('Stopped. Nothing was moved.', 'warn')
        except (OSError, ProjectError) as e:
            messagebox.showerror('Move', str(e), parent=self)
        else:
            self.app.projects_moved(places)
            self.known = {places.get(r, r): s for r, s in self.known.items()}
            self.say('Moved to %s' % short_path(new), 'ok')
        if again:
            self.app.set_project(Project.load(places[open_one]))
            self.app.show_screen('projects')
        self.refresh(places.get(root, root))

    def _uses(self, root, folder):
        try:
            return PM.inside(self.project(root).input_dir, folder)
        except ProjectError:
            return False
