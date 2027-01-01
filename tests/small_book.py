"""A project of two small scans whose page images were really written by stage 1, for the tests of clearing and restoring."""
import json
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import docmodel
import gui_demo
from project import write_json

HERE = Path(__file__).parents[1] / 'src' / 'versio'
AREAS = [{'kind': 'picture', 'box': [.08, .55, .3, .8], 'invalid': True}]


def scan(path, seed):
    """An open book with lines of "words"; large enough to be analysed on a smaller copy."""
    r = random.Random(seed)
    im = Image.new('RGB', (1600, 1100), (236, 228, 210))
    d = ImageDraw.Draw(im)
    for x0 in (110, 910):
        for y in range(120, 960, 42):
            x = x0
            while x < x0 + 540:
                w = r.randint(30, 90)
                d.rectangle((x, y, x + w, y + 16), fill=(50, 45, 40))
                x += w + 16
    d.ellipse((180, 640, 400, 820), fill=(120, 60, 50))                    # a stamp: invalid
    im.rotate(-1, Image.BICUBIC, fillcolor=(236, 228, 210)).save(path)       # not put down straight


def make(root, book='demo'):
    """-> Project, with ``stages/``, ``pages/`` and ``debug/`` like a run leaves them."""
    proj = gui_demo.make_demo(root, translate=True)
    scans, out = Path(proj.input_dir), proj.pipeline_root / 'demo'
    (out / 'pages').mkdir(exist_ok=True)
    jobs = []
    for k, t in enumerate(('demo_0001', 'demo_0002')):
        scan(scans / (t + '.tif'), k)
        s1 = out / 'stages' / t / 's1'
        s1.mkdir(parents=True)
        areas = AREAS if k == 0 else []
        write_json(s1.parent / 'reading.json', {'settings': {'areas': areas}})
        jobs.append(subprocess.Popen([sys.executable, str(HERE / 'stage1.py'), str(scans / (t + '.tif')), '-o', str(s1), '--scale', '2',
                                      '--areas', json.dumps(areas)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
    for j in jobs:
        text = j.communicate(timeout=120)[0]
        assert j.returncode == 0, text.decode()
    for t in ('demo_0001', 'demo_0002'):
        for f in (out / 'stages' / t / 's1').glob('page_*.png'):
            docmodel.share_file(f, out / 'pages' / ('%s_%s' % (t, f.name)))
    (out / 'debug').mkdir()
    Image.new('L', (60, 60)).save(out / 'debug' / 'demo_0001_s1_debug_layout.png')
    proj.render_dir.mkdir(parents=True, exist_ok=True)
    for n in ('page_001_L.png', 'compare_page_001.png', 'mine.png'):
        Image.new('L', (60, 60)).save(proj.render_dir / n)
    (proj.render_dir / 'book.pdf').write_bytes(b'%PDF-1.4')
    return proj
