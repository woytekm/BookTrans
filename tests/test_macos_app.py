"""macos/make_app.py: the app runs the given script with this Python, inside its own process (macOS only)."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'macos'))
import make_app   # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != 'darwin' or not shutil.which('clang'), reason='needs macOS and clang')


@pytest.fixture(scope='module')
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp('app dir')                 # a space in the path
    script = d / 'gui "test".py'
    script.write_text('import os, shutil, sys\n'
                      'if sys.argv[1:] == ["fail"]: sys.exit("no tkinter")\n'
                      'print(sys.executable, sys.argv[1:], os.getcwd(), shutil.which(os.path.basename(sys.executable)), sep="|")\n')
    return make_app.make(d / 'Applications', gui=script), script


def _run(app, home, *args):
    (home / 'Library' / 'Logs').mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(app / 'Contents' / 'MacOS' / 'Versio')] + list(args), stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env={'HOME': str(home), 'PATH': '/usr/bin:/bin', 'BOOKTRANS_NO_ALERT': '1'})
    return r.returncode, (home / 'Library' / 'Logs' / 'Versio.log').read_text(encoding='utf-8')


def test_the_app_runs_the_script_with_this_python(made, tmp_path):
    app, script = made
    code, log = _run(app, tmp_path, 'Büch 1', '-psn_0_1')
    exe, args, cwd, found = log.strip().split('|')
    assert code == 0 and exe == make_app.python_exe() and args == "['Büch 1']" and found == exe
    assert os.path.realpath(cwd) == os.path.realpath(script.parent)
    with open(app / 'Contents' / 'Info.plist', 'rb') as f:
        i = plistlib.load(f)
    assert i['CFBundleName'] == 'Versio' and i['CFBundleShortVersionString'] == make_app.version.__version__
    assert (app / 'Contents' / 'Resources' / (i['CFBundleIconFile'] + '.icns')).stat().st_size > 10000
    assert subprocess.run(['codesign', '--verify', str(app)]).returncode == 0


def test_errors_are_told_and_logged(made, tmp_path):
    app, script = made
    code, log = _run(app, tmp_path, 'fail')
    assert code == 1 and 'no tkinter' in log and 'Versio stopped' in log
    moved = script.with_suffix('.moved')
    script.rename(moved)
    try:
        code, log = _run(app, tmp_path)
    finally:
        moved.rename(script)
    assert code == 1 and 'run macos/make_app.py in it again' in log


def test_the_app_under_its_earlier_name_is_replaced(made, tmp_path):
    app, script = made
    for name, ident in (('mine', make_app.ID), ('foreign', 'com.example.other')):
        old = tmp_path / name / 'BookTrans.app' / 'Contents'
        old.mkdir(parents=True)
        (old / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': ident}))
        make_app.make(tmp_path / name, gui=script)
    assert [p.name for p in (tmp_path / 'mine').iterdir()] == ['Versio.app']
    assert sorted(p.name for p in (tmp_path / 'foreign').iterdir()) == ['BookTrans.app', 'Versio.app']


def test_an_earlier_app_is_replaced_but_no_other_program(made, tmp_path):
    app, script = made
    assert make_app.make(app.parent, gui=script) == app and sorted(p.name for p in app.parent.iterdir()) == ['Versio.app']
    other = tmp_path / 'Versio.app' / 'Contents'
    other.mkdir(parents=True)
    (other / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'com.example.other'}))
    with pytest.raises(SystemExit, match='another program'):
        make_app.make(tmp_path, gui=script)
    assert (other / 'Info.plist').exists()
