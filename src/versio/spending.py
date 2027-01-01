"""What a project spent on Claude: a line per request in ``<project>/spending.jsonl``, written as the requests are made.

The amount is the one Claude Code reports: the API price of the tokens.  On a subscription it is not billed but counted against the limits
of the plan.  ``translations.json`` only has the sum of the last run, so for the time before the file (0.173) the amount is estimated: the
length of the texts in the cache of the translation, times what the output costs on average in the projects where that is known (with all
that belongs to a request; a request can hold one text or a page of them, so their number says little).
"""
import json
import time
from pathlib import Path

FILE = 'spending.jsonl'
LETTERS = 1.2                    # of Polish per token of output, thinking included: measured on the last runs of five books
ledger = None                    # the file the requests of this process are noted in (``use``)


def use(project_root):
    """Note the requests of this process in the project (None: nowhere)."""
    global ledger
    ledger = Path(project_root) / FILE if project_root else None


def note(what, model='', inp=0, out=0, cached=0, written=0, usd=None):
    """One request.  Never an error: the work it was made for matters more."""
    if ledger is None:
        return
    try:
        if not ledger.parent.is_dir():
            return
        line = {'when': time.strftime('%Y-%m-%dT%H:%M:%S'), 'what': what, 'model': model, 'input': (inp or 0) + (cached or 0) + (written or 0), 'output': out or 0}
        if isinstance(usd, (int, float)):
            line['usd'] = round(usd, 5)
        first = '' if ledger.exists() else json.dumps({'before': cached_letters(ledger.parent)}) + '\n'
        with open(ledger, 'a', encoding='utf-8') as f:
            f.write(first + json.dumps(line, ensure_ascii=False) + '\n')
    except OSError:
        pass


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def cached_letters(root):
    c = _json(Path(root) / 'translation' / 'translations.cache.json')
    return sum(len(str(v.get('pl') or '')) for k, v in c.items() if k != '_meta' and isinstance(v, dict)) if isinstance(c, dict) else 0


def read(root):
    """{'usd', 'output': tokens of the requests with an amount, 'free': requests without one, 'before': letters translated before it was noted}."""
    f, out = Path(root) / FILE, {'usd': 0.0, 'output': 0, 'free': 0, 'before': 0}
    if not f.exists():
        return dict(out, before=cached_letters(root))
    try:
        lines = f.read_text(encoding='utf-8').splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            d = json.loads(line)
            if 'before' in d:
                out['before'] = int(d['before'])
            elif 'usd' in d:
                out['usd'] += float(d['usd'])
                out['output'] += int(d.get('output') or 0)
            else:
                out['free'] += 1
        except (ValueError, TypeError):                 # a line that was not written to its end
            continue
    return out


def rate(roots):
    """What a token of a translation costs on average, from what the projects know for certain; None when none does."""
    usd = tokens = 0
    for r in roots:
        f = Path(r) / FILE
        if f.exists():
            d = read(r)
            usd, tokens = usd + d['usd'], tokens + d['output']
        else:
            u = (_json(Path(r) / 'translation' / 'translations.json') or {}).get('usage') or {}
            if u.get('reported_cost') and u.get('output'):
                usd, tokens = usd + u['reported_cost'], tokens + u['output']
    return usd / tokens if tokens else None


def text(spent, per_token, provider='claude-code'):
    """The amount for the user: '$6.35', 'about $38', 'none (local model)'."""
    before = spent['before'] / LETTERS * per_token if per_token and provider == 'claude-code' else 0
    total = spent['usd'] + before
    if not total:
        if provider == 'openai':
            return 'none (local model)'
        return 'not known' if spent['before'] or spent['free'] else 'none yet'
    if before >= 0.05 * total:
        return 'about $%s, partly estimated' % ('%.0f' % total if total >= 10 else '%.1f' % total)
    return '$%.2f' % total
