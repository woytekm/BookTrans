"""The version is 0.<pull request number>; every pull request bumps it and opens its CHANGELOG entry with it."""
import re
from pathlib import Path

import version

ROOT = Path(__file__).resolve().parent.parent


def test_version_format():
    assert re.fullmatch(r'0\.[1-9]\d*', version.__version__)


def test_versions_compare_by_number_not_as_decimals():
    assert version.version_tuple('0.123') > version.version_tuple('0.50')


def test_changelog_opens_with_the_current_version():
    first = next(l for l in (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines() if l.startswith('## '))
    assert first.startswith('## %s ' % version.__version__), \
        'bump __version__ in src/booktrans/version.py and head the CHANGELOG entry "## %s — ..."' % version.__version__


def test_version_string():
    s = version.version_string(with_commit=False)
    assert s == 'BookTrans %s' % version.__version__
