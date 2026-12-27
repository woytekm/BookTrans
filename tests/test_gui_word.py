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
    for _ in marks[1:]:
        assert _enabled(d.next_btn)
        d.go(1)
        seen.append(d.mark)
    assert w.page_no == 1 and all(w.same_mark(x, y) for x, y in zip(seen, marks))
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


def test_mark_as_correct_accepts_the_word_and_goes_to_the_next(edit_app):
    a = edit_app
    w = g._open(a, 1)
    m = next(x for x in w.word_marks() if x['kind'] == 'flag')
    d = _word_win(w, m)
    old = _text(a, m)
    assert _enabled(d.correct_btn)
    d.var.set('getippt')                                              # a changed word is not what gets accepted
    d.mark_correct()
    assert 'Write' in d.result.cget('text') and not a.project.decisions_file.exists()
    d.var.set(d.shown)
    d.correct_btn.invoke()
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'] == {m['key']: '='}
    assert w.word_win is d and w.same_mark(d.mark, w.neighbour(m, 1)) and 'marked as correct' in d.result.cget('text')
    assert _text(a, m) == old and not a.project.edits_file.exists()
    d.go(-1)
    assert w.same_mark(d.mark, m) and d.state_lbl.cget('text') == CLASS_LABELS['human'] and not _enabled(d.correct_btn)
    assert all(h[4]['cls'] == 'human' for h in w._hits if w.same_mark(h[4], m))
    d = _word_win(w, next(x for x in w.word_marks() if x['kind'] == 'auto'))
    assert not _enabled(d.correct_btn)                                # not a flag: nothing to accept


def _last(w):
    return _word_win(w, w.word_marks()[-1])


def test_next_after_the_last_word_goes_to_the_first_flag_of_a_later_page(edit_app):
    a = edit_app
    w = g._open(a, 1)
    d = _last(w)
    d.var.set('getippt')
    assert _enabled(d.next_btn)
    d.go(1)
    first = next(x for x in w.word_marks() if x['cls'] in ('uncertain', 'watch'))
    assert w.page_no == 2 and w.word_win is d and w.same_mark(d.mark, first) and d.title().endswith('page 2')
    assert d.var.get() == first['token'] and w.canvas.find_withtag('selected')
    assert 'getippt' in d.result.cget('text') and 'page 2' in d.result.cget('text')
    d = _last(w)                                                      # page 3 has no open flag
    assert not _enabled(d.next_btn)
    d.go(1)
    assert w.page_no == 2 and w.word_win is d


def test_a_page_without_open_flags_is_passed_over(edit_app):
    a = edit_app
    w = g._open(a, 1)
    for r in a.rows:
        if r['page'] == 2:
            r['uncertain'] = r['watch'] = 0
        if r['page'] == 3:
            r['watch'] = 1
    assert w.next_flagged_page() == 3
    w.show['watch'].set(False)                                        # switched off: not a reason to stop there
    assert w.next_flagged_page() is None


def test_next_page_with_unsaved_json_asks_first(edit_app, monkeypatch):
    import tkinter.messagebox as mb
    w = g._open(edit_app, 1)
    d = _last(w)
    g._set_text(w, w._orig['units'][0]['unit_id'], 'something else')
    monkeypatch.setattr(mb, 'askyesnocancel', lambda *x, **k: None)   # Cancel
    d.go(1)
    assert w.page_no == 1 and w.word_win is d and w.dirty


def test_next_page_in_its_own_window(edit_app):
    a = edit_app
    w1, w2 = g._open(a, 1), g._open(a, 2)
    d = _last(w1)
    d.go(1)
    assert w1.word_win is None and w1.page_no == 1 and not d.winfo_exists()
    assert w2.word_win is not None and w2.word_win.mark['cls'] in ('uncertain', 'watch')


def test_mark_as_correct_on_the_last_word_goes_to_the_next_page_or_stays(edit_app):
    a = edit_app
    w = g._open(a, 1)
    w.show['auto'].set(False)                                         # flags only, so that the last mark is one
    d = _last(w)
    d.mark_correct()
    assert w.page_no == 2 and d.mark['cls'] in ('uncertain', 'watch')
    assert 'marked as correct' in d.result.cget('text') and 'page 2' in d.result.cget('text')
    d = _last(w)
    m = d.mark
    d.mark_correct()                                                  # no flag on a later page: it stays on the word
    assert w.page_no == 2 and w.same_mark(d.mark, m) and d.state_lbl.cget('text') == CLASS_LABELS['human']
    assert 'marked as correct' in d.result.cget('text')


# ---------------------------------------------------------------- forward autocorrect
@pytest.fixture()
def forward_app(tmp_path, monkeypatch):
    """The demo book with the misread word of page 1 (vesten) on pages 2 and 3 as well."""
    swap = {'dessen Profil': 'dessen vesten', 'Die Fenster sind': 'Die vesten sind'}

    def lines(ls):
        for a, b in swap.items():
            ls = [s.replace(a, b) for s in ls]
        return ls
    monkeypatch.setattr(g.gui_demo, 'PAGES', [(n, side, tif, [(i, r, lines(ls), st) for i, r, ls, st in blocks])
                                              for n, side, tif, blocks in g.gui_demo.PAGES])
    yield from g.edit_app.__wrapped__(tmp_path)


def _vesten(ix, n):
    return next(x for x in ix.page_marks(n) if x['token'] == 'vesten')


def test_write_corrects_the_later_same_words_in_light_green(forward_app):
    a = forward_app
    w = g._open(a, 1)
    d = _word_win(w, _vesten(a.index, 1))
    d.var.set('festen')
    d.write()
    assert '2 later words' in d.result.cget('text') and '2 later words' in w.status.cget('text')
    assert [_vesten(a.index, n)['cls'] for n in (1, 2, 3)] == ['human', 'forward', 'forward']
    assert CLASS_COLORS['forward'] != CLASS_COLORS['human'] and [r['forward'] for r in a.rows] == [0, 1, 1]
    w2 = g._open(a, 2)
    m = _vesten(a.index, 2)
    assert 'festen' in _text(a, m) and any(h[4]['cls'] == 'forward' for h in w2._hits)
    assert 'festen' in gui_correction.describe_mark(m)
    d2 = _word_win(w2, m)
    assert d2.var.get() == 'festen' and d2.state_lbl.cget('text') == CLASS_LABELS['forward'] and 'vesten' in d2.message.cget('text')
    d2.mark_correct()                                                 # compared with the page: a human's from now on
    assert _vesten(a.index, 2)['cls'] == 'human' and 'festen' in _text(a, m)
    w3 = g._open(a, 3)
    m3 = _vesten(a.index, 3)
    items = dict(i for i in w3.menu_for(m3) if i)
    next(fn for label, fn in items.items() if label.startswith('Put'))()
    assert _vesten(a.index, 3)['cls'] in gui_correction.FLAGGED and 'vesten' in _text(a, m3)
    a.reload()
    g.pump(a)
    assert _vesten(a.index, 2)['cls'] == 'human' and 'festen' in _text(a, _vesten(a.index, 1))


def test_write_leaves_a_page_with_unsaved_changes_alone(forward_app):
    a = forward_app
    w, w2 = g._open(a, 1), g._open(a, 2)
    m2 = _vesten(a.index, 2)
    g._set_text(w2, m2['unit'], 'Etwas anderes')
    d = _word_win(w, _vesten(a.index, 1))
    d.var.set('festen')
    d.write()
    assert '1 left alone' in d.result.cget('text') and w2.dirty and 'vesten' in _text(a, m2)
    assert _vesten(a.index, 3)['cls'] == 'forward'


# ---------------------------------------------------------------- corrected Fraktur ligatures
def test_a_corrected_ligature_is_amber_until_it_is_confirmed(edit_app):
    a = edit_app
    m = next(x for x in a.index.page_marks(1) if x['kind'] == 'auto' and x['cls'] == 'auto' and x['rule'] != 'abbrev_space')
    c = next(c for c in a.index.units[m['unit']]['ocr_corrections'] if c['offset'] == m['offset'])
    c.update(rule='ligature', key='%s|%s|1' % (m['unit'], m['token']))
    a.index.refresh()
    w = g._open(a, 1)
    m = next(x for x in w.word_marks() if x['rule'] == 'ligature')
    assert m['cls'] == 'watch' and m['after'] in gui_correction.describe_mark(m)
    d = _word_win(w, m)
    assert d.var.get() == m['after'] and _enabled(d.correct_btn) and m['token'] in d.message.cget('text')
    old = _text(a, m)
    d.correct_btn.invoke()
    now = next(x for x in w._marks if w.same_mark(x, m))
    assert now['cls'] == 'human' and _text(a, m) == old
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'] == {m['key']: m['after']}
    dict(i for i in w.menu_for(now) if i)['Undo my decision']()
    assert next(x for x in w._marks if w.same_mark(x, m))['cls'] == 'watch'
    assert w.accept_page(('watch',))
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'][m['key']] == m['after']
