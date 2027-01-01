#!/usr/bin/env python3
"""Typesetting: fonts, pieces with break kinds, optimum-fit line breaking (no drawing, no page model).

Used by ``layout.py`` (the layout plan) and ``render.py`` (drawing).  All widths are in the units of the
font that was passed in; callers measure at 8x the working size for sub-pixel precision.
"""
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from PIL import ImageFont

HERE = Path(__file__).resolve().parent

try:
    import pyphen
    _HYPH = pyphen.Pyphen(lang='pl_PL')
except Exception:       # pyphen is optional: without it words are not hyphenated
    _HYPH = None

ROOT = HERE.parent.parent
DEFAULT_FONT_DIRS = [ROOT / 'fonts']
DEFAULT_FONTS_FILE = ROOT / 'config' / 'fonts.json'
BUILTIN_FONTS = {'regular': 'fonts/CrimsonText-Regular.ttf', 'bold': 'fonts/CrimsonText-SemiBold.ttf',
                 'italic': 'fonts/CrimsonText-Italic.ttf',
                 'fraktur': {'regular': 'fonts/GrenzeGotisch[wght].ttf@350', 'bold': 'fonts/GrenzeGotisch[wght].ttf@550',
                             'italic': 'fonts/GrenzeGotisch[wght].ttf@450'}}
FONT_SETS = ('auto', 'antiqua', 'fraktur')
# The bundled fonts by name: a font setting or option may be one of these names instead of a file ({kind: {name: file}}).
# All SIL OFL (fonts/OFL*.txt), all with the Polish letters.
LIBRARY = {
    'regular': {'Crimson Text': 'CrimsonText-Regular.ttf', 'Crimson Pro': 'CrimsonPro-Regular.ttf',
                'Crimson Pro Light': 'CrimsonPro-Light.ttf', 'Old Standard': 'OldStandard-Regular.ttf',
                'Libre Bodoni': 'LibreBodoni[wght].ttf@400', 'Besley': 'Besley[wght].ttf@400',
                'Archivo Narrow': 'ArchivoNarrow[wght].ttf@400', 'Abril Fatface': 'AbrilFatface-Regular.ttf',
                'Rum Raisin': 'RumRaisin-Regular.ttf',
                'Grenze Gotisch': 'GrenzeGotisch[wght].ttf@350'},
    'bold': {'Crimson Text SemiBold': 'CrimsonText-SemiBold.ttf', 'Crimson Text Bold': 'CrimsonText-Bold.ttf',
             'Crimson Pro SemiBold': 'CrimsonPro-SemiBold.ttf', 'Old Standard Bold': 'OldStandard-Bold.ttf',
             'Libre Bodoni Bold': 'LibreBodoni[wght].ttf@700', 'Besley Bold': 'Besley[wght].ttf@700',
             'Besley Black': 'Besley[wght].ttf@900', 'Besley Condensed Bold': 'BesleyCondensed-Bold.ttf',
             'Archivo Narrow Bold': 'ArchivoNarrow[wght].ttf@700',
             'Grenze Gotisch Bold': 'GrenzeGotisch[wght].ttf@550'},
    'italic': {'Crimson Text Italic': 'CrimsonText-Italic.ttf', 'Crimson Pro Italic': 'CrimsonPro-Italic.ttf',
               'Crimson Pro Light Italic': 'CrimsonPro-LightItalic.ttf', 'Old Standard Italic': 'OldStandard-Italic.ttf',
               'Libre Bodoni Italic': 'LibreBodoni-Italic[wght].ttf@400', 'Besley Italic': 'Besley-Italic[wght].ttf@400'}}
# the alternative fonts: other typefaces for marked words (<f2>, <f3>, <f4>; until 0.100 only <f2>, "font B"), and what they
# are when a book names none
EXTRA_FONTS = {'f2': 'Alt font 1', 'f3': 'Alt font 2', 'f4': 'Alt font 3'}
DEFAULT_EXTRA = {'f2': 'Archivo Narrow Bold', 'f3': 'Libre Bodoni Bold', 'f4': 'Rum Raisin'}
SINGLE_LETTER = {'a', 'i', 'o', 'u', 'w', 'z'}      # Polish: do not end a line with these
RMIN, RMAX = 0.75, 2.0           # allowed word-space stretch (1 = natural)


# ---------------------------------------------------------------- fonts
FAMILY_STYLES = {'bold': ('SemiBold', 'Bold', 'Medium'), 'italic': ('Italic', 'LightItalic', 'BookItalic')}


def font_spec(spec):
    """'path/Font.ttf' or 'path/Font[wght].ttf@300' (a variable font at that weight) -> (path, weight or None)."""
    s = str(spec)
    if '@' in s:
        path, w = s.rsplit('@', 1)
        try:
            return path, float(w.replace('wght=', ''))
        except ValueError:
            pass
    return s, None


def load_font(spec, size):
    path, wght = font_spec(spec)
    f = ImageFont.truetype(path, max(1.0, size))     # below half a pixel there is no font (a page drawn very small)
    if wght is not None:
        axes = f.get_variation_axes()
        f.set_variation_by_axes([wght if a.get('name', b'') in (b'Weight', 'Weight') or i == 0 else a['default']
                                 for i, a in enumerate(axes)])
    f.bt_spec = str(spec)
    return f


def family_of(regular, style):
    """A sibling of a regular font file for ``style`` (``X-Regular.ttf`` -> ``X-SemiBold.ttf`` / ``X-Italic.ttf``,
    ``X-Light.ttf`` -> ``X-LightItalic.ttf``), or None."""
    path, wght = font_spec(regular)
    p = Path(path)
    stem, suf = p.stem, p.suffix
    base, _, weight = stem.rpartition('-')
    if not base:
        base, weight = stem, ''
    if wght is not None:                              # a variable font: its italic sibling, same weight; bold = heavier
        if style == 'bold':
            return '%s@%g' % (path, min(900, wght + 300))
        for cand in (p.with_name(stem.replace('[', '-Italic[', 1) + suf), p.with_name(base + '-Italic' + suf)):
            if cand.exists():
                return '%s@%g' % (cand, wght)
        return None
    names = list(FAMILY_STYLES[style])
    if style == 'italic' and weight and weight not in ('Regular', 'Book'):
        names.insert(0, weight + 'Italic')
    for n in names:
        cand = p.with_name('%s-%s%s' % (base, n, suf))
        if cand.exists() and cand != p:
            return str(cand)
    return None


def library_font(name):
    """The file (``path`` or ``path@weight``) of a bundled font by its name in ``LIBRARY``, or None."""
    key = ' '.join(str(name or '').lower().split())
    for fonts in LIBRARY.values():
        for n, spec in fonts.items():
            if n.lower() == key:
                return str(ROOT / 'fonts' / spec)
    return None


def _resolve(spec, base=ROOT):
    known = library_font(spec)
    if known:
        return known
    path, wght = font_spec(spec)
    p = Path(os.path.expanduser(path))
    if not p.is_absolute():
        p = Path(base) / p
    return '%s@%g' % (p, wght) if wght is not None else str(p)


def default_fonts_file():
    """The file that names the default font: ``$VERSIO_FONTS`` or ``config/fonts.json``."""
    env = os.environ.get('VERSIO_FONTS', '').strip()
    return Path(os.path.expanduser(env)) if env else DEFAULT_FONTS_FILE


def font_set(choice, doc=None):
    """Which default font a book gets, 'antiqua' or 'fraktur': the choice, or for 'auto' the typeface of the original
    (``typeface`` of document.json; documents made before 0.69 have none: antiqua)."""
    if choice in FONT_SETS[1:]:
        return choice
    return 'fraktur' if (doc or {}).get('typeface') == 'fraktur' else 'antiqua'


def default_fonts(face='antiqua'):
    """The default font as {regular, bold, italic} specs (absolute paths; bold / italic None when the file does not
    name them), from ``default_fonts_file()``; the bundled fonts when there is no such file.  ``face`` 'fraktur': the
    file's ``fraktur`` set (without one, its ordinary font).  Raises
    ``ValueError`` for a file that cannot be read or names no regular font."""
    f = default_fonts_file()
    if not f.exists():
        if os.environ.get('VERSIO_FONTS', '').strip():
            raise ValueError('VERSIO_FONTS: %s does not exist' % f)
        data = BUILTIN_FONTS['fraktur'] if face == 'fraktur' else BUILTIN_FONTS
        return {k: _resolve(data[k]) for k in ('regular', 'bold', 'italic')}
    try:
        data = json.loads(f.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ValueError('cannot read %s: %s' % (f, e))
    if not isinstance(data, dict) or not str(data.get('regular') or '').strip():
        raise ValueError('%s names no "regular" font' % f)
    if face == 'fraktur' and data.get('fraktur'):
        data = data['fraktur']
        if not isinstance(data, dict) or not str(data.get('regular') or '').strip():
            raise ValueError('%s: "fraktur" names no "regular" font' % f)
    base = ROOT if f == DEFAULT_FONTS_FILE else f.parent
    return {k: (_resolve(str(data[k]).strip(), base) if str(data.get(k) or '').strip() else None)
            for k in ('regular', 'bold', 'italic')}


class Fonts:
    """The regular, bold and italic font of the rebuilt text.  Without a regular font: the configured default
    for ``face`` (``config/fonts.json`` or ``$VERSIO_FONTS``, see ``default_fonts``).  A font is a TTF/OTF path, or ``path@weight`` for a
    variable font, or the name of a bundled one (``LIBRARY``).  Without bold / italic, siblings of the regular file are used (``X-Regular.ttf`` ->
    ``X-SemiBold.ttf``, ``X-Italic.ttf``), else the regular font itself; nothing is mixed in from another family."""

    def __init__(self, regular=None, bold=None, italic=None, f2=None, face='antiqua', f3=None, f4=None):
        if not regular:                               # the configured default font (config/fonts.json)
            try:
                d = default_fonts(face)
            except ValueError as e:
                raise SystemExit('default font: %s' % e)
            regular = d['regular']
            bold = bold or d['bold']
            italic = italic or d['italic']
        regular, bold, italic, f2, f3, f4 = (library_font(x) or x for x in (regular, bold, italic, f2, f3, f4))
        extra = {'f2': f2, 'f3': f3, 'f4': f4}
        reg = str(regular)
        for spec in (reg, bold, italic, f2, f3, f4):
            if spec and not Path(font_spec(str(spec))[0]).is_file():
                raise SystemExit('font file not found: %s (pass --font, or set the default in %s)'
                                 % (font_spec(str(spec))[0], default_fonts_file()))
        self.paths = {'regular': reg,
                      'bold': str(bold) if bold else (family_of(reg, 'bold') or reg),
                      'italic': str(italic) if italic else (family_of(reg, 'italic') or reg)}
        for k, spec in extra.items():
            spec = str(spec) if spec else library_font(DEFAULT_EXTRA[k])
            self.paths[k] = spec if Path(font_spec(spec)[0]).is_file() else reg
        self._cache = {}
        self._ratios = {}
        self._lacks = {}
        self.typeset_cache = {}                        # paragraphs already broken into lines (flow.Flow)
        self.heading_scale = dict(HEADING_SCALE)

    @property
    def name(self):
        return Path(font_spec(self.paths['regular'])[0]).stem

    def get(self, style, size):
        """The font of ``style`` (regular, bold, italic, f2, f3, f4; ``sup_<style>``: that font at ``SUP_SCALE`` of the size, for
        superscripts; ``h<n>_<style>``: at ``heading_scale[n]`` of the size) at ``size`` px."""
        key = (style, round(size, 2))
        if key not in self._cache:
            if len(self._cache) > 2000:
                self._cache.clear()
            k, st = 1.0, style
            if st.startswith('sup_'):
                k, st = SUP_SCALE, st[4:]
            m = re.match(r'h([1-8])_', st)
            if m:
                k, st = k * self.heading_scale[int(m.group(1))], st[m.end():]
            self._cache[key] = load_font(self.paths[st], size * k)
        return self._cache[key]

    def set_heading_scale(self, scales):
        """Sizes of <h1>…<h8> (×; a dict 1..8, a sequence of eight, or the four of a project from before 0.94)."""
        new = dict(HEADING_SCALE)
        new.update(dict(enumerate(all_heading_sizes(scales), 1)) if isinstance(scales, (list, tuple)) else {int(k): v for k, v in scales.items()})
        if new != self.heading_scale:
            self.heading_scale = {k: float(v) for k, v in new.items()}
            self._cache.clear()
            self.typeset_cache.clear()

    def lacks(self, chars, style='regular'):
        """The characters of ``chars`` the font of ``style`` has no glyph for (it draws them all as the same box)."""
        key = (style, chars)
        if key not in self._lacks:
            f = self.get(style, 40)
            box = bytes(f.getmask('\uffff'))
            self._lacks[key] = ''.join(c for c in chars if bytes(f.getmask(c)) == box)
        return self._lacks[key]

    def ratios(self, style='regular'):
        if style in self._ratios:
            return self._ratios[style]
        f = self.get(style, 200)
        cap = -f.getbbox('H', anchor='ls')[1] / 200.0
        asc = -f.getbbox('dbl', anchor='ls')[1] / 200.0
        box = (f.getbbox('Hg', anchor='ls')[3] - f.getbbox('Hg', anchor='ls')[1]) / 200.0
        desc = f.getbbox('gjpqy', anchor='ls')[3] / 200.0
        x = -f.getbbox('x', anchor='ls')[1] / 200.0
        self._ratios[style] = {'cap': cap, 'asc': asc, 'box': box, 'desc': desc, 'x': x}
        return self._ratios[style]


# ---------------------------------------------------------------- typesetting
_REF = 800.0                     # pieces are measured once per text at this size and scaled (fonts scale linearly)
_PIECES = {}
_REF_FONTS = {}


def text_width(font, text):
    """``font.getlength(text)``, measured once per font and text: every layout asks for the same lines again."""
    known = font.__dict__.setdefault('bt_widths', {})
    w = known.get(text)
    if w is None:
        w = known[text] = font.getlength(text)
    return w


def pieces_of(text, font, track=0.0):
    """Split text into pieces with break kinds: space | glue | hard | soft | newline (a forced line break) | None (last).

    Widths are measured once per (font file, text) at a reference size and scaled to ``font.size``; the
    layout tries many sizes of the same paragraph, and measuring is the expensive part."""
    spec = getattr(font, 'bt_spec', None) or getattr(font, 'path', None)
    if not spec:
        return _pieces_of(text, font, track)
    key = (spec, getattr(font, 'index', 0), text)
    base = _PIECES.get(key)
    if base is None:
        rf = _REF_FONTS.get(spec)
        if rf is None:
            rf = _REF_FONTS[spec] = load_font(spec, _REF) if getattr(font, 'bt_spec', None) else ImageFont.truetype(spec, _REF)
        if len(_PIECES) > 20000:
            _PIECES.clear()
        base = _PIECES[key] = _pieces_of(text, rf, 0.0)
    k = font.size / _REF
    return [dict(p, w=p['w'] * k + track * len(p['t']), track=track) for p in base]


KEPT = '\ue020'                  # a space typed by a human beyond the ordinary word space (``keep_spaces``); never drawn


BLANK = '\ue021'                 # an empty line typed by a human (``keep_blank_lines``): a line of its own, never drawn


def keep_blank_lines(text):
    """A text typed by a human with ``BLANK`` on each of its empty lines, also before and after the words (one new line at
    the end is one empty line).  A line holding only tags is empty too.  One new line right before the last closing tags does
    not count: until 0.100 marking a whole line took its end into the tags, unseen."""
    text = re.sub(r'(?<!\n)\n((?:</\w+>)+)[ \t]*$', r'\1', text)
    if not strip_tags(text).strip():
        return text.strip()
    return '\n'.join(ln.rstrip() if strip_tags(ln).strip() else ln.strip() + BLANK for ln in text.split('\n'))


def drop_end_blanks(text):
    """The text without its empty lines at the end (a frame with nothing that moves below it)."""
    old = None
    while old != text:
        old, text = text, re.sub(r'\s*%s(?=(?:\s|</?\w+>)*$)' % BLANK, '', text)
    return text


def is_blank(line):
    """True for a typeset line that is an empty line typed by a human."""
    return all(p['t'] == BLANK for p in line['pieces'])


def keep_spaces(text):
    """A text typed by a human, with every space counted: of several in a row the first is the word space, the others -
    and those at the start of a line - become ``KEPT``.  Tags between them do not matter."""
    out, pos, after_space = [], 0, True
    for m in list(TAG.finditer(text)) + [None]:
        for c in text[pos:m.start() if m else len(text)]:
            if c in ' \u00a0':
                out.append(KEPT if after_space else ' ')
                after_space = True
            else:
                out.append(c)
                after_space = c == '\n'
        if m:
            out.append(m.group(0))
            pos = m.end()
    return ''.join(out)


def _words_and_breaks(text):
    """Words of a text and, per word, whether a forced line break (a newline typed by a human) follows it, how many kept
    spaces follow it and how many stand before it at the start of a line."""
    words, nl, extra, lead = [], [], [], []
    for k, seg in enumerate(text.split('\n')):
        if k and words and not nl[-1]:
            nl[-1] = True
        if KEPT not in seg:
            ws = seg.split()
            words += ws
            nl += [False] * len(ws)
            extra += [0] * len(ws)
            lead += [0] * len(ws)
            continue
        first, n = True, 0
        for part in re.findall(r'%s|[^\s%s]+' % (KEPT, KEPT), seg):
            if part != KEPT:
                words.append(part); nl.append(False); extra.append(0); lead.append(n)
                first, n = False, 0
            elif first:
                n += 1
            else:
                extra[-1] += 1
    return words, nl, extra, lead


def _add_spaces(pieces, extra, lead):
    """Note the kept spaces of a word on its pieces: ``xs`` after the last, ``ld`` before the first (``typeset`` gives them a width)."""
    if extra:
        pieces[-1]['xs'] = extra
    if lead:
        pieces[0]['ld'] = lead


def _pieces_of(text, font, track=0.0):
    words, nl, extra, lead = _words_and_breaks(text)
    merged = []                       # (word, glue_to_next)
    for i, w in enumerate(words):
        glue = w.lower().strip('.,;:') in SINGLE_LETTER and i + 1 < len(words) and len(w.strip('.,;:')) == 1 \
            and not nl[i]
        merged.append((w, glue))
    out = []
    for wi, (w, glue) in enumerate(merged):
        start = len(out)
        subs = re.split(r'(?<=[-–—])', w)          # hard break after hyphens / dashes
        for si, sub in enumerate(subs):
            parts = [sub]
            core = re.match(r'^(\W*)([^\W\d_]{6,})(\W*)$', sub)
            if _HYPH is not None and core:
                pre, word, post = core.groups()
                cuts = _HYPH.positions(word)
                if cuts:
                    bounds = [0] + list(cuts) + [len(word)]
                    parts = [word[a:b] for a, b in zip(bounds, bounds[1:])]
                    parts[0] = pre + parts[0]
                    parts[-1] = parts[-1] + post
            cum = 0.0; done = ''
            for pi, part in enumerate(parts):
                last_part = pi == len(parts) - 1
                if not last_part:
                    brk = 'soft'
                elif si < len(subs) - 1:
                    brk = 'hard'
                else:
                    brk = 'newline' if nl[wi] else ('glue' if glue else 'space')
                done += part
                wpart = font.getlength(done) - cum if len(parts) > 1 else font.getlength(part)
                cum += wpart
                out.append({'t': part, 'w': wpart + track * len(part), 'brk': brk, 'track': track})
        _add_spaces(out[start:], extra[wi], lead[wi])
    if out:
        out[-1]['brk'] = None
    return out


# ---------------------------------------------------------------- emphasis inside a paragraph
HTAGS = tuple('h%d' % n for n in range(1, 9))
TAGS = ('i', 'b', 'sp', 'sp2') + tuple(EXTRA_FONTS) + ('sup', 'c') + HTAGS   # italic, bold, Sperrsatz, alternative fonts, superscript, centred, heading sizes
TAG = re.compile(r'</?(%s)>' % '|'.join(TAGS))
# <h1>…<h8>: size × the text's size (a project can change them).  Until 0.93 there were four, 2.0 to 1.1: now <h4>…<h7>
HEADING_SCALE = {1: 4.0, 2: 3.2, 3: 2.5, 4: 2.0, 5: 1.6, 6: 1.3, 7: 1.1, 8: 0.9}
HEADING_RANGE = (0.5, 8.0)
_HSTYLE = re.compile(r'^(sup_)?h([1-8])_')
SP2_EM = 0.25                    # ... of <sp2>, letters set far apart as on title pages; its word spaces grow, too
SP_EM = 0.16                     # extra letter-spacing of <sp> (Sperrsatz, the German emphasis by spacing), in em
SUP_SCALE = 0.62                 # size of <sup> (a note number) relative to the line
SUP_RAISE = 0.36                 # how far <sup> sits above the baseline, in the line's size


def all_heading_sizes(sizes):
    """The sizes of <h1>…<h8>; the four of an older project (its <h1>…<h4>) become <h4>…<h7>, the new ones go by them."""
    s = [float(x) for x in sizes]
    if len(s) != 4:
        return s
    up = s[0] / HEADING_SCALE[4]
    return [min(HEADING_RANGE[1], round(HEADING_SCALE[n] * up, 2)) for n in (1, 2, 3)] + s + [min(HEADING_SCALE[8], s[3])]


def renumber_headings(text):
    """A text marked before 0.94: its <h1>…<h4> are <h4>…<h7> now, at the same sizes."""
    return re.sub(r'(</?h)([1-4])>', lambda m: '%s%d>' % (m.group(1), int(m.group(2)) + 3), text)


def has_tags(text):
    return TAG.search(text) is not None


SUP_DIGITS = '⁰¹²³⁴⁵⁶⁷⁸⁹'
_SUP_RUN = re.compile('[%s]+' % SUP_DIGITS)
_SUP_PLAIN = str.maketrans(SUP_DIGITS, '0123456789')


def note_digits(text, fonts):
    """Raised digits (``⁵``) as ``<sup>5</sup>`` when a font of the book lacks one of them - Crimson Text has ¹²³⁴ but not
    ⁵ to ⁹, which came out as empty boxes.  All of them are then set alike, from the ordinary digits."""
    styles = ('regular', 'bold', 'italic') + tuple(k for k in EXTRA_FONTS if '<%s>' % k in text)
    if not _SUP_RUN.search(text) or not any(fonts.lacks(SUP_DIGITS, st) for st in styles):
        return text
    out, inside = '', False
    for seg in re.split(r'(</?sup>)', text):
        if seg in ('<sup>', '</sup>'):
            inside = seg == '<sup>'
            out += seg
        elif inside:
            out += seg.translate(_SUP_PLAIN)
        else:
            out += _SUP_RUN.sub(lambda m: '<sup>%s</sup>' % m.group(0).translate(_SUP_PLAIN), seg)
    return out


def strip_tags(text):
    return TAG.sub('', text)


def upper_keep_tags(text):
    return ''.join(seg if TAG.fullmatch(seg) else seg.upper() for seg in re.split('(%s)' % TAG.pattern.replace('(', '(?:'), text))


def heading_level(tags):
    """The heading level (1-8) of characters inside these tags (the biggest wins), 0 outside any."""
    lv = [int(t[1]) for t in tags if len(t) == 2 and t in HTAGS]
    return min(lv) if lv else 0


def base_style(style):
    """A piece's style without its heading size (``h2_bold`` -> ``bold``, ``sup_h2_bold`` -> ``sup_bold``): a heading
    line is drawn at its own size, in the plain style."""
    m = _HSTYLE.match(style or '')
    return (m.group(1) or '') + style[m.end():] if m else style


def _style_of(base, tags):
    """The font style of characters inside ``tags``: an alternative font over bold over italic over the paragraph's; inside
    ``<h1>``…``<h8>`` the heading size of it (``h2_bold``); inside ``<sup>`` the superscript variant."""
    lv = heading_level(tags)
    if lv:
        s = 'h%d_%s' % (lv, _style_of(base, [t for t in tags if t not in HTAGS + ('sup',)]))
        return 'sup_' + s if 'sup' in tags else s
    extra = [t for t in tags if t in EXTRA_FONTS]
    if extra:
        s = extra[0]
    elif 'b' in tags:
        s = 'bold'
    elif 'i' in tags:
        s = 'italic'
    else:
        s = base
    return 'sup_' + s if 'sup' in tags else s


def styled_pieces(text, fonts_for, base_style, track=0.0, sp_track=0.0):
    """Pieces of a text with ``<i>``, ``<b>``, ``<sp>``, ``<f2>`` to ``<f4>``, ``<sup>`` runs (``fonts_for(style)`` gives the font at the measuring
    size).  A word in one run is split as usual (hyphenation, hard breaks); a word that changes style inside is one
    unbreakable group of pieces (break kind ``join`` between them).  Every piece carries ``tags`` (the open tags), and
    ``style`` / ``sp`` when they differ from the paragraph's."""
    chars, open_, faces = [], set(), []
    pos = 0
    for m in TAG.finditer(text):
        chars += [(c, frozenset() if c == BLANK else frozenset(open_)) for c in text[pos:m.start()]]
        name = m.group(1)
        if name in EXTRA_FONTS:                            # one typeface inside another: the inner one counts
            if not m.group(0).startswith('</'):
                faces.append(name)
            elif name in faces:
                del faces[len(faces) - 1 - faces[::-1].index(name)]
            open_ = {t for t in open_ if t not in EXTRA_FONTS} | set(faces[-1:])
        elif m.group(0).startswith('</'):
            open_.discard(name)
        else:
            open_.add(name)
        pos = m.end()
    chars += [(c, frozenset() if c == BLANK else frozenset(open_)) for c in text[pos:]]   # an empty line has the text's size
    words, cur, nl = [], [], []
    extra, lead, before = [], [], 0                       # kept spaces after a word, before one at the start of a line
    for c, t in chars + [(' ', frozenset())]:
        if c.isspace() or c == KEPT:
            if cur:
                words.append(cur); nl.append(False); cur = []
                extra.append(0); lead.append(before); before = 0
            if c == '\n' and words:
                nl[-1] = True
            elif c == KEPT and words and not nl[-1]:
                extra[-1] += 1
            elif c == KEPT:
                before += 1
        else:
            cur.append((c, t))
    lvl = [heading_level(w[0][1]) for w in words]         # a heading run, or a centred one, stands on its own lines
    mid = ['c' in w[0][1] for w in words]
    for wi in range(1, len(words)):
        if lvl[wi] != lvl[wi - 1] or mid[wi] != mid[wi - 1]:
            nl[wi - 1] = True
            if extra[wi - 1]:                             # spaces before a new size or a centred text begin its line
                lead[wi] += extra[wi - 1] + 1
                extra[wi - 1] = 0
    base_size = fonts_for(base_style).size
    more = lambda t: SP2_EM / SP_EM * sp_track if 'sp2' in t else sp_track if 'sp' in t else 0.0
    out = []
    plain = [''.join(c for c, _ in w) for w in words]
    for wi, w in enumerate(words):
        runs = []
        for c, t in w:
            if runs and runs[-1][1] == t:
                runs[-1][0] += c
            else:
                runs.append([c, t])
        word = plain[wi]
        glue = word.lower().strip('.,;:') in SINGLE_LETTER and wi + 1 < len(words) and len(word.strip('.,;:')) == 1
        end = None if wi == len(words) - 1 else ('newline' if nl[wi] else ('glue' if glue else 'space'))
        hs = 1.0
        if lvl[wi]:
            hs = fonts_for('h%d_%s' % (lvl[wi], base_style)).size / base_size
        if len(runs) == 1:
            t = runs[0][1]
            st = _style_of(base_style, t)
            tr = (track + more(t)) * hs
            ps = pieces_of(word, fonts_for(st), tr)
            ps[-1]['brk'] = end
        else:
            ps = []
            for ri, (rt, t) in enumerate(runs):
                st = _style_of(base_style, t)
                tr = (track + more(t)) * hs
                ps.append({'t': rt, 'w': text_width(fonts_for(st), rt) + tr * len(rt), 'brk': 'join', 'track': tr})
                ps[-1]['_t'] = t
            ps[-1]['brk'] = end
        if hs != 1.0:                         # the word space of a heading line is the heading's: carried in the word
            ps = _merge_soft(ps)              # and a heading word is never hyphenated
            for p in ps:
                p['hs'] = hs
            if end in ('space', 'glue'):
                ps[-1]['hx'] = (hs - 1.0) * fonts_for(base_style).getlength(' ')
                ps[-1]['w'] += ps[-1]['hx']
        elif mid[wi]:                         # nor is a centred one
            ps = _merge_soft(ps)
        if 'sp2' in w[-1][1]:                 # after the last letter: nothing at the end of a line, twice as much before a word
            wide = more(w[-1][1]) * hs
            on = end in ('space', 'glue') and 'sp2' in words[wi + 1][0][1]
            ps[-1]['w'] += wide if on else 0.0
            ps[-1]['hx'] = ps[-1].get('hx', 0.0) + wide * (2 if on else 1)
        _add_spaces(ps, extra[wi], lead[wi])
        for p in ps:
            t = p.pop('_t', runs[0][1])
            p['tags'] = tuple(sorted(t))
            st = _style_of(base_style, t)
            if st != base_style:
                p['style'] = st
            if 'sp' in t or 'sp2' in t:
                p['sp'] = True
        out += ps
    return out


def break_lines(pieces, widths, space, hyph_w, justify, rmin=RMIN, rmax=RMAX, uniform=False, same_from=None):
    """Optimum-fit line breaking. ``widths(line_no)`` gives each line's width; ``uniform``: every line after the
    first has the same width (the memo then ignores the line number, which keeps long ragged texts fast);
    ``same_from``: the same from this line number on.

    Returns a list of (first_piece, last_piece) or None if impossible.
    """
    n = len(pieces)
    if n == 0:
        return []
    INF = float('inf')
    # plain lists: reading single numbers out of numpy arrays made this loop several times slower
    brks = [p['brk'] for p in pieces]
    pw = [0.0] + np.cumsum([p['w'] for p in pieces]).tolist()
    trail = [p.get('sx', 0.0) for p in pieces]          # kept spaces at the end of a line take no room
    gapflag = [0] + np.cumsum([1 if b in ('space', 'glue') else 0 for b in brks]).tolist()
    # best[(a, line_no)] memo over start piece and line index (line index only matters through widths)
    memo = {}

    top = 1 if uniform else (max(1, same_from) if same_from is not None else n + 1)

    def solve(a, ln):
        if a >= n:
            return 0.0, None
        k = (a, ln if ln < top else top)
        if k in memo:
            return memo[k]
        W = widths(ln)
        best = (INF, None)
        for b in range(a, n):
            brk = brks[b]
            forced = brk == 'newline'                 # a line break typed by a human: the line ends here
            last = b == n - 1 or forced
            if not last and brk not in ('space', 'hard', 'soft'):
                continue
            w_pieces = pw[b + 1] - pw[a] - trail[b]
            gaps = gapflag[b] - gapflag[a]      # gaps strictly inside the line
            hw = hyph_w if (not last and brk == 'soft') else 0.0
            if w_pieces + hw + gaps * space * rmin > W + 0.01:
                break
            if last:
                natural = w_pieces + gaps * space
                if natural > W + 0.01:
                    continue
                cost = (150.0 if natural > 0.92 * W else 0.0) if justify else 100.0 * ((W - natural) / W) ** 2 * 0.2
            else:
                if justify:
                    if gaps == 0:
                        slack = W - w_pieces - hw
                        if slack > 0.1 * W:
                            continue
                        cost = 60.0 * (slack / W) ** 2 * 100
                    else:
                        r = (W - w_pieces - hw) / (gaps * space)
                        if r < rmin or r > rmax:
                            continue
                        cost = 120.0 * (r - 1) ** 2 if r >= 1 else 600.0 * (1 - r) ** 2
                else:
                    natural = w_pieces + gaps * space + hw
                    cost = 100.0 * ((W - natural) / W) ** 2
                if brk == 'soft':
                    cost += 35.0
            cost += 8.0
            rest, _ = solve(b + 1, ln + 1)
            if cost + rest < best[0]:
                best = (cost + rest, b)
            if forced:
                break
        memo[k] = best
        return best

    sys.setrecursionlimit(max(10000, n * 4))
    total, _ = solve(0, 0)
    if total == INF:
        return None
    lines, a, ln = [], 0, 0
    while a < n:
        _, b = solve(a, ln)
        lines.append((a, b)); a = b + 1; ln += 1
    return lines


def _merge_soft(pieces):
    """Pieces with the hyphenation points removed (a word is one piece again): for text that is never hyphenated."""
    out = []
    for p in pieces:
        if out and out[-1]['brk'] == 'soft':
            q = out[-1]
            out[-1] = dict(q, t=q['t'] + p['t'], w=q['w'] + p['w'], brk=p['brk'], **({'xs': p['xs']} if 'xs' in p else {}))
        else:
            out.append(dict(p))
    return out


def typeset(text, font, W, indent, justify, space_factor=1.0, track=0.0, widths=None, fonts_for=None, style='regular',
            uniform=None, hyphenate=True, same_from=None):
    """Lines for ``text``; each line is a dict with pieces, gap, hyphen flag and justification.

    ``widths``: optional callable ``line_no -> width`` (line slots of different widths, e.g. beside a
    figure); the first-line ``indent`` is subtracted from it.  Without it every line is ``W`` wide.
    ``fonts_for(style)`` (fonts at the measuring size) enables ``<i>``/``<b>``/``<sp>`` runs in ``text``; without it
    tags are dropped.  ``same_from``: every line from this number on has the same width.  ``hyphenate=False``: no word is split (captions, headings)."""
    if has_tags(text) and fonts_for is not None:
        pieces = styled_pieces(text, fonts_for, style, track, SP_EM * font.size)
    else:
        pieces = pieces_of(strip_tags(text), font, track)
    lead = 0                                          # empty lines typed above the text: the indent comes after them
    if BLANK in text:
        for p in pieces:
            if p['t'] == BLANK:
                p['w'] = 0.0
        lead = next((k for k, p in enumerate(pieces) if p['t'] != BLANK), 0)
    if pieces and 'c' in pieces[lead].get('tags', ()):   # a centred line has no paragraph indent
        indent = 0.0
    if not hyphenate:                                 # captions and headings: words are never split
        pieces = _merge_soft(pieces)
    space = text_width(font, ' ') * space_factor + track
    if KEPT in text:
        for p in pieces:
            if 'xs' in p or 'ld' in p:
                p['sx'], p['lw'] = (p.get(k, 0) * space * p.get('hs', 1.0) for k in ('xs', 'ld'))
                p['w'] += p['sx'] + p['lw']
    hyph_w = text_width(font, '-')
    base_widths = widths
    base = widths if widths is not None else (lambda ln: W)
    widths = lambda ln: base(ln) - (indent if ln == lead else 0.0)
    uni = (base_widths is None) if uniform is None else uniform
    if lead:
        same_from = lead + 1 if uni else None if same_from is None else max(same_from, lead + 1)
        uni = False
    lines = break_lines(pieces, widths, space, hyph_w, justify, uniform=uni, same_from=same_from)
    relaxed = False
    if lines is None:
        lines = break_lines(pieces, widths, space, hyph_w, justify, rmin=0.5, rmax=4.0, uniform=uni, same_from=same_from)
        relaxed = True
    if lines is None:                       # last resort: greedy, ragged
        lines = []; a = 0
        while a < len(pieces):
            b = a
            while b + 1 < len(pieces) and pieces[b]['brk'] != 'newline' \
                    and sum(p['w'] for p in pieces[a:b + 2]) + space * (b + 1 - a) <= widths(len(lines)):
                b += 1
            lines.append((a, b)); a = b + 1
        justify = False; relaxed = True
    out = []
    for ln, (a, b) in enumerate(lines):
        seg = pieces[a:b + 1]
        forced = seg[-1]['brk'] == 'newline'
        scale = max(p.get('hs', 1.0) for p in seg) if all('hs' in p for p in seg) else 1.0   # a heading line: drawn at this × the size
        middle = 'c' in seg[0].get('tags', ())              # <c>: centred, not justified
        last = b == len(pieces) - 1
        gaps = sum(1 for p in seg[:-1] if p['brk'] in ('space', 'glue'))
        hyph = (not last) and seg[-1]['brk'] == 'soft'
        wpieces = sum(p['w'] for p in seg) + (hyph_w if hyph else 0.0) - seg[-1].get('hx', 0.0) - seg[-1].get('sx', 0.0)
        width = widths(ln)
        gap = space
        if justify and not last and not forced and gaps and scale == 1.0 and not middle:   # a line ended by hand: like a last line
            gap = (width - wpieces - seg[-1].get('hx', 0.0)) / gaps
        out.append({'pieces': seg, 'gap': gap, 'space': space, 'hyphen': hyph, 'width': wpieces + gaps * gap,
                    'indent': indent if ln == lead else 0.0, 'last': last, 'forced': forced, 'scale': scale,
                    **({'center': True} if middle else {})})
    return out, relaxed


def line_words(line):
    """A typeset line as drawable words: ``[[text, width], ...]``; an entry gets a third element ``{style, track,
    join}`` when its style or letter-spacing differs from the paragraph's (``join``: no word space after it, the
    word goes on in another style).  Pieces of one word in one style are joined."""
    words, cur = [], None
    pieces = line['pieces']
    for i, p in enumerate(pieces):
        key = (base_style(p.get('style')), p['track'] if p.get('sp') else None)
        if p.get('lw'):                             # spaces typed at the start of a line: an empty word of their width
            words.append(['', p['lw'], {'join': True}])
            p = dict(p, w=p['w'] - p['lw'])
        if cur is not None and cur['key'] == key:
            cur['t'] += p['t']; cur['w'] += p['w']
        else:
            if cur is not None:                     # style change inside a word
                words.append(_entry(cur, join=True))
            cur = {'t': p['t'], 'w': p['w'], 'key': key}
        if p['brk'] in ('space', 'glue', 'newline') or i == len(pieces) - 1:
            words.append(_entry(cur, join=False)); cur = None
    return words


def _entry(cur, join):
    style, track = cur['key']
    meta = {}
    if style:
        meta['style'] = style
    if track is not None:
        meta['track'] = track
    if join:
        meta['join'] = True
    return [cur['t'], cur['w'], meta] if meta else [cur['t'], cur['w']]


def text_of(lines):
    """The text of typeset lines (to typeset the rest of a paragraph again, e.g. on the next page), with its
    ``<i>``/``<b>``/``<sp>`` tags and its forced line breaks (newlines)."""
    out, stack, space = '', [], ''
    for ln in lines:
        for p in ln['pieces']:
            tags = set(p.get('tags', ()))
            if tags != set(stack):
                keep = 0                              # close what ended (and what was opened inside it), properly nested
                while keep < len(stack) and stack[keep] in tags:
                    keep += 1
                out += ''.join('</%s>' % t for t in reversed(stack[keep:]))
                stack = stack[:keep]
                out += space; space = ''
                for t in sorted(tags - set(stack)):
                    out += '<%s>' % t
                    stack.append(t)
            out += space + KEPT * p.get('ld', 0) + p['t']; space = ''
            if p['brk'] in ('space', 'glue'):
                space = ' ' + KEPT * p.get('xs', 0)
            elif p['brk'] == 'newline':
                space = '\n'
        if ln['pieces'] and ln['pieces'][-1]['brk'] is None:
            space = ' '
    return (out + ''.join('</%s>' % t for t in reversed(stack))).strip()
