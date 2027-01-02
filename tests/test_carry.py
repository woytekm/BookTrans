"""carry.py: human corrections find their words again after the scans were read again."""
import json

import carry as C
import ocr_decisions as OD
import unit_edits as UE

A = 'Aus den Urkunden geht hervor, daß die Kirche in Alt-Wette schon früh auf Veranlassung des Konservators diese einer terzogen, da mit Recht'
B = 'ein Vorhandensein alter Wandmalereien vermutet werden durfte, denn gerade die schlesischen Kirchen sind vesten Falles bemalt.'


def _doc(*raws):
    return {'units': [{'unit_id': 'u%04d' % (i + 1), 'text_raw': r, 'text': r} for i, r in enumerate(raws)]}


def _again(old, human, new, decisions=None):
    """Edits ``{unit number: text}`` made on ``old``, then the document ``new``. -> (doc, edits, report, texts)"""
    d, edits = _doc(*old), UE.empty()
    for i, t in human.items():
        UE.set_edit(edits, d['units'][i], t)
    UE.apply_edits(d, edits)
    texts = C.keep_texts(C.load_texts('/none'), d, edits, decisions or OD.empty())
    n = _doc(*new)
    edits = UE.rekey(edits, UE.apply_edits(n, edits))
    return n, edits, C.carry_edits(n, edits, texts), texts


def test_an_edit_follows_its_word_into_a_joined_paragraph():
    n, edits, r, _ = _again([A, B], {1: B.replace('vesten', 'besten')}, ['Titel', A + ' ' + B])
    assert r == {'carried': ['u0002'], 'left': []}
    assert n['units'][1]['text'] == A + ' ' + B.replace('vesten', 'besten') and n['units'][1]['text_ocrfix'] == A + ' ' + B
    assert list(edits['units']) == ['u0002'] and edits['units']['u0002']['base'] == UE.text_hash(n['units'][1])


def test_a_line_added_by_hand_is_not_added_twice():
    """The OCR now reads the line itself; the other correction of the paragraph stays, and the emptied stray unit is done."""
    line = 'genauen Untersuchung un-'
    human = A.replace('einer terzogen', 'einer genauen Untersuchung unterzogen').replace('Alt-Wette', 'Alt Wette')
    new = A.replace('einer terzogen', 'einer genauen Untersuchung unterzogen')
    n, edits, r, _ = _again([A, line], {0: human, 1: ''}, [new])
    assert n['units'][0]['text'] == human and r == {'carried': ['u0001'], 'left': []} and len(edits['units']) == 1


def test_a_correction_the_new_reading_has_already_is_done():
    n, edits, r, _ = _again([B], {0: B.replace('vesten', 'besten')}, [B.replace('vesten', 'besten') + ' Und mehr.'])
    assert edits['units'] == {} and r == {'carried': [], 'left': []} and 'ocr_edited' not in n['units'][0]


def test_a_word_read_differently_is_left_and_listed():
    """Two changes: one has its place, the other's word reads differently now - it is not guessed, and not tried again."""
    human = B.replace('vesten', 'besten').replace('alter Wandmalereien', 'uralter Wandmalereien')
    new = 'Neu: ' + B.replace('vesten', 'festen')
    n, edits, r, texts = _again([B], {0: human}, [new])
    assert n['units'][0]['text'] == new.replace('alter Wandmalereien', 'uralter Wandmalereien')
    assert r == {'carried': ['u0001'], 'left': ['u0001~stale']}
    assert [(c['before'], c['after']) for c in edits['units']['u0001~stale']['left']] == [('vesten', 'besten')]
    before = json.dumps(edits)
    again = _doc(new)
    e2 = UE.rekey(edits, UE.apply_edits(again, edits))
    assert C.carry_edits(again, e2, texts) == {'carried': [], 'left': []} and json.dumps(e2) == before
    rows = C.set_aside(n, edits, OD.empty(), texts)
    assert [(x['before'], x['after'], x['unit']) for x in rows] == [('vesten', 'besten', 'u0001')]


def test_an_edit_without_a_kept_text_is_listed_against_the_present_text():
    """From before 0.72: only the differences are listed; the longer paragraph around it is none."""
    edits = {'schema': '1.0', 'units': {'u0009~stale': {'base': 'x', 'text': B.replace('vesten', 'besten')}}}
    d = _doc(A, 'Davor steht mehr. ' + B + ' Dahinter auch.')
    dec = dict(OD.empty(), stale={'u0003|alt|1': {'resolution': '=', 'base': 'y'}})
    assert [(r['before'], r['after'], r['unit']) for r in C.set_aside(d, edits, dec, C.load_texts('/none'))] == [
        ('vesten', 'besten', 'u0002')]


def test_nothing_is_placed_in_another_passage():
    other = 'Ganz anderer Text ohne jede Verwandtschaft, der nur das Wort vesten enthält und sonst nichts davon.'
    n, edits, r, _ = _again([B], {0: B.replace('vesten', 'besten')}, [other])
    assert n['units'][0]['text'] == other and r['carried'] == [] and list(edits['units']) == ['u0001~stale']
    assert 'left' not in edits['units']['u0001~stale']                 # tried again when the pages come back


def test_two_equal_places_are_not_guessed():
    n, edits, r, _ = _again([B], {0: B.replace('vesten', 'besten')}, [B + ' x', B + ' y'])
    assert r['carried'] == [] and [u['text'] for u in n['units']] == [B + ' x', B + ' y']


def test_edits_of_two_paragraphs_meet_in_one_and_an_edit_made_since_stays():
    n, edits, r, _ = _again([A, B], {0: A.replace('früh', 'sehr früh'), 1: B.replace('vesten', 'besten')}, [A + ' ' + B])
    want = A.replace('früh', 'sehr früh') + ' ' + B.replace('vesten', 'besten')
    assert n['units'][0]['text'] == want and len(edits['units']) == 1
    # corrected again after the new reading, before the old edit is placed
    d, edits = _doc(B), UE.empty()
    UE.set_edit(edits, d['units'][0], B.replace('vesten', 'besten'))
    texts = C.keep_texts(C.load_texts('/none'), d, edits, OD.empty())
    n = _doc(B + ' Mehr dazu.')
    edits = UE.rekey(edits, UE.apply_edits(n, edits))
    UE.set_edit(edits, n['units'][0], B + ' Mehr davon.')
    UE.apply_edits(n, {'units': {'u0001': edits['units']['u0001']}})
    C.carry_edits(n, edits, texts)
    assert n['units'][0]['text'] == B.replace('vesten', 'besten') + ' Mehr davon.' == edits['units']['u0001']['text']
    assert n['units'][0]['text_ocrfix'] == B + ' Mehr dazu.'


def test_the_corrected_document_of_the_run_gives_the_same_again():
    """ocrfix.py places the edits in document.corrected.json; the GUI then loads that document and stores the entries."""
    human = B.replace('ein Vorhandensein alter', 'Ein Vorhandensein Alter')           # two changes close together
    n, edits, r, texts = _again([B], {0: human}, [A + ' ' + B])
    d, e2 = _doc(B), UE.empty()
    UE.set_edit(e2, d['units'][0], human)
    e2 = UE.rekey(e2, UE.apply_edits(n, e2))
    assert C.carry_edits(n, e2, texts) == {'carried': ['u0001'], 'left': []}
    assert n['units'][0]['text'] == A + ' ' + human and e2['units']['u0001']['text'] == A + ' ' + human


def test_forward_corrections_keep_their_mark():
    d, edits = _doc(B), UE.empty()
    at = B.index('vesten')
    UE.set_edit(edits, d['units'][0], B.replace('vesten', 'besten'), [{'offset': at, 'token': 'vesten', 'word': 'besten'}])
    texts = C.keep_texts(C.load_texts('/none'), d, edits, OD.empty())
    n = _doc(A + ' ' + B)
    edits = UE.rekey(edits, UE.apply_edits(n, edits))
    C.carry_edits(n, edits, texts)
    assert edits['units']['u0001']['forward'] == [{'offset': len(A) + 1 + at, 'token': 'vesten', 'word': 'besten'}]
    assert n['units'][0]['ocr_forward'] == edits['units']['u0001']['forward']


def test_a_decision_moves_with_its_word_and_counts_anew():
    d, dec = _doc(A, B), OD.empty()
    OD.resolve(dec, 'u0002|vesten|1', 'besten')
    OD.resolve(dec, 'u0001|Wette|1')
    OD.stamp(dec, {u['unit_id']: u for u in d['units']})
    texts = C.keep_texts(C.load_texts('/none'), d, UE.empty(), dec)
    n = _doc('Eine vesten Zeile davor. ' + A.replace('Alt-Wette', 'Alt-Wetto') + ' ' + B)
    out, _moved, stale = OD.remap(dec, n)
    assert C.carry_decisions(out, n, texts, stale) == ['u0002|vesten|1']
    assert out['resolutions'] == {'u0001|vesten|2': 'besten'} and list(out['stale']) == ['u0001|Wette|1']
    assert OD.remap(out, n)[0]['resolutions'] == out['resolutions']            # tied to the new text: stays


def test_kept_texts_drop_what_nothing_refers_to(tmp_path):
    d, edits = _doc(A, B), UE.empty()
    UE.set_edit(edits, d['units'][0], A + '!')
    t = C.keep_texts(C.load_texts('/none'), d, edits, OD.empty())
    t2 = C.keep_texts(t, _doc('Neu'), edits, OD.empty())
    assert sorted(x['raw'] for x in t2['units'].values()) == sorted([A, 'Neu'])
    C.save_texts(tmp_path / 'r' / 'ocr_texts.json', t2)
    assert C.load_texts(tmp_path / 'r' / 'ocr_texts.json') == t2
    (tmp_path / 'r' / 'ocr_texts.json').write_text('[')
    assert C.load_texts(tmp_path / 'r' / 'ocr_texts.json')['units'] == {}


def test_hash_of_an_edited_unit_without_ocr_correction_is_that_of_the_ocr_text():
    u = {'unit_id': 'u0001', 'text': B}
    edits, h = UE.empty(), UE.text_hash(u)
    UE.set_edit(edits, u, B + '!')
    UE.apply_edits({'units': [u]}, edits)
    assert UE.text_hash(u) == h


def test_the_last_word_corrected_where_the_new_text_ends_before_it():
    """A register read as running text, now one unit per entry: the corrected word is in the next unit, and the text that
    has the words before it ends there."""
    old = 'Gersdorf bei Görlitz Ober-Lichteng'
    n, edits, r, _ = _again([old], {0: old.replace('Lichteng', 'Lichtenau')}, ['Gersdorf bei Görlitz', 'Ober-Lichtenau'])
    assert [u['text'] for u in n['units']] == ['Gersdorf bei Görlitz', 'Ober-Lichtenau']
    assert r == {'carried': [], 'left': ['u0001~stale']}
    assert edits['units']['u0001~stale']['text'] == 'Gersdorf bei Görlitz Ober-Lichtenau'     # kept, listed in the GUI
