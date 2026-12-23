"""claude_page.py: what is sent about a page, and what of the answer is taken over (no call leaves the machine)."""
import base64
import io
import json

import pytest
from PIL import Image

import claude_page as C
import pageindex
import translate
from test_pageindex import make_doc


@pytest.fixture()
def index(tmp_path):
    doc, _ = make_doc()
    for p in doc['pages']:
        p.update(image='p%d.png' % p['page'], width=100, height=150)
        Image.new('RGB', (100, 150), 'white').save(tmp_path / p['image'])
    doc['pages'][0]['image_full'] = 'full.png'
    Image.new('RGB', (4000, 6000), 'white').save(tmp_path / 'full.png')
    return pageindex.DocIndex(doc, {}, tmp_path)


def _texts(index):
    return {u: v['text'] for u, v in index.units.items()}


def test_a_paragraph_over_a_page_break_is_cut_there_without_the_divided_word(index):
    t = _texts(index)
    a, b = C.page_parts(index, 1, t), C.page_parts(index, 2, t)
    first, second = a[0], next(p for p in b if p['id'] == a[0]['id'])
    assert first['continues'] and second['continues']
    assert first['text'] == 'Die Binfassung ist im vesten ist stark entstellt. Der'
    assert second['text'].startswith('zeigt') and second['text'].endswith('Profile.')
    whole = t[first['id']]
    assert whole[first['end']:second['start']].strip() == 'Spitzbogen'            # in neither part
    alone = [p for p in a + b if p['id'] != first['id']]
    assert alone and all(not p['continues'] and p['text'] == t[p['id']] for p in alone)


def test_the_message_has_the_reduced_image_and_scaled_boxes(index):
    parts = C.page_parts(index, 1, _texts(index))
    parts[0]['boxes'] = [[10, 20, 30, 40]]
    jpeg, w, h, f = C.page_image(index, 1)
    assert (w, h) == (1600, 2400) and f == 16.0                                    # the full image, 2400 px high
    content = json.loads(C.message(jpeg, w, h, f, parts, 'deu'))['message']['content']
    assert Image.open(io.BytesIO(base64.b64decode(content[0]['source']['data']))).size == (1600, 2400)
    text = content[1]['text']
    assert '1600 x 2400' in text and 'deu' in text and '{' + 'units}' not in text
    sent, _ = json.JSONDecoder().raw_decode(text, text.index('\n[\n') + 1)
    assert sent[0]['boxes'] == [[160, 320, 480, 640]] and sent[0]['continues'] is True
    assert C.page_image(index, 2)[1:] == (100, 150, 1.0)                           # no full image: the page image


def _answer(units, missing=()):
    return {'structured_output': {'units': units, 'missing': list(missing)}}


def test_only_known_ids_and_real_text_are_taken(index):
    parts = C.page_parts(index, 1, _texts(index))
    uid = parts[0]['id']
    a = C.parse(_answer([{'id': uid, 'text': ' Die\n Einfassung '}, {'id': 'u9999', 'text': 'x'}, {'id': uid + 'x', 'text': ''}],
                        ['INHALT', ' ', 'SEITE  9']), parts)
    assert a == {'texts': {uid: 'Die Einfassung'}, 'words': {}, 'missing': ['INHALT', 'SEITE 9']}
    for bad in ({}, {'structured_output': None}, {'structured_output': {'units': 'x'}}):
        with pytest.raises(RuntimeError):
            C.parse(bad, parts)


def test_merge_changes_only_this_pages_part_and_not_what_was_edited_meanwhile(index):
    t = _texts(index)
    parts = C.page_parts(index, 1, t)
    uid = parts[0]['id']
    ans = {'texts': {uid: 'Die Einfassung ist im festen ist stark entstellt. Der'}, 'missing': []}
    changes, skipped = C.merge(parts, ans, t, t)
    assert skipped == [] and changes == {uid: t[uid].replace('Binfassung', 'Einfassung').replace('vesten', 'festen')}
    assert C.merge(parts, ans, t, dict(t, **{uid: 'edited'})) == ({}, [uid])
    assert C.merge(parts, {'texts': {uid: parts[0]['text']}, 'missing': []}, t, t) == ({}, [])


def test_flagged_words_of_this_page_are_asked_about_in_their_context(index):
    t = _texts(index)
    parts = C.page_parts(index, 1, t)
    uid, text = parts[0]['id'], t[parts[0]['id']]
    at = lambda w: (text.index(w), text.index(w) + len(w))
    words = C.flagged_words(parts, [('k1', uid) + at('Binfassung'), ('k2', uid) + at('Spitzbogen'), ('k3', uid) + at('Profile'),
                                    ('k4', uid) + at('vesten'), ('k5', 'u2', 0, 3), ('k6', uid, 5, 5)])
    assert [(w['n'], w['key'], w['word']) for w in words] == [(1, 'k1', 'Binfassung'), (2, 'k4', 'vesten')]     # not the next page's
    assert words[0]['context'].startswith('Die [[Binfassung]] ist im')
    jpeg, w, h, f = C.page_image(index, 1)
    sent = json.loads(C.message(jpeg, w, h, f, parts, 'deu', words))['message']['content'][1]['text']
    assert '[[vesten]]' in sent and '"key"' not in sent and '{words}' not in sent


def test_only_a_legible_identical_reading_confirms_a_word(index):
    parts = C.page_parts(index, 1, _texts(index))
    words = [{'n': i, 'key': 'k%d' % i, 'id': 'u1', 'word': x} for i, x in enumerate(['Pitschen', 'Hamann', 'vesten', 'Xyz', 'Foo', 'Bar'], 1)]
    raw = _answer([])
    raw['structured_output']['words'] = [
        {'n': 1, 'printed': 'Pitschen,', 'legible': True}, {'n': 2, 'printed': 'Hamann', 'legible': False},
        {'n': 3, 'printed': 'Vesten', 'legible': True}, {'n': 4, 'printed': '', 'legible': True},
        {'n': 5, 'printed': 'Foo', 'legible': 'yes'}, 'nonsense', {'n': 99, 'printed': 'x', 'legible': True}]
    confirmed, differs, unread = C.judge(words, C.parse(raw, parts))
    assert [w['word'] for w in confirmed] == ['Pitschen'] and [w['word'] for w in differs] == ['vesten']
    assert [w['word'] for w in unread] == ['Hamann', 'Xyz', 'Foo', 'Bar']


def test_ask_runs_claude_code_without_tools_and_reports_what_is_wrong(index, monkeypatch):
    parts = C.page_parts(index, 1, _texts(index))
    seen = {}

    class R:
        returncode, stderr = 0, ''
        stdout = json.dumps({'type': 'system'}) + '\n' + json.dumps(dict(_answer([{'id': parts[0]['id'], 'text': 'neu'}]),
                                                                         type='result', subtype='success', result=''))

    def run(cmd, input, **kw):
        seen.update(cmd=cmd, input=input)
        return R
    chat = lambda *a, **k: translate.chat_claude_code(*a, run=run, **k)
    a = C.ask(index, 1, parts, claude_bin='/x/claude', chat=chat)
    assert a['texts'] == {parts[0]['id']: 'neu'}
    c = seen['cmd']
    assert c[c.index('--tools') + 1] == '' and c[c.index('--model') + 1] == 'opus' and '--no-session-persistence' in c
    assert json.loads(seen['input'])['type'] == 'user'
    monkeypatch.setattr(translate, 'find_claude', lambda: None)
    with pytest.raises(RuntimeError, match='not found'):
        C.ask(index, 1, parts)
