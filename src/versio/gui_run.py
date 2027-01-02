"""Run screens: start a pipeline program as a subprocess and show its output live.

The settings of the book are not here but in the settings screen (``gui_settings.py``): each screen shows its part of them in
a line, with a button that opens them, and asks about changes there that are not stored before it starts.

``RunScreen`` runs ``versio.py``; its mode ``ocrfix`` runs only stage 5
(``ocrfix.py run``, ``project.ocrfix_command``): the saved edits and decisions of the GUI go into
``document.corrected.json`` in seconds, without redoing stage 4.

``TranslateScreen`` runs ``translate.py`` -> ``translation/translations.json``, for the whole book or some pages.

``RenderRunWindow`` runs ``render.py`` with the project's render settings and adjustments -> ``render/`` (page images,
comparisons, layout and report; optionally ``book.pdf``), for the whole book or some pages.  It still has a window of its own, with a foot.

*Start all stages* on the pipeline screen runs the pipeline (with its OCR correction) and then the translation, one after the
other (``RunScreen.start_all``).

All share ``ProcessScreen``: what to do at the left with Start / Stop, the live log at the right, ``on_done`` when the run ends.
How far it is (``progress.py``) and how it ended is shown in the foot of the window."""
import time
import shlex
import tkinter as tk
from tkinter import messagebox, ttk

from gui_foot import Fact, Foot
from gui_screen import Screen
from gui_widgets import (CopyText, MUTED, STATUS_COLORS, ScrollFrame, TEXT_BG, TEXT_FG, SEL_BG, SEL_FG, mono_font, show_busy,
                         wrapped)
from gui_settings import summary
from gui_worktable import WorkDialog, WorkTable, resumed_note, scan_rows, source_rows, text_rows, texts_on
from project import PipelineRun, ProjectError, check_params, check_render, check_translation, tiffs_in
from progress import Progress, about, clock, is_problem
import spreads

LEFT = 400                       # px: the column with what to do


class ProcessScreen(Screen):
    """Base: a settings area (``_build_settings``), Start / Stop, a log.  ``_prepare()`` validates, saves the
    settings and returns ``(argument list, command line)`` or None to cancel.  ``unsaved()`` returns the pages whose
    *Correct words* screen has unsaved changes: they are not in ``review/`` yet, so a run would not see them.

    A run that ended well is not started again by accident: *Finished* stands in the place of the buttons until another screen
    was shown (``hidden``).  One that was stopped or failed can be started again at once."""

    WHAT = 'run'                # "Wait until the running <WHAT> has finished"
    AREA = ''                   # its settings on the settings screen (gui_settings.AREAS)
    KIND = ''                   # of its program (progress.Progress)
    mode = ''

    def __init__(self, master, app, project, on_done=None, unsaved=None):
        super().__init__(master, app)
        self.project = project
        self.on_done = on_done
        self.unsaved = unsaved or (lambda: [])
        self.run = None
        self.started, self.took = 0.0, None
        self.progress = None                       # of the program that runs or ran last
        self.state = 'not started'                 # and how it ended
        self.stages, self.stage = [], 0            # several programs in a row (_start): [(name, function -> (cmd, line) or None)]
        self.controls = []

        f = ttk.Frame(self, padding=(18, 4, 12, 2))
        f.pack(fill='both', expand=True)
        f.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky='ns', padx=(0, 16))
        bar = ttk.Frame(left)
        bar.pack(side='bottom', fill='x', pady=(10, 4))
        scroll = ScrollFrame(left, width=LEFT)
        scroll.pack(fill='both', expand=True)
        self._build_settings(scroll.inner)
        self.warn = CopyText(scroll.inner, foreground=STATUS_COLORS['warn'])
        self.warn.pack(fill='x', pady=(12, 6), padx=(0, 8))
        self.buttons = ttk.Frame(bar)
        self.buttons.grid(row=0, column=0, sticky='w')
        self.start_btn = ttk.Button(self.buttons, style='Accent.TButton', text='Start', command=self.start)
        self.start_btn.pack(side='left')
        self._build_start(self.buttons)
        self.stop_btn = ttk.Button(self.buttons, text='Stop', command=self.stop, state='disabled')
        self.stop_btn.pack(side='left', padx=6)
        self.finished_lbl = ttk.Label(bar, text='Finished', foreground=STATUS_COLORS['ok'], font=('TkDefaultFont', 13, 'bold'))
        self.finished = False                      # the last run ended well, and the screen was not left since

        box = ttk.Frame(f)
        box.grid(row=0, column=1, sticky='nsew')
        self.log = tk.Text(box, wrap='none', font=mono_font(-1), bg=TEXT_BG, fg=TEXT_FG, insertbackground=TEXT_FG, width=20, height=5,
                           selectbackground=SEL_BG, selectforeground=SEL_FG, relief='flat', highlightthickness=0, state='disabled', padx=10, pady=8)
        self.log.tag_configure('warn', foreground=STATUS_COLORS['warn'])
        self.log.tag_configure('fail', foreground=STATUS_COLORS['fail'])
        self.log.tag_configure('head', foreground=MUTED)
        self.log.tag_configure('empty', foreground=MUTED)
        self.log.tag_raise('sel')
        ys = ttk.Scrollbar(box, orient='vertical', command=self.log.yview)
        xs = ttk.Scrollbar(box, orient='horizontal', command=self.log.xview)
        self.log.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.log.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self._empty_log('What the program reports appears here.')
        self._warn()

    # ---- the foot
    def running(self):
        return self.run is not None and self.run.running

    def now(self):
        """What the run is doing, for the foot of any screen."""
        name = self.stages[self.stage][0] if 0 <= self.stage < len(self.stages) else ''
        return '%s: %s' % (name or self.TITLE, self.progress.what if self.progress else 'starting')

    def time_left(self):
        left = self.progress.left() if self.progress else None
        return clock(time.time() - self.started) if left is None else about(left)

    def figures(self):
        if self.progress is None:
            return self._idle_figures()
        facts = [Fact(k.lower(), k, v, 'warn' if k in ('Flagged', 'Uncertain') and v else None) for k, v in self.progress.counts.items()]
        facts.append(Fact('elapsed', 'Time', clock(self.took if self.took is not None else time.time() - self.started)))
        if self.progress.warnings:
            facts.append(Fact('warnings', 'Warnings', self.progress.warnings, 'warn'))
        return facts

    def _idle_figures(self):
        return []

    def hint(self):
        return self.app.step_hint(self.NAME)

    def _tell(self):
        """The foot shows how far the run is."""
        self.app.refresh_foot()

    def _empty_log(self, text=''):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.insert('1.0', text, 'empty')
        self.log.configure(state='disabled')

    # ---- for subclasses
    def _build_settings(self, f):
        pass

    def _build_start(self, bar):
        """More buttons beside Start (in ``self.controls``: off while a run is going)."""

    def _prepare(self):
        raise NotImplementedError

    def _warn(self):
        self.warn.configure(text='')

    def _control_state(self, w):
        """State of a settings control when no run is going (subclasses disable what does not apply)."""
        return 'readonly' if isinstance(w, ttk.Combobox) else 'normal'

    # ---- the settings of the book
    def _settings_row(self, f):
        self._heading(f, 'Settings')
        self.settings_lbl = wrapped(ttk.Label(f, text=summary(self.project, self.AREA), foreground=MUTED, justify='left'))
        self.settings_lbl.pack(fill='x')
        self.settings_btn = ttk.Button(f, text='Settings\u2026', command=lambda: self.app.open_settings(self.AREA))
        self.settings_btn.pack(anchor='w', pady=(6, 0))

    @staticmethod
    def _heading(f, text):
        ttk.Label(f, text=text, font=('TkDefaultFont', 12, 'bold')).pack(anchor='w', pady=(12 if f.winfo_children()[:-1] else 0, 4))

    @staticmethod
    def _remark(f, text, pady=(6, 0), padx=0):
        w = wrapped(ttk.Label(f, text=text, foreground=MUTED, justify='left'))
        w.pack(fill='x', pady=pady, padx=padx)
        return w

    def settings_changed(self):
        self.settings_lbl.configure(text=summary(self.project, self.AREA))
        if not self.running():
            self._warn()

    def _set_finished(self, on):
        self.finished = on
        if on:
            self.buttons.master.rowconfigure(0, minsize=self.buttons.winfo_reqheight())       # nothing moves
            self.buttons.grid_remove()
            self.finished_lbl.grid(row=0, column=0, sticky='w')
        else:
            self.finished_lbl.grid_remove()
            self.buttons.grid()

    def hidden(self):
        if self.finished:
            self._set_finished(False)

    def shown(self):
        if not self.running():
            self.progress = None                   # the figures are those of the book again, not of the last run
            self.settings_changed()

    def _check_settings(self, *groups):
        """A run uses the stored settings: ask when the settings screen has changes that are not.  -> False to stay."""
        w = self.app.screens.get('settings')
        if w is None or not w.dirty_areas(groups):
            return True
        a = messagebox.askyesnocancel(
            'Unsaved settings', 'The settings have changes that are not saved, so this run would not use them.\n\n'
                                'Save them and run?\n\nNo runs without them, Cancel does not start.', icon='warning', parent=self)
        return a is not None and (not a or w.apply())

    # ---- common
    def _set_running(self, on):
        if on and self.finished:
            self._set_finished(False)
        for w in self.controls:
            w.configure(state='disabled' if on else self._control_state(w))
        self.start_btn.configure(state='disabled' if on else 'normal')
        self.stop_btn.configure(state='normal' if on else 'disabled')

    def _append(self, lines):
        if not lines:
            return
        at_end = self.log.yview()[1] >= 0.999
        self.log.configure(state='normal')
        for line in lines:
            tag = 'head' if line.startswith(('===', '$ ')) or '] wrap    ===' in line else is_problem(line)
            self.log.insert('end', line + '\n', tag or ())
            if self.progress:
                self.progress.feed(line)
        self.log.configure(state='disabled')
        if at_end:
            self.log.see('end')

    def _check_unsaved(self):
        dirty = self.unsaved()
        return not dirty or messagebox.askyesno(
            'Unsaved changes', 'Page %s has unsaved changes on the Correct words screen. They are not saved yet, so '
                               'this run will not include them.\n\nRun anyway?' % ', '.join(str(n) for n in dirty),
            icon='warning', parent=self)

    def start(self):
        if self._other_runs():
            return
        prepared = self._prepare()
        if not prepared:
            return
        self._start([('', lambda: prepared)])

    def _other_runs(self):
        """True, with a message, when a run is going: they write what the others read, so there is one at a time."""
        w = self.app.active_run()
        if w is None or w is self:
            return w is self
        self.say('Wait until the running %s has finished, or stop it' % w.WHAT, 'warn')
        return True

    def _start(self, stages):
        """Run the programs of ``stages`` one after the other; each command is made when its turn comes (it can need the
        files of the one before).  A stage without a command (None) is skipped; one that fails ends the run."""
        self.stages, self.stage = list(stages), -1
        self._empty_log()
        self.started, self.took, self.progress = time.time(), None, None
        try:
            started = self._next_stage()
        except (OSError, ProjectError) as e:
            messagebox.showerror('Cannot start', str(e), parent=self)
            return
        if started:
            self._set_running(True)
            self.after(150, self._poll)

    def kind(self):
        """Of the program that runs now (``progress.Progress``)."""
        name = self.stages[self.stage][0] if 0 <= self.stage < len(self.stages) else ''
        return {'OCR correction': 'apply', '2/2 Translation': 'translate'}.get(name, self.KIND)

    def _next_stage(self):
        """Start the next stage that has something to run.  -> False when there is none."""
        while self.stage + 1 < len(self.stages):
            self.stage += 1
            name, command = self.stages[self.stage]
            prepared = command()
            if prepared is None:
                continue
            cmd, line = prepared
            self._append((['', '=== %s ===' % name] if name else []) + ['$ ' + line, ''])
            self.run = run = PipelineRun(cmd)
            self.progress = Progress(self.kind())
            self.app.run_window = self
            show_busy(self, lambda: run.running)
            return True
        return False

    def _poll(self):
        run = self.run
        if run is None or not self.winfo_exists():
            return
        running = run.running                              # asked first: what it wrote before its end is read below
        self._append(run.drain())
        if running:
            self._tell()
            self.after(200, self._poll)
            return
        rc = run.returncode
        if rc == 0 and not run.stopped and self.stages:
            try:
                if self._next_stage():
                    self.after(150, self._poll)
                    return
            except (OSError, ProjectError) as e:
                self._append(['ERROR %s' % e])
                rc = None
        self.took = time.time() - self.started
        if run.stopped:
            text, level = 'stopped after %s' % clock(self.took), 'warn'
        elif rc == 0:
            text, level = 'finished in %s' % clock(self.took), 'ok'
        else:
            text, level = 'FAILED%s after %s, see the end of the log' % ('' if rc is None else ' (exit %s)' % rc, clock(self.took)), 'fail'
        if self.stages[self.stage][0]:                 # several: which of them ended it
            text = 'all stages ' + text if level == 'ok' else '%s: %s' % (self.stages[self.stage][0], text)
        self.state = text
        self._set_running(False)
        self._set_finished(level == 'ok')
        self._ended(level == 'ok')
        self._warn()
        self.say('%s: %s' % (self.TITLE, text) if not self.stages[self.stage][0] else text[0].upper() + text[1:], level)
        if self.on_done:
            self.on_done()

    def _ended(self, well):
        """After the last program of a run."""

    def stop(self):
        if self.run is not None and self.run.running:
            self.stages = self.stages[:self.stage + 1]          # nothing follows, even if this one just ended by itself
            self.run.stop()
            self.progress.what = 'stopping'
            self._tell()

    def destroy(self):
        if self.running():
            self.run.stop()
        super().destroy()

    def _ask_with_table(self, title, start, sections, notes):
        """The question before a run -> True to start."""
        d = WorkDialog(self, title, start, sections, notes)
        self.wait_window(d)
        return d.result


class RunScreen(ProcessScreen):
    """The pipeline (``mode='pipeline'``, versio.py) or stage 5 alone (``mode='ocrfix'``)."""

    def __init__(self, master, app, project, on_done=None, mode='pipeline', unsaved=None, redo='', dont_ask=None):
        self.mode = mode
        self._redo0 = redo              # suggested scans (that of the selected page); the choice stays "process new"
        ocrfix = mode == 'ocrfix'
        self.NAME, self.KIND = ('apply',) * 2 if ocrfix else ('pipeline',) * 2
        self.TITLE = 'Apply to text' if ocrfix else 'Run pipeline'
        self.WHAT = 'OCR correction' if ocrfix else 'pipeline'
        self.AREA = 'ocrfix' if ocrfix else 'reading'
        self.question, self._asked, self.dont_ask = None, None, dont_ask
        super().__init__(master, app, project, on_done=on_done, unsaved=unsaved)

    def shown(self):
        super().shown()
        if self.mode != 'pipeline' or self.running():
            return
        if self.finished:                          # it ended while another screen was shown: nothing can be started yet
            self.refresh_input()
            return
        if self.focus_get() is not self.redo_entry and self.what.get() != 'redo':
            self.redo.set(self.app.selected_scan() or self._redo0)
        self.refresh_input()
        if self.outdated and self.outdated != self._asked and self.app.remembered('ask_outdated', True):       # once for the same scans
            self._asked = dict(self.outdated)
            self.question = OutdatedDialog(self, self.outdated, self.choose_changed, self.dont_ask)

    def _idle_figures(self):
        if self.mode == 'ocrfix':
            p = self.project
            return [Fact('mode', 'Correction', p.params['ocrfix']), *self.app.word_figures()]
        n, done = len(self.stems), self.done
        facts = [Fact('files', 'Scans', n), Fact('done', 'Read', '%d of %d' % (done, n), None, done / max(n, 1))]
        if self.changed:
            facts.append(Fact('redo', 'To redo', len(self.changed), 'warn'))
        out = sum(1 for v in self.project.scans.values() if v.get('leave_out'))
        return facts + ([Fact('out', 'Left out', out)] if out else []) + [
            Fact('type', 'Type', (self.project.typeface() or 'not known yet').capitalize())]

    def _ended(self, well):
        if well and self.mode == 'pipeline' and self.what.get() == 'scratch':
            self.what.set('resume')                # the next Start must not delete what was just made

    def _build_settings(self, f):
        self.what = tk.StringVar(value='resume' if self.project.status()['processed'] else 'scratch')
        self.redo = tk.StringVar(value=self._redo0)
        if self.mode == 'ocrfix':
            self._remark(f, 'Takes your saved edits and decisions into the text: only the OCR correction runs, the scans are not read '
                            'again. It takes seconds. The translation reads the result, document.corrected.json.', pady=(0, 0))
            self._settings_row(f)
            return
        self._build_what(f)
        self._settings_row(f)
        self._heading(f, 'Scans')
        self.input_lbl = wrapped(ttk.Label(f, text='', justify='left'))
        self.input_lbl.pack(fill='x')
        self.refresh_input()
        t = self.project.translation
        self._remark(f, 'Start: the pipeline, which ends with the OCR correction. Start all stages: then also the translation of '
                        'new and changed texts (%s), with the settings in Settings \u203a Translation. Words still marked uncertain are '
                        'translated as they are; correct them later and only their texts are translated again.'
                     % ' '.join(x for x in (t['provider'], str(t.get('model') or '').strip()) if x), pady=(12, 0))

    def _build_start(self, bar):
        if self.mode == 'pipeline':
            self.all_btn = ttk.Button(bar, text='Start all stages', command=self.start_all)
            self.all_btn.pack(side='left', padx=(6, 0))
            self.controls.append(self.all_btn)

    def _build_what(self, f):
        """What to process: the new scans (--resume), only those that changed or the ones in the field, or everything from scratch.
        The scans are called pages or spreads, as the project says (``_name_choices``)."""
        self._heading(f, 'What to process')
        self.choice = {}
        for val in ('resume', 'changed', 'redo', 'scratch'):
            b = self.choice[val] = ttk.Radiobutton(f, value=val, variable=self.what, command=self._warn)
            b.pack(anchor='w', pady=(4, 0))
            self.controls.append(b)
            if val == 'resume':
                self.new_lbl = CopyText(f)
                self.new_lbl.pack(fill='x', padx=(24, 8))
                self.new_note = self._remark(f, '', pady=0, padx=(24, 0))
            if val == 'scratch':
                self._remark(f, 'Deletes the previous result first.', pady=0, padx=(24, 0))
            if val == 'changed':
                self.changed_btn = b
                self.changed_lbl = CopyText(f)
                self.changed_lbl.pack(fill='x', padx=(24, 8))
            if val == 'redo':
                r = ttk.Frame(f)
                r.pack(fill='x', padx=(24, 0), pady=2)
                self.redo_entry = ttk.Entry(r, textvariable=self.redo, width=28)
                self.redo_entry.pack(side='left')
                self.choose_btn = ttk.Button(r, text='Choose\u2026', command=self.choose_spreads)
                self.choose_btn.pack(side='left', padx=(6, 0))
                self._remark(f, 'Scan names or numbers, also ranges: 0010, 0012-0014', pady=0, padx=(24, 0))
        self.controls += [self.redo_entry, self.choose_btn]
        self._find_changed()
        self._name_choices()
        self.redo.trace_add('write', lambda *a: self._on_redo_typed())

    def _name_choices(self):
        """The choices in the words of the project, whose layout can change while the screen is there."""
        many = self.project.scan_word(2)
        for val, text in (('resume', 'Process new %s'), ('changed', 'Redo changed %s'), ('redo', 'Redo chosen %s:')):
            self.choice[val].configure(text=text % many)
        self.choice['scratch'].configure(text='Everything from scratch')
        self.new_note.configure(text='Finished %s are kept and not read again. Everything from joining the pages on is done again for the '
                                     'whole book.' % many)

    def _find_changed(self):
        """The finished scans a new run would read differently: ``outdated`` ({scan: why},
        ``spreads.outdated_why``), ``resettled`` (their own
        settings changed since; every run that keeps finished scans redoes these).  Both together, in scan order: ``changed``.
        ``new``: those every run reads, because they are not finished."""
        p = self.project
        self.stems = stems = [t.stem for t in tiffs_in(p.input_dir)]
        self.done = len(p.scans_finished())
        self.new = p.scans_to_read()
        n, one = len(self.new), p.scan_word()
        self.new_lbl.configure(text='%d %s to process: %s' % (n, p.scan_word(n), spreads.compact(self.new, stems)) if n else
                               'none: every %s is finished' % one if stems else 'none: there are no scans',
                               foreground=STATUS_COLORS['warn'] if n else MUTED)
        self.outdated = {s: why for s, why in spreads.outdated_why(p.book_dir(), stems).items() if not (p.scans.get(s) or {}).get('leave_out')}
        self.resettled = p.scans_to_redo()
        self.changed = [s for s in stems if s in self.outdated or s in self.resettled]
        self.changed_btn.configure(state=self._control_state(self.changed_btn))
        self.changed_lbl.configure(text=spreads.compact(self.changed, stems) or 'none: no finished %s needs it' % one,
                                   foreground=STATUS_COLORS['warn'] if self.changed else MUTED)
        if not self.changed and self.what.get() == 'changed':           # they were just redone
            self.what.set('resume')

    def _control_state(self, w):
        if w is getattr(self, 'changed_btn', None) and not self.changed:
            return 'disabled'
        return super()._control_state(w)

    def choose_changed(self):
        self.what.set('changed')
        self._warn()

    def _on_redo_typed(self):
        if self.redo.get().strip() and self.what.get() != 'redo' and self.focus_get() is self.redo_entry:
            self.what.set('redo')                  # typing in the field means this choice
        self._warn()

    def choose_spreads(self):
        """Checklist of the input folder's scans with their state -> the redo field."""
        stems = [t.stem for t in tiffs_in(self.project.input_dir)]
        if not stems:
            messagebox.showinfo('Choose %s' % self.project.scan_word(2), 'No TIFF files in %s.' % self.project.input_dir, parent=self)
            return
        try:
            pre = set(spreads.select(self.redo.get(), stems))
        except spreads.SpreadError:
            pre = set()
        d = SpreadChooser(self, stems, [spreads.spread_state(self.project.book_dir(), s) for s in stems], pre, self.project.scan_word(2))
        self.wait_window(d)
        if d.result is not None:
            self.redo.set(spreads.compact(d.result, stems))
            self.what.set('redo' if d.result else self.what.get())
            self._warn()

    def redo_spec(self):
        """(stems, error) of the redo choice; ([], None) when another choice is selected."""
        if self.mode == 'pipeline' and self.what.get() == 'changed':
            return list(self.changed), None
        if self.mode != 'pipeline' or self.what.get() != 'redo':
            return [], None
        if not self.redo.get().strip():
            return [], 'Enter the %s to redo, or choose another option.' % self.project.scan_word(2)
        try:
            return spreads.select(self.redo.get(), [t.stem for t in tiffs_in(self.project.input_dir)]), None
        except spreads.SpreadError as e:
            return [], str(e)

    def refresh_input(self):
        t = tiffs_in(self.project.input_dir)
        self.input_lbl.configure(text='%s\n%d TIFF file%s' % (self.project.input_dir, len(t), '' if len(t) == 1 else 's'),
                                 foreground=STATUS_COLORS['warn'] if not t else '')
        if hasattr(self, 'warn'):
            self._warn()

    def input_changed(self):
        if self.project.status()['processed']:
            self.what.set('scratch')              # a result of the old folder must not be resumed
        self.refresh_input()

    def _warn(self):
        if self.mode == 'pipeline' and not (self.run is not None and self.run.running):
            self._find_changed()
            self._name_choices()
        self._warn_run()
        if self.mode != 'pipeline':
            return
        stems = [t.stem for t in tiffs_in(self.project.input_dir)]
        out = [s for s, v in self.project.scans.items() if v.get('leave_out')]
        new = self.resettled if self.what.get() in ('resume', 'redo') else []
        more = []
        if self.what.get() in ('changed', 'redo'):
            chosen = self.redo_spec()[0]
            later = spreads.not_in_book(self.project.book_dir(), self.new, chosen) if len(stems) > 1 else []
            too = [s for s in self.new if s not in chosen and s not in later]
            if later:
                more.append('New, and left for later: %s. "Process new %s" reads %s.' % (
                    spreads.compact(later, stems), self.project.scan_word(2), 'it' if len(later) == 1 else 'them'))
            if too:
                more.append('Processed too, because a stopped run did not finish %s: %s.' % ('it' if len(too) == 1 else 'them', spreads.compact(too, stems)))
        if new:
            more.append('Redone too, because %s settings changed: %s.' % ('its' if len(new) == 1 else 'their', spreads.compact(new, stems)))
        if self.what.get() == 'changed' and self.resettled and self.outdated:
            more.append('Settings changed: %s.' % spreads.compact(self.resettled, stems))
        if self.outdated and self.what.get() != 'scratch':
            for why, text in (('version', 'Read by an older version of Versio'), ('data', 'Read before the better Fraktur data were installed'),
                              ('caption', 'A picture has no caption, and this version looks for it again'),
                              ('shade', 'A dark corner of the sheet was taken for a picture, and text beside it cut off'),
                              ('line', 'The last line of a paragraph was taken for a footnote'),
                              ('text', 'Titles or other short texts may have been missed'),
                              ('blank', 'Letters were read where there is only blank paper'),
                              ('list', 'A table of contents was read as running text')):
                mine = [s for s in self.outdated if self.outdated[s] == why]
                if mine:
                    more.append('%s: %s.' % (text, spreads.compact(mine, stems)))
            if self.what.get() != 'changed':
                more[-1] += ' "Redo changed %s" reads them again; otherwise their older text stays.' % self.project.scan_word(2)
        if out:
            more.append('Left out of the book: %s.' % ', '.join(sorted(out)))
        self.warn.configure(text='\n'.join(x for x in [self.warn.cget('text')] + more if x))

    def _warn_run(self):
        b = self.project.book_dir()
        stems, err = self.redo_spec()
        if self.mode == 'pipeline' and err:
            self.warn.configure(text=err)
        elif stems:
            self.warn.configure(text='Redo %d %s (%s): their stages are deleted and run again, the other %s are '
                                     'kept. Where the text of a paragraph comes out different it is translated again; your '
                                     'corrections are carried over to it word by word, and those that find no place are '
                                     'listed in Project › Corrections set aside. Block-tab text edits of such a block no '
                                     'longer apply. Your work in %s stays.'
                                     % (len(stems), self.project.scan_word(len(stems)),
                                        spreads.compact(stems, [t.stem for t in tiffs_in(self.project.input_dir)]), self.project.scan_word(2),
                                        self.project.review_dir))
        elif self.mode == 'pipeline' and b.exists() and self.what.get() == 'scratch':
            self.warn.configure(text='Without --resume the pipeline first DELETES %s, including its ocr_review.json. '
                                     'Your own work in %s is not touched.' % (b, self.project.review_dir))
        else:
            self.warn.configure(text='')

    def _check_scan_settings(self):
        """The pipeline reads the stored scan settings: ask when their screen has changes that are not saved."""
        w = self.app.screens.get('scans') if self.mode == 'pipeline' else None
        if w is None or not w.unsaved():
            return True
        a = messagebox.askyesnocancel(
            'Unsaved scan settings', 'The scan settings have changes that are not saved, so this run would not use them.\n\n'
                                     'Save them and run?\n\nNo runs without them, Cancel does not start.', icon='warning', parent=self)
        return a is not None and (not a or w.save())

    def _ready_to_translate(self):
        """Everything the translation could ask or complain about, before the first stage: nobody is there to answer later.
        -> False to stay."""
        p = self.project
        try:
            check_translation(dict(p.translation), p.root)
        except ProjectError as e:
            messagebox.showerror('Translation settings', '%s\n\nChange them in Settings › Translation.' % e, parent=self)
            return False
        if p.translation['provider'] == 'claude-code':
            import translate
            if not translate.find_claude():
                messagebox.showerror('Translation', 'Claude Code was not found on this computer: install it, or choose another engine '
                                                    'in Settings › Translation.', parent=self)
                return False
        stems, err = self.redo_spec()
        if err:
            messagebox.showerror('%s to redo' % self.project.scan_word(2).capitalize(), err, parent=self)
            return False
        off = p.params['ocrfix'] == 'off'
        raw = off or p.translation.get('source') == 'raw'
        if not raw and not p.translation_notes(raw=off):
            return True
        return self._confirm_all(*self._all_stages_table(stems, off, raw))

    def _all_stages_table(self, redo, off, raw):
        """-> (sections, notes) of the question before all stages: what is done again, and how much of it."""
        p = self.project
        scans = [t.stem for t in tiffs_in(p.input_dir)]
        rows, again = scan_rows(p, scans, self.what.get(), set(redo) | set(p.scans_to_redo()))
        o = p.translation_outlook(off)
        sections = [('Scans: %d' % len(scans), rows)]
        if raw:
            sections.append(('OCR correction', [('Switched off' if off else 'Not used', None,
                                                 'the raw OCR text is translated, without the corrections and your edits', 'warn')]))
        if o:
            sections.append(('Texts: %d' % o['total'], text_rows(o, texts_on(p.files()['document'], again) if again else 0)))
        return sections, resumed_note(o)

    def _confirm_all(self, sections, notes):
        return self._ask_with_table('Start all stages?', 'Start', sections, notes)

    def start_all(self):
        """The pipeline as chosen here, then the translation of what is new or changed."""
        if self._other_runs() or not self._check_settings('params', 'translation', 'prompt') \
                or not self._ready_to_translate():
            return
        prepared = self._prepare(settings_asked=True)
        if not prepared:
            return
        p = self.project

        def correct():
            """Corrections saved while the pipeline was running are not in its text yet.  The pipeline also ends well when it
            had to skip the correction (no dictionaries): the text of an earlier run must not be translated then."""
            if raw():
                return None
            f = p.files()
            if not f['corrected'].exists() or f['corrected'].stat().st_mtime < f['document'].stat().st_mtime:
                raise ProjectError('the pipeline did not make a new document.corrected.json (the reason is above, at "OCR '
                                   'correction"), so nothing was translated. Project > Check environment shows what is missing.')
            return (p.ocrfix_command(), p.ocrfix_command_line()) if p.translation_warnings() else None

        def raw():
            return p.params['ocrfix'] == 'off' or p.translation.get('source') == 'raw'

        def translate():
            cmd = p.translate_command()
            if raw() and '--raw' not in cmd:           # correction off: not the corrected copy of an earlier run
                cmd = cmd + ['--raw']
            return cmd, ' '.join(shlex.quote(str(c)) for c in cmd)
        self._start([('1/2 Pipeline and OCR correction', lambda: prepared), ('OCR correction', correct),
                     ('2/2 Translation', translate)])

    def _prepare(self, settings_asked=False):
        if not settings_asked and not self._check_settings('params'):
            return None
        try:
            check_params(dict(self.project.params))
        except ProjectError as e:
            messagebox.showerror('Parameters', str(e), parent=self)
            return None
        if not self._check_unsaved() or not self._check_scan_settings():
            return None
        stems, err = self.redo_spec()
        if err:
            messagebox.showerror('%s to redo' % self.project.scan_word(2).capitalize(), err, parent=self)
            return None
        b = self.project.book_dir()
        if self.mode == 'pipeline' and b.exists() and self.what.get() == 'scratch':
            if not messagebox.askyesno('Delete the previous result?',
                                       'A run without --resume deletes\n%s\nincluding its ocr_review.json.\n\nContinue?' % b,
                                       icon='warning', parent=self):
                return None
        if self.mode == 'ocrfix':
            try:
                return self.project.ocrfix_command(), self.project.ocrfix_command_line()
            except ProjectError as e:
                messagebox.showerror('OCR correction', str(e), parent=self)
                return None
        resume = self.what.get() != 'scratch'
        redo = spreads.compact(stems, [t.stem for t in tiffs_in(self.project.input_dir)]).replace(' ', '') if stems else ''
        return self.project.command(resume, redo), self.project.command_line(resume, redo)


class OutdatedDialog(tk.Toplevel):
    """Opens with the pipeline screen when finished scans would be read better now (``outdated``: {scan: why}): redo them, or cancel and go back to
    the run screen as it is.  ``redo()`` only selects the scans; the user still presses Start.  ``dont_ask()``: remember not to
    open this again, in any project (the screen still offers and lists the scans)."""

    def __init__(self, master, outdated, redo, dont_ask=None):
        super().__init__(master)
        self.title('Scans that can be read better now')
        self.transient(master)
        self.resizable(False, False)
        self.redo = redo
        n = len(outdated)
        one, many = n == 1, master.project.scan_word(2)
        f = ttk.Frame(self, padding=16)
        f.pack(fill='both', expand=True)
        whys = set(outdated.values())
        how = ' or '.join(text for why, text in (
            ('version', 'by an older version of Versio'), ('data', 'before the better Fraktur data were installed'),
            ('caption', 'before the program looked again for the captions it missed'),
            ('shade', 'with a dark corner of the sheet taken for a picture'),
            ('line', 'with the last line of a paragraph taken for a footnote'),
            ('text', 'before the program looked for titles and short texts it missed'),
            ('blank', 'with letters found on blank paper'),
            ('list', 'with a table of contents taken for running text')) if why in whys)
        ttk.Label(f, text='%d finished scan%s read %s.' % (n, ' was' if one else 's were', how),
                  foreground=STATUS_COLORS['warn'], wraplength=460, justify='left').pack(anchor='w')
        self.text = ttk.Label(f, wraplength=460, justify='left', text=(
            'This can affect all further work: words or lines may be missing or in the wrong place, and the correction, the '
            'translation and the rendered pages are made from that text. "Process new %s" keeps it.\n\n'
            'Redo %s with the present version? Your corrections are carried over; the paragraphs that come out different '
            'are translated again. Nothing runs until you press Start.\n\n"Redo changed %s" does the same '
            'at any time.' % (many, 'it' if one else 'them', many)))
        self.text.pack(anchor='w', pady=(8, 14))
        bar = ttk.Frame(f)
        bar.pack(fill='x')
        self.cancel_btn = ttk.Button(bar, text='Cancel', command=self.destroy)
        self.cancel_btn.pack(side='right')
        self.redo_btn = ttk.Button(bar, text='Redo %s' % ('it' if one else 'them'), command=self.ok)
        self.redo_btn.pack(side='right', padx=6)
        self.never_btn = ttk.Button(bar, text="Don't ask again", command=self.never)
        if dont_ask:
            self.never_btn.pack(side='left')
        self.dont_ask = dont_ask
        self.bind('<Return>', lambda e: self.focus_get().invoke() if self.focus_get() in (self.cancel_btn, self.never_btn) else self.ok())
        self.bind('<Escape>', lambda e: self.destroy())
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.geometry('+%d+%d' % (master.winfo_rootx() + 180, master.winfo_rooty() + 120))
        self.redo_btn.focus_set()
        self.bind('<Map>', self._modal)

    def _modal(self, _event=None):
        """The screen waits for the answer (a grab is only possible once the window is on the screen)."""
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def ok(self):
        self.destroy()
        self.redo()

    def never(self):
        self.destroy()
        self.dont_ask()


class SpreadChooser(tk.Toplevel):
    """The scans of the input folder with their state (done / incomplete / new); several can be selected.
    ``result``: the chosen stems after OK, None after Cancel."""

    def __init__(self, master, stems, states, preselected=(), many='spreads'):
        super().__init__(master)
        self.title('%s to redo' % many.capitalize())
        self.transient(master)
        self.geometry('420x480')
        self.result = None
        f = ttk.Frame(self, padding=10)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='Select the %s to redo (Ctrl / Shift + click for several).' % many, wraplength=390).pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=6)
        self.tree = ttk.Treeview(box, columns=('state',), selectmode='extended', height=16)
        self.tree.heading('#0', text='Scan')
        self.tree.heading('state', text='State')
        self.tree.column('#0', width=220)
        self.tree.column('state', width=120)
        ys = ttk.Scrollbar(box, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side='left', fill='both', expand=True)
        ys.pack(side='left', fill='y')
        for s, st in zip(stems, states):
            self.tree.insert('', 'end', iid=s, text=s, values=(st,))
        sel = [s for s in stems if s in preselected]
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        bar = ttk.Frame(f)
        bar.pack(fill='x')
        ttk.Button(bar, text='All', command=lambda: self.tree.selection_set(stems)).pack(side='left')
        ttk.Button(bar, text='None', command=lambda: self.tree.selection_set(())).pack(side='left', padx=6)
        ttk.Button(bar, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(bar, style='Accent.TButton', text='OK', command=self.ok).pack(side='right', padx=6)
        self.bind('<Escape>', lambda e: self.destroy())

    def ok(self):
        self.result = list(self.tree.selection())
        self.destroy()


class TranslateScreen(ProcessScreen):
    """translate.py with the project's translation settings.  What is chosen here is for one run and not saved; ``pages``
    (e.g. the selected page) preselects a partial run."""

    NAME = KIND = 'translate'
    TITLE = 'Translate'
    WHAT = 'translation'
    AREA = 'translation'
    mode = 'translate'

    def __init__(self, master, app, project, on_done=None, unsaved=None, pages='', harvest=False):
        self._pages0 = pages
        self._harvest0 = harvest
        super().__init__(master, app, project, on_done=on_done, unsaved=unsaved)

    def _idle_figures(self):
        t = self.project.translation
        return [*self.app.translation_figures(), Fact('engine', 'Engine', t['provider']), Fact('model', 'Model', str(t['model']).strip() or 'by default')]

    def _build_settings(self, f):
        self.v = {'pages': tk.StringVar(value=self._pages0 or ''), 'dry_run': tk.BooleanVar(value=False),
                  'force': tk.BooleanVar(value=False), 'harvest': tk.BooleanVar(value=bool(self._harvest0))}
        self._heading(f, 'This run')
        r = ttk.Frame(f)
        r.pack(fill='x')
        ttk.Label(r, text='Pages').pack(side='left', padx=(0, 8))
        pe = ttk.Entry(r, textvariable=self.v['pages'], width=16)
        pe.pack(side='left')
        self._remark(f, 'E.g. 3 or 1,4-6. Blank: the whole book. The other pages keep their translation.', pady=(2, 4))
        boxes = []
        for key, text, note in (
                ('force', 'Translate again', 'Asks the model again, also where an answer is stored.'),
                ('dry_run', 'Dry run', 'Only writes the prompts; the model is not asked.'),
                ('harvest', 'Collect glossary candidates', 'Instead of translating: names and terms of the translation that the glossary '
                                                           'does not have. Review them in Glossary.')):
            b = ttk.Checkbutton(f, text=text, variable=self.v[key])
            b.pack(anchor='w', pady=(6, 0))
            self._remark(f, note, pady=0, padx=(24, 0))
            boxes.append(b)
        self.controls += [pe, *boxes]
        self._settings_row(f)
        self._remark(f, 'Answers are stored beside the result, so a repeated or interrupted run only translates what changed.', pady=(12, 0))

        self.table = WorkTable(f, wrap=190, note_wrap=370, gaps=(10, 12))         # what the run will do, when that may surprise
        self.table.pack(fill='x', pady=(18, 0), padx=(0, 8))
        for key in ('pages', 'force', 'harvest'):
            self.v[key].trace_add('write', lambda *a: self._warn())

    def _warn(self):
        self.table.set(*self._work())

    def _work(self):
        """-> (sections, notes) of the table: what may surprise about the run as it is chosen here; ([], []) when nothing does."""
        p = self.project
        sections, notes = [('German text', source_rows(p.translation_source_state()))], []
        if not self.v['pages'].get().strip() and not self.v['harvest'].get():            # a few pages: a trial, nothing to ask
            force = self.v['force'].get()
            if force or p.translation_notes():
                o = p.translation_outlook()
                sections.append(('Texts: %d' % o['total'] if o else 'Texts', text_rows(o, force=force) or [
                    ('Translate again', None, 'the whole book: stored answers are not used but replaced', 'work')]))
                notes = [] if force else resumed_note(o)
        return [s for s in sections if s[1]], notes

    def _prepare(self):
        if not self._check_settings('translation', 'prompt'):
            return None
        try:
            check_translation(dict(self.project.translation), self.project.root)
        except ProjectError as e:
            messagebox.showerror('Translation settings', str(e), parent=self)
            return None
        pages = self.v['pages'].get().strip()
        if pages:
            import translate
            try:
                translate.parse_pages(pages)
            except ValueError as e:
                messagebox.showerror('Pages', str(e), parent=self)
                return None
        force = self.v['force'].get()
        if not self._check_unsaved():
            return None
        sections, notes = self._work()
        if sections and not self.v['dry_run'].get() and not self._ask_with_table('Translate?', 'Translate', sections, notes):
            return None
        try:
            if self.v['harvest'].get():
                cmd = self.project.harvest_command()
                if pages:
                    cmd += ['--pages', pages.replace(' ', '')]
                return cmd, ' '.join(shlex.quote(str(c)) for c in cmd)
            dry = self.v['dry_run'].get()
            return (self.project.translate_command(pages, dry, force),
                    self.project.translate_command_line(pages, dry, force))
        except ProjectError as e:
            messagebox.showerror('Translation', str(e), parent=self)
            return None


class RenderRunWindow(ProcessScreen):
    """render.py for the book (or some pages) at the final resolution -> ``<project>/render/``; optionally a PDF.  In a window of its
    own, with a foot, until the render window is a screen of the main window, too."""

    NAME = KIND = 'render'
    TITLE = 'Render book'
    WHAT = 'render'
    AREA = 'page'
    mode = 'render'

    def __init__(self, master, project, on_done=None, pages='', own=True):
        self._pages0, self._own = pages, own               # own: the project that is open, with its settings screen
        self.window = top = tk.Toplevel(master)
        top.title('Render book: %s' % project.name)
        top.geometry('960x600')
        top.minsize(760, 420)
        top.protocol('WM_DELETE_WINDOW', self.close)
        self.foot = Foot(top)
        self.foot.pack(side='bottom', fill='x')
        super().__init__(top, master.app, project, on_done=on_done)
        self.pack(fill='both', expand=True)
        self.message = ('Ready', None)
        self._tell()

    def _tell(self):
        on = self.running()
        self.foot.figures(self.figures())
        self.foot.say(*((self.now(), None) if on else self.message))
        self.foot.progress(on, self.progress.share if on else None, self.time_left() if on else '')
        self.app.refresh_foot()

    def say(self, text, level=None):
        self.message = text, level
        self.foot.note_down(text, level)
        self._tell()

    def deiconify(self):
        self.window.deiconify()

    def lift(self):
        self.window.lift()

    def withdraw(self):
        self.window.withdraw()

    def close(self):
        if self.running() and not messagebox.askyesno('Render is running', 'Stop the render and close this window?', parent=self):
            return
        self.destroy()

    def destroy(self):
        super().destroy()
        self.window.destroy()

    def _idle_figures(self):
        r = self.project.render_settings
        return [Fact('dpi', 'DPI', r.get('output_dpi') or 300), Fact('position', 'Pages', r.get('page_position') or 'original'),
                Fact('background', 'Background', r['background'])]

    def _build_settings(self, f):
        r = self.project.render_settings
        if self._own:
            self._settings_row(f)
        self.v = {'pages': tk.StringVar(value=''), 'pdf': tk.BooleanVar(value=True),
                  'resolution': tk.StringVar(value=r.get('resolution', 'auto'))}
        self._heading(f, 'This run')
        g = ttk.Frame(f)
        g.pack(fill='x')
        ttk.Label(g, text='Pages').grid(row=0, column=0, sticky='w', padx=(0, 8))
        pe = ttk.Entry(g, textvariable=self.v['pages'], width=14)
        pe.grid(row=0, column=1, sticky='w')
        ttk.Label(g, text='Resolution').grid(row=1, column=0, sticky='w', padx=(0, 8), pady=(6, 0))
        rc = ttk.Combobox(g, textvariable=self.v['resolution'], values=('auto', 'work'), state='readonly', width=8)
        rc.grid(row=1, column=1, sticky='w', pady=(6, 0))
        self._remark(f, 'Pages as in the page list, e.g. %s or 3-6; blank: the whole book. The layout always covers the book. Resolution auto: '
                        'that of the scans; work: analysis scale, quick.' % (self._pages0 or '3'))
        pc = ttk.Checkbutton(f, text='Also write book.pdf', variable=self.v['pdf'])
        pc.pack(anchor='w', pady=(8, 0))
        self._remark(f, 'The drawn pages, at the physical size of the book.', pady=0, padx=(24, 0))
        self.controls += [pe, rc, pc]
        self._remark(f, 'Result: %s (page_NNN_X.png, comparisons with the scan, layout.json, report.json). The adjustments of the render '
                        'window are used.' % self.project.render_dir, pady=(12, 0))

    def _prepare(self):
        if self._own and not self._check_settings('render'):
            return None
        pages = self.v['pages'].get().strip()
        if pages and not all(p.strip().replace('-', '', 1).isdigit() for p in pages.split(',') if p.strip()):
            messagebox.showerror('Pages', 'Pages are numbers or ranges such as 3, 5-7 (as in the page list).', parent=self)
            return None
        try:
            check_render(dict(self.project.render_settings), self.project.root)
            args = (pages, self.v['resolution'].get(), self.v['pdf'].get())
            return self.project.render_command(*args), self.project.render_command_line(*args)
        except ProjectError as e:
            messagebox.showerror('Render', str(e), parent=self)
            return None
