#!/usr/bin/env python3
"""Makes Versio.app: an application with its own icon and name for the Finder, the Dock and Spotlight.

    python3.12 macos/make_app.py                 # -> ~/Applications/Versio.app
    python3.12 macos/make_app.py --to /Applications

The app runs ``src/booktrans/gui.py`` of this folder with the Python this script is started with.  It holds no copy of the
program: after ``git pull`` it is up to date.  Run the script again when the folder was moved or Python was replaced.
Needs the command line tools (``xcode-select --install``) for the small starter (``launcher.c``).
"""
import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'booktrans'
ICNS = ROOT / 'assets' / 'Versio.icns'
ID = 'io.github.woytekm.booktrans'                        # stays: macOS knows the program by it
EARLIER = 'BookTrans.app'                                # its name before 0.145
sys.path.insert(0, str(SRC))
import version   # noqa: E402


def python_exe():
    """The command of this Python (``/opt/local/bin/python3.12``), not the versioned folder behind it."""
    c = shutil.which('python%d.%d' % sys.version_info[:2])
    if sys.prefix == sys.base_prefix and c and Path(os.path.realpath(c)).is_relative_to(os.path.realpath(sys.prefix)):
        return c
    return sys.executable                                  # in a virtual environment: its own python


def python_lib():
    """The library of this Python that the starter loads."""
    v = sysconfig.get_config_vars()
    found = [Path(sys.base_prefix) / v['PYTHONFRAMEWORK']] if v.get('PYTHONFRAMEWORK') else []
    found += [Path(v.get('LIBDIR') or '') / (v.get('LDLIBRARY') or ''), Path(v.get('LIBDIR') or '') / (v.get('INSTSONAME') or '')]
    for p in found:
        if p.is_file() and p.suffix != '.a':
            return str(p)
    raise SystemExit('this Python (%s) has no shared library; use the one of MacPorts, Homebrew or python.org' % sys.executable)


def info():
    folder = 'The scans and the results of your projects, and Versio itself, can be in this folder.'
    return {'CFBundleName': 'Versio', 'CFBundleDisplayName': 'Versio', 'CFBundleIdentifier': ID,
            'CFBundleExecutable': 'Versio', 'CFBundleIconFile': 'Versio', 'CFBundlePackageType': 'APPL',
            'CFBundleInfoDictionaryVersion': '6.0', 'CFBundleShortVersionString': version.__version__,
            'CFBundleVersion': version.__version__, 'LSMinimumSystemVersion': '11.0', 'NSHighResolutionCapable': True,
            'LSApplicationCategoryType': 'public.app-category.productivity',
            'NSDocumentsFolderUsageDescription': folder, 'NSDownloadsFolderUsageDescription': folder,
            'NSDesktopFolderUsageDescription': folder, 'NSRemovableVolumesUsageDescription': folder,
            'NSNetworkVolumesUsageDescription': folder}


def c_string(s):
    return '"%s"' % s.replace('\\', '\\\\').replace('"', '\\"')


def ours(app):
    """True when ``app`` is an earlier Versio.app of this script (nothing else is replaced)."""
    try:
        with open(app / 'Contents' / 'Info.plist', 'rb') as f:
            return plistlib.load(f).get('CFBundleIdentifier') == ID
    except (OSError, plistlib.InvalidFileException):
        return False


def make(folder, gui=SRC / 'gui.py'):
    """-> the path of the new app in ``folder``.  An earlier one, also under the earlier name, is replaced when the new one is complete."""
    app = Path(folder).expanduser() / 'Versio.app'
    if app.exists() and not ours(app):
        raise SystemExit('%s is another program: not replaced' % app)
    if not shutil.which('clang'):
        raise SystemExit('clang is missing; install the command line tools:  xcode-select --install')
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(app.parent), prefix='.booktrans-') as tmp:
        new = Path(tmp) / 'Versio.app'
        (new / 'Contents' / 'MacOS').mkdir(parents=True)
        (new / 'Contents' / 'Resources').mkdir()
        with open(new / 'Contents' / 'Info.plist', 'wb') as f:
            plistlib.dump(info(), f)
        shutil.copy(ICNS, new / 'Contents' / 'Resources' / 'Versio.icns')
        head = Path(tmp) / 'paths.h'
        head.write_text(''.join('#define %s %s\n' % (k, c_string(str(v))) for k, v in (
            ('PYTHON_EXE', python_exe()), ('PYTHON_LIB', python_lib()), ('GUI_PY', gui))), encoding='utf-8')
        subprocess.run(['clang', '-O1', '-Wall', '-include', str(head), str(ROOT / 'macos' / 'launcher.c'), '-framework',
                        'CoreFoundation', '-o', str(new / 'Contents' / 'MacOS' / 'Versio')], check=True)
        subprocess.run(['codesign', '--force', '--sign', '-', str(new)], check=True, capture_output=True)
        if app.exists():
            shutil.rmtree(app)
        os.replace(new, app)
    old = app.with_name(EARLIER)
    if old.exists() and ours(old):                         # the same program under its earlier name
        shutil.rmtree(old)
    return app


def main(argv=None):
    if sys.platform != 'darwin':
        raise SystemExit('this makes a macOS application')
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--to', default='~/Applications', metavar='FOLDER', help='where to put it (default: %(default)s)')
    app = make(ap.parse_args(argv).to)
    print('%s\n  runs  %s\n  with  %s' % (app, SRC / 'gui.py', python_exe()))


if __name__ == '__main__':
    main()
