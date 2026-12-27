# OCR correction (stage 5, `ocrfix.py`)

Runs between stage 4 (`document.json`) and translation. It fixes the OCR slips that can be fixed safely,
records every change, and flags everything else for a human. Fully offline.

## Setup

```bash
pip install spylls symspellpy              # pure Python, no compiled parts
cd src/booktrans
python ocrfix.py fetch                     # SymSpell de-100k + LibreOffice de_DE_frami -> ../../dictionaries/ (git-ignored)
```

## Use

`booktrans.py` runs the stage by itself after it has written `document.json` (skipped with a message when
`symspellpy` or the dictionaries are missing; `--no-ocrfix` switches it off, `--ocr-suggest` adds the slow
Hunspell suggestions). The files land next to `document.json`. To run it alone:

```bash
python ocrfix.py run output/book/document.json          # -> document.corrected.json, ocr_corrections.json, ocr_review.json
python ocrfix.py text "Niederschlesten und Überzesten"   # try a string
```

The whole path from there to the translation:

```bash
python ocrreview.py propose output/book/ocr_review.json    # LLM proposal for every open flag (stage 5b, below)
python ocrreview.py show    output/book/ocr_review.json    # read the proposals
python ocrreview.py accept  output/book/ocr_review.json --min-confidence high   # proposals -> resolutions (or edit the file)
python ocrfix.py run output/book/document.json             # applies the resolutions, flags shrink
python translate.py output/book/document.json -o output/book/translations.json  # uses document.corrected.json when it exists (--raw: no)
```

Options: `-o FILE`, `--review FILE`, `--glossary CSV...` (default: all `glossary/*.csv`), `--no-suggest` (skip the
slow Hunspell suggestions, about 3-8 s per hopeless word; a page takes ~30 s without, ~75 s with),
`--no-hunspell`.

## What is "known"

A word is known if any of these accepts it (case-insensitive): the `de-100k` frequency list, Hunspell
`de_DE_frami`, `glossary/vocabulary.txt`, the words of the glossary CSV files (names and variants), or a
compound of known parts (each at least 4 letters, no function words, with linking elements `s es n en e er`).
Old spelling is checked through its modern form: `ß` -> `ss`, `th` -> `t`, initial `c` -> `k`/`z`. Numbers,
Roman numerals and initials followed by a dot are ignored.

Add book-specific words (regional names, technical terms, old spellings) to `glossary/vocabulary.txt`.

## Candidates and cost

| rule | example | cost |
|---|---|---|
| `ocr_confusion` (table `CONFUSIONS`, up to two substitutions) | `Binfassung` -> `Einfassung`, `dafi` -> `daß`, `O8` -> `OS` | 0.5-0.9 per substitution (+0.5 if the result is only a compound) |
| `edit_distance` (SymSpell, 1 edit for 5-7 letters, 2 for longer) | `wesentlihen` -> `wesentlichen` | 1.0 per edit |
| `lost_space` (segmentation, inner capital) | `nichtmehr`, `dieChorportale`, `besondersderaufschlußreichen` | 0.5-1.5 |
| `abbrev_space` | `z. B.in` -> `z. B. in` | 0.2 |
| `ligature` (Fraktur books only, see below) | `Schuß` -> `Schutz`, `Entde>ung` -> `Entdeckung` | 0.2 per ligature, 0.7 per look-alike letter |
| `picture_number` (0.127, see below) | `65 VERBREITUNGSGEBIET` -> `63 VERBREITUNGSGEBIET` | 0 |
| `hunspell` (flag only) | `Kirchenortale` -> `Kirchenportale` | edit distance + 0.2 |

`picture_number` looks at the captions of the whole book (`picture_numbers.survey`): the longest rising run of their numbers is taken as
right; a number outside it is replaced when its place lacks exactly as many numbers as there are such captions and one digit differs. Fewer than five
numbered captions, or fewer than 70 % in order: nothing is done.

An exact glossary/vocabulary name gets a bonus (`Niederschlesten` -> `Niederschlesien`, cost 0.3).

## Decision (conservative)

A candidate is applied automatically only if **all** hold: cost <= `AUTO_MAX` (1.0); the word has at least
`MIN_AUTO_LEN` (5) letters (unless the candidate is a vocabulary/glossary name); the runner-up costs at
least `MARGIN` (0.29) more, or the best is `FREQ_RATIO` (50) times more frequent; a capitalised word (possibly
a name) is changed above cost 0.6 only if the candidate is a common word. All constants are at the top of
`ocrfix.py`.

**Names** (since 0.76, `Fixer._maybe_name`). A capitalised word, in capitals or not, also needs evidence from the book, because a wrong
name reaches the translation unseen while a flag is seen. `BookWords` counts the raw OCR words of the whole document.

- `edit_distance` candidate: applied only if the book prints the replacement with a capital at least `ATTESTED` (5) times per
  occurrence of the misprint, and nothing says "name".
- `ocr_confusion` or glossary candidate: applied if the book prints the replacement or the glossary has it; otherwise not when
  something says "name", or when a short word would become a rare one.
- `lost_space`: applied if a function word is split off (`Museumin`), not for parts like `Rath manns dorf`.
- What says "name": an initial, shortened or full first name (`glossary/first_names.txt`), title or `Kreis` before the word, a first name
  after a comma (`KASTNER, AUGUST`), the word itself recurring, or a recurring word of the book at its end (`Hofbaude`). A recurring
  `ss` for `ß` does not count in a book that hardly prints `ß`.

The flag is `name_risk`: severity low (watch) when something says "name", medium when there is no evidence either way. Not every wrong
change is caught: `Ritschen` (a place) still becomes the glossary's `Pitschen`.

**Aggressive mode** (`ocrfix.py run --aggressive`, or `booktrans.py --aggressive-ocr-fix`): the same candidates, a
looser decision (`POLICIES['aggressive']` at the top of `ocrfix.py`): cost up to 1.5 (two substitutions, a
compound-only result, an edit plus a bit, a lost space between rarer words), the runner-up only needs to be 0.1
more expensive or 10 times less frequent, words of 4 letters are changed, and the name guard is off (a capitalised
unknown word is changed like any other). It still flags: words with no candidate at all, candidates costing more
than 1.5 (two edits in a word), dead heats (`vesten`: besten/westen/festen), 3-letter words, and `suspect` known
words. Expect some wrong "corrections", for example a real name changed into a similar word (`Piasten` ->
`Plasten`); all of them are in `ocr_corrections.json` (with rule and cost, so low-confidence ones can be
reviewed first), and the mode is recorded in `ocr_correction.mode` of the corrected document.

**Fraktur ligatures** (since 0.114, `Checker.ligatures`, only when `document.json` says the typeface is Fraktur). ch, ck and tz are single
pieces of type, and the OCR takes them for ß, k, h, > and others. An unknown word is tried with the exchanges of `LIGATURES` and
`LOOKALIKES`, up to three, fewest first, before the general candidates. One known word (or one 50 times more frequent than the next)
is a correction with the rule `ligature`; several are the flag `ambiguous`. A capitalised word with a look-alike letter exchanged must also
pass the name test above. `>` in a word that stays unknown (a name) becomes `ck`. These corrections carry a `key` like a flag:
the GUI shows them as `watch` (amber) until a human confirms them, which stores the corrected word as the decision. A known word
is a `suspect` when a ligature makes it one 20 times more frequent (`LIGATURE_SUSPECT`: `Friß`, `Aufsaß`). Measured on 7563
words of hand-corrected text read with `deu_latf`: wrong words 325 -> 191 (without the rule 45 right corrections, with it 186);
known wrong changes: `Laßbauern` -> `Latzbauern`, `Staatgsarchiven` -> `Staatssarchiven`.

Flag reasons: `ambiguous`, `weak_candidate`, `name_risk`, `short_word`, `no_candidate` (severity high for
lower-case words), `unknown_name_or_word` (capitalised, low), `suspect` (known word that looks like a frequent
OCR slip of a much more common one, e.g. `Fin` for `Ein`; low), `stray_letter`, `mixed_digits_letters`.

## Files

- `document.corrected.json`: copy of `document.json`; every unit has `text` (corrected), `text_raw`,
  `ocr_corrections`, `ocr_flags`. Blocks and lines keep the raw OCR (layout evidence). Top-level `ocr_correction`
  has the counts. Units whose block is `translation_status: exclude` are skipped.
- `ocr_corrections.json`: `corrections[]`: `unit`, `offset` (in `text_raw`), `before`, `after`, `rule`, `cost`; `key` with the rule `ligature`.
- `ocr_review.json`: `flags[]` with `key`, `unit`, `offset`, `token`, `reason`, `severity`, `candidates[]`,
  `context`, `resolution`; `accepted_words[]`; `resolved[]` (decisions kept between runs).

- `ocr_words.json` (since 0.79, `wordstore.py`): what `Fixer._look_up` found for each word, reused by the next run. A signature over
  the dictionaries, word lists, glossary files, options, library versions, `ocrfix.py` and `glossary.py` guards it; with any
  change all words are looked up again. `_look_up` must therefore depend on nothing else but the word. Safe to delete.

## Human review

The GUI (`python gui.py`, `GUI.md`) shows the corrections and flags per page: counts in the page list, every mark with its line, character range and box in the marks view, and the marks drawn on the page image (blue auto, red uncertain, amber watch, green human, light green forward autocorrect). Flagged words are decided in the window (right-click: accept as it is, replace with a candidate, accept everywhere; or accept all watch / uncertain words of a page); the decisions go to `review/ocr_decisions.json` and `ocrfix.py run --decisions FILE` applies them (same effect as `"resolution": "="` in `ocr_review.json`, but they survive a full re-run). Each decision also keeps a fingerprint of its unit's OCR text (`bases`, since 2026-11-19): when units are renumbered (scans added in front or in between), `ocr_decisions.remap` moves the decision to the unit that now has that text; a decision whose text changed or is no longer unique is set aside (`stale` in the file), never applied to another unit with the same number. Older decisions without a fingerprint keep their keys. The text of each unit can be edited in the window and saved (`review/unit_edits.json`); `ocrfix.py run --edits FILE` applies the edits after the automatic correction (`booktrans.py --edits`, passed by the GUI), so a re-run keeps them. An edit is tied to the hash of the unit's `text_raw` and is reported as stale, and not applied, when the OCR text changed.

Edit `ocr_review.json`: set a flag's `resolution` to the right word (or phrase), or `"="` to accept the word
as it is; add words to `accepted_words` to accept them everywhere. Run `ocrfix.py run` again: the decisions are
applied (rule `human`) and moved to `resolved`. A decision is tied to the unit, the word and its occurrence
number, so it stays valid as long as the unit text does not change.

## Known limits

- No sentence-level grammar or n-gram check (no free offline German n-grams of useful size, and LanguageTool
  needs Java and ~200 MB): ambiguous cases are flagged instead of decided by context.
- A real word produced by a slip (`Fin`, `Sie` for `Die`) is only caught by the `suspect` heuristic.
- Candidates from the frequency list are lower case; a split-off noun is not capitalised (`der mitte`).
- Names that are neither in the glossary nor in the vocabulary are flagged (low severity), never changed
  without evidence from the book. Fill the glossary/vocabulary to reduce flags.
- Digits misread as digits (3/5) are not detected.

## LLM-assisted review (stage 5b, `ocrreview.py`)

A separate script and a separate step: it only reads `document.corrected.json` and `ocr_review.json` and only
writes proposals into `ocr_review.json`; nothing changes in the text until a proposal becomes a `resolution`
and `ocrfix.py run` is run again.

For **each open flag, one request**: the instructions of `prompts/ocr_review_de.txt` (edit this file to change
the behaviour), the kind of text, the **whole text of the unit** (auto-corrected) with the flagged word marked
`⟦word⟧` and the other open flags of the unit marked `‹word›`, the checker's reason and candidates, and the
glossary names found in the text. The model answers one JSON object:
`{"decision": "replace"|"keep"|"unsure", "replacement": "...", "confidence": "high"|"medium"|"low", "reason": "..."}`.

Checks on the answer: valid JSON and decision (one retry with a remark otherwise, then `unsure`), a replacement
without line breaks and of sane length, a replacement equal to the word counts as `keep`, and the replacement is
looked up in the dictionaries: a word the dictionaries do not know can never be `high` (`in_dictionary` in the
record). The record is stored as `llm` in the flag (with the model name); `ocrfix.py run` keeps it when it
rewrites the review file. Answers are cached in `ocr_review.json.llm-cache.json` (key: model + prompt), so an
interrupted or repeated run asks only what changed.

Commands: `propose` (`--provider openai|anthropic`, `--endpoint`, `--model`, `--no-think`, `--extra-body`,
`--min-severity`, `--only UNIT...`, `--redo`, `--no-verify`, `--dry-run` prints the prompts), `show`, `accept`
(`--min-confidence`, default `high`; `--replace-only`; sets `resolution` and `resolved_by: llm`). The model
options are those of `translate.py` (LM Studio by default). Proposals below the chosen confidence stay open for
the human. The functions `collect`, `build_prompt`, `parse_answer`, `check`, `accept` are separate, so a step can be
swapped (another prompt, another selection of flags, another acceptance policy).
