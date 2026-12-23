"""The word window: status, box, candidates, Write / Previous / Next / Close on the marks of a page."""
import json

import pytest

import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
from gui_widgets import CLASS_COLORS, CLASS_LABELS
import gui_correction
import gui_word


def _word_win(w, m):
    w.open_word(m)
    d = w.word_win
    d.withdraw()
    g.pump(d)
    return d


def _text(a, m):
    return a.index.units[m['unit']]['text']


def _enabled(btn):
    return str(btn.cget('state')) == 'normal'


def test_a_click_on_a_mark_opens_the_window_filled_in(edit_app):
    w = g._open(edit_app, 1)
    for m in w.word_marks():
        d = _word_win(w, m)
        assert d is w.word_win
        assert d.var.get() == (m['token'] if m['kind'] == 'flag' else m['after']).strip()
        assert d.state_lbl.cget('text') == CLASS_LABELS[m['cls']] and str(d.colour.cget('foreground')) == CLASS_COLORS[m['cls']]
        for c in m['candidates'][:4]:
            assert c == m['token'] or c in d.message.cget('text')
    assert w.canvas.find_withtag('selected')
    d.destroy()
    assert w.word_win is None and not w.canvas.find_withtag('selected')


def test_a_mouse_click_and_a_drag(edit_app):
    w = g._open(edit_app, 1)
    x1, y1, x2, y2, m = w._hits[-1]

    class E:
        x, y = (x1 + x2) // 2 + w._origin[0], (y1 + y2) // 2 + w._origin[1]
    w._press = (E.x + 40, E.y)
    w._release_event(E)
    assert w.word_win is None                                        # the page was dragged
    w._press = (E.x, E.y)
    w._release_event(E)
    assert w.same_mark(w.word_win.mark, m)


def test_write_replaces_the_word_saves_and_stays_open(edit_app):
    a = edit_app
    w = g._open(a, 1)
    m = next(x for x in w.word_marks() if x['kind'] == 'flag')
    d = _word_win(w, m)
    old, word = _text(a, m), d.var.get()
    d.var.set('Prüfwort')
    d.write()
    assert w.word_win is d and 'Written' in d.result.cget('text')
    s = _text(a, m)
    assert 'Prüfwort' in s and len(s) == len(old) - len(word) + len('Prüfwort')
    assert json.loads(a.project.edits_file.read_text(encoding='utf-8'))['units'][m['unit']]['text'] == s
    assert not w.dirty and d.state_lbl.cget('text') == CLASS_LABELS['human']
    rng = w.editor.tag_ranges('locate')
    assert w.editor.get(rng[0], rng[1]) == 'Prüfwort'                 # the text below shows the written word
    d.var.set('Zweitwort')                                            # and again, without closing
    d.write()
    assert 'Zweitwort' in _text(a, m) and 'Prüfwort' not in _text(a, m)
    d.go(1)
    d.go(-1)
    assert d.var.get() == 'Zweitwort'                                 # coming back shows the corrected word
    d.var.set(word)
    d.write()
    assert _text(a, m) == old


def test_write_without_a_change_or_with_an_empty_box_writes_nothing(edit_app):
    a = edit_app
    w = g._open(a, 1)
    d = _word_win(w, w.word_marks()[0])
    d.write()
    assert 'not changed' in d.result.cget('text')
    d.var.set('  ')
    d.write()
    assert 'empty' in d.result.cget('text') and not a.project.edits_file.exists()


def test_next_and_previous_go_through_the_visible_marks_in_reading_order(edit_app):
    w = g._open(edit_app, 1)
    marks = w.word_marks()
    d = _word_win(w, marks[0])
    assert not _enabled(d.prev_btn) and d.count.cget('text') == '1 of %d' % len(marks)
    seen = [d.mark]
    while _enabled(d.next_btn):
        d.go(1)
        seen.append(d.mark)
    assert len(seen) == len(marks) and all(w.same_mark(x, y) for x, y in zip(seen, marks))
    d.go(1)
    assert w.same_mark(d.mark, marks[-1])
    w.show['auto'].set(False)
    w._show_changed()
    while _enabled(d.prev_btn):
        d.go(-1)
        assert d.mark['cls'] != 'auto'


def test_leaving_a_typed_word_drops_it_and_says_so(edit_app):
    a = edit_app
    w = g._open(a, 1)
    d = _word_win(w, w.word_marks()[0])
    d.var.set('getippt')
    d.go(1)
    assert 'getippt' in d.result.cget('text') and d.var.get() != 'getippt'
    d.var.set('nochmal')
    d.close_btn.invoke()
    assert w.word_win is None and not w.dirty and not a.project.edits_file.exists()


def test_broken_json_below_is_not_overwritten(edit_app):
    a = edit_app
    w = g._open(a, 1)
    d = _word_win(w, w.word_marks()[0])
    w.editor.delete('1.0', '1.1')
    d.var.set('neu')
    d.write()
    assert 'Not written' in d.result.cget('text') and not a.project.edits_file.exists()


def test_the_window_closes_with_its_page(edit_app):
    w = g._open(edit_app, 1)
    d = _word_win(w, w.word_marks()[0])
    w.go(1)
    assert w.word_win is None and not d.winfo_exists()
    d = _word_win(w, w.word_marks()[0])
    w.close()
    assert not w.winfo_exists() and edit_app.windows == {}


def test_the_message_line():
    m = {'kind': 'flag', 'token': 'vesten', 'candidates': ['festen', 'vesten', None, 'westen'], 'decision': None}
    assert gui_word.candidates_text(m) == 'Candidates: festen, westen'
    assert gui_word.candidates_text(dict(m, candidates=[])) == ''
    assert 'festen' in gui_word.candidates_text(dict(m, candidates=[], decision='replaced:festen'))
    assert gui_word.candidates_text({'kind': 'auto', 'token': 'grösseren'}) == 'The OCR read: grösseren'


def test_the_highlight_on_the_page_turns_green_after_write(edit_app):
    w = g._open(edit_app, 1)
    m = next(x for x in w.word_marks() if x['kind'] == 'flag')
    d = _word_win(w, m)
    d.var.set('Prüfwort')
    d.write()
    hits = [h for h in w._hits if w.same_mark(h[4], m)]
    assert hits and all(h[4]['cls'] == 'human' for h in hits)
    size = (w._photo.width(), w._photo.height())
    x1, y1, x2, y2, _m = hits[0]
    r, gr, b = gui_correction.compose_marks(w._img, size, w._marks)[0].getpixel((x1, (y1 + y2) // 2))
    assert gr > r and gr > b                                            # what is drawn there is green
