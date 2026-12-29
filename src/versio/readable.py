"""Does an OCR text region hold at least one readable word?

Scan noise (paper texture, dirt, a crease, the speckle of a blank page, dot leaders) is often read by Tesseract as
strings of short letter groups: ``Se Sa EEE``, ``Br N``, ``FE HP LE era wer``.  Such a region has no word that is both
real and read with some certainty, so stage 4 excludes it (``exclude_reason: unreadable``, see ``stage4.mark_noise``);
a page left with no readable region is blank or unreadable.

A token (letters only, at least ``MIN_LETTERS``) is a *readable word* when it is

* a known German word (``ocrfix.Lexicon``: frequency list, Hunspell, project vocabulary, glossary names, compounds,
  old spelling) read with word confidence >= ``CONF_KNOWN``, or
* a known word of at least ``LONG_KNOWN`` letters that is not all capitals (``Allgemeines`` in a heading that Tesseract
  scored 8), or
* any token of at least ``LEN_CLEAR`` letters read with confidence >= ``CONF_CLEAR`` (names the dictionaries do not
  hold: ``Krummhübel``), or
* any token of at least ``LONG_MIXED`` letters, not all capitals, read with confidence >= ``CONF_LONG_MIXED``: names
  in a dot-leader table of contents that Tesseract scored 52-64 (``Fuchsbergbaude``, ``Baberhäuser``).  Noise gives
  short letter groups and capitals; on the Winterführer no noise region held a mixed-case token of 7+ letters.

One known word alone is not enough: on a speckled blank page (Winterführer, 672 noise regions) 27 regions contained a
dictionary word by chance (``LAGE``, ``IDEE``, ``DENN``, ``Nase``), all read with confidence below 60; none passed the
rules above, while every real text region of the same book did (a few rules and smudges read as ``EEE TEE`` went
with the noise).

Regions whose lines carry no word confidences (older stage files, hand-made test data) are not judged.
Without the dictionaries (``python ocrfix.py fetch``) only the last two rules are used.
"""
import re

MIN_LETTERS = 3
CONF_KNOWN = 60.0
LONG_KNOWN = 6
LEN_CLEAR = 5
CONF_CLEAR = 75.0
LONG_MIXED = 7
CONF_LONG_MIXED = 45.0

TOKEN = re.compile(r"[^\W\d_\u00b9\u00b2\u00b3\u2070-\u2079]+")
_lex = None
_lex_tried = False


def lexicon():
    """The OCR-correction lexicon, loaded once; None when the dictionaries or modules are missing."""
    global _lex, _lex_tried
    if not _lex_tried:
        _lex_tried = True
        try:
            import ocrfix
            if (ocrfix.DICT_DIR / 'de-100k.txt').exists():
                _lex = ocrfix.Lexicon()
        except Exception:                     # symspellpy missing, broken dictionary: judge without words
            _lex = None
    return _lex


def readable_word(token, conf, lex):
    if len(token) < MIN_LETTERS or conf is None:
        return False
    if len(token) >= LEN_CLEAR and conf >= CONF_CLEAR:
        return True
    if len(token) >= LONG_MIXED and not token.isupper() and conf >= CONF_LONG_MIXED:
        return True
    if lex is None or not lex.known(token):
        return False
    return conf >= CONF_KNOWN or (len(token) >= LONG_KNOWN and not token.isupper())


def _words(region):
    for ln in region.get('lines') or []:
        for w in ln.get('words') or []:
            if isinstance(w, dict) and w.get('conf') is not None:
                yield w.get('text') or '', float(w['conf'])


def judgeable(region):
    """True when the region's lines carry word confidences."""
    return any(True for _ in _words(region))


def readable_words(region, lex=None):
    """The readable words of a region (see the module text), in reading order."""
    out = []
    for text, conf in _words(region):
        for tok in TOKEN.findall(text):
            if readable_word(tok, conf, lex):
                out.append(tok)
    return out


def unreadable(region, lex=None):
    """True for a region that has word confidences but not one readable word."""
    return judgeable(region) and not readable_words(region, lex)
