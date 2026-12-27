"""Run windows: start a pipeline program as a subprocess and show its output live.

``RunWindow`` sets the pipeline parameters and runs ``booktrans.py``; its mode ``ocrfix`` runs only stage 5
(``ocrfix.py run``, ``project.ocrfix_command``): the saved edits and decisions of the GUI go into
``document.corrected.json`` in seconds, without redoing stage 4.

``TranslateWindow`` sets the translation settings of the project (engine, model, glossary ...; saved in
``project.json``) and runs ``translate.py`` -> ``translation/translations.json``, for the whole book or some pages.

``RenderRunWindow`` runs ``render.py`` with the project's render settings and adjustments -> ``render/`` (page images,
comparisons, layout and report; optionally ``book.pdf``), for the whole book or some pages.

*Start all stages* in the pipeline window runs the pipeline (with its OCR correction) and then the translation, one after the
other (``RunWindow.start_all``).

All share ``ProcessWindow``: Start / Stop, live log, elapsed time, ``on_done`` when the run ends."""
import time
import shlex
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from gui_widgets import CopyText, MUTED, STATUS_COLORS, TEXT_BG, TEXT_FG, SEL_BG, SEL_FG, mono_font, show_busy
from project import (LAYOUTS, OCR_LANGS, OCRFIX_MODES, PROVIDERS, TR_SOURCES, PipelineRun, ProjectError, check_params,
                     check_translation, tiffs_in)
import spreads


class ProcessWindow(tk.Toplevel):
    """Base: a settings area (``_build_settings``), Start / Stop / Close, a log.  ``_prepare()`` validates, saves the
    settings and returns ``(argument list, command line)`` or None to cancel.  ``unsaved()`` returns the pages whose
    correction window has unsaved changes: they are not in ``review/`` yet, so a run would not see them."""

    WHAT = 'run'                # "Stop the <WHAT> and close this window?"

    def __init__(self, master, project, title, on_done=None, unsaved=None):
        super().__init__(master)
        self.project = project
        self.on_done = on_done
        self.unsaved = unsaved or (lambda: [])
        self.run = None
        self.started = 0.0
        self.stages, self.stage = [], 0            # several programs in a row (_start): [(name, function -> (cmd, line) or None)]
        self.title(title)
        self.geometry('900x720')
        self.controls = []

        f = ttk.Frame(self, padding=10)
        f.pack(fill='both', expand=True)
        self._build_settings(f)
        self.warn = CopyText(f, foreground=STATUS_COLORS['warn'])
        self.warn.pack(fill='x', pady=(2, 6))

        bar = ttk.Frame(f)
        bar.pack(fill='x')
        self.start_btn = ttk.Button(bar, text='Start', command=self.start)
        self.start_btn.pack(side='left')
        self._build_start(bar)
        self.stop_btn = ttk.Button(bar, text='Stop', command=self.stop, state='disabled')
        self.stop_btn.pack(side='left', padx=6)
        self.state = ttk.Label(bar, text='not started')
        self.state.pack(side='left', padx=10)
        ttk.Button(bar, text='Close', command=self.close).pack(side='right')

        self.last = ttk.Label(f, text='', foreground=MUTED)
        self.last.pack(anchor='w', pady=(6, 2))
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True)
        self.log = tk.Text(box, wrap='none', font=mono_font(-1), bg=TEXT_BG, fg=TEXT_FG, insertbackground=TEXT_FG,
                           selectbackground=SEL_BG, selectforeground=SEL_FG, relief='flat', state='disabled', padx=6, pady=4)
        ys = ttk.Scrollbar(box, orient='vertical', command=self.log.yview)
        xs = ttk.Scrollbar(box, orient='horizontal', command=self.log.xview)
        self.log.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.log.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self._warn()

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

    # ---- common
    def _set_running(self, on):
        for w in self.controls:
            w.configure(state='disabled' if on else self._control_state(w))
        self.start_btn.configure(state='disabled' if on else 'normal')
        self.stop_btn.configure(state='normal' if on else 'disabled')

    def _append(self, lines):
        if not lines:
            return
        at_end = self.log.yview()[1] >= 0.999
        self.log.configure(state='normal')
        self.log.insert('end', '\n'.join(lines) + '\n')
        self.log.configure(state='disabled')
        if at_end:
            self.log.see('end')
        self.last.configure(text=lines[-1].strip()[:140])

    def _check_unsaved(self):
        dirty = self.unsaved()
        return not dirty or messagebox.askyesno(
            'Unsaved changes', 'Page %s has unsaved changes in its correction window. They are not saved yet, so '
                               'this run will not include them.\n\nRun anyway?' % ', '.join(str(n) for n in dirty),
            icon='warning', parent=self)

    def start(self):
        if self.run is not None and self.run.running:
            return
        prepared = self._prepare()
        if not prepared:
            return
        self._start([('', lambda: prepared)])

    def _start(self, stages):
        """Run the programs of ``stages`` one after the other; each command is made when its turn comes (it can need the
        files of the one before).  A stage without a command (None) is skipped; one that fails ends the run."""
        self.stages, self.stage = list(stages), -1
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.started = time.time()
        try:
            started = self._next_stage()
        except (OSError, ProjectError) as e:
            messagebox.showerror('Cannot start', str(e), parent=self)
            return
        if started:
            self._set_running(True)
            self.after(150, self._poll)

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
            show_busy(self, lambda: run.running)
            return True
        return False

    def _poll(self):
        run = self.run
        if run is None:
            return
        self._append(run.drain())
        elapsed = int(time.time() - self.started)
        if run.running:
            name = self.stages[self.stage][0]
            self.state.configure(text='%s  %d:%02d' % ((name or 'running',) + divmod(elapsed, 60)), foreground=STATUS_COLORS['info'])
            self.after(200, self._poll)
            return
        self._append(run.drain())
        rc = run.returncode
        if rc == 0 and not run.stopped and self.stages:
            try:
                if self._next_stage():
                    self.after(150, self._poll)
                    return
            except (OSError, ProjectError) as e:
                self._append(['ERROR %s' % e])
                rc = None
        if run.stopped:
            text, col = 'stopped after %d:%02d' % divmod(elapsed, 60), STATUS_COLORS['warn']
        elif rc == 0:
            text, col = 'finished in %d:%02d' % divmod(elapsed, 60), STATUS_COLORS['ok']
        else:
            text, col = 'FAILED%s after %d:%02d, see the end of the log' % (
                ('' if rc is None else ' (exit %s)' % rc,) + divmod(elapsed, 60)), STATUS_COLORS['fail']
        if self.stages[self.stage][0]:                 # several: which of them ended it
            text = 'all stages ' + text if col == STATUS_COLORS['ok'] else '%s: %s' % (self.stages[self.stage][0], text)
        self.state.configure(text=text, foreground=col)
        self._set_running(False)
        self._warn()
        if self.on_done:
            self.on_done()

    def stop(self):
        if self.run is not None and self.run.running:
            self.stages = self.stages[:self.stage + 1]          # nothing follows, even if this one just ended by itself
            self.run.stop()
            self.state.configure(text='stopping…')

    def close(self):
        if self.run is not None and self.run.running:
            if not messagebox.askyesno('%s is running' % self.WHAT.capitalize(),
                                       'Stop the %s and close this window?' % self.WHAT, parent=self):
                return
            self.run.stop()
        self.destroy()


class RunWindow(ProcessWindow):
    """The pipeline (``mode='pipeline'``, booktrans.py) or stage 5 alone (``mode='ocrfix'``)."""

    def __init__(self, master, project, on_done=None, mode='pipeline', unsaved=None, redo='', ask=True, dont_ask=None):
        self.mode = mode
        self._redo0 = redo              # suggested spreads (the selected page's scan); the choice stays "keep finished"
        self.WHAT = 'OCR correction' if mode == 'ocrfix' else 'pipeline'
        super().__init__(master, project, ('Apply corrections to the text: %s' if mode == 'ocrfix' else 'Run pipeline: %s') % project.name,
                         on_done=on_done, unsaved=unsaved)
        self.question = OutdatedDialog(self, self.outdated, self.choose_changed, dont_ask) \
            if ask and mode == 'pipeline' and self.outdated else None

    def _build_settings(self, f):
        p = self.project.params
        self.v = {'lang': tk.StringVar(value=p['lang']), 'layout': tk.StringVar(value=p['layout']),
                  'scale': tk.StringVar(value=str(p['scale'])), 'ocr_scale': tk.StringVar(value=str(p['ocr_scale'])),
                  'ocrfix': tk.StringVar(value=p['ocrfix']), 'ocr_suggest': tk.BooleanVar(value=bool(p['ocr_suggest'])),
                  'edge_margin': tk.StringVar(value=str(p.get('edge_margin', 'auto')))}
        self.what = tk.StringVar(value='resume' if self.project.status()['processed'] else 'scratch')
        self.redo = tk.StringVar(value=self._redo0)
        if self.mode == 'pipeline':
            inp = ttk.Frame(f)
            inp.pack(fill='x', pady=(0, 8))
            ttk.Label(inp, text='Input folder').pack(side='left', padx=(0, 8))
            self.input_lbl = ttk.Label(inp, text='')
            self.input_lbl.pack(side='left')
            b = ttk.Button(inp, text='Change\u2026', command=self._change_input)
            b.pack(side='left', padx=(10, 0))
            self.controls.append(b)
            self.refresh_input()
        g = ttk.Frame(f)
        g.pack(fill='x')
        cells = [('OCR language', ttk.Combobox(g, textvariable=self.v['lang'], values=OCR_LANGS, width=9)),
                 ('Page layout', ttk.Combobox(g, textvariable=self.v['layout'], values=LAYOUTS, state='readonly', width=8)),
                 ('Scale', ttk.Entry(g, textvariable=self.v['scale'], width=7)),
                 ('OCR scale', ttk.Entry(g, textvariable=self.v['ocr_scale'], width=7)),
                 ('Edge margin', ttk.Combobox(g, textvariable=self.v['edge_margin'], values=('auto', '65', '100', '0'), width=6)),
                 ('OCR correction', ttk.Combobox(g, textvariable=self.v['ocrfix'], values=OCRFIX_MODES, state='readonly', width=10))]
        if self.mode == 'ocrfix':                     # only what stage 5 uses
            for _label, w in cells[:-1]:
                w.destroy()
            cells = cells[-1:]
        for i, (label, w) in enumerate(cells):
            ttk.Label(g, text=label).grid(row=0, column=i, sticky='w', padx=(0, 10))
            w.grid(row=1, column=i, sticky='w', padx=(0, 10), pady=(0, 4))
            self.controls.append(w)
        c = ttk.Checkbutton(g, text='suggest OCR fixes', variable=self.v['ocr_suggest'])
        c.grid(row=1, column=len(cells), sticky='w')
        self.controls.append(c)
        if self.mode == 'ocrfix':
            ttk.Label(f, text='Runs only the OCR correction (stage 5) on %s, with your saved edits and decisions '
                              '-> document.corrected.json (the file translate.py reads). Stages 1-4 are not touched.'
                              % (self.project.book_dir() / 'document.json'), foreground=MUTED, wraplength=860,
                      justify='left').pack(anchor='w', pady=(4, 0))
        else:
            face = self.project.typeface()
            ttk.Label(f, text='OCR language auto: Antiqua (deu) or Fraktur (deu_latf), found from a few scans.%s'
                              % (' Last run: %s.' % face.capitalize() if face else ''), foreground=MUTED).pack(anchor='w', pady=(4, 0))
            self._build_what(f)
            t = self.project.translation
            ttk.Label(f, text='Start: the pipeline, which ends with the OCR correction. Start all stages: then also the translation of '
                              'new and changed texts (%s), with the settings of the Translate window. Words still marked uncertain are '
                              'translated as they are; correct them later and only their texts are translated again.'
                              % ' '.join(x for x in (t['provider'], str(t.get('model') or '').strip()) if x),
                      foreground=MUTED, wraplength=860, justify='left').pack(anchor='w', pady=(6, 0))

    def _build_start(self, bar):
        if self.mode == 'pipeline':
            self.all_btn = ttk.Button(bar, text='Start all stages', command=self.start_all)
            self.all_btn.pack(side='left', padx=(6, 0))
            self.controls.append(self.all_btn)

    def _build_what(self, f):
        """What to process: everything from scratch, keep finished spreads (--resume), or keep them but redo
        those that changed or the ones in the field."""
        box = ttk.LabelFrame(f, text='What to process', padding=(8, 4))
        box.pack(fill='x', pady=(6, 0))
        rows = [('scratch', 'Everything from scratch', 'deletes the previous result first'),
                ('resume', 'Keep finished spreads', 'new scans are processed; stage 4 onwards is redone (--resume)'),
                ('changed', 'Redo changed pages:', None),
                ('redo', 'Keep finished spreads, but redo:', None)]
        for r, (val, text, note) in enumerate(rows):
            b = ttk.Radiobutton(box, text=text, value=val, variable=self.what, command=self._warn)
            b.grid(row=r, column=0, sticky='w')
            self.controls.append(b)
            if val == 'changed':
                self.changed_btn = b
            if note:
                ttk.Label(box, text=note, foreground=MUTED).grid(row=r, column=1, columnspan=2, sticky='w', padx=(8, 0))
        self.changed_lbl = CopyText(box)
        self.changed_lbl.grid(row=2, column=1, columnspan=2, sticky='ew', padx=(8, 0))
        box.columnconfigure(2, weight=1)
        self.redo_entry = ttk.Entry(box, textvariable=self.redo, width=34)
        self.redo_entry.grid(row=3, column=1, sticky='w', padx=(8, 0))
        self.choose_btn = ttk.Button(box, text='Choose\u2026', command=self.choose_spreads)
        self.choose_btn.grid(row=3, column=2, sticky='w', padx=(6, 0))
        ttk.Label(box, text='scan names or numbers, ranges allowed: 0010, 0012-0014', foreground=MUTED) \
            .grid(row=4, column=1, columnspan=2, sticky='w', padx=(8, 0))
        self.controls += [self.redo_entry, self.choose_btn]
        self._find_changed()
        self.redo.trace_add('write', lambda *a: self._on_redo_typed())

    def _find_changed(self):
        """The finished scans a new run would read differently: ``outdated`` ({scan: why},
        ``spreads.outdated_why``), ``resettled`` (their own
        settings changed since; every run that keeps finished spreads redoes these).  Both together, in scan order: ``changed``."""
        p = self.project
        stems = [t.stem for t in tiffs_in(p.input_dir)]
        self.outdated = {s: why for s, why in spreads.outdated_why(p.book_dir(), stems).items() if not (p.scans.get(s) or {}).get('leave_out')}
        self.resettled = p.scans_to_redo()
        self.changed = [s for s in stems if s in self.outdated or s in self.resettled]
        self.changed_btn.configure(state=self._control_state(self.changed_btn))
        self.changed_lbl.configure(text=spreads.compact(self.changed, stems) or 'none: no finished page needs it',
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
            messagebox.showinfo('Choose spreads', 'No TIFF files in %s.' % self.project.input_dir, parent=self)
            return
        try:
            pre = set(spreads.select(self.redo.get(), stems))
        except spreads.SpreadError:
            pre = set()
        d = SpreadChooser(self, stems, [spreads.spread_state(self.project.book_dir(), s) for s in stems], pre)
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
            return [], 'Enter the spreads to redo, or choose another option.'
        try:
            return spreads.select(self.redo.get(), [t.stem for t in tiffs_in(self.project.input_dir)]), None
        except spreads.SpreadError as e:
            return [], str(e)

    def refresh_input(self):
        t = tiffs_in(self.project.input_dir)
        self.input_lbl.configure(text='%s   (%d TIFF file%s)' % (self.project.input_dir, len(t), '' if len(t) == 1 else 's'),
                                 foreground=STATUS_COLORS['warn'] if not t else '')
        if hasattr(self, 'warn'):
            self._warn()

    def _change_input(self):
        from gui_dialogs import change_input_dir
        if change_input_dir(self, self.project):
            if self.project.status()['processed']:
                self.what.set('scratch')          # a result of the old folder must not be resumed
            self.refresh_input()
            if hasattr(self.master, '_header'):
                self.master._header()

    def _params(self):
        v = self.v
        return {'lang': v['lang'].get().strip(), 'layout': v['layout'].get(), 'scale': v['scale'].get().strip(),
                'ocr_scale': v['ocr_scale'].get().strip(), 'ocrfix': v['ocrfix'].get(), 'ocr_suggest': v['ocr_suggest'].get(),
                'edge_margin': v['edge_margin'].get().strip() or 'auto'}

    def _warn(self):
        if self.mode == 'pipeline' and not (self.run is not None and self.run.running):
            self._find_changed()
        self._warn_run()
        if self.mode != 'pipeline':
            return
        stems = [t.stem for t in tiffs_in(self.project.input_dir)]
        out = [s for s, v in self.project.scans.items() if v.get('leave_out')]
        new = self.resettled if self.what.get() in ('resume', 'redo') else []
        more = []
        if new:
            more.append('Redone too, because %s settings changed: %s.' % ('its' if len(new) == 1 else 'their', spreads.compact(new, stems)))
        if self.what.get() == 'changed' and self.resettled and self.outdated:
            more.append('Settings changed: %s.' % spreads.compact(self.resettled, stems))
        if self.outdated and self.what.get() != 'scratch':
            for why, text in (('version', 'Read by an older version of BookTrans'), ('data', 'Read before the better Fraktur data were installed')):
                mine = [s for s in self.outdated if self.outdated[s] == why]
                if mine:
                    more.append('%s: %s.' % (text, spreads.compact(mine, stems)))
            if self.what.get() != 'changed':
                more[-1] += ' "Redo changed pages" reads them again; otherwise their older text stays.'
        if out:
            more.append('Left out of the book: %s.' % ', '.join(sorted(out)))
        self.warn.configure(text='\n'.join(x for x in [self.warn.cget('text')] + more if x))

    def _warn_run(self):
        b = self.project.book_dir()
        stems, err = self.redo_spec()
        if self.mode == 'pipeline' and err:
            self.warn.configure(text=err)
        elif stems:
            self.warn.configure(text='Redo %d spread%s (%s): their stages are deleted and run again, the other spreads are '
                                     'kept. Where the text of a paragraph comes out different it is translated again; your '
                                     'corrections are carried over to it word by word, and those that find no place are '
                                     'listed in Project › Corrections set aside. Block-tab text edits of such a block no '
                                     'longer apply. Your work in %s stays.'
                                     % (len(stems), '' if len(stems) == 1 else 's',
                                        spreads.compact(stems, [t.stem for t in tiffs_in(self.project.input_dir)]),
                                        self.project.review_dir))
        elif self.mode == 'pipeline' and b.exists() and self.what.get() == 'scratch':
            self.warn.configure(text='Without --resume the pipeline first DELETES %s, including its ocr_review.json. '
                                     'Your own work in %s is not touched.' % (b, self.project.review_dir))
        else:
            self.warn.configure(text='')

    def _check_scan_settings(self):
        """The pipeline reads the stored scan settings: ask when their window has changes that are not saved."""
        w = getattr(self.master, 'scans_window', None) if self.mode == 'pipeline' else None
        if w is None or not w.winfo_exists() or not w.unsaved():
            return True
        a = messagebox.askyesnocancel(
            'Unsaved scan settings', 'The Scan settings window has changes that are not saved, so this run would not use them.\n\n'
                                     'Save them and run?\n\nNo runs without them, Cancel does not start.', icon='warning', parent=self)
        return a is not None and (not a or w.save())

    def _ready_to_translate(self):
        """Everything the translation could ask or complain about, before the first stage: nobody is there to answer later.
        ``self.v`` has the parameters of this run.  -> False to stay."""
        p = self.project
        try:
            check_translation(dict(p.translation), p.root)
        except ProjectError as e:
            messagebox.showerror('Translation settings', '%s\n\nChange them in the Translate window.' % e, parent=self)
            return False
        if p.translation['provider'] == 'claude-code':
            import translate
            if not translate.find_claude():
                messagebox.showerror('Translation', 'Claude Code was not found on this computer: install it, or choose another engine '
                                                    'in the Translate window.', parent=self)
                return False
        w = getattr(self.master, 'prompt_window', None)
        if w is not None and w.winfo_exists() and w.dirty and not w.close():      # asks to save: the run reads the saved text
            return False
        notes = []
        if p.translation.get('source') == 'raw':
            notes.append('The translation is set to the raw OCR text: it does not use the OCR correction and your edits.')
        elif self.v['ocrfix'].get() == 'off':
            notes.append('The OCR correction is switched off: the raw OCR text would be translated, without your edits.')
        notes += p.translation_notes(raw=self.v['ocrfix'].get() == 'off')
        return not notes or messagebox.askyesno('Start all stages?', '\n\n'.join(notes) + '\n\nStart?', icon='warning', parent=self)

    def start_all(self):
        """The pipeline as chosen in this window, then the translation of what is new or changed."""
        if self.run is not None and self.run.running or not self._ready_to_translate():
            return
        prepared = self._prepare()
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

    def _prepare(self):
        try:
            params = check_params(self._params())
        except ProjectError as e:
            messagebox.showerror('Parameters', str(e), parent=self)
            return None
        if not self._check_unsaved() or not self._check_scan_settings():
            return None
        stems, err = self.redo_spec()
        if err:
            messagebox.showerror('Spreads to redo', err, parent=self)
            return None
        b = self.project.book_dir()
        if self.mode == 'pipeline' and b.exists() and self.what.get() == 'scratch':
            if not messagebox.askyesno('Delete the previous result?',
                                       'A run without --resume deletes\n%s\nincluding its ocr_review.json.\n\nContinue?' % b,
                                       icon='warning', parent=self):
                return None
        self.project.data['params'] = params
        self.project.save()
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
    """Opens with the run window when finished scans would be read better now (``outdated``: {scan: why}): redo them, or cancel and go back to
    the run window as it is.  ``redo()`` only selects the scans; the user still presses Start.  ``dont_ask()``: remember not to
    open this again, in any project (the run window still offers and lists the scans)."""

    def __init__(self, master, outdated, redo, dont_ask=None):
        super().__init__(master)
        self.title('Scans that can be read better now')
        self.transient(master)
        self.resizable(False, False)
        self.redo = redo
        n, old = len(outdated), sum(why == 'version' for why in outdated.values())
        one = n == 1
        f = ttk.Frame(self, padding=16)
        f.pack(fill='both', expand=True)
        how = 'by an older version of BookTrans' if old == n else 'before the better Fraktur data were installed' if not old else \
            'by an older version of BookTrans or before the better Fraktur data were installed'
        ttk.Label(f, text='%d finished scan%s read %s.' % (n, ' was' if one else 's were', how),
                  foreground=STATUS_COLORS['warn'], wraplength=460, justify='left').pack(anchor='w')
        self.text = ttk.Label(f, wraplength=460, justify='left', text=(
            'This can affect all further work: words or lines may be missing or in the wrong place, and the correction, the '
            'translation and the rendered pages are made from that text. "Keep finished spreads" keeps it.\n\n'
            'Redo %s with the present version? Your corrections are carried over; the paragraphs that come out different '
            'are translated again. Nothing runs until you press Start.\n\n"Redo changed pages" in the run window does the same '
            'at any time.' % ('it' if one else 'them')))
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
        """The run window waits for the answer (a grab is only possible once the window is on the screen)."""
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

    def __init__(self, master, stems, states, preselected=()):
        super().__init__(master)
        self.title('Spreads to redo')
        self.transient(master)
        self.geometry('420x480')
        self.result = None
        f = ttk.Frame(self, padding=10)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='Select the spreads to redo (Ctrl / Shift + click for several).', wraplength=390).pack(anchor='w')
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
        ttk.Button(bar, text='OK', command=self.ok).pack(side='right', padx=6)
        self.bind('<Escape>', lambda e: self.destroy())

    def ok(self):
        self.result = list(self.tree.selection())
        self.destroy()


MODEL_HINT = {'claude-code': 'blank = opus (or sonnet, or a full model id)',
              'openai': 'blank = the first model LM Studio reports',
              'anthropic': 'blank = claude-sonnet-5-5'}
ENDPOINT_HINT = {'claude-code': 'not used (the claude program on this computer)',
                 'openai': 'blank = $LMSTUDIO_ENDPOINT or http://localhost:1234/v1',
                 'anthropic': 'blank = https://api.anthropic.com (key in $ANTHROPIC_API_KEY)'}


class TranslateWindow(ProcessWindow):
    """translate.py with the project's translation settings.  ``pages`` (e.g. the selected page) preselects a partial
    run; pages and dry run are per run and not saved."""

    WHAT = 'translation'
    mode = 'translate'

    def __init__(self, master, project, on_done=None, unsaved=None, pages='', harvest=False, edit_prompt=None):
        self._edit_prompt = edit_prompt
        self._pages0 = pages
        self._harvest0 = harvest
        super().__init__(master, project, 'Run translation: %s' % project.name, on_done=on_done, unsaved=unsaved)

    def _build_settings(self, f):
        t = self.project.translation
        self.v = {'provider': tk.StringVar(value=t['provider']), 'model': tk.StringVar(value=t['model']),
                  'endpoint': tk.StringVar(value=t['endpoint']), 'glossary': tk.StringVar(value=t['glossary']),
                  'source': tk.StringVar(value=t['source']), 'timeout': tk.StringVar(value=str(t['timeout'])),
                  'retries': tk.StringVar(value=str(t['retries'])), 'no_think': tk.BooleanVar(value=bool(t['no_think'])),
                  'pages': tk.StringVar(value=self._pages0 or ''), 'dry_run': tk.BooleanVar(value=False),
                  'force': tk.BooleanVar(value=False), 'harvest': tk.BooleanVar(value=bool(self._harvest0))}
        g = ttk.Frame(f)
        g.pack(fill='x')
        self.provider_box = ttk.Combobox(g, textvariable=self.v['provider'], values=PROVIDERS, state='readonly', width=12)
        self.model_entry = ttk.Entry(g, textvariable=self.v['model'], width=22)
        cells = [('Engine', self.provider_box), ('Model', self.model_entry),
                 ('Source text', ttk.Combobox(g, textvariable=self.v['source'], values=TR_SOURCES, state='readonly', width=10)),
                 ('Timeout (s)', ttk.Entry(g, textvariable=self.v['timeout'], width=7)),
                 ('Retries', ttk.Entry(g, textvariable=self.v['retries'], width=5))]
        for i, (label, w) in enumerate(cells):
            ttk.Label(g, text=label).grid(row=0, column=i, sticky='w', padx=(0, 10))
            w.grid(row=1, column=i, sticky='w', padx=(0, 10), pady=(0, 2))
            self.controls.append(w)
        self.model_hint = ttk.Label(g, text='', foreground=MUTED)
        self.model_hint.grid(row=2, column=1, columnspan=4, sticky='w', pady=(0, 6))

        e = ttk.Frame(f)
        e.pack(fill='x')
        ttk.Label(e, text='Endpoint').grid(row=0, column=0, sticky='w', padx=(0, 10))
        self.endpoint_entry = ttk.Entry(e, textvariable=self.v['endpoint'], width=40)
        self.endpoint_entry.grid(row=0, column=1, sticky='w')
        self.no_think_btn = ttk.Checkbutton(e, text='no thinking (reasoning models)', variable=self.v['no_think'])
        self.no_think_btn.grid(row=0, column=2, sticky='w', padx=(12, 0))
        self.endpoint_hint = ttk.Label(e, text='', foreground=MUTED)
        self.endpoint_hint.grid(row=1, column=1, columnspan=2, sticky='w', pady=(0, 6))
        ttk.Label(e, text='Glossary').grid(row=2, column=0, sticky='w', padx=(0, 10))
        ge = ttk.Entry(e, textvariable=self.v['glossary'], width=70)
        ge.grid(row=2, column=1, columnspan=2, sticky='we')
        gb = ttk.Button(e, text='Add…', command=self._add_glossary)
        gb.grid(row=2, column=3, sticky='w', padx=(6, 0))
        ttk.Label(e, text="CSV files separated by ';'  (blank = this project's own glossary layer + the central glossary)",
                  foreground=MUTED).grid(row=3, column=1, columnspan=3, sticky='w', pady=(0, 6))
        ttk.Label(e, text='Prompt').grid(row=4, column=0, sticky='w', padx=(0, 10))
        self.prompt_lbl = ttk.Label(e, text='', foreground=MUTED)
        self.prompt_lbl.grid(row=4, column=1, columnspan=2, sticky='w')
        self.prompt_btn = ttk.Button(e, text='Edit…', command=lambda: self._edit_prompt and self._edit_prompt())
        self.prompt_btn.grid(row=4, column=3, sticky='w', padx=(6, 0), pady=(0, 6))
        self.controls += [self.endpoint_entry, self.no_think_btn, ge, gb, self.prompt_btn]

        r = ttk.Frame(f)
        r.pack(fill='x', pady=(2, 0))
        ttk.Label(r, text='This run:').pack(side='left')
        ttk.Label(r, text='pages').pack(side='left', padx=(10, 4))
        pe = ttk.Entry(r, textvariable=self.v['pages'], width=12)
        pe.pack(side='left')
        ttk.Label(r, text='(e.g. 3 or 1,4-6; blank = the whole book)', foreground=MUTED).pack(side='left', padx=(6, 12))
        dr = ttk.Checkbutton(r, text='dry run (write the prompts, no model calls)', variable=self.v['dry_run'])
        dr.pack(side='left')
        r2 = ttk.Frame(f)
        r2.pack(fill='x', pady=(2, 0))
        fo = ttk.Checkbutton(r2, text='re-translate: ignore cached answers and ask the model again for these pages',
                             variable=self.v['force'])
        fo.pack(side='left', padx=(62, 0))
        r3 = ttk.Frame(f)
        r3.pack(fill='x', pady=(2, 0))
        hv = ttk.Checkbutton(r3, text='collect glossary candidates from the existing translation instead of translating '
                                      '(names and terms the glossary lacks; review them in Glossary\u2026)',
                             variable=self.v['harvest'])
        hv.pack(side='left', padx=(62, 0))
        self.controls += [pe, dr, fo, hv]
        ttk.Label(f, text='Result: %s  (answers are cached beside it, so a repeated or interrupted run only translates '
                          'what changed; a page run keeps the other pages).' % self.project.translations_file,
                  foreground=MUTED, wraplength=860, justify='left').pack(anchor='w', pady=(6, 0))
        self.v['provider'].trace_add('write', lambda *_: self._provider_changed())
        self.v['source'].trace_add('write', lambda *_: self._warn())
        self._provider_changed()
        self._show_prompt()

    def _provider_changed(self):
        pr = self.v['provider'].get()
        self.model_hint.configure(text=MODEL_HINT.get(pr, ''))
        self.endpoint_hint.configure(text=ENDPOINT_HINT.get(pr, ''))
        if self.run is None or not self.run.running:
            self.endpoint_entry.configure(state=self._control_state(self.endpoint_entry))
            self.no_think_btn.configure(state=self._control_state(self.no_think_btn))

    def _control_state(self, w):
        pr = self.v['provider'].get()
        if w is getattr(self, 'endpoint_entry', None) and pr == 'claude-code':
            return 'disabled'
        if w is getattr(self, 'no_think_btn', None) and pr != 'openai':
            return 'disabled'
        return super()._control_state(w)

    def _add_glossary(self):
        files = filedialog.askopenfilenames(parent=self, title='Glossary CSV files',
                                            filetypes=[('CSV', '*.csv'), ('All files', '*')])
        if files:
            cur = [x.strip() for x in self.v['glossary'].get().split(';') if x.strip()]
            self.v['glossary'].set('; '.join(cur + [x for x in files if x not in cur]))

    def _settings(self):
        v = self.v
        return {'provider': v['provider'].get(), 'model': v['model'].get().strip(), 'endpoint': v['endpoint'].get().strip(),
                'glossary': v['glossary'].get().strip(), 'source': v['source'].get(), 'timeout': v['timeout'].get().strip(),
                'retries': v['retries'].get().strip(), 'no_think': v['no_think'].get()}

    def _warn(self):
        saved = dict(self.project.translation)
        self.project.translation['source'] = self.v['source'].get()          # warnings for what is chosen, not yet saved
        try:
            self.warn.configure(text='\n'.join(self.project.translation_warnings() + self._prompt_note()))
        finally:
            self.project.translation.clear()
            self.project.translation.update(saved)

    def prompt_changed(self):
        """The prompt was saved: show whose it is and what a run would do."""
        self._show_prompt()
        self._warn()

    def _show_prompt(self):
        self.prompt_lbl.configure(text='this book\'s own' if self.project.prompt_mark() else 'BookTrans\'s default')

    def _prompt_note(self):
        return self.project.translation_notes()

    def _prepare(self):
        try:
            t = check_translation(self._settings(), self.project.root)
            t['timeout'] = float(t['timeout'])
            if t['timeout'].is_integer():
                t['timeout'] = int(t['timeout'])
            t['retries'] = int(t['retries'])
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
        if force and not pages and not self.v['dry_run'].get() and not messagebox.askyesno(
                'Re-translate the whole book?', 'No pages are given, so every unit of the book is sent to the model again '
                                                 '(cached answers are ignored and replaced).\n\nContinue?', icon='warning', parent=self):
            return None
        w = getattr(self.master, 'prompt_window', None)
        if w is not None and w.winfo_exists() and w.dirty and not w.close():      # asks to save: the run reads the saved text
            return None
        if not self._check_unsaved():
            return None
        self.project.translation.update(t)
        self.project.save()
        warnings = self.project.translation_warnings()
        if not pages and not self.v['harvest'].get():                   # a few pages: a trial, nothing to ask
            warnings += self._prompt_note()
        if warnings and not self.v['dry_run'].get() and not messagebox.askyesno(
                'Translate anyway?', '\n\n'.join(warnings) + '\n\nTranslate anyway?', icon='warning', parent=self):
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


class RenderRunWindow(ProcessWindow):
    """render.py for the book (or some pages) at the final resolution -> ``<project>/render/``; optionally a PDF."""

    WHAT = 'render'
    mode = 'render'

    def __init__(self, master, project, on_done=None, pages=''):
        self._pages0 = pages
        super().__init__(master, project, 'Render book: %s' % project.name, on_done=on_done)

    def _build_settings(self, f):
        r = self.project.render_settings
        self.v = {'pages': tk.StringVar(value=''), 'pdf': tk.BooleanVar(value=True),
                  'resolution': tk.StringVar(value=r.get('resolution', 'auto'))}
        g = ttk.Frame(f)
        g.pack(fill='x')
        ttk.Label(g, text='Pages').grid(row=0, column=0, sticky='w', padx=(0, 6))
        pe = ttk.Entry(g, textvariable=self.v['pages'], width=14)
        pe.grid(row=0, column=1, sticky='w')
        ttk.Label(g, text='as in the page list, e.g. %s or 3-6; blank = the whole book (the layout always covers the book)'
                          % (self._pages0 or '3'),
                  foreground=MUTED).grid(row=0, column=2, sticky='w', padx=(8, 0))
        ttk.Label(g, text='Resolution').grid(row=1, column=0, sticky='w', padx=(0, 6), pady=(4, 0))
        rc = ttk.Combobox(g, textvariable=self.v['resolution'], values=('auto', 'work'), state='readonly', width=8)
        rc.grid(row=1, column=1, sticky='w', pady=(4, 0))
        ttk.Label(g, text='auto: full resolution of the scans; work: analysis scale (quick)', foreground=MUTED).grid(
            row=1, column=2, sticky='w', padx=(8, 0), pady=(4, 0))
        pc = ttk.Checkbutton(g, text='also write book.pdf (the drawn pages, at the book\u2019s physical size)', variable=self.v['pdf'])
        pc.grid(row=2, column=0, columnspan=3, sticky='w', pady=(6, 0))
        self.controls += [pe, rc, pc]
        ttk.Label(f, text='Result: %s  (page_NNN_X.png, comparisons with the scan, layout.json, report.json). Settings and '
                          'adjustments are those of the render window.' % self.project.render_dir,
                  foreground=MUTED, wraplength=860, justify='left').pack(anchor='w', pady=(8, 0))

    def _prepare(self):
        pages = self.v['pages'].get().strip()
        if pages and not all(p.strip().replace('-', '', 1).isdigit() for p in pages.split(',') if p.strip()):
            messagebox.showerror('Pages', 'Pages are numbers or ranges such as 3, 5-7 (as in the page list).', parent=self)
            return None
        try:
            args = (pages, self.v['resolution'].get(), self.v['pdf'].get())
            return self.project.render_command(*args), self.project.render_command_line(*args)
        except ProjectError as e:
            messagebox.showerror('Render', str(e), parent=self)
            return None
