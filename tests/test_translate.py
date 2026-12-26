import json

import pytest
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import translate as T

ROOT = Path(__file__).resolve().parent.parent


def _doc():
    blk = lambda uid, role, status='translate', up=0.0: {'kind': 'text', 'unit_id': uid, 'role': role,
                                                          'translation_status': status, 'typography': {'uppercase_ratio': up}}
    return {'pages': [{'blocks': [blk('u0001', 'caption', up=1.0), blk('u0002', 'paragraph'), blk('u0003', 'paragraph'),
                                  blk('u0004', 'caption', status='exclude')]}],
            'units': [{'unit_id': 'u0001', 'type': 'caption', 'text': '37 PITSCHEN PORTAL'},
                      {'unit_id': 'u0002', 'type': 'paragraph', 'text': 'Das Portal in Pitschen ist einfach. Es hat 3 Stufen.'},
                      {'unit_id': 'u0003', 'type': 'paragraph', 'text': 'Danach folgt Bösdorf mit dem Kämpfer.'},
                      {'unit_id': 'u0004', 'type': 'caption', 'text': 'Grundriss'}]}


def _args(tmp_path, **kw):
    g = tmp_path / 'g.csv'
    g.write_text('de,pl,kind,status\nPitschen,Byczyna,place,confirmed\nKämpfer,impost,term,proposed\n', encoding='utf-8')
    d = dict(prompt=ROOT / 'prompts' / 'translate_pl.txt', rules=ROOT / 'prompts' / 'translate_rules_pl.txt',
             glossary=[g], output=tmp_path / 't.json', endpoint='x', model='m', temperature=0.2, max_tokens=100,
             timeout=5, api_key=None, retries=2, only=None, dry_run=False)
    d.update(kw)
    return SimpleNamespace(**d)


def test_prompt_contains_glossary_context_and_kind(tmp_path):
    prompts = []
    answers = iter(['37 BYCZYNA, PORTAL', 'Portal w Byczynie jest prosty. Ma 3 stopnie.', 'Następnie Pakosławice z impostem.'])
    res = T.run(_doc(), _args(tmp_path), call=lambda p: (prompts.append(p), next(answers))[1])
    assert len(prompts) == 3 and 'u0004' not in res['units']                   # the excluded unit is skipped
    assert '- Pitschen = Byczyna (miejscowość)' in prompts[1] and 'Kämpfer' not in prompts[1]
    assert '- Kämpfer = impost (termin)' in prompts[2]
    assert 'Es hat 3 Stufen.' in prompts[2]                                      # the end of the previous paragraph as context
    assert 'set in capitals' in prompts[0] and 'caption' in prompts[0]
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie')


def test_retry_when_a_glossary_term_is_missing_then_flag(tmp_path):
    seen = []
    def call(p):
        seen.append(p)
        return 'Portal w Pitschen jest prosty. Ma 3 stopnie.'                    # never uses Byczyna
    res = T.run(_doc(), _args(tmp_path, only=['u0002'], retries=1), call=call)
    assert len(seen) == 2 and 'IMPORTANT: Use the glossary forms: Byczyna for Pitschen' in seen[1]
    assert any('glossary' in f for f in res['units']['u0002']['flags'])


def test_cache_avoids_a_second_request(tmp_path):
    n = []
    a = _args(tmp_path, only=['u0002'])
    T.run(_doc(), a, call=lambda p: (n.append(1), 'Portal w Byczynie jest prosty. Ma 3 stopnie.')[1])
    T.run(_doc(), a, call=lambda p: (n.append(1), 'inna odpowiedź')[1])
    assert len(n) == 1
    assert json.loads(a.output.read_text(encoding='utf-8'))['units']['u0002']['pl'].startswith('Portal w Byczynie')


def test_clean_answer():
    assert T.clean('<think>hmm</think>\nTłumaczenie: „Portal jest prosty.”') == 'Portal jest prosty.'
    assert T.clean('```\nTekst\n```') == 'Tekst'
    assert T.clean('<<<\nTekst\n>>>') == 'Tekst'


def test_dry_run_and_real_http_endpoint(tmp_path):
    a = _args(tmp_path, only=['u0002'], dry_run=True)
    T.run(_doc(), a)
    assert 'Text to translate' in (tmp_path / 't.prompts.txt').read_text(encoding='utf-8')

    got = {}
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            got['body'] = body
            out = json.dumps({'choices': [{'message': {'content': 'Portal w Byczynie jest prosty. Ma 3 stopnie.'}}]}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(out)
        def log_message(self, *a):
            pass
    srv = HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        b = _args(tmp_path, only=['u0002'], endpoint='http://127.0.0.1:%d/v1' % srv.server_port, output=tmp_path / 'h.json')
        res = T.run(_doc(), b)
    finally:
        srv.shutdown()
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie')
    assert got['body']['model'] == 'm' and got['body']['messages'][0]['role'] == 'user'


def test_empty_answers_are_not_cached(tmp_path):
    a = _args(tmp_path, only=['u0002'], retries=0)
    T.run(_doc(), a, call=lambda p: '')
    res = T.run(_doc(), a, call=lambda p: 'Portal w Byczynie jest prosty. Ma 3 stopnie.')
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie')


def test_digits_ignore_roman_numerals_and_superscripts():
    assert T.digits('der zweiten Hälfte des 13. Jahrhunderts') == T.digits('drugiej połowy XIII wieku')
    assert T.digits('1 Siehe Hamann II. 1923.') == T.digits('¹ Por. Hamann II, 1923.')
    assert T.digits('Abb. 37') != T.digits('il. 38')


def _serve(handler_cls):
    srv = HTTPServer(('127.0.0.1', 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_anthropic_provider_headers_usage_and_cost(tmp_path):
    got = {}
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            got['path'] = self.path
            got['key'] = self.headers['x-api-key']; got['ver'] = self.headers['anthropic-version']
            got['body'] = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            out = json.dumps({'content': [{'type': 'text', 'text': 'Portal w Byczynie jest prosty. Ma 3 stopnie.'}],
                              'usage': {'input_tokens': 500, 'output_tokens': 40}, 'stop_reason': 'end_turn'}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(out)
        def log_message(self, *a):
            pass
    srv = _serve(H)
    try:
        a = _args(tmp_path, only=['u0002'], endpoint='http://127.0.0.1:%d' % srv.server_port, provider='anthropic',
                  api_key='sk-test', price_in=3.0, price_out=15.0, model='claude-sonnet-5-5')
        res = T.run(_doc(), a)
    finally:
        srv.shutdown()
    assert got['path'] == '/v1/messages' and got['key'] == 'sk-test' and got['ver'] == '2023-06-01'
    assert got['body']['messages'][0]['role'] == 'user' and 'stream' not in got['body'] and got['body']['max_tokens'] == 100
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie')
    assert res['usage']['input'] == 500 and res['usage']['output'] == 40 and res['usage']['calls'] == 1
    assert abs(res['usage']['cost'] - (500 * 3 + 40 * 15) / 1e6) < 1e-9


def test_overload_is_retried_and_errors_carry_the_message(tmp_path, monkeypatch):
    monkeypatch.setattr(T.time, 'sleep', lambda s: None)
    state = {'n': 0}
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            state['n'] += 1
            if self.path.endswith('bad'):
                self.send_response(401); self.end_headers(); self.wfile.write(b'{"error":{"message":"invalid x-api-key"}}'); return
            if state['n'] < 3:
                self.send_response(529); self.end_headers(); self.wfile.write(b'overloaded'); return
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps({'content': [{'type': 'text', 'text': 'ok'}], 'usage': {}}).encode())
        def log_message(self, *a):
            pass
    srv = _serve(H)
    try:
        base = 'http://127.0.0.1:%d' % srv.server_port
        assert T.chat_anthropic(base, 'm', 'x', 0.2, 10, 5, 'k') == 'ok' and state['n'] == 3
        import pytest
        with pytest.raises(RuntimeError, match='401.*invalid x-api-key'):
            T.post_json(base + '/bad', {}, {}, 5)
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- claude-code provider
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
prompt = sys.stdin.read()
log = os.environ['FAKE_CLAUDE_LOG']
with open(log, 'a', encoding='utf-8') as f:
    f.write(json.dumps({'argv': sys.argv[1:], 'prompt': prompt, 'cwd': os.getcwd(),
                        'has_key': 'ANTHROPIC_API_KEY' in os.environ}) + '\n')
mode = os.environ.get('FAKE_CLAUDE_MODE', 'ok')
if mode == 'limit':
    print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': True,
                      'result': 'Claude usage limit reached. Your limit will reset at 3am.', 'api_error_status': 429}))
    sys.exit(1)
print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False,
                  'result': 'Portal w Byczynie jest prosty. Ma 3 stopnie.', 'total_cost_usd': 0.0123,
                  'usage': {'input_tokens': 900, 'output_tokens': 30, 'cache_read_input_tokens': 100}}))
'''


def _fake_claude(tmp_path, monkeypatch, mode='ok'):
    exe = tmp_path / 'claude'
    exe.write_text(FAKE_CLAUDE, encoding='utf-8')
    exe.chmod(0o755)
    monkeypatch.setenv('FAKE_CLAUDE_LOG', str(tmp_path / 'calls.jsonl'))
    monkeypatch.setenv('FAKE_CLAUDE_MODE', mode)
    return exe


def _calls(tmp_path):
    return [json.loads(l) for l in (tmp_path / 'calls.jsonl').read_text(encoding='utf-8').splitlines()]


def test_claude_code_provider_runs_the_cli_headless(tmp_path, monkeypatch):
    exe = _fake_claude(tmp_path, monkeypatch)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-should-not-be-passed')
    a = _args(tmp_path, only=['u0002'], provider='claude-code', endpoint=str(exe), model='opus')
    res = T.run(_doc(), a)
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie')
    (c,) = _calls(tmp_path)
    argv = c['argv']
    assert argv[:2] == ['-p', '--output-format'] and argv[argv.index('--output-format') + 1] == 'json'
    assert argv[argv.index('--model') + 1] == 'opus'
    assert argv[argv.index('--tools') + 1] == '' and '--no-session-persistence' in argv and '--bare' not in argv
    assert 'Pitschen = Byczyna' in c['prompt'] and 'Text to translate' in c['prompt']     # the whole prompt on stdin
    assert not c['has_key']                                                              # subscription, not the API
    assert Path(c['cwd']).name.startswith('booktrans-claude-') and not Path(c['cwd']).exists()   # empty, removed temp dir
    assert res['usage']['input'] == 900 and res['usage']['output'] == 30 and res['usage']['cache_read'] == 100
    assert abs(res['usage']['reported_cost'] - 0.0123) < 1e-9


def test_claude_code_keeps_the_api_key_only_when_asked(tmp_path, monkeypatch):
    exe = _fake_claude(tmp_path, monkeypatch)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-x')
    T.run(_doc(), _args(tmp_path, only=['u0002'], provider='claude-code', endpoint=str(exe), model='opus',
                        claude_use_api_key=True, claude_args=['--verbose']))
    (c,) = _calls(tmp_path)
    assert c['has_key'] and c['argv'][-1] == '--verbose'


def test_claude_code_usage_limit_stops_and_keeps_the_cache(tmp_path, monkeypatch):
    exe = _fake_claude(tmp_path, monkeypatch)
    a = _args(tmp_path, only=['u0002', 'u0003'], provider='claude-code', endpoint=str(exe), model='opus', retries=0)
    a.only = ['u0002']
    T.run(_doc(), a)                                                  # u0002 cached
    monkeypatch.setenv('FAKE_CLAUDE_MODE', 'limit')
    a.only = ['u0002', 'u0003']
    with pytest.raises(SystemExit) as e:
        T.run(_doc(), a)
    assert 'usage limit reached at u0003' in str(e.value) and 'run the same command again' in str(e.value)
    out = json.loads(a.output.read_text(encoding='utf-8'))
    assert out['units']['u0002']['pl'].startswith('Portal w Byczynie')   # the finished unit survives in the output


def _result(**kw):
    d = {'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'ok', 'usage': {}}
    d.update(kw)
    return SimpleNamespace(stdout=json.dumps(d), stderr='', returncode=1 if d['is_error'] else 0)


def test_claude_code_errors_are_classified(monkeypatch):
    waits = []
    # the real CLI (2.1.326) without a login: is_error with subtype "success" and a "network issue" wording
    auth = _result(is_error=True, result='Authentication error · This may be a temporary network issue, please try again',
                   api_error_status=None)
    with pytest.raises(RuntimeError, match='not logged in'):
        T.chat_claude_code('claude', 'opus', 'x', 5, run=lambda *a, **k: auth, sleep=waits.append)
    assert waits == []                                                # no retry for a missing login
    seq = iter([_result(is_error=True, result='API Error: 529 overloaded', api_error_status=529), _result(result='Tekst')])
    assert T.chat_claude_code('claude', 'opus', 'x', 5, run=lambda *a, **k: next(seq), sleep=waits.append) == 'Tekst'
    assert waits == [10]
    with pytest.raises(T.UsageLimit):
        T.chat_claude_code('claude', 'opus', 'x', 5, run=lambda *a, **k: _result(is_error=True, result='x', api_error_status=429))
    empty = SimpleNamespace(stdout='', stderr='Invalid API key · Please run /login', returncode=1)
    with pytest.raises(RuntimeError, match='not logged in'):
        T.chat_claude_code('claude', 'opus', 'x', 5, run=lambda *a, **k: empty)
    def slow(*a, **k):
        raise T.subprocess.TimeoutExpired('claude', 5)
    with pytest.raises(RuntimeError, match='within 5s'):
        T.chat_claude_code('claude', 'opus', 'x', 5, run=slow)


def test_find_claude(tmp_path, monkeypatch):
    exe = tmp_path / 'myclaude'; exe.write_text('#!/bin/sh\n'); exe.chmod(0o755)
    assert T.find_claude(str(exe)) == str(exe)
    monkeypatch.setenv('CLAUDE_BIN', str(exe))
    assert T.find_claude() == str(exe)


# ---------------------------------------------------------------- partial runs (--only / --pages)
def _echo(prompts):
    def call(p):                      # passes the checks: keeps digits and length, carries the glossary forms
        prompts.append(p)
        text = p.rsplit('<<<\n', 1)[-1].split('\n>>>')[0]
        return text.replace('Pitschen', 'Byczyna').replace('PITSCHEN', 'BYCZYNA').replace('Kämpfer', 'impost') + ' #%d' % len(prompts)
    return call


def test_partial_run_keeps_the_other_units_and_uses_the_book_context(tmp_path):
    full = []
    T.run(_doc(), _args(tmp_path), call=_echo(full))
    before = json.loads((tmp_path / 't.json').read_text(encoding='utf-8'))
    assert list(before['units']) == ['u0001', 'u0002', 'u0003']
    # re-translate only u0003 under a different model name: the other units stay in the output
    part = []
    res = T.run(_doc(), _args(tmp_path, only=['u0003'], model='m2'), call=_echo(part))
    assert len(part) == 1 and 'Es hat 3 Stufen.' in part[0]           # context from u0002 although u0002 is not selected
    assert list(res['units']) == ['u0001', 'u0002', 'u0003']          # document order, nothing dropped
    assert res['units']['u0001'] == before['units']['u0001'] and res['units']['u0002'] == before['units']['u0002']
    assert res['units']['u0003']['pl'] != before['units']['u0003']['pl']
    # same model: the partial run hits the cache of the full run (identical prompt, so identical key)
    again = []
    T.run(_doc(), _args(tmp_path, only=['u0003']), call=_echo(again))
    assert again == []


def _good(p):
    return ('37 BYCZYNA, PORTAL' if '37 PITSCHEN' in p.split('Text to translate')[-1] else
            'Portal w Byczynie jest prosty. Ma 3 stopnie.' if 'Portal' in p.split('Text to translate')[-1] else 'Następnie Pakosławice z impostem.')


def test_a_stopped_run_keeps_the_earlier_translation_of_the_rest(tmp_path, capsys):
    T.run(_doc(), _args(tmp_path), call=_good)
    first = json.loads((tmp_path / 't.json').read_text(encoding='utf-8'))['units']
    own = tmp_path / 'own.txt'
    own.write_text('Another prompt:', encoding='utf-8')

    def stops(n):
        left = [n]

        def call(p):
            if not left[0]:
                raise T.UsageLimit('stopped')
            left[0] -= 1
            return _good(p)
        return call
    read = lambda: json.loads((tmp_path / 't.json').read_text(encoding='utf-8'))['units']
    with pytest.raises(SystemExit):
        T.run(_doc(), _args(tmp_path, prompt=own), call=stops(1))
    u = read()
    assert list(u) == ['u0001', 'u0002', 'u0003'] and 'old' not in u['u0001'] and u['u0001']['own_prompt']
    assert u['u0003'] == dict(first['u0003'], old=True) and u['u0002']['old']
    # an output cut short by an older version: the answers come from the cache
    (tmp_path / 't.json').write_text(json.dumps({'units': {'u0001': u['u0001']}}), encoding='utf-8')
    capsys.readouterr()
    with pytest.raises(SystemExit):
        T.run(_doc(), _args(tmp_path, prompt=own), call=stops(0))
    log = ''.join(capsys.readouterr())
    assert '2 of 3 units go to the model, 1 are ready (' in log and 'changed: the translation prompt' in log
    assert read()['u0003']['pl'] == first['u0003']['pl'] and read()['u0003']['old']
    # German that changed has no earlier translation: none of another text is shown for it
    doc = _doc()
    doc['units'][2]['text'] = 'Ein ganz anderer Satz.'
    with pytest.raises(SystemExit):
        T.run(doc, _args(tmp_path, prompt=own), call=stops(0))
    assert 'u0003' not in read() and read()['u0002']['old']
    T.run(_doc(), _args(tmp_path, prompt=own), call=_good)                       # to the end: nothing old is left
    assert not any('old' in x for x in read().values()) and len({x['own_prompt'] for x in read().values()}) == 1
    assert not list(tmp_path.glob('*.tmp'))


def test_a_text_that_stands_twice_is_sent_once(tmp_path):
    doc, n = _doc(), []
    doc['units'][1]['type'] = doc['units'][0]['type']
    doc['pages'][0]['blocks'][1].update(role='caption', typography={'uppercase_ratio': 1.0})
    doc['units'][1]['text'] = doc['units'][0]['text']
    out = T.run(doc, _args(tmp_path, only=['u0001', 'u0002']), call=lambda p: (n.append(p), _good(p))[1])['units']
    assert len(n) == 1 and out['u0001']['pl'] == out['u0002']['pl'] == '37 BYCZYNA, PORTAL'


def test_outlook_counts_what_a_run_would_send(tmp_path):
    a = _args(tmp_path)
    (tmp_path / 'document.json').write_text(json.dumps(_doc()), encoding='utf-8')
    argv = [str(tmp_path / 'document.json'), '-o', str(a.output), '--model', 'm', '--glossary', str(a.glossary[0])]
    o = T.outlook(argv)
    assert (o['total'], o['send'], o['new'], o['ready']) == (3, 3, 3, 0) and not a.output.exists()
    T.run(_doc(), a, call=_good)
    assert T.outlook(argv)['send'] == 0
    own = tmp_path / 'own.txt'
    own.write_text('Another prompt:', encoding='utf-8')
    o = T.outlook(argv + ['--prompt', str(own)])
    assert (o['send'], o['prompt'], o['resumed']) == (3, 3, False)
    T.run(_doc(), _args(tmp_path, prompt=own, only=['u0001']), call=_good)
    o = T.outlook(argv + ['--prompt', str(own)])
    assert (o['send'], o['prompt'], o['ready'], o['resumed']) == (2, 2, 1, True)
    assert T.outlook(argv[:3] + ['--model', 'm2'] + argv[5:])['model'] == 3


def test_pages_select_units_by_their_blocks():
    doc = {'pages': [{'page': 1, 'blocks': [{'block_id': 'a'}, {'block_id': 'b'}]},
                     {'page': 2, 'blocks': [{'block_id': 'c'}]}, {'page': 3, 'blocks': [{'block_id': 'd'}]}],
           'units': [{'unit_id': 'u1', 'source_block_ids': ['a']}, {'unit_id': 'u2', 'source_block_ids': ['b', 'c']},
                     {'unit_id': 'u3', 'source_block_ids': ['d']}]}
    assert T.parse_pages('1, 3-4') == {1, 3, 4}
    assert T.units_on_pages(doc, {2}) == ['u2']                         # a paragraph across the page break counts
    assert T.units_on_pages(doc, T.parse_pages('1-2')) == ['u1', 'u2']
    for bad in ('x', '3-1', ''):
        with pytest.raises(ValueError):
            T.parse_pages(bad)


def test_force_asks_the_model_again_for_the_selected_units(tmp_path):
    first = []
    T.run(_doc(), _args(tmp_path), call=_echo(first))
    old = json.loads((tmp_path / 't.json').read_text(encoding='utf-8'))['units']
    again = []
    res = T.run(_doc(), _args(tmp_path, only=['u0002'], force=True), call=_echo(again))
    assert len(again) == 1 and 'Das Portal in Pitschen' in again[0]           # only the selected unit, despite the cache
    assert res['units']['u0002']['pl'] != old['u0002']['pl']
    assert res['units']['u0001'] == old['u0001'] and res['units']['u0003'] == old['u0003']
    later = []
    res2 = T.run(_doc(), _args(tmp_path), call=_echo(later))                 # the new answer replaced the cached one
    assert later == [] and res2['units']['u0002']['pl'] == res['units']['u0002']['pl']


def test_a_unit_emptied_by_a_human_is_not_sent(tmp_path):
    doc = _doc()
    doc['units'][2]['text'] = ''                       # joined into another caption / paragraph in the GUI
    sent = []
    res = T.run(doc, _args(tmp_path), call=lambda p: (sent.append(p), 'Portal w Byczynie jest prosty. Ma 3 stopnie.')[1])
    assert res['units']['u0003'] == {'source': '', 'pl': '', 'glossary': [], 'flags': []}
    assert len(sent) == 2


def test_punctuation_rules_flag_and_retry(tmp_path):
    bad = 'Niestety, również i to niewiele, co posiadamy z owych czasów, - chodzi tu o kościoły -, zostało'
    assert T.punctuation_problems(bad) == ['comma and dash together', 'spaced hyphen as a dash']
    assert T.punctuation_problems('kościół — portal') == ['long dash']
    assert T.punctuation_problems('wiek?, nie') == ['two punctuation marks together']
    for ok in ('z owych czasów – chodzi tu o kościoły – zostało', 'biało-czerwony, XII-wieczny', 'itd., oraz',
               'lata 1900–1910 (il. 37).', 'por. il. 5, s. 12.'):
        assert T.punctuation_problems(ok) == [], ok
    answers = iter(['Portal w Byczynie, - jak widać -, jest prosty. Ma 3 stopnie.',
                    'Portal w Byczynie – jak widać – jest prosty. Ma 3 stopnie.'])
    prompts = []
    res = T.run(_doc(), _args(tmp_path, only=['u0002']), call=lambda p: (prompts.append(p), next(answers))[1])
    assert res['units']['u0002']['pl'].startswith('Portal w Byczynie – jak') and not res['units']['u0002']['flags']
    assert 'never both' in prompts[1]                  # the retry names the rule
    assert 'półpauza' in prompts[0]                    # the rule is in the prompt


def test_titles_in_italics_are_allowed_other_markup_is_not(tmp_path):
    ok = 'Zob. Richard Hamann, <i>Deutsche und französische Kunst im Mittelalter</i>, t. II, 1923.'
    assert T.tag_problems(ok) == '' and T.punctuation_problems(ok) == []
    assert T.tag_problems('<i>Tytuł</i> i <i>drugi</i>') == ''
    assert T.tag_problems('<i>Tytuł, 1923.') == 'unbalanced <i>'
    assert T.tag_problems('<b>Tytuł</b>') == 'tag <b>'
    assert T.tag_problems('Zob. *Deutsche Kunst*, 1923.') == 'Markdown emphasis'
    assert T.tag_problems('2 * 3 = 6, a_b') == ''
    answers = iter(['Dalej impost, zob. *Deutsche Kunst*.', 'Dalej impost, zob. <i>Deutsche Kunst</i>.'])
    prompts = []
    res = T.run(_doc(), _args(tmp_path, only=['u0003']), call=lambda p: (prompts.append(p), next(answers))[1])
    assert res['units']['u0003']['pl'] == 'Dalej impost, zob. <i>Deutsche Kunst</i>.'
    assert 'Titles of cited works' in prompts[0] and '<i>...</i> only around titles' in prompts[1]


def test_a_cache_miss_says_what_changed(tmp_path, capsys):
    good = lambda p: ('37 BYCZYNA, PORTAL' if '37 PITSCHEN' in p else
                      'Portal w Byczynie jest prosty. Ma 3 stopnie.' if 'Portal' in p else 'Następnie Pakosławice z impostem.')
    T.run(_doc(), _args(tmp_path), call=good)
    cache = json.loads((tmp_path / 't.cache.json').read_text(encoding='utf-8'))
    assert cache['_meta']['rules'] and all('parts' in v for k, v in cache.items() if k != '_meta')
    rules = tmp_path / 'rules.txt'
    rules.write_text(T.read(ROOT / 'prompts' / 'translate_rules_pl.txt') + '\n- One more rule.', encoding='utf-8')
    doc = _doc()
    doc['units'][2]['text'] = 'Danach folgt Bösdorf mit dem Kämpfer und einem Sockel.'
    capsys.readouterr()
    T.run(doc, _args(tmp_path, rules=rules), call=good)
    out = capsys.readouterr()
    log = out.out + out.err
    assert 'NOTE: the translation rules changed since the last run' in log
    assert '2 x changed: the translation rules' in log and '1 x new text' in log


def test_units_made_with_an_own_prompt_are_marked_and_an_old_wording_is_reused(tmp_path):
    n = []

    def call(p):
        n.append(p)
        return 'Portal w Byczynie jest prosty. Ma 3 stopnie.'
    a = _args(tmp_path, only=['u0002'])
    assert 'own_prompt' not in T.run(_doc(), a, call=call)['units']['u0002']
    own = tmp_path / 'own.txt'
    own.write_text('Another prompt:', encoding='utf-8')
    b = _args(tmp_path, only=['u0002'], prompt=own)
    unit = T.run(_doc(), b, call=call)['units']['u0002']
    assert unit['own_prompt'] == T.own_mark('Another prompt:', T.read(a.rules)) and n[1].startswith('Another prompt:')
    assert 'own_prompt' not in T.run(_doc(), a, call=call)['units']['u0002'] and len(n) == 2     # back: from the cache


# ---------------------------------------------------------------- the texts of a page in one request
def _pdoc():
    blk = lambda uid: {'kind': 'text', 'unit_id': uid, 'role': 'paragraph', 'translation_status': 'translate',
                       'typography': {'uppercase_ratio': 0.0}}
    texts = ['Das Portal in Pitschen.', 'Der Turm ist hoch.', 'Die Kirche steht noch.', 'Eine andere Seite.', 'Das Ende.']
    return {'pages': [{'blocks': [blk('u1'), blk('u2'), blk('u3')]}, {'blocks': [blk('u3'), blk('u4'), blk('u5')]}],
            'units': [{'unit_id': 'u%d' % n, 'type': 'paragraph', 'text': t} for n, t in enumerate(texts, 1)]}


PL = {'Das Portal in Pitschen.': 'Portal w Byczynie.', 'Der Turm ist hoch.': 'Wieża jest wysoka.',
      'Die Kirche steht noch.': 'Kościół jeszcze stoi.', 'Eine andere Seite.': 'Inna strona.', 'Das Ende.': 'Koniec.'}


def _answers(log, spoil=None):
    """A model that answers packages and single texts from ``PL``; ``spoil(rows)`` damages the answer to a package."""
    def call(p):
        if 'Texts to translate' not in p:
            de = p.rsplit('<<<\n', 1)[-1].split('\n>>>')[0]
            log.append([de])
            return PL[de]
        rows = json.loads(p[p.rindex('\n\n') + 2:])
        log.append([r['de'] for r in rows])
        out = [{'n': r['n'], 'pl': PL[r['de']]} for r in rows]
        return '```json\n%s\n```' % json.dumps(spoil(out) if spoil else out, ensure_ascii=False)
    return call


def _pl(res):
    return [u['pl'] for u in res['units'].values()]


def test_the_texts_of_a_page_go_together_with_claude_only(tmp_path):
    log = []
    res = T.run(_pdoc(), _args(tmp_path, provider='claude-code'), call=_answers(log))
    t = list(PL)
    assert log == [t[:3], t[3:]] and _pl(res) == list(PL.values())              # a text over two pages: with the page it begins on
    assert not any(u['flags'] for u in res['units'].values())
    for kw in ({'provider': 'openai'}, {'provider': 'claude-code', 'per_request': 'text'}):
        log = []
        T.run(_pdoc(), _args(tmp_path, output=tmp_path / (kw['provider'] + '.json'), **kw), call=_answers(log))
        assert log == [[x] for x in t]
    log = []                                                                    # the same cache either way
    T.run(_pdoc(), _args(tmp_path, provider='openai'), call=_answers(log))
    assert log == []


@pytest.mark.parametrize('spoil', [lambda r: r[:-1], lambda r: r + [{'n': 9, 'pl': 'x'}], lambda r: [dict(x, n=1) for x in r],
                                   lambda r: [x['pl'] for x in r], lambda r: 'nothing'])
def test_a_package_answered_wrongly_is_sent_one_by_one(tmp_path, spoil):
    log = []
    res = T.run(_pdoc(), _args(tmp_path, provider='claude-code', only=['u1', 'u2']), call=_answers(log, spoil))
    assert [len(x) for x in log] == [2, 1, 1] and _pl(res) == list(PL.values())[:2]


def test_only_a_text_with_a_problem_is_asked_again_and_a_stop_keeps_the_rest(tmp_path):
    log = []
    bad = lambda rows: [dict(x, pl='Portal w Pitschen.') if x['n'] == 1 else x for x in rows]
    res = T.run(_pdoc(), _args(tmp_path, provider='claude-code', only=['u1', 'u2', 'u3']), call=_answers(log, bad))
    assert [len(x) for x in log] == [3, 1] and _pl(res)[0] == 'Portal w Byczynie.'
    a = _args(tmp_path, provider='claude-code', only=['u1', 'u2', 'u3'], output=tmp_path / 'stop.json')
    good = _answers([], bad)

    def stops(p):
        if 'Texts to translate' not in p:
            raise T.UsageLimit('stopped')
        return good(p)
    with pytest.raises(SystemExit):
        T.run(_pdoc(), a, call=stops)
    log = []
    T.run(_pdoc(), a, call=_answers(log))
    assert log == [['Das Portal in Pitschen.']]


def test_one_changed_text_goes_alone_and_sees_its_page(tmp_path, monkeypatch):
    a = _args(tmp_path, provider='claude-code')
    T.run(_pdoc(), a, call=_answers([]))
    doc = _pdoc()
    doc['units'][1]['text'] = 'Seht: der Turm. Der Turm ist hoch.'
    monkeypatch.setitem(PL, 'Seht: der Turm. Der Turm ist hoch.', 'Oto wieża. Wieża jest wysoka.')
    for only in (None, ['u2']):                                                  # a whole run, and one block in the render window
        prompts, log = [], []
        ans = _answers(log)
        b = _args(tmp_path, provider='claude-code', only=only, force=bool(only))
        res = T.run(doc, b, call=lambda p: (prompts.append(p), ans(p))[1])
        assert ['Seht: der Turm. Der Turm ist hoch.'] in log and _pl(res)[1] == 'Oto wieża. Wieża jest wysoka.'
        p = next(p for p in prompts if 'Seht: der Turm' in p.split('Texts to translate')[-1])
        assert '"pl": "Portal w Byczynie."' in p and 'Kościół jeszcze stoi.' in p and 'Inna strona' not in p


def test_packages_are_limited_and_hold_a_text_once():
    it = lambda uid, text: {'uid': uid, 'text': text, 'key': text}
    items = [it('a', 'x' * 50), it('b', 'y' * 40), it('c', 'z' * 40), it('d', 'x' * 50), it('e', 'w' * 200), it('f', 'v')]
    got = [[x['uid'] for x in g] for g in T.packages(items, dict.fromkeys('abcdef', 0), 100)]
    assert got == [['a', 'b'], ['c'], ['e'], ['f']]


def test_dry_run_writes_one_prompt_for_a_page(tmp_path):
    T.run(_pdoc(), _args(tmp_path, provider='claude-code', dry_run=True))
    t = (tmp_path / 't.prompts.txt').read_text(encoding='utf-8')
    assert t.count('=====\n') == 2 and '===== u1 u2 u3 =====' in t


def test_a_meaning_given_to_a_word_keeps_the_finished_translation(tmp_path):
    g = tmp_path / 'm.csv'
    doc = _pdoc()
    doc['units'] = doc['units'][:2]
    doc['units'][0]['text'], doc['units'][1]['text'] = 'Christus in weißem Gewände.', 'Von zugewanderten Meistern.'
    n = []
    call = lambda p: (n.append(p), 'Chrystus w białej szacie.' if 'Christus' in p.split('<<<')[-1] else 'Od przybyłych mistrzów.')[1]
    g.write_text('de,pl,kind,status,meaning\nGewände,węgar,term,proposed,\n', encoding='utf-8')
    a = _args(tmp_path, retries=1)
    a.glossary = [g]
    res = T.run(doc, a, call=call)
    assert len(n) == 4 and all(u['flags'] for u in res['units'].values())        # asked twice each, in vain
    g.write_text('de,pl,kind,status,meaning\nGewände,węgar,term,proposed,the side of a door\n', encoding='utf-8')
    res = T.run(doc, a, call=call)
    assert len(n) == 4 and not any(u['flags'] for u in res['units'].values())    # nothing sent, the warnings are gone
    a.force = True
    T.run(doc, a, call=call)
    assert len(n) == 6 and 'only where the German word means: the side of a door' in n[4] and 'węgar' not in n[5]
