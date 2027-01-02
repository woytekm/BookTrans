"""versio.process (single TIFF) honours --resume like a book: stages 1-3 kept, stage 4 and document.json redone."""
import json
from pathlib import Path

import versio as B


def _fake(monkeypatch):
    calls = []

    def run(cmd):
        name = Path(str(cmd[0])).name
        calls.append(name)
        out = Path(str(cmd[cmd.index('-o') + 1]))
        out.mkdir(parents=True, exist_ok=True)
        if name == 'stage3.py':
            (out / 'page_structure_stage3.json').write_text('{}', encoding='utf-8')
        if name == 'stage4.py':
            (out / 'units.json').write_text('{"pages": [], "units": []}', encoding='utf-8')
    monkeypatch.setattr(B, 'run', run)
    monkeypatch.setattr(B, 'build_document', lambda units, s1, out, tiff: {'pages': [], 'units': []})
    return calls


def test_single_tiff_resume_keeps_stages_1_to_3(tmp_path, monkeypatch):
    calls = _fake(monkeypatch)
    tiff = tmp_path / 'a_0001.tif'
    tiff.write_bytes(b'')
    out, _ = B.process(tiff, tmp_path / 'o')
    assert calls == ['stage1.py', 'stage2.py', 'stage3.py', 'stage4.py']
    keep = out / 'document.corrected.json'
    keep.write_text('{}', encoding='utf-8')                     # stands for anything stage 5 or a human left there
    calls.clear()
    out2, _ = B.process(tiff, tmp_path / 'o', resume=True)
    assert out2 == out and calls == ['stage4.py'] and keep.exists()
    assert json.loads((out / 'document.json').read_text(encoding='utf-8')) == {'pages': [], 'units': [], 'typeface': 'antiqua',
                                                                              'ocr_lang': 'deu'}
    calls.clear()
    B.process(tiff, tmp_path / 'o')                              # without --resume: everything, the folder is recreated
    assert calls == ['stage1.py', 'stage2.py', 'stage3.py', 'stage4.py'] and not keep.exists()


def test_single_tiff_resume_without_finished_stages_runs_everything(tmp_path, monkeypatch):
    calls = _fake(monkeypatch)
    tiff = tmp_path / 'a_0001.tif'
    tiff.write_bytes(b'')
    B.process(tiff, tmp_path / 'o', resume=True)
    assert calls == ['stage1.py', 'stage2.py', 'stage3.py', 'stage4.py']


def test_redo_runs_the_chosen_spreads_again_and_keeps_the_others(tmp_path, monkeypatch):
    calls = _fake(monkeypatch)
    monkeypatch.setattr(B, 'build_document', lambda units, s1, out, name, book=False: {'pages': [], 'units': []})
    tiffs = []
    for n in (9, 10, 11):
        t = tmp_path / ('%04d.tif' % n)
        t.write_bytes(b'')
        tiffs.append(t)
    out, _ = B.process_book(tiffs, tmp_path / 'o', 'book')
    assert calls.count('stage1.py') == 3
    assert B.spreads.outdated(out, ['0009', '0010', '0011']) == []       # noted: read by the present version
    (out / 'stages' / '0009' / 'reading.json').unlink()                 # as from before 0.72
    (out / 'stages' / '0010' / 'reading.json').write_text('{"reading": 1}')
    assert B.spreads.outdated(out, ['0009', '0010', '0011', '0012']) == ['0009', '0010']
    stale = out / 'stages' / '0010' / 's1' / 'stale.txt'
    stale.write_text('old result', encoding='utf-8')
    keep = out / 'stages' / '0009' / 's1' / 'keep.txt'
    keep.write_text('finished', encoding='utf-8')
    calls.clear()
    B.process_book(tiffs, tmp_path / 'o', 'book', redo=['0010'])      # without resume=True: --redo implies it
    assert calls == ['stage1.py', 'stage2.py', 'stage3.py', 'stage4.py']
    assert not stale.exists() and keep.exists()
    assert B.spreads.outdated(out, ['0009', '0010']) == ['0009']         # a kept spread stays marked as old


def test_a_redo_alone_leaves_new_scans_for_later(tmp_path, monkeypatch):
    """``--only-redo``: what is new waits and the others keep their numbers; a scan of the book that is not finished is read."""
    calls = _fake(monkeypatch)
    given, fake = [], B.run
    monkeypatch.setattr(B, 'run', lambda cmd: (given.append([str(c) for c in cmd]), fake(cmd)))
    in_book = ['0009', '0011', '0012']
    monkeypatch.setattr(B, 'build_document', lambda units, s1, out, name, book=False: {
        'pages': [{'source_tiff': s + '.tif', 'blocks': []} for s in in_book], 'units': []})
    monkeypatch.setattr(B.docmodel, 'remove_old_page_images', lambda doc, out: [])
    tiffs = [tmp_path / (s + '.tif') for s in in_book]
    for x in tiffs:
        x.write_bytes(b'')
    out, _ = B.process_book(tiffs, tmp_path / 'o', 'book')
    new = tmp_path / '0010.tif'                                        # comes between the others
    new.write_bytes(b'')
    tiffs = sorted(tiffs + [new])
    (out / 'stages' / '0012' / 's3' / 'page_structure_stage3.json').unlink()      # a stopped redo
    calls.clear(), given.clear()
    B.process_book(tiffs, tmp_path / 'o', 'book', redo=['0009'], only_redo=True)
    read = [Path(c[1]).stem for c in given if c[0].endswith('stage1.py')]
    assert read == ['0009', '0012'] and not (out / 'stages' / '0010').exists()
    s4 = next(c for c in given if c[0].endswith('stage4.py'))
    assert s4[s4.index('--index') + 1] == '1,3,4'
    given.clear()
    B.process_book(tiffs, tmp_path / 'o', 'book', resume=True)          # the next run takes the new one
    assert [Path(c[1]).stem for c in given if c[0].endswith('stage1.py')] == ['0010']
    assert B.spreads.not_in_book(out, ['0010', '0099'], ['0099']) == []


def test_redo_with_an_unknown_scan_stops_before_anything_is_deleted(tmp_path, monkeypatch):
    import sys
    import pytest
    t = tmp_path / 'scans'
    t.mkdir()
    (t / '0010.tif').write_bytes(b'')
    monkeypatch.setattr(sys, 'argv', ['versio.py', str(t), '-o', str(tmp_path / 'o'), '--redo', '0011'])
    monkeypatch.setattr(B, 'process', lambda *a, **k: pytest.fail('nothing may run'))
    with pytest.raises(SystemExit, match='no scan matches 0011'):
        B.main()
