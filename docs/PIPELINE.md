# Processing pipeline

This document distinguishes the intended pipeline from the currently implemented prototype.

## Current prototype flow

0. **Fraktur or Antiqua** (`typeface.py`, `--lang auto`, since 0.69), once per book. Up to 9 scans spread over the book are read in
   batches of 3 until 800 letters are read well: the two densest areas of 560 x 230 working px per scan, with `deu` and `deu_latf`.
   A letter counts when its word has at least 4 letters and confidence 80 or more. Fraktur: `deu_latf` reads over 1.2 times as many
   (measured on single text scans: Fraktur 1.4-2.9, Antiqua at most 1.0). Under 100 letters: Antiqua. Without the Fraktur data the
   mean confidence of `deu` decides (under 74: the run stops and names the download). The answer is in `stages/typeface.json`; a
   named language skips all this. `typeface.use` points Tesseract at `tessdata/` when the installed one lacks a language.
   **Two readings** (since 0.114). With `frak2021` in `tessdata/` (`typeface.py fetch`; <https://ub-backup.bib.uni-mannheim.de/~stweil/tesstrain/frak2021/>)
   `typeface.image_data` reads every Fraktur crop twice: the words come from `frak2021`, the numbers, matched by place, from `deu_latf`
   (`with_numbers`). Measured on 68 hand-corrected paragraphs (5891 words, 116 numbers), wrong words / numbers: `deu_latf` 5.6 % / 16,
   `frak2021` 1.9 % / 33 (3 read as 5), Tesseract's own `frak2021+deu_latf` 1.7 % / 25, two readings 1.6 % / 11. The language of the
   book stays `deu_latf`; without `frak2021` it is read with that alone. `reading.json` notes `fraktur_words`; `spreads.outdated`
   lists scans read without them once they are there. Page numbers of contents pages and stage 1's coarse text use `deu_latf` only.
1. Load an RGB representation of the TIFF using Pillow.
2. Find the fold (a dark line or a brightness step that runs the whole height of the book; `detect_gutter`) and split the open spread into left and right page images.
3. On each page, first look for **large first letters** (`initials.py`, since 0.118; not on contents pages): a connected piece of ink 1.3 to 6 lines
   high that stands on the baseline of a line of ordinary letters beginning right behind it, with the next line below it at the same left edge,
   nothing to its left, no other large letter beside it, and clean paper around it. It is read alone (four readings; unreadable: no
   initial). Stages 1 and 2 then work on a copy of the page without the letter, and stage 2 puts it back in front of the first word
   (`join`). On 480 pages of five books: all 5 there are, and one wrong candidate, on a map, that is not read as a letter.
   Then **lines with their letters far apart** (`areas.find_spaced`, since 0.119; not on contents pages): at least six pieces as large as
   letters on one row, one distance between them (0.4 of their height or more), clean paper around, readable once the letters are moved
   together (`closed_up`), and not read as well the usual way. They are handled like text areas marked by hand (detector `spaced`).
   Then **text that runs up or down the page** (`vertical.find`, since 0.126; not on contents pages): rows of letters on the page turned by a
   quarter, level text and photographs left out; rows are grouped to texts, a list is parted at blank bands between its columns, the
   first letters and a short last line are added. Each is read turned both ways and kept when one gives real words (`real_text`). Lettering inside
   a drawing stays with it; the others are painted over before pictures are looked for, and a picture's crop ends at them. On all pages of three books: 13 found, all right;
   the other candidates, bits of drawings and page edges, are not readable. All boxes stay in page coordinates; the region has `turn`: `up`
   (from the foot to the head of the page) or `down`.
   Then use OpenCV thresholding and morphology to propose coarse text regions.
   The outer side of a page is ignored (65 px, `illustrations.edge_margins`), widened over a detected band of
   **stacked page edges** (`illustrations.book_edge`: vertical lines with an unbroken run of 8 % of the page height,
   starting at the border, up to 15 % of the width; since 2026-11-19) and up to the **page's own edge** (`illustrations.page_edge`:
   a line or step over the whole height of a spread's page, up to 30 % of the width: cover flap, loose sheet; dark strips inside the page are pictures and count, only the table above and below the book is left out, since 0.121; `--edge-margin N` sets the outer margin by
   hand instead, `auto` is the default) - near the front and back of a thick book that band is wider than 65 px and was read as
   text and figures. Short candidates whose ink lies in a hairline (85 % in 2 rows: a crease, a scanner line;
   `stage1.thin_line`) are not text. A dark area that is mostly paper in shade - the corner of a page that curves away
  from the light, followed from the bright part of the sheet tile by tile - is no photograph (`illustrations.dark_limit`, 0.136). Photographs are grown over their light parts (`illustrations.grow_halftone`:
   strips with under 40 % of their pixels as light as the paper beside that side, the paper grey being the 75th
   percentile of a wide band there; a pale stripe up to 4 px inside the picture is crossed; up to 200 px per side); before, a light pavement or sky under / over a photo
   became a separate "line drawing" that swallowed the caption. A sky nearly as light as the paper is taken in by
   `illustrations.pale_edges` (0.121): each side moves out to a straight step of 5 grey levels that shows in 85 % of 16 parts of the
   side, when no row up to there is as light as the paper beyond it, the side is no such edge already, and no other photograph is in the way.
   Line drawings are the ink that is not part of a text line (`illustrations.text_line_mask`). The glyph tests of a
   text line run on the raw ink and on a 3x3 and a 5x3 closing (pale small print breaks letters into fragments, a thin
   face into 1-px stems); passing any of them is enough. A line-drawing candidate whose box holds more than half
   text-line ink is text (`LINE_ART_MAX_TEXT`, `_mostly_text`; words cut off from their line by a wide word space count, `_line_ends`; drawings measure 0-15 %, a footnote block ~75 %) -
   before, footnotes with a rule and a letter-spaced line became a "drawing" (scan 0010, p71).
4. Propose large image/drawing regions using threshold contours and simple size/density/overlap heuristics.
5. Run Tesseract on text crops.
6. In Stage 2, retain OCR lines with page-local bounding boxes, text, confidence and glyph-height estimates.
7. Classify lines heuristically (body, heading, caption, footer/byline candidates). A line next to a picture is a
   caption only when it is clearly smaller than the body (`stage2.caption_sized`: below 0.88x, or capitals up to 1.15x);
   before 2026-11-18 the body text of a page that starts under a plate became one 24-line "caption" (page 59).
   Up to four lines right under a picture that begin with a figure number (`captions.PICTURE_NO`: *Abb. 16*) are a caption at any size
   (`stage2.named_captions`, 0.121): on a page of pictures the captions set the "body" size. A picture between two lines ends the
   paragraph (`stage2.picture_between`).
   **Low lines near the bottom** (0.155, `stage2.text_near_the_margin`): the height of a line is the median of its word boxes and depends on its words
   (*das* is lower than *auch*), so the short last line of a paragraph could pass for a note. One that follows the text at its normal distance, has no
   note mark and small letters of the same height (`letter_height`, measured on the ink; notes have 0.82 to 0.89 of the text's) stays in the text.
   **Footnotes** (`stage2.mark_foot_notes`): besides small lines in the bottom 18 % of the page, a run of smaller lines
   (< 0.9x body, the first at least 4 body heights wide) at the foot of a column - nothing body-sized below it in the
   column - set off from the text above by more than one body height. Under body text it counts anywhere on the page
   (a "Literatur:" note after the last paragraph of a chapter that ends half way down, page 70); without body text above
   it only in the lower half of the page. "Smaller" is measured against the median line of the page; where a long note
   has more lines than the text above it, the size of the text above is used instead (`body_above_notes`: smaller lines
   down to the foot, set off by a gap, and starting with a note marker or under a printed rule). Each note is
   its own block (`split_notes`: a new note starts at a line beginning with `1`, `1)`, `(1)`, `*` or a superscript
   digit after a line that ends a sentence).
6a. **Tables of contents** (`contents.py`, since 0.69). Stage 1 looks for a column of page numbers on every page (`find`:
    geometry only, about 0.2 s): at least 4 short items of one height whose right ends lie on a line, in at least 30 % of the
    rows, clear of the text before them or led to by dots, on blank paper, and not the edge of justified text. Only when
    there is one are the items read (`read_numbers`): 60 % must be numbers and 60 % of those rise down the page (since 0.178 not needed when rows of dots lead up to 60 % of them: a list in the order of the alphabet). Then the
    page has `page_type: contents` and `contents` (`entries`, `numbers`, `dot_pitch`) and no text regions. `entries` joins
    the lines of a title (same left edge or hanging indent, same size, normal line distance), separates a second column
    (authors | titles; `_tab_stop`) and follows the dots from each number to its line. Stage 2 reads each line on its own
    (psm 7) and makes regions `contents_entry` / `heading`; its line classification and paragraph rules are not used.
    **Pages with a layout of their own** (`nonstandard.py`, since 0.178) is the way in: `detect` gives the page a class.
    Pictures found before are covered with paper first (`without_pictures`), so that no stroke of a drawing is read; what may be print taken for a drawing
    (bare paper, ink in pieces as small as letters: `may_be_print`) stays.
    `contents-2`, two columns: the widest empty strips in the middle of the print are tried (`gutters`), and each side must prove itself with
    `contents.find` and `read_numbers`. What crosses the strip is the title; `columns` holds the edges, every entry has its `column`, and one column is read
    after the other. Otherwise `contents-1`. Several numbers of one entry (`49, 50`) are one item (`number_groups`); with words in it (`146 bis
    einschließlich 152`) the item is an entry of its own, set flush right, so that it is translated. A stamp over the list (one piece of ink many letters high,
    `stamps`) becomes a picture. `leftovers`: print that no entry, number, row of dots or picture accounts for is read in stage 2 (`read_left`) or
    listed as `unread`.
    **Neighbours** (`versio.look_at_neighbours`, books only, scans read in this run without text areas or a page type set by hand): an ordinary page beside a contents page is looked at again (`like_neighbour`: two good
    numbers with words beside them are enough there, if the page is straight and has no running text); if it goes on with the list, its scan is read again as `contents`. The answer is kept in `stages/<scan>/neighbours.json`.
6b. **Lost words** (since 0.71). Tesseract gives a word with a raised note number (`Urkunden.⁶`) almost no confidence, and drops
    some dates altogether. A word below confidence 5 is kept when the rest of its line is well read, it has 4 letters or more and
    is as tall as the others (`with_doubtful_words`). Two pieces of one text line are joined when the gap between them holds
    ink (`join_split_rows`; blank paper is the space between two columns). What is still missing - a gap wider than 2.2
    glyph heights with ink in it, inside a line or before the edge of the column - is cut out close, read alone and put in
    its place (`fill_holes`, `captions.read_gap`; the line gets `recovered`). These words keep their confidence, so the
    doubtful ones are marked in *Correct words*.
   **Lines on blank paper** (`stray.without_blank`, 0.160). OCR reads letters in the texture of the paper and in print that shows through from the back. A
   line with less than 4 % ink in its box (`NO_INK`) and nothing 30 grey levels darker than the paper around it (`NO_CONTRAST`) is left out before
   paragraphs are made (the lines are judged with it, so the letter size of the page stays what it was); real lines of five books had at least 9 % and 100. A page with nothing else keeps them, and stage 4 takes it for a blank one. Scans read
   earlier with such a line in a text are offered again (`stray.read_nothing`, reason `blank`).
6c. **What is left over** (`stray.py`, 0.157). When all boxes are read, the program looks for ink that no line accounts for (`left_over`): three or
    more marks of the size of letters side by side, outside pictures, marked areas and margins. A line read with a confidence below 50 counts as
    left over, too. Each place is read alone, in up to five ways (page mode and enlargement); in Fraktur then with `deu_latf` alone, because the two
    sets of data sometimes disagree about a word that one of them reads surely. A reading counts when it has a readable word (`readable.py`) or is sure
    (70 and more). A word on the row of a line becomes part of it (`put`), a better reading replaces a doubtful one, the same reading confirms it. A
    number alone is left to the page marks unless lines stand above and below it. What cannot be read is a warning in the log and `unread` in the page.
    The reason: stage 1 makes no box narrower than 100 px, and Tesseract gives nothing for some single words that it reads in another mode.
   **Titles** (`stray.titles`, 0.157): up to four short lines with letters 1.2 times those of the text or larger, with free space above, below and
    beside them, are a `heading`, also in small letters and beside a picture. Not on a page without running text, where there is nothing to compare with.
   **A second look** (`second_look.py`, 0.127): under a picture that still has no caption the foot is read again, from its edge to 60 px below and then
   with up to 90 px of the picture, in two reading modes; on a page without running text also with the page turned. Only a line that begins like a
   caption counts (`captions.begins`), with the small lines under it. It becomes a text area as if marked by hand as a caption: a hole in the picture,
   never running text. A caption with room for lines that were not read is not taken. What stays without one is reported (`picture_numbers.py`).
7a. **Captions** (`captions.py`, since 2026-11-18). The paper mask painted over each figure before OCR stops at a
    caption set right against the picture (`clip_mask`; it used to cover the caption's tops - page 55 read as
    `Br U, MAR AL DER MKCHE`). Low-confidence lines inside a figure are dropped. Caption pieces on one row under one
    figure are joined into one line when the gaps between them hold ink (letters the OCR dropped) - captions side by side
    under different figures, or with blank paper between them, stay apart. Every caption line is then read again from
    its own strip (enlarged so the glyphs are ~32 px, replicated border, `--psm 7`); the new reading is kept when it
    scores better (confidence, less for few letters and junk characters; the first reading stays in `ocr_first`).
    Short pieces that still make no sense are dropped. On the test book this repaired page 55 (`45 RAUDEN OS,
    WESTPORTAL DER KIRCHE`; the printed number is 43 - a 3/5 confusion left to the OCR correction), page 62
    (`49 ZIEGENHALS OS, HAUPTPORTAL ...`, whose first word had been taken for a rule) and several letters elsewhere.
7b. **Caption height and pieces** (since 0.71). The box of a word right under a picture can include a strip of the picture. Capitals
    are about as wide as tall, so a height more than 1 / 0.65 of the letters' width (or a collapsed one) is replaced by
    width / 0.9, and the line's box is cut to its letters (`credible_height`, `tighten`; only lines at a picture, before the
    lines are classified: a caption "24 px tall" was a heading). Caption groups whose boxes overlap become one
    (`merge_overlapping`). A mixed-case "caption" line between two text lines with the same left edge is text
    (`text_lines_among_captions`).
8. Infer paragraph boundaries per text column of the page (short last line, indent, spacing; never after a hyphen).
   Stray marks read as lines (narrower than 12 % of the widest line, at most 2 letters or digits: `)`, `5`, `Ef` from a
   mark in the margin) decide nothing: among the text lines they stay in the paragraph around them (`stray_mark`), apart
   from it (a page number below) they are a region of their own (`isolated_mark`). Before 2026-11-18 such a mark between
   two lines counted as an indented first line and cut the paragraph (page 62: "... im Jahre 1900 | erfolgten ...").
8a. Stage 4: link paragraphs across page/spread breaks, dehyphenate, build translation units. Regions whose first lines share a text line are read left to right first (`reading_order.py`, since 0.59: a run-in heading before the text that goes on to its right and wraps below it). Since 2026-11-18 it
    also repairs stage 2 region errors before linking (found on page 62 of the first real book): *noise regions*
    (fewer than 3 letters once stray marks are removed: `|`, `N`, a page or figure number; or a "paragraph" narrower
    than a quarter of the page's widest that has no readable word or touches the edge of the page, 0.157) get `translation_status: exclude`, `exclude_reason: noise` (no unit, nothing
    translated); *unreadable regions* - not one readable word (`readable.py`: a known word read with confidence >= 60,
    a known word of 6+ letters not in capitals, 5+ letters read with >= 75, or a mixed-case token of 7+ letters read
    with >= 45) - get `exclude_reason: unreadable`, and a page left without a readable region `no_readable_text`
    (speckle of a blank page read as `Se Sa EEE`; since 2026-12-15); *stray-mark lines* (`junk_line`: narrower than 12 % of the region, at most 2 letters or digits, e.g.
    `)`, `Ef`, `5` from margin marks) are left out of the unit text (`unit_lines`; `pageindex.replay` skips the same
    lines, so word marks stay exact); *paragraphs split on a page* are joined: consecutive body paragraphs of one
    column are linked when the first does not end a sentence and either the second starts with a small letter or the
    first's last line reaches the column's right edge (in this book a paragraph ends with a short line; German nouns
    start with a capital, so the small-letter test alone misses `mit tiefen | Hohlkehlen`). Across a page break a
    capital is accepted since 0.71 when the text plainly runs on (`runs_on`: open sentence, full last line, same glyph height
    within 12 %, no heading above it, no indent, no first word in capitals; since 0.137 the full line needs other lines of its size that
    show the edge, `text_edge`, and a text that opens with a label, `Druck: ...`, starts anew, on a page too), but not where scans are missing
    (`missing_scans`: the number in the file name jumps) nor when an unnumbered note stands right under the last line
    (`note_under`). A note mark after the full stop (`.*`, `.‘`, `.⁶`) still ends a sentence. On a page of pictures without body text
    a paragraph much smaller than the book's text that opens with a figure number and capitals is a caption
    (`captions_on_plates`). A caption of 4+ lines at body glyph height counts as
    a body paragraph for linking (stage 2 sometimes takes the text under a plate for its caption).
    **Footnote numbers** (0.130, before the linking): OCR loses them, so they are read from the page images of stage 1; no scan has
    to be read again, and a scan without its images keeps the OCR text. `note_marks.read_scan` looks at every text line at full
    resolution: letters give the base line and the x-height, and a sign that ends more than 0.2 x-heights above the base line
    and is 0.4 to 1.15 high is a candidate (pieces of a broken digit are joined, `mended`). A network of 64 hidden cells reads it as 0-9 or
    "no digit" (`note_digits.npz`, trained by `tools/note_digits/train.py`; on pages it had not seen 343 of 345 digits, none taken for
    another). `note_match.py` then decides over the whole book: the likeliest *series* of the numbers at line starts (each one more than
    the last, or 1 again), the *mark* of each note in the text of its page or the next (`tie`: the pairs that fit best and keep the order), and
    a note not seen at the foot from its mark in the text (`expected`). With fewer than 3 notes, fewer than half of
    them tied, or most of the clear numbers belonging to no note, nothing is changed (`LEAST_TIED`, `LEAST_KNOWN`). `write` and `tail` put the number in the place
    of what the OCR made of it, in `words` and `text`; `cut` makes each note a region (`<id>-n2`, ...); `chain` links a note that goes on.
    On two books: 98 of 100 and 25 of 25 notes read and tied; notes marked with stars are left as they are.
9. Serialize page/region/line information to JSON and draw a diagnostic overlay.
10. `docmodel.py` builds `document.json` (layout, typography, reading-ordered blocks, figure crops, page marks/rules, translation units).
    Figure crops stop at a caption touching the picture (`captions.clip_mask`), so no old caption is pasted back.
    A rule (`marks.is_rule`) must be a hairline: 70 % of its ink in 4 rows, running through 85 % of its length;
    faint, letter-spaced capitals (`ZIEGENHALS`) passed the morphological test and were kept as a "rule" crop.
    Page marks on a **plate page** (pictures and captions only, no text column; since 2026-11-20): looked for across the
    width of the content, and - page-number sized (8-40 px tall) - up to a fifth of the page height above or below it,
    since the pictures can end far above the printed number (pages 55 and 69 lost theirs). No rules on plate pages.
    On **any page**, a page-number sized mark in the bottom (top) quarter of the page also counts however far it is
    from the content, when only blank paper lies between them (`marks.find_marks`, `alone`): a page whose text ends
    early - the end of a chapter - has its number where the full pages have theirs (page 70 lost it). A mark in the
    middle of the page, or one with print between it and the content, is not taken.
11. Translation (not implemented; contract in `TRANSLATION.md`) produces a translations JSON.
12. `render.py` rebuilds each page (see `RENDERING.md`).

At high resolution (`--scale auto` detects it from the body line pitch, or from the scan's DPI when a page has too little text) steps 2-4, 7-8 run on an area-averaged working copy at the sample scale; OCR crops and figure crops come from the full-resolution page, which gets the same split and deskew.

## Intended full flow

### A. Ingest

- Accept TIFF initially; consider PDF and other raster formats later.
- Record source file identity, pixel dimensions, color mode, DPI and page/spread count.
- Keep original files immutable.

### B. Normalize and split

- Detect page edges and gutter.
- Split spreads without clipping text near the binding.
- Preserve source-to-page coordinate transforms.
- Optionally dewarp curved pages and correct rotation/illumination.

### C. Segment

- Find text blocks, illustrations, photographs, drawings, captions, marginalia, page numbers and decorative objects.
- Permit nested/associated regions, e.g. labels belonging to a drawing.
- Record confidence and allow corrections.

### D. OCR

- OCR each suitable text-bearing area.
- Preserve word/line geometry, OCR confidence and engine/version/language metadata.
- Compare engines/models on historical German, including Fraktur if present.

### E. Structure

- Group lines into paragraphs without deleting line objects.
- Infer headings, captions, footnotes, labels, bylines and other semantic roles.
- Determine reading order, columns and image-caption relationships.
- Estimate typography from measured scan properties.

### F. Review

- Provide a visual overlay and an interface for editing boxes, text, line grouping and classifications.
- Prioritize low-confidence or conflicting results.

### G. Translate

- Send paragraph or other semantic text units to a local LLM endpoint.
- Include terminology/domain context and neighboring text where helpful.
- Keep stable transaction IDs, cache responses and support retranslation.

### H. Reconstruct

- Retain original images/drawings.
- Fit translated text using configured fonts and inferred styles.
- Preserve columns, alignment, spacing and page furniture as closely as feasible.
- Flag overflow or geometry conflicts for human review.

### I. Export

- Generate a PDF with embedded fonts, vector text and original raster illustrations.
- Keep a searchable/selectable text layer.
- Optionally export the structured document model independently of PDF.

## Stage 3 — classification and association

Stage 3 consumes Stage 2 JSON plus the corresponding Stage 1 JSON. It separates
normal page text from illustration objects and associates OCR lines with
illustrations using geometry.

The current policy is deliberately conservative: text inside/overlapping an
illustration is preserved in OCR data but is not translated or reconstructed.
The original illustration is retained unchanged. This avoids attempting to
redraw technical figures while keeping the information available for a future
feature.

Stage 3 also produces a diagnostic overlay showing illustration boundaries and
OCR-line translation eligibility.

Example:

```bash
python src/versio/stage3.py output/stage2/page_structure_stage2.json \\
  --stage1-json output/stage1/page_structure.json \\
  -o output/stage3
```
