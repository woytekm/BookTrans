"""The project manager without its window (``gui_projects.py``): what is known of a project, moving its folders, clearing a finished one.

``notes`` and ``finished`` (the day) are kept in ``project.json``, so they stay with the project wherever it goes.  The list of the projects
is the program's (``gui.MainWindow.known_projects``).
"""
import errno
import filecmp
import os
import shutil
from pathlib import Path

import page_images
import spending
from project import Project, ProjectError, read_json, tiffs_in, write_json


def real(path):
    return os.path.realpath(os.path.expanduser(str(path)))


def inside(path, folder):
    """Whether ``path`` is ``folder`` or lies in it."""
    a, b = real(path), real(folder)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


# ---------------------------------------------------------------- what is known of a project
def summary(root, per_token=None):
    """{name: value} for the project manager.  Reads the whole book and measures the folder: not for the thread of the window.
    Raises ProjectError when the project cannot be read."""
    import translate
    p = Project.load(root)
    out = {'name': p.name, 'root': str(p.root), 'input': p.input_dir, 'created': str(p.data.get('created') or '')[:10],
           'finished': p.finished, 'notes': p.notes, 'bytes': p.data_bytes()}
    scans = tiffs_in(p.input_dir)
    out.update(scans=len(scans), scan_bytes=sum(t.stat().st_size for t in scans), input_there=os.path.isdir(p.input_dir))
    pages = done = texts = 0
    processed = p.files()['document'].exists()
    if processed:
        doc, _which = p.load_document()
        pages = len(doc['pages'])
        want = {u[0] for u in translate.collect(doc) if u[4] == 'translate' and u[1].strip()}
        texts = len(want)
        done = sum(1 for k, u in p.load_translations().items() if k in want and str(u.get('pl', '')).strip())
        drawn = sum(1 for pg in doc['pages'] if (p.render_dir / ('page_%03d_%s.png' % (pg['page'], pg.get('side', '')))).exists())
        out['missing'] = len(page_images.missing(p.book_dir()))
    else:
        drawn, out['missing'] = 0, 0
    pdf = sorted(p.render_dir.glob('*.pdf')) if p.render_dir.is_dir() else []
    out.update(processed=processed, pages=pages, texts=texts, translated=done, drawn=drawn, pdf=str(pdf[0]) if pdf else '',
               pdf_bytes=pdf[0].stat().st_size if pdf else 0, spent=spending.text(spending.read(root), per_token, p.translation['provider']))
    return out


def work_done(s):
    """The state of the book in a few words."""
    if not s['processed']:
        return 'not read yet'
    if not s['translated']:
        return 'read, not translated'
    part = 'translated' if s['translated'] >= s['texts'] else 'translated %d %%' % min(99, round(100 * s['translated'] / max(1, s['texts'])))
    return part + (', PDF' if s['pdf'] else ', rendered' if s['drawn'] >= s['pages'] else '')


# ---------------------------------------------------------------- moving
def check_move(old, new, projects):
    """Why the folder cannot be moved there, as a ProjectError."""
    old, new = Path(old), Path(new)
    if not old.is_dir():
        raise ProjectError('The folder %s is not there.' % old)
    if old.is_symlink():
        raise ProjectError('%s is a link to another folder. Move that folder instead.' % old)
    if real(old) in (real(Path.home()), real('/')) or inside(Path.home(), old):
        raise ProjectError('%s is not a folder of a project.' % old)
    if not new.name or new.name.startswith('.') or any(c in new.name for c in '/\\:*?"<>|'):
        raise ProjectError('"%s" cannot be the name of a folder.' % new.name)
    if not new.parent.is_dir():
        raise ProjectError('The folder %s is not there.' % new.parent)
    if inside(new.parent, old):
        raise ProjectError('A folder cannot be moved into itself.')
    if os.path.lexists(new) and not (new.exists() and os.path.samefile(old, new) and old.name != new.name):        # (only the case of letters differs)
        raise ProjectError('There is already something named %s.' % new)


def moved(path, old, new):
    """``path`` after the folder ``old`` became ``new``."""
    if not inside(path, old):
        return str(path)
    rest = os.path.relpath(real(path), real(old))
    return str(new) if rest == '.' else os.path.join(str(new), rest)


def _files(folder):
    for d, dirs, names in os.walk(folder):
        for n in names + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            yield os.path.join(d, n)


def _copy(old, new, tell):
    """A copy of a folder, each file compared with the original.  A file with two names (hard links) stays one."""
    files, size, seen = list(_files(old)), 0, set()
    for f in files:
        st = os.lstat(f)
        if (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            size += st.st_size
    if shutil.disk_usage(new.parent).free < size * 1.02 + 2 ** 28:
        raise ProjectError('There is not enough space in %s: %.1f GB are needed.' % (new.parent, size / 2 ** 30))
    done, known = 0, {}
    for d, dirs, _names in os.walk(old):
        os.makedirs(os.path.join(new, os.path.relpath(d, old)), exist_ok=True)
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
    for f in files:
        st, to = os.lstat(f), os.path.join(new, os.path.relpath(f, old))
        key = (st.st_dev, st.st_ino)
        if st.st_nlink > 1 and key in known:
            try:
                os.link(known[key], to)
                continue
            except OSError:                                    # a disk without hard links
                pass
        shutil.copy2(f, to, follow_symlinks=False)
        if not os.path.islink(f) and not filecmp.cmp(f, to, shallow=False):
            raise ProjectError('The copy of %s is not like the original.' % f)
        known[key] = to
        done += st.st_size
        if tell and tell(min(done, size), max(size, 1)) is False:
            raise page_images.Stopped()


def move_folder(old, new, projects, tell=None):
    """Move or rename a folder of a project, and change the paths in all ``projects`` (folders) that have something in it.  -> their
    new folders, in the same order.  On another disk it is copied, compared and only then removed.  Nothing is changed when it fails."""
    old, new = Path(os.path.abspath(os.path.expanduser(str(old)))), Path(os.path.abspath(os.path.expanduser(str(new))))
    check_move(old, new, projects)
    before = {str(r): str(r) for r in projects}
    change = {}
    for r in projects:                                         # (read before the folder goes)
        f = Path(r) / 'project.json'
        try:
            data = read_json(f)
        except (OSError, ValueError):
            continue
        fresh = _with_paths(data, old, new, Path(r))
        before[str(r)] = moved(r, old, new)
        if fresh != data:
            change[str(r)] = data, fresh
    copied = False
    try:
        os.rename(old, new)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise ProjectError('%s could not be moved: %s' % (old, e.strerror or e))
        part = new.with_name('.%s.moving' % new.name)
        if part.exists():
            raise ProjectError('There is %s from a move that was interrupted. Remove it first.' % part)
        try:
            _copy(old, part, tell)
            os.rename(part, new)
        except BaseException as e:
            shutil.rmtree(part, ignore_errors=True)            # our own copy, not finished
            if isinstance(e, OSError):
                raise ProjectError('%s could not be copied: %s' % (old, e.strerror or e))
            raise
        copied = True
    written = []
    try:
        for r, (data, fresh) in change.items():
            write_json(Path(before[r]) / 'project.json', fresh)
            written.append((r, data))
    except OSError as e:
        for r, data in written:
            write_json(Path(before[r]) / 'project.json', data)
        if copied:
            shutil.rmtree(new, ignore_errors=True)             # the original is still there
        else:
            os.rename(new, old)
        raise ProjectError('The project could not be changed: %s' % e)
    if copied:
        shutil.rmtree(old)
    return [before[str(r)] for r in projects]


def _with_paths(data, old, new, root):
    """The contents of ``project.json`` with every path in the folder that moves: the scans, the glossary files, the fonts."""
    def path(text, tail=''):
        text = str(text)
        if '@' in text and not os.path.exists(os.path.expanduser(text)):
            text, tail = text.rsplit('@', 1)[0], '@' + text.rsplit('@', 1)[1]
        full = os.path.expanduser(text)
        return (moved(full, old, new) if os.path.isabs(full) and inside(full, old) else text) + tail
    out = dict(data)
    if out.get('input_dir'):
        out['input_dir'] = path(out['input_dir'])
    if isinstance(out.get('translation'), dict) and str(out['translation'].get('glossary') or '').strip():
        out['translation'] = dict(out['translation'], glossary='; '.join(path(x.strip()) for x in str(out['translation']['glossary']).split(';') if x.strip()))
    if isinstance(out.get('render'), dict):
        out['render'] = {k: path(v) if (k == 'font' or k.endswith('_font')) and v else v for k, v in out['render'].items()}
    return out


# ---------------------------------------------------------------- clearing a finished project
def clearable(project):
    """What *Clear project data* of a finished project takes away: {'images': bytes, 'other': bytes, 'files': [paths of the other]}."""
    book, files = project.book_dir(), []
    files += sorted(f for f in (book / 'debug').glob('*.png')) if (book / 'debug').is_dir() else []
    files += sorted(f for f in (book / 'stages').rglob('debug*.png')) if (book / 'stages').is_dir() else []
    if project.render_dir.is_dir():
        from render import OWN_FILE
        pdf = any(project.render_dir.glob('*.pdf'))
        files += sorted(f for f in project.render_dir.glob('*.png')                 # without a PDF the drawn pages are the result
                        if f.name == 'compare.png' or OWN_FILE.fullmatch(f.name) and (pdf or f.name.startswith('compare')))
    size, seen = 0, set()
    for f in files:
        st = f.lstat()
        if (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            size += st.st_size
    return {'images': page_images.removable(book)[1], 'other': size, 'files': files}


def clear_finished(project, images=True, tell=None):
    """Remove the working files of a finished project -> {'removed': number of files, 'kept': {page image: why it stays}}.  What stays:
    every JSON file, with all corrections; the cut-out pictures; the small page images; the PDF."""
    if not project.finished:
        raise ProjectError('Only a finished project can be cleared this way.')
    res = page_images.remove(project.book_dir(), project.input_dir, tell) if images else {'removed': [], 'kept': {}}
    files = clearable(project)['files']
    for f in files:
        f.unlink()
    debug = project.book_dir() / 'debug'
    if debug.is_dir() and not any(debug.iterdir()):
        debug.rmdir()
    return {'removed': len(res['removed']) + len(files), 'kept': res['kept']}
