from stage4 import join_pair, dehyphenate, continues, ends_sentence, link_pages, build_units


def test_join_rules():
    assert join_pair('Spitz-', 'bogen gewölbt') == ('Spitzbogen gewölbt', 'removed_hyphen')
    assert join_pair('Gra-', 'Nit') == ('Gra-Nit', 'kept_hyphen_uppercase')
    assert join_pair('Werk-', 'und Form-') == ('Werk- und Form-', 'suspended_compound')


def test_dehyphenate_inside_paragraph():
    text, joins = dehyphenate(['Haupteingängen der Kir-', 'chen, den Portalen.'])
    assert text == 'Haupteingängen der Kirchen, den Portalen.' and len(joins) == 1


def test_continues_rules():
    assert continues({'text': 'Werk- und Form-'}, {'text': 'steinen'})
    assert continues({'text': 'Niederschlesien'}, {'text': 'und die'})
    assert not continues({'text': 'Ende des Satzes.'}, {'text': 'und weiter'})
    assert not continues({'text': 'ohne Punkt'}, {'text': 'Neuer Absatz'})


def _page(n, *texts):
    regs = [{'type': 'paragraph', 'translation_status': 'translate', 'object_id': 'p%d-r%d' % (n, i),
             'bbox': [0, 100 * i, 10, 100 * i + 50], 'text': t, 'lines': [{'text': t}]}
            for i, t in enumerate(texts)]
    return {'page': n, 'input_index': 1, 'regions': regs}


def test_link_and_units_across_pages():
    pages = link_pages([_page(1, 'Erster Absatz.', 'Der Spitz-'), _page(2, 'bogen ist hoch.', 'Neu.')])
    assert pages[1]['regions'][0]['continues_from'] == 'p1-r1'
    units = build_units(pages)
    assert [u['text'] for u in units] == ['Erster Absatz.', 'Der Spitzbogen ist hoch.', 'Neu.']
    assert units[1]['dehyphenated'] and units[1]['joins'][-1]['across_page']


# ---------------------------------------------------------------- OCR region errors (first real book, page 62)
def _reg(oid, lines, x1=200, x2=800, typ='paragraph', gh=14):
    """A region from (text, x1, x2) lines; tops 23 px apart."""
    ls = []
    for i, ln in enumerate(lines):
        t, a, b = ln if isinstance(ln, tuple) else (ln, x1, x2)
        ls.append({'text': t, 'bbox': [a, 100 + 23 * i, b, 114 + 23 * i], 'glyph_height': gh})
    return {'type': typ, 'translation_status': 'translate', 'object_id': oid, 'text': '\n'.join(l['text'] for l in ls),
            'bbox': [min(l['bbox'][0] for l in ls), 100, max(l['bbox'][2] for l in ls), 114 + 23 * (len(ls) - 1)],
            'lines': ls}


def test_noise_regions_are_excluded_and_marks_left_out_of_the_text():
    page = {'page': 1, 'input_index': 1, 'regions': [
        _reg('a', ['Bei der im Jahre 1900']),
        _reg('n', [('|', 896, 899)]),                                     # a page-edge strip
        _reg('num', [('62', 228, 247)]),                                  # a page number
        _reg('b', [(')', 790, 797), 'erfolgten Restauration der Kirche sind die Stücke erneuert worden.'])]}
    for r in page['regions'][2:]:
        for ln in r['lines']:
            ln['bbox'][1] += 100; ln['bbox'][3] += 100
        r['bbox'][1] += 100; r['bbox'][3] += 100
    link_pages([page])
    st = {r['object_id']: r['translation_status'] for r in page['regions']}
    assert st['n'] == 'exclude' and st['num'] == 'exclude' and st['a'] == st['b'] == 'translate'
    units = build_units([page])
    assert [u['text'] for u in units] == ['Bei der im Jahre 1900 erfolgten Restauration der Kirche sind die Stücke erneuert worden.']


def test_a_paragraph_split_on_a_page_is_joined_by_its_full_last_line():
    a = _reg('a', ['wechseln drei durch Schaftringe gegürtete Säulen mit tiefen'])  # full last line, no sentence end
    b = _reg('b', [('Hohlkehlen ab, die Gewändepfosten fehlen.', 200, 600)])
    b['bbox'][1] += 30
    c = _reg('c', [('Ende des Absatzes ohne Punkt', 200, 500)])              # short last line: a real paragraph end
    c['bbox'][1] += 60
    d = _reg('d', ['Neuer Absatz beginnt hier.'])
    d['bbox'][1] += 90
    page = {'page': 1, 'input_index': 1, 'regions': [a, b, c, d]}
    link_pages([page])
    assert a.get('continues_to') == 'b' and not c.get('continues_to')
    units = build_units([page])
    assert units[0]['text'].startswith('wechseln') and units[0]['text'].endswith('fehlen.') and len(units) == 3


def _spread(a, b, scans=(None, None)):
    pages = [{'page': k + 1, 'input_index': k + 1, 'scan': sc, 'regions': r} for k, (r, sc) in enumerate(zip((a, b), scans))]
    link_pages(pages)
    return a[0].get('continues_to')


def test_across_pages_a_full_last_line_goes_on_before_a_capital():
    a = lambda **k: [_reg('a', ['Gefeiert wurde das Fest der beiden', 'Lieblingsheiligen auf den'], **k)]
    b = lambda t='Flügeln in Lazisk, Kreis Rybnik, und in Ober-', **k: [_reg('b', [t, 'schlesien an vielen Orten.'], **k)]
    assert _spread(a(), b()) == 'b'
    assert _spread([_reg('a', ['Gefeiert wurde das Fest der beiden', ('Lieblingsheiligen auf den', 200, 500)])], b()) is None
    assert _spread(a(), b(gh=11)) is None                                   # another type size
    assert _spread(a(), b('BEUTHEN. Wiederholte Beratungen über den')) is None  # an entry of a list
    head = _reg('h', [('VORWORT', 400, 600)], typ='heading')
    body = b()
    for ln in body[0]['lines']:
        ln['bbox'][1] += 60; ln['bbox'][3] += 60
    body[0]['bbox'][1] += 60; body[0]['bbox'][3] += 60
    assert _spread(a(), [head] + body) is None                              # a new chapter
    assert _spread([_reg('a', ['Damit ist die Reihe der Bilder', 'nun ganz zu Ende geführt.*'])], b()) is None


def test_a_note_right_under_the_last_line_stops_the_link():
    a = _reg('a', ['Textband zum großen Bilderwerk,'])
    note = _reg('n', [('Spalte 355.', 200, 270)], typ='footnote_or_footer', gh=12)
    for r in (note, note['lines'][0]):
        r['bbox'] = [200, 119, 270, 131]
    assert _spread([a, note], [_reg('b', ['Eine Reihe von Rittergrabsteinen zeigt'])]) is None


def test_missing_scans_keep_the_strict_rule():
    a = lambda: [_reg('a', ['Rundstäbe und Kehlen', 'wechseln an den inneren Gewändesäulen'])]
    b = lambda t: [_reg('b', [t])]
    cap, low = 'Eine eigenartige Portalanlage besitzt die Kirche.', 'mit reichem Schmuck, der die Kirche auszeichnet.'
    assert _spread(a(), b(cap), ('0011', '0012')) == 'b'
    assert _spread(a(), b(cap), ('0011', '0015')) is None                   # pages are missing between them
    assert _spread(a(), b(low), ('0011', '0015')) == 'b'


def test_a_note_mark_after_the_full_stop_ends_the_sentence():
    for t in ('und Urkunden.*', 'Land führte.‘', 'Abb. 26.”', 'Meister.⁶', 'nirgends an!12', 'zu Ende.'):
        assert ends_sentence(t), t
    for t in ('Heiligen auf den', 'Kreis Beuthen,', 'im Jahre 1526', "die Meister'"[:-1]):
        assert not ends_sentence(t), t


def test_a_paragraph_goes_on_beside_a_picture():
    a = _reg('a', ['zentrierten Innenraum dem Eindruck eines', 'im Presbyterium, welche die'])
    b = _reg('b', ['Verbindung mit der neuen', 'Kirche herstellt.'], x1=520)
    b['bbox'][1] += 60
    link_pages([{'page': 1, 'input_index': 1, 'regions': [a, b]}])
    assert a.get('continues_to') == 'b'


def test_a_long_caption_on_a_page_of_pictures_is_a_caption():
    text = _reg('t', ['Der Text des Buches ist größer', 'gesetzt als die Bildunterschriften.'])
    cap = _reg('c', ['114 ALT-WETTE, SCHEMA DER DARSTELLUNG: Es ist', 'von links nach rechts zu lesen.'], gh=9)
    small = _reg('s', ['114 Bilder zeigt das Buch in dieser Größe.'], gh=9)
    pages = [{'page': 1, 'input_index': 1, 'regions': [text, dict(text, object_id='t2'), dict(text, object_id='t3')]},
             {'page': 2, 'input_index': 1, 'regions': [{'type': 'illustration', 'bbox': [200, 0, 800, 90]}, cap, small]}]
    link_pages(pages)
    assert cap['type'] == 'caption' and small['type'] == 'paragraph'


def test_a_body_size_caption_is_a_body_paragraph_for_linking():
    p1 = {'page': 1, 'input_index': 1, 'regions': [_reg('a', ['Das Raudener Portal hat dagegen mit seinen'])]}
    big = _reg('cap', ['gedrungenen Verhältnissen trotz seiner', 'spitzbogigen Überwölbung durchaus', 'romanischen Charakter. An die Frühgotik',
                       'gemahnt lediglich die Basis.'], typ='caption')
    small = _reg('fig', [('46 KIRCHE IN KALKAU', 200, 400)], typ='caption', gh=8)
    p2 = {'page': 2, 'input_index': 1, 'regions': [small, big]}
    link_pages([p1, p2])
    assert p1['regions'][0].get('continues_to') == 'cap'


# ---------------------------------------------------------------- regions without a readable word (Winterführer)
class _Lex:
    """A tiny stand-in for ocrfix.Lexicon."""
    WORDS = {'lage', 'idee', 'nase', 'allgemeines', 'der', 'winter', 'schnee'}

    def known(self, w):
        return w.lower() in self.WORDS


def _wreg(oid, words, y=100):
    """A region from (text, conf) words on one line."""
    text = ' '.join(t for t, _ in words)
    ln = {'text': text, 'bbox': [200, y, 800, y + 14], 'glyph_height': 14,
          'words': [{'text': t, 'conf': c, 'bbox': [0, 0, 1, 1]} for t, c in words]}
    return {'type': 'paragraph', 'translation_status': 'translate', 'object_id': oid, 'text': text,
            'bbox': [200, y, 800, y + 14], 'lines': [ln]}


def test_regions_without_a_readable_word_are_excluded():
    from stage4 import mark_noise
    page = {'page': 1, 'regions': [
        _wreg('noise', [('Se', 30), ('Sa', 20), ('EEE', 40), ('LAGE', 34), ('Nase', 32)]),   # chance words, low conf
        _wreg('text', [('Der', 91), ('Winter', 88)], 200),
        _wreg('head', [('A.', 40), ('Allgemeines', 8)], 300),        # a heading Tesseract scored low: long known word
        _wreg('name', [('5.', 90), ('Krummhübel', 76)], 400),         # a name no dictionary holds, read clearly
        _wreg('toc', [('Fuchsbergbaude', 64), ('.', 70)], 450),       # a name in a dot-leader table of contents
        _reg('old', ['Bei der im Jahre 1900'])]}                      # no word confidences: not judged
    page['regions'][-1]['bbox'][1] = 500
    mark_noise(page, lex=_Lex())
    st = {r['object_id']: (r['translation_status'], r.get('exclude_reason')) for r in page['regions']}
    assert st['noise'] == ('exclude', 'unreadable')
    assert st['text'][0] == st['head'][0] == st['name'][0] == st['toc'][0] == st['old'][0] == 'translate'
    assert not page.get('no_readable_text')


def test_a_page_of_speckle_is_blank():
    from stage4 import mark_noise
    page = {'page': 3, 'regions': [_wreg('a', [('FE', 22), ('HP', 30), ('LE', 25), ('era', 40)]),
                                   _wreg('b', [('DENN', 27), ('Eee', 20)], 200),
                                   {'type': 'illustration', 'object_id': 'fig', 'bbox': [0, 0, 50, 50]}]}
    mark_noise(page, lex=_Lex())
    assert all(r['translation_status'] == 'exclude' for r in page['regions'][:2])
    assert 'translation_status' not in page['regions'][2]                # illustrations are not touched
    assert page['no_readable_text']


def test_without_dictionaries_only_clear_long_words_count():
    import readable as RD
    assert RD.unreadable(_wreg('x', [('LAGE', 90), ('ab', 95)]), None)         # short: needs the dictionary
    assert not RD.unreadable(_wreg('y', [('Krummhübel', 80)]), None)
    assert RD.unreadable(_wreg('z', [('STREBEN', 21), ('KRAGEN', 50)]), None)  # capitals from speckle


# ---------------------------------------------------------------- the lines of an imprint (0.137)
def _at(r, y):
    """The region with its first line at ``y``."""
    d = y - r['bbox'][1]
    for box in [r['bbox']] + [ln['bbox'] for ln in r['lines']]:
        box[1] += d; box[3] += d
    return r


def _links(*pages):
    link_pages([{'page': n, 'input_index': 1, 'regions': list(rs)} for n, rs in enumerate(pages, 1)])
    return {r['object_id']: r['continues_to'] for rs in pages for r in rs if r.get('continues_to')}


def test_a_line_alone_on_a_title_page_does_not_go_on_overleaf():
    title = lambda: _reg('t', [('Kunstdenkmäler', 250, 790)], gh=39)       # its edge says nothing about the small line
    line = lambda: _at(_reg('v', [('Verlag bei Dr. Fritz Bokämper in Görlitz', 280, 765)], gh=19), 900)
    assert _links([title(), line()], [_reg('d', ['Druckerei Dr. Fritz Bokämper, Görlitz'], gh=20)]) == {}
    # the last line of a column of text, with lines that show its edge
    text = _reg('x', ['Die Reihe der schönen Madonnen', 'mit ihrer Strenge und'])
    assert _links([text], [_reg('y', ['Abstraktion der Formen steht am Anfang.'])]) == {'x': 'y'}
    above, last = _reg('o', ['Ein Absatz, der hier zu Ende ist.']), _at(_reg('x', ['Die Reihe der Madonnen mit ihrer Strenge und']), 300)
    assert _links([above, last], [_reg('y', ['Abstraktion der Formen steht am Anfang.'])]) == {'x': 'y'}


def test_a_label_begins_an_entry_of_its_own():
    a = lambda: _reg('a', ['Umschlag und Einband von Kurt Siebert,', 'Druck in Leipzig bei G. Kreysing'])
    b = lambda text: _reg('b', [text])
    assert _links([a()], [b('Druck: Verlag Dr. Fritz Bokämper, Görlitz')]) == {}
    assert _links([a(), _at(b('Buchgestaltung: Georg Kowalczyk, Berlin'), 300)]) == {}
    assert _links([a(), _at(b('Buchgestaltung von Georg Kowalczyk, Berlin'), 300)]) == {'a': 'b'}
    assert _links([a()], [b('und zwar: Verlag Dr. Fritz Bokämper')]) == {'a': 'b'}


def test_a_broken_word_does_not_go_on_with_a_number():
    assert not continues({'text': 'einige Kirchengeräte und die Kassetten-'}, {'text': '1346 ist diese Kirche'})
    assert continues({'text': 'in den Jahren 1345-'}, {'text': '1346 gebaut'})
