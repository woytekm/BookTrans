#!/usr/bin/env python3
"""Stage 5: correct OCR errors in the German text of the units, offline, before translation.

    python ocrfix.py fetch                                   # download the dictionaries into ../../dictionaries/
    python ocrfix.py run output/book/document.json           # -> document.corrected.json, ocr_corrections.json, ocr_review.json
    python ocrfix.py text "Niederschlesten und Überzesten"   # try the checker on a string

What it does, per unit (text of a ``document.json`` unit, already dehyphenated by stage 4):

1. The text is cut into words.  A word is *known* when it is in the frequency list (SymSpell ``de-100k``),
   accepted by Hunspell (``de_DE_frami`` through the pure-Python ``spylls``), in the project vocabulary
   (``glossary/vocabulary.txt``), a glossary name, or a compound of known words.  Old spelling is accepted
   (``daß``, ``Thür``, ``Cultur`` are checked through their modern forms).
2. For an unknown word, candidates are generated with a *cost*:
   OCR confusions (``Binfassung`` -> ``Einfassung``: B for E, cost 0.7; ``fi`` for ``ß``; ``O8`` -> ``OS``),
   edit-distance neighbours (SymSpell), lost spaces (``nichtmehr`` -> ``nicht mehr``) and, as a last resort
   for the human, Hunspell suggestions.
3. **Conservative decision.**  A candidate is applied automatically only if its cost is at most
   ``AUTO_MAX`` and it beats the runner-up clearly.  Everything else is *flagged* with the best candidates
   (``ocr_review.json``) for a human.  A known word that looks like a frequent OCR confusion of a far more
   common word (``Fin`` for ``Ein``) is flagged as *suspect*, never changed.
   The numbers of the pictures are checked against each other over the whole book: one that is out of order where exactly one
   is missing was misread and is put right (``picture_numbers.py``).
4. Every automatic change is recorded (unit, offset, before, after, rule, cost) in ``ocr_corrections.json``.

The corrected file is a copy of ``document.json`` in which each unit has ``text`` (corrected), ``text_raw``
(original) and ``ocr_corrections``; the blocks and lines keep the raw OCR (they carry the layout).  Point
``translate.py`` at the corrected file.  Human decisions go into ``ocr_review.json`` (``resolution`` of a
flag: the right word, or ``"="`` to accept the word as it is; ``accepted_words`` accepts words everywhere)
and are applied on the next run.  See ``docs/OCR_CORRECTION.md``.

Needs ``spylls`` and ``symspellpy`` (``pip install spylls symspellpy``) and the dictionaries (``fetch``).
Without ``spylls`` only the frequency list and the vocabulary are used (more flags, fewer corrections).
"""
import argparse
import itertools
import json
import math
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import glossary as G   # noqa: E402
import log             # noqa: E402
import picture_numbers # noqa: E402
import typeface        # noqa: E402
import wordstore       # noqa: E402

ROOT = HERE.parent.parent
DICT_DIR = ROOT / 'dictionaries'
VOCAB = ROOT / 'glossary' / 'vocabulary.txt'
FIRST_NAMES = ROOT / 'glossary' / 'first_names.txt'
SOURCES = {
    'de-100k.txt': 'https://raw.githubusercontent.com/wolfgarbe/SymSpell/master/SymSpell.FrequencyDictionary/de-100k.txt',
    'de_DE_frami.dic': 'https://raw.githubusercontent.com/LibreOffice/dictionaries/master/de/de_DE_frami.dic',
    'de_DE_frami.aff': 'https://raw.githubusercontent.com/LibreOffice/dictionaries/master/de/de_DE_frami.aff',
}

MIN_AUTO_LEN = 5       # shorter unknown words are only flagged (too little evidence)
NAME_RISK_COST = 0.6   # a capitalised word may be a name: above this cost it is changed only if the candidate is a common word
NAME_RISK_COUNT = 10000
ATTESTED = 5           # a one-letter change of a capitalised word needs the replacement this many times in the book per misprint
AUTO_MAX = 1.0         # highest candidate cost that may be applied without a human
MARGIN = 0.29          # the best candidate must be this much cheaper than the runner-up ...
COMPOUND_PENALTY = 0.5  # a candidate known only as a compound of known words costs this much more
FREQ_RATIO = 50        # ... or this many times more frequent at equal cost
# Decision policies.  'strict' is the default; 'aggressive' (--aggressive) changes almost everything that has a
# candidate and flags only the really uncertain: no candidate at all, a candidate needing more than ~1.5 of cost,
# or a dead heat between candidates.
POLICIES = {
    'strict': dict(auto_max=AUTO_MAX, margin=MARGIN, freq_ratio=FREQ_RATIO, min_len=MIN_AUTO_LEN, name_risk=True),
    'aggressive': dict(auto_max=1.5, margin=0.1, freq_ratio=10, min_len=4, name_risk=False),
}
SUSPECT_RATIO = 500    # a known word is "suspect" when its OCR-confusion neighbour is this much more frequent
SUSPECT_MAX_FREQ = 20000   # ... and the word itself is rarer than this (counts of de-100k)

# OCR output -> intended text, cost (lower = more typical OCR slip).  Both directions of the common pairs.
CONFUSIONS = [
    ('B', 'E', .7), ('F', 'E', .6), ('K', 'E', .8), ('E', 'F', .7), ('E', 'B', .8),
    ('fi', 'ß', .5), ('B', 'ß', .7), ('f', 'ß', .9), ('ss', 'ß', .6),
    ('i', 't', .6), ('t', 'i', .6), ('l', 't', .8), ('t', 'l', .8), ('l', 'i', .7), ('i', 'l', .7),
    ('l', 'f', .6), ('z', 'g', .8), ('z', 'r', .7), ('r', 'z', .9), ('e', 'g', .9), ('g', 'e', .9), ('e', 'c', .6), ('c', 'e', .6),
    ('c', 'o', .8), ('o', 'c', .8), ('e', 'o', .9), ('a', 'o', .9), ('n', 'u', .5), ('u', 'n', .5),
    ('rn', 'm', .5), ('m', 'rn', .8), ('in', 'm', .8), ('ni', 'm', .9), ('li', 'h', .6), ('h', 'li', .6),
    ('h', 'b', .8), ('b', 'h', .8), ('ii', 'n', .7), ('ri', 'n', .8), ('vv', 'w', .5), ('cl', 'd', .6),
    ('d', 'cl', .8), ('s', 'f', .8), ('f', 's', .8), ('f', 'k', .9), ('k', 'E', .9),
    ('u', 'ü', .6), ('a', 'ä', .6), ('o', 'ö', .6), ('U', 'Ü', .6), ('A', 'Ä', .6), ('O', 'Ö', .6),
    ('ii', 'ü', .6), ('I', 'l', .6), ('l', 'I', .7), ('1', 'l', .8), ('0', 'O', .5), ('8', 'S', .7),
    ('5', 'S', .8), ('8', 'B', .8), ('0', 'o', .6),
]
CONF_BY_KEY = {}
for _o, _t, _c in CONFUSIONS:
    CONF_BY_KEY.setdefault(_o, []).append((_t, _c))

# Fraktur only.  Its ligatures are single pieces of type that the OCR takes for another letter (Schuß for Schutz, Stüke for
# Stücke, na> or nah for nach), and some of its letters look alike.  Tried on unknown words alone; what comes out is a
# correction with the rule 'ligature', which the GUI shows as one to look at.
LIGATURES = [('ß', 'tz'), ('kß', 'tz'), ('k', 'tz'), ('t', 'tz'), ('&>', 'ck'), ('>k', 'ck'), ('c>', 'ck'), ('>', 'ck'), ('k', 'ck'), ('chh', 'ch'), ('hch', 'ch'),
             ('h', 'ch'), ('sc', 'sch')]
LOOKALIKES = [('x', 'r'), ('f', 'k'), ('h', 'b'), ('g', 's'), ('y', 'u'), ('J', 'I'), ('V', 'P')]
LIGATURE_COST, LOOKALIKE_COST = 0.2, 0.7    # any number of ligatures (LIGATURE_STEPS) costs less than one letter
LIGATURE_STEPS = 3     # letters of one word that may be wrong
SHORT_COUNT = 100000   # a word of two or three letters becomes only a word as frequent as this
LIGATURE_SUSPECT = 20  # a known word is marked when it is this much rarer than what a ligature would make of it (Friß, Aufsaß)

STOP = set('''ab am an da du er es ob oder um zu so je im in ist und der die das den dem des ein eine einer
nicht mehr auch aber wie wenn nur noch bei mit von vor aus nach zum zur als wo ihr sie wir ihn uns
dass daß hier dort sehr viel man''' .split())
LINK = ['', 's', 'es', 'n', 'en', 'e', 'er', 'ns', 'ens']
SEG_STOP = STOP - {'er', 'es', 'du', 'ab', 'je', 'ob', 'ihr', 'sie', 'wir', 'uns', 'ihn', 'man', 'da', 'so', 'um', 'wo'}
ABBREV_GLUE = re.compile(r'(?<![A-Za-zÄÖÜäöüß])([A-Z])\.(?=[a-zäöüß]{2,})')
# (raised digits, the number of a footnote, are no part of the word they stand at)
TOKEN = re.compile(r"[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]+(?:-[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]+)*", re.U)
# the OCR writes > (or &>) for the ligature ck: part of the word it stands in
TOKEN_FRAKTUR = re.compile(r"(?:[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]|(?<=[^\W_\u00b9\u00b2\u00b3\u2070-\u2079])&?>|&?>(?=[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]))+(?:-(?:[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]|(?<=[^\W_\u00b9\u00b2\u00b3\u2070-\u2079])&?>|&?>(?=[^\W_\u00b9\u00b2\u00b3\u2070-\u2079]))+)*", re.U)
ROMAN = re.compile(r'^[IVXLCDM]+$')
# what stands right before a name: an initial (not "z. B."), a shortened first name or title, a title or a kind of place
BEFORE_NAME = re.compile(r'''(?:(?<![\w.])(?<!z\.)(?<!z\.\s)[A-ZÄÖÜ]\.|\b(?:Dr|Prof|Frhr|Wilh|Joh|Jos|Friedr|Heinr|Chr|Ph|Th|Aug|Ferd|Herm|Ludw)\.
    |\b(?:Herrn?|Frau|Bischofs?|Herzogs?|Herzogin|Grafen?|Gräfin|Fürst|Freiherr|Pfarrer|Baurat|Professor|Architekt|Kunstmaler|Bildhauer|Kreis))
    [\s-]*(?:(?:von|v\.)\s*)?$''', re.X | re.I)
ENDINGS = ('s', 'es', 'n', 'en', 'r', 'er', 'ern', 'ers')      # Neisse -> Neisser, Neisses


def dl_distance(a, b):
    """Damerau-Levenshtein (optimal string alignment) distance."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def recase(orig, cand):
    """Give a lower-case candidate the capitalisation pattern of the original token."""
    if len(orig) > 1 and orig.isupper():
        return cand.upper()
    if orig[:1].isupper():
        return cand[:1].upper() + cand[1:]
    return cand


# ---------------------------------------------------------------- dictionaries
def fetch(dest=DICT_DIR):
    dest.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        log.info('fetch', '%s' % name)
        with urllib.request.urlopen(url, timeout=120) as r:
            (dest / name).write_bytes(r.read())
    log.info('fetch', 'done: %s' % dest)


def ss_as_sz(tok):
    """The spellings with ß of a word in capitals, which have none: GROSSES -> großes."""
    if not tok.isupper() or 'SS' not in tok:
        return []
    parts = tok.lower().split('ss')
    return [''.join(p + j for p, j in zip(parts, js + ('',))) for js in itertools.product(('ss', 'ß'), repeat=min(len(parts) - 1, 4))
            if 'ß' in js] if len(parts) <= 5 else []


def load_first_names(path=FIRST_NAMES):
    if not Path(path).exists():
        return set()
    return {w.lower() for ln in Path(path).read_text(encoding='utf-8').splitlines() for w in ln.split('#')[0].split()}


class BookWords:
    """How often a word is printed in the book (raw OCR): what a real misreading and a rare name differ in."""

    def __init__(self, texts=()):
        self.all, self.capital = Counter(), Counter()
        self._own = None
        for t in texts:
            for m in TOKEN.finditer(t):
                for w in m.group(0).split('-'):
                    self.all[w.lower()] += 1
                    if w[:1].isupper():
                        self.capital[w.lower()] += 1
        sz, ss = (sum(n for w, n in self.all.items() if x in w) for x in ('ß', 'ss'))
        self.prints_sz = sz * 4 >= ss                 # False: the book writes Strasse, so "ss" is no sign of a name

    def own_part(self, lw, new):
        """A word the book prints on its own again and again, at the end of ``lw`` but not of ``new`` (Hof|baude)."""
        if self._own is None:
            self._own = {w for w, n in self.all.items() if n >= 3 and len(w) >= 5}
        return any(lw[i:] in self._own and not new.endswith(lw[i:]) for i in range(1, len(lw) - 4))


class Lexicon:
    """Word knowledge: frequency list, Hunspell, project vocabulary, glossary names."""

    def __init__(self, dict_dir=DICT_DIR, vocab=(VOCAB,), glossary_files=(), use_hunspell=True, freq_lines=None):
        from symspellpy import SymSpell
        self.freq = {}
        self.cased = {}      # lower -> proper form of vocabulary / glossary names
        self.names = set()   # lower-case vocabulary + glossary words (never "corrected")
        self.hs = None
        self._known, self._hs_cache = {}, {}
        self.sym = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
        lines = freq_lines
        fp = Path(dict_dir) / 'de-100k.txt'
        if lines is None and fp.exists():
            lines = fp.read_text(encoding='utf-8').splitlines()
        elif lines is None:
            log.info('ocrfix', 'WARNING: %s missing (run: python ocrfix.py fetch); only the vocabulary is used' % fp)
            lines = []
        for ln in lines:
            p = ln.split()
            if len(p) == 2 and p[1].isdigit():
                self.freq[p[0]] = int(p[1])
        self.total = float(sum(self.freq.values()) or 1)
        for path in vocab:
            if path and Path(path).exists():
                for ln in Path(path).read_text(encoding='utf-8').splitlines():
                    ln = ln.split('#')[0].strip()
                    if ln:
                        w = ln.split()
                        self.add_name(w[0], int(w[1]) if len(w) > 1 and w[1].isdigit() else 5000000)
        if glossary_files:
            for e in G.load(glossary_files):
                for nm in e['_names']:
                    for w in G.words(nm):
                        self.add_name(w, 5000000)
        for w, c in self.freq.items():
            self.sym.create_dictionary_entry(w, c)
        if use_hunspell and (Path(dict_dir) / 'de_DE_frami.dic').exists():
            try:
                from spylls.hunspell import Dictionary
                self.hs = Dictionary.from_files(str(Path(dict_dir) / 'de_DE_frami'))
            except ImportError:
                log.info('ocrfix', 'WARNING: spylls not installed (pip install spylls); Hunspell is not used')

    def add_name(self, word, count=5000000):
        lw = word.lower()
        self.names.add(lw)
        self.cased[lw] = word
        self.freq[lw] = max(self.freq.get(lw, 0), count)

    # --- knowledge
    def count(self, w):
        lw = w.lower()
        return max([self.freq.get(v, 0) for v in self._variants(lw)] or [0])

    @staticmethod
    def _variants(lw):
        """The word and its modern spellings (old orthography: ß, th, c)."""
        out = [lw]
        if 'ß' in lw:
            out.append(lw.replace('ß', 'ss'))
        for v in list(out):
            if 'th' in v:
                out.append(v.replace('th', 't'))
            if v.startswith('c') and len(v) > 4:
                out += ['k' + v[1:], 'z' + v[1:]]
        return out

    def _hs(self, w):
        r = self._hs_cache.get(w)
        if r is None:
            r = bool(self.hs and (self.hs.lookup(w) or self.hs.lookup(w.capitalize()) or self.hs.lookup(w.lower())))
            self._hs_cache[w] = r
        return r

    def _word(self, v):
        return v in self.freq or v in self.names or self._hs(v)

    def known_word(self, w):
        return any(self._word(v) for v in self._variants(w.lower()))

    def is_compound(self, lw, depth=0):
        """Known compound: parts of at least 4 letters joined by a linking element."""
        if len(lw) < 8 or depth > 2:
            return False
        for i in range(4, len(lw) - 3):
            left, right = lw[:i], lw[i:]
            for link in LINK:
                if link and not left.endswith(link):
                    continue
                core = left[:len(left) - len(link)] if link else left
                if len(core) >= 4 and self._part(core) and (self._part(right) or self.is_compound(right, depth + 1)):
                    return True
        return False

    def _part(self, p):
        return len(p) >= 4 and p not in STOP and (p in self.freq or p in self.names or self._hs(p))

    def inflected_name(self, w):
        """A name of the glossary with an ending: Neisser, Kreuzburger."""
        lw = w.lower()
        return w[:1].isupper() and any(lw.endswith(e) and len(w) - len(e) >= 5 and self.cased.get(lw[:-len(e)], '')[:1].isupper()
                                       for e in ENDINGS)

    def known(self, w):
        k = self._known.get(w)
        if k is None:
            k = self.known_word(w) or self.is_compound(w.lower()) or any(self._word(v) or self.is_compound(v) for v in ss_as_sz(w)) or self.inflected_name(w)
            self._known[w] = k
        return k


# ---------------------------------------------------------------- candidates
class Cand:
    __slots__ = ('text', 'cost', 'rule', 'count')

    def __init__(self, text, cost, rule, count=0):
        self.text, self.cost, self.rule, self.count = text, round(cost, 2), rule, count

    def as_dict(self):
        return {'text': self.text, 'cost': self.cost, 'rule': self.rule}


class Checker:
    def __init__(self, lex, suggest=True, policy='strict', fraktur=False):
        self.lex, self.suggest, self.fraktur = lex, suggest, fraktur
        self.pol = POLICIES[policy] if isinstance(policy, str) else policy
        self._sug = {}

    # --- A: OCR confusions, up to two substitutions
    def confusions(self, tok, max_cost=1.6):
        lex, seen, out = self.lex, {tok: 0.0}, []
        frontier = [(tok, 0.0)]
        for _ in range(2):
            nxt = []
            for word, base in frontier:
                for key, reps in CONF_BY_KEY.items():
                    start = 0
                    while True:
                        i = word.find(key, start)
                        if i < 0:
                            break
                        start = i + 1
                        for rep, c in reps:
                            v, cost = word[:i] + rep + word[i + len(key):], base + c
                            if cost > max_cost or seen.get(v, 9) <= cost:
                                continue
                            seen[v] = cost
                            nxt.append((v, cost))
                            if v.lower() == tok.lower():
                                continue
                            if lex.known_word(v):
                                out.append(Cand(v, cost, 'ocr_confusion', lex.count(v)))
                            elif lex.is_compound(v.lower()):
                                out.append(Cand(v, cost + COMPOUND_PENALTY, 'ocr_confusion', 0))
            if out:        # a single substitution is enough; do not pile up second ones
                break
            frontier = nxt[:150]
        return out

    # --- A2: Fraktur
    def ligatures(self, tok):
        """The known words that ``tok`` becomes with as few exchanged ligatures and letters (``LIGATURES``) as possible, the
        most frequent first; only that one when the others are far behind."""
        rules = [(a, b, LIGATURE_COST) for a, b in LIGATURES] + [(a, b, LOOKALIKE_COST) for a, b in LOOKALIKES]
        frontier, seen, found = {tok: 0.0}, {tok}, {}
        for _ in range(LIGATURE_STEPS):
            nxt = {}
            for word, base in frontier.items():
                for a, b, c in rules:
                    i = word.find(a)
                    while i >= 0:
                        v = word[:i] + b + word[i + len(a):]
                        if v not in seen and base + c < nxt.get(v, 99):
                            nxt[v] = base + c
                        i = word.find(a, i + 1)
            found = {v: c for v, c in nxt.items() if '>' not in v and self.lex.known(v)}
            if found:
                break
            frontier = dict(sorted(nxt.items(), key=lambda e: e[1])[:250])
            seen.update(frontier)
        out = sorted((Cand(v, c, 'ligature', self.lex.count(v)) for v, c in found.items()), key=lambda c: (-c.count, c.cost))
        if len(tok) <= 3:
            out = [c for c in out if c.count >= SHORT_COUNT]
        return out[:1] if len(out) > 1 and out[0].count >= self.pol['freq_ratio'] * max(out[1].count, 1) else out

    # --- B: edit distance in the frequency list
    def edits(self, tok):
        from symspellpy import Verbosity
        lw = tok.lower()
        n = len(lw)
        if n < 5:
            return []
        out = []
        for s in self.lex.sym.lookup(lw, Verbosity.ALL, max_edit_distance=1 if n < 8 else 2, include_unknown=False):
            if s.term != lw:
                t = self.lex.cased.get(s.term) or recase(tok, s.term)
                out.append(Cand(t, float(s.distance), 'edit_distance', s.count))
        return out

    # --- C: lost spaces
    def _seg_cost(self, seg):
        lex = self.lex
        if seg in SEG_STOP:
            return 2.5, True
        if len(seg) < 3:
            return None, False
        c = lex.count(seg)
        if c:
            return -math.log(c / lex.total), c >= 5000
        if len(seg) >= 7 and lex.known_word(seg):
            return 18.0, True
        return None, False

    def segmentation(self, tok):
        lw, n = tok.lower(), len(tok)
        if n < 6:
            return []
        INF = float('inf')
        best = [(INF, None, True)] * (n + 1)
        best[0] = (0.0, None, True)
        for i in range(n):
            if best[i][0] == INF:
                continue
            for j in range(i + 2, min(n, i + 26) + 1):
                c, good = self._seg_cost(lw[i:j])
                if c is None:
                    continue
                tot = best[i][0] + c + 4.0
                if tot < best[j][0]:
                    best[j] = (tot, i, best[i][2] and good)
        if best[n][1] is None:
            return []
        cuts, j = [], n
        while j:
            cuts.append(j)
            j = best[j][1]
        cuts = sorted(cuts)
        if len(cuts) < 2 or len(cuts) > 4:
            return []
        parts, prev = [], 0
        for c in cuts:
            parts.append(tok[prev:c])
            prev = c
        common = all(p.lower() in SEG_STOP or self.lex.count(p) >= 20000000 for p in parts)
        return [Cand(' '.join(parts), 0.5 if common else (1.0 if best[n][2] else 1.5), 'lost_space')]

    # --- D: Hunspell suggestions (slow; only to help the human)
    def hunspell(self, tok):
        hs = self.lex.hs
        if not (self.suggest and hs) or not 6 <= len(tok) <= 24:
            return []
        if tok not in self._sug:
            try:
                self._sug[tok] = list(itertools.islice(hs.suggest(tok), 6))
            except Exception:    # spylls can fail on odd input; this is only a hint
                self._sug[tok] = []
        out = []
        for s in self._sug[tok]:
            if ' ' in s or s.startswith('-'):
                continue
            d = dl_distance(tok.lower(), s.lower())
            if d <= 2:
                out.append(Cand(s, d + 0.2, 'hunspell', self.lex.count(s)))
        return out

    def candidates(self, tok, camel=True):
        if any(ch.isdigit() for ch in tok):
            return self._finish(tok, self.confusions(tok))
        seg = (self.camel(tok) if camel else []) or self.segmentation(tok)
        if len(tok) >= 14 and seg and seg[0].cost <= self.pol['auto_max']:
            return seg      # long unknown word that splits cleanly into known words: no need to look further
        cands = self.confusions(tok) + self.edits(tok) + seg
        if not any(c.cost <= self.pol['auto_max'] for c in cands):
            cands += self.hunspell(tok)
        return self._finish(tok, cands)

    def camel(self, tok):
        """``gewölbtesPortalmit`` / ``DieDurcbildung``: an inner capital after a lower-case letter starts a word."""
        cuts = [m.start() for m in re.finditer(r'(?<=[a-zäöüß])(?=[A-ZÄÖÜ])', tok)]
        if not cuts or len(tok) < 6:
            return []
        parts, prev = [], 0
        for c in cuts + [len(tok)]:
            parts.append(tok[prev:c])
            prev = c
        out, cost = [], 0.5
        for part in parts:
            if len(part) < 2 or self.lex.known(part) or (len(part) <= 3 and part[0].isupper()):
                out.append(part)
                continue
            sub = [c for c in self.candidates(part, camel=False)]
            b, _ = self.decide(sub, part)
            if not b:
                if sub and sub[0].cost <= 1.5:
                    b = sub[0]
                else:
                    return []
            out.append(b.text)
            cost += b.cost
        return [Cand(' '.join(out), cost, 'lost_space')]

    def _finish(self, tok, cands):
        lex = self.lex
        for c in cands:      # an exact project/glossary name is the better guess
            if c.text in lex.cased.values() and c.rule != 'lost_space':
                c.cost = round(max(c.cost - 0.3, 0.1), 2)
        best = {}
        caps = len(tok) > 1 and tok.isupper()
        for c in cands:
            if caps and c.rule != 'lost_space':
                c.text = c.text.upper()      # a heading in capitals: candidates in capitals, one per word
            if c.text == tok or c.text.lower() == tok.lower() and c.rule != 'ocr_confusion':
                continue
            if len(c.text) < 3 and len(tok) >= 3:
                continue        # never offer a one- or two-letter word for a longer one
            if c.text not in best or (c.cost, -c.count) < (best[c.text].cost, -best[c.text].count):
                best[c.text] = c
        return sorted(best.values(), key=lambda c: (c.cost, -c.count))

    def decide(self, cands, tok=''):
        """(candidate or None, reason) -- the conservative auto-correction rule."""
        if not cands:
            return None, 'no_candidate'
        b, pol = cands[0], self.pol
        if b.cost > pol['auto_max']:
            return None, 'weak_candidate'
        if len(tok) < pol['min_len'] and b.text not in self.lex.cased.values():
            return None, 'short_word'     # (a project/glossary name is evidence enough)
        if pol['name_risk'] and tok[:1].isupper() and b.cost > NAME_RISK_COST \
                and b.count < NAME_RISK_COUNT and b.rule != 'lost_space':
            return None, 'name_risk'
        if len(cands) > 1:
            s = cands[1]
            if s.cost - b.cost < pol['margin'] and not b.count >= pol['freq_ratio'] * max(s.count, 1):
                return None, 'ambiguous'
        return b, 'auto'

    def suspect(self, tok):
        """A known, rare word that is a typical OCR slip of a much more frequent word (Fin <- Ein)."""
        lex = self.lex
        lw = tok.lower()
        c = lex.count(lw)
        if len(lw) < 3 or c > SUSPECT_MAX_FREQ or tok in lex.names or lw in lex.names or lex.inflected_name(tok):
            return []
        out = []
        if self.fraktur:
            for key, rep in LIGATURES:
                i = tok.find(key)
                while i >= 0:
                    v = tok[:i] + rep + tok[i + len(key):]
                    if lex.count(v) >= LIGATURE_SUSPECT * max(c, 1) and lex.known_word(v):
                        out.append(Cand(v, LIGATURE_COST, 'suspect', lex.count(v)))
                    i = tok.find(key, i + 1)
        for key, reps in CONF_BY_KEY.items():
            i = tok.find(key)
            while i >= 0:
                for rep, cost in reps:
                    v = tok[:i] + rep + tok[i + len(key):]
                    vc = lex.count(v)
                    if vc >= SUSPECT_RATIO * max(c, 1) and lex.known_word(v) and v != tok:
                        out.append(Cand(v, cost, 'suspect', vc))
                i = tok.find(key, i + 1)
        best = {}
        for c in out:
            if c.text not in best or c.count > best[c.text].count:
                best[c.text] = c
        return sorted(best.values(), key=lambda c: -c.count)[:3]


# ---------------------------------------------------------------- text
class Fixer:
    def __init__(self, lex, suggest=True, accepted=(), aggressive=False, book=None, first_names=None, store=None, fraktur=False):
        self.lex = lex
        self.token = TOKEN_FRAKTUR if fraktur else TOKEN
        self.store = store or wordstore.WordStore()
        self.book = book or BookWords()
        self.first_names = load_first_names() if first_names is None else {w.lower() for w in first_names}
        self.aggressive = aggressive
        self.ck = Checker(lex, suggest, 'aggressive' if aggressive else 'strict', fraktur)
        self.accepted = {w.lower() for w in accepted}

    def process(self, text, unit_id='', resolutions=None):
        """-> (corrected_text, corrections[], flags[]).  Offsets refer to ``text``."""
        resolutions = resolutions or {}
        edits, flags, corrections, keys = [], [], [], {}
        for m in ABBREV_GLUE.finditer(text):
            edits.append((m.end(), m.end(), ' ', 'abbrev_space', 0.2, m.group(0), m.group(0) + ' '))
        occ = {}
        for tm in self.token.finditer(text):
            parts, pos = [], tm.start()
            for part in tm.group(0).split('-'):
                parts.append((pos, part))
                pos += len(part) + 1
            joined = ''.join(t for _, t in parts)
            if len(parts) > 1 and self.store.get('-' + joined, lambda: self.lex.known(joined)) and all(len(t) > 1 for _, t in parts):
                continue    # a hyphenated spelling of a known word
            for k, (start, tok) in enumerate(parts):
                end = start + len(tok)
                occ[tok] = occ.get(tok, 0) + 1
                key = '%s|%s|%d' % (unit_id, tok, occ[tok])
                followed_by_dot = text[end:end + 1] == '.'
                res = self._classify(tok, followed_by_dot)
                if res is None:
                    continue
                if key in resolutions:
                    r = resolutions[key]
                    if r and r != '=':
                        edits.append((start, end, r, 'human', 0.0, tok, r))
                    continue
                if tok.lower() in self.accepted:
                    continue
                kind, cand, cands = res
                sure = False
                if kind == 'fix' and self.ck.pol['name_risk'] and tok[:1].isupper() and tok.isalpha() \
                        and not (cand.rule == 'ligature' and cand.cost < LOOKALIKE_COST):      # nothing but ligatures: no name
                    why = self._maybe_name(tok, cand, text, start, end)
                    if why:
                        kind, sure = 'name_risk', why == 'name'
                if kind == 'fix':
                    edits.append((start, end, cand.text, cand.rule, cand.cost, tok, cand.text))
                    keys[start, end] = key
                else:
                    flags.append(self._flag(unit_id, tok, start, kind, cands, text, key))
                    if sure:
                        flags[-1]['severity'] = 'low'
        edits.sort(key=lambda e: (e[0], e[1]))
        out, last = [], 0
        for s, e, rep, rule, cost, before, after in edits:
            if s < last:
                continue
            out.append(text[last:s])
            out.append(rep)
            last = e
            corrections.append({'unit': unit_id, 'offset': s, 'before': before, 'after': after, 'rule': rule, 'cost': cost})
            if (s, e) in keys and rule == 'ligature':
                corrections[-1]['key'] = keys[s, e]              # to be confirmed by a human, like a flag
        out.append(text[last:])
        return ''.join(out), corrections, flags

    def _beside_name(self, text, start, end):
        """The words around say it is a name: ``F. Eitner``, ``Johann von Sitsch``, ``KASTNER, AUGUST``, ``Kreis Grottk``."""
        before = text[max(0, start - 40):start]
        if BEFORE_NAME.search(before):
            return True
        m = re.search(r'([^\W\d_]+)[\s-]+(?:(?:von|v\.)\s*)?$', before)
        if m and m.group(1)[:1].isupper() and m.group(1).lower() in self.first_names:
            return True
        m = re.match(r',\s*([^\W\d_]+)', text[end:end + 30])
        return bool(m and m.group(1).lower() in self.first_names)

    def _maybe_name(self, tok, cand, text, start, end):
        """Why a capitalised word keeps its spelling although there is a candidate: 'name' (the book says so), 'unsure'
        (nothing speaks for the candidate), '' (correct it).  A wrong name goes into the translation unseen, a flag is seen."""
        if cand.rule == 'lost_space':
            if re.search(r'[a-zäöüß][A-ZÄÖÜ]', tok):
                return ''
            if self.book.own_part(tok.lower(), cand.text.lower()):
                return 'name'
            parts = cand.text.lower().split()            # Museum in, Portal mit einer; not Rath manns dorf, Chor in ski
            return '' if parts[0] in STOP or parts[-1] in STOP or any(p in STOP and len(p) > 2 for p in parts) else 'unsure'
        lw, new = tok.lower(), cand.text.lower()
        n, attested = max(self.book.all[lw], 1), self.book.capital[new]
        if new.strip('.') == lw:                        # only the dot of an abbreviation is added
            return ''
        beside = self._beside_name(text, start, end)
        if cand.rule in ('ocr_confusion', 'ligature') or new in self.lex.cased:       # a typical slip, or a name of the glossary
            if attested or new in self.lex.cased:
                return ''
            again = n >= 2 and (self.book.prints_sz or lw != new.replace('ß', 'ss'))
            if beside or again or self.book.own_part(lw, new):
                return 'name'
            return 'unsure' if len(tok) < 9 and cand.count < NAME_RISK_COUNT else ''
        if beside or n >= 3 or self.book.own_part(lw, new):
            return 'name'
        return '' if attested >= ATTESTED * n else 'unsure'

    def _classify(self, tok, followed_by_dot):
        """``_look_up`` through the store.  What follows matters for single characters only, which cost nothing."""
        if len(tok) == 1:
            return self._look_up(tok, followed_by_dot)

        def work():
            r = self._look_up(tok, followed_by_dot)
            return r and [r[0], [[c.text, c.cost, c.rule, c.count] for c in r[2]]]
        r = self.store.get(tok, work)
        if r is None:
            return None
        cands = [Cand(*c) for c in r[1]]
        return r[0], cands[0] if r[0] == 'fix' else None, cands       # ``decide`` takes the first one or none

    def _look_up(self, tok, followed_by_dot):
        """None (fine) | ('fix', cand, cands) | (reason, None, cands).  Must depend on nothing but the word, the
        dictionaries and the options in ``store_signature``."""
        lex, ck = self.lex, self.ck
        has_digit = any(c.isdigit() for c in tok)
        if tok.isdigit() or ROMAN.match(tok) or len(tok) == 1 and followed_by_dot:
            return None
        if has_digit:
            if len(tok) < 2 or re.match(r'^\d+[a-z]?$', tok) or re.match(r'^\d+(?:st|nd|rd|th)$', tok):
                return None
            if tok.isalnum() and any(c.isalpha() for c in tok):
                cands = ck.candidates(tok)
                c, why = ck.decide(cands, tok)
                return ('fix', c, cands) if c else ('mixed_digits_letters', None, cands)
            return None
        if len(tok) == 1:
            if tok.lower() in ('a', 'o') or tok.isupper():
                return None
            return ('stray_letter', None, [])
        if len(tok) == 2 and (lex.known_word(tok) or tok.isupper()):
            return None
        if lex.known(tok):
            sus = ck.suspect(tok)
            return ('suspect', None, sus) if sus else None
        lig = ck.ligatures(tok) if ck.fraktur else []
        if len(lig) == 1:
            return 'fix', lig[0], lig
        if lig:
            return 'ambiguous', None, lig
        if '>' in tok:                                   # not a known word, but > is never anything else
            c = Cand(re.sub('[c&]?>k?', 'ck', tok), LIGATURE_COST, 'ligature')
            return 'fix', c, [c]
        if len(tok) <= 2:
            return None
        cands = ck.candidates(tok)
        c, why = ck.decide(cands, tok)
        if c:
            return 'fix', c, cands
        return why, None, cands

    @staticmethod
    def _flag(unit_id, tok, start, reason, cands, text, key):
        if reason == 'suspect':
            sev = 'low'
        elif reason in ('no_candidate',) and tok[:1].isupper() and start > 0:
            sev, reason = 'low', 'unknown_name_or_word'
        elif reason == 'no_candidate':
            sev = 'high'
        else:
            sev = 'medium'
        return {'key': key, 'unit': unit_id, 'offset': start, 'token': tok, 'reason': reason, 'severity': sev,
                'candidates': [c.as_dict() for c in cands[:4]],
                'context': text[max(0, start - 40):start + len(tok) + 40], 'resolution': None}


# ---------------------------------------------------------------- document
def load_review(path):
    if not Path(path).exists():
        return {}, []
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    res = {r['key']: r['resolution'] for r in d.get('resolved', [])}
    res.update({f['key']: f['resolution'] for f in d.get('flags', []) if f.get('resolution') is not None})
    return res, d.get('accepted_words', [])


def load_proposals(path):
    """LLM proposals (``llm``) of the flags of an earlier review file, by flag key (see ocrreview.py)."""
    if not Path(path).exists():
        return {}
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    return {f['key']: f['llm'] for f in d.get('flags', []) if f.get('llm')}


class Progress:
    """A line in the log every ``EVERY`` seconds: a book may take many minutes, and one paragraph half a minute."""
    EVERY = 10

    def __init__(self, total, store):
        self.total, self.store, self.unit = total, store, 0
        self._last = time.monotonic()
        store.on_new = self.show

    def show(self):
        if time.monotonic() - self._last >= self.EVERY:
            self._last = time.monotonic()
            log.info('ocrfix', 'unit %d of %d (%d%%), %d new words looked up' % (
                self.unit, self.total, 100 * (self.unit - 1) // max(self.total, 1), self.store.new))


def with_number(text, r, unit):
    """The text of a caption with its misread picture number put right (``picture_numbers.survey``) -> (text, [correction])."""
    if not r or text[r['start']:r['start'] + len(r['before'])] != r['before']:
        return text, []
    log.info('ocrfix', 'picture number %s read as %s: %s' % (r['after'], r['before'], text[:60]))
    return text[:r['start']] + r['after'] + text[r['start'] + len(r['before']):], [
        {'unit': unit, 'offset': r['start'], 'before': r['before'], 'after': r['after'], 'rule': 'picture_number', 'cost': 0.0}]


def run(doc, fixer, review_res=None, progress=None):
    """Correct ``doc['units']`` in place.  -> (corrections, flags)."""
    info = {}
    for p in doc['pages']:
        for b in p['blocks']:
            if b['kind'] == 'text' and b.get('unit_id') and b['unit_id'] not in info:
                info[b['unit_id']] = b.get('translation_status')
    all_c, all_f = [], []
    renumber = {r['unit']: r for r in picture_numbers.survey(doc)['repairs']}
    for i, u in enumerate(doc['units'], 1):
        if progress:
            progress.unit = i
        if info.get(u['unit_id'], 'translate') == 'exclude':
            continue
        u['text_raw'] = u['text']
        text, own = with_number(u['text'], renumber.get(u['unit_id']), u['unit_id'])
        new, cors, flags = fixer.process(text, u['unit_id'], review_res)
        cors = own + cors
        u['text'] = new
        u['ocr_corrections'] = cors
        u['ocr_flags'] = len(flags)
        all_c += cors
        all_f += flags
    return all_c, all_f


def apply_human_edits(doc, path):
    """Put the texts a human saved in the GUI (``review/unit_edits.json``, see ``unit_edits.py``) on the corrected units, so
    that a re-run reproduces them instead of overwriting them.  Edits whose OCR text changed are skipped (stale).
    -> ``{'applied': [...], 'stale': [...]}`` or ``None`` without a file."""
    if not path:
        return None
    import unit_edits
    import carry
    edits = unit_edits.load_edits(path)
    r = unit_edits.apply_edits(doc, edits)
    edits = unit_edits.rekey(edits, r)
    c = carry.carry_edits(doc, edits, carry.load_texts(Path(path).with_name('ocr_texts.json')))   # the GUI saves the result
    r = {'applied': sorted(set(r['applied']) | set(c['carried'])), 'stale': [k for k in edits['units'] if k.endswith('~stale')]}
    doc.setdefault('ocr_correction', {})['edits_applied'] = len(r['applied'])
    log.info('ocrfix', 'human edits: %d applied (%d of them carried over to a new OCR text), %d set aside' % (
        len(r['applied']), len(c['carried']), len(r['stale'])))
    return r


def store_signature(glossary_files, **options):
    """Identifies all that ``Fixer._look_up`` depends on besides the word."""
    from importlib import metadata
    for name in ('spylls', 'symspellpy'):
        try:
            options[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            options[name] = None
    return wordstore.signature([Path(DICT_DIR) / n for n in SOURCES] + [VOCAB] + list(glossary_files)
                               + [HERE / 'ocrfix.py', HERE / 'glossary.py'], **options)


def cmd_run(a):
    log.info('ocrfix', 'loading dictionaries')
    gl = a.glossary or ([str(p) for p in sorted((ROOT / 'glossary').glob('*.csv'))])
    lex = Lexicon(glossary_files=gl, use_hunspell=not a.no_hunspell)
    doc = json.loads(Path(a.document).read_text(encoding='utf-8'))
    out = Path(a.output) if a.output else Path(a.document).with_name('document.corrected.json')
    review_path = Path(a.review) if a.review else out.with_name('ocr_review.json')
    res, accepted = load_review(review_path)
    if a.decisions:                      # decisions made in the GUI (ocr_decisions.py) win over ocr_review.json
        import ocr_decisions
        import carry
        dec, moved, stale = ocr_decisions.remap(ocr_decisions.load_decisions(a.decisions), doc)
        found = carry.carry_decisions(dec, doc, carry.load_texts(Path(a.decisions).with_name('ocr_texts.json')), stale)
        stale = [k for k in stale if k not in found]
        res, accepted = ocr_decisions.merge(res, accepted, dec)
        log.info('ocrfix', 'GUI decisions: %d flags decided, %d words accepted%s%s%s' % (
            len(res), len(accepted), '; %d moved to renumbered units' % len(moved) if moved else '',
            '; %d carried over to a new OCR text' % len(found) if found else '',
            '; %d set aside (their text changed)' % len(stale) if stale else ''))
    proposals = load_proposals(review_path)
    fraktur = doc.get('typeface') == typeface.FRAKTUR or typeface.is_fraktur(doc.get('ocr_lang'))
    store = wordstore.WordStore(out.with_name(wordstore.NAME), store_signature(
        gl, suggest=not a.no_suggest, aggressive=a.aggressive, hunspell=not a.no_hunspell, fraktur=fraktur))
    fixer = Fixer(lex, suggest=not a.no_suggest, accepted=accepted, aggressive=a.aggressive, store=store, fraktur=fraktur,
                  book=BookWords(u['text'] for u in doc['units']))
    log.info('ocrfix', '%d units' % len(doc['units']))
    cors, flags = run(doc, fixer, res, Progress(len(doc['units']), store))
    store.save()
    log.info('ocrfix', '%d different words: %d known from the last run, %d looked up' % (store.reused + store.new, store.reused, store.new))
    for f in flags:                      # proposals of ocrreview.py survive a new run
        if f['key'] in proposals:
            f['llm'] = proposals[f['key']]
    doc['ocr_correction'] = {'version': 1, 'corrections': len(cors), 'flags': len(flags),
                             'mode': 'aggressive' if a.aggressive else 'strict', 'hunspell': bool(lex.hs), 'review_resolutions_applied': len(res)}
    apply_human_edits(doc, a.edits)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    out.with_name('ocr_corrections.json').write_text(json.dumps(
        {'schema': '1.0', 'corrections': cors}, ensure_ascii=False, indent=1), encoding='utf-8')
    resolved = [{'key': k, 'token': k.split('|')[1], 'resolution': v} for k, v in sorted(res.items())]
    review_path.write_text(json.dumps(
        {'schema': '1.0', 'accepted_words': sorted(set(accepted)), 'resolved': resolved,
         'note': 'Fill "resolution" of a flag with the right word, or "=" to accept the word; add words to accepted_words to accept them everywhere. Then run ocrfix.py again (decisions move to "resolved" and are kept).',
         'flags': flags}, ensure_ascii=False, indent=1), encoding='utf-8')
    by = {}
    for f in flags:
        by[f['severity']] = by.get(f['severity'], 0) + 1
    log.info('ocrfix', '%d corrections, %d flags %s -> %s' % (len(cors), len(flags), by or '', out))


def cmd_text(a):
    lex = Lexicon(glossary_files=a.glossary or [str(p) for p in sorted((ROOT / 'glossary').glob('*.csv'))], use_hunspell=not a.no_hunspell)
    fx = Fixer(lex, suggest=not a.no_suggest, aggressive=a.aggressive, fraktur=a.fraktur)
    new, cors, flags = fx.process(a.string, 'text')
    print(new)
    for c in cors:
        print('  fixed  %-22s -> %-22s %s %.1f' % (c['before'], c['after'], c['rule'], c['cost']))
    for f in flags:
        print('  FLAG   %-22s %s/%s %s' % (f['token'], f['reason'], f['severity'], ['%s(%.1f,%s)' % (c['text'], c['cost'], c['rule'][:4]) for c in f['candidates']]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('fetch', help='download the dictionaries')
    for name in ('run', 'text'):
        p = sub.add_parser(name)
        p.add_argument('--glossary', nargs='*')
        p.add_argument('--no-hunspell', action='store_true')
        p.add_argument('--aggressive', action='store_true', help='correct everything that has a candidate; flag only the really uncertain (see POLICIES)')
        p.add_argument('--no-suggest', action='store_true', help='skip the slow Hunspell suggestions')
        if name == 'run':
            p.add_argument('document')
            p.add_argument('-o', '--output')
            p.add_argument('--review')
            p.add_argument('--decisions', help='ocr_decisions.json written by the GUI: flags accepted or replaced by a human')
            p.add_argument('--edits', help='unit_edits.json written by the GUI: human texts that are applied after the correction')
        else:
            p.add_argument('string')
            p.add_argument('--fraktur', action='store_true', help='the text was printed in Fraktur')
    a = ap.parse_args()
    {'fetch': lambda a: fetch(), 'run': cmd_run, 'text': cmd_text}[a.cmd](a)


if __name__ == '__main__':
    main()
