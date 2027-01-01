"""Settings of single scans (no GUI toolkit, testable alone): what differs from the project's parameters.

Most scans of a book are alike; a cover, a blank leaf, a colour chart or one crooked page are not.  The settings live in
``project.json`` under ``scans``, by the scan's file stem, and only what was set is stored::

    "scans": {"0005": {"layout": "page", "picture": "all"}, "0018": {"straighten": {"R": 1.3}}, "0111": {"leave_out": true}}

* ``layout``      ``spread`` | ``page`` | ``crop`` instead of the project's
* ``picture``     ``all`` | ``left`` | ``right``: the page is not read and not translated, the render shows it as scanned
                  (left / right: one page of a spread)
* ``straighten``  degrees by page side (``L``, ``R``; ``P`` for a scan that is one page) where the measuring of the tilt starts
                  (``deskew.refine_by_hand``); positive: the text lines run down to the right; 0: leave the page as it is
* ``page_type``   what a page is, by page side: ``text`` or ``contents`` (a table of contents, ``contents.py``); missing:
                  the program decides.  It also decides what can be marked on the page (``areas.PAGE_TYPES``)
* ``areas``       parts of the scan marked by hand as text or as a picture, or as invalid: not part of the book (``areas.py``)
* ``leave_out``   the scan is not part of the book (its finished stages are kept)

``versio.py --scan-settings FILE`` reads them (``FILE``: a ``project.json`` or any JSON with ``scans``).  The settings a
scan was read with are noted in its ``stages/<scan>/reading.json``; ``changed`` compares, so that a run redoes the scans
whose settings were changed and no others.
"""
import json
from pathlib import Path

import areas as A

LAYOUTS = ('spread', 'page', 'crop')
PICTURES = ('all', 'left', 'right')
SIDES = ('L', 'R', 'P')
PAGE_TYPES = tuple(A.PAGE_TYPES)
MAX_TILT = 10.0


class ScanSettingsError(ValueError):
    pass


def sides_of(layout):
    return ('L', 'R') if layout == 'spread' else ('P',)


def check(s):
    """Validate the settings of one scan -> them without what says nothing.  Raises ScanSettingsError."""
    if not isinstance(s, dict):
        raise ScanSettingsError('the settings of a scan must be an object')
    extra = set(s) - {'layout', 'picture', 'straighten', 'page_type', 'areas', 'leave_out'}
    if extra:
        raise ScanSettingsError('unknown scan setting: %s' % ', '.join(sorted(extra)))
    out = {}
    if s.get('layout'):
        if s['layout'] not in LAYOUTS:
            raise ScanSettingsError('layout must be one of %s' % ', '.join(LAYOUTS))
        out['layout'] = s['layout']
    if s.get('picture'):
        if s['picture'] not in PICTURES:
            raise ScanSettingsError('picture must be one of %s' % ', '.join(PICTURES))
        out['picture'] = s['picture']
    tilt = {}
    if not isinstance(s.get('straighten') or {}, dict):
        raise ScanSettingsError('straighten must give degrees by page side')
    for side, v in (s.get('straighten') or {}).items():
        if side not in SIDES:
            raise ScanSettingsError('straighten: the page side must be one of %s' % ', '.join(SIDES))
        try:
            v = round(float(v), 2)
        except (TypeError, ValueError):
            raise ScanSettingsError('straighten must be a number of degrees')
        if not -MAX_TILT <= v <= MAX_TILT:
            raise ScanSettingsError('straighten must be from %g to %g degrees' % (-MAX_TILT, MAX_TILT))
        tilt[side] = v + 0.0
    if tilt:
        out['straighten'] = tilt
    types = s.get('page_type') or {}
    if not isinstance(types, dict) or set(types) - set(SIDES) or set(types.values()) - set(PAGE_TYPES) - {'', None}:
        raise ScanSettingsError('page_type must give %s by page side (%s)' % (' or '.join(PAGE_TYPES), ', '.join(SIDES)))
    types = {k: v for k, v in types.items() if v}
    if types:
        out['page_type'] = types
    marked = check_areas(s.get('areas') or [])
    if marked:
        out['areas'] = marked
    if s.get('leave_out'):
        out['leave_out'] = True
    return out


def check_areas(items):
    if not isinstance(items, list):
        raise ScanSettingsError('areas must be a list')
    out = []
    for a in items:
        if not isinstance(a, dict) or a.get('kind') not in A.KINDS:
            raise ScanSettingsError('the kind of an area must be one of %s' % ', '.join(A.KINDS))
        role = a.get('role') or ''
        if role and (role not in A.ALL_ROLES or a['kind'] != 'text'):
            raise ScanSettingsError('the role of a text area must be one of %s' % ', '.join(A.ALL_ROLES))
        turn = a.get('turn') or ''
        if turn and (turn not in A.TURNS or a['kind'] != 'text'):
            raise ScanSettingsError('the direction of a text area must be one of %s' % ', '.join(A.TURNS))
        face = a.get('face') or ''
        if face and (face not in A.FACES or a['kind'] != 'text'):
            raise ScanSettingsError('the typeface of a text area must be one of %s' % ', '.join(A.FACES))
        try:
            box = [round(float(v), 5) for v in a['box']]
            ok = len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            raise ScanSettingsError('the box of an area must be left, top, right, bottom as fractions of the scan')
        out.append(dict({'kind': a['kind'], 'box': box}, **({'role': role} if role else {}), **({'turn': turn} if turn else {}),
                        **({'face': face} if face else {}), **{k: True for k in ('invalid', 'found') if a.get(k)}))
    return out


def load(path):
    """{stem: settings} of a file with ``scans`` (``project.json``).  Raises ScanSettingsError."""
    try:
        scans = json.loads(Path(path).read_text(encoding='utf-8')).get('scans') or {}
        items = list(scans.items())
    except (OSError, ValueError, AttributeError) as e:
        raise ScanSettingsError('cannot read the scan settings in %s: %s' % (path, e))
    out = {}
    for stem, s in items:
        try:
            s = check(s)
        except ScanSettingsError as e:
            raise ScanSettingsError('%s: %s' % (stem, e))
        if s:
            out[stem] = s
    return out


def reading(s, layout):
    """The part of the settings that changes what is read from the scan, for a scan of the layout it is read with (a tilt
    for a side it does not have, or for a page kept from the reading, still counts: it moves the picture)."""
    s = s or {}
    own = s.get('layout') or layout
    out = {}
    if s.get('layout'):
        out['layout'] = s['layout']
    if s.get('picture'):
        out['picture'] = s['picture'] if own == 'spread' else 'all'
    tilt = {k: v for k, v in (s.get('straighten') or {}).items() if k in sides_of(own)}
    if tilt:
        out['straighten'] = tilt
    types = {k: v for k, v in (s.get('page_type') or {}).items() if k in sides_of(own) and not picture_of(out, k)}
    if types:
        out['page_type'] = types
    if s.get('areas') and out.get('picture') != 'all':
        out['areas'] = sorted(s['areas'], key=lambda a: a['box'])     # the order they were drawn in changes nothing
    return out


def picture_of(s, side):
    """Whether the page ``side`` of a scan with settings ``s`` stays a picture."""
    p = (s or {}).get('picture')
    return p == 'all' or bool(p) and p == {'L': 'left', 'R': 'right'}.get(side, p)


def stage1_args(s, layout):
    """Arguments of ``stage1.py`` for a scan (``layout``: the project's)."""
    r = reading(s, layout)
    out = ['--layout', r.get('layout') or layout]
    if r.get('picture'):
        out += ['--picture', r['picture']]
    if r.get('straighten'):
        out += ['--straighten=' + ','.join('%s=%g' % kv for kv in sorted(r['straighten'].items()))]     # "=": the value may start with "-"
    if r.get('page_type'):
        out += ['--page-type', ','.join('%s=%s' % kv for kv in sorted(r['page_type'].items()))]
    if r.get('areas'):
        out += ['--areas', json.dumps(r['areas'])]
    return out


def by_side(text, key, example):
    """'L=1.3,R=-0.5' -> {'L': '1.3', 'R': '-0.5'}, checked as the setting ``key``."""
    out = {}
    for part in (p.strip() for p in str(text or '').split(',')):
        if part:
            side, eq, v = part.partition('=')
            if not eq:
                raise ScanSettingsError('%s must look like %s' % (key, example))
            out[side.strip()] = v
    return check({key: out}).get(key, {})


def parse_straighten(text):
    return by_side(text, 'straighten', 'L=1.3,R=-0.5')


def parse_page_type(text):
    return by_side(text, 'page_type', 'L=contents,R=text')


def made_layout(stage_dir):
    """The layout a finished scan was read with, from its pages ('' unknown)."""
    try:
        pages = json.loads((Path(stage_dir) / 's1' / 'page_structure.json').read_text(encoding='utf-8'))['pages']
        return {'P': 'page', 'C': 'crop'}.get(pages[0]['side'], 'spread')
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return ''


def changed(stage_dir, s, layout):
    """True when a finished scan was read with other settings than ``s``.  A scan read before settings were noted (0.75)
    counts as read without any, except that a layout it already has is not a change."""
    want = reading(s, layout)
    try:
        made = json.loads((Path(stage_dir) / 'reading.json').read_text(encoding='utf-8')).get('settings')
    except (OSError, ValueError, AttributeError):
        made = None
    if made is None:
        made = {}
        if want.get('layout') and want['layout'] == made_layout(stage_dir):
            made['layout'] = want['layout']
    return made != want


def describe(s):
    """A short text for a list: 'single page, picture, straightened 1.3°'."""
    s = s or {}
    if s.get('leave_out'):
        return 'left out'
    out = []
    if s.get('layout'):
        out.append({'spread': 'spread', 'page': 'single page', 'crop': 'crop'}[s['layout']])
    if s.get('picture'):
        out.append('picture' if s['picture'] == 'all' or s.get('layout') in ('page', 'crop') else '%s page: picture' % s['picture'])
    if s.get('straighten'):
        out.append('straightened ' + ', '.join(('%s ' % k if k != 'P' else '') + '%g°' % v for k, v in sorted(s['straighten'].items())))
    if s.get('page_type'):
        out += ['%s%s page' % ('%s: ' % k if k != 'P' else '', v) for k, v in sorted(s['page_type'].items())]
    for kind in A.KINDS:
        n = sum(a['kind'] == kind and not a.get('invalid') for a in s.get('areas') or [])
        if n:
            out.append('%d %s area%s' % (n, kind, '' if n == 1 else 's'))
    n = sum(bool(a.get('invalid')) for a in s.get('areas') or [])
    if n:                                             # always last, after what else is set
        out.append('%d inv' % n)
    return ', '.join(out)
