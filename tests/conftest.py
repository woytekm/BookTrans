"""Make the stage scripts importable the same way they run: from their own directory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'src' / 'booktrans'))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _private_glossary(tmp_path_factory, monkeypatch):
    """Tests never touch the user's central glossary or configuration (glossary_store)."""
    d = tmp_path_factory.mktemp('central')
    monkeypatch.setenv('BOOKTRANS_CONFIG', str(d / 'config.json'))
    monkeypatch.setenv('BOOKTRANS_GLOSSARY', str(d / 'glossary'))


@pytest.fixture(autouse=True)
def _no_real_dialogs(monkeypatch):
    """A question no test answers would wait for the person at the screen: it is an error instead.  A test that expects one
    replaces the function itself."""
    try:
        from tkinter import messagebox
    except ImportError:
        return

    def dialog(name):
        def fail(title=None, message=None, **_kw):
            raise AssertionError('unexpected dialog %s: %s: %s' % (name, title, message))
        return fail
    for name in ('showinfo', 'showwarning', 'showerror', 'askquestion', 'askokcancel', 'askyesno', 'askyesnocancel', 'askretrycancel'):
        monkeypatch.setattr(messagebox, name, dialog(name))
