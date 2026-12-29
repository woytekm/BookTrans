"""The window with the Fraktur letters (gui_primer.py)."""
import test_gui_smoke as g                                           # skips this module too when there is no display
from test_gui_smoke import _no_real_home, edit_app   # noqa: F401  (fixtures)
import gui_primer
import gui_widgets as gw
import primer


def test_the_primer_opens_beside_the_correction(edit_app):
    a = edit_app
    w = g._open(a, 1)
    marks = w.word_marks()
    w.open_word(marks[0])
    w.primer_btn.invoke()
    p = a.primer
    g.pump(a)
    assert p.var.get() == w.words.shown and all(lbl.cget('image') for lbl in p.word_rows.values())
    assert {q for _, q in p.tiles} == {*primer.CAPITALS, *primer.SMALL, *primer.LIGATURES, *primer.DIGITS}
    other = next((m for m in marks if w.word_at(m) and w.word_at(m)[1][slice(*w.word_at(m)[2:])] != p.var.get()), None)
    if other:
        w.open_word(other)
        assert p.var.get() == w.words.shown                          # it follows the word that is corrected
    a.open_primer()
    assert a.primer is p                                             # one window
    p.show('B')
    assert 'V' in p.note_lbl.cget('text') and p.name_lbl.cget('text') == 'B'
    a.show_scheme('paper')
    try:
        assert p.label == 'B' and p.tiles['Capitals', 'A'].cget('background') == gw.PANEL
    finally:
        a.show_scheme(gw.DEFAULT_SCHEME)
    p.destroy()
    w.open_word(marks[0])                                            # no primer: nothing to follow
    a.open_primer()
    assert a.primer is not p and a.primer.winfo_exists()


def test_examples_from_the_book(edit_app, monkeypatch):
    a = edit_app
    a.open_primer('Burg')
    p = a.primer
    assert 'Open a book in Fraktur' in p.book_lbl.cget('text')       # the demo is in Antiqua
    monkeypatch.setattr(type(a.project), 'typeface', lambda self: 'fraktur')
    label = next(q for q in 'enraituds' if primer.words_with(a.index, q, 1)) if any(
        primer.words_with(a.index, q, 1) for q in 'enraituds') else None
    p.show(label or 'e')
    g.pump(a, lambda: 'Looking' not in p.book_lbl.cget('text'))
    assert len(p.examples.winfo_children()) == (len(gui_primer.pictures(a.index, label, 1)) if label else 0)
    p.show('X')
    g.pump(a, lambda: 'Not found' in p.book_lbl.cget('text'))
