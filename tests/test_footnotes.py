"""Footnote classification in Stage 2: small lines at the foot of a column, wherever they start, one block per note."""
import footnotes
import stage2


def line(y, text, h=12, x1=72, x2=642):
    return {'bbox': [x1, y, x2, y + h + 3], 'glyph_height': h, 'type': 'body_line', 'text': text}


def body_and_notes(gap=22):
    body = [line(764 + i * 22, 'Fließtext Zeile %d mit genug Wörtern hier' % i, h=14) for i in range(9)]
    top = body[-1]['bbox'][3] + gap
    notes = [line(top, '1 Hinweis auf das anliegende Schrifttumsverzeichnis: die Zahl'),
             line(top + 19, 'die laufende Nummer des Verzeichnisses, des Belegwerkes.'),
             line(top + 38, '2 ... Wir haben verstattet und verstatten gnädig'),
             line(top + 57, 'der Pfarrkirche d. hl. Jakobus ... erbauen könne.“')]
    return body, notes


def test_small_lines_at_the_foot_are_footnotes_above_the_old_bottom_band():
    """Scan 0010 p71: the notes start at 76 % of the page height; the old rule wanted 82 %."""
    body, notes = body_and_notes()
    stage2.mark_foot_notes(body + notes, 14.0, 1310)
    assert all(l['type'] == 'footnote_or_footer' for l in notes)
    assert all(l['type'] == 'body_line' for l in body)


def test_small_text_with_normal_leading_or_body_text_below_is_not_a_footnote():
    body, notes = body_and_notes(gap=6)                  # continues the text above
    stage2.mark_foot_notes(body + notes, 14.0, 1310)
    assert all(l['type'] == 'body_line' for l in notes)
    body, notes = body_and_notes()
    after = [line(notes[-1]['bbox'][3] + 20, 'Und weiter geht der Fließtext auf dieser Seite', h=14)]
    stage2.mark_foot_notes(body + notes + after, 14.0, 1310)
    assert all(l['type'] == 'body_line' for l in notes)  # a small passage inside the text
    _, notes = body_and_notes()
    stage2.mark_foot_notes(notes, 14.0, 2400)            # small print alone in the upper half: text, not notes
    assert all(l['type'] == 'body_line' for l in notes)


def test_a_speck_does_not_start_a_footnote():
    body, _ = body_and_notes()
    speck = line(1100, '|', h=10, x1=65, x2=67)
    stage2.mark_foot_notes(body + [speck], 14.0, 1310)
    assert speck['type'] == 'body_line'


def test_each_note_is_its_own_block():
    _, notes = body_and_notes()
    parts = stage2.split_notes(notes)
    assert [len(p) for p in parts] == [2, 2]
    one = [{'text': 'Vgl. Lutsch, Verzeichnis der'}, {'text': '1298 erwähnt.'}]   # no sentence end before "1298"
    assert len(stage2.split_notes(one)) == 1
    marks = [{'text': 'Erste Anmerkung.'}, {'text': '2) Zweite'}, {'text': 'Ende.'}, {'text': '³ Dritte'},
             {'text': 'Schluss.'}, {'text': '* Stern'}]
    assert [len(p) for p in stage2.split_notes(marks)] == [1, 2, 2, 1]


def test_a_note_under_the_last_paragraph_counts_anywhere_on_the_page():
    """Page 70: the chapter ends half way down; a two-line "Literatur:" note in smaller type follows the last
    paragraph at 46 % of the page height.  It was set as body text and flowed into the paragraph above."""
    body, _ = body_and_notes()
    note = [line(980, 'Literatur: Romanische Portale in Niederösterreich von Richard Kurt'),
            line(998, 'und französische Kunst im Mittelalter von Richard Hamann 1923.')]
    stage2.mark_foot_notes(body + note, 14.0, 2400)      # 980 / 2400 = 41 %
    assert all(l['type'] == 'footnote_or_footer' for l in note)


def _page_of(n_body, n_notes, first_note, gap=40, notes=13.0):
    """``n_body`` lines of 16 px, a gap, ``n_notes`` smaller lines to the foot of the page."""
    def line(y, h, text):
        return {'bbox': [100, y, 760, y + int(h)], 'glyph_height': h, 'text': text, 'confidence': 95.0, 'uppercase_ratio': .05,
                'word_count': 9}
    out, y = [], 600
    for i in range(n_body):
        out.append(line(y, 16.0, 'beobachten wir in den beiden oberen Bildern der Süd-'))
        y += 27
    y += gap - 11
    for i in range(n_notes):
        out.append(line(y, notes, first_note if i == 0 else 'mäßig betriebener Kunst lassen sich bis ins Altertum'))
        y += 23
    return out


def _types(lines, page=None):
    ls, body = stage2.classify_lines(lines, [], 1529, page)
    return body, [l['type'] for l in sorted(ls, key=lambda l: l['bbox'][1])]


def test_a_note_longer_than_the_text_above_it_is_still_a_note():
    body, types = _types(_page_of(7, 18, '1% Vorlagen und Handweisungen als Voraussetzungen'))
    assert body == 16.0 and types == ['body_line'] * 7 + ['footnote_or_footer'] * 18
    regs = stage2.build_regions(_page_of_classified(7, 18), body)
    assert [r['type'] for r in regs] == ['paragraph', 'footnote_or_footer']


def _page_of_classified(a, b):
    return stage2.classify_lines(_page_of(a, b, '11 Vorlagen und Handweisungen'), [], 1529)[0]


def test_a_note_without_a_number_needs_the_printed_rule():
    import numpy as np
    page = np.full((1529, 1065, 3), 225, np.uint8)
    assert _types(_page_of(7, 18, 'Vorlagen und Handweisungen'), page)[0] == 13.0       # may be a lead over ordinary text
    y = 600 + 6 * 27 + 16 + 20
    page[y:y + 1, 100:400] = 60
    page[y + 1:y + 2, 400:500] = 60                                                     # not quite level
    assert _types(_page_of(7, 18, 'Vorlagen und Handweisungen'), page)[0] == 16.0


def test_the_body_size_of_other_pages_does_not_change():
    assert _types(_page_of(20, 5, '1) Vgl. Lutsch'))[0] == 16.0                         # the usual page
    assert _types(_page_of(7, 18, '1 Vorlagen', gap=11))[0] == 13.0                     # no gap
    assert _types(_page_of(7, 18, '1 Vorlagen', notes=15.0))[0] == 15.0                 # hardly smaller


def note_page(mark='1)', space=34, step=19, h=14):
    """Notes in letters as tall as the text's (Fraktur, a point smaller): told by mark, space and leading."""
    body = [line(100 + i * 24, 'Fließtext Zeile %d mit genug Wörtern hier' % i, h=14) for i in range(9)]
    top = body[-1]['bbox'][1] + space
    notes = [line(top, mark + ' Vgl. Krause, W., Oberschlesische Laubenhäuser, in der', h=h),
             line(top + step, 'Zeitschrift 1936, Heft 4, mit der Aufnahme.', h=h),
             line(top + 2 * step, '2) Schuh, G., Oberschlesische Bauernspeicher.', h=h)]
    return body, notes


def test_notes_in_letters_as_tall_as_the_text_are_found():
    for mark in ('1)', '(1)', '?)', 'l)', '*)', '*', '¹', '7'):
        body, notes = note_page(mark)
        number = line(notes[-1]['bbox'][1] + 33, '18', x1=72, x2=90)
        stage2.mark_foot_notes(body + notes + [number], 14.0, 1500)
        assert [l['type'] for l in notes] == ['footnote_or_footer'] * 3, mark
        assert {l['type'] for l in body + [number]} == {'body_line'}
        assert [len(p) for p in stage2.split_notes(notes)] == [2, 1]


def test_lists_and_text_are_not_notes():
    for kw in ({'mark': 'a)'}, {'mark': 'Auch'}, {'space': 24}, {'step': 24}):
        body, notes = note_page(**kw)
        assert footnotes.first_note(body + notes) is None, kw
    body, notes = note_page()
    after = [line(notes[-1]['bbox'][1] + 40 + i * 24, 'Und weiter geht der Text der Seite') for i in range(4)]
    assert footnotes.first_note(body + notes + after) is None
    body, notes = note_page()                            # a single line: only smaller letters can tell it from a list
    assert footnotes.first_note(body + notes[:1]) is None
    body, notes = note_page(h=11)
    assert footnotes.first_note(body + notes[:1]) == 9
    assert footnotes.first_note([]) is None


def test_lines_of_a_note_that_overlap_by_a_pixel_stay_together():
    """Helmigk page 25 R: the box of the first line ends at 1233, the second line starts at 1231."""
    note = [{'bbox': [78, 1211, 797, 1233], 'text': '3) Die H. Palm in einer Reihe'}, {'bbox': [50, 1231, 799, 1248], 'text': 'schlesien bringt.'},
            {'bbox': [50, 1249, 644, 1267], 'text': 'skript vor der Drucklegung.'}]
    assert [len(g) for g in stage2.group_stacked_lines(note, .3)] == [3]


def test_the_notes_of_a_page_start_at_one_edge():
    def note(i, box, text, **k):
        return {'block_id': i, 'kind': 'text', 'role': 'footnote_or_footer', 'bbox': box, 'text': text, 'typography': {'glyph_height_px': 12.0},
                'lines': [{'bbox': box, 'text': text}], **k}
    page = {'layout': {'columns': [{'left': 56.0, 'right': 810.0}]}, 'blocks': [
        note('a', [57, 1195, 810, 1229], '\u00b9) Aubin'), note('b', [83, 1235, 810, 1254], '\u00b2) Partsch'),      # reaches the right edge
        note('c', [82, 1257, 300, 1276], '\u00b3) Zimmermann'), note('d', [320, 1257, 600, 1276], '\u2074) on the same line'),
        note('e', [300, 1400, 500, 1420], 'Printed in Oppeln')]}
    out = {b['block_id']: b for b in footnotes.flush(page)['blocks']}
    assert [out[i]['bbox'][0] for i in 'abcde'] == [56.0, 56.0, 56.0, 320, 300]
    assert out['b']['anchor'] == 'left' and 'anchor' not in out['e'] and page['blocks'][1]['bbox'][0] == 83
