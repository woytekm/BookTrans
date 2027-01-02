"""GUI smoke tests: the windows build, load the demo project and react.  Skipped without tkinter or a display.

Windows are withdrawn right after creation, so running the tests does not flash windows on a desktop."""
import json
import time

import pytest

tk = pytest.importorskip('tkinter')
pytest.importorskip('PIL.ImageTk')
pytest.importorskip('symspellpy')

try:
    _probe = tk.Tk()
    _probe.destroy()
except tk.TclError as e:                  # no display (headless run without xvfb)
    pytest.skip('no display for Tk: %s' % e, allow_module_level=True)

import envcheck      # noqa: E402
import gui           # noqa: E402
import gui_demo      # noqa: E402
import gui_dialogs   # noqa: E402
from project import Project   # noqa: E402


def pump(app, until=None, timeout=8.0):
    """Process events until ``until()`` is true (or the time is up, then fail)."""
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if until is None or until():
            return
        time.sleep(0.01)
    if until is not None:
        raise AssertionError('timed out waiting for the GUI: %s' % getattr(app, 'foot', None) and app.foot.text)


@pytest.fixture(autouse=True)
def _no_real_home(monkeypatch, tmp_path):
    """Opening a project remembers it in ~/.versio_gui.json: the tests must not touch the real one."""
    monkeypatch.setattr(gui, 'RECENT_FILE', tmp_path / 'recent.json')


@pytest.fixture(scope='module')
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp('guidemo') / 'p'
    gui_demo.make_demo(d)
    return d


@pytest.fixture()
def app(demo_dir):
    a = gui.MainWindow(str(demo_dir))
    a.withdraw()
    pump(a, lambda: a.rows)
    yield a
    if a.winfo_exists():
        a.quit_app()


def test_page_list_shows_the_demo_pages(app):
    assert [r['page'] for r in app.rows] == [1, 2, 3]
    assert app.tree.get_children() == ('1', '2', '3')
    assert app._selected_page() == 1
    vals = dict(zip([c[0] for c in gui.COLUMNS], app.tree.item('2', 'values')))
    assert (vals['page'], vals['side'], vals['source']) == ('2', 'R', 'demo_0001.tif')
    assert vals['uncertain'] == '1' and vals['watch'] == '2'
    assert 'tinted' not in app.tree.item('2', 'tags') and 'attention' in app.tree.item('2', 'tags')
    assert app.foot.value('auto') == '7' and app.foot.value('text') == 'OCR corrected' and app.foot.value('pages') == '3'


def test_the_whole_gui_has_one_look_and_the_list_colours_are_explicit(app):
    import gui_widgets as gw
    st = gui.ttk.Style(app)
    assert st.lookup('Treeview', 'foreground') == gw.TREE_FG and st.lookup('Treeview', 'fieldbackground') == gw.TREE_BG
    assert st.lookup('TLabel', 'background') == gw.BG and st.lookup('TLabel', 'foreground') == gw.FG
    assert st.theme_use() == 'versio' and gw.scheme() == gw.DEFAULT_SCHEME and gw.is_dark()
    for tag in ('attention', 'watch'):
        assert str(app.tree.tag_configure(tag, 'foreground')) == gw.TREE_FG
    assert str(app.cget('background')) == gw.BG


def _luminance(hexcol):        # WCAG relative luminance
    r, g, b = ((v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in (int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize('name', list(gui.gui_widgets.SCHEMES))
def test_text_is_readable_on_every_background_it_is_drawn_on(name):
    from types import SimpleNamespace
    import gui_widgets as gw
    c = SimpleNamespace(**gw.SCHEMES[name])
    def contrast(a, b):
        la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
        return (la + 0.05) / (lb + 0.05)
    for bg in (c.BG, c.PANEL, c.HOVER, c.FIELD, c.INFO_BG, c.FOOT_BG, c.TINT_ATTENTION, c.TINT_WATCH):
        assert contrast(c.FG, bg) >= 7, bg
    for bg in (c.FIND_BG, c.FIND_CUR_BG):
        assert contrast(c.FG, bg) >= 4.5, bg
    assert contrast(c.SEL_FG, c.SEL_BG) >= 5 and contrast(c.ON_ACCENT, c.ACCENT) >= 4.5
    for bg in (c.BG, c.FIELD):
        for fg in (c.MUTED, c.TITLE, c.OK, c.WARN, c.FAIL, c.JSON_KEY, c.JSON_STR, c.JSON_NUM, c.JSON_LIT):
            assert contrast(fg, bg) >= 4.5, (fg, bg)
    for fg in (c.MUTED, c.WARN, c.FAIL):
        assert contrast(fg, c.FOOT_BG) >= 4.5, fg
    assert contrast(c.OK, c.FOOT_BG) >= 4 and contrast(c.FOOT_BG, c.BG) >= 1.1                 # the status lines stand out, quietly


def test_the_colours_of_a_scheme_can_be_told_apart():
    """The scheme is changed by replacing colours: one name, one colour, and none that is also used on the page image."""
    import gui_widgets as gw
    fixed = {gw.BLOCK_OUTLINE, gw.SELECT_OUTLINE, gw.ADJUSTED_OUTLINE}
    for d in (gw.CLASS_COLORS, gw.CHECK_COLORS, gw.AREA_COLORS, gw.FOUND_COLORS):
        fixed |= set(d.values())
    names = list(gw.SCHEMES[gw.DEFAULT_SCHEME])
    for name, s in gw.SCHEMES.items():
        assert list(s) == names, name
        assert len(set(s.values())) == len(names) and not fixed & set(s.values()), name


def test_the_colours_change_while_the_program_runs(app, tmp_path, monkeypatch):
    import gui_correction
    import gui_widgets as gw
    monkeypatch.setattr(gui, 'RECENT_FILE', tmp_path / 'recent.json')
    ink, paper = gw.SCHEMES['ink'], gw.SCHEMES['paper']
    mark = app.canvas_probe = gui.tk.Canvas(app)
    line = mark.create_line(0, 0, 5, 5, fill=gw.SELECT_OUTLINE)
    text = mark.create_text(5, 5, text='x', fill=gw.FG)
    try:
        app.choose_scheme('paper')
        pump(app)
        st = gui.ttk.Style(app)
        assert gw.scheme() == 'paper' and not gw.is_dark() and app.scheme_var.get() == 'paper'
        assert app.remembered('scheme') == 'paper'
        assert str(app.cget('background')) == paper['BG'] == st.lookup('TLabel', 'background')
        assert str(app.screen_lbl.cget('foreground')) == paper['MUTED'] == gui.MUTED == gui_correction.MUTED
        assert str(app.tree.tag_configure('watch', 'background')) == paper['TINT_WATCH'] == gw.ROW_TINT['watch']
        v = next(iter(app.views.values())).text
        assert str(v.cget('background')) == paper['FIELD'] and str(v.tag_cget('key', 'foreground')) == paper['JSON_KEY']
        assert str(app.rail.cget('background')) == paper['RAIL'] == str(app.steps['pipeline'].cget('background'))
        assert mark.itemcget(line, 'fill') == gw.SELECT_OUTLINE and mark.itemcget(text, 'fill') == paper['FG']
    finally:
        app.choose_scheme('ink')
        mark.destroy()
    assert str(app.screen_lbl.cget('foreground')) == ink['MUTED'] == gui.MUTED and app.tk.call(v._w, 'cget', '-background') == ink['FIELD']


def test_the_colours_are_chosen_in_the_settings_too(app, tmp_path, monkeypatch):
    import gui_widgets as gw
    monkeypatch.setattr(gui, 'RECENT_FILE', tmp_path / 'recent.json')
    app.open_settings('program')
    w = app.screens['settings']
    try:
        v = w.vars['program', 'scheme']
        assert v.get() == 'ink' and not w.dirty_areas()
        v.set('graphite')
        assert w.dirty_areas() == ['program'] and gw.scheme() == 'ink'          # not before Apply
        assert w.apply() and gw.scheme() == 'graphite' == app.scheme_var.get()
        app.choose_scheme('ink')                                                # from the menu: the open window follows
        assert v.get() == 'ink' and not w.dirty_areas()
    finally:
        app.choose_scheme('ink')
        w.destroy()


def test_the_light_of_the_logo_goes_from_page_to_page(app):
    """Left page, arrow, right page, one after the other and softly; at rest nothing glows."""
    from gui_foot import ARCS, Logo
    g = Logo(app)
    try:
        order = ['logo_left', *('logo_arc%d' % k for k in range(1, ARCS + 1)), 'logo_head', 'logo_right']
        glows = lambda n: g.itemcget('glow_' + n, 'image')
        rest = {n: g.itemcget(n, 'fill') for n in order}
        assert not any(map(glows, order))
        seen = {n: [] for n in order}
        while (g.at or 0) < Logo.ROUND:
            g.step()
            for n in order:
                seen[n].append(g.light(n))
            assert g.light('logo_book') == 0 and not glows('logo_book')
        top = [seen[n].index(max(seen[n])) for n in order]
        assert top == sorted(set(top)) and all(max(v) > .95 and v[-1] < .02 for v in seen.values())
        assert max(abs(a - b) for v in seen.values() for a, b in zip(v, v[1:])) < .2          # no jumps
        g.at = 0.4
        g._paint()
        assert glows('logo_left') and not glows('logo_right')
        g.draw()                                                                               # the scheme changed meanwhile
        assert glows('logo_left')
        g.rest()
        assert rest == {n: g.itemcget(n, 'fill') for n in order} and not any(map(glows, order))
    finally:
        g.destroy()


def test_an_unknown_scheme_is_the_default_one():
    import gui_widgets as gw
    gw.use_scheme('no such')
    assert gw.scheme() == gw.DEFAULT_SCHEME


def test_colours_are_defined_in_one_place():
    import re
    from pathlib import Path
    for f in Path(gui.__file__).parent.glob('gui*.py'):
        if f.name in ('gui_widgets.py',):
            continue
        assert not re.search(r"#[0-9a-fA-F]{6}\b", f.read_text(encoding='utf-8')), '%s hard-codes a colour' % f.name


def test_selecting_a_page_fills_the_three_json_tabs(app):
    app.tree.selection_set('2')
    pump(app)
    model, review, marks = (app.views[k].get_text() for k in ('model', 'review', 'marks'))
    assert '"block_id": "s1-p3"' in model
    assert '"continues_from_previous_page": true' in review and '"unit_id": "u0004"' in review
    assert '"abbrev_space"' in marks and '"qwlstig"' in marks
    app.tree.selection_set('3')
    pump(app)
    assert 'Bruchsteinen' in app.views['marks'].get_text() and '"cls": "human"' in app.views['marks'].get_text()


def test_find_counts_and_highlights_matches(app):
    app.tree.selection_set('2')
    app.nb.select(3)
    pump(app)
    app.find_var.set('"cls"')
    pump(app)
    assert app.find_count.cget('text') == '4 matches'             # one per mark on page 2
    assert app.views['marks'].text.tag_ranges('current')
    app._find(True)
    app._find(False)
    app.find_var.set('no such text')
    pump(app)
    assert app.find_count.cget('text') == 'no match'


def test_sorting_by_a_column(app):
    app._sort_by('auto')
    assert app.tree.get_children() == ('3', '2', '1')             # ascending by auto: page 3 (0), page 2 (1), page 1 (6)
    app._sort_by('auto')
    assert app.tree.get_children() == ('1', '2', '3')


def test_correct_words_is_one_screen_that_follows_the_selected_page(app):
    app.tree.selection_set('1')
    pump(app)
    app.open_correction()
    w = app.correction
    pump(app)
    value = lambda k: next(str(f.value) for f in w.figures() if f.key == k)
    assert w.head.cget('text').startswith('Page 1') and value('auto') == '6' and app.foot.value('auto') == '6'
    assert w._img is not None and w._img.size == (925, 1315)
    app.show_screen('pages')
    app.select_page(2)
    pump(app)
    app.open_correction()
    assert app.correction is w and w.page_no == 2 and app.current == 'correct'
    w.close()
    assert app.correction is None and app.current == 'pages'


def test_reload_updates_correct_words_and_keeps_the_selection(app):
    app.tree.selection_set('2')
    pump(app)
    app.open_correction()
    app.reload()
    pump(app, lambda: app.messages['pages'][0] == '3 pages loaded.')
    assert app._selected_page() == 2 and app.correction.page_no == 2


def test_recent_projects_are_remembered_and_vanished_ones_dropped(app, tmp_path):
    assert app._recent() == [str(app.project.root)]
    gone = tmp_path / 'gone'
    gone.mkdir()
    (gone / 'project.json').write_text('{}')
    app._remember(gone)
    assert app._recent()[0] == str(gone)
    (gone / 'project.json').unlink()
    assert app._recent() == [str(app.project.root)]            # a project that no longer exists is not offered


def test_the_recent_projects_can_be_cleared(app):
    app.remember(ask_outdated=False)
    app.open_settings('program')
    w = app.screens['settings']
    assert w.recent_lbl.cget('text').startswith('1 in') and str(w.recent_btn.cget('state')) == 'normal'
    w.recent_btn.invoke()
    assert app._recent() == [] and w.recent_lbl.cget('text') == 'The list is empty' and str(w.recent_btn.cget('state')) == 'disabled'
    app._fill_recent()
    assert app.recent_menu.entrycget(0, 'label') == '(none)'
    assert (app.project.root / 'project.json').exists() and app.remembered('ask_outdated') is False and not w.dirty_areas()
    app._remember(app.project.root)                                            # opened again: back in the list
    w.refresh()
    assert w.recent_lbl.cget('text').startswith('1 in')


def test_the_start_page_lists_the_recent_projects(app, tmp_path):
    root = str(app.project.root)
    nameless = tmp_path / 'nameless'
    nameless.mkdir()
    (nameless / 'project.json').write_text('not json')
    app._remember(nameless)
    app._remember(root)
    name = app.project.name
    app.close_project()
    assert [r.path for r in app.recent.rows] == [root, str(nameless)]
    assert [r.name for r in app.recent.rows] == [name, 'nameless']             # a file that cannot be read: the name of the folder
    row = app.recent.rows[0]
    app.deiconify()
    pump(app, lambda: row.winfo_width() > 100)
    app.show_scheme('paper')
    assert row.itemcget(row.find_withtag('text')[0], 'text') == name
    app.show_scheme('ink')
    app.withdraw()
    row.invoke()
    assert app.project and str(app.project.root) == root and not app.welcome.winfo_manager()
    app.clear_recent()
    app.close_project()
    assert not app.recent.rows and 'with a click' not in app.foot.text


def test_the_pages_and_the_zoom_have_icons(app):
    from gui_icons import ICONS, PLAIN, IconButton, zoom_buttons
    app.open_correction()
    w = app.correction
    for b, icon in ((w.prev_btn, 'back'), (w.next_btn, 'forward')):
        assert isinstance(b, IconButton) and b.cget('text') in (ICONS[icon], PLAIN[icon]) and b.title.endswith(' page') and b.key
    done = []
    f = gui.tk.Frame(app)
    bs = zoom_buttons(f, *(lambda n=n: done.append(n) for n in ('smaller', 'larger', 'fit', 'full')))
    for b in bs:
        b.invoke()
    assert done == ['smaller', 'larger', 'fit', 'full'] and len(zoom_buttons(f, *[None] * 3)) == 3
    bs[0]._show()                                                              # what the pointer shows after a moment
    assert bs[0]._hint.winfo_children()[0].cget('text') == 'Smaller'
    bs[0]._away()
    assert bs[0]._hint is None
    f.destroy()


def test_temporary_projects_never_reach_the_real_recent_list(app, tmp_path, monkeypatch):
    """A trial script without the fixture above wrote its projects over the user's list (2026-12-26)."""
    real = tmp_path / 'home.json'
    real.write_text('{"recent": ["/books/mine"]}')
    monkeypatch.setattr(gui, 'HOME_RECENT', real)
    monkeypatch.setattr(gui, 'RECENT_FILE', real)
    app._remember(app.project.root)
    assert real.read_text() == '{"recent": ["/books/mine"]}'
    assert gui.is_temporary('/tmp/x/p') and not gui.is_temporary(gui.Path.home() / 'Documents' / 'p')
    monkeypatch.setattr(gui, 'is_temporary', lambda p: False)               # any other project is remembered
    app._remember(app.project.root)
    assert app._recent() == [str(app.project.root)]


def test_the_project_name_has_its_label_and_a_colour_of_its_own(app, tmp_path, monkeypatch):
    import colorsys
    import gui_widgets as gw
    monkeypatch.setattr(gui, 'RECENT_FILE', tmp_path / 'recent.json')
    hue = lambda c: colorsys.rgb_to_hsv(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0]
    assert app.name_lbl.cget('text') == 'Project: ' + app.project.name
    try:
        for name, s in gw.SCHEMES.items():
            app.show_scheme(name)
            assert str(app.name_lbl.cget('foreground')) == s['TITLE'], name
            off = abs(hue(s['TITLE']) - hue(s['ACCENT']))
            assert min(off, 1 - off) > 0.2, name                              # clearly another colour than the lead colour
    finally:
        app.show_scheme(gw.DEFAULT_SCHEME)
    app.close_project()
    assert app.name_lbl.cget('text') == 'Versio' and str(app.name_lbl.cget('foreground')) == gw.FG


def test_the_font_settings_show_words_from_the_scan(app):
    app.open_settings('project')
    w = app.screens['settings']
    assert not w.samples and not w._sampling                                   # only when the fonts are looked at
    w.show('fonts')
    pump(app, lambda: w.samples)
    assert [s[0] for s in w.samples][-1] == 'small' and all(s[1] in app.index.page_by_no for s in w.samples)
    assert str(w.sample_btn.cget('state')) == 'normal' and len(w.sample_box.winfo_children()) == 2 * len(w.samples)
    n = w._sampling
    w.show('text')
    w.show('fonts')
    assert w._sampling == n                                                    # the same words when one comes back
    w.sample_btn.invoke()
    pump(app, lambda: str(w.sample_btn.cget('state')) == 'normal')
    assert w._sampling == n + 1 and w.samples
    app.index = None                                                           # not read yet
    w.refresh_sample()
    assert not w.samples and 'Run pipeline' in w.sample_box.winfo_children()[0].cget('text')


def test_the_font_settings_show_each_font(app, tmp_path):
    from typeset import DEFAULT_EXTRA, library_font
    app.open_settings('fonts')
    w = app.screens['settings']
    pump(app, lambda: w.samples and len(w._line_pics) == 6 and w._lines_due is None)
    assert all(w.font_lines[k].cget('image') and not w.font_lines[k].cget('text') for k in w.font_boxes)
    used = w.fonts_entered()
    assert used['font'] and used['bold_font'] != used['font'] and used['f2_font'] == library_font(DEFAULT_EXTRA['f2'])
    old = w._line_pics['f3_font']
    w.vars['render', 'f3_font'].set('Rum Raisin')                              # as it is entered, before it is stored
    pump(app, lambda: w._line_pics['f3_font'] is not old)
    assert w.fonts_entered()['f3_font'] == library_font('Rum Raisin')
    w.vars['render', 'font_set'].set('fraktur')
    assert w.fonts_entered()['font'] != used['font']
    w.vars['render', 'f3_font'].set(str(tmp_path / 'gone.ttf'))
    pump(app, lambda: w.font_lines['f3_font'].cget('text'))
    assert w.font_lines['f3_font'].cget('text') == 'not found' and w.font_lines['font'].cget('image')
    w.revert(ask=False)
    old = w._line_pics['font']
    app.choose_scheme('paper')                                                 # in the colours of the interface
    pump(app, lambda: w._line_pics['font'] is not old)


def test_settings_from_before_the_new_name_are_taken_over(app, tmp_path, monkeypatch):
    old, new = tmp_path / 'old.json', tmp_path / 'new.json'
    old.write_text('{"recent": ["/books/mine"], "scheme": "ink"}')
    for k, v in (('HOME_RECENT', new), ('RECENT_FILE', new), ('EARLIER_RECENT', old)):
        monkeypatch.setattr(gui, k, v)
    assert app.remembered('scheme') == 'ink'
    app.remember(ask_outdated=False)
    assert json.loads(new.read_text()) == {'recent': ['/books/mine'], 'scheme': 'ink', 'ask_outdated': False}
    assert json.loads(old.read_text()) == {'recent': ['/books/mine'], 'scheme': 'ink'}
    new.write_text('{}')
    assert app.remembered('scheme') is None                                    # from now on only the new one


def test_closing_the_project_clears_everything(app):
    app.open_correction()
    app.close_project()
    assert app.project is None and app.screens == {} and not app.tree.get_children()
    assert app.name_lbl.cget('text') == 'Versio'


def test_project_without_pipeline_result_explains_what_to_do(tmp_path, demo_dir):
    proj = Project.create(tmp_path / 'fresh', 'fresh', demo_dir / 'scans')
    a = gui.MainWindow(str(proj.root))
    a.withdraw()
    try:
        pump(a, lambda: 'not read yet' == a.foot.value('text') and 'No document.json' in a.views['model'].get_text())
        assert [a.tree.item(i, 'values')[2] for i in a.tree.get_children()] == ['demo_0001.tif', 'demo_0002.tif']
        assert str(a.open_btn.cget('state')) == 'disabled' and 'No document.json' in a.picture._text
        a.tree.selection_set('scan:demo_0002')                          # the scan itself, before the first run
        pump(a, lambda: a.picture._img is not None)
        assert a.picture._have[0].endswith('demo_0002.tif') and a.page_lbl.cget('text') == 'demo_0002.tif'
    finally:
        a.quit_app()


def test_new_project_dialog_validates_and_creates(app, tmp_path, demo_dir):
    d = gui_dialogs.NewProjectDialog(app, initial_dir=str(tmp_path))
    d.withdraw()
    d.grab_release()
    d._create()
    assert d.project is None and 'name' in d.error.cget('text')            # nothing filled in
    d.v['input'].set(str(demo_dir / 'scans'))
    pump(app)
    assert d.v['name'].get() == 'scans'                                    # taken from the input folder
    assert '2 TIFF files' in d.input_info.cget('text') and str(tmp_path / 'scans') in d.out_info.cget('text')
    d.v['name'].set('a/b')
    d._create()
    assert d.project is None and 'name' in d.error.cget('text')
    d.v['name'].set('book')
    d.v['input'].set(str(demo_dir / 'scans') + '/')                        # input changes again: the user's name stays
    pump(app)
    assert d.v['name'].get() == 'book'
    d.ocrfix.set('off')
    d._create()
    assert d.project is not None and d.project.root == tmp_path / 'book' and d.project.params['ocrfix'] == 'off'
    assert (tmp_path / 'book' / 'project.json').is_file()


def test_new_project_dialog_warns_about_an_empty_input_folder(app, tmp_path):
    (tmp_path / 'empty').mkdir()
    d = gui_dialogs.NewProjectDialog(app, initial_dir=str(tmp_path))
    d.withdraw()
    d.grab_release()
    d.v['input'].set(str(tmp_path / 'empty'))
    pump(app)
    assert 'No .tif' in d.input_info.cget('text')
    d.v['name'].set('x')
    d._create()
    assert d.project is None and 'no .tif' in d.error.cget('text')
    d.destroy()


def test_environment_window_lists_the_checks(app, monkeypatch):
    fake = [envcheck.Check('Group A', 'thing 1', envcheck.OK, 'fine', ''),
            envcheck.Check('Group A', 'thing 2', envcheck.FAIL, 'gone', 'install it'),
            envcheck.Check('Group B', 'thing 3', envcheck.WARN, 'meh', 'maybe fix it')]
    monkeypatch.setattr(envcheck, 'run_checks', lambda **kw: fake)
    w = gui_dialogs.EnvWindow(app, project=app.project)
    w.withdraw()
    pump(app, lambda: w.checks)
    assert w.summary.cget('text') == 'Something is missing'
    groups = w.tree.get_children()
    assert [w.tree.item(g, 'text') for g in groups] == ['Group A', 'Group B']
    first_fail = w.tree.get_children(groups[0])[1]
    w.tree.selection_set(first_fail)
    pump(app)
    assert 'install it' in w.hint.cget('text')
    w.destroy()


def test_command_dialog_warns_before_a_destructive_rerun(app):
    d = gui_dialogs.CommandDialog(app, app.project)
    d.withdraw()
    assert d.resume.get() is True and d.warn.cget('text') == ''            # a result exists: --resume is the default
    d.resume.set(False)
    d._fill()
    assert 'DELETES' in d.warn.cget('text') and '--resume' not in d.text.get('1.0', 'end')
    d.destroy()


def _settings(app, area=None):
    app.open_settings(area)
    return app.screens['settings']


def test_run_window_runs_the_project_command_and_reports_the_result(app, monkeypatch):
    import sys
    import time
    seen = []
    app.run_pipeline()
    w = app.run_window
    assert w is app.run_window and (app.run_pipeline() or app.run_window is w)       # one screen, kept
    assert 'scale auto' in w.settings_lbl.cget('text')
    d = _settings(app)
    d.vars['params', 'scale'].set('1.5')
    assert d.apply() and app.project.params['scale'] == '1.5' and 'scale 1.5' in w.settings_lbl.cget('text')
    done = []
    w.on_done = lambda: done.append(1)
    monkeypatch.setattr(app.project, 'command', lambda resume=False, redo='': [sys.executable, '-c', 'print("stage1 hello"); print("done")'])
    monkeypatch.setattr(gui.messagebox if hasattr(gui, 'messagebox') else __import__('tkinter.messagebox').messagebox, 'askyesno', lambda *a, **k: True)
    w.what.set('resume')
    w.start()
    t0 = time.time()
    while not done and time.time() - t0 < 20:
        app.update()
        time.sleep(0.02)
    text = w.log.get('1.0', 'end')
    assert done and 'stage1 hello' in text and 'finished' in w.state
    assert str(w.start_btn.cget('state')) == 'normal' and str(w.stop_btn.cget('state')) == 'disabled'


def _shows(w):
    """-> what stands where a run is started: 'buttons' or 'Finished'."""
    there = [n for n, x in (('buttons', w.buttons), (w.finished_lbl.cget('text'), w.finished_lbl)) if x.winfo_manager()]
    assert len(there) == 1 and w.finished == (there == ['Finished'])
    return there[0]


def test_a_finished_run_starts_again_only_after_another_screen(app, monkeypatch):
    w, calls, done = _all_stages(app, monkeypatch)
    assert _shows(w) == 'buttons'
    w.start_all()
    assert _shows(w) == 'buttons'                                   # Stop is needed while it runs
    pump(app, lambda: done, timeout=20)
    assert _shows(w) == 'Finished' and 'finished' in w.said
    app.run_pipeline()                                              # the icon of the same screen
    assert _shows(w) == 'Finished'
    app.show_screen('pages')
    app.run_pipeline()
    assert _shows(w) == 'buttons' and str(w.start_btn.cget('state')) == str(w.all_btn.cget('state')) == 'normal'


def test_a_run_that_ended_on_another_screen_is_shown_as_finished(app, monkeypatch):
    w, calls, done = _all_stages(app, monkeypatch)
    w.start_all()
    app.show_screen('pages')
    pump(app, lambda: done, timeout=20)
    app.run_pipeline()
    assert _shows(w) == 'Finished'
    _settings(app)
    app.run_pipeline()
    assert _shows(w) == 'buttons'


def _all_stages(app, monkeypatch, pipeline='print("p-out")', warnings=()):
    import sys
    import translate
    p = app.project
    calls = []
    code = lambda name, text: lambda *a, **k: (calls.append(name), [sys.executable, '-c', text])[1]
    monkeypatch.setattr(p, 'command', code('pipeline', pipeline))
    monkeypatch.setattr(p, 'ocrfix_command', code('ocrfix', 'print("o-out")'))
    monkeypatch.setattr(p, 'translate_command', code('translate', 'print("t-out")'))
    monkeypatch.setattr(p, 'translation_warnings', lambda: list(warnings))
    monkeypatch.setattr(p, 'translation_notes', lambda raw=False: [])
    monkeypatch.setattr(translate, 'find_claude', lambda explicit=None: '/bin/claude')
    app.run_pipeline()
    w = app.run_window
    w.what.set('resume')
    done = []
    w.on_done = lambda: done.append(1)
    return w, calls, done


def test_start_all_stages_goes_on_to_the_translation(app, monkeypatch):
    w, calls, done = _all_stages(app, monkeypatch)
    w.start_all()
    assert str(w.all_btn.cget('state')) == str(w.start_btn.cget('state')) == 'disabled' and 'translate' not in calls
    pump(app, lambda: done, timeout=20)
    log = w.log.get('1.0', 'end')
    assert log.index('p-out') < log.index('2/2 Translation') < log.index('t-out') and 'o-out' not in log
    assert w.state.startswith('all stages finished') and done == [1]
    assert str(w.all_btn.cget('state')) == 'normal' and str(w.stop_btn.cget('state')) == 'disabled'
    w.start()                                                       # Start alone is the pipeline alone, as before
    pump(app, lambda: len(done) == 2, timeout=20)
    assert 't-out' not in w.log.get('1.0', 'end') and w.state.startswith('finished')


def test_start_all_stages_takes_in_corrections_made_meanwhile(app, monkeypatch):
    w, calls, done = _all_stages(app, monkeypatch, warnings=['unit_edits.json changed after ...'])
    w.start_all()
    pump(app, lambda: done, timeout=20)
    log = w.log.get('1.0', 'end')
    assert log.index('p-out') < log.index('o-out') < log.index('t-out')


@pytest.mark.parametrize('how', ['fails', 'stopped'])
def test_nothing_is_translated_after_a_failed_or_stopped_pipeline(app, monkeypatch, how):
    w, calls, done = _all_stages(app, monkeypatch, 'raise SystemExit(3)' if how == 'fails' else 'import time; print("up"); time.sleep(30)')
    w.start_all()
    if how == 'stopped':
        pump(app, lambda: 'up' in w.log.get('1.0', 'end').split('\n'), timeout=20)
        w.stop()
    pump(app, lambda: done, timeout=20)
    assert 'translate' not in calls and w.state.startswith('1/2 Pipeline')
    assert ('FAILED (exit 3)' if how == 'fails' else 'stopped') in w.state
    assert _shows(w) == 'buttons' and str(w.start_btn.cget('state')) == 'normal'         # it can be started again at once


def test_start_all_stages_does_not_translate_an_old_corrected_text(app, monkeypatch):
    import os
    w, calls, done = _all_stages(app, monkeypatch)
    doc = app.project.files()['document']
    old = doc.stat()
    try:
        t = app.project.files()['corrected'].stat().st_mtime + 10            # the pipeline made a new text, but skipped the correction
        os.utime(doc, (t, t))
        w.start_all()
        pump(app, lambda: done, timeout=20)
        assert 'translate' not in calls and w.state.startswith('OCR correction: FAILED after')
        assert 'nothing was translated' in w.log.get('1.0', 'end')
        app.project.params['ocrfix'] = 'off'                                  # switched off: the raw text, not the old corrected one
        monkeypatch.setattr(w, '_confirm_all', lambda *a: True)
        w.start_all()
        pump(app, lambda: len(done) == 2, timeout=20)
        log = w.log.get('1.0', 'end')
        assert 't-out' in log and [x for x in log.split('\n') if x.startswith('$')][-1].endswith('--raw')
    finally:
        os.utime(doc, (old.st_atime, old.st_mtime))
        app.project.params['ocrfix'] = 'strict'
        app.project.save()


def test_start_all_stages_asks_before_anything_runs(app, monkeypatch):
    import tkinter.messagebox as mb
    import translate
    w, calls, done = _all_stages(app, monkeypatch)
    asked, errors = [], []
    monkeypatch.setattr(w, '_confirm_all', lambda *a: (asked.append(a), False)[1])
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    monkeypatch.setattr(app.project, 'translation_notes', lambda raw=False: ['212 of 375 texts will be sent'])
    monkeypatch.setattr(app.project, 'translation_outlook', lambda raw=False: dict(
        total=375, send=212, ready=163, prompt=130, model=0, new=82, other=0, resumed=True))
    w.start_all()
    (scans, texts), notes = asked[0]
    assert scans[0].startswith('Scans: ') and texts[0] == 'Texts: 375'
    assert [(r[1], r[3]) for r in texts[1]] == [(130, 'work'), (82, 'work'), (163, 'stay')] and 'goes on from there' in notes[0]
    assert w.run is None and not calls
    monkeypatch.setattr(app.project, 'translation_notes', lambda raw=False: [])
    app.project.params['ocrfix'] = 'off'
    w.start_all()
    assert asked[1][0][1][1][0][0] == 'Switched off' and w.run is None
    app.project.params['ocrfix'] = 'strict'
    monkeypatch.setattr(translate, 'find_claude', lambda explicit=None: None)
    w.start_all()
    assert 'Claude Code was not found' in errors[0][1] and w.run is None and len(asked) == 2 and not calls


def test_the_table_before_all_stages_counts_scans_and_texts(app, tmp_path):
    import json
    from types import SimpleNamespace
    import gui_worktable as G
    stems = ['0001', '0002', '0003', '0004', '0005']
    for s in stems[:3]:
        (tmp_path / 'stages' / s / 's3').mkdir(parents=True)
        (tmp_path / 'stages' / s / 's3' / 'page_structure_stage3.json').write_text('{}')
    p = SimpleNamespace(scans={'0005': {'leave_out': True}}, book_dir=lambda: tmp_path)
    rows, again = G.scan_rows(p, stems, 'redo', {'0001', '0002', '0004'})       # 0004 is new, and named
    assert rows == [('Read again', 2, '0001-0002', 'work'), ('Read for the first time', 1, '0004', 'work'),
                    ('Keep as they are', 1, '0003', 'stay'), ('Left out of the book', 1, '0005', 'stay')] and again == ['0001', '0002']
    assert G.scan_rows(p, stems, 'scratch', set())[0][0] == ('Read again', 3, '0001-0003', 'work')
    assert ('New, left for later', 1, '0004', 'stay') in G.scan_rows(p, stems, 'changed', {'0001'})[0]
    doc = tmp_path / 'document.json'
    doc.write_text(json.dumps({'pages': [{'source_tiff': 'x/0001.tif', 'blocks': [{'unit_id': 'u1'}, {'unit_id': 'u2'}, {}]},
                                         {'source_tiff': 'x/0002.tif', 'blocks': [{'unit_id': 'u2'}]},
                                         {'source_tiff': 'x/0003.tif', 'blocks': [{'unit_id': 'u3'}]}]}))
    o = dict(total=3, send=0, ready=3, prompt=0, model=0, new=0, other=0, resumed=False)
    assert [r[:2] for r in G.text_rows(o, 2)] == [('Keep as they are', 3), ('May change', 'up to 2')] and G.text_rows(None) == []
    assert G.texts_on(doc, again) == 2 and G.texts_on(tmp_path / 'none.json', again) == 0
    for press, want in (('start_btn', True), ('cancel_btn', False)):
        d = G.WorkDialog(app, 'Start all stages?', 'Start', [('Scans: 5', rows), ('Nothing here', [])], ['A note.'])
        assert d.table.cells[0] == ('Read again', '2', '0001-0002') and len(d.table.cells) == 4
        getattr(d, press).invoke()
        assert d.result is want and not d.winfo_exists()


def test_rerun_ocr_correction_runs_stage_5_alone(app, monkeypatch):
    import sys
    import time
    import tkinter.messagebox as mb
    app.rerun_ocrfix()
    w = app.run_window
    assert w.mode == 'ocrfix' and w.TITLE == 'Apply to text' == app.screen_lbl.cget('text') and app.current == 'apply'
    assert w.settings_lbl.cget('text') == 'OCR correction: strict'
    app.run_pipeline()                                             # another screen; this one is kept
    assert app.run_window is not w and app.run_window.mode == 'pipeline'
    app.rerun_ocrfix()
    w = app.run_window
    done = []
    w.on_done = lambda: done.append(1)
    real = app.project.ocrfix_command()
    assert real[1].endswith('ocrfix.py') and '--edits' in real and '--decisions' in real
    monkeypatch.setattr(app.project, 'ocrfix_command', lambda: [sys.executable, '-c', 'import time; print("ocrfix: 3 units"); time.sleep(1)'])
    asked = []                                                     # it still runs while the other screen is looked at
    monkeypatch.setattr(mb, 'askyesno', lambda *a, **k: (asked.append(a), True)[1])
    w.unsaved = lambda: [7]
    w.start()
    assert asked and 'Page 7 has unsaved changes' in asked[0][1]
    app.run_pipeline()                                             # another screen can be looked at, but not started
    p = app.screens['pipeline']
    assert app.run_window is w and app.current == 'pipeline'
    p.start()
    assert p.run is None and 'Wait until the running OCR correction' in app.foot.text and app.foot.level == 'warn' and app.foot.busy
    p.start_all()
    assert p.run is None and app.why_not_change_blocks()
    t0 = time.time()
    while not done and time.time() - t0 < 20:
        app.update()
        time.sleep(0.02)
    assert done and 'ocrfix: 3 units' in w.log.get('1.0', 'end') and 'finished' in w.state


def test_rerun_ocr_correction_reports_switched_off(app, monkeypatch):
    import tkinter.messagebox as mb
    errors = []
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    app.rerun_ocrfix()
    w = app.run_window
    app.project.params['ocrfix'] = 'off'
    w.start()
    assert errors and 'switched off' in errors[0][1] and w.run is None
    app.project.params['ocrfix'] = 'strict'                      # leave the project as the other tests expect it
    app.project.save()


def test_translation_window_saves_settings_and_runs(app, monkeypatch):
    import json
    import sys
    import time
    import tkinter.messagebox as mb
    app.run_translation()
    w = app.run_window
    assert w.mode == 'translate' and app.current == 'translate' and app.steps['translate'].current
    w.settings_btn.invoke()
    d = app.screens['settings']
    tv = {k: v for (g, k), v in d.vars.items() if g == 'translation'}
    assert d.area == 'translation' and str(d.endpoint_entry.cget('state')) == 'disabled'          # claude-code: no endpoint
    assert str(d.no_think_btn.cget('state')) == 'disabled'
    tv['provider'].set('openai')
    assert str(d.endpoint_entry.cget('state')) == 'normal' and str(d.no_think_btn.cget('state')) == 'normal'
    assert 'LM Studio' in d.model_hint.cget('text')
    tv['provider'].set('claude-code')
    tv['model'].set('sonnet')
    w.v['pages'].set('1')
    errors, asked = [], []
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    monkeypatch.setattr(mb, 'askyesno', lambda *a, **k: (asked.append(a), True)[1])
    tv['retries'].set('x')
    asked3 = []
    monkeypatch.setattr(mb, 'askyesnocancel', lambda *a, **k: (asked3.append(a), True)[1])
    w.start()                                                         # the settings are not saved yet: asks to save them
    assert asked3 and errors and 'retries' in errors[-1][1] and w.run is None
    tv['retries'].set('1')
    w.v['pages'].set('3-1')
    w.start()
    assert 'backwards' in errors[-1][1] and w.run is None
    w.v['pages'].set('1')
    seen = {}
    real = app.project.translate_command

    def fake(pages=None, dry_run=False, force=False):
        seen['cmd'] = real(pages, dry_run, force)
        out = app.project.translations_file
        code = ('import json, pathlib; p = pathlib.Path(%r); p.parent.mkdir(parents=True, exist_ok=True); '
                'p.write_text(json.dumps({"units": {"u0001": {"pl": "Tekst", "flags": []}, '
                '"u0002": {"pl": "Inny", "flags": ["x"]}}})); print("translate: done")' % str(out))
        return [sys.executable, '-c', code]
    monkeypatch.setattr(app.project, 'translate_command', fake)
    done = []
    w.on_done = lambda: (app._pipeline_done(), done.append(1))
    w.start()
    saved = json.loads(app.project.file.read_text(encoding='utf-8'))['translation']
    assert saved['model'] == 'sonnet' and saved['retries'] == 1 and 'pages' not in saved   # pages are per run
    c = seen['cmd']
    assert c[c.index('--model') + 1] == 'sonnet' and c[c.index('--pages') + 1] == '1'
    t0 = time.time()
    while not done and time.time() - t0 < 20:
        app.update()
        time.sleep(0.02)
    for _ in range(50):                                              # the reload runs in a worker thread
        app.update()
        time.sleep(0.02)
    assert done and 'finished' in w.state
    app.show_screen('pages')
    assert app.foot.value('translated').startswith('2 of') and app.foot.value('flagged') == '1'
    app.project.translations_file.unlink()
    app.project.data['translation'] = dict(__import__('project').DEFAULT_TRANSLATION)
    app.project.save()


def test_translation_window_force_asks_for_the_whole_book(app, monkeypatch):
    import sys
    import tkinter.messagebox as mb
    app.run_translation()
    w = app.run_window
    w.v['force'].set(True)
    asked = []
    monkeypatch.setattr(app.project, 'translation_source_state', lambda: '')
    monkeypatch.setattr(w, '_ask_with_table', lambda *a: (asked.append(a), False)[1])
    w.start()                                                        # no pages: the whole book -> asked, declined
    (title, start, sections, notes), = asked
    assert (title, start) == ('Translate?', 'Translate') and w.run is None and notes == []
    assert sections[0][0].startswith('Texts') and [r[0] for r in sections[0][1]] == ['Translate again']
    assert w.table.cells[0][0] == 'Translate again'                  # and on the screen, before Start
    seen = {}
    monkeypatch.setattr(app.project, 'translate_command',
                        lambda pages=None, dry_run=False, force=False: (seen.update(pages=pages, force=force),
                                                                        [sys.executable, '-c', 'pass'])[1])
    asked.clear()
    w.v['pages'].set('2')
    assert w.table.cells == []
    w.start()                                                        # with pages: no question
    assert asked == [] and seen == {'pages': '2', 'force': True}
    w.stop()


def test_translation_window_warns_about_a_stale_corrected_copy(app, monkeypatch):
    import os
    import tkinter.messagebox as mb
    p = app.project
    corrected = p.files()['corrected']
    if not corrected.exists():
        return                                                       # the demo without symspellpy has no corrected copy
    p.edits_file.parent.mkdir(parents=True, exist_ok=True)
    had = p.edits_file.exists()
    if not had:
        p.edits_file.write_text('{"schema": "1.0", "units": {}}', encoding='utf-8')
    old = p.edits_file.stat().st_mtime
    t = corrected.stat().st_mtime
    os.utime(p.edits_file, (t + 10, t + 10))
    try:
        app.run_translation()
        w = app.run_window
        assert w.table.cells[0][0] == 'Older than your edits' and 'Apply to text' in w.table.cells[0][2]
        asked = []
        monkeypatch.setattr(w, '_ask_with_table', lambda *a: (asked.append(a), False)[1])
        w.start()
        assert asked and asked[0][2][0][0] == 'German text' and w.run is None
        d = _settings(app)
        d.vars['translation', 'source'].set('raw')
        assert d.apply() and w.table.cells[0][0] == 'Raw OCR text'
        d.vars['translation', 'source'].set('corrected')
        assert d.apply()
    finally:
        if had:
            os.utime(p.edits_file, (old, old))
        else:
            p.edits_file.unlink()


def test_run_window_rejects_bad_parameters(app, monkeypatch):
    import tkinter.messagebox as mb
    errors = []
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    app.run_pipeline()
    w = app.run_window
    app.project.params['scale'] = 'abc'                                # a damaged project.json
    try:
        w.start()
        assert errors and 'scale' in errors[0][1] and w.run is None
    finally:
        app.project.params['scale'] = 'auto'


def test_compose_marks_draws_every_class_and_reports_hits(app):
    from PIL import Image
    import gui_correction as gc
    ix = app.index
    n = app.rows[0]['page']
    img = Image.open(ix.image_path(n)).convert('RGB')
    marks = ix.page_marks(n)
    assert marks
    size = (img.width // 2, img.height // 2)
    out, hits = gc.compose_marks(img, size, marks)
    assert out.size == size and len(hits) == sum(len(m['where']) for m in marks)
    from PIL import ImageChops
    assert ImageChops.difference(out, img.resize(size)).getbbox() is not None     # something was drawn
    none, no_hits = gc.compose_marks(img, size, marks, show=set())
    assert no_hits == [] and none.size == size
    for (x1, y1, x2, y2, m) in hits:                                          # hits lie inside the image, in its pixels
        assert 0 <= x1 < x2 <= size[0] + 4 and 0 <= y1 < y2 <= size[1] + 4
    assert gc.describe_mark(marks[0])


def test_correction_window_draws_marks_and_hover_names_them(app):
    app.tree.selection_set(str(app.rows[0]['page']))
    app.open_correction()
    w = app.correction
    w.update()
    assert w._hits, 'marks were not drawn'
    x1, y1, x2, y2, m = w._hits[0]

    class E:
        x, y = (x1 + x2) // 2 + w._origin[0], (y1 + y2) // 2 + w._origin[1]
    w._hover(E)
    assert w.passing
    w.show['auto'].set(False)
    w._draw()
    assert all(h[4]['cls'] != 'auto' for h in w._hits)


def test_zoom_buttons_scale_the_page_and_fit_restores_it(app):
    app.tree.selection_set(str(app.rows[0]['page']))
    app.deiconify()
    app.open_correction()
    w = app.correction
    w.update()
    assert w.zoom is None
    fit = w._scale
    w.zoom_by(1.25)
    assert w.zoom == pytest.approx(fit * 1.25) and w._photo.width() == int(w._img.width * w.zoom)
    w.zoom_by(1 / 1.25)
    w.zoom_by(1 / 1.25)
    assert w._scale < fit
    w.set_zoom(100)                                           # clamped
    assert w.zoom == 6.0
    w.set_zoom(1.0)
    assert w._photo.width() == w._img.width and 'scrollregion' in w.canvas.keys()
    assert w.canvas.cget('scrollregion')
    w.update()
    x1, y1, x2, y2, m = w._hits[0]                            # hover still finds the mark when zoomed
    class E:
        x, y = int((x1 + x2) / 2 - w.canvas.canvasx(0)) + w._origin[0], int((y1 + y2) / 2 - w.canvas.canvasy(0)) + w._origin[1]
    w._hover(E)
    assert w.passing
    w.zoom_fit()
    assert w.zoom is None and app.foot.value('zoom').endswith('(fit)')


# ---------------------------------------------------------------- navigation and the editor
@pytest.fixture()
def edit_app(tmp_path):
    """A private demo project per test: saving writes review/unit_edits.json."""
    proj = gui_demo.make_demo(tmp_path / 'p')
    a = gui.MainWindow(str(proj.root))
    a.withdraw()
    pump(a, lambda: a.rows)
    yield a
    if a.winfo_exists():
        if a.correction:
            a.correction.destroy()                                 # nothing to ask when the test ends
        a.quit_app()


def _open(a, n):
    a.tree.selection_set(str(n))
    pump(a)
    a.open_correction()
    w = a.correction
    pump(a)
    return w


def _set_text(w, uid, new_text):
    """Change a unit's "text" in the editor the way a user would (through the JSON)."""
    d = json.loads(w.editor.get('1.0', 'end-1c'))
    next(u for u in d['units'] if u['unit_id'] == uid)['text'] = new_text
    w.editor.delete('1.0', 'end')
    w.editor.insert('1.0', json.dumps(d, ensure_ascii=False, indent=1))
    pump(w)


def test_prev_next_move_through_the_pages_in_one_window(edit_app):
    a = edit_app
    w = _open(a, 1)
    assert str(w.prev_btn.cget('state')) == 'disabled' and str(w.next_btn.cget('state')) == 'normal'
    w.go(1)
    assert w.page_no == 2
    assert w.head.cget('text').startswith('Page 2 of 3') and a._selected_page() == 2
    assert w._orig['page'] == 2 and '"page": 2' in w.editor.get('1.0', 'end-1c')
    w.go(1)
    assert w.page_no == 3 and str(w.next_btn.cget('state')) == 'disabled'
    w.go(1)                                                     # at the end: nothing happens
    assert w.page_no == 3
    w.go(-1)
    w.go(-1)
    assert w.page_no == 1 and str(w.prev_btn.cget('state')) == 'disabled'


def test_editing_a_unit_saves_an_edit_applies_it_and_marks_its_flags_as_reviewed(edit_app):
    a = edit_app
    w = _open(a, 1)
    before = next(r for r in a.rows if r['page'] == 1)
    assert before['uncertain'] + before['watch'] > 0
    uid = next(m['unit'] for m in w._marks if m['kind'] == 'flag')
    old = a.index.units[uid]['text']
    _set_text(w, uid, old + ' (geprüft)')
    assert w.dirty and 'Unsaved' in a.foot.text
    assert w.save() is True
    f = a.project.edits_file
    saved = json.loads(f.read_text(encoding='utf-8'))
    assert saved['units'][uid]['text'] == old + ' (geprüft)' and saved['units'][uid]['base']
    u = a.index.units[uid]
    assert u['text'] == old + ' (geprüft)' and u['ocr_edited'] and u['text_ocrfix'] == old
    assert not w.dirty and 'Saved 1 unit' in w.said
    after = next(r for r in a.rows if r['page'] == 1)
    assert after['uncertain'] + after['watch'] < before['uncertain'] + before['watch'] and after['human'] > before['human']
    assert all(m['cls'] == 'human' for m in w._marks if m['unit'] == uid and m['kind'] == 'flag')
    review = json.loads(w.editor.get('1.0', 'end-1c'))                 # the editor shows the saved state
    assert next(x for x in review['units'] if x['unit_id'] == uid)['edited'] is True
    a.messages.pop('pages', None)
    a.reload()                                                          # and the edit survives a reload from disk
    pump(a, lambda: a.messages.get('pages', ('',))[0] == '3 pages loaded.')
    assert a.index.units[uid]['text'] == old + ' (geprüft)'


def test_saving_back_to_the_pipeline_text_removes_the_edit(edit_app):
    a = edit_app
    w = _open(a, 1)
    uid = next(m['unit'] for m in w._marks if m['kind'] == 'flag')
    old = a.index.units[uid]['text']
    _set_text(w, uid, old + '!')
    assert w.save()
    _set_text(w, uid, old)
    assert w.save()
    assert json.loads(a.project.edits_file.read_text(encoding='utf-8'))['units'] == {}
    assert not a.index.units[uid].get('ocr_edited') and a.index.units[uid]['text'] == old


def test_a_forbidden_change_is_refused_and_nothing_is_written(edit_app):
    a = edit_app
    w = _open(a, 1)
    d = json.loads(w.editor.get('1.0', 'end-1c'))
    d['units'][0]['text_raw'] = 'changed'
    w.editor.delete('1.0', 'end')
    w.editor.insert('1.0', json.dumps(d))
    assert w.save() is False and 'text_raw' in w.said and not a.project.edits_file.exists()
    w.editor.delete('1.0', 'end')
    w.editor.insert('1.0', '{"units": [')
    assert w.save() is False and 'not valid JSON' in w.said
    w.revert()
    assert not w.dirty and json.loads(w.editor.get('1.0', 'end-1c'))['units']


def test_unsaved_changes_are_not_lost_silently(edit_app, monkeypatch):
    import tkinter.messagebox as mb
    a = edit_app
    w = _open(a, 1)
    uid = w._orig['units'][0]['unit_id']
    _set_text(w, uid, 'something else')
    answers = [None]                                          # Cancel
    monkeypatch.setattr(mb, 'askyesnocancel', lambda *x, **k: answers[0])
    w.go(1)
    assert w.page_no == 1 and w.dirty
    answers[0] = False                                        # Discard
    w.go(1)
    assert w.page_no == 2 and not a.project.edits_file.exists()
    _set_text(w, w._orig['units'][0]['unit_id'], 'again')
    answers[0] = True                                         # Save
    w.close()
    assert a.correction is None and a.project.edits_file.exists()
    w2 = _open(a, 1)
    _set_text(w2, w2._orig['units'][0]['unit_id'], 'third')
    answers[0] = None
    assert a._can_close_windows() is False and w2.winfo_exists()
    w2.revert()
    assert a._can_close_windows() is True


def test_clicking_a_mark_puts_the_cursor_on_its_word_in_the_text(edit_app):
    a = edit_app
    w = _open(a, 1)
    seen = 0
    for m in w._marks:
        if not m['where']:
            continue
        assert w.locate(m), m
        rng = w.editor.tag_ranges('locate')
        word = w.editor.get(rng[0], rng[1])
        want = json.dumps(m['after'] if m['kind'] in ('auto', 'human') and m.get('after') else m['token'], ensure_ascii=False)[1:-1]
        assert word == want, (m['kind'], word, want)
        seen += 1
    assert seen >= 5


def test_a_stale_edit_is_reported_and_not_applied(edit_app):
    a = edit_app
    f = a.project.edits_file
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({'schema': '1.0', 'units': {'u0001': {'base': 'deadbeef', 'text': 'x', 'edited': 'now'}}}))
    old = a.index.units['u0001']['text']
    a.reload()
    pump(a, lambda: 'Corrections set aside' in a.foot.text)
    assert a.stale_edits == ['u0001~stale'] and a.index.units['u0001']['text'] == old
    w = a.show_set_aside()
    w.withdraw()
    assert [w.tree.set(i, 'after') for i in w.tree.get_children()] == ['x']


def test_corrections_are_carried_over_when_the_scans_are_read_again(edit_app):
    """An edit and a decision made here; then the pipeline reads more words in that paragraph and writes a new document."""
    a = edit_app
    doc, which = a.project.load_document()
    f = a.project.files()['corrected' if which == 'corrected' else 'document']
    uid = max((u for u in doc['units'] if u['type'] == 'paragraph'), key=lambda u: len(u['text']))['unit_id']
    old = a.index.units[uid]['text']
    words = old.split(' ')
    k = len(words) // 2
    human = ' '.join(words[:k] + ['VON-HAND'] + words[k + 1:])
    a.commit_edits({uid: human})
    assert not list(a.project.review_dir.glob('*.before-*'))
    for u in doc['units']:
        if u['unit_id'] == uid:
            u['text'] = 'Neue Zeile davor. ' + u['text']
            u['text_raw'] = 'Neue Zeile davor. ' + u.get('text_raw', old)
            u['ocr_corrections'] = []
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    a.reload()
    pump(a, lambda: 'Carried over' in a.foot.text)
    assert 'the edits of 1 paragraph, ' in a.foot.text
    assert a.index.units[uid]['text'] == 'Neue Zeile davor. ' + human and a.stale_edits == []
    saved = json.loads(a.project.edits_file.read_text(encoding='utf-8'))['units']
    assert list(saved) == [uid] and saved[uid]['text'] == 'Neue Zeile davor. ' + human
    assert len(list(a.project.review_dir.glob('unit_edits.json.before-*'))) == 1      # the file as it was
    a.reload()
    pump(a, lambda: a.foot.text.endswith('pages loaded.'))
    assert a.index.units[uid]['text'] == 'Neue Zeile davor. ' + human


def test_run_window_offers_to_redo_scans_read_by_an_older_version(edit_app):
    import spreads
    a = edit_app
    stages = a.project.book_dir() / 'stages'
    for s in ('demo_0001', 'demo_0002'):
        (stages / s / 's3').mkdir(parents=True, exist_ok=True)
        (stages / s / 's3' / 'page_structure_stage3.json').write_text('{}')
    spreads.stamp_reading(stages / 'demo_0002')
    a.run_pipeline()
    w = a.run_window
    assert w.outdated == {'demo_0001': 'version'} and w.what.get() == 'resume'
    q = w.question                                                 # asked at once
    assert '1 finished scan was read by an older version' in q.winfo_children()[0].winfo_children()[0].cget('text')
    q.cancel_btn.invoke()                                          # back to the run window, nothing chosen
    assert not q.winfo_exists() and w.winfo_exists() and w.what.get() == 'resume' and w.run is None
    w.destroy()
    a.run_pipeline()
    w = a.run_window
    w.question.redo_btn.invoke()                                   # selects the scans, starts nothing
    assert not w.question.winfo_exists() and w.what.get() == 'changed' and w.run is None
    assert w.changed_lbl.cget('text') == 'demo_0001' and 'carried over' in w.warn.cget('text')
    cmd = w._prepare()[0]
    assert cmd[cmd.index('--redo') + 1] == 'demo_0001' and '--resume' in cmd
    w.what.set('resume')
    w._warn()
    assert '--redo' not in w._prepare()[0] and 'older version of Versio: demo_0001' in w.warn.cget('text')
    w.destroy()
    spreads.stamp_reading(stages / 'demo_0001')
    a.run_pipeline()
    w = a.run_window
    assert not w.outdated and w.question is None and w.changed_lbl.cget('text').startswith('none')
    assert str(w.changed_btn.cget('state')) == 'disabled'
    w._set_running(True)
    w._set_running(False)                                          # not switched on by the end of a run
    assert str(w.changed_btn.cget('state')) == 'disabled'
    w.destroy()


def test_the_question_about_an_older_version_can_be_switched_off(edit_app):
    import gui
    import spreads
    a = edit_app
    stages = a.project.book_dir() / 'stages'
    (stages / 'demo_0001' / 's3').mkdir(parents=True, exist_ok=True)
    (stages / 'demo_0001' / 's3' / 'page_structure_stage3.json').write_text('{}')
    a.run_pipeline()
    w = a.run_window
    w.question.never_btn.invoke()
    assert not w.question.winfo_exists() and w.what.get() == 'resume' and w.run is None
    w.destroy()
    a._remember(a.project.root)                                    # opening a project keeps the answer, and it keeps the list
    d = json.loads(gui.RECENT_FILE.read_text(encoding='utf-8'))
    assert d['ask_outdated'] is False and str(a.project.root) in d['recent']
    a.run_pipeline()
    w = a.run_window
    assert w.question is None and list(w.outdated) == ['demo_0001']      # still offered and listed in the window
    w.changed_btn.invoke()
    assert w.redo_spec() == (['demo_0001'], None)
    spreads.stamp_reading(stages / 'demo_0001')                    # as after the run
    w._warn()
    assert w.changed == [] and w.what.get() == 'resume'
    w.destroy()


def test_changed_pages_are_those_of_an_older_version_and_with_new_settings(edit_app, monkeypatch):
    import spreads
    a = edit_app
    monkeypatch.setattr(spreads, 'outdated_why', lambda book, stems: {'demo_0002': 'data'})
    monkeypatch.setattr(type(a.project), 'scans_to_redo', lambda self: ['demo_0001'])
    a.run_pipeline()
    w = a.run_window
    w.question.cancel_btn.invoke()
    assert w.changed_lbl.cget('text') == 'demo_0001-demo_0002'
    w.changed_btn.invoke()
    text = w.warn.cget('text')
    assert 'Redo 2 spreads (demo_0001-demo_0002)' in text and 'Settings changed: demo_0001.' in text
    a.project.data['scans'] = {'demo_0002': {'leave_out': True}}   # not in the book: nothing to read again
    w._warn()
    assert w.changed == ['demo_0001']
    w.destroy()


def test_scans_whose_captions_were_missed_are_offered_with_the_reason(edit_app, monkeypatch):
    import spreads
    a = edit_app
    monkeypatch.setattr(spreads, 'outdated_why', lambda book, stems: {'demo_0002': 'caption'})
    a.run_pipeline()
    w = a.run_window
    said = [c.cget('text') for f in w.question.winfo_children() for c in f.winfo_children() if c.winfo_class() == 'TLabel']
    assert said[0] == '1 finished scan was read before the program looked again for the captions it missed.'
    w.question.redo_btn.invoke()
    assert w.what.get() == 'changed' and 'A picture has no caption, and this version looks for it again: demo_0002.' in w.warn.cget('text')
    w.destroy()


def test_text_that_can_be_copied(app):
    from gui_widgets import CopyText
    top = tk.Toplevel(app)
    top.geometry('300x300')
    t = CopyText(top, text='pages 0001-0004')
    t.pack(fill='x')
    pump(app, lambda: t.winfo_width() > 200)
    assert t.cget('text') == 'pages 0001-0004' and str(t.cget('state')) == 'disabled' and int(t.cget('height')) == 1
    t.tag_add('sel', '1.6', 'end-1c')
    t.configure(text='pages 0001-0004')                            # shown again: the selection stays
    t.event_generate('<<Copy>>')
    assert app.clipboard_get() == '0001-0004'
    t.configure(text='a longer text ' * 20)
    pump(app)
    assert int(t.cget('height')) > 3
    top.destroy()


def test_an_image_finalised_in_another_thread_is_parked_not_freed_there(app):
    import threading
    import gui_widgets as gw
    from PIL import Image
    p = gw.SafePhoto(Image.new('RGB', (4, 4)), master=app)
    name = str(p)
    t = threading.Thread(target=lambda: gw.SafePhoto.__del__(p))
    t.start()
    t.join()
    assert p in gw._PENDING_IMAGES and name in app.tk.call('image', 'names')       # no Tk call was made from the thread
    gw.release_pending_images()
    assert not gw._PENDING_IMAGES and name not in app.tk.call('image', 'names')


def test_find_in_the_editor_highlights_counts_and_cycles(edit_app):
    a = edit_app
    w = _open(a, 1)
    text = w.editor.get('1.0', 'end-1c')
    want = text.lower().count('portal')
    assert want >= 2
    w.find_var.set('PORTAL')                                         # case-insensitive
    pump(w)
    assert len(w._matches) == want and w.find_count.cget('text') == '1 of %d' % want
    assert len(w.editor.tag_ranges('found')) == 2 * want and len(w.editor.tag_ranges('current')) == 2
    first = w.editor.index('insert')
    for k in range(2, want + 1):
        w.find_next(1)
        assert w.find_count.cget('text') == '%d of %d' % (k, want)
    w.find_next(1)                                                   # wraps around
    assert w.find_count.cget('text') == '1 of %d' % want and w.editor.index('insert') == first
    w.find_next(-1)
    assert w.find_count.cget('text') == '%d of %d' % (want, want)
    assert w.editor.get('insert', 'insert+6c').lower() == 'portal'
    w.find_var.set('no such word anywhere')
    assert w.find_count.cget('text') == 'no match' and not w.editor.tag_ranges('found')
    w.find_var.set('')
    assert w.find_count.cget('text') == ''


def test_find_still_works_after_the_text_was_edited_and_after_a_page_change(edit_app):
    a = edit_app
    w = _open(a, 1)
    w.find_var.set('portal')
    pump(w)
    n = len(w._matches)
    w.editor.insert('1.0', 'portal portal ')                          # typing adds matches before the cursor
    w.find_next(1)
    assert len(w._matches) == n + 2
    w.revert()                                                       # (unsaved typing would ask before leaving the page)
    assert len(w._matches) == n
    w.go(1)                                                          # a new page refills the editor: highlights follow
    pump(w)
    assert len(w._matches) == w.editor.get('1.0', 'end-1c').lower().count('portal')


# ---------------------------------------------------------------- decisions about flags
def _open_flag(w):
    return next(m for m in w._marks if m['kind'] == 'flag' and m['where'])


def test_accept_a_flag_as_it_is_turns_it_green_and_writes_the_decision(edit_app):
    a = edit_app
    w = _open(a, 1)
    m = _open_flag(w)
    before = next(r for r in a.rows if r['page'] == 1)
    labels = [i[0] for i in w.menu_for(m) if i]
    assert 'Accept as it is' in labels and any(l.startswith('Accept') and 'everywhere' in l for l in labels)
    assert dict(i for i in w.menu_for(m) if i)['Accept as it is']() is True
    f = a.project.decisions_file
    assert json.loads(f.read_text(encoding='utf-8'))['resolutions'] == {m['key']: '='}
    assert list(json.loads(f.read_text(encoding='utf-8'))['bases']) == [m['key']]       # tied to the unit's OCR text
    mm = next(x for x in w._marks if x['key'] == m['key'])
    assert mm['cls'] == 'human' and mm['decision'] == 'accepted'
    after = next(r for r in a.rows if r['page'] == 1)
    assert after['human'] == before['human'] + 1 and after['uncertain'] + after['watch'] == before['uncertain'] + before['watch'] - 1
    assert 'accepted as it is' in w.said and 'ocr_decisions.json' in w.said
    assert 'you decided' in gui_describe(mm)
    a.messages.pop('pages', None)
    a.reload()
    pump(a, lambda: a.messages.get('pages', ('',))[0] == '3 pages loaded.')
    assert next(x for x in a.index.page_marks(1) if x['key'] == m['key'])['cls'] == 'human'


def gui_describe(m):
    import gui_correction as gc
    return gc.describe_mark(m)


def test_replace_with_a_candidate_and_undo(edit_app):
    a = edit_app
    w = _open(a, 1)
    m = next(x for x in w._marks if x['kind'] == 'flag' and x['candidates'] and x['where'])
    items = dict(i for i in w.menu_for(m) if i)
    cand = m['candidates'][0]
    assert items['Replace with „%s”' % cand]() is True
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'][m['key']] == cand
    mm = next(x for x in w._marks if x['key'] == m['key'])
    assert mm['decision'] == 'replaced:%s' % cand and 'replace with %s' % cand in gui_describe(mm)
    undo = dict(i for i in w.menu_for(mm) if i)
    assert list(undo) == ['Find in the text', 'Undo my decision']        # a decided flag offers undo, not a second decision
    undo['Undo my decision']()
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions'] == {}
    assert next(x for x in w._marks if x['key'] == m['key'])['cls'] != 'human'


def test_accept_a_word_everywhere_covers_every_occurrence(edit_app):
    a = edit_app
    w = _open(a, 1)
    m = _open_flag(w)
    same = [x for x in a.index.page_marks(1) if x['kind'] == 'flag' and x['token'].lower() == m['token'].lower()]
    w.accept_everywhere(m, True)
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['accepted_words'] == [m['token']]
    assert all(x['decision'] == 'word accepted' and x['cls'] == 'human' for x in a.index.page_marks(1) if x['token'].lower() == m['token'].lower()) and same
    mm = next(x for x in w._marks if x['key'] == m['key'])
    assert 'Undo my decision' in [i[0] for i in w.menu_for(mm) if i]
    w.accept_everywhere(mm, False)
    assert json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['accepted_words'] == []


def test_accept_all_watch_words_on_a_page_and_confirm_for_uncertain(edit_app, monkeypatch):
    import tkinter.messagebox as mb
    a = edit_app
    w = _open(a, 2)
    watch = {m['key'] for m in w._marks if m['kind'] == 'flag' and m['cls'] == 'watch'}
    unc = {m['key'] for m in w._marks if m['kind'] == 'flag' and m['cls'] == 'uncertain'}
    assert watch and unc
    assert w.accept_page(('watch',)) is True
    assert set(json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions']) == watch
    asked = []
    monkeypatch.setattr(mb, 'askyesno', lambda *x, **k: asked.append(x) or False)
    assert w.accept_page(('uncertain', 'watch')) is False and asked        # asked, declined: nothing changed
    assert set(json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions']) == watch
    monkeypatch.setattr(mb, 'askyesno', lambda *x, **k: True)
    assert w.accept_page(('uncertain', 'watch')) is True
    assert set(json.loads(a.project.decisions_file.read_text(encoding='utf-8'))['resolutions']) == watch | unc
    assert w.accept_page(('uncertain', 'watch')) is False                   # nothing left open
    row = next(r for r in a.rows if r['page'] == 2)
    assert row['uncertain'] == 0 and row['watch'] == 0


def test_a_broken_decisions_file_is_reported_not_ignored(edit_app):
    a = edit_app
    a.project.decisions_file.parent.mkdir(parents=True, exist_ok=True)
    a.project.decisions_file.write_text('{broken')
    a.reload()
    pump(a, lambda: 'Cannot load' in a.foot.text)


def test_caption_dialog_rereads_and_applies_into_the_review_json(app, monkeypatch):
    import caption_tools
    import gui_correction
    page = next(r['page'] for r in app.rows
                if any(u.get('role') == 'caption' for u in app.index.page_review(r['page'])['units']))
    app.tree.selection_set(str(page))
    app.open_correction()
    w = app.correction
    w.update()
    monkeypatch.setattr(caption_tools, 'read_again', lambda img, box, lang, ocr=None, turn=None: ('37 PITSCHEN OS, PORTAL', 91.0))
    w.open_captions()
    dlg = [c for c in w.winfo_children() if isinstance(c, gui_correction.CaptionDialog)][0]
    dlg.update()
    assert dlg.listbox.size() >= 1 and dlg._photo is not None
    dlg.read_again()
    assert dlg.text.get('1.0', 'end-1c') == '37 PITSCHEN OS, PORTAL'
    uid = dlg.caps[0]['unit_id']
    dlg.apply()
    assert w.dirty
    units = {u['unit_id']: u for u in json.loads(w.editor.get('1.0', 'end-1c'))['units']}
    assert units[uid]['text'] == '37 PITSCHEN OS, PORTAL'
    w.editor.edit_modified(False)                      # not saved: closing the app must not ask about it


def test_the_app_icon_is_set(app):
    assert gui.ICON.is_file()
    assert getattr(app, '_app_icon', None) is not None and app._app_icon.width() == 512


def test_glossary_window_lists_layers_and_decides_candidates(app):
    import glossary_harvest as H
    import glossary_store as GS
    GS.add_project(app.project.root, {'de': 'Pitschen', 'pl': 'Byczyna (ten tom)', 'kind': 'place'})
    H.write_candidates(app.project.candidates_file, [
        {'de': 'Kalkau', 'pl': 'Kałków', 'kind': 'place', 'count': 2, 'alternatives': [], 'units': ['u1']},
        {'de': 'Portal', 'pl': 'portal', 'kind': 'term', 'count': 1, 'alternatives': [], 'units': ['u2']}])
    app.open_glossary()
    w = app.screens['glossary']
    w.update()
    layers = [w.rows[int(i)]['_layer'] for i in w.tree.get_children()]
    assert layers[0] == 'project' and 'central' in layers
    assert len(w.ctree.get_children()) == 2
    w.ctree.selection_set('0')
    w.decide('central')
    w.ctree.selection_set('0')
    w.decide('reject')
    assert not w.cands and any(r['de'] == 'Kalkau' and r['_layer'] == 'central' for r in w.rows)
    assert ('portal', 'term') in GS.rejected()
    app.open_glossary()
    assert app.screens['glossary'] is w


def test_run_window_redoes_chosen_spreads(app, monkeypatch):
    """What to process: a third choice keeps finished spreads but redoes the ones in the field; the selected page's
    scan is suggested; Choose... fills the field; a typo is reported before anything runs."""
    import gui_run
    app.tree.selection_set('2')                                    # page 2 comes from demo_0001.tif
    pump(app)
    app.run_pipeline()
    w = app.run_window
    assert w.redo.get() == 'demo_0001' and w.what.get() == 'resume'   # suggested, not chosen
    w.what.set('redo')
    w._warn()
    assert 'Redo 1 spread (demo_0001)' in w.warn.cget('text')
    cmd, line = w._prepare()
    assert cmd[cmd.index('--redo') + 1] == 'demo_0001' and '--resume' in cmd
    w.redo.set('demo_0001, 0007')
    assert 'no scan matches 0007' in w.warn.cget('text')
    errs = []
    monkeypatch.setattr(gui_run.messagebox, 'showerror', lambda title, msg, **k: errs.append(msg))
    assert w._prepare() is None and 'no scan matches 0007' in errs[-1]

    class Chooser:                                                 # the checklist, answered at once
        def __init__(self, master, stems, states, pre, many):
            assert stems == ['demo_0001', 'demo_0002'] and set(pre) == set()     # the field held a typo
            assert all(s in ('done', 'incomplete', 'new') for s in states)
            self.result = ['demo_0001', 'demo_0002']
    monkeypatch.setattr(gui_run, 'SpreadChooser', Chooser)
    monkeypatch.setattr(w, 'wait_window', lambda d: None)
    w.choose_spreads()
    assert w.redo.get() == 'demo_0001-demo_0002' and w.what.get() == 'redo'
    assert 'Redo 2 spreads' in w.warn.cget('text')
    w.what.set('resume')
    w._warn()
    assert w.warn.cget('text') == '' and '--redo' not in w._prepare()[0]
    w.destroy()


def test_run_window_says_how_many_new_pages_it_processes(edit_app, monkeypatch):
    """Scans added to the folder are counted below the first choice, in the words of the project: spreads, or pages."""
    a = edit_app
    stages = a.project.book_dir() / 'stages'
    (stages / 'demo_0001' / 's3').mkdir(parents=True, exist_ok=True)
    (stages / 'demo_0001' / 's3' / 'page_structure_stage3.json').write_text('{}')
    import spreads
    spreads.stamp_reading(stages / 'demo_0001')
    a.run_pipeline()
    w = a.run_window
    names = lambda: [w.choice[k].cget('text') for k in ('resume', 'changed', 'redo')]
    assert names() == ['Process new spreads', 'Redo changed spreads', 'Redo chosen spreads:'] and w.what.get() == 'resume'
    assert w.new_lbl.cget('text') == '1 spread to process: demo_0002' and 'Finished spreads are kept' in w.new_note.cget('text')
    w.redo.set('demo_0001')
    w.what.set('redo')
    w._warn()
    assert 'Redo 1 spread (demo_0001)' in w.warn.cget('text') and 'did not finish it: demo_0002.' in w.warn.cget('text')
    monkeypatch.setattr(spreads, '_in_document', lambda *a: {'demo_0001'})      # demo_0002 is not in the book yet
    w._warn()
    assert 'New, and left for later: demo_0002.' in w.warn.cget('text') and '--only-redo' in w._prepare()[0]
    a.project.params['layout'] = 'page'                            # changed in the settings while the screen is there
    w.what.set('resume')
    w._warn()
    assert names() == ['Process new pages', 'Redo changed pages', 'Redo chosen pages:']
    assert w.new_lbl.cget('text') == '1 page to process: demo_0002' and 'spread' not in w.changed_lbl.cget('text') + w.new_note.cget('text')
    a.project.data['scans'] = {'demo_0002': {'leave_out': True}}   # not in the book: nothing to process
    w._warn()
    assert w.new_lbl.cget('text') == 'none: every page is finished'
    w.destroy()


def test_spread_chooser_lists_scans_with_their_state(app):
    import gui_run
    d = gui_run.SpreadChooser(app, ['0009', '0010'], ['done', 'new'], ['0010'])
    pump(app)
    assert d.tree.item('0009', 'values')[0] == 'done' and d.tree.selection() == ('0010',)
    d.tree.selection_add('0009')
    d.ok()
    assert d.result == ['0009', '0010']


def test_about_window(tmp_path):
    import version
    app = gui.MainWindow()
    app.withdraw()
    try:
        app.show_about()
        w = app._about
        pump(app)
        assert w.winfo_exists() and w.title() == 'About Versio'
        assert version.__version__ in w.details and 'Python' in w.details
        app.show_about()                     # a second call raises the same window
        assert app._about is w
        assert app.title() == 'Versio %s' % version.__version__
    finally:
        app.destroy()


def _fresh(tmp_path, demo_dir):
    proj = Project.create(tmp_path / 'fresh', 'fresh', demo_dir / 'scans')
    a = gui.MainWindow(str(proj.root))
    a.withdraw()
    pump(a, lambda: a.tree.get_children())
    return a


def test_scan_settings_before_the_first_run(tmp_path, demo_dir):
    a = _fresh(tmp_path, demo_dir)
    try:
        a.tree.selection_set(a.tree.get_children()[1])
        a.open_row()                                               # what a double click does
        w = a.screens['scans']
        assert w.selected() == ['demo_0002'] and w.v_layout.get() == 'as the project (spread)'
        w.v_layout.set('single page')
        w.layout_box.event_generate('<<ComboboxSelected>>')
        assert list(w.picture_box.cget('values')) == ['no: read the text', 'yes, the whole scan']      # no halves
        w.v_picture.set('yes, the whole scan')
        w.picture_box.event_generate('<<ComboboxSelected>>')
        w.v_tilt['P'].set('1,3')                                   # typed, not confirmed with Return
        assert a.project.scans == {}                               # nothing is stored before Save
        w.save_btn.invoke()
        assert w.winfo_exists() and not w.unsaved()
        assert Project.load(a.project.root).scans == {'demo_0002': {'layout': 'page', 'picture': 'all', 'straighten': {'P': 1.3}}}
        assert 'single page, picture, straightened 1.3°' in a.tree.item(a.tree.get_children()[1], 'values')[2]
    finally:
        a.quit_app()


def test_scan_settings_of_several_scans_and_bad_values(tmp_path, demo_dir, monkeypatch):
    import gui_scans
    said = []
    monkeypatch.setattr(gui_scans.messagebox, 'showerror', lambda *x, **k: said.append(x[1]))
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        w.v_tilt['L'].set('steep')
        w.save_btn.invoke()
        assert w.winfo_exists() and 'number of degrees' in w.said
        w.v_tilt['L'].set('')
        w.tree.selection_set(['demo_0001', 'demo_0002'])
        pump(a, lambda: w.head.cget('text') == '2 scans')
        w.out_box.invoke()
        assert w.scans == {s: {'leave_out': True} for s in ('demo_0001', 'demo_0002')}
        w.save_btn.invoke()
        assert w.winfo_exists() and 'Every scan is left out' in said[0]
        w.tree.selection_set(['demo_0001'])
        pump(a, lambda: w.head.cget('text') == 'demo_0001')
        w.reset_btn.invoke()
        w.tree.selection_set(['demo_0001', 'demo_0002'])
        pump(a, lambda: w.head.cget('text') == '2 scans')
        assert w.scans == {'demo_0002': {'leave_out': True}} and w.v_out.get() is False
        w.destroy()
        assert a.project.scans == {}                               # Cancel
    finally:
        a.quit_app()


def test_a_line_drawn_on_the_preview_measures_the_tilt(tmp_path, demo_dir):
    from types import SimpleNamespace as E
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        pump(a, lambda: w._shown and w._geo)
        side, x, y, wd, h = w._geo[1]
        assert side == 'R'
        w._press(E(x=x + 10, y=y + 50))
        w._release(E(x=x + 12, y=y + 50))                          # a click measures nothing
        assert w.scans == {}
        for want in (2.86, 5.72):                                  # the second line is drawn on the straightened page
            w._press(E(x=x + 110, y=y + 55))
            w._release(E(x=x + 10, y=y + 50))                      # drawn from right to left
            assert abs(w.scans['demo_0001']['straighten']['R'] - want) < 0.02
        assert w.v_tilt['R'].get() == '5.72'
        w.destroy()
    finally:
        a.quit_app()


def test_run_window_says_what_the_scan_settings_change(edit_app):
    import spreads
    a = edit_app
    stages = a.project.book_dir() / 'stages'
    for s in ('demo_0001', 'demo_0002'):
        (stages / s / 's3').mkdir(parents=True, exist_ok=True)
        (stages / s / 's3' / 'page_structure_stage3.json').write_text('{}')
        spreads.stamp_reading(stages / s)
    a.project.set_scans({'demo_0001': {'picture': 'left'}, 'demo_0002': {'leave_out': True}})
    a.run_pipeline()
    w = a.run_window
    text = w.warn.cget('text')
    assert 'settings changed: 0001' in text or 'settings changed: demo_0001' in text
    assert 'Left out of the book: demo_0002' in text
    w.destroy()
    a.tree.selection_set('3')                                      # a page of the second scan
    a.open_scans()
    assert a.screens['scans'].selected() == ['demo_0002']
    a.screens['scans'].destroy()


def test_areas_are_marked_on_the_preview(tmp_path, demo_dir, monkeypatch):
    from types import SimpleNamespace as E
    import areas
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        pump(a, lambda: w._shown and w._geo)

        def drag(x1, y1, x2, y2, side=0):
            _, x, y, wd, h = w._geo[side]
            z = lambda v, o, c: v + o - c(0)
            w._press(E(x=z(x1 * wd, x, w.canvas.canvasx), y=z(y1 * h, y, w.canvas.canvasy)))
            w._release(E(x=z(x2 * wd, x, w.canvas.canvasx), y=z(y2 * h, y, w.canvas.canvasy)))
        got = lambda: (w.scans.get('demo_0001') or {}).get('areas') or []
        w.mode_btns['text'].invoke()
        drag(.1, .1, .5, .2)
        drag(.1, .5, .5, .6)
        w.mode_btns['picture'].invoke()
        drag(.2, .7, .9, .9, side=1)                               # on the right page
        assert [x['kind'] for x in got()] == ['text', 'text', 'picture'] and got()[2]['box'][0] > w._shown[2]
        assert w.area_lbl.cget('text') == 'Area 3 of 3: picture' and str(w.read_btn.cget('state')) == str(w.turn_box.cget('state')) == 'disabled'
        drag(.3, .15, .7, .55)                                     # over both text areas: they stay, holes in the picture
        assert [x['kind'] for x in got()] == ['text', 'text', 'picture', 'picture'] and 'older' not in w.read_lbl.cget('text')
        drag(.4, .3, .4, .3)
        assert w.area_lbl.cget('text') == 'Area 4 of 4: picture'
        drag(.4, .18, .4, .18)                                     # the text on the picture, not the picture
        assert w.area_lbl.cget('text') == 'Area 1 of 4: text'
        w.mode_btns['text'].invoke()
        drag(.05, .05, .55, .65)                                   # crosses both text areas
        assert [x['kind'] for x in got()] == ['picture', 'picture', 'text'] and '2 older areas' in w.read_lbl.cget('text')
        w.undo_btn.invoke()
        w.undo_btn.invoke()
        assert [x['kind'] for x in got()] == ['text', 'text', 'picture']
        drag(.3, .15, .3, .15)                                     # a click selects
        assert w.area_lbl.cget('text') == 'Area 1 of 3: text'
        w.v_role.set('heading')
        w.role_box.event_generate('<<ComboboxSelected>>')
        assert got()[0]['role'] == 'heading'
        w.v_turn.set('runs up')                                    # its direction
        w.turn_box.event_generate('<<ComboboxSelected>>')
        assert got()[0]['turn'] == 'up' and got()[0]['role'] == 'heading'
        w.v_turn.set('runs: auto')
        w.turn_box.event_generate('<<ComboboxSelected>>')
        assert 'turn' not in got()[0]
        w.v_face.set('Antiqua')                                    # the font it is read in
        w.face_box.event_generate('<<ComboboxSelected>>')
        assert got()[0]['face'] == 'antiqua' and got()[0]['role'] == 'heading'
        monkeypatch.setattr(areas, 'read_now', lambda path, area, *x: [{'text': 'Das Portal', 'confidence': 91.0}])
        w.read_btn.invoke()
        pump(a, lambda: 'Das Portal' in w.read_lbl.cget('text'))
        w.del_btn.invoke()
        assert len(got()) == 2
        w.zoomer.zoom_by(1.5)                                             # the same place, whatever the zoom and the tilt
        w._change('straighten', {'L': 2.0})
        w._refresh()
        w.mode_btns['text'].invoke()
        n = len(got())
        drag(.6, .1, .8, .2)
        assert len(got()) == n + 1
        side, x1, y1, x2, y2 = w._to_screen(got()[-1]['box'])
        _, x, y, wd, h = w._geo[0]
        assert side == 'L' and max(abs(x1 - x - .6 * wd), abs(y1 - y - .1 * h), abs(x2 - x - .8 * wd)) < 2
        w.save_btn.invoke()
        assert len(Project.load(a.project.root).scans['demo_0001']['areas']) == 3
    finally:
        a.quit_app()


def test_scan_settings_ask_before_changes_are_lost(tmp_path, demo_dir, monkeypatch):
    import gui_scans
    asked, answer = [], [None]
    monkeypatch.setattr(gui_scans.messagebox, 'askyesnocancel', lambda title, msg, **k: (asked.append(title), answer[0])[1])
    a = _fresh(tmp_path, demo_dir)
    stored = lambda: Project.load(a.project.root).scans
    area = {'kind': 'text', 'box': [.1, .1, .3, .2]}

    def window():
        a.open_scans()
        pump(a, lambda: a.screens['scans']._shown)
        return a.screens['scans']
    try:
        w = window()
        w._set_areas([area])
        w._undo_area()                                             # back to what is stored: nothing to ask
        assert w.close() and not asked
        w = window()
        w._set_areas([area])
        assert w.close() is False and w.winfo_exists() and stored() == {}                 # Cancel: stay
        assert not a._can_close_windows() and w.winfo_exists()                            # quitting asks, too
        answer[0] = False
        assert w.close() and not w.winfo_exists() and stored() == {}                      # No: discarded
        answer[0] = True
        w = window()
        w.v_tilt['L'].set('steep')                                 # cannot be saved: the window stays
        assert w.close() is False and 'number of degrees' in w.said
        w._set_areas([area])
        w.v_tilt['L'].set('1.5')                                   # typed, not confirmed
        assert w.close() and stored() == {'demo_0001': {'straighten': {'L': 1.5}, 'areas': [area]}}
        n = len(asked)
        assert window().close() and len(asked) == n

        a.run_pipeline()
        r = a.run_window
        w = window()
        assert r._prepare() and len(asked) == n                    # open, but nothing to save
        w._set_areas([])
        answer[0] = None
        assert r._prepare() is None and asked[n:] == ['Unsaved scan settings']
        answer[0] = False
        assert r._prepare() and 'areas' in stored()['demo_0001']
        answer[0] = True
        assert r._prepare() and stored() == {'demo_0001': {'straighten': {'L': 1.5}}}
        assert w.winfo_exists() and not w.unsaved()
    finally:
        answer[0] = False
        a.quit_app()


def test_claude_suggests_the_areas_of_a_scan(tmp_path, demo_dir, monkeypatch):
    import gui_scans
    asked, calls, reply = [], [], {}
    monkeypatch.setattr(gui_scans.messagebox, 'askyesno', lambda title, msg, **k: (asked.append(msg), len(asked) > 1)[1])

    def suggest(img, tilt, model, timeout):
        calls.append(tilt)
        if 'error' in reply:
            raise RuntimeError(reply['error'])
        return reply['L' if len(calls) % 2 else 'R'] if tilt != 1.5 else reply['R']
    monkeypatch.setattr(gui_scans.claude_areas, 'suggest', suggest)
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        assert str(w.claude_btn.cget('state')) == 'disabled'
        pump(a, lambda: w._shown and w._geo)

        def press():
            w.claude_btn.invoke()
            assert str(w.claude_btn.cget('state')) == 'disabled'
            pump(a, lambda: not w._asking)
        same = {'page': 'text', 'tilt': 2.0, 'areas': [{'kind': 'text', 'role': 'heading', 'box': [.4, .45, .6, .55]},
                                                       {'kind': 'picture', 'box': [.1, .7, .2, .8]}]}
        reply.update(L=same, R=same)
        press()
        s = w.scans['demo_0001']
        fold = w._shown[2]
        assert s['straighten'] == {'L': 2.0, 'R': 2.0} and [x['kind'] for x in s['areas']] == ['text', 'picture'] * 2
        x1, y1, x2, y2 = s['areas'][0]['box']                        # in the middle of the page a tilt moves nothing
        assert abs(x1 - .4 * fold) < .001 and abs(x2 - .6 * fold) < .001 and abs(y1 - .45) < .001 and abs(y2 - .55) < .001
        assert s['areas'][2]['box'][0] > fold and s['areas'][1]['box'][1] != .7
        side, bx1, by1, *_ = w._to_screen(s['areas'][1]['box'])       # on the straightened page it is where Claude saw it
        _, gx, gy, gw, gh = w._geo[0]
        assert side == 'L' and abs((bx1 - gx) / gw - .1) < .003 and abs((by1 - gy) / gh - .7) < .003
        assert '2 text and 2 picture areas' in w.read_lbl.cget('text') and 'left page straightened by 2' in w.read_lbl.cget('text')
        assert a.project.scans == {} and w.unsaved()
        w.claude_btn.invoke()                                        # there are areas: asked, declined
        assert '4 marked areas' in asked[0] and not w._asking
        w.undo_btn.invoke()                                          # one step takes back the tilt and the areas
        assert 'demo_0001' not in w.scans

        w._change('straighten', {'L': 1.5})                          # a value set by hand is passed on and stays
        w._refresh()
        reply['R'] = {'page': 'contents', 'tilt': None, 'areas': []}
        calls.clear()
        press()
        both = {'straighten': {'L': 1.5}, 'page_type': {'L': 'contents', 'R': 'contents'}}
        assert sorted(calls, key=str) == [1.5, None] and w.scans['demo_0001'] == both
        assert 'page type: contents' in w.read_lbl.cget('text') and '0 text' not in w.read_lbl.cget('text')
        w.v_type['L'].set('text')                                    # set by hand: it stays, whatever Claude says
        w.type_boxes['L'].event_generate('<<ComboboxSelected>>')
        press()
        assert w.scans['demo_0001']['page_type'] == {'L': 'text', 'R': 'contents'} and 'as set' in w.read_lbl.cget('text')
        w._change('page_type', {})
        reply['error'] = 'not logged in'
        press()
        assert 'did not work: not logged in' in w.read_lbl.cget('text')
        del reply['error']
        w.claude_btn.invoke()
        w._change('straighten', {'L': 1.0})                          # changed while Claude looks
        pump(a, lambda: not w._asking)
        assert w.scans['demo_0001'] == {'straighten': {'L': 1.0}} and 'dropped' in w.read_lbl.cget('text')
        w.v_out.set(True)
        w._set_out()
        assert str(w.claude_btn.cget('state')) == 'disabled'
    finally:
        w._saved = w.scans                                           # nothing to ask when the test ends
        a.quit_app()


@pytest.mark.parametrize('name', ['scans', 'correct'])
def test_all_buttons_of_a_screen_are_in_sight(edit_app, name):
    from tkinter import ttk
    a = edit_app
    a.deiconify()
    getattr(a, {'scans': 'open_scans', 'correct': 'open_correction'}[name])()
    w = a.screens[name]

    def all_of(x):
        return [x] + [y for c in x.winfo_children() for y in all_of(c)]
    for size in ((1280, 740), a.minsize()):                          # as opened, and the smallest
        a.geometry('%dx%d' % size)
        pump(a, lambda: (a.winfo_width(), a.winfo_height()) == size)
        t = time.time() + .5
        pump(a, lambda: time.time() > t)
        for b in all_of(w):
            if isinstance(b, (ttk.Button, ttk.Radiobutton, ttk.Checkbutton, ttk.Combobox, ttk.Entry)) and b.winfo_ismapped():
                x, right = b.winfo_rootx() - w.winfo_rootx(), w.winfo_width()
                if name == 'scans' and str(b).startswith(str(w.side.inner)):
                    right = w.side.canvas.winfo_rootx() + w.side.canvas.winfo_width() - w.winfo_rootx()     # the panel's own edge
                name_ = '%s at %s' % (b.cget('text') if 'text' in b.keys() else b, size)
                assert b.winfo_width() >= b.winfo_reqwidth() and 0 <= x <= right - b.winfo_width(), name_
        left = (w.mode_btns['text'] if name == 'scans' else w.prev_btn)
        assert left.winfo_ismapped() and w.save_btn.winfo_ismapped()
        if name == 'scans':
            assert len([b for b in w.tools.winfo_children() if b.winfo_ismapped()]) == 6                   # three tools, three for the zoom


def test_strong_markings_colour_the_blocks_by_kind(tmp_path, demo_dir):
    from gui_widgets import FOUND_COLORS
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        pump(a, lambda: w._shown and w._geo)
        stem = w._shown[0]
        w._found[stem] = [{'kind': 'text', 'type': 'paragraph', 'id': 'p1-reg-1', 'marked': False, 'box': [.05, .1, .3, .2]},
                          {'kind': 'text', 'type': 'paragraph', 'id': 'p1-reg-2', 'marked': False, 'box': [.05, .3, .3, .4]},
                          {'kind': 'picture', 'type': 'illustration', 'id': 'p1-reg-3', 'marked': False, 'box': [.05, .5, .3, .7]}]
        w._final = {(stem, 'p1-reg-2'): {'kind': 'text', 'role': 'paragraph', 'translation_status': 'exclude'}}
        look = lambda: [(w.canvas.itemcget(i, 'outline'), w.canvas.itemcget(i, 'dash')) for i in w.canvas.find_withtag('found')]
        w._draw()
        assert all(dash for _c, dash in look()) and len(look()) == 3 and not w.legend.winfo_manager()
        w.strong_box.invoke()
        assert look() == [(FOUND_COLORS[k], '') for k in ('text', 'out', 'picture')]
        assert w.legend.winfo_manager() and a.remembered('strong_blocks') is True
        w.v_found.set(False)                                         # nothing found is shown: no legend, no tick to set
        w._found_changed()
        assert not look() and not w.legend.winfo_manager() and str(w.strong_box.cget('state')) == 'disabled'
        w.close()
        a.open_scans()
        assert a.screens['scans'].v_strong.get() and a.screens['scans'].legend.winfo_manager()       # as it was left
    finally:
        a.quit_app()


def test_page_type_decides_what_can_be_marked(tmp_path, demo_dir, capsys):
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        pump(a, lambda: w._shown and w._geo)

        def choose(side, text):
            w.v_type[side].set(text)
            w.type_boxes[side].event_generate('<<ComboboxSelected>>')
        choose('R', 'contents')
        assert w.scans['demo_0001'] == {'page_type': {'R': 'contents'}}
        fold = w._shown[2]
        w._set_areas([{'kind': 'text', 'box': [.05, .1, fold - .05, .2]}, {'kind': 'text', 'box': [fold + .05, .1, .9, .2]}], 0)
        assert 'caption' in w.role_box.cget('values') and 'entry' not in w.role_box.cget('values')
        w._area = 1
        w._fill_area()
        assert 'entry' in w.role_box.cget('values') and 'caption' not in w.role_box.cget('values')
        w.v_role.set('entry')
        w.role_box.event_generate('<<ComboboxSelected>>')
        assert w._areas()[1]['role'] == 'entry' and str(w.face_box.cget('state')) == 'disabled'
        w.mode_btns['text'].invoke()
        assert 'one entry' in w.read_lbl.cget('text')
        choose('R', 'automatic')
        assert 'page_type' not in w.scans['demo_0001']
        w._change('picture', 'right')
        w._refresh()
        assert str(w.type_boxes['R'].cget('state')) == 'disabled' and str(w.type_boxes['L'].cget('state')) == 'readonly'
        assert 'Traceback' not in capsys.readouterr().err            # the window drew itself before it knew the selection (0.92)
    finally:
        w._saved = w.scans
        a.quit_app()


def test_a_found_block_is_selected_and_changed(tmp_path, demo_dir):
    from types import SimpleNamespace as E
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        pump(a, lambda: w._shown and w._geo)
        text = {'kind': 'text', 'type': 'heading', 'id': 'p1-reg-1', 'marked': False, 'turn': '', 'size': (1000, 1000), 'box': [.1, .2, .3, .3],
                'lines': ['Ein Titel'], 'confidence': 91.0}
        pic = dict(text, kind='picture', type='illustration', id='p1-reg-2', box=[.05, .1, .4, .6], lines=[], confidence=None)
        w._found['demo_0001'], w._final = [pic, text], {}
        w._refresh()

        def click(fx, fy):
            _, x1, y1, x2, y2 = w._to_screen([fx - .01, fy - .01, fx + .01, fy + .01])
            e = E(x=(x1 + x2) / 2, y=(y1 + y2) / 2)
            w._press(e)
            w._release(e)
        state = lambda box: str(box.cget('state'))
        assert state(w.invalid_box) == 'disabled'
        click(.2, .25)                                               # the text, not the picture around it
        assert w._block is text and w.v_role.get() == 'heading' and '91%' in w.area_lbl.cget('text') and 'Ein Titel' in w.read_lbl.cget('text')
        assert 'demo_0001' not in w.scans                            # looking changes nothing
        w._change('straighten', {'R': -1.0})
        w._change('page_type', {'R': 'text'})
        w.v_invalid.set(True)
        w._set_invalid()
        (one,) = w._areas()
        assert one['invalid'] and one['found'] and one['kind'] == 'text' and state(w.role_box) == 'disabled' and w._blocks() == [pic]
        assert w.scans['demo_0001']['straighten'] == {'R': -1.0} and w.tree.item('demo_0001', 'values')[0].startswith('straightened R -1')
        assert w.tree.item('demo_0001', 'values')[0].endswith(', 1 inv')             # the other settings stay, and are shown
        assert any(f.key == 'invalid' and f.value == 1 for f in w.figures())
        w.v_invalid.set(False)
        w._set_invalid()
        assert not w._areas() and w._blocks() == [pic, text]         # found as before
        click(.2, .25)
        w.v_face.set('Fraktur')
        w._set_face()
        assert [(x['role'], x['face'], x.get('invalid')) for x in w._areas()] == [('heading', 'fraktur', None)]
        w.v_invalid.set(True)
        w._set_invalid()
        w.v_invalid.set(False)
        w._set_invalid()
        assert w._areas()[0]['face'] == 'fraktur' and 'invalid' not in w._areas()[0]      # its settings are back
        click(.07, .5)
        assert w._block is pic and w.v_role.get() == 'picture' and state(w.turn_box) == 'disabled'
        w.v_role.set('caption')
        w._set_role()
        assert w._areas()[-1]['kind'] == 'text' and w._areas()[-1]['role'] == 'caption'
        for _ in range(9):
            w._undo_area()
        assert not w._areas()
        w._found['demo_0001'] = [dict(text, type='contents_entry')]
        click(.2, .25)
        assert w.v_role.get() == 'entry'
        w.v_role.set('heading')
        w._set_role()
        assert w.scans['demo_0001']['page_type'] == {'L': 'contents', 'R': 'text'}
        w.v_found.set(False)
        w._found_changed()
        assert w._blocks() == []
    finally:
        w._saved = w.scans
        a.quit_app()


def test_scan_settings_prev_and_next(tmp_path, demo_dir):
    a = _fresh(tmp_path, demo_dir)
    try:
        a.open_scans()
        w = a.screens['scans']
        states = lambda: (str(w.prev_btn.cget('state')), str(w.next_btn.cget('state')))
        assert states() == ('disabled', 'normal') and w.pos_lbl.cget('text') == 'scan 1 of 2'
        pump(a, lambda: 'demo_0002' in w._cache)                   # loaded ahead
        assert w._shown[0] == 'demo_0001'
        w.mode_btns['text'].invoke()
        w.v_tilt['L'].set('steep')
        w.next_btn.invoke()
        assert w.selected() == ['demo_0001'] and 'number of degrees' in w.said
        w.v_tilt['L'].set('1.5')
        w.next_btn.invoke()
        pump(a)
        assert w.selected() == ['demo_0002'] and w._shown[0] == 'demo_0002' and states() == ('normal', 'disabled')
        assert w.scans == {'demo_0001': {'straighten': {'L': 1.5}}} and w.v_mode.get() == 'text'
        w.go(1)                                                    # at the end: nothing happens
        w.go(-1)
        assert w.selected() == ['demo_0001'] and w.v_tilt['L'].get() == '1.5'
        w.destroy()
    finally:
        a.quit_app()


def test_the_icon_has_a_stopwatch_while_something_runs(app, monkeypatch):
    import threading
    import tkinter as tk
    from gui_widgets import run_async, show_busy
    shown = []
    monkeypatch.setattr(app, 'iconphoto', lambda default, img: shown.append(app._app_icons.index(img)))
    one, two = [True], [True]
    w = tk.Toplevel(app)
    w.withdraw()
    show_busy(w, lambda: one[0])
    show_busy(app, lambda: two[0])
    w.destroy()                                                     # its window is closed: the job is still watched
    one[0] = False
    end = time.time() + 1
    pump(app, lambda: time.time() > end)
    assert shown == [1]                                             # until the last job ends
    two[0] = False
    pump(app, lambda: shown == [1, 0])
    go = threading.Event()
    done = []
    run_async(app, lambda: None, lambda r, e: done.append(1))
    pump(app, lambda: done)
    run_async(app, go.wait, lambda r, e: None)                      # as opening the render window does
    assert shown == [1, 0]                                          # short work does not change the icon
    pump(app, lambda: shown == [1, 0, 1])
    go.set()
    pump(app, lambda: shown == [1, 0, 1, 0])


def test_a_run_shows_on_the_icon_and_a_failed_one_ends_it(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app, 'iconphoto', lambda default, img: shown.append(app._app_icons.index(img)))
    import sys
    from gui_run import ProcessScreen
    w = ProcessScreen(app.stage, app, app.project)
    w._prepare = lambda: ([sys.executable, '-c', 'raise SystemExit(3)'], 'x')
    w.start()
    assert shown == [1]
    pump(app, lambda: shown == [1, 0])
    pump(app, lambda: 'FAILED (exit 3)' in w.state)
    w.destroy()


def test_the_icon_keeps_its_size_in_the_mac_app(app, monkeypatch):
    monkeypatch.setenv('VERSIO_APP', '1')
    from PIL import ImageTk
    im = ImageTk.getimage(gui._icon_image(app, gui.ICON_BUSY))
    assert im.size == (512, 512) and im.getpixel((45, 256))[3] == 0 and im.getpixel((56, 256))[3] == 255     # 100 of 1024 px free


def test_the_bar_at_the_left_shows_how_the_steps_stand(app):
    from gui_rail import count_in
    assert list(app.rail.buttons) == ['projects', 'pages', *(k for k, _t in gui.workflow.TITLES), 'scans', 'glossary', 'settings']
    assert app.rail.buttons['pages'].current and app.rail.icons is not None                 # the font with the icons is there
    steps = list(app.steps.values())
    assert app.steps['translate'].note and [t._step for t in steps].count('todo') == 1
    b = app.steps['pipeline']
    for state, note, mark in (('done', '21 scans', 'tick'), ('todo', '3 scans to redo', '3'), ('todo', '107 scans to redo', '99+'),
                              ('todo', 'new corrections', 'dot'), ('', '33 uncertain', '33'), ('wait', 'after step 3', ''), ('', '', '')):
        b.show(state, note)
        assert b.mark() == mark, (state, note)
    b.turn(30)
    assert b.mark() == 'run'
    b.turn(None)
    assert count_in('none uncertain') == count_in('0 texts') == ''


def test_the_icon_of_a_running_step_turns(app, monkeypatch):
    w, _calls, done = _all_stages(app, monkeypatch, 'import time; time.sleep(30)')
    w.start_all()
    assert app._running_step() == 'pipeline'
    pump(app, lambda: app.steps['pipeline'].mark() == 'run')
    w.stage = 1
    assert app._running_step() == 'apply'
    w.stage = 2
    assert app._running_step() == 'translate'
    w.stage = 0
    w.stop()
    pump(app, lambda: done and all(b.mark() != 'run' for b in app.steps.values()))


def test_an_icon_tells_its_name_and_state(app):
    b = app.steps['correct']
    b._point(True)
    pump(app, lambda: app.rail._hint is not None)
    assert [w.cget('text') for w in app.rail._hint.winfo_children()] == ['Correct words\u2026', b.note]
    b._point(False)
    assert app.rail._hint is None


def test_the_page_itself_is_shown_first(app):
    assert app._current_key() == 'page' and not app.json_bar.winfo_manager()
    app.tree.selection_set('2')
    pump(app, lambda: app.picture._have and app.picture._img is not None)
    assert app.picture._have[0] == str(app.index.image_path(2)) and app.picture._marks == app.index.page_marks(2)
    app.find_in_json()                                                  # Cmd+F: the first JSON tab with its search
    pump(app)
    assert app._current_key() == 'model' and app.json_bar.winfo_manager() == 'pack'
    app.nb.select(0)
    pump(app)
    assert not app.json_bar.winfo_manager()


def test_the_correct_words_step_opens_a_page_with_uncertain_words(app):
    app.select_page(1)
    pump(app)
    app.steps['correct'].invoke()
    want = 1 if next(r for r in app.rows if r['page'] == 1)['uncertain'] else next(r['page'] for r in app.rows if r['uncertain'])
    assert app.correction.page_no == want
    app.close_project()
    assert all(t.state == 'disabled' and not t.note for t in app.steps.values())


def test_the_foot_shows_the_figures_of_the_book(app):
    f = app.foot
    pump(app, lambda: f.value('data') == gui.human_bytes(app.project.data_bytes()))     # measured again after loading
    assert f.value('files') == '2' and f.value('text') == 'OCR corrected' and f.value('folder') and f.text == '3 pages loaded.'
    app.geometry('1020x540')
    app.deiconify()
    pump(app, lambda: app.winfo_width() == 1020 and f.hidden)
    for c in (f.top, f.row):                                                # nothing is cut off, the rest is counted
        assert all(c.bbox(i)[2] <= c.winfo_width() for i in c.find_all() if 'ground' not in c.gettags(i))
    drawn = [f.top.itemcget(i, 'text') for i in f.top.find_withtag('value')]
    assert drawn[0] == '3' and len(drawn) + f.hidden == len([x for x in f.facts if not x.more]) and f.value('folder') not in drawn
    f.open_panel()                                                          # what a click opens: all of it, to be copied
    text = f._list.get('1.0', 'end')
    assert f.value('folder') in text and f.value('root') in text and '3 pages loaded.' in text
    app.show_screen('pages')
    assert f._panel is None
    app.withdraw()
    app.close_project()
    assert [x.key for x in f.facts] == ['version'] and f.text.startswith('No project open')


def right_click(monkeypatch, widget, x=5):
    """-> {label: what it would copy} of the menu a right click opens (None: no menu).  The real clipboard is left alone."""
    import gui_widgets as gw
    copied, menus = [], []
    monkeypatch.setattr(gw, 'copy_to_clipboard', lambda _w, text: copied.append(text))
    monkeypatch.setattr(tk.Menu, 'tk_popup', lambda m, *_a: menus.append(m))
    widget.update_idletasks()
    widget.event_generate('<Button-2>' if gw.MAC else '<Button-3>', x=x, y=5)
    if not menus:
        return None
    m = menus[0]
    for k in range(m.index('end') + 1):
        m.invoke(k)
    return dict(zip([m.entrycget(k, 'label') for k in range(m.index('end') + 1)], copied))


def test_a_right_click_copies_what_the_foot_says(app, monkeypatch):
    f = app.foot
    app.deiconify()
    pump(app, lambda: f.row.winfo_width() > 100)
    long = 'A long message ' * 40 + 'to its end'
    app.status(long, 'warn')
    got = right_click(monkeypatch, f.row)
    assert got['Copy message'] == long and f.row.itemcget('text', 'text') != long          # all of it, though it is cut off
    every = got['Copy everything']
    assert long in every and f.value('folder') in every and '3 pages loaded.' in every
    left, right, fact = f._places[1]
    got = right_click(monkeypatch, f.top, (left + right) // 2)
    assert str(fact.value) in got.values() and got['Copy everything'] == every
    assert list(right_click(monkeypatch, f.top, 2)) == ['Copy everything']                  # beside the figures
    assert f._panel is None
    f.open_panel()
    pump(app, lambda: f._list.winfo_width() > 100)
    assert list(right_click(monkeypatch, f._list)) == ['Copy everything']
    f._list.tag_add('sel', '1.0', '1.4')
    assert right_click(monkeypatch, f._list)['Copy'] == f._list.get('1.0', '1.4')
    f.close_panel()
    app.withdraw()


def test_the_foot_colours_problems_and_shows_the_next_step(app):
    import gui_widgets as gw
    f = app.foot
    app.deiconify()
    pump(app, lambda: f.row.winfo_width() > 100)
    fill = lambda tag: f.row.itemcget(tag, 'fill')
    app.status('Something odd', 'warn')
    assert fill('text') == gw.STATUS_COLORS['warn'] and f.row.find_withtag('dot') and fill('ground') == gw.FOOT_BG == f.top.itemcget('ground', 'fill')
    app.status('It failed', 'fail')
    assert fill('text') == gw.STATUS_COLORS['fail'] and fill('ground') == gw.TINT_ATTENTION
    app.status('A long message ' * 40)
    assert f.row.itemcget('text', 'text').endswith('\u2026') and f.text.endswith('message ') and fill('text') == gw.FG
    n = app._next
    assert f.next[0].startswith(n.title.rstrip('\u2026')) and n.note in f.next[0]
    assert [m[2] for m in list(f.history)[-3:]] == ['warn', 'fail', None]
    app.withdraw()


def test_a_run_is_followed_in_the_foot_of_every_screen(app, monkeypatch):
    code = ("import time, sys\n"
            "for t in ('[   0.1s] wrap    [1/4] a: x', '[   0.2s] wrap    === stage 2 ===', '[   0.3s] wrap    WARNING: odd'):\n"
            "    print(t, flush=True)\n"
            "while True: time.sleep(.1)")
    w, _calls, done = _all_stages(app, monkeypatch, code)
    w.start()
    pump(app, lambda: w.progress and w.progress.warnings, timeout=20)
    app.refresh_foot()
    f = app.foot
    assert f.busy and 0 < f.share < 0.25 and 'a: reading the text' in f.text and f.value('scan') == '1 of 4' and f.value('warnings') == '1'
    assert 'warn' in w.log.tag_names(w.log.search('WARNING', 'end', backwards=True))
    app.show_screen('pages')
    app.messages.pop('pages', None)
    app.refresh_foot()
    assert 'Run pipeline: a' in f.text and f.value('pages') == '3' and f.busy
    app.status('Saved')                                                     # a new message is seen first
    assert f.text == 'Saved' and f.busy
    app.deiconify()
    pump(app, lambda: f.logo.at and f._wheel)                               # wheel and logo move
    app.withdraw()
    w.stop()
    pump(app, lambda: done and not f.busy and f.logo.at is None, timeout=20)
    app.show_screen('pipeline')
    assert f.level == 'warn' and f.text.startswith('Run pipeline: stopped after')


def test_the_screens_are_in_the_window_and_keep_their_state(app):
    app.run_translation()
    t = app.screens['translate']
    t.v['pages'].set('2')
    app.open_glossary()
    assert app.current == 'glossary' and app.screens['glossary'].winfo_manager() == 'pack' and not t.winfo_manager()
    assert app.rail.buttons['glossary'].current and not app.body.winfo_manager()
    app.run_translation(harvest=True)
    assert app.screens['translate'] is t and t.v['pages'].get() == '2' and t.v['harvest'].get() and app.current == 'translate'
    app.rail.buttons['pages'].invoke()
    assert app.current == 'pages' and app.body.winfo_manager() == 'pack' and app.screen_lbl.cget('text') == 'Pages'
    app.open_settings('reading')
    app.screens['settings'].vars['params', 'scale'].set('3')
    assert app.foot.level == 'warn' and 'Not saved yet: Reading' in app.foot.text and app.foot.value('unsaved') == '1 area'
    app.screens['settings'].revert()
    assert app.foot.text == 'All settings are saved'
    app.close_project()
    assert app.screens == {} and app.current == 'pages'


def test_closing_asks_while_something_runs(app, monkeypatch):
    import tkinter.messagebox as mb
    w, _calls, _done = _all_stages(app, monkeypatch, 'import time; time.sleep(30)')
    w.start()
    answers, asked = [False, True], []
    monkeypatch.setattr(mb, 'askyesno', lambda *a, **k: (asked.append(a), answers.pop(0))[1])
    app.close_project()
    assert app.project and w.winfo_exists() and w.running() and 'Stop the pipeline?' in asked[0][1]
    run = w.run
    app.close_project()
    assert app.project is None and not answers
    t = time.time()
    while run.running and time.time() - t < 10:
        time.sleep(.05)
    assert not run.running


def test_a_screen_that_is_too_low_is_scrolled():
    from gui_widgets import ScrollFrame
    top = tk.Tk()
    try:
        top.geometry('300x200')
        f = ScrollFrame(top)
        f.pack(fill='both', expand=True)
        box = tk.Frame(f.inner, height=100, width=50)
        box.pack()
        pump(top, lambda: f.canvas.winfo_width() > 200)
        assert not f.bar.winfo_manager()
        box.configure(height=600)
        pump(top, lambda: f.bar.winfo_manager() == 'pack' and f.canvas.yview()[1] < 0.5)
        box.configure(height=100)
        pump(top, lambda: not f.bar.winfo_manager())
    finally:
        top.destroy()


def test_shorten_middle():
    from gui_widgets import shorten_middle
    assert shorten_middle('abc', 3, len) == 'abc'
    assert shorten_middle('abcdefghij', 7, len) == 'a\u2026fghij'
    assert shorten_middle('abcdefghij', 0, len) == '\u2026'


def test_the_translation_prompt_is_edited_for_the_project(app, monkeypatch):
    import tkinter.messagebox as mb
    p = app.project
    answers = []
    monkeypatch.setattr(mb, 'askyesnocancel', lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(p, 'translated_otherwise', lambda: 5 if p.prompt_mark() else 0)
    monkeypatch.setattr(p, 'translation_notes', lambda raw=False: ['5 texts: another prompt'] if p.prompt_mark() else [])
    monkeypatch.setattr(p, 'translation_outlook', lambda raw=False: dict(total=9, send=5, ready=4, prompt=5, model=0, new=0, other=0, resumed=True))
    monkeypatch.setattr(p, 'translation_source_state', lambda: '')
    app.run_translation()
    run = app.run_window
    assert 'the default prompt' in run.settings_lbl.cget('text') and run.table.cells == []
    d = _settings(app, 'prompt')
    w = d.prompt
    try:
        assert w.text('prompt') == p.default_prompt('prompt') and not d.dirty_areas() and str(d.apply_btn.cget('state')) == 'disabled'
        w.texts['prompt'].insert('1.0', 'Upper Silesia. ')
        w.edited()
        assert d.dirty_areas() == ['prompt'] and 'Not saved' in w.note.cget('text')
        answers.append(None)
        assert not app._can_close_windows() and d.winfo_exists()              # Cancel: stay
        answers.append(None)
        run.start()                                                            # a run asks, too
        assert run.run is None and not answers
        d.apply_btn.invoke()
        assert p.prompt_text('prompt').startswith('Upper Silesia. ') and '5 texts' in w.note.cget('text')
        assert "book's own" in run.settings_lbl.cget('text') and run.table.cells[0] == ('Translate again', '5', 'last translated with another prompt')
        assert 'goes on from there' in run.table.notes
        asked = []
        monkeypatch.setattr(run, '_ask_with_table', lambda *a: asked.append(a))
        run.start()                                                            # the whole book: asks, here refused
        assert run.run is None and asked[-1][2][0][0] == 'Texts: 9'
        w.to_default()
        assert w.dirty
        answers.append(True)
        assert d.close() and not d.winfo_exists() and not p.prompt_file('prompt').exists()
        assert 'the default prompt' in run.settings_lbl.cget('text')
    finally:
        p.save_prompt('prompt', p.default_prompt('prompt'))


def test_every_setting_of_the_book_has_one_place(app):
    """The settings window has all settings of project.json (except those of single scans), each once."""
    from project import DEFAULT_PARAMS, DEFAULT_RENDER, DEFAULT_TRANSLATION
    import gui_settings
    d = _settings(app)
    assert {k for g, k in d.vars if g == 'params'} == set(DEFAULT_PARAMS)
    assert {k for g, k in d.vars if g == 'translation'} == set(DEFAULT_TRANSLATION)
    assert {k for g, k in d.vars if g == 'render'} == set(DEFAULT_RENDER)
    assert not d.dirty_areas() and not d.changes('render')                   # as stored: nothing is changed
    assert set(d.where.values()) | {'prompt'} == {k for k, _name, _cost in gui_settings.AREAS}
    app.open_settings('page')
    assert app.screens['settings'] is d and d.area == 'page'                      # one screen


def test_an_area_of_the_settings_shown_again_draws_itself(app):
    """Tk on the Mac does not tell widgets that were hidden to draw themselves: the panel stayed empty."""
    d = _settings(app, 'page')
    app.deiconify()                                                           # nothing is drawn in a hidden window
    pump(app, lambda: d.panels['page'].winfo_ismapped())
    d.show('project')
    pump(app, lambda: not d.panels['page'].winfo_ismapped())
    drawn, inside, todo = set(), [], [d.panels['page']]
    while todo:
        w = todo.pop()
        inside.append(w)
        todo += w.winfo_children()
        w.bind('<Expose>', lambda e: drawn.add(e.widget), add='+')
    d.show('page')
    pump(app, lambda: drawn >= set(inside), timeout=5)                        # the ones in a box in the panel, too


def test_how_a_full_page_is_fitted_is_chosen_in_its_own_area(app):
    d = _settings(app, 'fit')
    assert d.vars['render', 'fitting'].get() == 'both'
    d.vars['render', 'fitting'].set('overflow')
    assert d.dirty_areas() == ['fit']
    d.apply()
    assert app.project.render_settings['fitting'] == 'overflow' and not d.dirty_areas()


def test_settings_that_are_not_saved_are_marked_and_asked_about(app, monkeypatch):
    import tkinter.messagebox as mb
    p = app.project
    before = p.file.read_text(encoding='utf-8')
    d = _settings(app, 'reading')
    d.vars['params', 'ocr_scale'].set('3')
    d.vars['render', 'output_dpi'].set('400')
    assert d.dirty_areas() == ['reading', 'page'] and d.list.item('page', 'text').endswith('•') and not d.list.item('fonts', 'text').endswith('•')
    answers = []
    monkeypatch.setattr(mb, 'askyesno', lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(mb, 'askyesnocancel', lambda *a, **k: answers.pop(0))
    answers.append(False)
    d.revert()                                                                # another area has changes, too: asks
    assert d.dirty_areas() == ['reading', 'page'] and not answers
    answers.append(True)
    d.revert()
    assert not d.dirty_areas() and p.file.read_text(encoding='utf-8') == before
    d.vars['render', 'output_dpi'].set('400')
    app.run_pipeline()                                                        # does not use this one: no question
    assert app.run_window._check_settings('params')
    scale = p.params['scale']
    d.vars['params', 'scale'].set('2.25')
    answers.append(None)
    assert not app.run_window._check_settings('params') and p.params['scale'] == scale
    answers.append(False)
    assert app.run_window._check_settings('params') and p.params['scale'] == scale
    answers.append(False)
    assert d.close() and not d.winfo_exists() and p.file.read_text(encoding='utf-8') == before


def test_settings_of_a_running_stage_are_not_changed_under_it(app, monkeypatch):
    import sys
    import tkinter.messagebox as mb
    errors = []
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    monkeypatch.setattr(app.project, 'ocrfix_command', lambda: [sys.executable, '-c', 'import time; time.sleep(30)'])
    app.rerun_ocrfix()
    w = app.run_window
    w.start()
    assert w.run is not None and w.run.running
    d = _settings(app)
    d.vars['params', 'ocrfix'].set('aggressive')
    assert not d.apply() and 'is running' in errors[-1][1] and app.project.params['ocrfix'] == 'strict' and d.area == 'ocrfix'
    d.vars['params', 'ocrfix'].set('strict')
    d.vars['render', 'output_dpi'].set('301')
    assert d.apply() and app.project.render_settings['output_dpi'] == 301     # the pages are another matter
    d.vars['render', 'output_dpi'].set('300')
    assert d.apply()
    w.stop()
    pump(app, lambda: not w.run.running)


def test_the_programs_own_settings(app, monkeypatch, tmp_path):
    import glossary_store as GS
    monkeypatch.delenv('VERSIO_GLOSSARY', raising=False)
    monkeypatch.setenv('VERSIO_CONFIG', str(tmp_path / 'config.json'))
    d = _settings(app, 'program')
    v = d.vars['program', 'ask_outdated']
    assert v.get() is True
    app._dont_ask_outdated()                                                  # "Don't ask again" in the question
    assert v.get() is False and not d.dirty_areas()
    v.set(True)
    assert d.dirty_areas() == ['program'] and d.apply() and app.remembered('ask_outdated') is True
    new = tmp_path / 'glossary'
    monkeypatch.setattr('tkinter.filedialog.askdirectory', lambda **k: str(new))
    d.change_glossary_dir()
    assert GS.central_dir() == new.resolve() and new.name in d.central_lbl.cget('text')


def test_every_area_fits_the_smallest_window(app):
    d = _settings(app)
    app.deiconify()
    app.geometry('1020x540')
    pump(app, lambda: app.winfo_width() == 1020)
    for k, p in d.panels.items():
        d.show(k)
        pump(app, lambda: p.winfo_ismapped() and d.scroll.canvas.winfo_height() > 100)
        app.update_idletasks()
        assert p.winfo_reqwidth() <= d.scroll.canvas.winfo_width(), (k, p.winfo_reqwidth(), d.scroll.canvas.winfo_width())
        assert p.winfo_reqheight() <= d.scroll.canvas.winfo_height() or d.scroll.bar.winfo_manager(), k       # higher: it is scrolled
        assert d.apply_btn.winfo_rooty() + d.apply_btn.winfo_height() <= app.foot.winfo_rooty()


def test_the_program_comes_to_the_front_when_it_starts(monkeypatch):
    """main() asks for it once the window is there; a window made by a test does not."""
    got = []
    monkeypatch.setattr(gui.gui_macos, 'to_front', lambda w, *a: got.append(w))
    monkeypatch.setattr(gui.MainWindow, 'mainloop', lambda w: (pump(w, lambda: got), w.destroy()))
    gui.main([])
    assert len(got) == 1 and isinstance(got[0], gui.MainWindow)
