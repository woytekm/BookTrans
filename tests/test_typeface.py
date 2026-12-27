"""Fraktur or Antiqua: detection, OCR data, cleaned text, the default font and the project settings."""
import hashlib
import json
from pathlib import Path

import pytest

import booktrans as B
import envcheck as E
import project as PR
import typeface as T
import typeset as TS


def totals(deu, latf=None):
    d = {'deu': list(deu)}
    if latf:
        d['deu_latf'] = list(latf)
    return d


def test_the_model_that_reads_more_words_well_wins():
    # letters, letters read well, letters x confidence; numbers measured on real books
    assert T.judge(totals((1077, 299, 60000), (1059, 767, 82000))) == 'fraktur'
    assert T.judge(totals((803, 459, 56000), (802, 639, 66000))) == 'fraktur'        # the closest Fraktur scan
    assert T.judge(totals((895, 851, 82000), (893, 828, 80000))) == 'antiqua'        # the closest Antiqua scan
    assert T.judge(totals((171, 0, 500), (543, 0, 500))) is None                     # a plate


def test_without_the_fraktur_model_the_confidence_decides():
    assert T.judge(totals((1000, 800, 87000))) == 'antiqua'
    assert T.judge(totals((1000, 350, 61000))) == 'missing'
    assert T.judge(totals((40, 0, 200))) is None


def test_scans_are_picked_over_the_whole_book():
    k = T.pick(200)
    assert len(k) == T.MAX_SCANS and k[0] == 100 and min(k) == 20 and max(k) == 180
    assert T.pick(2) == [0, 1] and T.pick(1) == [0] and sorted(T.pick(9)) == list(range(9))


def fake(monkeypatch, have=('deu', 'deu_latf')):
    monkeypatch.setattr(T, 'installed', lambda: ('/nowhere', list(have)))
    monkeypatch.setattr(T, 'local_langs', lambda: [])
    monkeypatch.setattr(T, 'have_words', lambda: False)


def test_detect_reads_on_until_there_is_enough_text(monkeypatch):
    fake(monkeypatch)
    seen = []

    def read(t, langs):
        seen.append(t)
        return {x: [0, 0, 0] if len(seen) <= 3 else [900, 300 if x == 'deu' else 800, 70000] for x in langs}
    monkeypatch.setattr(T, 'BATCH', 1)
    d = T.detect(['%d.tif' % i for i in range(50)], read)
    assert (d['typeface'], d['lang'], d['found'], len(seen)) == ('fraktur', 'deu_latf', True, 4)
    d = T.detect(['a.tif'], lambda t, langs: {x: [0, 0, 0] for x in langs})
    assert (d['typeface'], d['lang'], d['found']) == ('antiqua', 'deu', False)


def test_fraktur_without_its_data_stops_with_the_command_to_get_them(monkeypatch):
    fake(monkeypatch, ['deu'])
    with pytest.raises(T.TypefaceError, match='typeface.py fetch'):
        T.detect(['a.tif'], lambda t, langs: {'deu': [900, 300, 54000]})
    with pytest.raises(T.TypefaceError, match='typeface.py fetch'):
        T.use('deu_latf')


def test_missing_data_stop_the_run_before_anything_is_deleted(tmp_path, monkeypatch):
    fake(monkeypatch, ['deu'])
    keep = tmp_path / 'book' / 'document.json'
    keep.parent.mkdir()
    keep.write_text('{}', encoding='utf-8')
    with pytest.raises(SystemExit):
        B.process_book([tmp_path / 'a.tif', tmp_path / 'b.tif'], tmp_path, 'book', lang='deu_latf')
    assert keep.exists()


def test_the_program_folder_adds_a_language_to_the_installed_ones(tmp_path, monkeypatch):
    system, own = tmp_path / 'system', tmp_path / 'own'
    system.mkdir(); own.mkdir()
    (system / 'deu.traineddata').write_bytes(b'd')
    (own / 'deu_latf.traineddata').write_bytes(b'f')
    monkeypatch.setattr(T, 'DATA_DIR', own)
    monkeypatch.setattr(T, 'installed', lambda: (str(system), ['deu']))
    monkeypatch.setenv('TESSDATA_PREFIX', 'before')
    import os
    T.use('deu')
    assert os.environ['TESSDATA_PREFIX'] == 'before' and T.local_langs() == ['deu_latf']      # nothing changed
    T.use('deu+deu_latf')
    assert os.environ['TESSDATA_PREFIX'] == str(own) and T.local_langs() == ['deu_latf']
    assert (own / 'deu.traineddata').read_bytes() == b'd'


def test_fetch_refuses_an_unexpected_file(tmp_path, monkeypatch):
    monkeypatch.setattr(T, 'DATA_DIR', tmp_path / 'tessdata')
    src = tmp_path / 'model'
    src.write_bytes(b'model')
    with pytest.raises(T.TypefaceError):
        T.fetch(src.as_uri(), '0' * 64)
    assert T.local_langs() == []
    T.fetch(src.as_uri(), hashlib.sha256(b'model').hexdigest())
    assert T.local_langs() == ['deu_latf']


def test_fraktur_text_is_written_in_todays_letters():
    assert T.clean('Beiſpiel na< Oſten, Wetterſc<utz', 'deu_latf') == 'Beispiel nach Osten, Wetterschutz'
    assert T.clean('Entde>ung, Dru>, Stü>kc, Blo&>, na<h, Bau⸗', 'deu_latf') == 'Entdeckung, Druck, Stückc, Block, nach, Bau-'
    assert T.clean('5 > 3', 'deu_latf') == '5 > 3'                    # no letter beside it: no ligature
    assert T.clean('ſ <', 'deu') == 'ſ <'                             # other models: nothing is touched


def test_stage2_stores_the_cleaned_text(monkeypatch):
    import numpy as np
    import stage2
    d = {'text': ['Beiſpiel', 'na<'], 'conf': [90, 90], 'left': [10, 170], 'top': [10, 10], 'width': [150, 60], 'height': [20, 20],
         'block_num': [1, 1], 'par_num': [1, 1], 'line_num': [1, 1]}
    monkeypatch.setattr('pytesseract.image_to_data', lambda *a, **k: {k2: list(v) for k2, v in d.items()})
    page = np.full((100, 300, 3), 240, np.uint8)
    (ln,) = stage2.ocr_lines(page, [5, 5, 280, 40], 'deu_latf', 1)
    assert ln['text'] == 'Beispiel nach' and [w['text'] for w in ln['words']] == ['Beispiel', 'nach']
    (ln,) = stage2.ocr_lines(page, [5, 5, 280, 40], 'deu', 1)
    assert ln['text'] == 'Beiſpiel na<'


def test_a_finding_is_kept_for_resume_but_a_chosen_language_is_none(tmp_path, monkeypatch):
    fake(monkeypatch)
    found = {'typeface': 'fraktur', 'lang': 'deu_latf', 'found': True}
    calls = []
    monkeypatch.setattr(T, 'detect', lambda t: calls.append(1) or dict(found))
    T.store(T.decide('auto', ['a'], tmp_path), tmp_path)
    assert T.decide('auto', ['a'], tmp_path, keep=True)['lang'] == 'deu_latf' and len(calls) == 1
    assert T.decide('auto', ['a'], tmp_path)['lang'] == 'deu_latf' and len(calls) == 2           # from scratch: asked again
    T.store(T.decide('deu', ['a'], tmp_path), tmp_path)
    assert T.load(tmp_path)['typeface'] == 'antiqua' and len(calls) == 2
    assert T.decide('auto', ['a'], tmp_path, keep=True)['lang'] == 'deu_latf' and len(calls) == 3


def test_the_default_font_follows_the_typeface(tmp_path, monkeypatch):
    monkeypatch.delenv('BOOKTRANS_FONTS', raising=False)
    assert TS.font_set('auto', {'typeface': 'fraktur'}) == 'fraktur' and TS.font_set('antiqua', {'typeface': 'fraktur'}) == 'antiqua'
    assert TS.font_set('auto', {}) == TS.font_set(None) == 'antiqua'
    f = TS.Fonts(face='fraktur')
    assert all('GrenzeGotisch' in f.paths[k] for k in ('regular', 'bold', 'italic'))
    assert 'CrimsonText' in TS.Fonts().paths['regular']
    own = TS.Fonts(TS.ROOT / 'fonts' / 'CrimsonPro-Regular.ttf', face='fraktur')                 # a named font wins, unmixed
    assert all('CrimsonPro' in own.paths[k] for k in ('regular', 'bold', 'italic'))
    cfg = tmp_path / 'fonts.json'
    cfg.write_text(json.dumps({'regular': str(TS.ROOT / 'fonts' / 'CrimsonPro-Regular.ttf')}), encoding='utf-8')
    monkeypatch.setenv('BOOKTRANS_FONTS', str(cfg))
    assert 'CrimsonPro' in TS.Fonts(face='fraktur').paths['regular']                             # a file without a Fraktur set


def test_both_default_fonts_have_the_polish_and_german_letters():
    for face in ('antiqua', 'fraktur'):
        for style, spec in TS.default_fonts(face).items():
            f = TS.load_font(spec, 60)
            none = bytes(f.getmask('\U0010fffe'))                                 # the box drawn for a letter the font lacks
            assert not [c for c in 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ„”–—…§0123456789' if bytes(f.getmask(c)) == none], (face, style)


def test_the_font_library():
    names = [(kind, n) for kind, fonts in TS.LIBRARY.items() for n in fonts]
    assert len({n.lower() for _k, n in names}) == len(names)
    for _kind, n in names:
        f = TS.load_font(TS.library_font(n), 60)
        none = bytes(f.getmask('\U0010fffe'))
        assert not [c for c in 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ„”–—…§0123456789' if bytes(f.getmask(c)) == none], n
    assert TS.library_font(' old  standard') == TS.library_font('Old Standard') and TS.library_font('Times') is TS.library_font('') is None
    p = TS.Fonts('Old Standard').paths                                            # by name, with its own bold and italic
    assert [p[k].rsplit('/', 1)[-1] for k in ('regular', 'bold', 'italic')] == ['OldStandard-Regular.ttf', 'OldStandard-Bold.ttf', 'OldStandard-Italic.ttf']
    assert TS.Fonts('Libre Bodoni').paths['italic'].endswith('LibreBodoni-Italic[wght].ttf@400')
    for face in ('antiqua', 'fraktur'):
        for k, name in TS.DEFAULT_EXTRA.items():
            assert TS.Fonts(face=face).paths[k] == TS.library_font(name)
    assert TS.Fonts(f2='Besley Black').paths['f2'].endswith('Besley[wght].ttf@900')
    narrow = TS.Fonts(f2='Besley Condensed Bold')
    assert narrow.paths['f2'].endswith('BesleyCondensed-Bold.ttf') and not narrow.lacks('ąćęłńóśźżĄĆĘŁŃÓŚŹŻ„”–†', 'f2')


def test_raised_digits_in_a_font_b_without_them():
    f = TS.Fonts('Old Standard', f2='Rum Raisin')                                # Old Standard has them all
    assert not f.lacks(TS.SUP_DIGITS) and f.lacks('⁵', 'f2')
    assert TS.note_digits('<f2>Pogoda⁵</f2>', f) == '<f2>Pogoda<sup>5</sup></f2>'
    assert TS.note_digits('Pogoda⁵', f) == 'Pogoda⁵'
    assert TS.note_digits('<f4>Pogoda⁵</f4>', f) == '<f4>Pogoda<sup>5</sup></f4>'     # alt font 3 is Rum Raisin too


def _set(text, W=600, justify=True):
    f = TS.Fonts('Old Standard')
    return TS.typeset(TS.keep_spaces(text), f.get('regular', 40), W, 0, justify, fonts_for=lambda st: f.get(st, 40))[0]


@pytest.mark.parametrize('a, b', [('Ala ma kota', 'Ala ma    kota'), ('<b>Ala ma</b> kota', '<b>Ala ma </b>   kota')])
def test_every_typed_space_has_a_width(a, b):
    one, four = _set(a)[0], _set(b)[0]
    assert four['width'] - one['width'] == pytest.approx(3 * one['space'])
    assert not any(TS.KEPT in w[0] for w in TS.line_words(four))                 # never drawn


def test_spaces_at_the_start_of_a_line():
    first, second = _set('  Ala\n    ma kota')
    for ln, n in ((first, 2), (second, 4)):
        w = TS.line_words(ln)
        assert w[0] == ['', pytest.approx(n * ln['space']), {'join': True}] and w[1][0] in ('Ala', 'ma')


def test_typed_spaces_at_a_break_and_in_the_rest_of_a_paragraph():
    text = 'Bardzo długi     wiersz który musi     się złamać     w kilku     miejscach tekstu i dalej     jeszcze'
    lines = _set(text)
    assert len(lines) > 2 and all(ln['width'] <= 600.5 for ln in lines)
    assert all(ln['width'] == pytest.approx(600) for ln in lines[:-1])           # still justified
    assert TS.text_of(lines) == TS.keep_spaces(text)                             # none lost when it goes on on the next page


def test_project_settings(tmp_path):
    scans = tmp_path / 'scans'
    scans.mkdir()
    p = PR.Project.create(tmp_path / 'p', 'book', scans)
    cmd = p.command()
    assert p.params['lang'] == 'auto' and cmd[cmd.index('--lang') + 1] == 'auto' and p.render_settings['font_set'] == 'auto'
    assert p.ocr_lang() == 'deu' and p.typeface() is None                       # not run yet
    T.store({'typeface': 'fraktur', 'lang': 'deu_latf', 'found': True}, p.book_dir())
    assert p.ocr_lang() == 'deu_latf' and p.typeface() == 'fraktur'
    p.params['lang'] = 'deu+eng'
    assert p.ocr_lang() == 'deu+eng'
    for bad in ('auto+eng', ''):
        with pytest.raises(PR.ProjectError):
            PR.check_params(dict(PR.DEFAULT_PARAMS, lang=bad))
    with pytest.raises(PR.ProjectError):
        PR.check_render(dict(PR.DEFAULT_RENDER, font_set='gothic'))
    d = json.loads(p.file.read_text(encoding='utf-8'))                          # an old project keeps reading with deu
    del d['params']['lang'], d['render']['font_set']
    p.file.write_text(json.dumps(d), encoding='utf-8')
    q = PR.Project.load(p.root)
    assert q.params['lang'] == 'deu' and q.render_settings['font_set'] == 'auto'


def test_environment_check_names_the_fraktur_data(tmp_path, monkeypatch):
    monkeypatch.setattr(T, 'DATA_DIR', tmp_path)

    def run(cmd):
        return 0, 'tesseract 5' if '--version' in cmd else 'List of available languages in "/x/" (1):\ndeu\n'

    def rows(lang):
        return {c.name: c for c in E.check_tesseract(lang, lambda: ('/usr/bin/tesseract', True), run)}
    c = rows('auto')
    assert c['language deu'].status == E.OK and c['language deu_latf (Fraktur)'].status == E.INFO
    assert rows('deu_latf')['language deu_latf'].status == E.FAIL and 'typeface.py fetch' in rows('deu_latf')['language deu_latf'].hint
    (tmp_path / 'deu_latf.traineddata').write_bytes(b'x')
    assert rows('auto')['language deu_latf'].status == rows('deu_latf')['language deu_latf'].status == E.OK


# ------------------------------------------------------------------ two readings of a Fraktur page
def tsv(*words):
    """Tesseract's data for ``(text, left, width)`` on one line."""
    return {'text': [w[0] for w in words], 'left': [w[1] for w in words], 'width': [w[2] for w in words], 'top': [10] * len(words),
            'height': [20] * len(words), 'conf': [90] * len(words)}


def merged(words, numbers):
    return [t for t in T.with_numbers(tsv(*words), tsv(*numbers))['text'] if t]


def test_numbers_come_from_the_other_reading_and_words_stay():
    assert merged([('Schutz', 0, 60), ('1952.', 70, 50)], [('Schuß', 0, 60), ('1932,', 70, 50)]) == ['Schutz', '1932.']
    assert merged([('193234', 0, 80)], [('1932—34', 0, 80)]) == ['1932—34']                      # a lost dash
    assert merged([('1952', 0, 40), ('54', 45, 30)], [('1932—34', 0, 80)]) == ['1932—34']        # one box for two
    assert merged([('Haus', 0, 50)], [('H4us', 0, 50)]) == ['Haus']                              # a figure read into a word
    assert merged([('55', 0, 30)], [('35', 200, 30)]) == ['55']                                   # elsewhere on the line


def test_a_raised_note_number_is_no_exclamation_mark():
    assert merged([('hat!)', 0, 50)], [('hat)', 0, 50)]) == ['hat)']
    assert merged([('hat!)', 0, 50)], [('hat!)', 0, 50)]) == ['hat!)']                            # both see it: printed


def test_fraktur_is_read_twice_only_with_the_data_for_its_words(tmp_path, monkeypatch):
    seen = []

    def read(image, lang, **k):
        seen.append(lang)
        return tsv(('Schutz', 0, 60), ('1952', 70, 50)) if lang == T.WORDS else tsv(('Schuß', 0, 60), ('1932', 70, 50))
    monkeypatch.setattr('pytesseract.image_to_data', read)
    monkeypatch.setattr(T, 'DATA_DIR', tmp_path)
    monkeypatch.setenv('TESSDATA_PREFIX', str(tmp_path))
    assert T.image_data(None, 'deu_latf', '')['text'] == ['Schuß', '1932'] and seen == ['deu_latf']
    (tmp_path / (T.WORDS + '.traineddata')).write_bytes(b'x')
    assert T.image_data(None, 'deu_latf', '')['text'] == ['Schutz', '1932']
    seen.clear()
    T.image_data(None, 'deu', '')
    assert seen == ['deu']


def test_the_data_for_the_words_are_used_beside_an_installed_fraktur(tmp_path, monkeypatch):
    system, own = tmp_path / 'system', tmp_path / 'own'
    system.mkdir(); own.mkdir()
    for n in ('deu', 'deu_latf'):
        (system / (n + '.traineddata')).write_bytes(b'd')
    (own / (T.WORDS + '.traineddata')).write_bytes(b'w')
    monkeypatch.setattr(T, 'DATA_DIR', own)
    monkeypatch.setattr(T, 'installed', lambda: (str(system), ['deu', 'deu_latf']))
    monkeypatch.setenv('TESSDATA_PREFIX', '')
    T.use('deu_latf')
    assert T.words_lang('deu_latf') == T.WORDS and (own / 'deu_latf.traineddata').read_bytes() == b'd'


def test_scans_read_without_the_data_for_the_words_are_outdated(tmp_path, monkeypatch):
    import spreads
    monkeypatch.setattr(T, 'DATA_DIR', tmp_path)
    book = tmp_path / 'book'
    st = book / 'stages' / 'a'
    (st / 's3').mkdir(parents=True)
    (st / 's3' / 'page_structure_stage3.json').write_text('{}')
    T.store({'typeface': 'fraktur', 'lang': 'deu_latf'}, book)
    spreads.stamp_reading(st)
    assert spreads.outdated(book, ['a']) == []                         # the data are not there: nothing better to be had
    (tmp_path / (T.WORDS + '.traineddata')).write_bytes(b'x')
    assert spreads.outdated(book, ['a']) == ['a'] and spreads.outdated_why(book, ['a']) == {'a': 'data'}
    T.store({'typeface': 'antiqua', 'lang': 'deu'}, book)
    assert spreads.outdated(book, ['a']) == []
    T.store({'typeface': 'fraktur', 'lang': 'deu_latf'}, book)
    spreads.stamp_reading(st)
    assert spreads.outdated(book, ['a']) == []
