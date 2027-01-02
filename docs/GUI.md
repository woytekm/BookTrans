# GUI: design, decisions and stages

Status: **stage A done** (2026-11-15); **stage B done and the marks part of stage C** (2026-11-17: marks on the page image, hover text, show/hide by class); **running the pipeline from the GUI (stage E) done**; **dark theme and zoom** (2026-11-17). **Stage C (prev/next, JSON editor, save, click a mark) and the edit part of D (`ocrfix.py run --edits`) done 2026-11-17.** Still open: a mark list, accepting a candidate with one key, `human` class for the words that differ in an edited unit, backup of `ocr_review.json` (E), F. Planned stages are below. This document is the contract for the GUI work;
`HANDOFF.md` section 11 says where to start in a new session.

## 1. What the GUI is for

1. Set up a **project** for a book: input folder with the TIFF scans, an output directory, the pipeline parameters;
   check that the environment is intact (Tesseract and its `deu` model, Python modules, dictionaries, glossary).
2. Show the **processed pages** and, for each, the JSON the pipeline made (read-only), with a count of what the OCR
   correction did on that page.
3. For every page the **OCR correction** (*Correct words*): the original page with the detected errors marked in colour, and beside it
   the words and the page's text as JSON that a human corrects against the scan and saves.

Not in scope (for now): running the pipeline from the window (command shown instead, stage E), editing layout/blocks
(roles, merging or splitting paragraphs), translation review, rendering preview.

## 2. Decisions

Each decision has a reason and, where it matters, the alternative that was rejected. Entries D1-D3 are the ones that most
deserve the owner's confirmation (they shape everything after them); they are also summarised in `DECISIONS.md`
(ADR-015 ... ADR-018).

**D1. Toolkit: Tkinter (+ Pillow `ImageTk`), not Dear PyGui, not PyQt.**
Reason: the central widget is a *text editor* with programmatic positioning (jump to the JSON of the word that was clicked on
the page, highlight a range, undo, find) and (at that time) the correction window had to be a real, separate OS window. Tk's `Text` widget does
all of it (tags, marks, `see`, undo stack); Dear PyGui's multiline input has no tags, no selection or scroll control and all
its "windows" live inside one viewport. PyQt was rejected earlier for its MacPorts dependency list. Cost: on MacPorts Tk is a
separate package (`sudo port install py3NN-tkinter`, NN = your Python minor version); Pillow must have Tk support. A Tk
canvas has no alpha fill, so translucent marks are composited into the page image with PIL (stage C). The GUI logic that
matters is toolkit-free (`project.py`, `envcheck.py`, `pageindex.py`), so a different toolkit would only replace the thin
`gui*.py` layer.

**D2. The editable unit is the translation *unit* (a paragraph), not the OCR line.**
`ocrfix.py` and `translate.py` work on units (dehyphenated, possibly joined across a page break); that text is what ends
up translated. The line texts in `document.json` are raw OCR evidence (ADR-002) and are never edited. So the JSON a human edits
is a *review view* of a page (section 5): its units with `text_raw` (read-only) and `text` (editable). A unit that
continues on the next page appears, whole, on both pages; one stored text per unit means two windows can never disagree.

**D3. Errors are marked by word, on the page image; the mark classes are five colours.**
`auto` (blue: corrected by `ocrfix.py`), `uncertain` (red: flag with severity high or medium: no or weak candidate),
`watch` (amber: flag with severity low: probably a name or a rare word, or a suspect known word; since 0.114 also a corrected Fraktur ligature nobody has confirmed), `human` (green: decided
by a human) and, since 0.69, `forward` (light green: corrected like the same word before it, not checked yet; section 6).

**D4. Human work lives outside the pipeline's output folder.**
`versio.py` deletes its result folder before a full (non `--resume`) run. Therefore a project is a folder with
`project.json`, `pipeline/<book>/` (what the pipeline writes; disposable) and `review/` (what a human decided; never touched
by the pipeline). Edits of unit texts go to `review/unit_edits.json` (section 6). Existing hazard, not new: the human
decisions in `pipeline/<book>/ocr_review.json` die with a full re-run; the GUI warns before such a run (stage A) and will back
the file up (stage E).

**D5. The GUI is a viewer/editor over files; it never imports pipeline stages and never changes pipeline output.**
Pipeline runs are subprocesses (`versio.py`, `ocrfix.py`), so the GUI starts without OpenCV or Tesseract (you can review a
book on a machine that cannot run the pipeline) and a crash in a stage cannot take the window down. Stage A writes only
`project.json`.

**D6. Offsets are traced back to lines by replaying stage 4, not by fuzzy matching.**
Unit text is a deterministic function of line texts (`stage4.dehyphenate` / `join_pair`). `pageindex.replay` rebuilds it with
the same functions while recording the span of every line, then checks the result against the stored text; a unit that does
not reproduce is flagged `unaligned` and shown without positions instead of with wrong ones. See section 7.

**D7. Word boxes: store them in stage 2 (stage B); fall back to estimates for existing data.**
Stage 2 already receives a box for every word from Tesseract and throws it away (only `word_count` is kept). Storing
`words: [{text, bbox, conf}]` per line is a ~10-line change and gives exact marks. Books processed before that change get
estimated boxes (pixel gaps in the line, then proportional character widths); the marks are then approximate and the GUI says so.

**D8. Plain files, no database, atomic writes.**
Every file the GUI writes is JSON, UTF-8, written to a temp file and renamed (`project.write_json`), so a crash or a full disk
never leaves a half-written project or review file.

**D9. Background work never touches Tk.**
Loading a big book, the environment check and (later) pipeline runs run in threads and report through a queue polled with
`after()` (`gui_widgets.run_async`).

**D10. Scripts, not a package; no virtual environment.**
Like the rest of the project: flat modules in `src/versio/`, started with `python gui.py` from that folder; modules installed
by hand (`requirements.txt`). GUI modules are prefixed `gui_`.

**D11. Colours and fonts are set explicitly**, so a system dark mode cannot recolour half of a widget. Nine colour schemes (0.139, 0.144;
`gui_widgets.SCHEMES`: *Ink*, *Graphite*, *Sage*, *Sand*, *Ocean*, *Indigo*, *Lagoon*, *Dusk*, *Paper*), chosen in *View › Colours* or *Settings › Program* and stored as `scheme` in
`~/.versio_gui.json`. `gui_theme.set_scheme` makes the ttk theme (controls drawn as images) and later changes the scheme by replacing
colour by colour in all widgets; so every name of a scheme needs a colour of its own, which no colour of the page image may be (a test
checks both, and the contrast). Import colours by name as usual: `set_scheme` renews them in all `gui*` modules. The main button of a
window has `style='Accent.TButton'`. On macOS the title bar has the colour of the window (`gui_macos.py`). Mark colours are in
`gui_widgets.CLASS_COLORS`, the same in every scheme.

**D12. One page is corrected at a time** (since 0.142; before that one window per page). *Correct words* is a screen of the main window; choosing
another page changes it, after asking about unsaved text.

## 3. Project folder and who writes what

```
<output directory>/<project name>/
    project.json                      GUI: name, input folder, pipeline parameters           (written by the GUI)
    pipeline/<book>/                  versio.py -o <project>/pipeline --name <book>      (written by the pipeline; disposable)
        document.json  document.corrected.json  ocr_corrections.json  ocr_review.json  pages/  figures/  stages/ ...
    review/                           human decisions                                          (written by the GUI, stage C onwards)
        unit_edits.json               edited unit texts (section 6)
        ocr_texts.json                the OCR texts the corrections were made against (section 6, carry.py)
        page_status.json              per page: todo / reviewed                                (stage C)
        backup/                       copies of ocr_review.json before a destructive re-run    (stage E)
    translation/                      translate.py -o <project>/translation/translations.json (Run translation; outside pipeline/)
        translations.json             the translation render.py reads (+ glossary and flags per unit)
        translations.cache.json       translate.py's answer cache (a repeated run only translates what changed)
    prompts/                          this book's own translation prompt and rules, only when changed (Translation prompt…)
    review/render_overrides.json      human adjustments of the rebuilt pages, per block and per page (render window)
    review/figure_edits.json          illustrations removed or turned into text by hand (render window, figure_edits.py)
    review/block_joins.json           text blocks joined by hand into one paragraph (render window, block_joins.py)
    spending.jsonl                    a line per request to the translation service, with its cost (spending.py)
    view.json                         how the render window was left: page, view, zoom, tab, sizes (view_state.py; may be deleted)
    render/                           render.py -o <project>/render (Render book: page PNGs, comparisons, layout, report, book.pdf)
```

`<book>` is the project name, except when the input folder holds a single TIFF: `versio.py` then names the folder after the
file (`Project.book_dir` knows). The GUI shows `document.corrected.json` when it exists (it carries `text_raw` and
`ocr_corrections`), else `document.json`; `ocr_review.json` supplies the open flags.

`project.json`:

```json
{"kind": "booktrans-project", "schema": "1.1", "name": "silesia", "created": "2026-11-15T14:20:00",
 "input_dir": "/scans/silesia",
 "params": {"lang": "deu", "layout": "spread", "scale": "auto", "ocr_scale": 2.0, "edge_margin": "auto", "ocrfix": "strict", "ocr_suggest": false},
 "translation": {"provider": "claude-code", "model": "", "endpoint": "", "glossary": "", "source": "corrected",
                 "timeout": 600, "retries": 2, "no_think": false}}
```

`scans` (since 0.75) holds the settings of single scans by file stem, only what was set: `{"0005": {"layout": "page", "picture": "all"},
"0018": {"straighten": {"R": 1.3}}, "0111": {"leave_out": true}}` (`scan_settings.py`, section 8, *Scan settings*).

`Project.command()` turns the parameters into the exact `versio.py` command line (shown by Project > Pipeline command).
Schema 1.1 (2026-11-18) adds `translation`, 1.2 (2026-11-18) adds `render` (book render settings, `project.DEFAULT_RENDER`); older
files load with the defaults. `Project.translate_command(pages, dry_run)` turns
the translation settings into the `translate.py` command: `<book>/document.json` (translate.py takes `document.corrected.json`
beside it unless `source` is `raw`, which adds `--raw`), `-o translation/translations.json`, `--provider`, `--model` and
`--endpoint` when set (no endpoint for `claude-code`), `--glossary` (paths separated by `;`, relative ones from the project
folder), `--timeout`, `--retries`, `--no-think` (openai only), `--pages`, `--dry-run`.

**Moving a project.** With *Move or rename…* in *Projects* (0.173). By hand: close it, move or rename its folder as a whole, open it with *File › Open project…* at the new place. What is inside is found
relative to `project.json`; the full paths in the files of the pipeline only say where something came from. The scans are not part of the folder:
`input_dir` in `project.json` is a full path, so when *they* move, choose their new place in *Settings › Project › Input folder*; finished
scans are kept. The same goes for font files of one's own and glossary files given by their full path.

## 4. Data flow

```
TIFFs -> stages 1-4 -> document.json -> ocrfix.py -> document.corrected.json + ocr_corrections.json + ocr_review.json
                                                         |                              |
                                                         +---------- GUI (reads) -------+---> review/unit_edits.json (stage C)
                                                                                              |
                         document.corrected.json  <---- ocrfix.py run applies the edits (stage D) ---+
                                  |
                              translate.py (unchanged: reads unit `text`)
```

## 5. The three JSON views of a page (`pageindex.DocIndex`)

All three are shown read-only in the main window (stage A); the second is what stage C makes editable.

1. **Page model**: the page exactly as in `document.json` (geometry, layout, blocks with typography and OCR lines).
2. **Review JSON** (`page_review`), the editable one:

```json
{"schema": "1.0", "page": 2, "side": "R", "source_tiff": "demo_0001.tif", "image": "pages/demo_0001_page_02_R.png",
 "units": [
   {"unit_id": "u0004", "role": "paragraph", "blocks": ["s1-p3"], "pages": [1, 2],
    "continues_from_previous_page": true, "continues_on_next_page": false,
    "text_raw": "Das Portal ... (what the OCR read, read-only)",
    "text": "Das Portal ... (the corrected text: edit this)"}]}
```
   Only `text` is meant to be edited. Saving (stage C) validates the JSON, refuses a changed `unit_id`/`role`/`blocks`/`pages`/
   `text_raw`, and stores every changed `text` as an edit. Structural changes (merge/split units, change roles) are out of scope.
3. **Marks** (`page_marks_json`): every automatic correction and open flag on the page with `cls`, `token`, `after`/`candidates`,
   `rule`/`reason`, `severity`, and `where`: `[{block, line, c0, c1}]`, the character range in the raw text of an OCR line.
   All marks have the same keys. A word split by a hyphen at a line end has two entries in `where`; a unit that crosses a page
   break puts the part on page N in page N's list.

## 6. Edits (stages C and D)

`review/unit_edits.json`:

```json
{"schema": "1.0", "units": {"u0004": {"base": "<sha1 of text_raw when edited>", "text": "...", "edited": "2026-11-15T15:02:11"}}}
```

* `apply_edits(doc, edits)` (one function, used by the GUI right after saving and by `ocrfix.py run`) sets `unit.text` and marks
  the unit `ocr_edited`. A re-run of `ocrfix.py` therefore reproduces the edits instead of overwriting them.
* **Staleness.** `base` is a hash of the unit's `text_raw`. After a re-run that changed the OCR, an edit whose hash no longer
  matches is *not* applied; the GUI lists it as stale. If unit numbers shifted, an edit is re-attached to the unit with the same
  hash.
* **An edit decides the flags whose word it changed** (`unit_edits.edit_touches`): the flagged word was rewritten, removed or
  had characters added at either end. Those flags get the `human` class; the other flags of the paragraph stay open (until
  0.51 every flag of an edited paragraph turned green, also the ones below the corrected word that nobody had looked at).
  Flag offsets are in `text_raw`; they are shifted through `ocr_corrections` into the corrected text and compared with
  `difflib` against the human text.
* **Forward autocorrect** (since 0.69, `forward.py`): *Write* on a flagged word gives the later flags with exactly the same OCR
  word the same correction, if they are open or were themselves corrected forward. Earlier words, and flags a human decided, stay.
  The edit of such a unit lists them: `"forward": [{"offset": 12, "token": "vesten", "word": "besten"}]` (offset and OCR word of the
  flag in `text_raw`); in the document this is the unit's `ocr_forward`. An entry is dropped when a human confirms the word or when
  the text no longer has it: the mark is then `human`. Only *Write* does this, not typing in the JSON, nor
  *Replace with* in the right-click menu (a decision for the next run).
* **Three times in a row** (since 0.177, `forward.learned`): when a human gave the same word the same correction three times in a
  row (book order), every later *marked* word spelled like it gets it: open flags and the program's own corrections (`auto`,
  compared by the corrected word). Every kind of human correction counts, a confirmed forward one and *Replace with* included;
  another correction, an accepted word or one put back ends the row. It is asked after each correction (only for the words just
  decided) and by `MainWindow.reload` for the whole book, so it reaches pages of a later run. Words without a mark are not touched.
  The entry for an automatic correction has the corrected word as `token` and the OCR word as `raw`; the mark has `now` = the
  word in the text. Words put back are noted in `unit_edits.json` beside `units`: `"left": {"<sha1 of text_raw>": [offset]}`.
* **Renumbered units** (`rekey`): on loading, edits get the present numbers of their units; a stale edit is kept under `<number>~stale`.
* **Carried over** (since 0.72, `carry.py`): when the scans were read again, a stale edit or decision is placed on the new text word
  by word. The GUI keeps the texts the corrections were made against in `review/ocr_texts.json` (fingerprint of the OCR text ->
  `raw`, and `was` = the pipeline's text when it differs), rewritten at every load. Units that share enough word triples with the
  old text are candidates; a change is placed only when at least three words around it are the same in both texts and the word still
  reads as the human saw it. It counts as done when the new text already reads as the human wrote. `ocrfix.py run` does the
  same for `document.corrected.json`; only the GUI writes the result to `review/` (with a dated copy `….before-<time>`). An
  edit placed in part stays `~stale` with `left` = the changes without a place, and is not tried again. *Project › Corrections set
  aside…* lists everything that is not applied.

## 7. From a character offset in a unit to a place on a page

`ocrfix.py` records every correction and flag as an offset in the unit's `text_raw` (`ocr_corrections[].offset`, `flags[].offset`).

1. `pageindex.replay(parts)` rebuilds the unit text from `[(block_id, [line texts])]`, mirroring stage 4: lines are stripped and
   joined with a space; a line ending in a hyphen is joined with `join_pair` (`removed_hyphen`: the hyphen is dropped;
   `kept_hyphen_uppercase`; `suspended_compound`: a space is inserted), first inside a block, then across the blocks of the unit.
   It records, per line, the span it occupies in the unit text and how many blanks were stripped from its start.
2. The rebuilt text must equal `text_raw`; otherwise the unit is `aligned = False` (e.g. a pipeline version that changed the joining).
3. `UnitMap.locate(start, end)` gives fragments `(block, line, c0, c1)` in the raw line text. `abbrev_space` (inserting a blank in
   `B.in`) is recorded at the *end* of the abbreviation and handled as the range before the offset.
4. Fragments become pixels: with `words` (stage B) the boxes of the words that cover `c0..c1`; without, an estimate inside the
   line's box (stage B fallback).

Tests: `tests/test_pageindex.py` replays the real `stage4.build_units` for every join type; `tests/test_gui_demo.py` checks on
the demo (real `ocrfix.run` output) that the fragments of every mark spell exactly the token `ocrfix` reported.

## 8. Windows

**Main window** (`gui.py`): menu (File: new/open/recent/close; Project: environment check, pipeline command, reload, show
folder; Page: OCR correction, find); the name of the book and of the screen that is shown; the bar at the left; the page
list (page, side, source TIFF, text blocks, figures, then counts per class; sortable; rows tinted red when a page has uncertain
words, amber when only watch words); right the three JSON views with a search box (Find: highlights all matches, Return = next,
Shift+Return = previous) and *Copy JSON*; double-click or Return on a page opens it in *Correct words*.

**In front at the start** (0.143, `gui_macos.to_front`, called by `gui.main`): on macOS the window is put above those of other programs and gets the
keyboard. macOS does not do that for a start from a terminal, nor when another program became active while Python was loading.

**The bar at the left** (0.140, `gui_rail.py`; states of the steps from `workflow.py`): *Projects* (Cmd+0), *Pages*, the steps *Run pipeline, Correct words,
Apply to text, Translate, Render*, then *Scan settings, Glossary, Settings*; also Cmd+1 … Cmd+9. Each can be pressed at any time. A mark
says what the files show: a number of things to do, a dot for the next step without a number, a tick for a finished one, dimmed when it
waits for another step, a turning arc while its program runs (`MainWindow._running_step`); name and remark appear on hover. The icons are
a font (`gui_icons.py`, `assets/versio_icons.ttf`); without it the bar shows numbers.
The buttons for pages and zoom (0.156) are icons of the same font: `gui_icons.page_buttons`, `zoom_buttons`; name and key on hover.

**The start page** (0.156, `gui_recent.py`; `MainWindow.show_welcome`): without an open project, *New project*, *Open project* and the recent
projects with name and folder, the same list as *File › Open recent*.

**Projects** (0.173, `gui_projects.ProjectsScreen`; the work is in `projects.py`, without a toolkit): all projects, in the tabs *Ongoing* and *Finished*. The list
is the program's (`projects` in `~/.versio_gui.json`, `MainWindow.known_projects`; before the first time the recent ones); `notes` and `finished` (the day)
are in `project.json`. The screen belongs to no project: it stays when one is closed, and is shown without one. `projects.summary` measures a project in
a thread, one after the other. The open project has a dot, and *Go to its pages* in place of *Open* (0.174). The cost comes from `spending.py`: `translate.py` notes every request in `<project>/spending.jsonl`; before that file it is
estimated.
*Move or rename…*: `projects.move_folder` renames the folder, or copies, compares and removes it on another disk, and changes `input_dir`, the glossary
files and the fonts in every known project; when anything fails, all is as before. An open project is closed and opened again at the new place.
A finished project is not opened in the main window (`open_project` shows it in its list). *Render…* opens `gui_render.ViewWindow`, the render window with
`EDIT = False`: no tabs, no settings, no blocks, nothing is stored. *Clear project data…* (`projects.clear_finished`) is not the one of the *Project* menu,
which makes a project start anew: here all that is work stays. The page images in full resolution are removed and made again by `page_images.py`: the scan
is cut, straightened and cleaned with what `page_structure.json` and `reading.json` say, and compared pixel by pixel before the file goes; checksums are
in `page_images.json`. The small page images stay. Who changes how stage 1 writes `page_…_full.png` has to change `page_images.full_page`, too
(`test_projects.py` notices).

**The page** (`gui_pages.PagePicture`) is the first tab beside the list, with the marks of the correction; before the first run
it shows the selected scan. Search, *Copy JSON* and the explanation stand below the JSON tabs only.

**Screens** (0.141, `gui_screen.Screen`): *Run pipeline, Apply to text, Translate, Settings, Glossary*, since 0.142 also *Correct words* and
*Scan settings*, are frames in the main window
(`MainWindow.screens`, `show_screen`), made when they are first shown; they keep their state until the project is closed. An icon only shows
its screen; a program starts with the *Start* there. After a run that ended well a green *Finished* stands in the place of its
buttons until another screen was shown (0.180, `ProcessScreen._set_finished`; `Screen.hidden` is called when a screen is left);
after one that failed or was stopped *Start* is there at once. Only *Render* still opens windows (part 5 of `design/INTERFACE.md`).

**The foot** (0.141, `gui_foot.py`): everything that reports is here. Row 1: the figures of the screen that is shown (`Screen.figures`, labels
grey, values bright, warnings coloured, shares with a small bar; what does not fit is counted, "+3"). Row 2: the message of the screen (`status`,
`Screen.say`), else what is to be done there (`Screen.hint`); amber for a warning, red on a red ground for an error; at the right the next step (a click goes
there). While a program runs, row 2 has a wheel, what it is doing, a progress bar with percent and time left, on every screen; a new message covers
that for a few seconds. A click opens all figures, with the folders, and the last messages as text to copy; a right
click copies the message, the figure under the pointer or everything (0.172, `gui_widgets.copy_menu`; the status line of *Render* has it, too). How far a run is comes from its log
(`progress.py`; a new or changed log line of a program may need a change there); without a known share only the wheel turns. The status line of the
render window has the same wheel (`gui_foot.Wheel`, 0.171) while the book is laid out or a text is translated. The time left is
only given when equal pieces were timed in the same run. In the corner the logo, whose arrow lights up while something runs.
Each row has a rounded ground in `FOOT_BG`, a colour of the scheme with a hue of its own (0.156); without a project the rows show the version and a hint.

**States of the steps.** Out of date are: scans that are new or have new settings (1); edits or
decisions newer than `document.corrected.json` (3); texts without a translation or translated from another wording (4); missing page
images, or older than the document, the translation or the adjustments, or made with other settings (5; `render.py` notes its options
in `report.json`). A changed prompt of the book counts for 4 as well. Not looked at: changes of the glossary or the translation model. *Correct words* opens the
selected page, or the first one with uncertain words when the selected page has none. *Apply to text* was called *Re-run OCR
correction* before 0.85.

**New project** (`gui_dialogs.NewProjectDialog`): name (filled from the input folder, never overwritten once you changed it), input
folder with a live TIFF count (warns about an empty folder, notes the single-TIFF naming), output directory with the resulting project
folder, the parameters (language: `auto`, `deu`, `deu_latf` or typed; layout, scale, OCR scale, OCR correction mode, Hunspell suggestions), *Check environment*, *Create*.

**Environment check** (`gui_dialogs.EnvWindow`, also `python envcheck.py [PROJECT]` in a terminal): Python and Tk; the pipeline
modules; the Tesseract program (also looked for outside `PATH`, where a MacPorts install hides from an app started in Finder), the
language models (the fast `deu` model, about 1.5 MB, is detected by size and warned about: HANDOFF section 2 says `tessdata_best` is
needed; the size cannot tell `tessdata_best` from the standard model, and the report says so); the OCR-correction
dictionaries (present, non-empty and plausible: entry counts, a Hunspell header that matches the file, affix rules present),
`glossary/vocabulary.txt` and the glossary CSVs (header has `de` and `pl`); fonts and prompts; for a project its input folder (exists,
TIFF count and size, first TIFF opens, free disk space). Statuses `ok`, `warn`, `fail`, `info`; missing OCR-correction data is only
`info` when the project switched the correction off. No network access.

**Settings** (since 0.123; `gui_settings.SettingsScreen`; Project › *Settings…*, Cmd/Ctrl+comma, *Settings…* on the run and glossary
screens and in the render window): every setting that holds for the whole book, each in this one place. At the left the areas, at the right the
settings of the chosen one, with a line that says what a change costs: *Project* (input folder, one or two pages on a scan), *Reading*
(language, scale, OCR scale, edge margin), *OCR correction* (mode, suggestions), *Translation* (engine, model with a hint about the engine's
default, endpoint and "no thinking" only where the engine uses them, source text, timeout, retries, glossary files), *Prompt* (below), *Fonts* (since 0.150 with two long words from a random page of the scan, since 0.151 with the same words in each font beside its *…* button; font set: auto /
antiqua / fraktur, by the typeface of the original; default font, bold, italic and alt fonts 1 to 3 with lists and file choosers), *Text* (size,
H1 to H8, letter-spacing, word space, paragraph indent, ink), *Fitting* (what a page may change when its text is too long; added pages), *Page and PDF* (page position, background, output DPI,
final resolution) and *Program* (shared by all books: the central glossary folder, the question about scans that can be read better, the colours, *Clear list* for the recent projects).
*Apply* checks all areas (`project.check_params`, `check_translation`, `check_render`) and stores what was changed; with one wrong value nothing is stored
and its area comes up. *Revert* goes back to what is stored. An area with changes that are not stored has a dot, and closing or changing the project
and a run that would use them ask about them (`ProcessScreen._check_settings`). A font chosen from its list, the input folder and the glossary folder
are stored at once. `MainWindow._settings_saved` tells the open windows: the render window lays the book out again, the run screens show the
new values in their *Settings* line. Reading, OCR and translation settings cannot be changed while the pipeline or the translation runs.
What is chosen for one run stays on its screen; settings of single scans, pages and blocks stay in *Scan settings* and the tabs of the render window.

**Run translation** (`gui_run.TranslateScreen`; step 4, Project menu, Cmd/Ctrl+Shift+T): a line with the settings of the project
(*Settings › Translation*) and what is for this run only: *pages* (`3` or `1,4-6`, blank = the whole book), *dry run* (prompts only) and *re-translate*
(`--force`: ignore cached answers for these pages; with no pages it asks first, since the whole book is sent again).
Before starting it shows a table (`gui_worktable.WorkTable`, since 0.159; `TranslateScreen._work`), on the screen and again in the question: the texts by the reason why they are sent, when that may surprise, and when the translation would not see your work: no
`document.corrected.json`, or `review/unit_edits.json` / `ocr_decisions.json` newer than it (press *Apply to text*
first); and it asks about unsaved corrections like the other runs. Live log, Stop; at the end the header shows
"Translated N of M" and "Flagged K". A page run keeps the other pages' translations (translate.py merges, section 7 of
`TRANSLATION.md`). Pipeline, OCR correction and translation never run at the same time (`ProcessScreen._other_runs`); the other screens can be looked at meanwhile.

**Translation prompt** (*Settings › Prompt*, also *Project › Translation prompt…*; `gui_prompt.PromptEditor`): the prompt and the rules of
this book, each on a tab with *Back to the default text*. Says how many texts were made with another prompt; the translation window repeats it
and asks before a run of the whole book.

**Input folder** of an existing project: shown in the header (path, TIFF count and size, or "folder not found") and at the top
of *Run pipeline*; changed in *Settings › Project* (`gui_dialogs.change_input_dir`,
`Project.set_input_dir`). Before it changes it shows how many TIFFs the new folder holds and, when the project already has a
pipeline result, that the result came from the old folder: run without `--resume` (the screen switches to *Everything from scratch*) or clear the
project data first, since `--resume` keeps spreads by TIFF name (`Project.input_change_warnings`).

**Edge margin** (*Settings › Reading*, `params.edge_margin`, `versio.py --edge-margin`; since
2026-11-19): how much of the outer side of each page is ignored as the book's edge. `auto` (default) detects the band of
stacked page edges (`illustrations.book_edge`, at least 65 px); a number of px of the working page image (about 4.7 px per
mm; the coordinates of the debug images) is used instead, on the outer side(s) only - for a book where the detection
cuts content or misses the edge; `0` ignores nothing. Takes effect when stage 1 runs (from scratch, or *redo* for the
spreads concerned).

**Scan settings** (since 0.75, `gui_scans.ScanSettingsScreen`, `scan_settings.py`; a screen since 0.142: the scans at the left, the tools under the scan, the settings in a
panel at the right): what is different about single scans. Before the
first run the main window lists the scans of the input folder and a double click opens them; afterwards a double click opens the
OCR correction, and the settings are in the right-click menu, *Page › Settings of its scan…* and *Project › Scan settings…*. *Scan settings…* at the top of the render window opens the scan of the page
shown there (0.169, only with one page; `RenderWindow.open_scan`, `MainWindow.open_scans(stem=…)`); the close button of the main window then leads back to the render window (0.171, `MainWindow.close_button`). The
list has all scans, also those left out; what is set applies to all selected ones. *Page layout* overrides the project's; *Keep as
a picture* (whole scan, or one page of a spread) skips OCR and translation, and the render shows the scan as it is; *Straighten* takes
degrees per page (positive: the lines run down to the right; empty: measured by the pipeline; 0: leave it; since 0.84 the
pipeline measures what is left after your value and corrects it by up to 1.5°, if the page has six or more long lines) or a line dragged along the
text in the preview; *Page type* (since 0.93, per page: automatic,
text, contents; also for several scans at once) says what a page is instead of leaving it to `nonstandard.detect`. *Leave this scan out of the book* keeps its finished stages. *Save* stores `scans` in `project.json`, *Revert* goes back to them. Changes that are
not saved stay on the screen while another one is shown; closing the project and starting the pipeline ask about them (`ScanSettingsScreen.unsaved`). Each scan
notes the settings it was read with in `stages/<scan>/reading.json`; a run with *Process new pages* redoes those where they differ
(`Project.scans_to_redo`), and the run window names them. A scan read before 0.75 has no note and counts as read without settings,
except that a layout it already has is no change.

**Marked areas** (since 0.77, `areas.py`): a drag on the preview does what the selected tool says: *Measure tilt*, *Mark text* or
*Mark picture*. A click selects an area; *Delete area* (or the Delete key), *Undo*, and for a text area its type and *Read now* act on
it. A new area replaces the older ones of its kind it crosses; text and picture may overlap (since 0.89). Automatic detection stays on for the rest of the page: it works on a copy with the
areas painted over; a picture it finds across a picture area is dropped. A text area on a picture, found or marked, never belongs to the running text, whatever its type (0.120), and is a hole in the picture: the
text is read, and that rectangle of the picture's crop gets the paper tone found there (`docmodel`, `areas.blank`; block fields `holes`
and `solid`, the parts of the picture with something drawn, which the layout keeps other text off). Only when nothing is drawn beyond the text does
a found picture end at it, as before. The type chosen for an area is final (`set_apart`: never body text), and a marked list keeps one entry a
line (`areas.list_breaks`; a translation that lost or repeated a mark is set as running text). Text beside an area stays automatic. One text area is one block and is not joined to a neighbour on the page; a paragraph
at the end of a page can still go on on the next page. Boxes are stored as fractions of the scan before it is divided and straightened.
Beside the type is the direction (0.126, `turn`): *runs: auto* reads a high and narrow area turned as well and keeps the better reading; *across*, *up* and *down* are final.
Then the font (0.138, `face`: *as the book*, *Antiqua*, *Fraktur*): the area is read with the OCR language of that typeface (`typeface.lang_as`), whatever
the book is read with; without its data the area is read like the book, with a warning. Entries of a contents page have no font of their own.
The two arrows or PageUp / PageDown go through the scans.
*Strong markings* (0.137, off at first, remembered for all projects as `strong_blocks`) draws what was found with solid lines in `FOUND_COLORS`, by
`areas.block_class`: the kind the block has in the finished document, or, where it is not there (no finished run, a block joined to another), the type
stage 2 gave it; *Not translated* is a text with `translation_status: exclude`. The legend is shown with it; without *Show what was found* the tick is inactive.

**Blocks the program found** (0.166): a click selects the smallest block under the pointer, an area or a found block (`_pick`, `_blocks`; only while *Show what was found* is
on, and without those an area speaks for already, `areas.covered`). The panel shows its kind, lines and confidence, the line under the scan its text. Changing *Kind*, *Direction* or
*Font* makes it an area with the kind it has now and the change (`_alter`, `areas.from_found`: 4 px of paper around the letters, as far as the
neighbours leave room). On a table of contents the program recognised by itself the page type is then set to *contents*. *Kind* includes *picture*.

**Invalid blocks** (0.166, `"invalid": true` on an area, text or picture): not part of the book. Stage 1 looks for text on a copy with them painted over, but for pictures with them in
place, so that the other pictures stay as they were; a picture with 60 % of it in an invalid area is dropped. The saved page images are without them (`areas.erase`), so no later stage
can find them again; a picture or a marked area they lie on keeps its pixels. *Original* in *Render* shows the page without them, too. `"found": true` notes that only the tick was set on a found block: without the tick the area is
deleted and the block is found as before; an area drawn by hand gets its settings back. The list of scans has their number last, after the other settings: *5 inv* (0.167).

**What can be marked follows the page type** (`areas.PAGE_TYPES`). On a page set to *contents*, text areas without a type, *entry* and *heading* are not read
alone: stage 1 passes them to `contents.entries` as groups; the lines in one are one entry, nothing else joins it, and it gets the number on its line. Such a row is read whole also in the ignored edge of the page (0.103). Where the
analysis saw no text, the printed rows inside the area are taken. A *paragraph* is a block of its own, as on other pages. If no page number is found
at all, the page is read as text, with a warning in the log. On *automatic* the areas work as on a text page, also when the program recognises a table of contents.

**Claude Help! in Scan settings** (since 0.91; `claude_areas.py`, prompt `prompts/areas_page.txt`): suggests the areas of the scan shown, each page of a
spread on its own. `page_tilt` measures the tilt from the feet of the letters (a line or two is enough; within 0.4° of the pipeline's value on 84 pages
of two books) and fills *Straighten* from 0.5° on, unless there is a value. The straightened page (1568 px, the size Claude sees without reducing it) goes to
Claude Code; the answer names the kind of page and the areas. `snap` draws them to the ink: text before the drawing it stands in, pictures only
grow, ornaments (up to 4 % of the page's height) are drawn close; `apart` parts areas of a kind that overlap. No text areas on a table of contents or an
index; on a title page every paragraph is a heading, else the lines would be set as running text. It fills in the page type
(contents, or text when it marked something) unless one is set; an index has no type yet. The answer is dropped when the scan's settings were changed meanwhile.

Zoom with +, − or Ctrl/Cmd and the wheel; dashed outlines show what the last run found.

**What to process** (*Run pipeline*, since 2026-11-20): *Everything from scratch* (deletes the result folder first),
*Process new pages* (`--resume`: new scans get stages 1-3, stage 4 onwards is redone for all; below it how many there are, `Project.scans_to_read`, since 0.175), *Redo changed pages:* (since 0.117; the list is
filled in by `RunScreen._find_changed`: scans read by an older version and scans with new settings, without those left out) or *Redo
chosen pages:* a list of scans (`--redo`): their `stages/<scan>` folders are deleted and run again, the others are
kept, and new scans are left for later (`--only-redo`, `spreads.not_in_book`, since 0.176) - after a detection fix, or a setting such as the edge margin that only matters for a few scans. The field takes scan
names or numbers with ranges (`0010, 0012-0014`, `10,12-14`, `scan_0012-scan_0014`; `spreads.select`); *Choose…* opens a
checklist of the input folder's scans with their state, done / incomplete / new (`gui_run.SpreadChooser`,
`spreads.spread_state`). The scan of the page selected in the main window is suggested in the field (the choice stays
*Process new pages*). These names say *pages*, *spreads* or *scans* by the layout of the project (`Project.scan_word`). The warning line names the scans and what a redo can invalidate: where a paragraph's
German text comes out different it is translated again, its corrections are carried over (section 6), and Block-tab text edits
(keyed by that text) no longer apply. When finished scans were read by an older version (`spreads.outdated`: no
`stages/<scan>/reading.json`, or one below `version.READING`; or a Fraktur book read before the better data were there; or, since 0.127, a scan with a picture without a caption that was read before `version.LOOKS_AGAIN`, or, since 0.155, one where the last line of a paragraph was taken for a footnote (`footnotes.cut_off`), or, since 0.136, one with a "photograph" that is paper in shade, read before `version.SEES_SHADE`, or, since 0.157, one with ink like text that belongs to nothing, or with a title in a paragraph (`stray.missed`, before `version.FINDS_STRAY`), or, since 0.178, one with a list read as running text (`nonstandard.suspects`, before `version.READS_LISTS`): `outdated_why`) the window opens with a question
(`gui_run.OutdatedDialog`): *Redo them* selects *Redo changed pages*, *Cancel* changes
nothing, *Don't ask again* also switches the question off for all projects (`ask_outdated` in `~/.versio_gui.json`). The list and the orange text can be copied (`gui_widgets.CopyText`). A name that matches no scan is reported before the run starts.

**Start all stages** (*Run pipeline*, since 0.96; `RunScreen.start_all`): the pipeline as chosen there, which ends with the OCR
correction, then `translate.py` for the whole book with the translation settings (cached and unchanged texts are not sent again).
`_ready_to_translate` asks and checks everything first: settings, also those not saved yet, the Claude program, how many texts will be sent and why when that may surprise (since 0.102, `Project.translation_notes`), a source without
the OCR correction. The question is a table (`gui_worktable.WorkDialog`, 0.158): the scans read again, read for the first time, kept and left out (`scan_rows`), and the texts by the reason why they are sent (`text_rows`). When edits or decisions were saved during the pipeline, `ocrfix.py run` comes in between. Without a `document.corrected.json` newer than `document.json` (the pipeline skips the correction when
the dictionaries are missing) it stops there; with the correction switched off `--raw` is passed. The stages run in
`ProcessScreen._start`; one that fails or is stopped ends the run, and the main window is reloaded once, at the end. Uncertain
words do not hold it up: after a correction, *Apply to text* and *Translate* do only their texts again.

**Clear project data** (`gui_dialogs.ClearDataDialog`, Project menu; `Project.data_parts` / `Project.clear_data`): removes the
results of processing for a fresh start; `project.json` (all settings) is always kept. Ticked by default: the pipeline output
(`pipeline/`), the translation (`translation/translations.json`) and the rendered pages (`render/`); unticked by default: the
translation cache (a new translation then only sends what changed) and the review work in `review/` (unit edits, OCR decisions,
render adjustments; tied to the OCR text, so they apply again after a new run; deleting them asks again). Sizes are shown; a linked
folder loses only the link. Not while a run is going; correction and render windows are closed first (unsaved edits are asked about).

**Render window** (`gui_render.RenderWindow`; step 5, *Render…*, Project menu, Cmd/Ctrl+Shift+P; one per project,
opened as it was left (`view.json`, written whenever a page is drawn and on closing; 0.118), or at the page selected in the main window when that is another one than the last time; reloaded when a pipeline or translation run ends). Built on
`render_session.RenderSession` (toolkit-free): the book's `document.json`, `translation/translations.json`, `project.json` ->
`render` and `review/render_overrides.json`. The layout of the whole book (`layout.make_plan`) runs in the GUI process in a worker
thread (3.7 s for the 14-page test book, the ink match included); a page is drawn at the zoom on screen (`render.draw_page(...,
scale=)`), so text stays sharp at any zoom. Left: the page list (page, side, body lines used / slots, the page's fit with `*` when
adjusted by hand, check counts; red rows: collision or overflow, amber: drift, empty lines or a missing caption; since 0.135 the rows are
those of the finished book, `added.in_order`: an added page is *210+* with the fit of page 210, also when it stands in the place of an empty page, which has no row then;
the window keeps it as `pi`, the page its text comes from, and `nth`, which of its added pages it is (0: the page itself)). Middle: the page, *side by side*
(original | rebuilt), *rebuilt* or *original*; zoom (buttons, Ctrl/Cmd + wheel, +/-/0/1), drag to scroll; outlines: the selected block
(green; on the rebuilt page one frame: the area set by hand, else where its translation is drawn - body text flows, it can land lines away from its place in the original, which is marked on the scan), blocks with a collision or overflow (red / orange), blocks with an adjustment (blue), optionally all text blocks; a click
selects the text block under the pointer, on the rebuilt page the one whose translation is drawn there (0.106). Right, three tabs, each saving at once and laying the book out again (the *Book* tab moved to the *Settings* window in 0.123):
*Page* (the page's body fit: lines, empty lines, pushed paragraphs, size and letter-spacing;
size factor and letter-spacing change to fix the fit by hand, *Automatic* to clear; *Text ends on this page* (the next text page
starts a new chapter: nothing runs on, what does not fit goes on an added page); the page's checks, selecting one outlines its
block; for the whole book the fonts in use, the ink match, the base size and the blocks corrected by hand); *Block* (the selected block: role, unit, how it is set, size, letter-spacing, lines; size, letter-spacing, word space, block width, block height (× the printed lines; what stands below makes way, 0.111; the note says what is in the way and how far below) and alignment
of any translated block (0.110; a paragraph of body text with one of them gets a frame of its own, the note says so and *Clear* puts it back into the flow); for body text *First line* indent / flush / a large first letter,
blank = as printed (0.109); for any translated block *keep the original*; *Format text block…* for the Polish text; for a selected illustration *Remove* (*Restore*) and *Turn into text…*, see below). Adjustments are hash-tied (`render_overrides.py`): when a page is read again they follow
their block where that is certain (0.116); the others are not applied and the status line names them.

**Move** (the third tab, since 0.104; `gui_move.py`, `moves.py`): blocks, illustrations and printed marks of the page given another place, for a
translation that needs more room than the original left. While the tab is in front the mouse belongs to it (the page scrolls with the wheel and the
bars): click selects, Shift + click adds or removes, a drag that starts beside every block (or on the original) draws a frame that selects, *All above* / *All
below* extend the selection, *Whole page* takes everything. A drag on the rebuilt page moves the selection, the arrow keys move it by 1 px (Shift: 10; saved
a moment after the last key), the buttons *Left*, *Right*, *Up*, *Down* by the typed pixels (since 0.105; a cross with *Reset* in the middle and *Undo* below since 0.106). *Undo* (or Cmd/Ctrl + Z on the page) takes back move after move, *Reset*
puts the selection back to its original place. Nothing else gives way, so the book is not laid out again; the checks are counted anew. The dots and page number of a contents
entry go with it; running text moves paragraph by paragraph (0.107; the end of one that began on the page before is an item of its own). On a contents page the rows below a longer entry make room by themselves (0.178).

**One paragraph in pieces** (0.136; `block_joins.py`, `review/block_joins.json`). In the Block tab *Join to previous* / *Join to next* join
the selected text block with the text block before or after it: the nearest one of its column, else the last or first one of the
page before or after (running text skips footnotes). On one page the pieces become one block, over a page break two blocks of one
unit. `document.json` is written again with the join, the OCR correction runs again (a few seconds), and the main window and the
*Correct words* show the one paragraph. Human texts of the pieces are put together; word decisions go along (`carry.py`); the two
translations stand one after the other, marked `old`, until the text is translated again; a Polish correction of a piece makes the
joined text a correction. The adjustments of the pieces are put aside. *Split again* takes back the last join of the block and gives
all this back. Either everything is written or nothing. Not while a run is going or *Correct words* has unsaved text.

**Illustrations taken from text** (`figure_edits.py`, `review/figure_edits.json`). Stage 1 sometimes takes text for a
drawing; OCR is not run on drawings by itself (real drawings carry labels and letters), so a human decides: click the
illustration, then in the Block tab *Remove* (not drawn, wiped on a scan background, no obstacle any more: the lines
beside it get their full width; scraps of text read inside it go too; type the missing words of the paragraph in OCR
correction and translate it again) or *Turn into text…* (a one-off OCR of the area fills a dialog with the scan, the
role - heading, paragraph, caption - and the text, one line per line; OK makes a text block with its own unit
`h-<block id>`; until that page is translated again its pixels are kept). *Edit text…* changes it, *Restore* (the first button, once the
illustration is removed or text) brings it back. The decisions are applied by the render window, `render.py --figure-edits` and
`translate.py --figure-edits` (both passed by the project's commands); tied to the page and the drawing's box, stale
when a re-run of stage 1 finds it elsewhere.
A decision is tied to the scan's file name, the page in it and the box of the drawing (`base`); `follow` puts it under the block's present number, which
shifts when scans are added in front (since 0.154). A drawing that is not found there any more leaves its decision *stale*: kept, not applied.
 *Render book…* (`gui_run.RenderRunWindow`): pages (as in the page list; blank = all),
resolution, *book.pdf*, then `render.py` as a subprocess -> `<project>/render/`; *Output folder* opens it. Page images
of earlier renders that are no page of the book any more are removed (`render.remove_old_pages`).

**Correct words** (a screen since 0.142, before that a window per page; `gui_correction.CorrectionScreen`): one page at a time, the one selected
in the page list; the two arrows or PageUp / PageDown go through the pages and the list follows. Unsaved text is asked about before
another page is shown, and the screen keeps its page, zoom and unsaved text while another screen is shown.
1. *At the left*: the page with its marks as translucent boxes in the colours of their classes (PIL-composited, since a Tk canvas has no alpha).
   What is under the pointer (token, rule or reason, candidates) is said in the foot; a click takes the word into the panel, a right click has the
   decisions. The counts of the page, positions that are missing or estimated and the zoom are figures of the foot.
2. *Words* (`gui_word.WordPanel`): the printed word enlarged, its status in the class colour, the word as it is in the text now, candidates (or
   what the OCR read), and all visible marks of the page as a list, with a switch for each class. *Write* replaces the word, saves the page like
   *Save* (`review/unit_edits.json`) and corrects the later same words (section 6). *Mark as correct* accepts a flagged word as it is
   (`review/ocr_decisions.json`) and goes on like *Next*. *Previous* / *Next* go through the visible marks in reading order; without a chosen word
   *Next* takes the first one to check, after the last mark the first open flag of the next page that has one.
   Enter = Write, Cmd/Ctrl+Enter = Mark as correct, Up / Down = Previous / Next, Esc = no word.
   After *Write* the word is green for a second (`gui_word.ONWARD`), then the next flagged word is shown, also on a later page; anything done
   meanwhile (typing, another word, another screen) keeps it from moving on. *Fraktur…* opens the primer, which follows the chosen word.
3. *Text of the page*: the review JSON in a `Text` widget with undo and a search (Cmd/Ctrl+F); **Save** (Cmd/Ctrl+S; validates, writes the edit,
   re-marks) and **Revert** stand at the top. *Claude Help!* shows its changes here, highlighted.

**Several pages at once** (0.163, `gui_sheet.PageSheet`; only *Render*): 2 × 2, 2 × 3 or 3 × 3 pages (rows × columns). A sheet starts at the page of the window or at
the left page of its spread (`spread_start`); with two columns left and right pages keep their sides (`_cells`, a cell can stay empty), with three the pages follow each other; no page is
left out between two sheets, one can come twice (`turn`). The pages are drawn one after the other in a thread, as long as `RenderWindow._gen` stays. The rebuilt pages are shown, or the scans with *Original*
(*Side by side* is off: too small). A click selects (`show_page`), a double click opens the page fitted to the window (`open_page`), as do *Fit*, *1:1* and +; wheel, arrows and
Page up / down go by a sheet. Nothing can be moved there (`MoveTab.active`). The grid is kept in the view of the project (`sheet`).
The place of a page has the size in which it is drawn (`RenderSession.page_size`, 0.168): with the page position `centered` that is the book's, not that of its scan.

**Zooming and moving a page picture** (0.142, `gui_zoom.PageZoom`; *Pages, Correct words, Scan settings, Render*): pinch zooms at the pointer, two
fingers move in both directions, a double tap with two fingers changes between near and the whole page; Ctrl/Cmd + wheel zooms at the pointer,
the wheel moves; in *Render* it turns the page when the page cannot move further that way, at its top or bottom or while all of it is shown (`turn`, 0.161, 0.162; the zoom stays, and notches are ignored until the new page is drawn; not two fingers on a touch pad, whose movement runs on). During a pinch the picture that is there is stretched; 0.14 s after the last movement it is drawn anew, sharp. Tk 8.6 knows
no pinch: on a Mac `gui_touch.py` adds `magnifyWithEvent:` and `smartMagnifyWithEvent:` to Tk's view class through the Objective-C runtime and
notes the exact distance of a scroll; these functions only write to a pipe, the work is done as an ordinary Tk event. When that fails (another Tk) the
wheel events remain. Windows sends a pinch as Ctrl + wheel.

**Correcting the translation by hand** (since 2026-11-19): *Format text block…* in the render window's Block tab opens the Polish of the
selected block in a window of its own (since 0.95, `gui_textblock.TextBlockWindow`; one per render window, it follows the selection and asks about an
unsaved text before another block or page is shown; Cmd/Ctrl+S or Cmd/Ctrl+Enter = Save text, Esc = Close). It is editable (Enter = a forced line break, kept only in a text corrected by hand, as are several spaces in a row spaces at the start of a line and empty lines, since 0.100; *Mark selection* Italic, Bold, Spaced, Sup, Centre, Plain, *Font* with the alternative fonts and *Heading size* H1-H8 - the marked words on their own line at the settings' *H1 … H8 ×* of the text size; H1-H4 of before 0.94 are H4-H7); *Translate* (shown instead of *Machine translation* while the unit has no translation, e.g. an illustration turned into text) sends this one unit to the model with the project's translation settings (`translate.py --only`); *Save text* stores it as a human correction (`review/text_edits.json`, `text_edits.py`) and lays the book out again,
*Machine translation* removes the correction. The German original is shown below it (read-only). A saved text is run through
the translation checks (punctuation, `<i>` markup); a problem is reported in the status line, the text is saved anyway. The
Page tab has a table of what the whole book is set with (0.125, `gui_widgets.FactTable`), counts the corrected blocks and lists corrections whose German changed since (*Show…*: their text, *Delete them*).
`render.py` gets the file too (*Render book…*). *Clear project data* counts it as review work (kept by default). *Mark selection* (since 2026-11-20) wraps the selected words in a markup tag - *Italic* `<i>`, *Bold* `<b>`,
*Spaced* `<sp>` (Sperrsatz), *Wide* `<sp2>` (letters far apart, as on title pages; 0.119), *Sup* `<sup>` (a note number), *Centre* `<c>` (on their own lines, centred) - or, with *Plain*, removes the tags inside the
selection; without a selection *Centre*, *Plain* and the heading sizes go for the whole text; *Save text* lays it out. The row *Font* (since 0.101) has *Alt font 1* `<f2>` (*Font B* before), *Alt font 2* `<f3>`, *Alt font 3* `<f4>` and *Default font*, which takes them off a selection, also in the middle of a longer marking, and leaves the other tags. The tags can also be typed. The alternative fonts are chosen in *Settings › Fonts*; blank they are Archivo Narrow Bold, Libre Bodoni Bold and Rum Raisin. The font fields list the bundled fonts by name (`typeset.LIBRARY`; *(default)* empties the field) and *…* takes a file; either is applied at once, with the other values of the tab, a typed value with *Apply*.

**Glossary** (since 2026-11-18, a screen since 0.141; `gui_glossary.py`; Project > *Glossary…*, `Cmd/Ctrl+Shift+G`): the central glossary
folder (shared by all books) with *Change…* / *Show*. *Only when it means* (0.113) is for a German word with a second meaning (`TRANSLATION.md`). Tab *Entries*: every row of the book's layer (`review/glossary.csv`) and
of the central files, searchable, filter by layer, rows hidden by an earlier definition in grey; *Add…*, *Edit…* (double-click),
*Delete*, *Promote to central*, *Import name list…*. Tab *Candidates*: the harvested names and terms the glossary lacks (German,
proposed Polish, kind, how often, other forms seen, units); *Accept → central*, *Accept → this book*, *Edit and accept…*, *Reject*
(several rows at once), *Collect candidates…* opens *Run translation* with "collect glossary candidates" ticked (`translate.py
--harvest`). See `TRANSLATION.md` → *One central glossary for all books*.

**Claude Help!** (since 0.66; `claude_page.py`, prompt `prompts/ocr_page.txt`): for pages the OCR read badly. The page image and
its paragraphs (boxes, current text) go to Claude through Claude Code; the texts come back as an unsaved change in the review JSON,
changed words highlighted. *Save* keeps them as human edits (`review/unit_edits.json`), *Revert* drops them. Only texts of
existing paragraphs change; print outside all paragraphs is listed in the status line.
Since 0.68 the page's open flags (uncertain and watch) are asked about too, each with its surroundings (`claude_page.flagged_words`).
Claude writes the word as printed and says whether every letter was legible; only a legible, identical reading confirms it
(`claude_page.judge`). *Save* then accepts the confirmed words (`"="` in `review/ocr_decisions.json`), unless the word was changed
meanwhile. The status line names the words that are still to check.

**Captions…** (since 2026-11-18; `gui_correction.CaptionDialog`, logic in the toolkit-free `caption_tools.py`): captions are the
worst-read text, and a caption may come out in pieces (several units). The dialog lists the page's caption units; for the selected
one it shows the caption's whole row enlarged (the letters between pieces are often what the OCR missed), the OCR text and an edit
field. *Read again* runs Tesseract on the caption strip alone (enlarged, one text line: `captions.read_strip`) and puts the result
in the field; *Join with next* appends the next caption piece's text and empties that unit (an empty unit is not translated and
nothing is drawn for it); *OCR text* restores; *Apply* writes the texts into the page's review JSON, which *Save* stores as usual
(`unit_edits.json`).

## 9. Modules

| File | Toolkit-free | Role |
|---|---|---|
| `project.py` | yes | project folder, `project.json`, parameter and translation-setting validation, `book_dir`, the `versio.py`, `ocrfix.py` and `translate.py` commands, atomic JSON writes |
| `envcheck.py` | yes | the environment check (also a terminal command) |
| `pageindex.py` | yes | `replay`, `UnitMap`, `DocIndex`: page rows, the three JSON views, marks with their lines |
| `macos/make_app.py`, `macos/launcher.c` | - | makes Versio.app; the starter loads Python into its own process (a started `python3.12` would be Python.app, with Python's name and icon) and runs `gui.py`; sets `PATH`, the log file and `VERSIO_APP` |
| `assets/Versio.icns` | - | the icon of Versio.app (`assets/make_icon.py`, needs `iconutil`) |
| `assets/versio_icon_busy.png` | - | the same with a stopwatch, while something is running (`gui_widgets.show_busy`; also for work of a window's thread, `run_async`, that takes over 0.8 s) |
| `assets/versio_icon.png` | - | the window / Dock icon (`assets/make_icon.py` draws it from the paths in `make_icon_font.py`, needs `fontTools` and `shapely`; `gui.set_app_icon`) |
| `glossary_store.py`, `glossary_harvest.py` | yes | the central glossary (user folder, project layer, rejections, import) and the harvest of candidates from a translation |
| `gui_glossary.py` | no | `GlossaryScreen` |
| `text_edits.py` | yes | human corrections of the translation, keyed by the German text, set over `translations.json` |
| `claude_areas.py` | yes | the areas of a page suggested by Claude: measuring the tilt, the question, drawing the rectangles to the print |
| `claude_page.py` | yes | a page read by Claude: what is sent, the checked answer, merging it into the paragraphs |
| `caption_tools.py` | yes | the caption helper of *Correct words*: caption units of a page, the enlarged row, read again, join, apply to the review JSON |
| `gui_demo.py` | yes | synthetic demo project (real stage 4 units, real `ocrfix.run`) |
| `gui.py` | no | main window, menu, page list, JSON tabs, recent projects |
| `workflow.py` | yes | the state of the five steps: done, next, waiting |
| `gui_dialogs.py` | no | new project, environment window, command dialog |
| `gui_settings.py` | no | `SettingsScreen`: all settings of the project; `summary`: a line of them for the run screens |
| `gui_prompt.py` | no | `PromptEditor`: the translation prompt and rules of one book (*Settings › Prompt*) |
| `gui_word.py` | no | `WordPanel`: correct the marked words of a page one after another |
| `font_sample.py` | yes | two long words cut from the scan for *Settings › Fonts*, and the same words in the fonts of the new edition (`in_fonts`): chosen at random, cut from the page at full size; `set_capitals` puts a word in capitals together from the first letters of other words, where a book (Fraktur) has none: whole letters only, of at least three prints the most typical one, only from words without a doubt in `ocr_words.json`, and no letter whose prints are of two shapes (misread) |
| `gui_primer.py` | no | `PrimerWindow`: the printed Fraktur letters beside *Correct words* |
| `primer.py` | yes | the letters (`assets/fraktur_letters.png`, `.json`), the notes on them, words set from them, words with a letter from the open book |
| `assets/fraktur_letters.png`, `.json` | - | single letters cut from three printed books, one height and one baseline, and STIX Two Math; made by `tools/fraktur_letters/collect.py` |
| `gui_zoom.py` | no | `PageZoom`: zoom and move the picture of a page, with fingers, wheel or buttons |
| `gui_touch.py` | no | macOS: pinch, double tap and exact scrolling of the touch pad for Tk 8.6 |
| `gui_correction.py` | no | `CorrectionScreen` (*Correct words*): page image with marks, word panel, review JSON; `compose_marks` needs only PIL |
| `forward.py` | yes | forward autocorrect: the later marks with the same word get a human's correction |
| `unit_edits.py` | no | the edit store: hash-tied edits, `apply_edits`, `validate_review` (also used by `ocrfix.py run --edits`) |
| `gui_run.py` | no | `ProcessScreen` (Start/Stop, live log); `RunScreen`: Run pipeline, mode `ocrfix`: Apply to text (stage 5 only); `TranslateScreen`: Run translation; `RenderRunWindow`: Render book |
| `render_session.py` | yes | the render preview: load, lay out, draw a page at any scale, block under a point, adjustments, book settings |
| `view_state.py` | yes | how the render window was left, per project |
| `gui_render.py` | no | the render window (page list, page view, Book / Page / Block tabs) |
| `gui_textblock.py` | no | the text window: the translation of one block, its formatting, the German original |
| `gui_widgets.py` | no | colours, `JsonView` (read-only JSON with colouring and search), `run_async`, helpers |
| `gui_rail.py`, `gui_icons.py` | no | the bar at the left; its icons as a font |
| `gui_screen.py` | no | `Screen`: a screen of the main window |
| `gui_projects.py` | no | `ProjectsScreen`: all projects, moving, clearing, looking at a finished one; `Work`: a window while something long is done |
| `projects.py` | yes | what is known of a project, moving its folders, clearing a finished one |
| `page_images.py` | yes | the page images in full resolution: removed when they can be made again, made again from the scans |
| `spending.py` | yes | what the requests to Claude cost, per project |
| `gui_recent.py` | no | the recent projects on the start page |
| `gui_foot.py` | no | the foot: figures, messages, progress, the logo |
| `progress.py` | yes | how far a program is, from the lines it logs |
| `gui_pages.py` | no | the picture of the selected page in the main window |
| `gui_theme.py` | no | the look: ttk theme with drawn controls, change of the colour scheme, `SchemePicker` |
| `gui_macos.py` | no | the title bar in the colour of the window (macOS) |

Tests: `test_project.py` (32), `test_envcheck.py` (14), `test_pageindex.py` (22), `test_gui_demo.py` (6), `test_render_session.py` (5),
`test_gui_smoke.py` (41) and `test_gui_render.py` (6; both need `tkinter` and a display, skipped otherwise, windows are kept withdrawn).
`gui.py --demo DIR` writes a synthetic translation too (`gui_demo.make_demo(..., translate=True)`), so the render window can be tried
without a real book.

## 10. Stages

| Stage | Content | State |
|---|---|---|
| **A** | this document; project and environment check; page list with counts; page JSON in three views; correction window as a shell; demo project; tests | **done** |
| **B** | word boxes: stage 2 keeps `words` per line, `docmodel.py` passes them on (document schema 1.1), `pageindex.line_box` maps a mark to word boxes, with the estimate as fallback; the demo gets words | **done** 2026-11-17 |
| **C** | the correction window: image with marks (**done**), prev/next page (**done**), JSON editor with validation and save to `review/unit_edits.json` (**done**), click a mark to find the word (**done**), find box in the editor (**done**), accept / replace / accept everywhere for a flag and accept-all on a page (**done**, `ocr_decisions.py`); next/previous mark (**done** 0.61); mark list (**done** 0.142); open: accept a candidate with one key, page status (todo / reviewed) | mostly done |
| **D** | `unit_edits.apply_edits` in `ocrfix.py run --edits` (**done**; staleness by hash; `versio.py --edits`, passed by the GUI); open: accept-a-candidate writes a `resolution` into `ocr_review.json`, the **Re-run OCR correction** button (**done** 2026-11-17: header button, Project menu, Cmd/Ctrl+Shift+O; the run window in mode `ocrfix` runs `project.ocrfix_command()` = `ocrfix.py run <book>/document.json [--aggressive] [--no-suggest] --edits … --decisions …`, seconds instead of a stage-4-onwards run; asks first when a correction window has unsaved changes) | partly done |
| **E** | run the pipeline from the GUI (**done** 2026-11-17: `gui_run.RunScreen`, `project.PipelineRun`; parameters edited in the window and saved to `project.json`, live log, Stop, `--resume`, reloads the result when done); open: progress per stage, backup of `ocr_review.json` before a destructive run | partly done |
| **F** | run the translation from the GUI (**done** 2026-11-18: translation settings in `project.json`, `TranslateScreen`, pages and dry run per run, stale-correction warning, summary in the header); open: translation review (German and Polish side by side, flags), anything the first real use shows is missing | started |
| **G** | render from the GUI (**done** 2026-11-18: render window with the rebuilt page beside the scan, checks, book settings, page and block adjustments, Render book with PDF; ADR-022); open: editing the translation of a block from the render window, a preview of one block's alternatives, keyboard shortcuts for the tabs | done |

Acceptance for stage B: on a project with words, every mark of the demo lands on the box of its word; on one without, the GUI
says the positions are estimated. For stage C: an edit made in the window is in `unit_edits.json`, in `document.corrected.json`,
survives `ocrfix.py run`, and the page re-marks itself.

## 11. Risks and open points

- **Threads and the garbage collector (found 2026-11-17).** A tkinter `Variable` or image finalised in a worker thread calls Tk from
  that thread and hangs the program. The main window disables the cyclic collector and collects from a timer in the main loop
  (`gc.disable()`, `_gc_tick`); page images are `gui_widgets.SafePhoto`. Never touch a widget, a Variable or an image from a thread
  (`run_async` does the work in the thread and the result in the main loop). Do not call `gc.enable()` elsewhere.

* **Tk on macOS.** Needs `py3NN-tkinter` from MacPorts and a Pillow with Tk. Tk draws images 1:1 in points (no Retina sharpness):
  fine for ~135 DPI working pages; for full-resolution pages the window will show a downscaled `image_full`. Check with
  `python envcheck.py`.
* **Large books.** `document.json` of a 300-page book is large; loading and indexing run in a thread (status line "Loading..."),
  but the whole index is held in memory. Measure on a real book before optimising.
* **Marks are as good as `ocrfix.py`.** A real word turned into another real word (`Sie` for `Die`) is not marked unless it is a
  `suspect`; the page image next to the JSON is the human's defence against exactly that.
* **Aggressive mode** makes many `auto` marks, some wrong (`Piasten` -> `Plasten`); the `auto` class shows the rule and cost so the
  doubtful ones can be looked at first.
* **Tests of the window** run only where a display exists (an `Xvfb` on a headless Linux machine).

## 12. Run it

```bash
cd src/versio
python envcheck.py                  # what is missing?
python gui.py --demo /tmp/demo      # synthetic project: no scans, no Tesseract needed
python gui.py /path/to/project      # a project made by File > New project
python -m pytest -q ../../tests
```

MacPorts: `sudo port install py312-tkinter` (replace 312 by your Python version), then `pip install Pillow` if `ImageTk` is missing.
