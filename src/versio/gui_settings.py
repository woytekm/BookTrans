"""The settings of a project on one screen (Project > Settings…): a list of areas at the left, the settings of one at the right.

Every setting that holds for the whole book has its place here and nowhere else; the run screens show in a line what is set
and open the area it is in (``MainWindow.open_settings``).  What belongs to one run (pages, dry run ...) stays there,
what belongs to one scan, page or block in *Scan settings* and the tabs of the render window.

*Apply* checks and stores what was changed in all areas (``project.json``, ``prompts/``, for *Program* the program's own
memory); an area with changes that are not stored has a dot in the list.  A font chosen from its list, the input folder and the
glossary folder are stored at once, and the list of recent projects is cleared at once.  ``on_saved(groups)`` gets what was stored: ``params``, ``translation``, ``render``,
``prompt``, ``program``.
"""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import font_sample
import glossary_store
import gui_widgets as gw
from added import ADDED_PAGES, FITTING
from gui_prompt import PromptEditor
from gui_foot import Fact
from gui_screen import Screen
from gui_theme import SchemePicker
from gui_widgets import DEFAULT_SCHEME, MUTED, SCHEME_TITLES, SafePhoto, ScrollFrame, STATUS_COLORS, reveal_in_file_manager, run_async
from project import (_font_path, BACKGROUNDS, FONT_KEYS, FONT_SETS, LAYOUTS, OCR_LANGS, OCRFIX_MODES, PAGE_POSITIONS, PROVIDERS, RESOLUTIONS,
                     TR_SOURCES, ProjectError, check_params, check_render, check_translation, tiffs_in)
from typeset import DEFAULT_EXTRA, EXTRA_FONTS, Fonts, LIBRARY, default_fonts, default_fonts_file, font_set, font_spec

FONT_DEFAULT = '(default)'           # in the font lists: an empty setting
SAMPLE_NOTE = {font_sample.SET: '. The book has no such word in capitals: put together from its capital letters',
               font_sample.INITIAL: '. The book has no long words in capitals'}
WRAP = 560                           # px: the width of the explanations
DOT = '  •'                          # behind the name of an area with changes that are not stored

READ_AGAIN = ('Takes effect when a scan is read. Finished scans keep their text until they are read again: Run pipeline, "Everything '
              'from scratch" or "Keep finished spreads, but redo".')
TRANSLATE = 'Takes effect with the next translation. After a change of the engine or the model all texts are sent to it again.'
RENDER = 'Changes only the rendered pages. An open render window shows it at once; the final pages need Render book… again.'
# (key, name in the list, what a change costs)
AREAS = (('project', 'Project', READ_AGAIN),
         ('reading', 'Reading', READ_AGAIN),
         ('ocrfix', 'OCR correction', 'Takes effect with "Apply to text" (seconds) or the next pipeline run. Only texts that come out '
                                      'different are translated again.'),
         ('translation', 'Translation', TRANSLATE),
         ('prompt', 'Prompt', 'Takes effect with the next translation. A run of the whole book sends all texts again.'),
         ('fonts', 'Fonts', RENDER), ('text', 'Text', RENDER), ('fit', 'Fitting', RENDER), ('page', 'Page and PDF', RENDER),
         ('program', 'Program', 'Shared by all books.'))
NAMES = {k: name for k, name, _ in AREAS}

PROGRAM = {'ask_outdated': True, 'scheme': DEFAULT_SCHEME}           # shared by all books: what holds until it is changed

MODEL_HINT = {'claude-code': 'blank = opus (or sonnet, or a full model id)',
              'openai': 'blank = the first model LM Studio reports',
              'anthropic': 'blank = claude-sonnet-5-5'}
ENDPOINT_HINT = {'claude-code': 'not used (the claude program on this computer)',
                 'openai': 'blank = $LMSTUDIO_ENDPOINT or http://localhost:1234/v1',
                 'anthropic': 'blank = https://api.anthropic.com (key in $ANTHROPIC_API_KEY)'}
LAYOUT_TEXT = {'spread': 'Two pages on a scan (an open book, divided at the fold)', 'page': 'One page on a scan',
               'crop': 'A part of a page on a scan'}
OCRFIX_TEXT = {'strict': 'Strict: change only what is safe, mark the rest', 'aggressive': 'Aggressive: change more, mark less',
               'off': 'Off: the text as it was read; your corrections are not used either'}
SOURCE_TEXT = {'corrected': 'The corrected text', 'raw': 'The text as it was read, without the OCR correction and your edits'}
POSITION_TEXT = {'original': 'As scanned, for print (margins as in the book)', 'centered': 'Centered, for reading a PDF on the screen'}
FITTING_TEXT = {'both': 'Closer letters or smaller type, whichever shows less', 'spacing': 'Closer letters only: one size in the whole book',
                'size': 'Smaller type only: one letter-spacing in the whole book',
                'overflow': 'Neither: every page looks the same, the text goes on on the next page or an added one'}
ADDED_TEXT = {'book': 'As the book is bound: a whole spread in a book of spreads', 'page': 'A single page',
              'none': 'None: the text stays too long for its page, with a check mark'}
BACKGROUND_TEXT = {'paper': 'Clean paper', 'scan': 'The scan with the text wiped off'}
RESOLUTION_TEXT = {'auto': 'Full: at the output DPI', 'work': 'Working scale: quick previews'}
BLANK = {('params', 'edge_margin'): 'auto', ('render', 'tracking'): 'auto', ('render', 'ink'): 'auto'}     # an empty field means this
FLOATS = {('render', 'size_scale'), ('render', 'word_space'), ('render', 'output_dpi'), ('translation', 'timeout')}
WHOLE = {('render', 'output_dpi'), ('translation', 'timeout'), ('translation', 'retries')}                 # stored as 300, not 300.0


def summary(project, area):
    """What is set, in a line for the run screens."""
    p, t, r = project.params, project.translation, project.render_settings
    if area == 'reading':
        return 'Language %s, %s, scale %s, OCR scale %s, edge margin %s, OCR correction %s%s' % (
            p['lang'], {'spread': 'spreads', 'page': 'single pages', 'crop': 'parts of pages'}.get(p['layout'], p['layout']), p['scale'],
            p['ocr_scale'], p.get('edge_margin', 'auto'), p['ocrfix'], ' with suggestions' if p['ocr_suggest'] else '')
    if area == 'ocrfix':
        return 'OCR correction: %s%s' % (p['ocrfix'], ', with suggestions' if p['ocr_suggest'] else '')
    if area == 'translation':
        n = len([x for x in str(t['glossary']).split(';') if x.strip()])
        return '%s, model %s, %s text, %s, %s prompt' % (
            t['provider'], str(t['model']).strip() or 'by default', t['source'], '%d glossary file%s' % (n, '' if n == 1 else 's') if n
            else 'the usual glossary', "this book's own" if project.prompt_mark() else 'the default')
    return 'Pages %s, %s DPI, background: %s' % (
        'centered for a PDF' if r.get('page_position') == 'centered' else 'as scanned', '%g' % float(r.get('output_dpi') or 300),
        'clean paper' if r['background'] == 'paper' else 'the wiped scan')


class SettingsScreen(Screen):
    NAME, TITLE = 'settings', 'Settings'

    def __init__(self, master, app, project, area=None, on_saved=None):
        super().__init__(master, app)
        self.project = project
        self.on_saved = on_saved or (lambda groups: None)
        self.vars, self.where = {}, {}               # (group, key) -> its variable / the area it is in
        self.panels = {}
        self.area, self._filling, self._told = None, False, False
        self._build()
        self.revert(ask=False)
        for v in self.vars.values():
            v.trace_add('write', lambda *_: self._mark())
        for p in self.panels.values():
            p.grid_remove()
        self.show(area or AREAS[0][0])

    def shown(self):
        self.refresh()
        self.refresh_sample()

    def hint(self):
        return 'All settings are saved', None

    def save(self):
        self.apply()

    def figures(self):
        p, t, r = self.project.params, self.project.translation, self.project.render_settings
        dirty = len(self.dirty_areas())
        return ([Fact('unsaved', 'Not saved', '%d area%s' % (dirty, '' if dirty == 1 else 's'), 'warn')] if dirty else []) + [
            Fact('lang', 'Language', p['lang']), Fact('layout', 'Scans', {'spread': 'spreads', 'page': 'single pages'}.get(p['layout'], p['layout'])),
            Fact('ocrfix', 'Correction', p['ocrfix']), Fact('engine', 'Engine', t['provider']),
            Fact('model', 'Model', str(t['model']).strip() or 'by default'), Fact('dpi', 'DPI', '%g' % float(r.get('output_dpi') or 300)),
            Fact('scheme', 'Colours', SCHEME_TITLES.get(self.app.remembered('scheme', DEFAULT_SCHEME), ''))]

    # ------------------------------------------------------------------ construction
    def _build(self):
        f = ttk.Frame(self, padding=(10, 0, 14, 4))
        f.pack(fill='both', expand=True)
        f.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        self.list = ttk.Treeview(f, show='tree', selectmode='browse', height=len(AREAS))
        self.list.column('#0', width=150, stretch=False)
        self.list.grid(row=0, column=0, sticky='ns', padx=(0, 14))
        self.list.tag_configure('changed', foreground=STATUS_COLORS['warn'])
        self.scroll = ScrollFrame(f, width=600)
        self.scroll.grid(row=0, column=1, sticky='nsew')
        right = self.scroll.inner
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        for key, name, cost in AREAS:
            self.list.insert('', 'end', iid=key, text=name)
            p = ttk.Frame(right)
            p.grid(row=0, column=0, sticky='nsew')
            p.columnconfigure(2, weight=1)
            self.panels[key] = p
            ttk.Label(p, text=name, font=('TkDefaultFont', 14, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w')
            self._note(p, 1, cost, pady=(2, 12))
            getattr(self, '_build_' + key)(p)
        bar = ttk.Frame(f)
        bar.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(12, 0))
        self.apply_btn = ttk.Button(bar, style='Accent.TButton', text='Apply', command=self.apply)
        self.apply_btn.pack(side='right')
        self.revert_btn = ttk.Button(bar, text='Revert', command=self.revert)
        self.revert_btn.pack(side='right', padx=8)
        self.list.bind('<<TreeviewSelect>>', lambda _e: self.list.selection() and self.show(self.list.selection()[0]))

    def _var(self, area, group, key, kind=tk.StringVar):
        self.where[group, key] = area
        self.vars[group, key] = v = kind(master=self)
        return v

    def _row(self, p, r, label, widget, hint=''):
        ttk.Label(p, text=label).grid(row=r, column=0, sticky='nw', padx=(0, 14), pady=4)
        widget.grid(row=r, column=1, sticky='w', pady=4)
        if hint:
            ttk.Label(p, text=hint, foreground=MUTED, wraplength=330, justify='left').grid(row=r, column=2, sticky='w', padx=(10, 0))

    def _note(self, p, r, text, pady=(6, 0)):
        w = ttk.Label(p, text=text, foreground=MUTED, wraplength=WRAP, justify='left')
        w.grid(row=r, column=0, columnspan=3, sticky='w', pady=pady)
        return w

    def _entry(self, p, r, area, group, key, label, hint='', width=12):
        e = ttk.Entry(p, textvariable=self._var(area, group, key), width=width)
        self._row(p, r, label, e, hint)
        return e

    def _choice(self, p, r, area, group, key, label, values, texts):
        """One choice below the other, in words."""
        box, v = ttk.Frame(p), self._var(area, group, key)
        for x in values:
            ttk.Radiobutton(box, text=texts[x], value=x, variable=v).pack(anchor='w', pady=1)
        ttk.Label(p, text=label).grid(row=r, column=0, sticky='nw', padx=(0, 14), pady=5)
        box.grid(row=r, column=1, columnspan=2, sticky='w', pady=4)

    def _check(self, p, r, area, group, key, text):
        c = ttk.Checkbutton(p, text=text, variable=self._var(area, group, key, tk.BooleanVar))
        c.grid(row=r, column=1, columnspan=2, sticky='w', pady=4)
        return c

    def _folder(self, p, r, label, *buttons):
        lbl = ttk.Label(p, text='', wraplength=WRAP - 130, justify='left')
        ttk.Label(p, text=label).grid(row=r, column=0, sticky='nw', padx=(0, 14), pady=4)
        lbl.grid(row=r, column=1, columnspan=2, sticky='w', pady=4)
        b = ttk.Frame(p)
        b.grid(row=r + 1, column=1, columnspan=2, sticky='w', pady=(0, 10))
        for text, command in buttons:
            ttk.Button(b, text=text, command=command).pack(side='left', padx=(0, 6))
        return lbl

    # ------------------------------------------------------------------ the areas
    def _build_project(self, p):
        self.input_lbl = self._folder(p, 2, 'Input folder', ('Change…', self.change_input),
                                      ('Show', lambda: reveal_in_file_manager(self.project.input_dir)))
        self._choice(p, 4, 'project', 'params', 'layout', 'Scans', LAYOUTS, LAYOUT_TEXT)
        self._note(p, 5, 'A scan that is different gets its own layout in Scan settings.')

    def _build_reading(self, p):
        a = 'reading'
        self._row(p, 2, 'Language', ttk.Combobox(p, textvariable=self._var(a, 'params', 'lang'), values=OCR_LANGS, width=12),
                  'auto: German, Antiqua (deu) or Fraktur (deu_latf) as found in the scans; or e.g. deu+eng')
        self._entry(p, 3, a, 'params', 'scale', 'Scale', 'auto: measured from the distance of the lines; or full px per working px')
        self._entry(p, 4, a, 'params', 'ocr_scale', 'OCR scale', 'enlargement of what the OCR gets (usually 2.0)')
        self._row(p, 5, 'Edge margin', ttk.Combobox(p, textvariable=self._var(a, 'params', 'edge_margin'), values=('auto', '65', '100', '0'),
                                                    width=12), 'auto: finds the stacked page edges; or px of the outer side to ignore')
        face = self.project.typeface()
        self._note(p, 6, 'Typeface found by the last run: %s.' % face.capitalize() if face else '')

    def _build_ocrfix(self, p):
        self._choice(p, 2, 'ocrfix', 'params', 'ocrfix', 'Correction', OCRFIX_MODES, OCRFIX_TEXT)
        self._check(p, 3, 'ocrfix', 'params', 'ocr_suggest', 'Suggest a correction for hopeless words too (3 to 8 s for each)')

    def _build_translation(self, p):
        a, g = 'translation', 'translation'
        pr = self._var(a, g, 'provider')
        self._row(p, 2, 'Engine', ttk.Combobox(p, textvariable=pr, values=PROVIDERS, state='readonly', width=20),
                  'claude-code: your subscription; openai: LM Studio and others; anthropic: an API key')
        self._entry(p, 3, a, g, 'model', 'Model', ' ', 22)
        self.model_hint = p.grid_slaves(row=3, column=2)[0]
        self.endpoint_entry = self._entry(p, 4, a, g, 'endpoint', 'Endpoint', ' ', 22)
        self.endpoint_hint = p.grid_slaves(row=4, column=2)[0]
        self.no_think_btn = self._check(p, 5, a, g, 'no_think', 'No thinking (reasoning models)')
        self._choice(p, 6, a, g, 'source', 'Source text', TR_SOURCES, SOURCE_TEXT)
        self._entry(p, 7, a, g, 'timeout', 'Timeout', 'seconds for one request', 8)
        self._entry(p, 8, a, g, 'retries', 'Retries', 'more attempts when an answer fails a check', 8)
        box = ttk.Frame(p)
        ttk.Entry(box, textvariable=self._var(a, g, 'glossary'), width=46).pack(side='left')
        ttk.Button(box, text='Add…', command=self.add_glossary).pack(side='left', padx=(6, 0))
        ttk.Label(p, text='Glossary').grid(row=9, column=0, sticky='w', padx=(0, 14), pady=4)
        box.grid(row=9, column=1, columnspan=2, sticky='w', pady=4)
        ttk.Label(p, text="CSV files with ';' between them. Blank: this book's own entries and the central glossary.",
                  foreground=MUTED).grid(row=10, column=1, columnspan=2, sticky='w')
        pr.trace_add('write', lambda *_: self._engine_changed())

    def _engine_changed(self):
        pr = self.vars['translation', 'provider'].get()
        self.model_hint.configure(text=MODEL_HINT.get(pr, ''))
        self.endpoint_hint.configure(text=ENDPOINT_HINT.get(pr, ''))
        self.endpoint_entry.configure(state='disabled' if pr == 'claude-code' else 'normal')
        self.no_think_btn.configure(state='normal' if pr == 'openai' else 'disabled')

    def _build_prompt(self, p):
        p.rowconfigure(2, weight=1)
        self.prompt = PromptEditor(p, self.project, on_change=self._mark)
        self.prompt.grid(row=2, column=0, columnspan=3, sticky='nsew')

    def _build_fonts(self, p):
        a, g = 'fonts', 'render'
        ttk.Label(p, text='In the book').grid(row=2, column=0, sticky='nw', padx=(0, 14), pady=4)
        box = ttk.Frame(p)
        box.grid(row=2, column=1, columnspan=2, sticky='w', pady=(0, 12))
        self.sample_box = ttk.Frame(box)
        self.sample_box.pack(anchor='w')
        self.sample_btn = ttk.Button(box, text='Another page', command=self.new_sample)
        self.sample_btn.pack(anchor='w', pady=(6, 0))
        self.samples, self._sampled, self._sampling = [], None, 0       # [(kind, page, word, picture)], from this index, the latest request
        self._row(p, 3, 'Font set', ttk.Combobox(p, textvariable=self._var(a, g, 'font_set'), values=FONT_SETS, state='readonly', width=12),
                  'auto: antiqua or fraktur, like the original')
        self.font_boxes, self.font_lines, self._line_pics, self._lines_due = {}, {}, {}, None
        r = 4
        for key, label in (('font', 'Default font'), ('bold_font', 'Bold'), ('italic_font', 'Italic')) + tuple(
                (k + '_font', name) for k, name in EXTRA_FONTS.items()):
            box = ttk.Frame(p)
            kinds = {'font': ('regular',), 'bold_font': ('bold',), 'italic_font': ('italic',)}.get(key, ('bold', 'regular', 'italic'))
            cb = ttk.Combobox(box, textvariable=self._var(a, g, key), width=27, values=[FONT_DEFAULT] + [n for k in kinds for n in LIBRARY[k]])
            cb.pack(side='left')
            cb.bind('<<ComboboxSelected>>', lambda _e, k=key: self.pick_font(k))
            self.font_boxes[key] = cb
            ttk.Button(box, text='…', width=3, command=lambda k=key: self.browse_font(k)).pack(side='left', padx=(4, 0))
            self.font_lines[key] = ttk.Label(box, foreground=MUTED)
            self.font_lines[key].pack(side='left', padx=(14, 0))
            ttk.Label(p, text=label).grid(row=r, column=0, sticky='w', padx=(0, 14), pady=4)
            box.grid(row=r, column=1, columnspan=2, sticky='w', pady=4)
            r += 1
        for k in ('font_set', *FONT_KEYS):
            self.vars[g, k].trace_add('write', lambda *_: self.draw_lines_soon())
        self.scroll.canvas.bind('<Configure>', lambda _e: self.draw_lines_soon(), add='+')
        try:
            names = tuple(font_spec(default_fonts(k)['regular'])[0].rsplit('/', 1)[-1] for k in FONT_SETS[1:])
        except ValueError as e:
            names = ('unreadable: %s' % e, '?')
        self._note(p, r, 'A font chosen from a list or a file is used at once. Blank fields: the default font follows the font set '
                         '(antiqua: %s, fraktur: %s, from %s), bold and italic are of the same family, the alt fonts are %s.'
                   % (names + (default_fonts_file().name, ', '.join(DEFAULT_EXTRA.values()))))

    def new_sample(self):
        """Two long words from a page of the book chosen at random, as they are printed."""
        index = self._sampled = self.app.index
        self._sampling += 1
        if index is None:
            self._show_samples([], 'Words from the scans are shown here once the book has been read (Run pipeline).')
            return
        this, fraktur, last = self._sampling, self.project.typeface() == 'fraktur', [s[1] for s in self.samples]
        self.sample_btn.configure(state='disabled')
        if not self.samples:
            self._show_samples([], 'Looking for two long words in the scans…')

        def done(found, error):
            if self.winfo_exists() and this == self._sampling:
                self._show_samples(found or [], 'The scan could not be read: %s' % error if error else
                                   'No long word was read well enough to be shown.')
        run_async(self.app, lambda: font_sample.samples(index, fraktur, last), done)

    def _show_samples(self, found, nothing):
        for w in self.sample_box.winfo_children():
            w.destroy()
        self.samples, self._sample_pics = found, []
        for kind, n, word, im in found:
            pic = SafePhoto(im, master=self)
            self._sample_pics.append(pic)
            ttk.Label(self.sample_box, image=pic).pack(anchor='w', pady=(4, 0))
            ttk.Label(self.sample_box, text='%s, page %s%s' % (word, n, SAMPLE_NOTE.get(kind, '')),
                      foreground=MUTED).pack(anchor='w', pady=(0, 4))
        if not found:
            ttk.Label(self.sample_box, text=nothing, foreground=MUTED, wraplength=WRAP - 130, justify='left').pack(anchor='w', pady=4)
        self.sample_btn.configure(state='normal' if found else 'disabled')

        if found:
            self.draw_lines_soon()                               # the same words in the fonts

    def fonts_entered(self):
        """key of the setting -> the font that the pages get with what is entered now, or None for one that is not there."""
        given = {k: str(self._entered('render', k)) for k in FONT_KEYS}
        paths, gone = {}, set()
        for k, name in given.items():
            paths[k] = str(_font_path(name, self.project.root)) if name and name != FONT_DEFAULT else None
            if paths[k] and not Path(font_spec(paths[k])[0]).is_file():
                paths[k] = None
                gone.add(k)
        doc = self.app.index.doc if self.app.index else {'typeface': self.project.typeface()}
        try:
            f = Fonts(paths['font'], paths['bold_font'], paths['italic_font'], paths['f2_font'], font_set(self._entered('render', 'font_set'), doc),
                      paths['f3_font'], paths['f4_font']).paths
        except SystemExit:                                       # the default font of the program is missing
            f = {}
        styles = {'font': 'regular', 'bold_font': 'bold', 'italic_font': 'italic'}
        return {k: None if k in gone else f.get(styles.get(k, k[:2])) for k in FONT_KEYS}

    def draw_lines_soon(self):
        if self._lines_due is None:
            self._lines_due = self.after(120, self.draw_lines)

    def draw_lines(self):
        """Beside each font two long words in it: those of the scan above, where they are found."""
        self._lines_due = None
        if self.area != 'fonts':                                 # drawn when it is shown
            return
        words = [s[2] for s in self.samples]
        words = [words[0].upper(), words[1]] if len(words) == 2 else font_sample.WORDS
        first = self.font_lines['font']
        room = self.scroll.canvas.winfo_width() - (first.winfo_rootx() - self.scroll.inner.winfo_rootx()) - 16
        fonts = self.fonts_entered()
        for k, im in zip(fonts, font_sample.in_fonts(words, list(fonts.values()), max(200, room), gw.FG, gw.BG)):
            self._line_pics[k] = pic = SafePhoto(im, master=self) if im else ''
            self.font_lines[k].configure(image=pic, text='' if im else 'not found')

    def _build_text(self, p):
        a, g = 'text', 'render'
        self._entry(p, 2, a, g, 'size_scale', 'Size ×', '0.5 to 1.5 times the size that fits the book')
        self._entry(p, 3, a, g, 'heading_sizes', 'H1 … H8 ×', 'eight sizes, times the size of the text', 32)
        self._entry(p, 4, a, g, 'tracking', 'Letter-spacing', 'auto, or em from 0 to 0.5')
        self._entry(p, 5, a, g, 'word_space', 'Word space ×', '0.5 to 3')
        self._entry(p, 6, a, g, 'paragraph_indent', 'Paragraph indent', 'em; blank: as in the original')
        self._entry(p, 7, a, g, 'ink', 'Text colour', 'auto: the ink of the scan; or R,G,B, e.g. 40,30,20')

    def _build_fit(self, p):
        a, g = 'fit', 'render'
        self._choice(p, 2, a, g, 'fitting', 'Text too long\nfor its page', FITTING, FITTING_TEXT)
        self._note(p, 3, 'Text that still does not fit goes on on the next page of the chapter. At the end of the chapter, or before a page where it '
                         'cannot go on, it gets an added page.')
        self._choice(p, 4, a, g, 'added_pages', 'Added pages', ADDED_PAGES, ADDED_TEXT)

    def _build_page(self, p):
        a, g = 'page', 'render'
        self._choice(p, 2, a, g, 'page_position', 'Page position', PAGE_POSITIONS, POSITION_TEXT)
        self._choice(p, 5, a, g, 'background', 'Background', BACKGROUNDS, BACKGROUND_TEXT)
        self._entry(p, 6, a, g, 'output_dpi', 'Output DPI', '100 to 1200, for the final pages and the PDF', 8)
        self._choice(p, 7, a, g, 'resolution', 'Final pages', RESOLUTIONS, RESOLUTION_TEXT)

    def _build_program(self, p):
        self.central_lbl = self._folder(p, 2, 'Central glossary', ('Change…', self.change_glossary_dir),
                                        ('Show', lambda: reveal_in_file_manager(glossary_store.ensure_central())))
        self._check(p, 4, 'program', 'program', 'ask_outdated', 'Ask when finished scans could be read better by this version')
        self.recent_lbl = self._folder(p, 7, 'Recent projects', ('Clear list', self.clear_recent))
        self.recent_btn = p.grid_slaves(row=8, column=1)[0].winfo_children()[0]
        ttk.Label(p, text='Colours').grid(row=5, column=0, sticky='nw', padx=(0, 14), pady=(14, 4))
        SchemePicker(p, self._var('program', 'program', 'scheme')).grid(row=5, column=1, columnspan=2, sticky='w', pady=(12, 4))

    # ------------------------------------------------------------------ what is stored, what is changed
    def _stored(self, group, key):
        if group == 'program':
            return self.app.remembered(key, PROGRAM[key])
        return {'params': self.project.params, 'translation': self.project.translation, 'render': self.project.render_settings}[group].get(key, '')

    def _entered(self, group, key):
        v = self.vars[group, key].get()
        return v if isinstance(v, bool) else v.strip() or BLANK.get((group, key), '')

    def _is_changed(self, group, key):
        new, old = self._entered(group, key), self._stored(group, key)
        return new != (bool(old) if isinstance(new, bool) else str(old).strip() or BLANK.get((group, key), ''))

    def changes(self, group):
        """{key: value} of what is entered and not stored, as numbers where the setting is one."""
        out = {}
        for g, k in self.vars:
            if g != group or not self._is_changed(g, k):
                continue
            v = self._entered(g, k)
            try:
                if (g, k) in FLOATS:
                    v = float(v.replace(',', '.'))
                if (g, k) in WHOLE and float(v) == int(float(v)):
                    v = int(float(v))
            except (ValueError, OverflowError):
                pass                                       # the check names the field
            out[k] = v
        return out

    def dirty_areas(self, groups=None):
        """The areas with changes that are not stored, in the order of the list (``groups``: only of these)."""
        found = {self.where[x] for x in self.vars if (groups is None or x[0] in groups) and self._is_changed(*x)}
        if self.prompt.dirty and (groups is None or 'prompt' in groups):
            found.add('prompt')
        return [k for k, _name, _cost in AREAS if k in found]

    def _mark(self):
        if self._filling:
            return
        dirty = self.dirty_areas()
        for k, name, _cost in AREAS:
            self.list.item(k, text=name + (DOT if k in dirty else ''), tags=('changed',) if k in dirty else ())
        for b in (self.apply_btn, self.revert_btn):
            b.configure(state='normal' if dirty else 'disabled')
        if dirty:
            self.say('Not saved yet: %s' % ', '.join(NAMES[k] for k in dirty), 'warn')
        elif self._told:
            self.say('')
        self._told = bool(dirty)

    def show(self, area):
        if area not in self.panels or area == self.area:
            return
        if self.area:
            self.panels[self.area].grid_remove()
        self.area = area
        self.panels[area].grid()
        self.refresh_sample()
        self.draw_lines_soon()
        self.scroll.canvas.yview_moveto(0)
        if self.list.selection() != (area,):
            self.list.selection_set(area)

    def refresh_sample(self):
        """The first words when the fonts are looked at, others when the book was read again."""
        if self.area == 'fonts' and (self._sampled is not self.app.index or not self._sampling):
            self.new_sample()

    def refresh(self):
        """What is not a field: the folders."""
        n = len(tiffs_in(self.project.input_dir))
        self.input_lbl.configure(text='%s\n%d TIFF file%s' % (self.project.input_dir, n, '' if n == 1 else 's'))
        self.central_lbl.configure(text=str(glossary_store.central_dir()))
        n = len(self.app._recent())
        self.recent_lbl.configure(text='%d in File › Open recent' % n if n else 'The list is empty')
        self.recent_btn.configure(state='normal' if n else 'disabled')
        self.prompt.refresh()

    def _fill(self):
        self._filling = True
        for (g, k), v in self.vars.items():
            old = self._stored(g, k)
            v.set(bool(old) if isinstance(v, tk.BooleanVar) else str(old))
        self._filling = False
        self.refresh()
        self._mark()

    def revert(self, ask=True):
        """Back to what is stored, in all areas."""
        dirty = self.dirty_areas() if ask else []
        if [k for k in dirty if k != self.area] and not messagebox.askyesno(
                'Revert', 'This drops the changes in %s.\n\nContinue?' % ', '.join(NAMES[k] for k in dirty), icon='warning', parent=self):
            return
        self.prompt.revert()
        self._fill()

    # ------------------------------------------------------------------ store
    def _refuse(self, group, text):
        dirty = self.dirty_areas((group,))
        if dirty and self.area not in dirty:
            self.show(dirty[0])
        messagebox.showerror('Settings', text, parent=self)
        return False

    def apply(self):
        """Check everything, then store it.  -> False when something is wrong: nothing is stored then."""
        p = self.project
        new = {g: self.changes(g) for g in ('params', 'translation', 'render', 'program')}
        new = {g: c for g, c in new.items() if c}
        prompt = self.prompt.dirty
        if not new and not prompt:
            return True
        w = self.app.active_run()
        if w is not None and w.mode != 'render' and ('params' in new or 'translation' in new):
            return self._refuse('params' if 'params' in new else 'translation',
                                'The %s is running with the present settings. Wait until it has finished.' % w.WHAT)
        checks = {'params': lambda d: check_params(d), 'translation': lambda d: check_translation(d, p.root),
                  'render': lambda d: check_render(d, p.root)}
        stores = {'params': p.params, 'translation': p.translation, 'render': p.render_settings}
        checked = {}
        for g in stores:
            if g in new:
                try:
                    checked[g] = checks[g]({**stores[g], **new[g]})
                except ProjectError as e:
                    return self._refuse(g, str(e))
        if prompt and self.prompt.problem():
            return self._refuse('prompt', self.prompt.problem())
        before = {g: dict(stores[g]) for g in checked}
        try:
            for g, d in checked.items():
                stores[g].update(d)
            if checked:
                p.save()
            if prompt:
                self.prompt.save()
            if 'program' in new:
                self.app.remember(**new['program'])
        except OSError as e:
            for g, d in before.items():
                stores[g].update(d)
            messagebox.showerror('Settings', 'Could not save: %s' % e, parent=self)
            return False
        self._fill()
        self.say('Saved', 'ok')
        self.on_saved(set(new) | ({'prompt'} if prompt else set()))
        return True

    def pick_font(self, key):
        """A font chosen from the list or a file is stored and shown at once, whatever else is being edited."""
        v = self.vars['render', key]
        if v.get() == FONT_DEFAULT:
            v.set('')
        r = {**self.project.render_settings, key: v.get().strip()}
        try:
            check_render(r, self.project.root)
        except ProjectError as e:
            messagebox.showerror('Settings', str(e), parent=self)
            return
        self.project.render_settings.update(r)
        self.project.save()
        self._mark()
        self.on_saved({'render'})

    def browse_font(self, key):
        fn = filedialog.askopenfilename(parent=self, title='Font file for the %s' % FONT_KEYS[key],
                                        filetypes=[('Fonts', '*.ttf *.otf'), ('All files', '*')])
        if fn:
            self.vars['render', key].set(fn)
            self.pick_font(key)

    def add_glossary(self):
        files = filedialog.askopenfilenames(parent=self, title='Glossary CSV files', filetypes=[('CSV', '*.csv'), ('All files', '*')])
        v = self.vars['translation', 'glossary']
        cur = [x.strip() for x in v.get().split(';') if x.strip()]
        if files:
            v.set('; '.join(cur + [x for x in files if x not in cur]))

    def change_input(self):
        if self.app.choose_input(self):
            self.refresh()

    def change_glossary_dir(self):
        d = filedialog.askdirectory(parent=self, title='Central glossary folder (shared by all books)',
                                    initialdir=str(glossary_store.central_dir()))
        if d:
            glossary_store.set_central_dir(d)
            self.refresh()
            self.on_saved({'program'})

    def clear_recent(self):
        """At once, like the folders: there is nothing to apply."""
        try:
            self.app.clear_recent()
        except OSError as e:
            messagebox.showerror('Settings', 'The list could not be cleared: %s' % e, parent=self)
        self.refresh()

    def leave(self):
        """-> False when the user stays because of changes that are not stored."""
        dirty = self.dirty_areas()
        if dirty:
            a = messagebox.askyesnocancel('Unsaved settings', 'Save the changed settings (%s)?' % ', '.join(NAMES[k] for k in dirty), parent=self)
            if a is None or (a and not self.apply()):
                return False
        return True
