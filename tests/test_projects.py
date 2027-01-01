"""The project manager without its window: page images made again, moving, clearing, what was spent."""
import errno
import json
import os
import shutil

import numpy as np
import pytest

pytest.importorskip('cv2')
pytest.importorskip('symspellpy')

import page_images as PI     # noqa: E402
import projects as PM        # noqa: E402
import small_book            # noqa: E402
import spending              # noqa: E402
from project import Project, ProjectError   # noqa: E402


@pytest.fixture(scope='module')
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp('small') / 'p'
    small_book.make(d)
    return d


@pytest.fixture()
def proj(made, tmp_path):
    shutil.copytree(made, tmp_path / 'p')
    p = Project.load(tmp_path / 'p')
    p.data['input_dir'] = str(tmp_path / 'p' / 'scans')
    p.save()
    return p


def full(p):
    return sorted(f.name for f in (p.book_dir() / 'pages').glob('*_full.png'))


# ---------------------------------------------------------------- page images
def test_page_images_are_removed_and_made_again_just_as_they_were(proj):
    book = proj.book_dir()
    before = {f.name: PI.pixels(f) for f in (book / 'pages').glob('*_full.png')}
    assert len(before) == 4
    doc = json.loads((book / 'stages' / 'demo_0001' / 's1' / 'page_structure.json').read_text())
    assert doc['pages'][0]['invalid'] and abs(doc['pages'][0]['deskew']['baseline_slope']) > .001      # the two hard cases are among them
    small = len(list((book / 'pages').glob('*.png'))) - 4
    seen = []
    res = PI.remove(book, proj.input_dir, lambda d, n: seen.append((d, n)))
    assert sorted(res['removed']) == sorted(before) and not res['kept'] and seen == [(1, 2), (2, 2)]
    assert not full(proj) and not list((book / 'stages').rglob('*_full.png')) and len(list((book / 'pages').glob('*.png'))) == small
    assert [n for n, _d in PI.missing(book)] == ['demo_0001', 'demo_0002'] and not PI.scans_gone(book, proj.input_dir)
    res = PI.restore(book, proj.input_dir)
    assert sorted(res['made']) == sorted(before) and not res['failed'] and not PI.missing(book)
    for n, old in before.items():
        assert np.array_equal(PI.pixels(book / 'pages' / n), old), n
    assert len(list((book / 'stages').rglob('*_full.png'))) == 4


def test_an_image_that_would_not_come_out_the_same_stays(proj):
    book = proj.book_dir()
    small_book.scan(os.path.join(proj.input_dir, 'demo_0002.tif'), 99)                # another scan under the same name
    os.remove(os.path.join(proj.input_dir, 'demo_0001.tif'))
    res = PI.remove(book, proj.input_dir)
    assert not res['removed'] and len(res['kept']) == 4 and len(full(proj)) == 4
    assert set(res['kept'].values()) == {'made again it is not the same', 'the scan cannot be read'}


def test_a_scan_that_was_changed_meanwhile_is_noticed(proj):
    book = proj.book_dir()
    PI.remove(book, proj.input_dir)
    small_book.scan(os.path.join(proj.input_dir, 'demo_0002.tif'), 99)
    res = PI.restore(book, proj.input_dir)
    assert len(res['made']) == 2 and all('not the one the book was made from' in v for v in res['failed'].values())
    assert full(proj) == sorted(res['made']) and not list((book / 'pages').glob('*.tmp'))
    os.remove(os.path.join(proj.input_dir, 'demo_0002.tif'))
    assert PI.scans_gone(book, proj.input_dir) == ['demo_0002.tif']


def test_stopping_removes_nothing_and_keeps_what_was_restored(proj, monkeypatch):
    monkeypatch.setattr(PI, 'WORKERS', 1)
    book = proj.book_dir()
    with pytest.raises(PI.Stopped):
        PI.remove(book, proj.input_dir, lambda d, n: False)
    assert len(full(proj)) == 4
    PI.remove(book, proj.input_dir)
    with pytest.raises(PI.Stopped):
        PI.restore(book, proj.input_dir, lambda d, n: False)
    assert len(full(proj)) == 2
    assert len(PI.restore(book, proj.input_dir)['made']) == 2


def test_the_images_of_a_scan_that_is_left_out_are_not_missing(proj):
    for f in (proj.book_dir() / 'pages').glob('demo_0002_*'):
        f.unlink()
    assert not PI.missing(proj.book_dir())


# ---------------------------------------------------------------- clearing
def test_clearing_a_finished_project_keeps_all_that_is_the_work(proj):
    with pytest.raises(ProjectError):
        PM.clear_finished(proj)
    proj.set_finished(True)
    stay = {f.relative_to(proj.root) for f in proj.root.rglob('*') if f.is_file() and (f.suffix in ('.json', '.pdf', '.tif') or 'figures' in f.parts)}
    sizes = PM.clearable(proj)
    assert sizes['images'] > sizes['other'] > 0
    before = proj.data_bytes()
    res = PM.clear_finished(proj)
    assert res['removed'] == 4 + len(sizes['files']) and not res['kept'] and proj.data_bytes() < before - .9 * sizes['images']
    assert all((proj.root / f).is_file() for f in stay)
    assert (proj.render_dir / 'mine.png').exists() and not (proj.render_dir / 'page_001_L.png').exists()        # only what Versio drew
    assert not (proj.book_dir() / 'debug').exists() and PM.clearable(proj) == {'images': 0, 'other': 0, 'files': []}


def test_clearing_can_keep_the_page_images_and_keeps_drawn_pages_without_a_pdf(proj):
    proj.set_finished(True)
    (proj.render_dir / 'book.pdf').unlink()
    PM.clear_finished(proj, images=False)
    assert len(full(proj)) == 4 and (proj.render_dir / 'page_001_L.png').exists() and not (proj.render_dir / 'compare_page_001.png').exists()


# ---------------------------------------------------------------- moving
def _two(proj, tmp_path):
    """A second project that uses the scans of the first."""
    other = tmp_path / 'q'
    other.mkdir()
    data = dict(proj.data, translation=dict(proj.data.get('translation') or {}, glossary='%s; /somewhere/g.tsv' % (proj.root / 'own.tsv')),
                render=dict(proj.data.get('render') or {}, font=str(proj.root / 'fonts' / 'a.otf') + '@wght=500'))
    (other / 'project.json').write_text(json.dumps(data))
    return str(other)


def test_a_moved_folder_is_changed_in_every_project_that_uses_it(proj, tmp_path):
    other, old, new = _two(proj, tmp_path), str(proj.root), tmp_path / 'else' / 'Kirchen'
    new.parent.mkdir()
    places = PM.move_folder(old, new, [old, other, '/not/there'])
    assert places == [str(new), other, '/not/there'] and not os.path.exists(old)
    p, q = Project.load(new), Project.load(other)
    assert p.input_dir == q.input_dir == str(new / 'scans') and p.book_dir().is_dir()
    assert q.data['translation']['glossary'] == '%s; /somewhere/g.tsv' % (new / 'own.tsv')
    assert q.data['render']['font'] == str(new / 'fonts' / 'a.otf') + '@wght=500'
    assert PM.move_folder(p.input_dir, new.parent / 'scans', places)[0] == str(new)                     # the scans alone
    assert Project.load(new).input_dir == str(new.parent / 'scans')


def _other_disk(monkeypatch):
    real = os.rename

    def rename(a, b):
        if not str(a).endswith('.moving'):
            raise OSError(errno.EXDEV, 'other disk')
        real(a, b)
    monkeypatch.setattr(PM.os, 'rename', rename)


def test_to_another_disk_a_folder_is_copied_compared_and_then_removed(proj, tmp_path, monkeypatch):
    old, new = str(proj.root), tmp_path / 'K'
    names, size = sorted(str(f.relative_to(old)) for f in proj.root.rglob('*')), proj.data_bytes()
    os.symlink('scans', proj.root / 'link')
    _other_disk(monkeypatch)
    seen = []
    assert PM.move_folder(old, new, [old], lambda d, n: seen.append(d / n)) == [str(new)]
    assert not os.path.exists(old) and os.path.islink(new / 'link') and seen == sorted(seen) and seen[-1] == 1
    assert sorted(str(f.relative_to(new)) for f in new.rglob('*') if f.name != 'link') == names
    assert abs(Project.load(new).data_bytes() - size) < 2000                                            # files with two names stayed one


def test_a_move_that_fails_or_is_stopped_changes_nothing(proj, tmp_path, monkeypatch):
    old, new = str(proj.root), tmp_path / 'K'
    before = (proj.root / 'project.json').read_bytes()

    def same():
        return (proj.root / 'project.json').read_bytes() == before and not new.exists() and not list(tmp_path.glob('.*moving'))
    fail = lambda *_a, **_k: (_ for _ in ()).throw(OSError(28, 'full'))
    with monkeypatch.context() as m:
        m.setattr(PM, 'write_json', fail)
        with pytest.raises(ProjectError):
            PM.move_folder(old, new, [old])
        assert same()
    with monkeypatch.context() as m:
        _other_disk(m)
        with pytest.raises(PI.Stopped):
            PM.move_folder(old, new, [old], lambda d, n: False)
        assert same()
        m.setattr(PM.filecmp, 'cmp', lambda *a, **k: False)
        with pytest.raises(ProjectError, match='not like the original'):
            PM.move_folder(old, new, [old])
        assert same()
        m.setattr(PM.shutil, 'disk_usage', lambda _p: type('U', (), {'free': 5}))
        with pytest.raises(ProjectError, match='not enough space'):
            PM.move_folder(old, new, [old])
        assert same()


def test_what_cannot_be_moved(proj, tmp_path):
    for old, new, why in ((proj.root, proj.root / 'scans' / 'x', 'into itself'), (proj.root, tmp_path, 'already something'),
                          (proj.root, tmp_path / 'no' / 'x', 'not there'), (tmp_path / 'no', tmp_path / 'x', 'not there'),
                          (proj.root, tmp_path / '.x', 'name of a folder'), (os.path.expanduser('~'), tmp_path / 'x', 'not a folder of a project')):
        with pytest.raises(ProjectError, match=why):
            PM.check_move(old, new, [])


# ---------------------------------------------------------------- what was spent
def test_every_request_is_noted_and_the_time_before_is_estimated(proj, monkeypatch):
    import translate
    monkeypatch.setattr(spending, 'ledger', None)
    translate._note_usage(1, 10, 100, 0, 0, 'm', .5)                                                    # of no project: nowhere
    (proj.translation_dir / 'translations.cache.json').write_text(json.dumps({'_meta': {}, 'a': {'pl': 'x' * 1200}}))
    spending.use(proj.root)
    translate._note_usage(1, 10, 100, 0, 0, 'm', .5)
    translate._note_usage(1, 10, 300, 0, 0, 'm', 1.5)
    with open(proj.root / spending.FILE, 'a') as f:
        f.write('{"when": "20')                                                                        # the program was ended while it wrote
    got = spending.read(proj.root)
    assert got == {'usd': 2.0, 'output': 400, 'free': 0, 'before': 1200}
    rate = spending.rate([proj.root, '/not/there'])
    assert rate == 2.0 / 400
    assert spending.text(got, rate) == 'about $%.1f, partly estimated' % (2 + 1200 / spending.LETTERS * rate)
    assert spending.text(dict(got, before=0), rate) == '$2.00'
    assert spending.text(dict(got, usd=0, before=0), rate) == 'none yet' and spending.text(dict(got, usd=0), None) == 'not known'
    assert spending.text(dict(got, usd=0), rate, 'openai') == 'none (local model)'


def test_what_is_known_of_a_project(proj):
    s = PM.summary(proj.root)
    assert (s['pages'], s['scans'], s['texts'], s['translated'], s['missing']) == (3, 2, 7, 7, 0)
    assert PM.work_done(s) == 'translated, PDF' and s['pdf'].endswith('book.pdf') and not s['finished']
    assert PM.work_done(dict(s, translated=6, pdf='')) == 'translated 86 %' and PM.work_done(dict(s, processed=False)) == 'not read yet'
    proj.set_notes(' scans are at the library \n')
    proj.set_finished(True)
    p = Project.load(proj.root)
    assert p.notes == 'scans are at the library' and len(p.finished) == 10
    p.set_finished(False)
    assert not Project.load(proj.root).finished
