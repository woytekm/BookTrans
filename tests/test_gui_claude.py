"""The "Claude Help!" button of the correction window, with a stand-in for Claude."""
import json
import threading

import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
import claude_page


def _stub(monkeypatch, change=None, missing=(), error=None, gate=None, read=None, fix=None):
    calls = []

    def ask(index, n, parts, lang, model, timeout, words=()):
        calls.append((n, [p['id'] for p in parts], lang, model))
        if gate:
            gate.wait(5)
        if error:
            raise RuntimeError(error)
        texts = {p['id']: p['text'] for p in parts}
        if change:
            texts[parts[0]['id']] = change + texts[parts[0]['id']]
        for w in words:
            if fix and w['key'] in fix:
                texts[w['id']] = texts[w['id']].replace(w['word'], fix[w['key']])
        return {'texts': texts, 'words': {w['n']: read(w) for w in words} if read else {}, 'missing': list(missing)}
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


def _resolutions(a):
    f = a.project.decisions_file
    return json.loads(f.read_text(encoding='utf-8'))['resolutions'] if f.exists() else {}


def _open_keys(w):
    return [f[0] for f in w._open_flags()]


def test_confirmed_words_are_accepted_by_save_and_not_before(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    keys = _open_keys(w)
    assert len(keys) >= 2
    _stub(monkeypatch, read=lambda x: (x['word'], x['key'] != keys[0]))                      # the first one is not legible
    _ask(w)
    s = w.status.cget('text')
    assert '%d of %d confirmed' % (len(keys) - 1, len(keys)) in s and 'Still to check' in s
    assert w.dirty and _resolutions(a) == {} and _open_keys(w) == keys                       # nothing stored by itself
    assert w.save() and not w.dirty
    assert _resolutions(a) == {k: '=' for k in keys[1:]} and _open_keys(w) == keys[:1]
    assert not a.project.edits_file.exists()                                                 # no text was changed
    assert '%d word' % (len(keys) - 1) in w.status.cget('text')
    assert w.save() and 'Nothing to save' in w.status.cget('text')


def test_changed_and_confirmed_words_are_saved_together(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    keys = _open_keys(w)
    _stub(monkeypatch, fix={keys[0]: 'Neuwort'}, read=lambda x: ('Neuwort' if x['key'] == keys[0] else x['word'], True))
    _ask(w)
    assert w.save()
    assert set(_resolutions(a)) == set(keys[1:]) and _open_keys(w) == []                     # the changed word is an edit
    assert a.project.edits_file.exists()


def test_a_different_reading_that_is_not_in_the_text_stays_open(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    keys = _open_keys(w)
    _stub(monkeypatch, read=lambda x: ('Anders', True))
    _ask(w)
    assert 'Claude reads Anders' in w.status.cget('text') and not w.dirty and _open_keys(w) == keys


def test_revert_forgets_the_confirmations(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    _stub(monkeypatch, read=lambda x: (x['word'], True))
    _ask(w)
    w.revert()
    assert not w.dirty and w.save() and _resolutions(a) == {}


def test_a_confirmed_word_changed_by_hand_afterwards_is_not_accepted(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    key, uid, s, e, text = w._open_flags()[0]
    _stub(monkeypatch, read=lambda x: (x['word'], True))
    _ask(w)
    g._set_text(w, uid, text[:s] + 'Handwort' + text[e:])
    assert w.save() and key not in _resolutions(a) and 'Handwort' in a.index.units[uid]['text']


def test_confirmations_that_cannot_be_stored_stay_unsaved(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 2)
    _stub(monkeypatch, read=lambda x: (x['word'], True))
    _ask(w)
    def fail(_mutate):
        raise OSError('disk full')
    monkeypatch.setattr(a, 'update_decisions', fail)
    assert not w.save() and w.dirty and w._confirmed and 'disk full' in w.status.cget('text')
