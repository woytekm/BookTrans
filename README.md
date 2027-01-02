# !Coded by AI  
This project aims for recreation of a pre war, public domain books with translation to another language in the process. 
Translated book should keep a look and feel of an original (font and layout wise).
I am focusing on a German pre war literature related to architecture and art history of Lower Silesia. 
Coded using Claude AI @2026

# Versio

*Versio*, Latin for a version or a translation, was called *BookTrans* before 0.145, and its files before 0.148. The repository on GitHub and the marks inside project
files (`booktrans-project`) keep the earlier name. Settings and a central glossary under the earlier name (`~/.booktrans_gui.json`,
`~/BookTrans/glossary`) are found and used.

A Python-based document reconstruction and translation project for historical books. The initial target is a pre-war German architecture book to be translated into Polish while retaining original illustrations, page composition and an approximate historical typographic character.

**Current status:** working prototype for one book. Layout analysis, OCR, the page-recreation model (`document.json`) and page reconstruction with fitted fonts work on the two supplied sample spreads (translated by hand). The translation script (`translate.py`, glossary-aware) works with LM Studio (tried once with Gemma 4 12B: too weak), the Claude Code CLI on your Claude subscription (`--provider claude-code`, not yet run with a real login) or the Anthropic API. The code is tuned to the sample scans and is not yet a general-purpose application. **New session? Read `docs/HANDOFF.md` first.**

## Current prototype

- `src/versio/stage1.py` — open-spread TIFF loading, gutter estimation, page splitting, per-page deskew, illustration detection and coarse text regions.
- `src/versio/deskew.py`, `illustrations.py`, `imgutil.py` — helpers for per-page skew/shear correction, geometric illustration detection (before OCR) and OCR crops.
- `src/versio/stage2.py` — OCR line extraction (padded, 2x upscaled crops), line classification, geometric caption model, page-level paragraph detection, JSON output and diagnostic overlay.
- `src/versio/stage3.py` — illustration objects, caption/line association and translation status.
- `src/versio/versio.py` — **one-command wrapper**: runs stages 1–4 on a TIFF and writes the result folder described below.
- `src/versio/docmodel.py` — builds the nested page model (`document.json`) and crops the figures.
- `src/versio/render.py` — **page assembly**: rebuilds each page from `document.json` plus a translations JSON (clean paper canvas, figures and page furniture pasted back, translated text typeset into the original blocks).
- `src/versio/contents.py` — tables of contents: recognised by their column of page numbers, read entry by entry.
- `src/versio/nonstandard.py`, `src/versio/listflow.py` — pages with a layout of their own: which kind they are, one or two columns, blocks of neighbouring pages; where entries go when the translation is longer.
- `src/versio/marks.py` — page numbers, printer's marks and rules (kept as image crops).
- `src/versio/stage4.py` — cross-page paragraph links, dehyphenation and translation units (`units.json`).
- `examples/` — representative JSON and diagnostic outputs from the Stage 2.1 experiments. These are examples, not golden test fixtures.
- `src/versio/gui.py` (+ `gui_*.py`, `project.py`, `envcheck.py`, `pageindex.py`) — **GUI** (Tkinter): projects, environment check, the list of processed pages with their OCR-correction marks and JSON; the correction of the marked words beside the page (`docs/GUI.md`).
- `docs/` — architecture, pipeline, data model, decisions and development status.

## Environment

Python 3.10+ is expected. The scripts are plain standalone files meant to be run from the source directory; no virtual environment or package install is needed. Install the modules listed in `requirements.txt` (numpy, opencv-python, Pillow, pytesseract; `pytest` for the tests) by hand. The GUI also needs `tkinter` (a system package: MacPorts `sudo port install py312-tkinter`, replace 312 by your Python version); `python src/versio/envcheck.py` reports what is missing.

Tesseract is an external system dependency. Install Tesseract and German language data (`deu`). With MacPorts:

```bash
sudo port install tesseract tesseract-deu
```

For books printed in Fraktur, download the Fraktur data once (18 MB, into `tessdata/`): `cd src/versio && python typeface.py fetch`. Run it again after an update: it downloads only what is missing.

## Running the current prototype

One command per TIFF (spread or single page):

```bash
cd src/versio
python versio.py /path/to/0001.tif -o /path/to/output
```

A whole book (several spreads, or a folder of TIFFs in name order) in one go:

```bash
python versio.py /scans/mybook/ -o output                  # -> output/mybook/  (one document.json for the book)
python versio.py 0001.tif 0002.tif 0003.tif -o output --name part1
python versio.py /scans/mybook/ -o output --resume         # skip spreads whose stages 1-3 already exist
python versio.py /scans/mybook/ -o output --redo 0010,12-14  # redo these spreads completely, keep the others
```

Pages are numbered consecutively, paragraphs cut at a spread boundary are joined into one translation unit, and the per-spread files are in `stages/<tiff name>/`. `--separate` gives one result folder per TIFF instead.

Translating the units (LM Studio running with a model loaded and its server started):

```bash
python translate.py output/mybook/document.json -o output/mybook/translations.json [--endpoint URL] [--model NAME] [--dry-run]
```

In the GUI: *Run translation…* (translation settings are kept in the project). Or on the command line through Claude Code with your Claude subscription (log in once with `claude` and `/login`; details in `docs/TRANSLATION.md`):

```bash
python translate.py output/mybook/document.json --provider claude-code [--model opus|sonnet] [--only u0001]
```

Rebuilding the pages with a translation (one command, or `render.py` separately):

```bash
python versio.py 0001.tif -o output --translations ../../examples/0001.pl.json
python render.py output/0001/document.json translations.json -o output/0001/render   # same, on its own
```

`render/` gets `page_NN_X.png` (full resolution when the scan was high-resolution), `compare.png` (original | reconstruction) and `report.json` (line counts, overflow warnings). The translations file maps each unit id of `document.json` to its Polish text. `prompts/translate_pl.txt` holds the translation prompt; `examples/0001.pl.json` is the translation of the first sample spread. The default font is Crimson Text (SIL OFL, in `fonts/`); `--font`, `--bold-font` and `--italic-font` take any serif TTFs with Polish letters (also accepted by `versio.py`). `pip install pyphen` enables Polish hyphenation.

**Font fitting.** The original's letter-spacing is wider than most book fonts', so the translation would set denser than the scan. By default (`--tracking auto`) the renderer fits the letter-spacing per block so the original lines, set in the new font, would be as wide as on the scan (capped at 0.12 em), with the size kept near the glyph height. `report.json` gives `tracking_em` and `lines_original` per unit. Manual controls: `--tracking EM` (0 = none), `--size-scale F`, `--word-space F`.

Useful options: `--layout spread|page|crop` (open book split at the gutter / one whole page / part of a page), `--scale auto|N` (how much larger than the sample scans the input is; auto measures the line pitch, so 600 DPI scans and crops are handled by analysing a downscaled working copy while OCR and figures use the full-resolution pixels), `--ocr-scale`, `--lang` (default `auto`: `deu`, or `deu_latf` for a book printed in Fraktur), `-v` (print every region and OCR line with its confidence). Progress with timings is printed to the terminal while it runs.

This creates `output/0001/` with `document.json` (nested model: pages → blocks → lines, layout, typography, figure links, translation units), `pages/` (deskewed page images; all coordinates refer to them), `figures/` (every illustration cropped to a PNG), with `--debug-images` `debug/` (overlays), and `stages/` (raw JSON of stages 1–4). With several inputs the result is one book folder (see above). The individual stages can still be run separately:

Stage 1:

```bash
python src/versio/stage1.py /path/to/open_spread.tif -o output/stage1
```

Stage 2:

```bash
python src/versio/stage2.py /path/to/open_spread.tif \
  --stage1-json output/stage1/page_structure.json \
  -o output/stage2
```

Check each script's `--help` output for available options. Stage 2 currently defaults to German Tesseract OCR (`deu`).

The GUI (stage A: projects, environment check, page list and JSON; try it without scans on a synthetic project):

```bash
cd src/versio
python envcheck.py
python gui.py --demo /tmp/demo
```

On macOS, make an application with its own icon (once; needs the command line tools, `xcode-select --install`):

```bash
python3.12 macos/make_app.py        # -> ~/Applications/Versio.app
```

It runs the program in this folder with that Python. Run it again after moving the folder or replacing Python. Variables set in
the shell, such as `ANTHROPIC_API_KEY`, do not reach an app started from the Finder.

## Development principles

1. Preserve source scans; never destructively modify them.
2. Preserve OCR lines as individual objects with their own geometry and text. Paragraphs and semantic regions are higher-level groupings that reference/contain those lines; they must not erase line-level data.
3. Keep geometric coordinates in a documented coordinate system. Stage 2 region coordinates are page-local pixels; page offsets locate pages in the original spread.
4. Keep detection, OCR, translation and rendering as separate pipeline stages.
5. Treat automatic classifications as hypotheses with reasons/confidence where possible. Human correction will be supported rather than pursuing brittle 100% automation.
6. Keep intermediate representations serializable and versioned.

## Versions

Versio versions are `0.<pull request number>` (0.50, 0.51, … 0.123): every pull request sets `__version__` in
`src/versio/version.py` to `0.<its number>` and heads its `CHANGELOG.md` entry `## 0.<number> — …`; a test checks
the two agree. `python src/versio/versio.py --version` prints it, and the GUI shows it in Help > About Versio.

## Project documentation

Start with `docs/HANDOFF.md` (what works, how to run it, repository map, open issues, roadmap). Then:

- `docs/TRANSLATION.md`: contract and design for the translation service (input units, output JSON, glossary and prompt rules).
- `docs/RENDERING.md`: page assembly, line breaking and font fitting.
- `src/versio/glossary.py`, `glossary_store.py`, `glossary_harvest.py`: German -> Polish place names and terms (lookup before translation, check after). The glossary used is **central, shared by all books** (default `~/Versio/glossary`, plus a per-project layer); `glossary/` in the repository only seeds it. See `docs/TRANSLATION.md`.
- `docs/PIPELINE.md`, `docs/DATA_MODEL.md`: stages and every JSON schema (including `document.json` and the translations/report files).
- `docs/GUI.md`: the GUI: decisions, project folder, page JSON views, windows, stages.
- `docs/DECISIONS.md`: durable decisions (ADR-001 ... ADR-018). `docs/DEVELOPMENT.md`: status log. `CHANGELOG.md`: what changed.

### Stage 3

`src/versio/stage3.py` classifies OCR lines as normal page text or
illustration-associated text and keeps illustration objects separate. Text
inside illustrations is currently preserved but excluded from translation and
reconstruction.

```bash
python src/versio/stage3.py output/stage2/page_structure_stage2.json \\
  --stage1-json output/stage1/page_structure.json \\
  -o output/stage3
```
