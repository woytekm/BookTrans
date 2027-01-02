"""Choosing spreads (scans) to redo, shared by ``versio.py --redo`` and the run window.

A spec is a comma-separated list of scan names or numbers: ``0010``, ``10``, ``0012-0014``, ``12-14``,
``0010.tif``, ``scan_0012-scan_0014``.  A name matches the scan's file stem; a number matches the number at the end of the stem
(``scan_0010`` is 10).  ``spread_state`` says how far a scan got in a book folder.
"""
import functools
import json
import re
from pathlib import Path

import footnotes
import illustrations
import nonstandard
import picture_numbers
import scan_settings
import stray
import typeface
import version


class SpreadError(ValueError):
    pass


def _number(stem):
    m = re.search(r'(\d+)$', stem)
    return int(m.group(1)) if m else None


def select(spec, tiffs):
    """Stems of ``tiffs`` (paths) chosen by ``spec``, in scan order.  Raises SpreadError naming every item that
    matches no scan, so nothing is deleted on a typo."""
    stems = [Path(t).stem for t in tiffs]
    chosen, bad = set(), []
    for item in (s.strip() for s in (spec or '').split(',')):
        if not item:
            continue
        name = re.sub(r'\.tiff?$', '', item, flags=re.I)
        if name in stems:
            chosen.add(name)
            continue
        span = _name_range(name, stems)
        if span:
            chosen.update(span)
            continue
        m = re.fullmatch(r'(\d+)\s*(?:-\s*(\d+))?', name)
        if not m:
            bad.append(item)
            continue
        lo = int(m.group(1)); hi = int(m.group(2) or lo)
        if hi < lo:
            bad.append(item)
            continue
        hit = [s for s in stems if _number(s) is not None and lo <= _number(s) <= hi]
        if not hit:
            bad.append(item)
        chosen.update(hit)
    if bad:
        raise SpreadError('no scan matches %s (scans: %s)' % (', '.join(bad), describe(stems)))
    return [s for s in stems if s in chosen]


def _name_range(item, stems):
    """``scan_0010-scan_0012``: the scans from one name to the other, in folder order (names may hold hyphens)."""
    for k in [i for i, c in enumerate(item) if c == '-']:
        a, b = item[:k].strip(), item[k + 1:].strip()
        a, b = (re.sub(r'\.tiff?$', '', x, flags=re.I) for x in (a, b))
        if a in stems and b in stems and stems.index(a) <= stems.index(b):
            return stems[stems.index(a):stems.index(b) + 1]
    return None


def describe(stems):
    """Short list for messages: ``0001-0010`` when the numbers run without gaps, else the first few names."""
    nums = [_number(s) for s in stems]
    if stems and None not in nums and nums == list(range(nums[0], nums[0] + len(nums))):
        return '%s-%s' % (stems[0], stems[-1]) if len(stems) > 1 else stems[0]
    return ', '.join(stems[:6]) + (', ...' if len(stems) > 6 else '')


def compact(stems, all_stems):
    """``stems`` as a spec in scan order, consecutive numbers as ranges: ['0010','0011','0012','0015'] ->
    '0010-0012, 0015' (a range never spans a missing number).  Stems without a number are listed as they are."""
    chosen = [s for s in all_stems if s in set(stems)]
    parts, i = [], 0
    while i < len(chosen):
        j = i
        while (j + 1 < len(chosen) and _number(chosen[j]) is not None and _number(chosen[j + 1]) is not None
               and _number(chosen[j + 1]) == _number(chosen[j]) + 1):
            j += 1
        parts.append(chosen[i] if i == j else '%s-%s' % (chosen[i], chosen[j]))
        i = j + 1
    return ', '.join(parts)


def stamp_reading(stage_dir, settings=None):
    """Note in a spread's finished stages which reading (``version.READING``) made them, and with which settings of its
    own (``scan_settings.reading``)."""
    (Path(stage_dir) / 'reading.json').write_text(json.dumps({'reading': version.READING, 'version': version.__version__,
                                                              'fraktur_words': typeface.have_words(),
                                                              'settings': settings or {}}) + '\n', encoding='utf-8')


def with_new_settings(book_dir, stems, scans, layout):
    """The finished spreads whose own settings (``scans``: {stem: settings}) changed since they were read.  Those left out
    of the book are not among them."""
    return [s for s in stems if not (scans.get(s) or {}).get('leave_out') and spread_state(book_dir, s) == 'done'
            and scan_settings.changed(Path(book_dir) / 'stages' / s, scans.get(s), layout)]


def outdated(book_dir, stems):
    """The finished spreads read by an older version than the present reading (no note: from before 0.72), or, in a Fraktur
    book, without the better data for its words (``typeface.WORDS``) that are there now."""
    return list(outdated_why(book_dir, stems))


_BARE = {}                # document.json -> (its time and size, the scans picture_numbers.suspects found in it)


def _found_in(book_dir, known, find):
    """``find(document)`` for the finished book, kept in ``known`` until the document changes (the empty set without a book)."""
    path = Path(book_dir) / 'document.json'
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
        if known.get(str(path), (None,))[0] != key:
            known[str(path)] = key, find(json.loads(path.read_text(encoding='utf-8')))
        return known[str(path)][1]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def _without_caption(book_dir):
    """The scans of the finished book with a picture whose caption may have been missed."""
    return _found_in(book_dir, _BARE, picture_numbers.suspects)


_SHADED = {}              # document.json -> (its time and size, the scans illustrations.shaded_pictures found in it)


def _in_shade(book_dir):
    """The scans of the finished book where a dark corner of the sheet was taken for a photograph."""
    return _found_in(book_dir, _SHADED, lambda doc: illustrations.shaded_pictures(doc, book_dir))


_CUT = {}                 # document.json -> (its time and size, the scans footnotes.cut_off found in it)


def _cut_off(book_dir):
    """The scans of the finished book where the last line of a paragraph was taken for a footnote."""
    return _found_in(book_dir, _CUT, footnotes.cut_off)


_STRAY = {}               # document.json -> (its time and size, the scans stray.missed found in it)


def _missed_text(book_dir):
    """The scans of the finished book where text that stands alone may have been missed."""
    return _found_in(book_dir, _STRAY, lambda doc: stray.missed(doc, book_dir))


_BLANK = {}               # document.json -> (its time and size, the scans stray.read_nothing found in it)


def _from_blank(book_dir):
    """The scans of the finished book with a line in a text that was read on blank paper."""
    return _found_in(book_dir, _BLANK, lambda doc: stray.read_nothing(doc, book_dir))


_LISTS = {}               # document.json -> (its time and size, the scans nonstandard.suspects found in it)


def _unread_lists(book_dir):
    """The scans of the finished book where a table of contents was read as running text."""
    return _found_in(book_dir, _LISTS, nonstandard.suspects)


def outdated_why(book_dir, stems):
    """{scan: why it is ``outdated``}: ``version`` (read by an older reading), ``data`` (read by the present one, but before the
    better data for Fraktur were installed), ``shade`` (a dark corner of the sheet was taken for a picture), ``line`` (the last line of a
    paragraph was taken for a footnote), ``caption`` (it has a
    picture without a caption, and was read before the program looked again under such pictures), ``text`` (text that stands alone may
    have been missed, or a title was taken for a paragraph), ``blank`` (a text has a line that was read on blank paper) or
    ``list`` (a table of contents was read as running text)."""
    better = typeface.have_words() and typeface.load(book_dir).get('lang') == typeface.LANGS[typeface.FRAKTUR]
    out, bare = {}, _without_caption(book_dir)
    shaded = None
    for stem in stems:
        if spread_state(book_dir, stem) != 'done':
            continue
        try:
            note = json.loads((Path(book_dir) / 'stages' / stem / 'reading.json').read_text(encoding='utf-8'))
            made = int(note['reading'])
            if made >= version.READING and better and not note.get('fraktur_words'):
                out[stem] = 'data'
            else:
                by = version.version_tuple(str(note.get('version') or '0.0'))
                if by < version.SEES_SHADE and shaded is None:
                    shaded = _in_shade(book_dir)                 # looks at pictures: only when a scan was read that long ago
                if by < version.SEES_SHADE and stem in shaded:
                    out[stem] = 'shade'
                elif by < version.KEEPS_LAST_LINE and stem in _cut_off(book_dir):
                    out[stem] = 'line'
                elif stem in bare and by < version.LOOKS_AGAIN:
                    out[stem] = 'caption'
                elif by < version.FINDS_STRAY and stem in _missed_text(book_dir):    # looks at the pages, too
                    out[stem] = 'text'
                elif by < version.LEAVES_BLANK and stem in _from_blank(book_dir):
                    out[stem] = 'blank'
                if by < version.READS_LISTS and stem in _unread_lists(book_dir):
                    out[stem] = 'list'
        except (OSError, ValueError, KeyError, TypeError):
            made = 0
        if made < version.READING:
            out[stem] = 'version'
    return out


@functools.lru_cache(maxsize=4)
def _in_document(path, _mtime, _size):
    try:
        return frozenset(Path(str(p.get('source_tiff') or '')).stem for p in json.loads(Path(path).read_text(encoding='utf-8'))['pages'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return frozenset()


def not_in_book(book_dir, stems, redo=()):
    """The scans a run that only redoes ``redo`` leaves for later: not finished, and not in the book so far either.  One that is in
    the book but not finished (a redo was stopped) is not among them: without it its pages would go missing."""
    open_ = [s for s in stems if s not in redo and spread_state(book_dir, s) != 'done']
    doc = Path(book_dir) / 'document.json'
    if not open_ or not doc.exists():
        return open_
    st = doc.stat()
    have = _in_document(str(doc), st.st_mtime_ns, st.st_size)
    return [s for s in open_ if s not in have]


def spread_state(book_dir, stem):
    """'done' (stages 1-3 finished), 'incomplete' (started, not finished) or 'new'."""
    st = Path(book_dir) / 'stages' / stem
    if (st / 's3' / 'page_structure_stage3.json').exists():
        return 'done'
    return 'incomplete' if st.exists() else 'new'
