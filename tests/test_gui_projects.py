"""The screen with all projects, and the window to look at a finished one."""
import json
import os
import shutil
from pathlib import Path

import pytest

from test_gui_smoke import _no_real_home, gui, pump   # noqa: F401  (skips without a display)
import gui_projects as GP       # noqa: E402
import page_images as PI        # noqa: E402
import small_book               # noqa: E402
from project import Project     # noqa: E402


@pytest.fixture(scope='module')
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp('small') / 'p'
    small_book.make(d)
    return d


@pytest.fixture()
def app(made, tmp_path, monkeypatch):
    roots = []
    for n in ('one', 'two'):
        shutil.copytree(made, tmp_path / n)
        p = Project.load(tmp_path / n)
        p.data.update(name=n, input_dir=str(tmp_path / n / 'scans'))
        p.save()
        roots.append(str(p.root))
    Project.load(roots[1]).set_finished(True)
    gui.RECENT_FILE.write_text(json.dumps({'recent': roots[::-1]}))
    a = gui.MainWindow()
    a.withdraw()
    a.roots = roots
    yield a
    if a.winfo_exists():
        a.quit_app()


def screen(app):
    app.open_projects()
    s = app.screens['projects']
    pump(app, lambda: len(s.known) == 2)
    return s


def answer(monkeypatch, name, value, said):
    monkeypatch.setattr(GP.messagebox, name, lambda title=None, message=None, **_k: (said.append(message), value)[1])


def test_the_projects_are_there_without_an_open_one(app):
    s = screen(app)
    assert app.project is None and app.current == 'projects' and not app.welcome.winfo_manager()
    ongoing, finished = s.tabs
    assert ongoing.list.get_children() == (app.roots[0],) and finished.list.get_children() == (app.roots[1],)
    assert [s.nb.tab(t, 'text') for t in s.tabs] == ['Ongoing (1)', 'Finished (1)']
    assert ongoing.list.item(app.roots[0], 'values')[0] == 'translated, PDF'
    assert ongoing.values['pages'].cget('text') == '3, from 2 scans' and ongoing.values['texts'].cget('text') == '7 of 7 translated'
    assert app.foot.value('projects') == '1' and app.foot.value('pages') == '3'
    ongoing.open()
    pump(app, lambda: app.rows)
    assert app.project.name == 'one' and app.current == 'pages'
    app.open_projects()
    assert app.name_lbl.cget('text') == 'Versio' and 'open' in ongoing.list.item(app.roots[0], 'tags')
    name = lambda: ongoing.list.item(app.roots[0], 'text')
    assert name() == '\u25cf one' and ongoing.now.cget('text').endswith('Open now')
    p = app.project
    assert ongoing.buttons['open'].cget('text') == 'Go to its pages'
    ongoing.open()                                                   # not opened a second time
    assert app.project is p and app.current == 'pages'
    a, b = (ongoing.move_btns[k].grid_info()['pady'] for k in ('input', 'root'))
    assert a and b                                                   # room between the two, also when a folder takes one line
    app.close_project()
    app.open_projects()
    assert name() == 'one' and not ongoing.now.cget('text') and ongoing.buttons['open'].cget('text') == 'Open'
    app.show_screen('pages')
    assert app.current == 'pages' and app.welcome.winfo_manager() and not s.winfo_manager()


def test_a_note_is_stored_in_the_project_and_stays_with_what_else_is_changed(app, monkeypatch):
    monkeypatch.setattr(GP, 'NOTE_WAIT', 10)
    s = screen(app)
    t = s.tabs[0]
    t.notes.insert('end', 'Scans from the library')
    pump(app, lambda: Project.load(app.roots[0]).notes == 'Scans from the library')
    app.open_project(app.roots[0])
    app.open_projects()
    t.notes.insert('end', '!')
    app.show_screen('pages')                                         # leaving stores it, in the project that is open
    t.store_notes()
    app.project.save()
    assert Project.load(app.roots[0]).notes == 'Scans from the library!'


def test_to_the_finished_ones_and_back(app):
    app.open_project(app.roots[0])
    s = screen(app)
    s.finish(app.roots[0])
    assert app.project is None and app.current == 'projects' and s.tab is s.tabs[1]
    assert Project.load(app.roots[0]).finished and len(s.tabs[1].list.get_children()) == 2
    app.open_project(app.roots[0])                                   # a finished one is not opened, it is shown in its list
    assert app.project is None and s.tab.root == app.roots[0]
    s.reopen(app.roots[0])
    assert not Project.load(app.roots[0]).finished and s.tab is s.tabs[0]
    app.open_project(app.roots[0])
    assert app.project.name == 'one'


def test_moving_changes_the_lists_and_the_open_project(app, tmp_path):
    app.open_project(app.roots[0])
    s = screen(app)
    s.move_to(app.roots[0], app.roots[0], tmp_path / 'Kirchen')
    new = str(tmp_path / 'Kirchen')
    assert app.known_projects() == [new, app.roots[1]] and new in app._recent() and app.roots[0] not in app._recent()
    assert str(app.project.root) == new and app.project.input_dir == os.path.join(new, 'scans') and app.current == 'projects'
    assert s.tabs[0].root == new and not Path(app.roots[0]).exists()


def test_the_window_to_move_a_folder(app, tmp_path):
    d = GP.MoveDialog(screen(app), 'Folder of the project', app.roots[0])
    assert str(d.ok.cget('state')) == 'disabled'
    d.name.set('Kirchen')
    assert d.ok.cget('text') == 'Rename' and str(d.ok.cget('state')) == 'normal'
    d.place.set(str(tmp_path / 'x'))
    assert d.ok.cget('text') == 'Move'
    d._ok()
    assert d.result == tmp_path / 'x' / 'Kirchen'


def test_taken_off_the_list_the_files_stay(app, monkeypatch):
    said = []
    answer(monkeypatch, 'askyesno', True, said)
    s = screen(app)
    s.forget(app.roots[0])
    assert 'Its files stay' in said[0] and app.known_projects() == [app.roots[1]] and Path(app.roots[0], 'project.json').exists()
    monkeypatch.setattr(GP.filedialog, 'askdirectory', lambda **_k: app.roots[0])
    s.add()
    assert app.known_projects() == [app.roots[1], app.roots[0]] and s.tab.root == app.roots[0]


def clear(app, s, monkeypatch, keep=False):
    """*Clear project data* with the question answered."""
    wait = s.wait_window

    def window(d):
        if isinstance(d, GP.ClearFinishedDialog):
            d.keep.set(keep)
            d._ok()
        else:
            wait(d)
    monkeypatch.setattr(s, 'wait_window', window)
    s.clear(app.roots[1])


def test_cleared_looked_at_and_cleared_again(app, monkeypatch):
    s, root, said = screen(app), app.roots[1], []
    s.nb.select(1)
    clear(app, s, monkeypatch)
    book = Project.load(root).book_dir()
    assert len(PI.missing(book)) == 2 and 'freed' in app.messages['projects'][0]
    answer(monkeypatch, 'askokcancel', False, said)
    s.view(root)
    assert 'has to be made again from the scans' in said[0] and app.viewer is None
    answer(monkeypatch, 'askokcancel', True, said)
    before = (Path(root) / 'project.json').read_bytes()
    s.view(root)
    v = app.viewer
    v.withdraw()
    pump(app, lambda: v.session.plan is not None and v._photo is not None)
    assert not PI.missing(book) and not v.EDIT
    assert str(v.nb) not in v.pan.panes() and not v.scan_btn.winfo_manager()                        # nothing that edits
    v.show_page(1)
    v._set_sheet('2x2') if '2x2' in v.sheet_btns else None
    pump(app)
    answer(monkeypatch, 'askyesno', True, said)
    v.close()
    pump(app, lambda: PI.missing(book))
    assert 'Remove them?' in said[-1] and app.viewer is None
    assert (Path(root) / 'project.json').read_bytes() == before
    answer(monkeypatch, 'askokcancel', True, said)
    s.reopen(root)                                                                                    # needs them, too
    assert not PI.missing(book) and not Project.load(root).finished


def test_without_the_scans_the_page_images_stay(app, monkeypatch):
    s, root, said = screen(app), app.roots[1], []
    p = Project.load(root)
    sizes = dict(GP.PM.clearable(p), scans_there=False)
    d = GP.ClearFinishedDialog(s, p, sizes)
    assert d.keep.get() and d.freed() == sizes['other'] and 'have to stay' in d.warn.cget('text')
    d.destroy()
    PI.remove(p.book_dir(), p.input_dir)
    shutil.rmtree(p.input_dir)
    answer(monkeypatch, 'showerror', None, said)
    s.view(root)
    s.reopen(root)
    assert len(said) == 2 and '2 of them are not in' in said[0] and app.viewer is None and Project.load(root).finished


def test_a_folder_that_is_gone_is_said_to_be(app):
    s = screen(app)
    app.know_project(app.roots[0])
    shutil.rmtree(app.roots[0])
    s.refresh()
    pump(app, lambda: isinstance(s.known[app.roots[0]], str))
    t = s.tabs[0]
    assert t.list.item(app.roots[0], 'values')[0] == 'not found' and 'not there' in t.values['work'].cget('text')
    assert str(t.buttons['open'].cget('state')) == 'disabled' and str(t.buttons['forget'].cget('state')) == 'normal'
