"""The state of the five steps shown in the main window (no Tk)."""
import json
import os

import pytest

import gui_demo
import workflow as W
from project import Project


def _touch(path, t, text=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is not None or not path.exists():
        path.write_text(text or '{}', encoding='utf-8')
    os.utime(path, (t, t))


@pytest.fixture()
def book(tmp_path):
    """The demo project with every step done, one after the other."""
    p = gui_demo.make_demo(tmp_path / 'p', translate=True)
    doc, _ = p.load_document()
    f = p.files()
    _touch(f['document'], 1000)
    for q in (p.edits_file, p.decisions_file):
        if q.exists():
            _touch(q, 1100)
    _touch(f['corrected'], 1200)
    _touch(p.translations_file, 1300)
    tr = json.loads(p.translations_file.read_text(encoding='utf-8'))
    for uid, text, _r, _u, status in W.translate.collect(doc):
        if status == 'translate' and text.strip():
            tr['units'][uid] = {'source': text, 'pl': 'x'}
    _touch(p.translations_file, 1300, json.dumps(tr))
    for pg in doc['pages']:
        _touch(p.render_dir / ('page_%03d_%s.png' % (pg['page'], pg['side'])), 1400)
    return p


def _states(p, uncertain=0):
    return [(s.state, s.note) for s in W.steps(p, p.load_document()[0], uncertain)]


def test_a_finished_book(book):
    s = W.steps(book, book.load_document()[0], 0)
    assert [x.state for x in s] == ['done'] * 5 and W.next_step(s) is None
    assert _states(book, 7)[1] == ('', '7 uncertain')                       # work was done after it: no step to insist on


def test_before_the_first_run(tmp_path, book):
    p = Project.create(tmp_path / 'fresh', 'fresh', book.input_dir)
    s = W.steps(p)
    assert W.next_step(s) == 'pipeline' and [x.note for x in s[1:]] == ['after step 1'] * 4


def test_new_corrections_have_to_be_applied_first(book):
    _touch(book.decisions_file, 1500)
    assert _states(book)[2:] == [('todo', 'new corrections'), ('wait', 'after step 3'), ('wait', 'after step 3')]


def test_a_changed_text_has_to_be_translated(book):
    tr = json.loads(book.translations_file.read_text(encoding='utf-8'))
    next(iter(u for u in tr['units'].values() if u.get('source')))['source'] = 'another text'
    _touch(book.translations_file, 1300, json.dumps(tr))
    assert _states(book)[3:] == [('todo', '1 text to do'), ('wait', 'after step 4')]


def test_the_render_is_older_than_a_correction_or_incomplete(book):
    _touch(book.text_edits_file, 1500)
    assert _states(book)[4] == ('todo', 'changed since')
    _touch(book.text_edits_file, 1350)
    assert _states(book)[4][0] == 'done'
    next(book.render_dir.glob('page_*.png')).unlink()
    assert _states(book)[4] == ('todo', '1 page missing')


def test_changed_render_settings(book):
    argv = [str(a) for a in book.render_command(pages='1', pdf=True)][2:]
    _touch(book.render_dir / 'report.json', 1400, json.dumps({'arguments': argv}))
    assert _states(book)[4][0] == 'done'                                    # the pages and the PDF are not settings
    argv[argv.index('--size-scale') + 1] = '0.5'
    _touch(book.render_dir / 'report.json', 1400, json.dumps({'arguments': argv}))
    assert _states(book)[4] == ('todo', 'settings changed')


def test_a_broken_file_makes_no_claim(book, monkeypatch):
    monkeypatch.setattr(W, '_translate', lambda p, d: {}['x'])
    assert _states(book)[3] == ('', '')


def test_a_changed_prompt_asks_for_a_new_translation(book):
    book.save_prompt('prompt', 'Another prompt:')
    assert _states(book)[3:] == [('todo', 'prompt changed'), ('wait', 'after step 4')]
    book.save_prompt('prompt', book.default_prompt('prompt'))
    assert _states(book)[3][0] == 'done'
