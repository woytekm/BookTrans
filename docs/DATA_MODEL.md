# Data model

## Principles

- The document model is hierarchical but must retain fine-grained source evidence.
- OCR line objects are durable records. Paragraphs and semantic regions group/reference lines; they do not replace them.
- Geometry is explicit and coordinate systems are documented.
- Original OCR text and translated text are separate fields/records.
- Schema versions are mandatory for serialized JSON.

## Conceptual entities (target)

```text
Book
  pages[]
    Page
      geometry
      regions[]
        Region
          child_regions[]       # optional nested/associated structures
          lines[]               # OCR line objects, when text-bearing
            OCRLine
          paragraphs[]          # groupings/references over OCR lines
            Paragraph
          image_asset           # for image/drawing regions
      reading_order[]
      metadata

TranslationTransaction
  source_unit_id
  source_language
  target_language
  source_text
  translated_text
  context
  service/model metadata
  review status

StyleProfile
  role
  relative size and measured characteristics
  configured output font mapping
```

## Geometry conventions

- Bounding boxes use `[x1, y1, x2, y2]` (left, top, right, bottom), with right/bottom as exclusive-style edges where produced by image slicing; code should standardize this convention across future modules.
- Stage 2 region and OCR-line boxes are page-local pixel coordinates.
- Stage 1 page entries carry `x_offset`, which is the page's horizontal origin in the original spread. For the current untransformed split, global x can be calculated as `page_x + x_offset`.
- Original spread dimensions and page dimensions are in pixels. DPI metadata should be stored separately; pixel measurements must not be confused with PDF points.
- Future rotation/dewarp operations require an explicit transform rather than silently rewriting coordinate meaning.

## Current Stage 1 JSON (observed prototype schema)

Top-level fields:

- `schema_version`
- `source_file`
- `pages[]`

Page fields include:

- `page`, `side` (`L`/`R`), `x_offset`, `width`, `height`
- `regions[]`
- `initials[]` (since 0.118, only where there are any): `letter`, `confidence`, `bbox`, `top`, `foot`, `baseline` (of the first line), `lines` beside it, `kind` (`dropped` | `raised`), `gap`, `outline`

Region fields vary by candidate type and currently include:

- `id`, `type`, `bbox`
- text-related values such as `text`, `ocr_confidence`, `ocr_line_height`
- image-related candidate values such as `ink_density`
- `bbox_global` for source-spread geometry in Stage 1 outputs

## Current Stage 2 JSON (schema version 0.2.1)

Top-level:

```json
{
  "schema_version": "0.2.1",
  "source_file": "...",
  "pages": []
}
```

Page entries include:

- `page`, `side`, `x_offset`, `width`, `height`
- `estimated_body_glyph_height`
- `line_count`
- `regions[]`

Semantic region entries currently include:

- `id`
- `type` (examples: `paragraph`, `heading`, `caption`, `footnote_or_footer`, `illustration`)
- `bbox` (page-local pixels)
- `text` (where applicable)
- `line_count`
- `median_relative_size`
- `lines[]`

OCR line entries currently include:

- `bbox`
- `text`
- `glyph_height`
- `confidence`
- `uppercase_ratio`
- `word_count`
- `type`
- `classification_reason`
- `classification_confidence`
- `relative_size`
- `style` (currently `unknown`)
- paragraph diagnostics such as `paragraph_break`, `paragraph_gap` and `paragraph_gap_threshold` when available

The precise fields are still prototype-level and may vary by region/line classification. A future schema revision should define strict typed models and validation (e.g. Pydantic or dataclasses + JSON Schema).

## Important distinction: region versus paragraph

A coarse text region is a spatial/layout container. A paragraph is a semantic text unit. One coarse region may contain several paragraphs, headings or other text roles. A drawing may contain labels that are text-bearing but associated with the drawing rather than ordinary prose.

## Proposed future identifiers

Use stable IDs rather than relying on array position:

- `book_id`
- `page_id`
- `region_id`
- `line_id`
- `paragraph_id`
- `asset_id`
- `translation_id`

IDs should remain stable when unrelated regions are inserted or sorted. This is not yet implemented in the prototype.

## Stage 3 classification and association (schema 0.3.0)

Stage 3 adds explicit object/context classification without modifying source
illustrations.

### Illustration objects

Illustrations are represented separately from semantic text regions:

- `object_id` — current-stage identifier such as `p1-ill-1`
- `type`: `illustration`
- `bbox` — page-local geometry
- `object_class`: `illustration`
- `classification_confidence`
- `classification_reason`
- `translation_status`: `exclude`

Only explicit Stage 1 `image_or_drawing` regions become illustrations
(`classification_reason`: `stage1_tonal` or `stage1_line_art`). The old
"large low-confidence region" fallback was removed.

### OCR-line association

Every OCR line receives:

- `content_context`: `page_text`, `caption` or `illustration_text`
- `translation_status`: `translate` or `exclude`
- `associated_illustration_id` when associated with an illustration
- `association_reason` for illustration-associated lines

Association is currently geometric: a line is associated when its center lies
inside an illustration or when at least the configured fraction of its bbox
overlaps the illustration bbox. OCR text is not interpreted semantically.

### Region association

Semantic regions receive:

- `object_id`
- `content_context`
- `translation_status`
- `associated_illustration_ids` where applicable

A region containing both normal and illustration-associated OCR lines is marked
`mixed` with `translation_status: review`. No line-level information is removed.

### Current illustration policy

OCR detected inside illustrations is **kept as source evidence but excluded from
translation and page reconstruction**. The original illustration remains
unchanged. Editing labels inside drawings is explicitly deferred to a later,
advanced feature.

## Additions in 0.3.0 / 0.4.0 (stage2-rework)

Per page (Stage 1, carried forward): `skew_deg`, `deskew` (`angle_deg`, `edge_tilt_deg`, `edge_model`, `set_by_hand_deg` (only when a human set the tilt; `angle_deg` is the final one), `lines_used`, `full_lines_used`, `matrix_src_to_dst`), `page_image` (the deskewed page PNG; every coordinate refers to it). Illustration regions carry `detector` (`tonal` or `line_art`).

Per OCR line (Stage 2): `paragraph_break` (first line of a paragraph) and `paragraph_break_reason` (`column_start`, `short_last_line`, `first_line_indent`, `extra_line_spacing`); caption lines have `type: caption_line` and get `associated_illustration_id` in Stage 3. Since 2026-11-18 a caption line may carry `joined_from` (the texts of the pieces it was joined from), `reocr` and `ocr_first` (`{text, confidence}` of the first reading, when the caption strip read alone scored better; see `PIPELINE.md` 7a).

Stage 4 (`units.json`, schema 0.4.0): paragraph regions get `continues_from` / `continues_to` (object ids, made unique per input file as `sN-pM-reg-K`). `units[]` hold `unit_id`, `type`, dehyphenated `text`, `source_object_ids`, `pages` as `[input_index, page]`, `joins[]` (rule `removed_hyphen`, `kept_hyphen_uppercase` or `suspended_compound`; `across_page` for joins over a page break) and `dehyphenated`. Since 0.130, for a book with numbered footnotes: `notes` (also in `document.json`): `numbered`, `marks` and `open[]` (`what`: `note` | `mark` | `lost`, `n`, `input_index`, `page`, `block`); a note's region has `note: true`, and one that was cut off another has its id with `-n2`, `-n3` ... `stages/<scan>/notes.json` keeps the raised signs found on the pages (`key`: version, time and size of the stage 3 file).

## Page-recreation document model (`document.json`, schema 1.1)

Written by `versio.py`. Top level: `schema_version`, `source_file`, `coordinate_system`, `pages[]`, `units[]`.

`pages[]`: `page`, `side`, `image` (relative path of the deskewed page PNG), `width`, `height`, `skew_deg`, `deskew`, `layout`, `blocks[]`; `type` only for special pages: `contents`, or `picture` (kept as a picture: one figure block, no text).

`layout`: `paper_color_rgb`, `text_area` (body/heading/footnote text), `content_area` (everything incl. figures), `columns[]` (`left`, `right` edge of justified text), `body_glyph_height_px`, `default_alignment`.

`blocks[]` (in `reading_order`): `block_id`, `kind` (`text` | `figure`), `role`, `bbox`.
- text: `text`, `lines[]` (`bbox`, `text`, `confidence`, `glyph_height_px`, `paragraph_start`, and since schema 1.1 `words[]`: `text`, `bbox` (page pixels, same system as the line box), `conf`; `' '.join` of the word texts is the line `text`; documents made before 1.1 have no `words`), `unit_id`, `continues_from`/`continues_to`, `figure_ids`, `translation_status`, `content_context`, `typography` (`glyph_height_px`, `relative_size`, `line_pitch_px`, `style`, `uppercase_ratio`, `alignment` [`justified`/`left`/`center`], `alignment_measured`, `first_line_indent_px`, `last_line_shortfall_px`, `gap_above_px`).
- `spaced` (since 0.119): the letters of the block are printed far apart (*V e r l a g*); the text has whole words, and the block is `set_apart`;
- `turn` (since 0.126, also on its `lines`): `up` or `down`, the text runs up or down the page. Boxes are page coordinates; `typography` is measured with the page turned so that the text is level. The block is `set_apart`;
- `initial` (since 0.118): the block begins with a large letter: `letter`, `bbox`, `top`, `foot`, `baseline`, `lines`, `kind`, `capitals` (the rest of the first word was in capitals; the text has it as a word);
- figure: `file` (relative path), `crop_bbox`, `detector`, `captions[]` (block ids).
- top level (since 0.69): `typeface` (`antiqua` | `fraktur`, the original's type) and `ocr_lang` (the Tesseract language used);
- table of contents (since 0.69): the page has `type: contents`; text blocks with `role: contents_entry` (or `heading`) may carry
  `page_ref` (`bbox`, `text`, `value` of the printed page number), `leader` (`bbox` of the row of dots, `pitch`) and `anchor`
  (`left` | `center` | `right`); `layout.columns` ends before the numbers; every number is a graphic with `role: page_ref`. Since 0.178 the page has `class` (`contents-1`, `contents-2`), and with two columns every entry has `column` (0 or 1, the index in `layout.columns`; the title has none). `page_ref.text` can hold several numbers (`49, 50`), `value` is the first;
- graphic (`kind: graphic`, `role`: `page_mark` | `rule` | `page_ref`): `file`, `crop_bbox`; page numbers, printer's marks and horizontal rules (e.g. above a footnote), kept as image crops.

Text blocks joined by hand (0.136, `block_joins.py`): the block has the lines of all pieces and `joined_by[]` (numbers of the joins in `review/block_joins.json`), the document has `joined_blocks` (how many joins it carries); `document.unjoined.json` beside it is the document as the pipeline made it.

`units[]`: `unit_id`, `type`, `text` (dehyphenated), `source_block_ids`, `dehyphenated`, `joins`. In `document.corrected.json` also `text_raw` (what the OCR read), `ocr_corrections`, `ocr_flags`; a unit a human edited (`review/unit_edits.json`, applied by `ocrfix.py run --edits`) has `ocr_edited: true` and `text_ocrfix` (the automatic text) and `text` is the human text; `ocr_forward` lists the words among them that the program corrected like an earlier human correction (`offset` and `token` in `text_raw`, `word`).

Per page also: `scale` (full px per working px, 1.0 at the sample resolution), `image_full` (full-resolution deskewed page, or null), `full_width`, `full_height`. Figure and graphic crops are cut from `image_full` when present. All coordinates in the model are working pixels.

Book documents (batch mode) additionally: every page has `spread` (1-based input index), `page_in_spread` and `source_tiff`; `page` is the consecutive number over the book; block ids keep Stage 4's `sN-` prefix (e.g. `s2-p1-reg-14`, figures `s2-p1-ill-1`), page images are `pages/<tiff stem>_page_NN_X.png`; one `units[]` for all spreads, with units joined across spread boundaries.

## Translations JSON (input of `render.py`; output of the future translation service)

```json
{"schema": "1.0", "target_language": "pl", "prompt": "...", "notes": ["..."],
 "units": {"u0004": {"source": "German text (OCR-corrected)", "pl": "Polish text"}}}
```

Only `units[id].pl` is used. Unit ids are those of `document.json` `units[]` and are unique per document only: a second spread starts again at `u0001`. Details and rules: `TRANSLATION.md`.

## Render report (`render/report.json`)

`units[]`: `unit`, `kind` (`body` or the block role), `lines`, `lines_original`, `size_px`, `tracking_px`, `tracking_em`; body units add `hyphenated_lines`, `relaxed_spacing`, `starts_on_page`; fixed frames add `capacity`, `shrink`. `pages[]`: `page`, `body_lines_used`, `body_lines_capacity`. `warnings[]`: missing translations, overflow, text on added pages. See `RENDERING.md`.
