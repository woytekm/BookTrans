"""The version of Versio (BookTrans before 0.145, its files before 0.148; the repository on GitHub and the marks inside the files
of a project keep that name).

Versions are ``0.N``, where N is the number of the GitHub pull request that produced them: every pull request sets
``__version__`` to ``0.<its number>`` and opens its CHANGELOG entry with ``## 0.<number> — …``.  Numbers only grow
(0.50, 0.51, … 0.127), and they can skip, as closed pull requests and issues use numbers too.  Compare versions by the
number after the dot (``version_tuple``), not as decimals: 0.127 is later than 0.50.

``python version.py`` (or ``python versio.py --version``) prints the version; run from a git clone it adds the
commit, and ``+changes`` when the working tree has uncommitted edits.
"""
import subprocess
import sys
from pathlib import Path

__version__ = '0.179'

# The last pull request that changed what stages 1-3 make of a scan (lines, regions, OCR text).  Raise it with such a
# change: the run window then says that the finished scans of a book were read by an older version.
READING = 81

# The first version that looks again under a picture without a caption (``second_look.py``).  Only the scans with such a picture
# (``picture_numbers.suspects``) are worth reading again for it, so ``READING`` stays.
LOOKS_AGAIN = (0, 127)

# The first version that does not take a corner of the sheet in shade for a photograph.  Only the scans with such a "picture"
# (``illustrations.shaded_pictures``) are worth reading again for it.
SEES_SHADE = (0, 136)

# The first version that leaves the last line of a paragraph near the bottom margin in the text (before, its low word boxes could make
# it a footnote).  Only the scans with such a line (``footnotes.cut_off``) are worth reading again for it.
KEEPS_LAST_LINE = (0, 155)

# The first version that looks for text it missed (``stray.py``) and takes a title in larger letters for one.  Only the scans with ink that
# belongs to nothing, or with such a title in a paragraph (``stray.missed``), are worth reading again for it.
FINDS_STRAY = (0, 157)

# The first version that leaves out "lines" read on blank paper.  Only the scans with such a line in a text (``stray.read_nothing``) are
# worth reading again for it.
LEAVES_BLANK = (0, 160)

# The first version that reads lists in two columns, and lists whose page numbers do not rise.  Only the scans with a page that looks like one
# and was read as running text (``nonstandard.suspects``) are worth reading again for it.
READS_LISTS = (0, 178)

REPO_URL = 'https://github.com/woytekm/booktrans'
HERE = Path(__file__).resolve().parent


def version_tuple(v=__version__):
    """'0.127' -> (0, 127)."""
    return tuple(int(p) for p in v.split('.'))


def git_commit():
    """Short commit of the checkout this file is in, with '+changes' for uncommitted edits; None outside a git clone."""
    try:
        sha = subprocess.run(['git', '-C', str(HERE), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True,
                             timeout=3)
        if sha.returncode != 0:
            return None
        dirty = subprocess.run(['git', '-C', str(HERE), 'status', '--porcelain', '--untracked-files=no'],
                               capture_output=True, text=True, timeout=3)
        return sha.stdout.strip() + ('+changes' if dirty.returncode == 0 and dirty.stdout.strip() else '')
    except (OSError, subprocess.SubprocessError):
        return None


def version_string(with_commit=True):
    """'Versio 0.50 (commit c2f90bc)'."""
    c = git_commit() if with_commit else None
    return 'Versio %s%s' % (__version__, ' (commit %s)' % c if c else '')


if __name__ == '__main__':
    print(version_string())
    sys.exit(0)
