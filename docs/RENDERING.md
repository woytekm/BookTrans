# Rendering (`layout.py`, `render.py`, `typeset.py`)

Rebuilds each page from `document.json` and a translations JSON. All sizes below are in working pixels
of the page image unless stated; at high resolution everything is multiplied by the page's `scale` when
drawing, so the output has the full resolution of the scan.

```bash
python render.py document.json translations.json -o out [--pages 3,5-7] \
  [--font F --bold-font F --italic-font F] [--background paper|scan] [--resolution auto|work] \
  [--ink R,G,B] [--paragraph-indent EM] [--tracking auto|EM] [--size-scale F] [--word-space F] [--fitting both|spacing|size|overflow] \
  [--overrides review/render_overrides.json] [--figure-edits review/figure_edits.json] [--pdf [book.pdf]] [--pdf-dpi N]
```

`--pages` takes the document's page numbers (consecutive over the book, as in the GUI's page list), not the printed ones; no
match is an error. Writes `page_NNN_X.png`, `compare.png` (original | reconstruction; one `compare_page_NNN.png` per page
for more than 4 pages, written as each page is drawn), `layout.json` (the plan), `report.json`, and with `--pdf` one
PDF of the drawn pages.

## Two steps: plan, then draw (since 2026-11-18)

| Module | Role |
|---|---|
| `typeset.py` | fonts, pieces with break kinds, optimum-fit line breaking; no page model, no drawing |
| `layout.py` | `make_plan(doc, translations, fonts, settings)`: the **layout plan** of the whole book |
| `render.py` | `draw_page(doc, plan, page_index)`: one page drawn from the plan; `render()` = plan + draw + outputs; the CLI |

The layout always covers the whole book, because body text flows across pages; computing it is cheap
(about 0.06 s per page). Drawing is the expensive part (full-resolution canvases), and it is per page:
`--pages` draws only some pages, `draw_page` redraws one from a saved `layout.json` (the GUI will use this).

### The plan (`layout.json`, schema `booktrans.layout/1`)

```
{schema, settings, fonts: {regular, bold, italic: path}, ratios: {style: {cap, asc, box, desc}},
 pages: [{index, page, side,
          lines: [{unit, block, role, style, size, track, x, baseline, width, gap, hyphen,
                   words: [[text, width], ...], upper?, overflow?}],
          keep: [block_id],        # original pixels kept (untranslated text)
          dots: [{unit, block, r, at: [[x, y], ...]}],   # leaders of a table of contents, only when there are any
          wipe: [block_id],        # translated text blocks (wiped on a scan background)
          auto: {block_id: [dx, dy]},   # printed pieces that moved with a heading or the notes, only when there are any
          body: {slots, used, blank, size_px, tracking_em, size_factor, track_delta_em, delayed, breaks} | null}],
 added: [{after, source, page, side, like, number, lines}]}      # added pages (`added.py`)
```

`x`/`baseline` are where the line starts (anchor `ls`), `track` is letter-spacing in px per character,
`gap` the word space of a justified line, `words` the drawable words with their advance widths (pieces of a
hyphenated word joined). `report.json` is `plan.report`.

## Drawing

1. **Canvas.** `--background paper` (default): a clean canvas in the page's paper colour (estimated from the
   page when the document has none). `scan`: the scan itself with each translated text block wiped (local paper
   tone via dilate + blur, gain-matched to the surrounding tone), so shading and the gutter gradient survive.
2. **Figures and furniture.** Figures are pasted from `figures/` at their place. Graphics (page numbers,
   rules, printer's mark) are composited by multiplying the crop normalised by its own paper colour (noise
   threshold 0.06), so no grey patch is left. **Line drawings** (a figure crop that is over 80 % paper with few
   half-tones, `render.is_line_drawing`, measured against the page's paper colour) are composited the same way
   since 2026-11-18: before, each drawing pasted its own paper tone as a visible rectangle.
3. **Kept text.** Untranslated units, and text blocks without a unit that are not inside a figure (a figure
   crop already carries its labels), keep their original pixels. Before 2026-11-18 a text block without a unit
   vanished on a paper background.
4. **Lines** from the plan.

**Human text corrections** (since 2026-11-19; `text_edits.py`, `--text-edits review/text_edits.json`, passed by the project's
render command when the file exists). A human's corrected Polish for a block (render window, Block tab, *Format text block…*) is kept in
its own file, never in `translations.json`, so a new translation run cannot overwrite it. Each correction is the whole text of
the unit, keyed by a fingerprint of the **German it was translated from** (the translation's `source`, whitespace folded) -
not by the unit number, which changes when the pipeline runs again. The unit number and save time are stored only for a human
reading the file. A correction whose German no longer exists (OCR corrected, text changed) is *orphaned*: not applied, not
deleted, listed in the Page tab (*Show…*). Saving the machine text again removes the correction; every save keeps one backup
(`text_edits.json.bak`). When a new reading changes only a letter or two of the German, the edit goes along (`follow`, against
the `german` kept with it; same numbers, 96 % of the letters). Applied units carry `edited` and `pl_machine` in the plan's translation view.

**Pages kept as a picture** (scan settings, `type: picture`): `draw_page` returns the scan itself, with no ink cleaning, trimming or
centring, and such pages do not count for the page size of the `centered` position (`render.shown_as_scanned`).

**Page position** (since 2026-11-18; `--page-position`, project `render.page_position`, *Settings › Page and PDF*).
`original` (default): the content stays where it is on the scan, so left and right pages keep their different
margins (gutter / outer edge) and the scan's small shifts - right for a print edition. `centered`: every page gets the
book's median page size, its content is centred horizontally (by the text column if that is at least half as wide as
the content, else by the content box without scan noise) and its top is put at the book's median top
(`render.page_frame`), so pages no longer jump left / right and up / down - better for a PDF read on a screen. What is
drawn on the page is never moved over its edge. The page is drawn as usual and moved onto the new page; the GUI
preview and its outlines and clicks follow the shift.

**One scale for all pages** (0.124, `evenscale.py`). A scan with too few lines to measure (pictures, a title page) gets its
scale from the scan's resolution (`scale.py`), some 10 % off that of the text pages, and came out that much larger. Before
the layout such pages get the median scale of the measured ones, in memory: boxes, all `*_px` measures, page size and
`scale`; `document.json` stays as read. Only when that at least halves the difference in page height. A block keeps
`read_bbox`, its place as read, which is what `render_overrides.json` refers to.
Since 0.168 a *measured* scale is corrected, too, when it cannot be right (`mistaken`): more than 8 % off the book's, while the page has the
height of the others (within 3 %) with the book's scale. Small print with close lines, or widely spaced lines, was measured as another scale.

**Output resolution** (since 2026-11-18). Final pages are drawn at `--dpi` (default 300, `render.DEFAULT_OUTPUT_DPI`;
the project's `render.output_dpi`, *Output DPI* in *Settings › Page and PDF*): the scale is `dpi / WORK_DPI`, the
text is drawn at that size and the scan / figures are resampled to it, from the full-resolution scan when the document
has one. Before, a document without full-resolution pages was drawn at its working scale (~120-135 DPI), so small text
(captions) looked pixelated. `--resolution work` still draws at the working scale (quick); previews in the GUI draw at
the zoom on screen.

## Body text: one placement step (`flow.py`, since 0.116)

A page is a list of **items** in reading order: the paragraphs that start on it, and **blocks**, things with a height of their own
that stand between paragraphs (a heading with its ornament or rule, short texts printed side by side on one line, a printed piece that is
kept and stands alone). Every column is gone down once: each item follows the one above at the distance it was printed with, so a longer
paragraph moves what follows down and a shorter one lets it come up. What stands more than `SET_APART` (3) lines below the
text above it stays where it was printed (a signature at the foot, a date).

Pictures, captions, page numbers, notes and pieces beside them are **obstacles** (`Page._obstacles`): they stay, and the lines go round them
(text beside a picture) or past them. An obstacle moved by hand counts where it was put. A picture removed by hand and dropped scan noise do not count.

The lines of a paragraph stand on an even grid with the distance it was printed with; smaller type has proportionally closer lines. The edges are
those of the block's **column**: blocks are grouped by horizontal overlap; with one group the page's measured justified edges
(`layout.columns`) are used, otherwise the median left edge and the maximum right edge of the group's multi-line blocks.

**When a page is too full** these are weighed against each other, by cost: a little smaller type or closer letters (`PAGE_FIT`); up to `MORE_LINES`
(2.2) lines below the printed foot, where the sheet is free; the spaces between paragraphs and headings half as large (`CLOSER`); going
on on the next page. The last lines of a paragraph that ended on its page in print do not go to the next one alone: at least `REST_MIN` (3) do,
and up to `SHORT_REST` (5) lines cost extra (`COST_REST`), so they are kept on their page when something else will do.

**Added pages** (`added.py`; setting `added_pages`). Text may go on on the next page only where the original does it, or where the next page
starts with running text (`Flow._goes_on`). Before a heading, a chapter that begins on the next page, a page with only a picture, the end of the section or of the
book, what has no place goes on a page of its own that follows in the book: same paper, size and margins as the nearest well filled page, and the
**same page number** as the page the text comes from, with a plus sign after it (`added._plus`, since 0.133: *208+*). `book` (default): a book of spreads gets a whole spread, its text on the left page (the right one stays empty
unless the left one is full), so that left and right pages stay left and right. Is the right page beside a too full left one empty in the original
(`added.empty_right`: nothing on it but scan noise), the text goes there first (0.134): that sheet has `instead`, the index of the empty page, and is drawn by `draw_page` and saved under its name; a book of single pages gets a page. `page`: always one page. `none`: as before, below
the text of the page (flagged `overflow`). When a text before a heading has no room, the heading and what follows it go along. A paragraph that went on on the next
page in print still does. The pages of the document keep their numbers and places, the added ones are listed in `plan['added']`; files are named
`page_012_L_added1.png`, and the PDF has them in their place.

**Notes** belong to the paragraph with their mark: a fit that would send the mark to the next page while the note stays costs `COST_NOTE`, and a note
goes to the added page with its mark (`footnotes.mark_of`, `marks_in`; only where the mark is found exactly once in the text of the page). All notes of a book have one size, as the captions have.

A few lines right under a picture that begin like a caption ("Abb. 12"), or a line or two under a picture on a page without other text, are set as captions
(`layout.with_captions`), not as text that could go on on the next page.

Untranslated body paragraphs keep their pixels.

**Robustness against OCR region errors** (found on the first real book, 14 pages, 2026-11-18):

- *Scan noise read as text* (`layout.is_noise`: fewer than 2 letters, or narrower than 2.5 glyphs with fewer than 4; never an area marked by hand in which something was read, 0.128):
  `|` and `N` at the page edges, a page number or figure number read as a paragraph. Never typeset and never part of a
  unit's flow; outside the text column it is dropped (plan `dropped`), inside it its pixels are kept. A unit that stage 4
  joined to such a block (noise at the foot of a page + the real paragraph on the next) starts at its real text.
- *The edge of the scan read as text* (`layout.off_paper`, 0.129): a block that stage 4 excluded (`noise`, `unreadable`), within 8 % of an edge of the
  page, with more than half of its area darker than 0.45 of the paper. Measured on the page image: such strips have 63 to 82 % dark area,
  print and dirt at most 31 %. Dropped (plan `dropped`), and not part of the box a centred page is placed by.
- *Stray marks read as lines* (`_junk_line`: shorter than 12 % of the column, at most 2 letters; e.g. `)`, `Ef`, `5`
  from margin marks) do not count, and the line pitch is measured from the real lines (median distance between
  consecutive real lines; a block's pitch more than 15 % off the page's is replaced), since such marks halve the
  measured pitch.
- *Overlapping blocks* (an OCR region read twice): lines closer than half a line are one.
- *Body text classified as a caption* (`looks_like_body`: a caption, footnote or byline of 4 lines or more at body size,
  e.g. a whole page under a plate) is set as body text (report `reclassified`). Not when it begins like a caption (`captions.begins`: *Abb. 25*,
  *52 LEOBSCHÜTZ*) or is smaller than 0.85 of the *book's* text (`layout.book_size`, 0.127): on a page of pictures the caption is itself the size of
  the page's text, and one of four lines let the running text flow into its place.
- A paragraph block narrower than 30 % of the text column (a note beside it) is a fixed frame, not body text.
- *Footnotes classified as paragraphs* (`with_notes`, `footnotes.first_note`: a note mark, at least 1.25 lines below the text, lines closer than
  0.95 of the text's, nothing but such lines down to the page number; a single line must have smaller letters) are footnotes
  (report `notes_found`), also those of many lines. Only blocks of their own: a note joined with the text above needs a new reading, where
  stage 2 (`mark_foot_notes`) applies the same rule.

### Lines with their letters far apart (since 0.119)

A block with `spaced` gets half of its printed letter-spacing (`layout.printed_spacing`, `SPACED_PART`), less where the translation does not
fit its frame. A `tracking_em` set by hand, or a `<sp>`/`<sp2>` tag in the text, replaces it.

### Text that runs up or down the page (`vertical.py`, since 0.126)

A block with `turn` is never part of the flow. It is laid out as a fixed frame on the page turned so that its text is level
(`layout._turned_unit`), with the figures there turned too, and its lines are turned back: `x`, `baseline` is the point of the page where a line
starts, and the line has `turn`. So moves by hand need nothing special, and *max width* is the length of the lines. `layout.line_box`
gives the upright box for the checks; `render.draw_line` draws the line level and turns it. One line is centred on the printed one, more keep the printed
flush side, a list is flush left. Without a translation the pixels of the scan stay.

### Large first letters (`first_letter.py`, since 0.118)

A paragraph whose block has `initial`, or whose `first_line` asks for it, begins with a large letter: a line of its own in the plan
(`initial: true`), on the baseline of the last line beside it. *Dropped*: from the capitals of the first line down to that baseline; the
lines beside it are narrower. *Raised*: as high as printed (x the page's size factor; by hand 3 capitals), the first line begins behind it, and
it gets its room under the text above. Heights are those of a capital without its accent, so *Ś* and *Ż* reach higher. An opening
quotation mark goes with the letter; a text that begins with anything else is set as usual. The page never ends beside the letter. A
paragraph with a frame of its own keeps the letter when it is set to the left.

## Body text: flow kept in step with the pages

Before, size and letter-spacing were chosen once for the book and the text flowed freely: in a book, a few
percent of difference in length piled up page after page, paragraphs drifted away from their pages and
figures, and the shrink step only looked at the book's total line count.

Now a paragraph **never starts before the page it started on in the original**, and the fit is chosen
**per page**:

- The book has one base size (the median width-calibrated size of all body blocks, see below) and one base
  letter-spacing.
- For every page, candidates (`PAGE_FIT`) vary the size (0.90 ... 1.03 x) and the letter-spacing
  (+-0.02 em), each with a visual cost (letter-spacing is cheaper than size, smaller cheaper than larger).
- A candidate fills the page with the rest of the paragraph from the page before and the paragraphs
  that may start here. Its cost: visual cost + 1000 per paragraph that started here in the original but
  would start later + 25 per empty line at the foot + 40 per orphan/widow avoided + 12 per line carried to the
  next page beyond what the original carried + 500 per line beyond the last page + a change cost (300 per unit
  of size factor, 400 per em of letter-spacing that differs from the page before, so facing pages match).
- The choice looks one page ahead: a candidate is judged by its own cost plus the best cost of the next page
  after it. Candidates are tried in order of visual cost and the search stops when no later one can win.
- Spaces typed by a human (since 0.100, `typeset.keep_spaces`, edited texts only): of several in a row the first is the word space, which
  justification stretches; the others, and those at the start of a line, have a fixed width and vanish at the end of a line
- Empty lines typed by a human (since 0.100, `typeset.keep_blank_lines`) are lines of their own that take a line and are not drawn;
  a page neither ends nor begins with one of a paragraph that goes on. A heading in a fixed frame gets a line more for each typed new line, and the body
  text under it starts lower (`floors`, as for captions); empty lines at the end of a caption, footnote, contents entry or title page text are dropped
- A paragraph that does not fit is split at a line break; the rest is typeset again with the next page's fit
  (no indent). Orphan: a paragraph's first line alone at the foot moves to the next page. Widow: its last line
  alone at the head of the next page takes one more line with it.
- When even the smallest fit cannot hold the page, the remaining paragraphs move to the next page (warning
  "started here in the original start on a later page"); the next page is back in step as soon as it can be.
  A page whose paragraphs are shorter in Polish keeps empty lines at its foot (warning when more than one)
  rather than pulling the next page's paragraph back.

### Which paragraphs are headings (since 0.112)

Stage 2 knows headings in capitals only. `layout.with_headings` gives the role `heading` to two more kinds of paragraph, on a
copy of the document (stages 1 to 4 and the translation stay as they are): a single line in the middle of the column with
letters at least `HEADING_SIZE` (1.4) × the text's (`printed_heading`), and a text marked `<h1>` to `<h8>` from end to end by hand
(`whole_heading`). Not on contents pages, on pages without running text, for a text of several blocks or a type set by hand.
They are fixed frames and part the text into sections. A level set by hand is × the size of the running text; such a heading may
take the width of the column and more lines, and pushes what is below it down. Heading words inside a longer
paragraph are lines of the flow.

### Headings between two texts

A heading follows the text above it like everything else, with at least `KEEP_WITH` (2) lines of text under it. It stays when a picture or a caption stands beside it.
Not a heading in this sense (`Flow.heads`): a figure number under a picture, a run-in heading beside its text, a heading inside a paragraph
that goes on after it, a heading across several columns with text above it. A heading printed above text that goes on from the page before (a title under
a picture) stays above it, and the text starts below it where it was printed (`Page._ahead`, 0.160).

`section_end` (*Text ends on this page*, set by hand) is for a chapter end that the next page does not show.

**What a page may change** (`--fitting`, setting `fitting`, area *Fitting*; `layout.page_fits`; since 0.132): `both` (default, `PAGE_FIT`), `spacing` (`PAGE_CLOSER`:
size 1.0, down to -0.04 em), `size` (`PAGE_SHRINK`: 1.0 ... 0.94, only smaller; `--no-page-fit` and the old `page_fit: False` mean this) or `overflow` (neither). With a
fixed `--tracking` only the size varies.

With `overflow` (and added pages) `Flow.flowing` is set, and headings go on on the next page like the text: a page that cannot hold a heading with `KEEP_WITH`
lines hands it and all that follows it on (`_queue`: a carry with a `queue`), and the lines of the heading are taken off their page (`_take`). Not a heading with an ornament or a kept
piece of the scan, nor a text with a frame of its own (`_can_move`): then the rest goes on an added page, as in the other modes. No room is kept for headings further down. A left page always goes on on the right page of its
spread, also when that begins with a heading, because an added spread is bound after the right page. No `drift` checks in this mode: text is meant to move on.
Measured on Denkmäler (213 pages): `both` sets 24 pages smaller; `overflow` none, with 3 added spreads.

Measured on a synthetic 60-page book (paragraphs 0.90-1.08 x the original length): no paragraph off its
page, 7 empty slots in 2300, most pages at the base size; 3.5 s for the layout. On the first real book (14 pages,
74 units, Claude translation): every page at the base size except the broken page 62 (0.97), letter-spacing within
+-0.02 em, 4 empty slots, one paragraph pushed (page 62, where stage 2 lost lines); 8 s for layout, ink and drawing.

## In the GUI

*Render pages…* opens the render window (`gui_render.py`, `GUI.md` section 8): the rebuilt page beside the scan, the checks,
book settings and page / block adjustments, each saved at once and the book laid out again (in the GUI process, ADR-022);
*Render book…* runs this program. `render_session.RenderSession` is the toolkit-free part (also usable from a script).
`draw_page(..., scale=S)` draws a page at any scale (the preview at the zoom on screen).

## Settings and human adjustments

**Book settings** are the CLI options; in a GUI project they live in `project.json` → `render` (schema 1.2, `project.DEFAULT_RENDER`:
`background`, `resolution`, `font_set`, `font`/`bold_font`/`italic_font` (relative to the project), `tracking` (`auto` or em), `size_scale`,
`word_space`, `paragraph_indent`, `fitting`, `ink`), validated by `project.check_render`; `Project.render_command(pages, resolution)`
builds the `render.py` call → `<project>/render/` (outside `pipeline/`).

**Adjustments** (`render_overrides.py`, `--overrides FILE`; in a project `review/render_overrides.json`) are for what the automatic
layout gets wrong:

| for | keys |
|---|---|
| a text block | `size_scale` (x fitted size), `tracking_em` (fixed), `word_space`, `anchor` (`left`/`right`/`center`), `max_width` (x frame width: the one width tried, instead of the 1.0-1.3 candidates and the neighbour limit, up to 2 % from the edge of the sheet; before 0.165 only the widest allowed), `max_height` (x the printed lines: how many the frame has room for; 0.111). A paragraph of body text with one of these is set by `_framed_unit`, see below |
| a paragraph of body text | `first_line`: `indent` / `flush`; else the book's indent, or none where the original has none (two lines or more, the first near the edge of the column and not right of the others; `paragraph_indent`, 0.109) |
| | also `letter raised`, `letter 2 lines` … `letter 4 lines`: a large first letter (*Large first letters*, above) |
| any text block | `keep_original`: keep the scan's pixels (the whole unit, also on other pages) |
| a page (body text) | `size_factor`, `track_delta_em`: replace the automatic per-page fit |
| any block, also illustrations and printed marks | `dx`, `dy`: moved by hand, working px |
| a page (its running text without a block there: the end of a paragraph from the page before) | `body_dx`, `body_dy`: moved by hand |

**A paragraph in a frame of its own** (0.110, `layout._framed_unit`): the flow places stand-in lines for it, as many as its height takes
(`Flow._room`), so the text around it, the headings and the page fit all reckon with it; afterwards its own lines replace them. Its size and
letter-spacing are those the page got, times what was set by hand. The last run on a page may use the free room down to the next line, picture or heading; when
that is not enough the lines come closer, then the type gets smaller (never when the size was set by hand).

**A higher block** (0.111, `max_height`): what is below moves down as far as the sheet is free: to the next picture, footnote or kept text,
where a human moved them, or 97 % of the sheet. A paragraph on one page stays inside its area (`asked` lines); one that crosses pages just gets
more lines. Headings and captions grow in `_fixed_unit` and push the text below them (`pushes`). `report['units'][…]['area']` is the box the
window outlines; `RenderSession.stopped` says what keeps a block from getting the lines or the size asked for, and how far below it stands.

**When a page is read again** (0.116, `render_overrides.remember` / `carry`): every adjustment keeps the text and place of its block (`was`). When the OCR text or the id
of the block changes, the adjustment goes to the block with nearly the same text (`ALIKE`) at nearly the same place (`NEAR`) of the same page, a picture's by its
place; not where two would do. The window keeps a dated copy of the file first; what finds no block stays in the file and is named, as before.

**Moves** (0.104, `moves.py`): `moves.place` shifts the lines, dots, pictures and kept pixels of the finished plan, and can
be called again with other moves for the same plan, so a move shows at once. The running text goes round the new place of a picture, caption or note with the next layout
(0.116); the window makes one when the moving has stopped for a moment (`RenderSession.text_waits`). `plan['pages'][i]['moved']` = `{block or 'body': [dx, dy]}`; a
page number follows its contents entry (`number_owners`; `refs`: numbers of entries with more lines than printed). On a `scan`
background the old place of a picture is wiped. A picture has no text for `base`, so its entry keeps its place in the original (`at`): found more than `MOVED_FAR` px
away, it is another picture and the entry is stale. Of running text the lines on the block's own page move (`flow_owners`, 0.107; until then a page's
running text was one piece, and `body_dx`/`body_dy` moved all of it).

Each entry carries `base`, a hash of the OCR text it was made for (block: its line texts; page: its text blocks). Pages are keyed by
`source_tiff#page_in_spread` (or `page N`). An entry whose block or page is gone or whose text changed is *stale*: not applied and named
as a warning. Fixed frames with adjustments have `adjusted: [keys]` in `report.json`; units kept by hand are in `kept_by_hand`.

## Checks (`report.json`: `checks`, `check_summary`)

`layout.check_plan(doc, plan)` looks at every planned line (ink box = ascender to descender, x to x + width):

| kind | meaning |
|---|---|
| `collision` | a line over a figure, a graphic, kept (untranslated) text, the lines of another block (x-height band only, so ascenders and descenders of neighbours may interleave), or off the page; also a warning |
| `overflow` | lines outside their frame (a fixed frame that could not hold its text), or below the text with `added_pages: none` |
| `drift` | a body paragraph starts on a later page than in the original (not with `fitting: overflow`) |
| `blank` | empty lines at the foot of a page |
| `caption` | a picture without a caption, a caption without its number, or a picture number found nowhere in the book (`picture_numbers.findings`, 0.127); also a warning |
| `note` | a footnote whose number was not found in the text, a number without its note, or a number whose place is not certain (`note_match.checks`, 0.130); gone when the number is put in by hand |
| `loose` / `tight` | a justified line with word space beyond 1.6x / below 0.8x natural |

Each entry: `page`, `kind`, `unit`, `block`, `with` (the block or `page` it hits), `detail`. `check_summary`
counts the kinds per page (the GUI will show them in its page list). The CLI prints the totals.

## Line breaking

Optimum-fit dynamic programme (Knuth-Plass style) with justification: word space stretches within
0.75-2.0x natural (a relaxed 0.5-4.0 fallback, then greedy as last resort); hyphenation penalty 35,
per-line cost 8; a last line longer than 0.92 of the width costs +150 in justified mode (it would read as
a paragraph that ends exactly at the margin). Line widths may differ per line (slots). Polish hyphenation uses
`pyphen` (`pl_PL`) when installed. One-letter Polish words (a i o u w z) are glued to the next word so no line
ends with them. Piece widths use cumulative-prefix kerning so split words keep their kerning; they are measured
once per text at a reference size (800 px) and scaled, since the layout tries many sizes of a paragraph.

## Font size and font fitting

The original is a light, widely letter-spaced Antiqua; Crimson Text is denser and darker at the same
glyph height. Language length is not the cause of an underfilled page (Polish is about 3 % shorter
than German), the typeface is. Measured on spread 1: the size that reproduces the original line widths
is 20.3 px but the glyph height implies 16.2 px; filling the widths at the glyph-height size needs about
0.10 em of letter-spacing.

Automatic fitting (`--tracking auto`, default):

- **Size** = the width-calibrated size (the size at which the *original* text would set at the original
  line widths, justified non-last lines weighted 0.95), clamped to 0.85 ... 1.04x the height-based size
  (`FIT_UP`). Uppercase blocks clamp to 0.7 ... 1.15x.
- **Tracking** = `fit_track()`: the median over the original lines of (original width - natural width)
  / (characters - 1), clamped to 0 ... 0.12 em (`FIT_MAX_EM`).
- Body text: base size and tracking for the whole book (median over its blocks), then the per-page fit above.
  Fixed frames fit per block.

## Fixed frames

Headings, captions, bylines and footnotes are set inside their original block: anchored left, right or
centre as the original, uppercase blocks letter-spaced, baselines on the block's (regularised) line tops.
Candidate widths up to 1.3x the frame width are allowed, but never into a neighbouring block on the same rows
and never beyond the column; reduce tracking then size (down to 0.82) until every line fits. Headings and captions
are never hyphenated (`typeset(..., hyphenate=False)`). Nor are the texts of a title page with one or two lines (`title`), whatever their
role (0.165): when no size holds the whole words they take the free room around them (`_sized_unit`), and only then are words divided.

*Left edge of footnotes* (`footnotes.flush`, 0.131, before the text is placed): the notes of a page (with a note mark, or cut out as notes by
stage 4) that start less than `INDENT` letter heights from the left edge of their column, or of the note furthest left, get that edge and are
set to the left; the printed indent of the first line is not kept.

*Kept pieces of the scan* (page numbers read as text, texts without a translation): on the paper background only their ink is drawn
(`render._on_paper`, `_ink_only`, 0.131), not their paper; a box that cuts through a sign is widened to the whole sign (`_whole_signs`).
Inside a picture, or where the piece itself is dark, the pixels are pasted as they are.

*Space above footnotes* (`footnotes.make_space`, after the text is placed, before the moves by hand): from the last line of a column to
the first note there are at least 1.5 line pitches of the text (`SPACE`), half a line more than normal. Notes that are closer move down
together, up to 0.3 lines above what stands below them (the page number) or 97 % of the sheet. Nothing else moves, so on a full page the space is
smaller. Left alone: notes moved by hand or under a heading (*Literature*), text set below the first note, and a "note" that is the rest of the last sentence (`goes_on`).

### Tables of contents (since 0.69)

- An entry may grow to the right up to the page numbers (never into the author or title beside it). With fewer lines than
  printed, the last line stays on the row of its number.
- **The form comes first** (since 0.178): an entry is made at most 6 % smaller (`ENTRY_SHRINK`) to save a line; then it gets more lines, in
  the printed size and a row apart (between lines printed far apart, closer: `ENTRY_LEADING`). How much lower it ends is `grown`.
- **What stands below moves** (`listflow.py`): whole rows with title, author, dots and number. Neighbouring contents pages are one block (`nonstandard.runs`): they share
  type sizes, and rows go into the free space of the column (to 93 % of the sheet, above a page number; then wider gaps give way, to 60 %, then the distance of all rows, to 94 %; nothing goes up past a picture), to the top of the
  next column, of the next page of the block, and at its end to added pages with the same columns. A title between entries is not left alone at the foot.
  Columns where all fits are untouched. A row moved by hand counts where it was put.
  In the plan: `pages[].refs` (numbers moved down), `pages[].away` (numbers that left the page), `marks` (`[{page, block, at}]`, where they are drawn; also in `added[]`, which has `dots`, too).
- `entry_bases`: the entries of a page are grouped by fitted size (a new group where it jumps by 15 %); each group shares its
  median size and tracking. An entry that does not fit is still made smaller on its own.
- `_leader`: dots from the end of the text to the number, on a grid shared by the page, at the original distance. An entry printed
  without dots gets them when there is room for four and the page's other entries have them. In the plan: `pages[].dots`
  (`unit`, `block`, `r`, `at: [[x, y], ...]`). On a scan background the lines and the old dots are wiped one by one.

### Captions (since 2026-11-18)

- **One size.** `caption_bases`: all captions whose glyph height is within 0.7-1.6x the book's median caption form one
  group (OCR heights scatter with accents and fragments); each gets the group's median fitted size and letter-spacing.
  Captions of one page then all share the smallest size any of them needs (a dry run first; a capped caption does not
  shrink below the page's size, it takes extra lines instead).
- **Room.** `caption_geometry`: the caption's figure (`figure_ids`, else the nearest figure above / beside), its
  alignment to it (beside: flush towards the picture; under: centred when centred on it, flush right / left when
  flush), how far it may reach (neighbours on the same rows, the page content; under a figure first only the
  picture's width) and how many extra lines fit in the free space below (or above, for a caption beside its picture
  and level with its foot).
- **Leading.** A caption set smaller than its original glyphs closes its line pitch in proportion (pitch x size /
  original size), and its lines are laid on a new even grid when their number or pitch changes; the free space it may
  take (down to about a glyph height above the next block) is counted at that pitch. Before, extra lines kept the
  original pitch and a long caption ran into the paragraph below (page 52, `59 POLICE. PIERŚCIEŃ TRZONU KOLUMNY`).
- **Gap to the text below** (since 2026-11-20): a caption growing down keeps `CAPTION_KEEP_GAP` (60 %) of the printed
  gap to the next block, at least a glyph height; down to a glyph height alone, a long caption read as part of the
  paragraph under it. When it still does not fit (a narrow column at the page edge, words almost a line wide, no
  hyphenation) and a body paragraph is below, it takes up to `CAPTION_PUSH_LINES` (2) of that paragraph's lines
  instead of overflowing: captions are laid out before the body flow, and the caption's ink bottom plus the kept gap
  becomes a floor (`floors`), so the text starts lower and the
  page's flow absorbs the line(s). It no longer pulls the page's shared caption size down either (page 52: the five
  captions of the row went back to the book's caption size).
- **Gap to the picture** (since 2026-11-19, `layout._keep_clear_of_figure`): at least half the caption size of paper
  between a caption and the picture above (or below) it - printed captions often sit a pixel or two from the picture,
  and the set caption, with full capitals, touched it. The caption moves away from the picture only as far as the free
  space on its other side allows (never into the text); captions beside a picture keep their horizontal gap from
  `caption_geometry`.
- **Order of tries**: the original number of lines at the base size down to 90 % (first within the picture's width,
  then the content width), then the extra lines, then the usual shrink ladder.
- An emptied unit (a human joined its text into another caption) is neither drawn nor kept (`report.emptied`).

Manual control: `--tracking EM` fixes letter-spacing (`0` reproduces the pre-fitting look and the old
15 % size clamp), `--size-scale` multiplies the size, `--word-space` multiplies the natural word space.
`--font`, `--bold-font`, `--italic-font` take any serif TTFs with Polish letters (ą ć ę ł ń ó ś ź ż);
the default is bundled Crimson Text.

`report.json`: per unit `lines`, `lines_original`, `size_px`, `tracking_px`, `tracking_em`, and for body units
`hyphenated_lines`, `starts_on_page`, `original_page`, for fixed frames `capacity`, `shrink`; per page
`body_lines_used`, `body_lines_capacity`, `blank`, `size_px`, `tracking_em`, `delayed`; plus `warnings`.

## Ink and fonts

**Ink** (`--ink auto`, default; project `render.ink` = `auto`; `typecolour.match_ink`): the *hue* is the median
colour of the scan's ink pixels (darker than 0.6 x paper) in a few large body paragraphs; the *shade* (between black
and that hue) is the one at which those paragraphs, set in the chosen font with the renderer's fit, are exactly as
dark as on the scan (mean ink coverage, noise floor 0.08; solved from one coverage mask per paragraph). So a lighter
font gets a darker ink and a heavier one a lighter ink. The scanner clips stroke cores to black, so "the darkest
pixels" is not the ink colour (that first attempt gave 13,2,2). `report.json`: `ink`, `ink_match` (`darkness_scan`,
`darkness_set`, `hue`, `k`; a `note` when the font is too light even in black). On the first real book with Crimson
Text: hue (107, 90, 78), shade 0.12 -> ink (13, 11, 10): Crimson Text needs nearly black to carry as much ink as the
print. The ink is also stored in `layout.json`, so `draw_page` from a saved plan uses it.

**Default font** (owner's decision 2026-11-18: Crimson Text Regular, configurable): named in **`config/fonts.json`**
(`regular`, optional `bold`, `italic`; paths relative to the repository, absolute or `~`; `path@weight` for a variable
font). `VERSIO_FONTS=/path/to/other.json` points to another file (paths relative to that file). Used whenever no
font is given: `render.py` / `versio.py` without `--font`, a project whose `render.font` is empty, `fontcheck.py`'s
reference. `python envcheck.py` checks that its files exist. Precedence: `--font` / project `render.font` >
`$VERSIO_FONTS` > `config/fonts.json` > built-in Crimson Text.

Since 0.69 the file has a second set, `fraktur` (Grenze Gotisch, weights 350 / 550, 450 in place of an italic, which it lacks).
`typeset.font_set` chooses the set: `--font-set` / project `render.font_set` `antiqua` or `fraktur`, or `auto` (default): by
`typeface` in `document.json`. A file without a `fraktur` set gives its ordinary font for both.

**Fonts.** `--font` takes a TTF/OTF or `path@weight` for a variable font (`CrimsonPro[wght].ttf@300`). Without
`--bold-font` / `--italic-font` the siblings of the regular file are used (`X-Light.ttf` -> `X-LightItalic.ttf`,
`X-SemiBold.ttf`; a variable font: its `-Italic[...]` file, bold = weight + 300), else the regular font: nothing is
mixed in from another family (before, any `--font` got Crimson Text's bold and italic). Bundled: Crimson Text
(Regular, SemiBold, Italic) and, since 2026-11-18, **Crimson Pro** (Light, LightItalic, Regular, Italic, SemiBold;
static instances of the OFL variable font), its lighter successor. Since 0.98 also, from github.com/google/fonts: **Old Standard** (book
printing around 1900), **Libre Bodoni**, **Besley** (a Clarendon), **Archivo Narrow** (narrow sans-serif) and **Abril Fatface** (title pages), since 0.99 **Rum Raisin** (narrow, rounded, for titles), since 0.108 **Besley Condensed Bold** (narrow slab serif for headings, from github.com/indestructible-type/Besley); licences in
`fonts/OFL-*.txt`. `typeset.LIBRARY` names them, by kind (regular, bold, italic); a font option or setting may be such a name instead of a file.

**Choosing a font: `fontcheck.py`.**

```bash
python fontcheck.py output/book/document.json [-o DIR] [--pages 50-53] [--blocks 6] \
    --candidate "Spectral Light=~/fonts/Spectral-Light.ttf" --candidate "Vollkorn=~/fonts/Vollkorn[wght].ttf@400"
```

For a few large body paragraphs it sets the *original German text* into the *original line boxes* with the
renderer's own size and letter-spacing fit, in black, next to the scan (`specimen_<block>.png`, 2x), and
measures per candidate (`fontcheck.json`, table on stderr):

| metric | meaning (1.0 = like the scan) |
|---|---|
| `width` | size that reproduces the original line widths / size that reproduces the scan's ascender height; > 1: the font is narrower (gets letter-spacing or a larger size) |
| `x_height` | font x-height / ascender over the scan's (both scan values measured from the ink profile of each line, not from the OCR glyph height) |
| `darkness` | mean ink coverage of the paragraph set in *black* / the scan's (noise floor 0.08); must be >= 1 (`--ink auto` then lightens the ink); < 1: too thin even in black; far above 1: heavier strokes, greyish when lightened |
| `tracking` | the fitted letter-spacing in em |
| `score` | 3 abs(ln width) + 3 abs(ln x_height) + (2 below 1, 0.7 above) abs(ln darkness); lower is better |

Checked on synthetic scans set in a known font: that font ranks first with width, x-height and darkness within a
few percent of 1. The original book's face is a light, wide, low-contrast Antiqua with a large x-height and a `ch`
ligature; none of the bundled fonts is that, so try candidates on the real 600 DPI scans. The scoring is the basis
for an automatic choice later (roadmap).

## Emphasis inside a paragraph

A translation may mark words with `<i>…</i>` (italic), `<b>…</b>` (bold), `<sp>…</sp>` (Sperrsatz: letter-spaced,
+0.16 em, `typeset.SP_EM`), `<sp2>…</sp2>` (since 0.119: wide, +0.25 em, `SP2_EM`, its word spaces grow, too), `<f2>…</f2>`, `<f3>…</f3>`, `<f4>…</f4>` (**alternative fonts 1 to 3**: another typeface, e.g. for a Latin quotation or
run-in titles; `<f2>` since 2026-11-20, as "font B", the others since 0.101; one inside another: the inner one counts) and `<sup>…</sup>` (superscript: a note number, `SUP_SCALE` 0.62 of the size, raised
`SUP_RAISE` 0.36 of it), also across words and inside a word (`<i>Steinmetzzeichen</i>u`, `valeat<sup>2</sup>`). Tags
may nest (`<i><sup>3</sup></i>`); an alternative font wins over bold over italic. The line breaker measures each run in its own font;
a word that changes style inside is not hyphenated. In the plan a word in another style is `[text, width, {style,
track, join}]` (`join`: no word space after it; a superscript's style is `sup_<style>`). The rest of a paragraph carried
to the next page keeps its tags. Headings in capitals keep the tags (`upper_keep_tags`). Without tags nothing changes.

`<h1>…</h1>` to `<h8>…</h8>` set words on their own lines at `HEADING_SCALE` × the text's size (4.0, 3.2, 2.5, 2.0, 1.6, 1.3, 1.1,
0.9; `heading_sizes` of the project), `<c>…</c>` centres them; neither is justified or hyphenated. Before 0.94 there were four sizes, 2.0 to
1.1: `text_edits.load` renumbers them in files with the old schema (`typeset.renumber_headings`), and four sizes in a project
become those of `<h4>` to `<h7>` (`all_heading_sizes`).

Raised digits typed as characters (`¹⁶`) are set as `<sup>16</sup>` when the book's font lacks any of ⁰ to ⁹
(`typeset.note_digits`, since 0.71; Crimson Text has ¹ to ⁴ only, the others were empty boxes).

The alternative fonts stand next to regular, bold and italic: `render.py --f2-font` / `--f3-font` / `--f4-font`, project `render.f2_font` …, *Alt font 1* to
*3* in *Settings › Fonts*; empty = Archivo Narrow Bold, Libre Bodoni Bold, Rum Raisin (`typeset.EXTRA_FONTS`, `DEFAULT_EXTRA`).

Where the tags come from: the translation writes `<i>` around titles of cited works (rules file); everything else is
marked **by a human** in the render window (*Format text block…*, *Mark selection*: Italic, Bold, Spaced, Sup, Centre, Plain, and the row *Font*) and
kept as a text correction (`review/text_edits.json`). The owner decided (2026-11-20) **not** to detect emphasis or a
change of typeface in the scan: at the working resolution suggestions would bring more false positives than help.

## PDF

`--pdf [NAME]` (default `book.pdf`) writes the drawn pages as one PDF, page by page (JPEG, quality 90; nothing kept in
memory). Page size = pixels / DPI; the default DPI is the output resolution (`--dpi`; the drawing scale x `WORK_DPI`, the
working images of the 600 DPI originals being at about 120 DPI), so the PDF has the book's physical size;
`--pdf-dpi` overrides it. The text in this PDF is pixels: not searchable, not selectable.

### TODO: searchable vector PDF (agreed with the owner 2026-11-18, not started)

Goal: a PDF whose text is real text (searchable, selectable, sharp at any zoom, much smaller), as a third output next to
the PNG pages and the image PDF (`render.py --vector-pdf`, *Vector PDF (searchable)* in *Render book…*).

Chosen approach (B; the owner agreed it is the right one, deferred as a serious effort, estimated 1-2 days):
- Draw from the layout plan, not from pixels: every plan line already has its words with x positions and widths,
  baseline, font, size, letter-spacing and `<i>`/`<b>`/`<sp>` runs. Place each word at its planned x (exact
  justification), letter-spacing with the PDF character-spacing operator (`Tc`), italic / bold with the family's font
  files, hyphen at line ends as drawn.
- Page content: the paper colour (or, for `--background scan`, the scan with the translated text wiped, as an image),
  figures and graphics as images (lossless or high-quality JPEG; line drawings as ink-only images), kept original text
  blocks as image crops, then the text. Both page positions (`original` / `centered`, `render.page_frame`).
- Library: **reportlab** (pure Python, `pip install reportlab`; TrueType embedding with subsetting, so ą ć ę ł ń ó ś
  ź ż work). Writing font embedding into the existing minimal `PdfWriter` is not worth it.
- Text order in the PDF = plan line order, so copying gives body text, captions and footnotes in sequence.

Rejected alternative (A): keep the image pages and add an invisible text layer (as OCRmyPDF does). Half a day, looks
identical, searchable, but the visible text stays pixels and files stay large; B covers it.

Points to check when it is built: Pillow (layout) and reportlab (PDF) measure glyphs with their own code, so kerning
inside a word may differ slightly (each word starts at its exact x, so it does not add up); a word hyphenated at a line
end is two pieces for search - add `/ActualText` with the whole word and test search in Preview and Acrobat; compare
each vector page with the raster render (rasterise the PDF, diff against `page_*.png`); file size and speed on a
whole book.

## Not done

- Reading order across a block that spans several columns (columns are found per page from the body blocks;
  a heading across two columns is a fixed frame, so it is not affected).
- Pulling text back to fill a page whose paragraphs are much shorter in Polish (deliberately not done: it
  would break the page sync).
- Choosing the font automatically (`fontcheck.py` scores candidates; picking the best and passing it on is not wired).
- Detecting emphasis in the scan and keeping it through the translation (the renderer is ready, see above).
- A searchable vector PDF (see *TODO* under PDF).
- Re-typesetting page numbers.

## Title pages and long contents entries (0.84)

- `title_lines`: on a page without a text column, three or more lines around one centre keep that centre. Since 0.94 also on a page with a
  column when it has no paragraph of three lines (`has_running_text`) and most of its blocks stand on the centre.
- `make_plan.own_place` (0.94): those lines, and areas marked by hand on a page without running text, are set in their own frames and
  never flow to another page.
- `_sized_unit` (0.94): such a line with a heading size set by hand, or too long for its frame, takes the free room around it
  (`_free_box`), smaller when it does not fit.
- `split_rows` / `_split_row`: single-line blocks beside each other on such a page are set as one line, in one size (no less than
  `ROW_SHRINK`), only when one of the translations is wider than its printed piece. Of their adjustments by hand only the size counts then.
- `make_plan.display_line`: one line in capitals on a page without running text is a title, not body text.
- `_fixed_unit`, `entry_pitch`: an entry that needs more lines spreads them between its first and its last printed row, no closer
  than `ENTRY_LEADING`; smaller type only after that.
