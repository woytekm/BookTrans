"""The steps of making a book, and which of them is next (toolkit-free; the row of buttons in the main window).

``steps(project, doc, uncertain)`` -> one ``Step`` per button.  A state is only claimed when the files show it: 'done',
'todo' (missing, or older than what it is made from), 'wait' (an earlier step has to come first) or '' (nothing to
say).  ``next_step`` is the first 'todo'.
"""
from collections import namedtuple

import spreads
import translate
from project import ProjectError, read_json, tiffs_in

Step = namedtuple('Step', 'key title state note')
TITLES = (('pipeline', 'Run pipeline…'), ('correct', 'Correct words…'), ('apply', 'Apply to text…'),
          ('translate', 'Translate…'), ('render', 'Render…'))
FILE_OPTIONS = ('--overrides', '--text-edits', '--figure-edits', '--pages', '--pdf')     # their files have a date, or: not settings


def _n(n, what):
    return '%d %s%s' % (n, what, '' if n == 1 else 's')


def _time(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _pipeline(p, doc):
    if not p.files()['document'].exists():
        return 'todo', 'not run yet'
    scans = tiffs_in(p.input_dir)
    if not scans:
        return 'done', 'finished'                      # the scans were moved away: the result is still there
    if len(scans) > 1 and doc:
        have = {str(pg.get('source_tiff') or '').rsplit('.', 1)[0] for pg in doc['pages']}
        new = [t.stem for t in scans if t.stem not in have and not (p.scans.get(t.stem) or {}).get('leave_out')
               and spreads.spread_state(p.book_dir(), t.stem) != 'done']
        if new:
            return 'todo', _n(len(new), 'new scan')
    redo = p.scans_to_redo()
    if redo:
        return 'todo', '%s to redo' % _n(len(redo), 'scan')
    return 'done', _n(len(scans), 'scan')


def _correct(p, uncertain):
    if uncertain is None:
        return '', ''
    if not uncertain:
        return 'done', 'none uncertain'
    started = p.edits_file.exists() or p.decisions_file.exists() or p.load_translations()
    return ('' if started else 'todo'), '%d uncertain' % uncertain


def _apply(p):
    if p.params['ocrfix'] == 'off':
        return '', 'switched off'
    if p.translation.get('source') == 'raw':
        return '', 'not used'
    f = p.files()
    made = _time(f['corrected'])
    if made is None:
        return 'todo', 'not done yet'
    if (_time(f['document']) or 0) > made:
        return 'todo', 'the scans changed'
    if any((_time(q) or 0) > made for q in (p.edits_file, p.decisions_file)):
        return 'todo', 'new corrections'
    return 'done', 'up to date'


def _translate(p, doc):
    tr = p.load_translations()
    if not tr:
        return 'todo', 'not run yet'
    if p.translation.get('source') == 'raw':
        doc = read_json(p.files()['document'])
    units = [(uid, text) for uid, text, _role, _upper, status in translate.collect(doc) if status == 'translate' and text.strip()]
    left = sum(1 for uid, text in units
               if not str(tr.get(uid, {}).get('pl', '')).strip() or tr[uid].get('source', text) != text
               or tr[uid].get('old'))
    if left:
        return 'todo', '%s to do' % _n(left, 'text')
    mark = p.prompt_mark()
    if any(tr[uid].get('own_prompt', '') != mark for uid, _text in units):
        return 'todo', 'prompt changed'
    return 'done', _n(len(units), 'text')


def _settings(argv):
    """The options of a render.py command that shape the pages, without the files whose dates are compared."""
    out, skip = [], False
    for a in argv[argv.index('--background'):] if '--background' in argv else []:
        if not skip and a not in FILE_OPTIONS:
            out.append(a)
        skip = a in FILE_OPTIONS
    return out


def _render(p, doc):
    times = [_time(p.render_dir / ('page_%03d_%s.png' % (pg['page'], pg.get('side', '')))) for pg in doc['pages']]
    missing = times.count(None)
    if missing == len(times):
        return 'todo', 'not run yet'
    if missing:
        return 'todo', _n(missing, 'page') + ' missing'
    f = p.files()
    made = min(times)
    if any((_time(q) or 0) > made for q in (f['document'], f['corrected'], p.translations_file, p.text_edits_file,
                                            p.overrides_file, p.figure_edits_file)):
        return 'todo', 'changed since'
    try:
        used = read_json(p.render_dir / 'report.json').get('arguments')          # not in a render before 0.85
    except (OSError, ValueError, AttributeError):
        used = None
    if used and _settings(used) != _settings([str(a) for a in p.render_command()]):
        return 'todo', 'settings changed'
    return 'done', _n(len(times), 'page')


def steps(p, doc=None, uncertain=None):
    """``doc``: the loaded document (None before the first run); ``uncertain``: words still marked uncertain in it."""
    checks = (lambda: _pipeline(p, doc), lambda: _correct(p, uncertain), lambda: _apply(p),
              lambda: _translate(p, doc), lambda: _render(p, doc))
    out, first = [], None
    for k, ((key, title), check) in enumerate(zip(TITLES, checks), 1):
        if first:
            state, note = 'wait', 'after step %d' % first
        elif doc is None and key != 'pipeline':
            state, note = '', ''                       # the document cannot be read: nothing to say
        else:
            try:
                state, note = check()
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, ProjectError):
                state, note = '', ''
            if state == 'todo':
                first = k
        out.append(Step(key, title, state, note))
    return out


def next_step(found):
    return next((s.key for s in found if s.state == 'todo'), None)
