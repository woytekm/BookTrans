#!/usr/bin/env python3
"""The full-resolution page images of a finished book: made again from the scans, without reading anything.

Stage 1 writes every page twice: the working copy (``page_01_L.png``, 2 MB) and the page in the full resolution of the scan
(``page_01_L_full.png``, 35 MB).  The large ones are most of what a book needs on the disk, and all that went into them is known:
where the scan was split, how the page was straightened, what was marked as invalid (``page_structure.json``, ``reading.json``).

``remove`` takes them away, but only those that it could make again before its own eyes: each is made from its scan and compared with
the file, pixel by pixel.  What it removed is listed in ``page_images.json``, with a checksum of the pixels.  ``restore`` makes them
again and compares the checksum, so a scan that was changed or exchanged meanwhile is noticed.
"""
import concurrent.futures as cf
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

import areas
from deskew import apply_correction, correction_matrix

LIST = 'page_images.json'
WORKERS = max(1, min(3, (os.cpu_count() or 2) // 2))               # a scan needs some 300 MB while its pages are made


def digest(img):
    return hashlib.sha1(repr(img.shape).encode() + np.ascontiguousarray(img).tobytes()).hexdigest()


def pixels(path):
    with Image.open(path) as im:
        return np.asarray(im.convert('RGB'))


def full_page(scan, page, size, settings):
    """A page in full resolution as stage 1 wrote it.  ``scan``: the pixels of the whole scan; ``page``: its record in
    ``page_structure.json``; ``size``: (width, height) of the working copy of the scan; ``settings``: those it was read with."""
    f, skew, left = page['scale'], page['deskew'], page['x_offset']
    img = scan[:, int(round(left * f)):int(round((left + page['width']) * f))]
    a, s = skew['baseline_slope'], skew['edge_slope']
    if abs(a) >= .0005 or abs(s) >= .0005:
        img = apply_correction(img, correction_matrix(a, s, img.shape))
    if page.get('invalid'):
        here = areas.on_page(settings.get('areas') or [], size, left, (page['width'], page['height']), skew['matrix_src_to_dst'])
        valid, invalid = areas.split(here)
        stay = [r['bbox'] for r in page['regions'] if 'image' in r['type'] or 'drawing' in r['type']] + [a['box'] for a in valid]
        img = areas.erase(img, invalid, stay, f)
    return img


def stages_of(book_dir):
    """[(name of the scan or '' , its folder)]: a book has a folder per scan, a single scan its stages directly."""
    st = Path(book_dir) / 'stages'
    if (st / 's1' / 'page_structure.json').exists():
        return [('', st)]
    return [(d.name, d) for d in sorted(st.iterdir()) if (d / 's1' / 'page_structure.json').exists()] if st.is_dir() else []


def _read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def pages_of(book_dir, name, folder):
    """The full-resolution pages of one scan: [(record, the file in ``pages/``, its other name in the stage)]."""
    pre = name + '_' if name else ''
    doc = _read(folder / 's1' / 'page_structure.json')
    return doc, [(p, Path(book_dir) / 'pages' / (pre + p['page_image_full']), folder / 's1' / p['page_image_full'])
                 for p in doc['pages'] if p.get('page_image_full')]


def scan_file(input_dir, structure):
    return Path(input_dir) / Path(structure['file'].replace('\\', '/')).name


def _settings(folder):
    return (_read(folder / 'reading.json') or {}).get('settings') or {}


class Stopped(Exception):
    """The user stopped the work.  What is done is done; the rest can be done later."""


def _every(jobs, work, tell):
    """``work(job)`` for each job, several at a time.  ``tell(done, all)`` after each; when it returns False the rest is left: Stopped."""
    out, stop = [], False
    with cf.ThreadPoolExecutor(WORKERS) as pool:                    # threads: reading, turning and writing pictures release Python
        todo, going = iter(jobs), set()
        while True:
            while not stop and len(going) < WORKERS:
                job = next(todo, None)
                if job is None:
                    break
                going.add(pool.submit(work, job))
            if not going:
                break
            done, going = cf.wait(going, return_when=cf.FIRST_COMPLETED)
            for d in done:
                out.append(d.result())
                stop = (tell and tell(len(out), len(jobs)) is False) or stop
    if stop and len(out) < len(jobs):
        raise Stopped()
    return out


def removable(book_dir):
    """The full-resolution images that are there: [(name of the scan, its folder)], and their size together."""
    out, size = [], 0
    for name, folder in stages_of(book_dir):
        here = [f for _p, f, _other in pages_of(book_dir, name, folder)[1] if f.exists()]
        if here:
            out.append((name, folder))
            size += sum(f.stat().st_size for f in here)
    return out, size


def remove(book_dir, input_dir, tell=None, trusted=()):
    """Delete the full-resolution images that can be made again -> {'removed': names, 'kept': {name: why}}.  Each is made from its
    scan first and compared; ``trusted``: names that ``restore`` has just made and compared."""
    book_dir, trusted = Path(book_dir), set(trusted)
    known = (_read(book_dir / LIST) or {}).get('pages') or {}

    def check(job):
        name, folder = job
        doc, pages = pages_of(book_dir, name, folder)
        found, scan = {}, None
        for page, f, other in pages:
            if not f.exists():
                continue
            if f.name in trusted and f.name in known:
                found[f.name] = (known[f.name], f, other)
                continue
            try:
                if scan is None:
                    scan = pixels(scan_file(input_dir, doc))
                img = full_page(scan, page, (doc['width'], doc['height']), _settings(folder))
                old = pixels(f)
                same = img.shape == old.shape and bool((img == old).all())
            except (OSError, ValueError, KeyError) as e:
                found[f.name] = 'the scan cannot be read' if isinstance(e, OSError) else 'it cannot be made again'
                continue
            found[f.name] = ({'scan': scan_file(input_dir, doc).name, 'pixels': digest(img)}, f, other) if same else 'made again it is not the same'
        return found

    found = {k: v for d in _every(removable(book_dir)[0], check, tell) for k, v in d.items()}
    gone = {k: v for k, v in found.items() if not isinstance(v, str)}
    known.update({k: v[0] for k, v in gone.items()})
    if gone:                                                        # the list first: an image is never gone without its checksum
        _write(book_dir / LIST, {'schema': '1.0', 'pages': known})
    for _info, f, other in gone.values():
        for q in (other, f):                                        # the one the render reads last: with it nothing is missing
            if q.exists():
                q.unlink()
    return {'removed': sorted(gone), 'kept': {k: v for k, v in sorted(found.items()) if isinstance(v, str)}}


def missing(book_dir):
    """[(name of the scan, its folder)] with a full-resolution image that is not there.  (A scan that was left out of the book has its images
    in the stage only: nothing is missing.)"""
    return [(n, d) for n, d in stages_of(book_dir) if any(not f.exists() and not o.exists() for _p, f, o in pages_of(book_dir, n, d)[1])]


def scans_gone(book_dir, input_dir):
    """The names of the scans that ``restore`` would need and that are not there."""
    return [f.name for f in (scan_file(input_dir, _read(d / 's1' / 'page_structure.json')) for _n, d in missing(book_dir)) if not f.is_file()]


def restore(book_dir, input_dir, tell=None):
    """Make the missing full-resolution images again -> {'made': names, 'failed': {name: why}}.  One that is not as it was (the scan
    was changed) is not written."""
    from docmodel import share_file
    book_dir = Path(book_dir)
    known = (_read(book_dir / LIST) or {}).get('pages') or {}
    (book_dir / 'pages').mkdir(parents=True, exist_ok=True)

    def make(job):
        name, folder = job
        doc, pages = pages_of(book_dir, name, folder)
        out, scan = {}, None
        for page, f, other in pages:
            if f.exists() or other.exists():
                continue
            try:
                if scan is None:
                    scan = pixels(scan_file(input_dir, doc))
                img = full_page(scan, page, (doc['width'], doc['height']), _settings(folder))
            except (OSError, ValueError, KeyError):
                out[f.name] = 'the scan %s cannot be read' % scan_file(input_dir, doc).name
                continue
            want = known.get(f.name, {}).get('pixels')
            if want and digest(img) != want:
                out[f.name] = 'the scan %s is not the one the book was made from' % scan_file(input_dir, doc).name
                continue
            tmp = f.with_name(f.name + '.tmp')
            try:
                Image.fromarray(img).save(tmp, format='PNG', compress_level=1)
                os.replace(tmp, f)
            finally:
                if tmp.exists():
                    tmp.unlink()
            share_file(f, other)
            out[f.name] = None
        return out

    found = {k: v for d in _every(missing(book_dir), make, tell) for k, v in d.items()}
    return {'made': sorted(k for k, v in found.items() if v is None), 'failed': {k: v for k, v in sorted(found.items()) if v}}


def _write(path, data):
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)
