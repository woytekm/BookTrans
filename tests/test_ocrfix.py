"""ocrfix.py with a tiny synthetic lexicon (the real dictionaries are downloaded, not in the repository)."""
import json

import pytest

pytest.importorskip('symspellpy')
import ocrfix as O   # noqa: E402

WORDS = {
    'einfassung': 37000, 'entstellt': 52000, 'der': 2000000000, 'die': 1900000000, 'und': 1400000000,
    'nicht': 380000000, 'mehr': 70000000, 'dass': 83000000, 'zustand': 900000, 'portal': 800000,
    'gebäude': 2000000, 'wesentlichen': 900000, 'besten': 900000, 'westen': 800000, 'festen': 700000,
    'kirche': 3000000, 'kirchen': 3000000, 'ursprüngliche': 300000, 'bruchsteinen': 20000,
    'fenster': 1500000, 'bei': 500000000, 'im': 400000000, 'türen': 400000, 'sockel': 50000, 'ecken': 200000, 'geklärt': 90000, 'ist': 900000000,
}


@pytest.fixture(scope='module')
def lex():
    lx = O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False,
                   freq_lines=['%s %d' % kv for kv in WORDS.items()])
    lx.add_name('OS')
    lx.add_name('Niederschlesien')
    return lx


@pytest.fixture()
def fx(lex):
    return O.Fixer(lex, suggest=False)


def fix(fx, text, **kw):
    new, cors, flags = fx.process(text, 'u1', **kw)
    return new, cors, flags


def test_known_words_old_spelling_and_compounds_are_left_alone(fx):
    new, cors, flags = fix(fx, 'Der Zustand, daß die Kirchen und Fenstertüren nicht mehr')
    assert new == 'Der Zustand, daß die Kirchen und Fenstertüren nicht mehr'
    assert not cors and not flags


def test_confusion_is_corrected_and_recorded(fx):
    new, cors, flags = fix(fx, 'Die Binfassung ist so enistellt.')
    assert new == 'Die Einfassung ist so entstellt.'
    assert [(c['before'], c['after'], c['rule']) for c in cors] == [
        ('Binfassung', 'Einfassung', 'ocr_confusion'), ('enistellt', 'entstellt', 'ocr_confusion')]
    assert cors[0]['offset'] == 4 and not flags


def test_glossary_name_beats_edit_distance(fx):
    new, cors, _ = fix(fx, 'In Niederschlesten sind sie häufig.')
    assert 'Niederschlesien' in new and cors[0]['cost'] < 0.5


def test_lost_space_between_common_words(fx):
    new, cors, _ = fix(fx, 'Es ist nichtmehr zu ermitteln.')
    assert 'nicht mehr' in new and cors[0]['rule'] == 'lost_space'


def test_inner_capital_splits_words(fx):
    new, cors, _ = fix(fx, 'an die Kirchen und dieKirche stehen')
    assert 'die Kirche' in new


def test_abbreviation_glued_to_next_word(fx):
    new, cors, _ = fix(fx, 'wie z. B.in der Provinz')
    assert new == 'wie z. B. in der Provinz' and cors[0]['rule'] == 'abbrev_space'
    assert cors[0]['before'] == 'B.' and cors[0]['after'] == 'B. '


def test_digit_for_letter_uses_project_names(fx):
    new, cors, _ = fix(fx, 'PITSCHEN O8, Friedland OS')
    assert new == 'PITSCHEN OS, Friedland OS'


def test_ambiguous_candidates_are_flagged_not_changed(fx):
    new, cors, flags = fix(fx, 'im vesten der Kirche')
    assert new == 'im vesten der Kirche' and not cors
    f = flags[0]
    assert f['token'] == 'vesten' and f['reason'] == 'ambiguous' and f['severity'] == 'medium'
    assert {c['text'] for c in f['candidates']} >= {'besten', 'westen', 'festen'}
    assert f['resolution'] is None and 'vesten' in f['context']


def test_short_unknown_word_only_flagged(fx):
    new, cors, flags = fix(fx, 'Die Kirche lie nicht')
    assert 'lie' in new and not cors and flags[0]['token'] == 'lie'


def test_capitalised_unknown_word_with_weak_evidence_is_not_changed(lex):
    # 'Piasten' could be a name: i->l (0.7) gives a rare word, so a human decides
    lx = O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False,
                   freq_lines=['plasten 300', 'die 1900000000', 'kirche 3000000'])
    new, cors, flags = O.Fixer(lx, suggest=False).process('Die Piasten Kirche', 'u1')
    assert new == 'Die Piasten Kirche' and flags[0]['reason'] == 'name_risk'


def test_unknown_without_candidates_is_flagged_high_unless_capitalised_name(fx):
    _, _, flags = fix(fx, 'Die Kirche xqzvwk und Hamann')
    by = {f['token']: f for f in flags}
    assert by['xqzvwk']['severity'] == 'high' and by['Hamann']['severity'] == 'low'


def test_suspect_known_word_is_flagged_never_changed(lex):
    lx = O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False,
                   freq_lines=['fin 900', 'ein 900000000', 'die 1900000000'])
    new, cors, flags = O.Fixer(lx, suggest=False).process('Fin Portal', 'u1')
    assert new == 'Fin Portal' and flags[0]['reason'] == 'suspect' and flags[0]['candidates'][0]['text'] == 'Ein'


def test_human_resolution_and_accepted_words(lex):
    fx = O.Fixer(lex, suggest=False, accepted=['Hamann'])
    text = 'im vesten und im vesten bei Hamann xqzvwk'
    _, _, flags = fx.process(text, 'u1')
    assert [f['token'] for f in flags] == ['vesten', 'vesten', 'xqzvwk']     # Hamann is accepted
    res = {flags[0]['key']: 'westen', flags[1]['key']: '=', flags[2]['key']: 'Mörtel'}
    new, cors, left = fx.process(text, 'u1', res)
    assert new == 'im westen und im vesten bei Hamann Mörtel' and not left
    assert [c['rule'] for c in cors] == ['human', 'human']


def test_run_over_document_keeps_raw_text_and_skips_excluded(fx):
    doc = {'pages': [{'blocks': [
        {'kind': 'text', 'unit_id': 'u1', 'translation_status': 'translate'},
        {'kind': 'text', 'unit_id': 'u2', 'translation_status': 'exclude'}]}],
        'units': [{'unit_id': 'u1', 'text': 'Die Binfassung ist nichtmehr gut'},
                  {'unit_id': 'u2', 'text': 'Binfassung in der Zeichnung'}]}
    cors, flags = O.run(doc, fx)
    u1, u2 = doc['units']
    assert u1['text'] == 'Die Einfassung ist nicht mehr gut' and u1['text_raw'] == 'Die Binfassung ist nichtmehr gut'
    assert len(u1['ocr_corrections']) == 2 and {c['unit'] for c in cors} == {'u1'}
    assert 'text_raw' not in u2 and u2['text'] == 'Binfassung in der Zeichnung'


def test_review_file_roundtrip(tmp_path):
    p = tmp_path / 'ocr_review.json'
    p.write_text(json.dumps({'accepted_words': ['Hamann'],
        'resolved': [{'key': 'u1|Pitschen|1', 'token': 'Pitschen', 'resolution': '='}],
        'flags': [{'key': 'u1|vesten|1', 'resolution': 'westen'}, {'key': 'u1|xx|1', 'resolution': None}]}))
    res, acc = O.load_review(p)
    assert res == {'u1|vesten|1': 'westen', 'u1|Pitschen|1': '='} and acc == ['Hamann']
    assert O.load_review(tmp_path / 'missing.json') == ({}, [])


def test_helpers():
    assert O.dl_distance('Binfassung', 'Einfassung') == 1 and O.dl_distance('ab', 'ba') == 1
    assert O.recase('BOSDORF', 'bösdorf') == 'BÖSDORF' and O.recase('Haus', 'hans') == 'Hans'


def test_aggressive_policy_changes_more_but_still_flags_ties_and_hopeless_words():
    lx = O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False,
                   freq_lines=['plasten 300', 'die 1900000000', 'kirche 3000000', 'besten 900000', 'westen 800000',
                               'rang 500000', 'lie 1'])
    text = 'Die Piasten Kirche im vesten xqzvwk'
    strict = O.Fixer(lx, suggest=False).process(text, 'u1')
    aggr = O.Fixer(lx, suggest=False, aggressive=True).process(text, 'u1')
    assert 'Piasten' in strict[0] and strict[2][0]['reason'] == 'name_risk'          # a possible name: human decides
    assert aggr[0].startswith('Die Plasten Kirche')                                   # aggressive: changed
    for new, cors, flags in (strict, aggr):
        assert {f['token'] for f in flags} >= {'xqzvwk'}                              # hopeless: flagged in both modes
    assert 'vesten' in aggr[0] and 'vesten' in [f['token'] for f in aggr[2]]          # dead heat: still flagged


def test_policy_names():
    assert set(O.POLICIES) == {'strict', 'aggressive'}
    assert O.POLICIES['aggressive']['auto_max'] > O.POLICIES['strict']['auto_max']


# ---------------------------------------------------------------- names and other correct words (0.76)
def _names(text, book='', words='', glossary=()):
    lines = ['parser 90000', 'einer 900000000', 'provinz 9000000', 'kästner 20000', 'südportal 20000', 'große 9000000', 'straßen 9000000',
             'trossen 90000', 'bande 900000', 'hofbande 20000', 'hauptportal 90000', 'museum 9000000', 'wilhelms 900000', 'tal 9000000',
             'weiße 9000000', 'der 2000000000', 'in 2000000000', 'schmolz 50000', 'möglich 90000000']
    lx = O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False, freq_lines=lines)
    for g in glossary:
        lx.add_name(g)
    fx = O.Fixer(lx, suggest=False, book=O.BookWords([text, book]), first_names=['August', 'Johann'])
    new, cors, flags = fx.process(text, 'u1')
    return new, {f['token']: (f['reason'], f['severity']) for f in flags}


def test_a_name_is_kept_in_capitals_too_and_flagged():
    assert _names('PARLER') == ('PARLER', {'PARLER': ('name_risk', 'medium')})              # nothing speaks for PARSER
    assert _names('PARLER', 'Parler und Parler') == ('PARLER', {'PARLER': ('name_risk', 'low')})     # it recurs


def test_the_words_around_tell_a_name():
    book = 'Einer Einer Einer Einer Einer Einer Schmolz Schmolz Schmolz Schmolz Schmolz'
    for text, w in (('der F. Eitner', 'Eitner'), ('Johann von Schmoltz', 'Schmoltz'), ('Kreis Schmoltz', 'Schmoltz'),
                    ('Dr. H. Schmoltz', 'Schmoltz')):
        new, flags = _names(text, book)
        assert new == text and flags[w] == ('name_risk', 'low')
    assert _names('KASTNER, AUGUST')[0] == 'KASTNER, AUGUST'
    assert not O.BEFORE_NAME.search('z. B. ') and not O.BEFORE_NAME.search('im Bau. ')


def test_a_misreading_of_a_word_the_book_uses_is_still_corrected():
    assert _names('Die Proyinz', 'Provinz ' * 5)[0] == 'Die Provinz'
    assert _names('Die Proyinz', 'Provinz ' * 4)[0] == 'Die Proyinz'
    assert _names('Mödlich', 'möglich ' * 50)[0] == 'Mödlich'                               # there never with a capital
    assert _names('SUDPORTAL')[0] == 'SÜDPORTAL'


def test_capitals_have_no_sz():
    assert _names('GROSSE STRASSEN') == ('GROSSE STRASSEN', {})
    assert O.ss_as_sz('Grosse') == [] and set(O.ss_as_sz('SSASS')) == {'ßass', 'ssaß', 'ßaß'}


def test_a_book_without_sz_is_told_from_a_name_with_ss():
    assert _names('Die Weisse', 'Weisse Strasse Grosse')[0] == 'Die Weiße'
    assert _names('Die Weisse', 'Weisse große weiß Straße')[0] == 'Die Weisse'


def test_a_local_word_of_the_book_is_kept_in_compounds():
    assert _names('Hofbaude', 'Baude Baude Baude')[0] == 'Hofbaude'
    assert _names('Museumin', 'Seumin Seumin Seumin')[0] == 'Museumin'


def test_a_name_is_not_split_but_a_lost_space_is():
    assert _names('Wilhelmstal') == ('Wilhelmstal', {'Wilhelmstal': ('name_risk', 'medium')})
    assert _names('Hauptportalder Museumin')[0] == 'Hauptportal der Museum in'


def test_a_glossary_name_with_an_ending_is_known():
    assert _names('Kreuzburger Kreuzburgs', glossary=['Kreuzburg', 'Kreuzbürger']) == ('Kreuzburger Kreuzburgs', {})


def test_first_names_file_is_read():
    assert {'august', 'johann', 'wilhelm'} <= O.load_first_names() and '#' not in ''.join(O.load_first_names())


TEXTS = ['Die Binfassung ist so enistellt, nichtmehr im Zustand.', 'Der Xqzwerty und die Binfassung bei Kirchen-Fenster.',
         'O8 und Niederschlesten, der Pestzustand; a. b Fin 15a 3x4']


def _book(tmp_path, texts=TEXTS):
    p = tmp_path / 'document.json'
    p.write_text(json.dumps({'pages': [], 'units': [{'unit_id': 'u%d' % i, 'text': t} for i, t in enumerate(texts)]}), encoding='utf-8')
    return p


def _run(monkeypatch, lex, *args):
    """``ocrfix.py run`` with the small lexicon -> (the three results, the words looked up)."""
    looked = []
    real = O.Fixer._look_up
    monkeypatch.setattr(O, 'Lexicon', lambda **k: lex)
    monkeypatch.setattr(O.Fixer, '_look_up', lambda self, tok, dot: looked.append(tok) or real(self, tok, dot))
    monkeypatch.setattr('sys.argv', ['ocrfix.py', 'run'] + [str(x) for x in args])
    O.main()
    monkeypatch.setattr(O.Fixer, '_look_up', real)
    d = args[0].parent
    return [(d / n).read_text(encoding='utf-8') for n in ('document.corrected.json', 'ocr_corrections.json', 'ocr_review.json')], \
        [w for w in looked if len(w) > 1]


def test_a_second_run_looks_up_only_new_words_and_gives_the_same(tmp_path, monkeypatch, lex):
    doc = _book(tmp_path)
    first, looked = _run(monkeypatch, lex, doc)
    assert len(looked) == len(set(looked)) and 'Binfassung' in looked      # a word that comes twice is looked up once
    second, looked = _run(monkeypatch, lex, doc)
    assert second == first and looked == [] and 'enistellt' in first[1] and 'Xqzwerty' in first[2]
    _book(tmp_path, ['Der Sockcl.'] + TEXTS)                               # a scan read again
    third, looked = _run(monkeypatch, lex, doc)
    assert looked == ['Sockcl']
    (tmp_path / O.wordstore.NAME).unlink()
    (tmp_path / 'ocr_review.json').unlink()
    assert _run(monkeypatch, lex, doc)[0] == third                         # as without a store


def test_names_and_decisions_are_worked_out_afresh(tmp_path, monkeypatch, lex):
    doc = _book(tmp_path, ['Die Binfassung.'])
    assert 'Einfassung' in _run(monkeypatch, lex, doc)[0][0]
    doc = _book(tmp_path, ['Die Binfassung.', 'Joseph Binfassung.', 'Herr Binfassung.'])    # now the book says it is a name
    (d, _, review), looked = _run(monkeypatch, lex, doc)
    assert 'Einfassung' not in d and 'Binfassung' in review and 'Binfassung' not in looked


def test_other_dictionaries_options_or_programs_start_a_new_store(tmp_path, monkeypatch, lex):
    doc = _book(tmp_path)
    _run(monkeypatch, lex, doc)
    assert _run(monkeypatch, lex, doc, '--aggressive')[1]
    g = tmp_path / 'g.csv'
    g.write_text('de,pl\nBreslau,Wrocław\n', encoding='utf-8')
    assert _run(monkeypatch, lex, doc, '--glossary', g)[1] and not _run(monkeypatch, lex, doc, '--glossary', g)[1]
    g.write_text('de,pl\nOppeln,Opole\n', encoding='utf-8')
    assert _run(monkeypatch, lex, doc, '--glossary', g)[1]
    for broken in ('{', '[]', '{"signature": 1}'):
        (tmp_path / O.wordstore.NAME).write_text(broken)
        assert _run(monkeypatch, lex, doc, '--glossary', g)[1]


def test_a_stopped_run_keeps_its_words(tmp_path, monkeypatch):
    monkeypatch.setattr(O.wordstore, 'SAVE_EVERY', -1)
    s = O.wordstore.WordStore(tmp_path / 'w.json', 'x')
    s.get('a', lambda: None)
    s.get('b', lambda: ['fix', []])
    t = O.wordstore.WordStore(tmp_path / 'w.json', 'x')                    # never saved at the end
    assert t.get('a', lambda: 1 / 0) is None and t.get('b', lambda: 1 / 0) == ['fix', []] and (t.reused, t.new) == (2, 0)
    assert O.wordstore.WordStore(tmp_path / 'w.json', 'y').words == {}
    O.wordstore.WordStore(tmp_path / 'no' / 'w.json', 'x').save()          # cannot be written: no error


def test_a_long_run_tells_how_far_it_is(tmp_path, monkeypatch, lex, capsys):
    doc = _book(tmp_path)
    _run(monkeypatch, lex, doc)
    assert 'new words looked up' not in capsys.readouterr().err             # finished before the first line is due
    (tmp_path / O.wordstore.NAME).unlink()
    monkeypatch.setattr(O.Progress, 'EVERY', 0)
    _run(monkeypatch, lex, doc)
    err = capsys.readouterr().err
    assert 'unit 1 of 3 (0%), 1 new words looked up' in err and 'unit 3 of 3 (66%)' in err


# ---------------------------------------------------------------- Fraktur ligatures
FRAKTUR = {'schutz': 500000, 'stücke': 400000, 'stück': 900000, 'nach': 90000000, 'fritz': 300000, 'friß': 900, 'entdeckung': 200000,
           'haus': 900000, 'zuletzt': 700000, 'aufsatz': 100000, 'zweistöckig': 9000, 'die': 900000000, 'für': 900000000, 'trocken': 200000,
           'trotzen': 150000}


@pytest.fixture(scope='module')
def flex():
    return O.Lexicon(dict_dir='/nonexistent', vocab=(), use_hunspell=False, freq_lines=['%s %d' % kv for kv in FRAKTUR.items()])


def test_misread_ligatures_become_words_and_stay_to_be_checked(flex):
    text = 'Schuß für die Stüke, nah die Entde>ung zuleßt zweistö>kig'
    new, cors, flags = fix(O.Fixer(flex, suggest=False, fraktur=True), text)
    assert new == 'Schutz für die Stücke, nach die Entdeckung zuletzt zweistöckig' and not flags
    assert {c['rule'] for c in cors} == {'ligature'} and cors[0]['key'] == 'u1|Schuß|1'
    assert all(text[c['offset']:].startswith(c['before']) for c in cors)
    new, cors, _ = fix(O.Fixer(flex, suggest=False), 'Schuß')                    # Antiqua: no ligatures
    assert not any(c['rule'] == 'ligature' for c in cors)


def test_two_possible_words_are_offered_not_chosen(flex):
    new, cors, flags = fix(O.Fixer(flex, suggest=False, fraktur=True), 'die troken')
    assert new == 'die troken' and not cors
    assert flags[0]['reason'] == 'ambiguous' and [c['text'] for c in flags[0]['candidates']] == ['trocken', 'trotzen']


def test_a_known_word_that_looks_like_a_ligature_slip_is_only_marked(flex):
    new, cors, flags = fix(O.Fixer(flex, suggest=False, fraktur=True), 'die Friß')
    assert new == 'die Friß' and not cors
    assert (flags[0]['reason'], flags[0]['severity'], flags[0]['candidates'][0]['text']) == ('suspect', 'low', 'Fritz')
    assert not fix(O.Fixer(flex, suggest=False), 'die Friß')[2]


def test_a_sign_for_ck_in_a_name_is_replaced_and_a_decision_is_kept(flex):
    fx = O.Fixer(flex, suggest=False, fraktur=True)
    assert fix(fx, 'die Staue>')[0] == 'die Staueck'
    new, cors, _ = fix(fx, 'die Schuß', resolutions={'u1|Schuß|1': 'Schutz'})
    assert new == 'die Schutz' and cors[0]['rule'] == 'human'
    assert fix(fx, 'die Schuß', resolutions={'u1|Schuß|1': '='})[0] == 'die Schuß'
