"""Settings of single scans: validation, what a run redoes, and the pipeline with a picture page and a tilt set by hand."""
import json
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

import booktrans as B
import deskew
import docmodel
import render as R
import scan_settings as S
import spreads
import stage1
import stage4
from project import Project, ProjectError


def test_check_keeps_only_what_says_something():
    assert S.check({'layout': '', 'picture': None, 'straighten': {}, 'leave_out': False}) == {}
    assert S.check({'layout': 'page', 'straighten': {'P': '1.234'}, 'leave_out': 1}) == {
        'layout': 'page', 'straighten': {'P': 1.23}, 'leave_out': True}
    assert S.check({'straighten': {'L': 0}}) == {'straighten': {'L': 0.0}}          # 0: do not straighten, not "measure it"
    for bad in ({'layout': 'x'}, {'picture': 'top'}, {'straighten': {'X': 1}}, {'straighten': {'L': 'a'}}, {'straighten': 3},
                {'straighten': {'L': 40}}, {'straighten': {'L': 'nan'}}, {'other': 1}, []):
        with pytest.raises(S.ScanSettingsError):
            S.check(bad)


def test_stage1_arguments():
    assert S.stage1_args(None, 'spread') == ['--layout', 'spread']
    assert S.stage1_args({'layout': 'page', 'picture': 'left', 'straighten': {'P': -1.5, 'L': 2}}, 'spread') == [
        '--layout', 'page', '--picture', 'all', '--straighten=P=-1.5']              # nothing of the other sides
    assert S.stage1_args({'picture': 'right', 'straighten': {'L': -1, 'R': 2}}, 'spread') == [
        '--layout', 'spread', '--picture', 'right', '--straighten=L=-1,R=2']
    assert S.parse_straighten('L=-1,R=2') == {'L': -1.0, 'R': 2.0} and S.parse_straighten('') == {}
    assert [S.picture_of({'picture': p}, s) for p in ('left', 'right', 'all', None) for s in 'LR'] == [
        True, False, False, True, True, True, False, False]


def _read(d, side='L', settings=None):
    (d / 's1').mkdir(parents=True, exist_ok=True)
    (d / 's3').mkdir(exist_ok=True)
    (d / 's3' / 'page_structure_stage3.json').write_text('{}')
    (d / 's1' / 'page_structure.json').write_text(json.dumps({'pages': [{'side': side}]}))
    if settings is not None:
        spreads.stamp_reading(d, settings)


def test_only_scans_with_changed_settings_are_read_again(tmp_path):
    d = tmp_path / 'stages' / 'a'
    _read(d)                                                        # finished before settings were noted
    assert not S.changed(d, None, 'spread') and S.changed(d, {'picture': 'all'}, 'spread')
    assert not S.changed(d, {'layout': 'spread'}, 'page') and S.changed(d, {'layout': 'page'}, 'spread')
    _read(d, 'P')                                                   # a cover redone by hand as one page: not undone, and
    assert not S.changed(d, None, 'spread')                         # saying so in its settings is no change either
    assert not S.changed(d, {'layout': 'page'}, 'spread')
    _read(d, 'P', {'layout': 'page'})
    assert not S.changed(d, {'layout': 'page'}, 'spread') and S.changed(d, None, 'spread')
    assert not S.changed(d, {'layout': 'page', 'leave_out': True}, 'spread')
    assert spreads.with_new_settings(tmp_path, ['a', 'b'], {}, 'spread') == ['a']
    assert spreads.with_new_settings(tmp_path, ['a', 'b'], {'a': {'leave_out': True}}, 'spread') == []


def _fake(monkeypatch):
    calls = []

    def run(cmd):
        cmd = [str(c) for c in cmd]
        calls.append([Path(cmd[0]).name] + cmd[1:])
        out = Path(cmd[cmd.index('-o') + 1])
        out.mkdir(parents=True, exist_ok=True)
        if 'stage3' in cmd[0]:
            (out / 'page_structure_stage3.json').write_text('{}')
        if 'stage4' in cmd[0]:
            (out / 'units.json').write_text('{"pages": [], "units": []}')
    monkeypatch.setattr(B, 'run', run)
    monkeypatch.setattr(B, 'build_document', lambda *a, **k: {'pages': [], 'units': []})
    return calls


def test_a_book_uses_and_follows_the_settings(tmp_path, monkeypatch):
    calls = _fake(monkeypatch)
    tiffs = [tmp_path / ('%04d.tif' % n) for n in (1, 2, 3)]
    for t in tiffs:
        t.write_bytes(b'')
    scans = {'0001': {'layout': 'page', 'picture': 'all'}, '0002': {'leave_out': True}}
    of = lambda name: [c for c in calls if c[0] == name]
    out, _ = B.process_book(tiffs, tmp_path / 'o', 'book', scans=scans)
    assert [(Path(c[1]).stem, c[c.index('--layout') + 1], '--picture' in c) for c in of('stage1.py')] == [
        ('0001', 'page', True), ('0003', 'spread', False)]
    s4 = of('stage4.py')[0]
    assert s4[s4.index('--index') + 1] == '1,3'                    # 0003 stays s3-…: decisions tied to its blocks stay valid
    calls.clear()
    B.process_book(tiffs, tmp_path / 'o', 'book', resume=True, scans=scans)
    assert not of('stage1.py')                                     # nothing changed
    B.process_book(tiffs, tmp_path / 'o', 'book', resume=True, scans={'0003': {'straighten': {'R': 1.3}}})
    assert [Path(c[1]).stem for c in of('stage1.py')] == ['0001', '0002', '0003']       # reset, back in the book, straightened
    assert '--straighten=R=1.3' in of('stage1.py')[2] and '--index' not in of('stage4.py')[-1]
    calls.clear()
    B.process_book(tiffs, tmp_path / 'o', 'book', resume=True, scans={'0003': {'straighten': {'R': 1.3}, 'leave_out': True}})
    assert not of('stage1.py') and (out / 'stages' / '0003' / 's3').is_dir()            # its stages are kept
    with pytest.raises(SystemExit, match='every scan is left out'):
        B.process_book(tiffs, tmp_path / 'o', 'book', scans={t.stem: {'leave_out': True} for t in tiffs})
    assert out.is_dir()                                            # said before anything is deleted


def test_a_single_tiff_follows_its_settings(tmp_path, monkeypatch):
    calls = _fake(monkeypatch)
    t = tmp_path / 'a.tif'
    t.write_bytes(b'')
    B.process(t, tmp_path / 'o', scans={'a': {'layout': 'page'}})
    assert 'page' in calls[0]
    calls.clear()
    B.process(t, tmp_path / 'o', resume=True, scans={'a': {'layout': 'page'}})
    assert [c[0] for c in calls] == ['stage4.py']
    B.process(t, tmp_path / 'o', resume=True)
    assert [c[0] for c in calls].count('stage1.py') == 1


def test_project_stores_the_settings_and_passes_them_on(tmp_path):
    (tmp_path / 'scans').mkdir()
    for n in 'ab':
        (tmp_path / 'scans' / (n + '.tif')).write_bytes(b'')
    p = Project.create(tmp_path / 'p', 'p', tmp_path / 'scans')
    assert '--scan-settings' not in p.command()
    p.set_scans({'a': {'layout': 'page'}, 'b': {'layout': ''}})
    p = Project.load(p.root)
    assert p.scans == {'a': {'layout': 'page'}}
    c = p.command(resume=True)
    assert S.load(c[c.index('--scan-settings') + 1]) == p.scans
    _read(p.book_dir() / 'stages' / 'a', 'L', {})
    _read(p.book_dir() / 'stages' / 'b', 'L', {})
    assert p.scans_to_redo() == ['a']
    with pytest.raises(ProjectError, match='b: layout'):
        p.set_scans({'b': {'layout': 'x'}})
    assert p.scans == {'a': {'layout': 'page'}}


def test_a_tilt_set_by_hand_makes_the_lines_level():
    im = Image.new('RGB', (800, 600), 'white')
    d = ImageDraw.Draw(im)
    for y in (200, 300, 400):                                      # few lines: nothing would be measured
        d.line((100, y, 700, y + 600 * math.tan(math.radians(2))), fill='black', width=4)
    a = np.asarray(im)
    assert deskew.deskew_page(a)[1]['angle_deg'] == 0.0
    out, info = deskew.deskew_page(a, 2.0)
    ys = [np.nonzero(out[:, x].mean(axis=1) < 128)[0].mean() for x in (150, 650)]
    assert abs(ys[0] - ys[1]) <= 1 and info['edge_model'] == 'by_hand' and info['angle_deg'] == 2.0


def test_stage4_numbers_follow_the_scans(tmp_path, monkeypatch):
    f = tmp_path / 'x.json'
    f.write_text(json.dumps({'pages': [{'page': 1, 'side': 'P', 'width': 10, 'height': 10, 'regions': [], 'illustrations': []}]}))
    monkeypatch.setattr('sys.argv', ['stage4.py', str(f), str(f), '--index', '1,3', '-o', str(tmp_path / 's4')])
    stage4.main()
    assert [p['input_index'] for p in json.loads((tmp_path / 's4' / 'units.json').read_text())['pages']] == [1, 3]


def test_a_picture_page_goes_through_unread_and_is_shown_as_scanned(tmp_path, monkeypatch):
    """Stages 1-4, the document and the drawn page of a spread whose left page stays a picture."""
    import stage2
    import stage3
    rng = np.random.default_rng(1)
    a = np.full((700, 1000, 3), 235, np.uint8)
    a[:, 498:502] = 60                                             # the fold
    a[0:300, 0:300] = rng.integers(0, 90, (300, 300, 3))           # dark up to the edge: trimmed on a page that is read
    t = tmp_path / 't.tif'
    Image.fromarray(a).save(t)
    run = lambda mod, *args: (monkeypatch.setattr('sys.argv', [str(x) for x in args]), mod.main())
    s1, s2, s3, s4 = (tmp_path / n for n in ('s1', 's2', 's3', 's4'))
    monkeypatch.setattr(stage1, 'process_page', lambda rgb, *x: ([], (10, 10, 10, 10), None, []))
    run(stage1, 'stage1', t, '-o', s1, '--scale', '1', '--picture', 'left')
    run(stage2, 'stage2', t, '--stage1-json', s1 / 'page_structure.json', '-o', s2)
    run(stage3, 'stage3', s2 / 'page_structure_stage2.json', '--stage1-json', s1 / 'page_structure.json', '-o', s3)
    run(stage4, 'stage4', s3 / 'page_structure_stage3.json', '-o', s4)
    doc = docmodel.build_document(json.loads((s4 / 'units.json').read_text()), s1, tmp_path / 'out', t)
    left, right = doc['pages']
    assert left['type'] == 'picture' and 'type' not in right and doc['units'] == []
    assert [(b['kind'], b['bbox']) for b in left['blocks']] == [('figure', [0, 0, left['width'], 700])]
    doc['_dir'] = str(tmp_path / 'out')
    for position in ('original', 'centered'):
        drawn, _ = R.draw_page(doc, {'ink': [0, 0, 0], 'pages': [{'lines': []}, {'lines': []}]}, 0, fonts=object(), scale=1.0,
                               position=position)
        assert np.array_equal(np.asarray(drawn), a[:, :left['width']])               # every pixel of the scan
    left['blocks'][0]['kind'] = 'removed'
    assert not R.shown_as_scanned(left)                            # a human took it off the page


def test_bad_settings_stop_a_run_before_anything_is_deleted(tmp_path, monkeypatch):
    (tmp_path / 'a.tif').write_bytes(b'')
    f = tmp_path / 'project.json'
    f.write_text('{"scans": {"a": {"layout": "sideways"}}}')
    monkeypatch.setattr('sys.argv', ['booktrans.py', str(tmp_path / 'a.tif'), '--scan-settings', str(f)])
    monkeypatch.setattr(B, 'process', lambda *a, **k: pytest.fail('nothing may run'))
    with pytest.raises(SystemExit, match='a: layout must be'):
        B.main()


def test_page_type():
    s = {'page_type': {'L': 'contents', 'R': ''}, 'areas': [{'kind': 'text', 'role': 'entry', 'box': [.1, .1, .2, .2]}]}
    assert S.check(s)['page_type'] == {'L': 'contents'} and S.check(s)['areas'][0]['role'] == 'entry'
    for bad in ({'L': 'index'}, {'X': 'text'}, 'contents'):
        with pytest.raises(S.ScanSettingsError):
            S.check({'page_type': bad})
    both = {'page_type': {'L': 'contents', 'R': 'text'}}
    assert S.stage1_args(both, 'spread')[-2:] == ['--page-type', 'L=contents,R=text']
    assert S.parse_page_type('L=contents,R=text') == both['page_type'] and S.parse_page_type('') == {}
    assert 'page_type' not in S.reading(both, 'page')                       # sides it does not have
    assert S.reading(dict(both, picture='left'), 'spread')['page_type'] == {'R': 'text'}
    assert S.describe({'page_type': {'P': 'contents'}}) == 'contents page'
