"""The "Claude Help!" button of the correction window, with a stand-in for Claude."""
import json
import threading

import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
import claude_page


def _stub(monkeypatch, change=None, missing=(), error=None, gate=None):
    calls = []

    def ask(index, n, parts, lang, model, timeout):
        calls.append((n, [p['id'] for p in parts], lang, model))
        if gate:
            gate.wait(5)
        if error:
            raise RuntimeError(error)
        texts = {p['id']: p['text'] for p in parts}
        if change:
            texts[parts[0]['id']] = change + texts[parts[0]['id']]
        return {'texts': texts, 'missing': list(missing)}
    monkeypatch.setattr(claude_page, 'ask', ask)
    return calls


def _ask(w):
    w.claude_btn.invoke()
    g.pump(w.app, lambda: not w._asking)


def test_the_answer_is_an_unsaved_highlighted_change(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 1)
    calls = _stub(monkeypatch, 'Neuwort ', ['INHALT', '9'])
    uid = w._orig['units'][0]['unit_id']
    old = a.index.units[uid]['text']
    _ask(w)
    assert calls and calls[0][0] == 1 and calls[0][2:] == ('deu', '')
    assert w._editor_texts()[uid] == 'Neuwort ' + old
    assert w.dirty and a.index.units[uid]['text'] == old and not a.project.edits_file.exists()       # not saved by itself
    rng = w.editor.tag_ranges('claude')
    assert len(rng) == 2 and w.editor.get(rng[0], rng[1]) == 'Neuwort'
    s = w.status.cget('text')
    assert 'changed 1 of' in s and 'Save' in s and 'INHALT' in s
    assert w.save() and a.index.units[uid]['text'] == 'Neuwort ' + old
    assert json.loads(a.project.edits_file.read_text(encoding='utf-8'))['units'].keys() == {uid}


def test_revert_drops_the_answer(edit_app, monkeypatch):
    w = g._open(edit_app, 1)
    before = w._editor_texts()
    _stub(monkeypatch, 'Neuwort ')
    _ask(w)
    w.revert()
    assert w._editor_texts() == before and not w.dirty and not w.editor.tag_ranges('claude')


def test_an_error_changes_nothing_and_is_shown(edit_app, monkeypatch):
    w = g._open(edit_app, 1)
    before = w.editor.get('1.0', 'end')
    _stub(monkeypatch, error='Claude Code is not logged in')
    _ask(w)
    assert 'not logged in' in w.status.cget('text') and w.editor.get('1.0', 'end') == before and not w.dirty
    assert str(w.claude_btn.cget('state')) == 'normal'


def test_while_claude_reads_the_page_stays_and_your_edits_win(edit_app, monkeypatch):
    w = g._open(edit_app, 1)
    gate = threading.Event()
    calls = _stub(monkeypatch, 'Neuwort ', gate=gate)
    w.claude_btn.invoke()
    w.claude_help()                                                   # a second request is not sent
    w.go(1)
    assert w.page_no == 1 and 'still reading' in w.status.cget('text')
    uid = w._orig['units'][0]['unit_id']
    g._set_text(w, uid, 'von Hand')
    gate.set()
    g.pump(w.app, lambda: not w._asking)
    assert len(calls) == 1 and w._editor_texts()[uid] == 'von Hand' and uid in w.status.cget('text')


def test_closing_the_window_drops_the_answer(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 1)
    gate = threading.Event()
    _stub(monkeypatch, 'Neuwort ', gate=gate)
    w.claude_btn.invoke()
    w.close()
    gate.set()
    g.pump(a)
    assert a.windows == {} and not a.project.edits_file.exists()


def test_broken_json_is_not_sent(edit_app, monkeypatch):
    w = g._open(edit_app, 1)
    calls = _stub(monkeypatch)
    w.editor.delete('1.0', '1.1')
    w.claude_help()
    assert not calls and 'not asked' in w.status.cget('text')
