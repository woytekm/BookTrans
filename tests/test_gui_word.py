"""The word panel of Correct words: status, box, candidates, Write / Previous / Next / Close on the marks of a page."""
import json

import pytest

import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
from gui_widgets import CLASS_COLORS, CLASS_LABELS
import gui_correction
import gui_word


@pytest.fixture(autouse=True)
def _no_hurry(monkeypatch):
    monkeypatch.setattr(gui_word, 'ONWARD', 10 ** 6)                 # the tests of going on by itself set their own time


def _word_win(w, m):
    w.open_word(m)
    g.pump(w.app)
    return w.words


def _text(a, m):
    return a.index.units[m['unit']]['text']


def _enabled(btn):
    return str(btn.cget('state')) == 'normal'


def test_a_click_on_a_mark_fills_the_panel(edit_app):
    w = g._open(edit_app, 1)
    for m in w.word_marks():
        d = _word_win(w, m)
        assert d.list.item(d.list.selection()[0], 'text').strip() == d.var.get()
        assert d._photo is not None or not m['where']                 # the printed word, enlarged
        assert d.var.get() == (m['token'] if m['kind'] == 'flag' else m['after']).strip()
        assert d.state_lbl.cget('text') == CLASS_LABELS[m['cls']] and str(d.colour.cget('foreground')) == CLASS_COLORS[m['cls']]
        for c in m['candidates'][:4]:
            assert c == m['token'] or c in d.message.cget('text')
    assert w.canvas.find_withtag('selected')
    d.clear()
    assert d.mark is None and not _enabled(d.write_btn) and not w.canvas.find_withtag('selected')


def test_a_mouse_click_and_a_drag(edit_app):
    w = g._open(edit_app, 1)
    x1, y1, x2, y2, m = w._hits[-1]

    class E:
        x, y = (x1 + x2) // 2 + w._origin[0], (y1 + y2) // 2 + w._origin[1]
    w._press = (E.x + 40, E.y)
    w._release_event(E)
    assert w.words.mark is None                                      # the page was dragged
    w._press = (E.x, E.y)
    w._release_event(E)
    assert w.same_mark(w.words.mark, m)


def test_write_replaces_the_word_saves_and_stays_open(edit_app):
    a = edit_app
    w = g._open(a, 1)
    m = next(x for x in w.word_marks() if x['kind'] == 'flag')
    d = _word_win(w, m)
    old, word = _text(a, m), d.var.get()
    d.var.set('Prüfwort')
    d.write()
    assert 'Written' in w.said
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
    assert 'not changed' in w.said
    d.var.set('  ')
    d.write()
    assert 'empty' in w.said and not a.project.edits_file.exists()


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
    assert 'getippt' in w.said and d.var.get() != 'getippt'
    d.var.set('nochmal')
    d.clear()                                                         # Esc
    assert d.var.get() == '' and not w.dirty and not a.project.edits_file.exists()


def test_broken_json_below_is_not_overwritten(edit_app):
    a = edit_app
    w = g._open(a, 1)
    d = _word_win(w, w.word_marks()[0])
    w.editor.delete('1.0', '1.1')
    d.var.set('neu')
    d.write()
    assert 'Not written' in w.said and not a.project.edits_file.exists()


def test_another_page_starts_without_a_chosen_word(edit_app):
    w = g._open(edit_app, 1)
    d = _word_win(w, w.word_marks()[0])
    w.go(1)
    assert d.mark is None and len(d.list.get_children()) == len(w.word_marks())
    d.next_btn.invoke()                                               # nothing chosen: the first one to check
    assert d.mark['cls'] in ('uncertain', 'watch')
    w.close()
    assert not w.winfo_exists() and edit_app.correction is None and edit_app.current == 'pages'


def test_a_word_is_chosen_in_the_list_and_classes_are_switched(edit_app):
    w = g._open(edit_app, 1)
    d, marks = w.words, w.word_marks()
    d.list.selection_set('2')
    g.pump(edit_app)
    assert w.same_mark(d.mark, marks[2]) and w.canvas.find_withtag('selected')
    w.show['auto'].set(False)
    w._show_changed()
    assert len(d.list.get_children()) == sum(m['cls'] != 'auto' for m in marks)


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
    assert 'Write' in w.said and not a.project.decisions_file.exists()
    d.var.set(d.shown)
    d.correct_btn.invoke()
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'] == {m['key']: '='}
    assert w.same_mark(d.mark, w.neighbour(m, 1)) and 'marked as correct' in w.said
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
    assert w.page_no == 2 and w.same_mark(d.mark, first)
    assert d.var.get() == first['token'] and w.canvas.find_withtag('selected')
    assert 'getippt' in w.said and 'page 2' in w.said
    d = _last(w)                                                      # page 3 has no open flag
    assert not _enabled(d.next_btn)
    d.go(1)
    assert w.page_no == 2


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
    assert w.page_no == 1 and d.mark is not None and w.dirty


def test_mark_as_correct_on_the_last_word_goes_to_the_next_page_or_stays(edit_app):
    a = edit_app
    w = g._open(a, 1)
    w.show['auto'].set(False)                                         # flags only, so that the last mark is one
    d = _last(w)
    d.mark_correct()
    assert w.page_no == 2 and d.mark['cls'] in ('uncertain', 'watch')
    assert 'marked as correct' in w.said and 'page 2' in w.said
    d = _last(w)
    m = d.mark
    d.mark_correct()                                                  # no flag on a later page: it stays on the word
    assert w.page_no == 2 and w.same_mark(d.mark, m) and d.state_lbl.cget('text') == CLASS_LABELS['human']
    assert 'marked as correct' in w.said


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
    assert '2 later words' in w.said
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


def test_a_word_corrected_often_enough_is_corrected_from_there_on_and_a_word_put_back_stays(forward_app, monkeypatch):
    a = forward_app
    monkeypatch.setattr(gui_correction.forward, 'TIMES', 1)
    w = g._open(a, 1)
    assert w.decide(_vesten(a.index, 1), 'festen')                    # Replace with: no Write, and still the later ones follow
    assert [_vesten(a.index, n)['cls'] for n in (1, 2, 3)] == ['human', 'forward', 'forward'] and '2 later marked words' in w.said
    w = g._open(a, 2)
    dict(i for i in w.menu_for(_vesten(a.index, 2)) if i)['Put \u201evesten\u201d back here']()
    assert _vesten(a.index, 2)['cls'] in gui_correction.FLAGGED and _vesten(a.index, 3)['cls'] == 'forward'
    before = a.index
    a.reload()
    g.pump(a, lambda: a.index is not before)
    assert _vesten(a.index, 2)['cls'] in gui_correction.FLAGGED and _vesten(a.index, 3)['cls'] == 'forward'


def test_loading_a_book_corrects_the_words_a_later_run_brought(forward_app, monkeypatch):
    a = forward_app
    w = g._open(a, 1)
    assert w.write_word(_vesten(a.index, 1), 'vesten', 'festen', carry=False)[0]
    assert _vesten(a.index, 3)['cls'] in gui_correction.FLAGGED
    monkeypatch.setattr(gui_correction.forward, 'TIMES', 1)
    before = a.index
    a.reload()
    g.pump(a, lambda: a.index is not before)
    assert [_vesten(a.index, n)['cls'] for n in (1, 2, 3)] == ['human', 'forward', 'forward']
    assert 'forward' in a.project.edits_file.read_text(encoding='utf-8') and '2 later marked words' in a._carried_text()


def test_a_correction_of_the_program_that_was_corrected_forward_is_confirmed_or_put_back(edit_app, monkeypatch):
    a = edit_app
    m = next(x for x in a.index.page_marks(1) if x['kind'] == 'auto' and x['cls'] == 'auto' and x['rule'] != 'abbrev_space')
    was = gui_correction.forward.form(m)
    w = g._open(a, 1)
    for action in ('Put', 'Confirm'):
        plan = gui_correction.forward._Plan(a.index)
        plan.put(next(x for x in a.index.all_marks() if w.same_mark(x, m)), 'Anders')
        a.commit_edits(plan.texts, plan.entries)
        now = next(x for x in w._marks if w.same_mark(x, m))
        assert now['cls'] == 'forward' and 'Anders' in gui_correction.describe_mark(now) and 'Anders' in _text(a, m)
        d = _word_win(w, now)
        assert d.var.get() == 'Anders' and _enabled(d.correct_btn)
        next(i[1] for i in w.menu_for(now) if i and i[0].startswith(action))()
        now = next(x for x in w._marks if w.same_mark(x, m))
        assert (now['cls'], was in _text(a, m), 'Anders' in _text(a, m)) == (('auto', True, False) if action == 'Put' else ('human', was in _text(a, m), True))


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


def test_after_write_the_word_is_green_for_a_moment_then_the_next_one_is_shown(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 1)
    flags = [x for x in w.word_marks() if x['cls'] in gui_correction.FLAGGED]
    d = _word_win(w, flags[0])
    d.var.set('Prüfwort')
    d.write()
    g.pump(a)
    assert w.same_mark(d.mark, flags[0]) and d.state_lbl.cget('text') == CLASS_LABELS['human']        # still there, green
    d.write()                                                        # Return once more: on at once
    assert not w.same_mark(d.mark, flags[0]) and d.mark['cls'] in gui_correction.FLAGGED and 'Written' in w.said
    monkeypatch.setattr(gui_word, 'ONWARD', 60)
    before = d.mark
    d.var.set('Zweitwort')
    d.write()
    g.pump(a, lambda: d._onward is None)                             # by itself
    assert not d.mark or not w.same_mark(d.mark, before) or 'last word' in w.said


def test_nothing_moves_on_when_something_else_was_done_meanwhile(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 1)
    flag = next(x for x in w.word_marks() if x['cls'] in gui_correction.FLAGGED)
    d = _word_win(w, flag)
    d.var.set('Prüfwort')
    d.write()
    assert d._onward
    d.go(1)                                                          # the person was faster
    assert d._onward is None
    d.show(next(x for x in w._marks if w.same_mark(x, flag)))
    monkeypatch.setattr(gui_word, 'ONWARD', 30)
    d.var.set('Zweitwort')
    d.write()
    d.var.set('Drittwort')                                           # typing again
    g.pump(a, lambda: d._onward is None)
    assert w.same_mark(d.mark, flag) and d.var.get() == 'Drittwort'
    d.write()
    a.show_screen('pages')                                           # another screen
    g.pump(a, lambda: d._onward is None)
    assert a.current == 'pages'


def test_the_last_word_stays_when_none_is_left(edit_app, monkeypatch):
    a = edit_app
    w = g._open(a, 1)
    d = _word_win(w, next(x for x in w.word_marks() if x['kind'] == 'flag'))
    monkeypatch.setattr(w, 'next_open', lambda m: None)
    monkeypatch.setattr(w, 'next_page_word', lambda *_a: False)
    monkeypatch.setattr(gui_word, 'ONWARD', 30)
    m = d.mark
    d.var.set('Prüfwort')
    d.write()
    g.pump(a, lambda: d._onward is None)
    assert w.same_mark(d.mark, m) and 'last word' in w.said and 'Written' in w.said
