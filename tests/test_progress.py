"""How far a run is, read from its log."""
from progress import Progress, about, clock, is_problem


def feed(p, *lines):
    for t in lines:
        p.feed('[  12.3s] wrap    ' + t)
    return p


def test_the_pipeline_goes_on_from_scan_to_scan():
    now = [0.0]
    p = Progress('pipeline', now=lambda: now[0])
    assert p.share is None and p.left() is None
    seen = []
    for k in range(1, 11):
        for t in ('[%d/10] 0%03d: x' % (k, k), '=== stage 1 ===', '=== stage 2 ===', 'page 1 (L): OCR of 2 text regions', 'region 1/2 x',
                  'region 2/2 x', '=== stage 3 ==='):
            feed(p, t)
            seen.append(p.share)
        now[0] += 10
    assert seen == sorted(seen) and 0.7 < seen[-1] < 0.9
    assert p.what.startswith('0010: ') and p.counts['Scan'] == '10 of 10' and p.left() == (100 / 9) * 1
    feed(p, '=== stage 4 ===', '=== building document ===', 'wrote /x/document.json (20 pages, 300 units)', 'unit 150 of 300 (50%)')
    assert 0.92 < p.share < 1 and p.counts['Texts'] == 300 and 'text 150 of 300' in p.what
    feed(p, '12 corrections, 3 flags')
    assert p.share == 1 and p.counts['Uncertain'] == 3


def test_the_translation_counts_texts():
    now = [0.0]
    p = Progress('translate', now=lambda: now[0])
    feed(p, '4 of 10 units go to the model')
    for k in range(3):
        now[0] += 30
        feed(p, '[%d/10] u%04d p1: 100 -> 120 chars%s' % (k * 3 + 1, k, '  FLAGS: x' if k == 1 else ''))
    assert p.share == 0.75 and p.left() == 30 and p.counts == {'Texts': '3 of 4', 'Ready before': 6, 'Flagged': 1}
    assert feed(Progress('translate'), '0 of 10 units go to the model').share == 1
    q = feed(Progress('translate'), '[3/4] u0001: asking for names and terms (99 chars)', '7 candidates -> x.csv')
    assert q.share == 0.5 and q.counts['Candidates'] == 7


def test_the_pages_are_drawn():
    p = feed(Progress('render'), '[1/4] page 12L drawn', '[2/4] page 12R drawn')
    assert p.share == 0.5 and p.counts['Pages'] == '2 of 4'


def test_problems_and_times():
    assert is_problem('[ 1.0s] x WARNING: odd') == 'warn' and is_problem('ValueError: x') == 'fail' and is_problem('no errors') is None
    assert clock(75) == '1:15' and clock(3675) == '1:01:15' and about(20) == 'under a minute left' and about(250) == 'about 4 min left'
    p = Progress('apply')
    p.feed('ERROR it broke')
    assert p.warnings == 1
