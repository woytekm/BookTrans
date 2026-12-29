"""How the render window was left, per project: page, view, zoom, place on the page, tab, check boxes, sizes.

``view.json`` in the project folder.  Nothing in it changes the book; a missing or damaged file means the usual view.
"""
import re

from project import read_json, write_json

FILE = 'view.json'


def load(project):
    try:
        data = read_json(project.root / FILE)
    except (OSError, ValueError):
        return {}
    mine = data.get('render') if isinstance(data, dict) else None
    return mine if isinstance(mine, dict) else {}


def save(project, state):
    """Never raises: a full or read-only disk must not stand in the way of closing a window."""
    try:
        if project.root.is_dir():
            write_json(project.root / FILE, {'render': state})
    except (OSError, TypeError, ValueError):
        pass


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e6 else None


def on_screen(geometry, wide, high):
    """A remembered window size and place that suits the present screen, or None.  A place outside it (another monitor) is
    left out: the system finds one."""
    m = re.fullmatch(r'(\d+)x(\d+)(?:\+(-?\d+)\+(-?\d+))?', geometry) if isinstance(geometry, str) else None
    if not m or int(m.group(1)) < 200 or int(m.group(2)) < 150:
        return None
    size = '%dx%d' % (min(int(m.group(1)), wide), min(int(m.group(2)), high))
    if m.group(3) is None or not (0 <= int(m.group(3)) < wide - 200 and 0 <= int(m.group(4)) < high - 100):
        return size
    return '%s+%s+%s' % (size, m.group(3), m.group(4))
