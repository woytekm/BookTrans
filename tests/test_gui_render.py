"""The render window under a display: builds, lays out the demo, navigates, selects blocks, applies adjustments and
settings, runs a full render.  Skipped without tkinter or a display."""
import json
from pathlib import Path
import sys
import time
from unittest import mock

import pytest

tk = pytest.importorskip('tkinter')
pytest.importorskip('PIL.ImageTk')

try:
    _probe = tk.Tk()
    _probe.destroy()
except tk.TclError as e:
    pytest.skip('no display for Tk: %s' % e, allow_module_level=True)

import gui        # noqa: E402
import gui_demo   # noqa: E402


def pump(app, until=None, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if until is None or until():
            return
        time.sleep(0.01)
    if until is not None:
        raise AssertionError('timed out waiting for the GUI')


@pytest.fixture(autouse=True)
def _no_real_home(monkeypatch, tmp_path):
    monkeypatch.setattr(gui, 'RECENT_FILE', tmp_path / 'recent.json')


@pytest.fixture()
def win(tmp_path):
    gui_demo.make_demo(tmp_path / 'p', translate=True)
    app = gui.MainWindow(str(tmp_path / 'p'))
    app.withdraw()
    pump(app, lambda: app.rows)
    app.open_render()
    w = app.render_window
    w.withdraw()
    w.geometry('1400x900')
    pump(app, lambda: w._photo is not None and not w._busy)
    yield app, w
    if app.winfo_exists():
        app.quit_app()


def test_window_lays_out_and_lists_the_pages(win):
    app, w = win
    assert app.render_window is w and str(app.steps["render"].state) == 'normal'
    assert w.tree.get_children() == ('0', '1', '2')
    vals = w.tree.item('1', 'values')
    assert vals[0] == '2' and vals[2] == '5/5'
    assert 'Laid out 3 pages' in w.status_lbl.cget('text')
    assert [p[0] for p in w._panels] == ['original', 'rebuilt']
    app.open_render()
    assert app.render_window is w                                        # one window per project


def test_navigation_views_and_zoom(win):
    app, w = win
    w.go(1)
    pump(app, lambda: w.pi == 1 and w._photo is not None)
    assert w.tree.selection() == ('1',) and 'Page 2' in w.head.cget('text')
    w.view.set('rebuilt')
    w.redraw()
    pump(app, lambda: [p[0] for p in w._panels] == ['rebuilt'])
    w.set_zoom(1.0)
    pump(app, lambda: abs(w._scale - 1.0) < 1e-6)
    assert w._photo.width() == w._img.width and '100%' in w.zoom_lbl.cget('text')


def test_a_pinch_zooms_the_rendered_page(win):
    app, w = win
    w.set_zoom(None)
    pump(app, lambda: w._redraw_job is None and w._scale == w._fit_scale() and w.canvas.winfo_width() > 100)      # drawn at its real size
    scale, z = w._scale, w.zoomer
    for _ in range(3):
        z.pinch(1.2, 60, 60)
    pump(app, lambda: abs(w._scale - scale * 1.2 ** 3) < .01 * scale)
    pump(app, lambda: z._drawing is None)
    assert w.zoom == pytest.approx(scale * 1.2 ** 3, rel=.01) and not w.canvas.find_withtag('pinch')
    w.canvas.focus_set()
    w.set_zoom(None)
    pump(app, lambda: abs(w._scale - scale) < 1e-6)


def test_click_selects_a_block_and_adjustments_apply(win, monkeypatch):
    app, w = win
    s = w.session
    cap = next(b for b in s.doc['pages'][0]['blocks'] if b.get('role') == 'caption')
    x = (cap['bbox'][0] + cap['bbox'][2]) / 2
    y = (cap['bbox'][1] + cap['bbox'][3]) / 2
    off = {p[0]: p[1] for p in w._panels}['rebuilt']
    cx, cy = w._origin[0] + off + x * w._scale, w._origin[1] + y * w._scale
    assert w.to_work(cx, cy) == pytest.approx((x, y), abs=0.01)
    w.select_block(s.block_at(0, *w.to_work(cx, cy)))
    assert w.sel == cap['block_id'] and cap['block_id'] in w.block_info.cget('text')
    assert str(w.block_apply.cget('state')) == 'normal'
    w.kv['size_scale'].set('0.85')
    w.kv['anchor'].set('right')
    w.apply_block()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    saved = json.loads(app.project.overrides_file.read_text(encoding='utf-8'))
    assert saved['blocks'][cap['block_id']]['anchor'] == 'right'
    assert 'size_scale' in s.block_info(0, cap['block_id'])['report']['adjusted']
    errors = []
    import tkinter.messagebox as mb
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    w.kv['size_scale'].set('abc')
    w.apply_block()
    assert errors and 'number' in errors[-1][1]
    w.clear_block()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.block_adjustment(cap['block_id']) == {}
    # a paragraph of running text takes them too (0.110)
    body = next(b for b in s.doc['pages'][0]['blocks'] if b.get('role') == 'paragraph' and b.get('unit_id'))
    w.select_block(body['block_id'])
    assert all(str(e.cget('state')) != 'disabled' for e in w.block_entries) and 'frame of its own' in w.block_note.cget('text')
    w.kv['max_width'].set('0.7')
    w.kv['max_height'].set('3')
    w.apply_block()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    info = s.block_info(0, body['block_id'])
    assert info['framed'] and info['report']['adjusted'] == ['max_height', 'max_width'] and ('Clear' in w.block_note.cget('text') or 'Room for' in w.block_note.cget('text'))
    assert str(w.first_line.cget('state')) == 'readonly'
    x1, y1, x2, y2 = s.area(0, body['block_id'])                                          # what the dashed frame shows
    assert x2 - x1 < body['bbox'][2] - body['bbox'][0] and y2 > y1
    assert any(it['id'] == body['block_id'] for it in s.move_items(0))                      # still moves as a paragraph
    w.clear_block()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.block_info(0, body['block_id'])['body']


def test_page_adjustment_and_checks_list(win):
    app, w = win
    w.show_page(1)
    pump(app, lambda: w._photo is not None)
    kinds = [w.checks.item(i, 'values')[0] for i in w.checks.get_children()]
    assert 'blank' not in kinds                                          # (the page is as full as it was printed)
    w.pv_size.set('0.95')
    w.apply_page()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert w.session.plan['pages'][1]['body']['size_factor'] == 0.95 and 'Adjusted by hand' in w.page_info.cget('text')
    assert w.tree.item('1', 'values')[3].endswith('*')
    w.clear_page()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert w.session.page_adjustment(1) == {}


def _settings(app, area=None):
    app.open_settings(area)
    return app.screens['settings']


def test_book_settings_apply_and_refuse_bad_values(win, monkeypatch):
    app, w = win
    errors = []
    import tkinter.messagebox as mb
    monkeypatch.setattr(mb, 'showerror', lambda *a, **k: errors.append(a))
    d = _settings(app, 'page')
    d.vars['render', 'size_scale'].set('9')
    d.vars['render', 'ink'].set('40,30,20')
    assert d.dirty_areas() == ['text'] and not d.apply()
    assert errors and 'size scale' in errors[-1][1] and d.area == 'text'            # the area with the wrong value
    assert app.project.render_settings['ink'] == 'auto' and not w._busy              # nothing was stored
    d.vars['render', 'size_scale'].set('1.0')
    assert d.apply() and not d.dirty_areas() and w._busy                             # shown at once, the window stays open
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    saved = json.loads(app.project.file.read_text(encoding='utf-8'))['render']
    assert saved['ink'] == '40,30,20' and saved['size_scale'] == 1.0
    assert w.session.plan['ink'] == [40, 30, 20] and dict(w.book_info.rows)['Ink'] == '40,30,20 (fixed)'


def test_render_book_runs_render_py(win, monkeypatch):
    app, w = win
    w.render_book()
    rw = w.run_window
    assert rw.mode == 'render' and rw.v['pdf'].get()
    seen = {}
    real = app.project.render_command

    def fake(pages=None, resolution=None, pdf=False):
        seen['cmd'] = real(pages, resolution, pdf)
        return [sys.executable, '-c', 'print("render: done")']
    monkeypatch.setattr(app.project, 'render_command', fake)
    rw.v['pages'].set('2')
    rw.start()
    pump(app, lambda: rw.run is not None and not rw.run.running)
    pump(app, lambda: 'finished' in rw.state)
    c = seen['cmd']
    assert rw.finished and rw.finished_lbl.winfo_manager() and not rw.buttons.winfo_manager()
    assert rw.foot.level == 'ok' and rw.foot.text.startswith('Render book: finished')
    assert c[1].endswith('render.py') and c[c.index('--pages') + 1] == '2' and '--pdf' in c


def test_clear_project_data_closes_windows_and_starts_afresh(win, monkeypatch):
    app, w = win
    import gui_dialogs
    d = gui_dialogs.ClearDataDialog(app, app.project)
    d.withdraw()
    assert set(d.vars) >= {'pipeline', 'translation'} and d.vars['pipeline'].get() and 'review' not in d.chosen()
    assert 'starts from the scans' in d.warn.cget('text')
    d.vars['cache'] = d.vars.get('cache') or __import__('tkinter').BooleanVar(value=False)
    d._clear()
    assert d.result == [k for k in d.vars if d.vars[k].get()]

    class Fake:                                       # the dialog, answered: the default parts
        def __init__(self, master, project):
            self.result = [p['key'] for p in project.data_parts() if p['default']]
    monkeypatch.setattr(gui, 'ClearDataDialog', Fake)
    monkeypatch.setattr(app, 'wait_window', lambda _w: None)
    app.clear_project()
    pump(app, lambda: not app.rows and 'Cleared' in app.foot.text)
    assert not app.project.book_dir().exists() and not app.project.translations_file.exists()
    assert app.project.file.exists() and app.render_window is None and not w.winfo_exists()
    assert 'Run pipeline starts afresh' in app.foot.text


def test_input_folder_is_shown_and_can_be_changed(win, monkeypatch, tmp_path):
    app, w = win
    from PIL import Image
    import gui_dialogs
    old = app.project.input_dir
    assert old == app.foot.value('folder').replace('~', str(Path.home()))
    new = tmp_path / 'scans2'
    new.mkdir()
    Image.new('L', (4, 3)).save(str(new / 'x.tif'))
    asked = []
    monkeypatch.setattr(gui_dialogs.filedialog, 'askdirectory', lambda **k: str(new))
    monkeypatch.setattr(gui_dialogs.messagebox, 'askyesno', lambda title, msg, **k: (asked.append(msg), True)[1])
    app.run_pipeline()
    rw = app.run_window
    assert old in rw.input_lbl.cget('text') and rw.what.get() == 'resume'      # the demo has a result: resume offered
    d = _settings(app, 'project')
    d.change_input()
    assert str(new) in d.input_lbl.cget('text') and not d.dirty_areas()
    assert app.project.input_dir == str(new) and 'x.tif' in asked[-1] and 'without --resume' in asked[-1]
    assert str(new) in rw.input_lbl.cget('text') and '1 TIFF file' in rw.input_lbl.cget('text')
    app.show_screen('pages')
    assert rw.what.get() == 'scratch' and str(new) == app.foot.value('folder').replace('~', str(Path.home()))
    assert json.loads(app.project.file.read_text(encoding='utf-8'))['input_dir'] == str(new)
    monkeypatch.setattr(gui_dialogs.filedialog, 'askdirectory', lambda **k: '')  # cancelled: nothing changes
    d.change_input()
    assert app.project.input_dir == str(new)


def test_block_text_is_corrected_by_hand_and_reverted(win):
    app, w = win
    s = w.session
    cap = next(b for b in s.doc['pages'][0]['blocks'] if b.get('role') == 'caption' and b.get('unit_id'))
    w.select_block(cap['block_id'])
    w.open_text()
    tw = w.text_window
    assert str(tw.save_btn.cget('state')) == 'normal' and str(tw.revert_btn.cget('state')) == 'disabled'
    assert tw.german.get('1.0', 'end-1c')                                     # the German original is shown
    tw.text.delete('1.0', 'end')
    tw.text.insert('1.0', 'Podpis poprawiony ręcznie')
    tw.save()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.text_of(cap['unit_id'])[3] and '1 block(s) corrected by hand' in w.edits_lbl.cget('text')
    w.select_block(cap['block_id'])
    assert 'corrected by hand' in tw.head.cget('text') and str(tw.revert_btn.cget('state')) == 'normal'
    tw.revert()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert not s.text_of(cap['unit_id'])[3] and '0 block(s)' in w.edits_lbl.cget('text')


def test_new_lines_and_spaces_around_a_text_are_saved(win):
    app, w = win
    s = w.session
    uid = next(ln['unit'] for ln in s.plan['pages'][0]['lines'] if ln['role'] == 'paragraph')
    w.select_block(next(ln['block'] for ln in s.plan['pages'][0]['lines'] if ln['unit'] == uid))
    w.open_text()
    tw = w.text_window
    old = s.text_of(uid)[1]
    first = lambda: next(ln for ln in s.plan['pages'][0]['lines'] if ln['unit'] == uid)['baseline']
    y = first()
    assert not tw.unsaved()
    tw.text.insert('1.0', '\n')
    assert tw.unsaved() and tw.save()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.text_of(uid)[1] == '\n' + old and s.text_of(uid)[3] and first() > y + 5
    assert tw.text.get('1.0', 'end-1c') == '\n' + old and not tw.unsaved()       # it stays in the window
    tw.text.delete('1.0', '2.0')                                                 # taken out again: the machine's text
    assert tw.save()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert not s.text_of(uid)[3] and first() == y
    tw.text.delete('1.0', 'end')
    tw.text.insert('1.0', 'Tytuł\n')
    tw.text.tag_add('sel', '1.0', '2.0')
    tw.mark_selection('b')
    assert tw.current() == '<b>Tytuł</b>\n'                                       # the line end stays outside
    tw.text.delete('1.0', 'end')
    tw.text.insert('1.0', '\n \n')                                               # nothing but empty lines: not a text
    assert not tw.save()
    tw.text.delete('1.0', 'end')
    tw.text.insert('1.0', old)


def test_a_real_click_selects_the_block_under_it(win):
    """Regression: the zoom key '1' was bound as '<1>', which Tk reads as mouse button 1 - every click zoomed to 100 %
    and replaced the click handler, so no block could be selected."""
    app, w = win
    w.deiconify()                                          # events reach only a mapped widget
    w.view.set('rebuilt')
    w.set_zoom(None)
    pump(app, lambda: w.canvas.winfo_ismapped() and w._img is not None)
    w.show_page(w.pi)
    pump(app, lambda: w._img is not None)
    cap = next(b for b in w.session.doc['pages'][w.pi]['blocks'] if b.get('role') == 'caption')
    kind, off, (sx, sy) = w._panels[-1]
    x = w._origin[0] + off + ((cap['bbox'][0] + cap['bbox'][2]) / 2 + sx) * w._scale - w.canvas.canvasx(0)
    y = w._origin[1] + ((cap['bbox'][1] + cap['bbox'][3]) / 2 + sy) * w._scale - w.canvas.canvasy(0)
    w.canvas.event_generate('<ButtonPress-1>', x=int(x), y=int(y))
    w.canvas.event_generate('<ButtonRelease-1>', x=int(x), y=int(y))
    app.update()
    assert w.sel == cap['block_id'] and w.zoom is None
    w.canvas.event_generate('<Key-1>')
    app.update()
    assert w.zoom == 1.0                                   # the key still zooms


def test_fonts_chosen_from_the_list_or_the_disk_are_used_at_once(win, monkeypatch):
    import gui_settings
    import gui_textblock as T
    monkeypatch.setattr(T.messagebox, 'askyesnocancel', lambda *_a, **_k: False)     # the marked text is not kept at the end
    app, w = win
    d = _settings(app, 'fonts')
    d.vars['render', 'size_scale'].set('nonsense')                   # being edited elsewhere: no obstacle, and not stored
    assert w.session.fonts().paths['f2'].endswith('ArchivoNarrow[wght].ttf@700')      # font B works without being set
    w.select_block(next(b['block_id'] for b in w.session.doc['pages'][0]['blocks'] if b.get('role') == 'paragraph' and b.get('unit_id')))
    w.open_text()
    tw = w.text_window
    tw.text.tag_add('sel', '1.0', '1.3')
    tw.mark_selection('f2')
    marked = tw.current()

    def pick(key, name):
        assert name in d.font_boxes[key].cget('values')
        d.font_boxes[key].set(name)
        d.font_boxes[key].event_generate('<<ComboboxSelected>>')
        pump(app, lambda: not w._busy)
    pick('font', 'Old Standard')
    assert w.project.render_settings['font'] == 'Old Standard' == d.vars['render', 'font'].get() and d.dirty_areas() == ['text']
    assert w.session.fonts().paths['italic'].endswith('OldStandard-Italic.ttf')
    assert any(a.endswith('OldStandard-Regular.ttf') for a in w.project.render_command())
    for key, name, file in (('f3_font', 'Besley Black', 'Besley[wght].ttf@900'), ('f4_font', 'Abril Fatface', 'AbrilFatface-Regular.ttf')):
        pick(key, name)
        cmd = w.project.render_command()
        assert w.session.fonts().paths[key[:2]].endswith(file) and cmd[cmd.index('--%s-font' % key[:2]) + 1].endswith(file)
    pick('font', gui_settings.FONT_DEFAULT)
    assert w.project.render_settings['font'] == '' == d.vars['render', 'font'].get()
    font = gui_settings.default_fonts('antiqua')['regular']
    monkeypatch.setattr(gui_settings.filedialog, 'askopenfilename', lambda **k: '')
    d.browse_font('f2_font')                                        # cancelled: nothing changes
    assert not w.project.render_settings['f2_font'] and not w._busy
    monkeypatch.setattr(gui_settings.filedialog, 'askopenfilename', lambda **k: font)
    d.browse_font('f2_font')
    pump(app, lambda: not w._busy)
    assert w.project.render_settings['f2_font'] == font and w.session.fonts().paths['f2'] == font
    assert tw.current() == marked and '<f2>' in marked               # the unsaved marking is still there


def test_mark_selection_wraps_and_clears_tags(win, monkeypatch):
    import gui_textblock as T
    monkeypatch.setattr(T.messagebox, 'askyesnocancel', lambda *_a, **_k: False)     # the marked text is not kept
    app, w = win
    s = w.session
    para = next(b for b in s.doc['pages'][0]['blocks'] if b.get('role') == 'paragraph' and b.get('unit_id'))
    w.select_block(para['block_id'])
    w.open_text()
    tw = w.text_window
    t = tw.text
    t.delete('1.0', 'end'); t.insert('1.0', 'ut ipse advocatus valeat')
    t.tag_add('sel', '1.3', '1.17')                                        # "ipse advocatus"
    tw.mark_selection('f2')
    assert t.get('1.0', 'end-1c') == 'ut <f2>ipse advocatus</f2> valeat'
    t.tag_add('sel', '1.0', 'end-1c')
    tw.mark_selection('')
    assert t.get('1.0', 'end-1c') == 'ut ipse advocatus valeat'
    names = {'Default font', 'Alt font 1', 'Alt font 2', 'Alt font 3'}
    assert names <= {str(b.cget('text')) for b in tw.markup_btns}
    text = lambda: t.get('1.0', 'end-1c')

    def on(word, tag):
        t.tag_remove('sel', '1.0', 'end')
        a = t.search(word, '1.0')
        t.tag_add('sel', a, '%s + %d chars' % (a, len(word)))
        tw.mark_selection(tag)
        assert not tag or word in t.get('sel.first', 'sel.last')
    on('ipse advocatus', 'f2')
    on('<f2>ipse advocatus</f2>', '')
    on('ipse advocatus', 'f3')
    t.tag_add('sel', '1.0', 'end-1c')
    tw.mark_selection('f4')                                                # one typeface, not one in another
    assert text() == '<f4>ut ipse advocatus valeat</f4>'
    on('ipse', 'font')                                                     # in the middle of a longer marking
    assert text() == '<f4>ut </f4>ipse<f4> advocatus valeat</f4>'
    on('advocatus', 'b')
    on('advocatus', 'font')                                                # bold stays
    assert text() == '<f4>ut </f4>ipse<f4> </f4><b>advocatus</b><f4> valeat</f4>'
    on('valeat', 'f2')
    assert text().endswith('<f4> <f2>valeat</f2></f4>')
    t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('font')                                              # nothing selected: the whole text
    assert text() == 'ut ipse <b>advocatus</b> valeat'
    t.delete('1.0', 'end'); t.insert('1.0', 'ut ipse advocatus valeat')
    t.tag_remove('sel', '1.0', 'end')
    t.tag_add('sel', '1.3', '1.17')
    tw.mark_selection('h2')
    assert t.get('1.0', 'end-1c') == 'ut <h2>ipse advocatus</h2> valeat'
    assert {'H%d' % n for n in range(1, 9)} | {'Centre'} <= {str(b.cget('text')) for b in tw.markup_btns}
    assert app.project.render_settings['heading_sizes'] == '4.0, 3.2, 2.5, 2.0, 1.6, 1.3, 1.1, 0.9'
    # nothing selected: a size or Centre goes for the whole text, another size replaces the first
    t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('h1')
    assert t.get('1.0', 'end-1c') == '<h1>ut ipse advocatus valeat</h1>'
    t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('h3'); t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('c'); t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('c')
    assert t.get('1.0', 'end-1c') == '<c><h3>ut ipse advocatus valeat</h3></c>'
    t.tag_remove('sel', '1.0', 'end')
    tw.mark_selection('b')                                                  # words are selected first, as before
    assert t.get('1.0', 'end-1c') == '<c><h3>ut ipse advocatus valeat</h3></c>'


def test_text_window_opens_for_a_text_block_only_and_follows_the_selection(win):
    app, w = win
    blocks = w.session.doc['pages'][0]['blocks']
    texts = [b for b in blocks if b['kind'] == 'text' and b.get('unit_id')]
    w.select_block(None)
    assert str(w.text_btn.cget('state')) == 'disabled'
    w.open_text()
    assert w.text_window is None
    w.select_block('s1-fig1')
    assert str(w.text_btn.cget('state')) == 'disabled'
    w.select_block(texts[0]['block_id'])
    assert str(w.text_btn.cget('state')) == 'normal'
    w.open_text()
    tw = w.text_window
    assert tw.uid == texts[0]['unit_id'] and tw.text.get('1.0', 'end-1c') and tw.german.get('1.0', 'end-1c')
    w.select_block(texts[1]['block_id'])
    w.open_text()
    assert w.text_window is tw and tw.uid == texts[1]['unit_id']           # one window, it shows the block selected now
    w.select_block('s1-fig1')
    assert tw.uid is None and tw.current() == '' and str(tw.save_btn.cget('state')) == 'disabled'
    assert not tw.save()


def test_an_unsaved_text_is_asked_about(win, monkeypatch):
    import gui_textblock as T
    app, w = win
    a, b = [x for x in w.session.doc['pages'][0]['blocks'] if x['kind'] == 'text' and x.get('unit_id')][:2]
    asked, answer = [], []
    monkeypatch.setattr(T.messagebox, 'askyesnocancel', lambda *_a, **_k: asked.append(1) or answer[-1])
    w.select_block(a['block_id'])
    w.open_text()
    tw = w.text_window
    old = tw.loaded
    tw.text.insert('1.0', 'Nowy ')
    typed = tw.current()
    w.relayout()                                                           # a layout of the same block keeps what was typed
    pump(app, lambda: not w._busy)
    assert tw.current() == typed and tw.unsaved() and not asked
    answer.append(None)                                                    # Cancel: nothing moves, the main window stays too
    w.select_block(b['block_id'])
    w.go(1)
    assert w.sel == a['block_id'] and w.pi == 0 and tw.current() == typed and len(asked) == 2
    assert w.tree.selection() == ('0',) and not w.close() and w.winfo_exists() and not app._can_close_windows()
    answer.append(False)                                                   # No: the text is as it was
    w.select_block(b['block_id'])
    assert w.sel == b['block_id'] and tw.uid == b['unit_id'] and w.session.text_of(a['unit_id'])[1] == old
    w.select_block(a['block_id'])
    tw.text.insert('1.0', 'Nowy ')
    answer.append(True)                                                    # Yes: saved, and on to the next page
    w.go(1)
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert w.session.text_of(a['unit_id'])[1] == typed and w.pi == 1 and w.head.cget('text').startswith('Page 2')
    n = len(asked)
    assert tw.close() and len(asked) == n and not tw.winfo_exists()


def test_a_draw_request_does_not_discard_a_finished_layout(win):
    app, w = win
    w.session.plan = None
    w.relayout()
    end = time.time() + 20
    while w.session.plan is None and time.time() < end:                    # finished in its thread, not taken over yet
        time.sleep(0.01)
    w.redraw()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))


def test_the_text_field_has_room_at_the_smallest_window(win):
    app, w = win
    w.select_block(next(x for x in w.session.doc['pages'][0]['blocks'] if x['kind'] == 'text' and x.get('unit_id'))['block_id'])
    w.deiconify()
    w.open_text()
    tw = w.text_window
    tw.deiconify()
    tw.geometry('%dx%d' % tw.minsize())
    pump(app, lambda: tw.text.winfo_ismapped() and tw.winfo_height() <= tw.minsize()[1] + 2)
    app.update_idletasks()
    assert tw.text.winfo_height() >= 60 and tw.german.winfo_height() >= 30
    for bt in tw.markup_btns + [tw.save_btn, tw.revert_btn]:
        assert bt.winfo_rootx() + bt.winfo_width() <= tw.winfo_rootx() + tw.winfo_width()
        assert bt.winfo_rooty() + bt.winfo_height() <= tw.winfo_rooty() + tw.winfo_height()


def test_illustration_is_removed_turned_into_text_and_restored(win, monkeypatch):
    import gui_render
    app, w = win
    s = w.session
    w.select_block(s.block_at(0, 400, 450))
    assert w.sel == 's1-fig1' and 'illustration' in w.block_note.cget('text').lower()
    assert str(w.fig_remove.cget('state')) == 'normal' and w.fig_remove.cget('text') == 'Remove'
    assert str(w.block_apply.cget('state')) == 'disabled'
    w.toggle_figure()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.block(0, 's1-fig1')['kind'] == 'removed'
    assert w.fig_remove.cget('text') == 'Restore'
    # turn into text: the one-off OCR fills the dialog, the human corrects it
    monkeypatch.setattr(s, 'ocr_figure', lambda pi, bid: [{'text': 'Ein Absatz', 'bbox': [130, 380, 600, 420]}])
    seen = {}

    def answer():
        d = next(c for c in w.winfo_children() if isinstance(c, gui_render.FigureTextDialog))
        seen['text'] = d.text.get('1.0', 'end').strip()
        seen['role'] = d.role.get()
        d.text.delete('1.0', 'end')
        d.text.insert('1.0', 'Ein Absatz,\nder als Bild galt.')
        d.role.set('paragraph')
        d._ok()
    w.after(300, answer)
    w.figure_to_text()
    assert seen == {'text': 'Ein Absatz', 'role': 'heading'}
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.figure_text('s1-fig1') == ('paragraph', 'Ein Absatz,\nder als Bild galt.')
    assert w.fig_text.cget('text').startswith('Edit text') and w.fig_remove.cget('text') == 'Restore'
    # no machine translation yet: the button sends it to the model
    w.open_text()
    tw = w.text_window
    assert tw.revert_btn.cget('text') == 'Translate' and str(tw.revert_btn.cget('state')) == 'normal'
    monkeypatch.setattr(s, 'translate_unit', lambda uid: s.trans_machine['units'].__setitem__(
        uid, {'pl': 'Akapit, który uchodził za obraz.'}) or s._apply_text_edits())
    tw.revert()
    pump(app, lambda: not w._translating and not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert tw.text.get('1.0', 'end-1c') == 'Akapit, który uchodził za obraz.'
    assert tw.revert_btn.cget('text') == 'Machine translation' and str(tw.revert_btn.cget('state')) == 'disabled'
    w.toggle_figure()
    pump(app, lambda: not w._busy and 'Laid out' in w.status_lbl.cget('text'))
    assert s.block(0, 's1-fig1')['kind'] == 'figure'
    assert json.loads(app.project.figure_edits_file.read_text(encoding='utf-8'))['figures'] == {}


def test_the_move_tab(win):
    app, w = win
    t, s = w.move_tab, w.session
    ev = lambda x, y, state=0: type('E', (), {'x': int(x), 'y': int(y), 'state': state})()

    def screen(box, panel='rebuilt'):
        off, (sx, sy) = next((o, sh) for k, o, sh in w._panels if k == panel)
        return (w._origin[0] + off + ((box[0] + box[2]) / 2 + sx) * w._scale - w.canvas.canvasx(0),
                w._origin[1] + ((box[1] + box[3]) / 2 + sy) * w._scale - w.canvas.canvasy(0))

    def click(p, to=None, state=0):
        w._press_event(ev(*p, state))
        if to:
            w._motion_event(ev(*to, state))
        w._release_event(ev(*(to or p), state))
    pi = next(i for i in range(3) if len(s.move_items(i)) >= 3)
    w.show_page(pi)
    pump(app, lambda: w._redraw_job is None and not w._busy)
    pump(app, timeout=.5)
    assert w.hint_lbl.cget('text').startswith('click: select ')
    w.nb.select(t)
    app.update()
    assert t.active() and 'Shift + click' in w.hint_lbl.cget('text') and str(t.above_btn.cget('state')) == 'disabled'
    a, b = [it for it in t.items if it['id'] != 'body'][:2]
    click(screen(a['parts'][0]))
    assert t.sel == [a['id']] and 'original place' in t.info.cget('text') and w.nb.select() == str(t)
    click(screen(b['parts'][0]), state=1)
    assert t.sel == [a['id'], b['id']] and '2 blocks' in t.info.cget('text')
    # drag both, without a new layout
    gen, plan, p = w._gen, s.plan, screen(a['parts'][0])
    d = round(30 * w._scale)
    click(p, (p[0], p[1] - d))
    dy = -round(d / w._scale)
    assert s.saved_moves(pi, t.sel) == {a['id']: (0, dy), b['id']: (0, dy)} and s.plan is plan and not w._busy
    assert '%d px up' % -dy in t.info.cget('text')
    # arrow keys are saved together, a little later
    t.nudge(0, -1); t.nudge(0, -10)
    assert s.saved_moves(pi, [a['id']])[a['id']] == (0, dy)
    pump(app, lambda: s.saved_moves(pi, [a['id']])[a['id']] == (0, dy - 11))
    left, right, up, down = t.way_btns
    t.amount.set('4')
    right.invoke()
    assert s.saved_moves(pi, [b['id']])[b['id']] == (4, dy - 11) and len(t.undo_stack) == 3
    t.undo(); t.undo()
    assert s.saved_moves(pi, [b['id']])[b['id']] == (0, dy)
    # a cross: the way back in the middle, undo below
    app.update_idletasks()
    at = {n: (x.winfo_x() + x.winfo_width() // 2, x.winfo_y()) for n, x in zip('lrudhz', (*t.way_btns, t.home_btn, t.undo_btn))}
    assert at['l'][0] < at['h'][0] < at['r'][0] and at['l'][1] == at['h'][1] == at['r'][1]
    assert at['u'][1] < at['h'][1] < at['d'][1] < at['z'][1] and at['u'][0] == at['h'][0] == at['d'][0] == at['z'][0]
    # every direction; what is no distance moves nothing
    t.amount.set('2,5')
    for button, place in ((left, (-2.5, dy)), (up, (-2.5, dy - 2.5)), (right, (0, dy - 2.5)), (down, (0, dy))):
        button.invoke()
        assert s.saved_moves(pi, [b['id']])[b['id']] == place
    with mock.patch('gui_move.messagebox.showerror') as said:
        for text in ('', 'x', '-4', '0', 'nan'):
            t.amount.set(text)
            up.invoke()
    assert said.call_count == 5 and s.saved_moves(pi, [b['id']])[b['id']] == (0, dy)
    for _ in range(4):
        t.undo()
    assert len(t.undo_stack) == 1 and s.saved_moves(pi, [b['id']])[b['id']] == (0, dy)
    # the mouse moves to the left too
    p = screen(next(it for it in t.items if it['id'] == b['id'])['parts'][0])
    d = round(30 * w._scale)                                                  # the zoom may have followed the window since
    click(p, (p[0] - d, p[1]))
    assert s.saved_moves(pi, [b['id']])[b['id']] == (-round(d / w._scale), dy)
    t.undo()
    # a frame selects; a click beside every block selects nothing
    click((w._origin[0] + 1, w._origin[1] + 1), (w._origin[0] + w._work_size()[0] * w._scale - 1, w._origin[1] + w._work_size()[1] * w._scale - 1))
    assert set(t.sel) == {it['id'] for it in t.items}
    t.back_home()
    assert not any(any(v) for v in s.saved_moves(pi, t.sel).values()) and 'moved' not in s.plan['pages'][pi]
    t.undo()
    assert s.saved_moves(pi, [b['id']])[b['id']] == (0, dy)
    w.show_page((pi + 1) % 3)
    assert t.sel == []
    t.undo()                                                                  # the last move, on its own page
    assert w.pi == pi and not s.overrides['blocks']
    w.nb.select(w.block_tab)
    app.update()
    assert not t.active() and t.nudge(0, 1) is None


def test_a_move_during_a_layout_is_not_lost(win):
    app, w = win
    t = w.move_tab
    w.nb.select(t)
    app.update()
    t.select([t.items[0]['id']])
    w.relayout()
    t.move(0, -9)
    pump(app, lambda: not w._busy)
    assert t.items[0]['move'] == (0.0, -9.0)


def test_the_first_line_of_body_text_in_the_block_tab(win):
    app, w = win
    s = w.session
    b = next(b for b in s.doc['pages'][0]['blocks'] if b.get('unit_id') in s.plan['flow_units'])
    fixed = next(b for b in s.doc['pages'][0]['blocks'] if b['kind'] == 'text' and b.get('unit_id') and b['unit_id'] not in s.plan['flow_units'])
    w.show_page(0)
    w.select_block(fixed['block_id'])
    assert str(w.first_line.cget('state')) == 'disabled'
    w.select_block(b['block_id'])
    assert str(w.first_line.cget('state')) == 'readonly' and w.kv['first_line'].get() == ''
    start = lambda: next(ln['x'] for ln in s.plan['pages'][0]['lines'] if ln['unit'] == b['unit_id'])
    x = start()
    w.kv['first_line'].set('indent')
    w.apply_block()
    pump(app, lambda: not w._busy)
    assert s.block_adjustment(b['block_id']) == {'first_line': 'indent'} and start() > x + 5
    w.clear_block()
    pump(app, lambda: not w._busy)
    assert s.block_adjustment(b['block_id']) == {} and start() == pytest.approx(x, abs=.5)


def test_the_text_goes_round_a_moved_picture_after_a_moment(win):
    app, w = win
    s, t = w.session, w.move_tab
    pi, fig = next((i, b) for i, p in enumerate(s.doc['pages']) for b in p['blocks'] if b['kind'] == 'figure' and s.plan['pages'][i]['body'])
    w.show_page(pi)
    w.nb.select(t)
    app.update()
    t.select([fig['block_id']])
    plan = s.plan
    t.move(0, 6)
    assert s.plan is plan and s.text_waits(pi) and w._flow_job is not None
    pump(app, lambda: s.plan is not plan and not w._busy)
    assert not s.text_waits(pi) and s.plan['pages'][pi]['moved'][fig['block_id']] == [0.0, 6.0]


def test_one_frame_for_the_selection_and_added_pages_in_the_list(win):
    app, w = win
    s = w.session
    b = next(b for b in s.doc['pages'][0]['blocks'] if b.get('unit_id') in s.plan['flow_units'])
    w.show_page(0)
    w.view.set('rebuilt')
    w.redraw()
    pump(app, lambda: [p[0] for p in w._panels] == ['rebuilt'])
    w.select_block(b['block_id'])
    from gui_widgets import SELECT_OUTLINE
    mine = [i for i in w.canvas.find_withtag('overlay') if w.canvas.type(i) == 'rectangle' and w.canvas.itemcget(i, 'outline') == SELECT_OUTLINE]
    assert len(mine) == len(s.frames(0, b['block_id'])) == 1 and not w.canvas.itemcget(mine[0], 'dash')
    last = next(b for b in reversed(s.doc['pages'][2]['blocks']) if b.get('unit_id') in s.plan['flow_units'])
    s.set_text(last['unit_id'], ' '.join([s.text_of(last['unit_id'])[1]] * 40))
    w.relayout()
    pump(app, lambda: not w._busy)
    w.show_page(2)
    drawn = lambda: w._redraw_job is None and w._photo is not None and w._drawn == (w.pi, w.nth)
    pump(app, drawn)
    count = len(s.plan['added'])
    rows = w.tree.get_children()
    assert count and rows == ('0', '1', '2') + tuple('2+%d' % (k + 1) for k in range(count))
    assert w.tree.item('2+1', 'values')[0] == '3+' and w.tree.item('2+1', 'values')[2] == str(len(s.plan['added'][0]['lines']))
    assert 'added page, 3+' in w.page_info.cget('text')
    w.go(1)
    pump(app, drawn)
    assert (w.pi, w.nth) == (2, 1) and w.tree.selection() == ('2+1',) and 'Page 3+' in w.head.cget('text') and 'Added page' in w.page_info.cget('text')
    assert not w.move_tab.items and not w.checks.get_children()
    ln, (dx, dy) = s.plan['added'][0]['lines'][0], w._panels[-1][2]            # a click on its text selects the paragraph
    e = type('E', (), {'x': int(w._origin[0] + w._panels[-1][1] + (ln['x'] + 20 + dx) * w._scale),
                       'y': int(w._origin[1] + (ln['baseline'] - 3 + dy) * w._scale)})
    w._press = (e.x, e.y)
    w._release_event(e)
    assert w.sel == last['block_id'] and w._overlay() is None
    frames = [i for i in w.canvas.find_withtag('overlay') if w.canvas.itemcget(i, 'outline') == SELECT_OUTLINE]
    assert len(frames) == len(s.landed_boxes(2, w.sel, 1)) == 1
    w.view.set('both')
    w.redraw()
    pump(app, lambda: [p[0] for p in w._panels] == ['original', 'rebuilt'])
    w.go(count)                                                                # past the end of the book
    assert w.nth == 1
    d = _settings(app, 'page')
    d.vars['render', 'added_pages'].set('none')
    assert d.apply()
    pump(app, lambda: not w._busy)
    assert not s.plan['added'] and app.project.render_settings['added_pages'] == 'none'
    assert (w.pi, w.nth) == (2, 0) and w.tree.get_children() == ('0', '1', '2')      # the page it belonged to


def _again(app, w, select=None):
    """Close the render window and open it again."""
    assert w.close()
    if select is not None:
        app.tree.selection_set(select)
    app.open_render()
    n = app.render_window
    n.withdraw()
    pump(app, lambda: n._photo is not None and not n._busy)
    return n


def test_the_window_opens_as_it_was_left(win):
    app, w = win
    w.show_page(2)
    w.view.set('rebuilt')
    w.set_zoom(1.5)
    w.show_blocks.set(True)
    w.show_checks.set(False)
    w.nb.select(w.move_tab)
    pump(app, lambda: w._scale == 1.5)
    before = w.project.file().read_bytes() if callable(w.project.file) else w.project.file.read_bytes()
    n = _again(app, w)
    assert n is not w and (n.pi, n.view.get(), n.zoom, n._scale) == (2, 'rebuilt', 1.5, 1.5)
    assert n.show_blocks.get() and not n.show_checks.get() and n.nb.tab('current', 'text') == 'Move'
    assert before == (n.project.file().read_bytes() if callable(n.project.file) else n.project.file.read_bytes())
    n.set_zoom(None)
    pump(app, lambda: n._last['zoom'] is None)                                    # kept at once, not only on closing
    other = app.tree.get_children()[1]
    n = _again(app, n, select=other)                                              # another page chosen in the main window
    assert str(n.session.doc['pages'][n.pi]['page']) == other and n.zoom is None
    n.show_page(0)
    pump(app, lambda: n._last.get('page_no') == n.session.doc['pages'][0]['page'])
    assert _again(app, n).pi == 0                                                 # the same choice still: where it was left


@pytest.mark.parametrize('text', ['{"render": {"zoom": "x", "view": 7, "tab": [], "window": "0x0", "page": 5, "left": "a", "scroll": 3}}', '[1]', '{'])
def test_a_damaged_view_file_means_the_usual_view(win, text):
    app, w = win
    w.close()
    (app.project.root / 'view.json').write_text(text)
    app.open_render()
    n = app.render_window
    n.withdraw()
    pump(app, lambda: n._photo is not None and not n._busy)
    assert (n.pi, n.view.get(), n.zoom) == (0, 'both', None)


def test_a_remembered_window_fits_the_present_screen():
    import view_state
    f = view_state.on_screen
    assert f('1200x800+30+40', 1440, 900) == '1200x800+30+40'
    assert f('2500x1400+30+40', 1440, 900) == '1440x900+30+40'
    assert f('1200x800+2000+40', 1440, 900) == f('1200x800+-900+40', 1440, 900) == '1200x800'      # a monitor that is gone
    assert f('1x1+0+0', 1440, 900) is None and f(None, 1440, 900) is None and f('x', 1, 1) is None


def test_every_field_of_the_tabs_shows_in_a_narrow_panel(win):
    """A long hint must not squeeze the field beside it to nothing."""
    app, w = win
    w.geometry('900x700')
    w.deiconify()
    pump(app, lambda: w.winfo_width() == 900)
    w.pan.sashpos(1, w.pan.winfo_width() - 330)
    for tab in w.nb.tabs():
        w.nb.select(tab)
        end = time.time() + .3
        pump(app, lambda: time.time() > end)
        page = w.nametowidget(tab)
        for c in page.grid_slaves(column=1):
            if c.winfo_class() in ('TCombobox', 'TEntry') and c.winfo_ismapped():
                assert c.winfo_width() >= 90, (w.nb.tab(tab, 'text'), c, c.winfo_width())


def test_the_render_window_has_no_book_tab_and_opens_the_settings(win):
    app, w = win
    assert w._tabs() == ['Page', 'Block', 'Move']
    facts = dict(w.book_info.rows)
    assert {'Default font', 'Alt font 3', 'Ink', 'Text size', 'Fitted'} <= set(facts) and facts['Default font'].startswith('CrimsonText')
    assert len(w.book_info.winfo_children()) == 2 * len(facts) and 'corrected by hand' in w.edits_lbl.cget('text')
    w.close()
    (app.project.root / 'view.json').write_text('{"render": {"tab": "Book"}}')          # left at the tab of 0.122
    app.open_render()
    n = app.render_window
    n.withdraw()
    n.settings_changed()                                                               # while it is still reading the files
    pump(app, lambda: n._photo is not None and not n._busy and not n._new_settings)
    assert n.nb.tab('current', 'text') == 'Page' and n.pi == 0
    n.render_book()
    line = n.run_window.settings_lbl.cget('text')
    n.run_window.settings_btn.invoke()
    d = app.screens['settings']
    assert d.area == 'page' and 'as scanned' in line
    d.vars['render', 'page_position'].set('centered')
    d.apply()
    assert 'centered' in n.run_window.settings_lbl.cget('text')
    pump(app, lambda: not n._busy)
    n.run_window.close()
    assert not n.run_window.winfo_exists()


def test_join_and_split_buttons(win, monkeypatch):
    import block_joins as B
    app, w = win
    import test_block_joins
    monkeypatch.setattr(B, '_correct', test_block_joins._correct)        # stage 5 without its dictionaries
    fig = next(b['block_id'] for p in w.session.doc['pages'] for b in p['blocks'] if b['kind'] == 'figure')
    assert str(w.join_next.cget('state')) == 'disabled'                  # nothing is selected
    texts = {b['block_id']: (pi, b['unit_id']) for pi, p in enumerate(w.session.doc['pages']) for b in p['blocks']
             if b['role'] == 'paragraph' and b.get('unit_id')}
    pairs = [(a, B.neighbour(w.session.doc, a, 1)) for a in list(texts)[:-1]]
    first, second = next((a, b) for a, b in pairs if b in texts and texts[b][0] == texts[a][0] and texts[b][1] != texts[a][1])
    w.show_page(texts[first][0])
    page = w.session.doc['pages'][w.pi]
    n = len(page['blocks'])
    w.select_block(first)
    assert str(w.join_next.cget('state')) == 'normal' and str(w.split_btn.cget('state')) == 'disabled'
    w.select_block(second)
    w.join_prev.invoke()
    assert str(w.join_next.cget('state')) == 'disabled'                  # one at a time
    pump(app, lambda: not w._joining and not w._busy)
    assert w.sel == first and 'Joined with' in w.status_lbl.cget('text') and len(w.session.doc['pages'][w.pi]['blocks']) == n - 1
    assert str(w.split_btn.cget('state')) == 'normal'
    pump(app, lambda: app.index is not None and second not in app.index.block)      # the main window shows it too
    w.split_btn.invoke()
    pump(app, lambda: not w._joining and not w._busy)
    assert len(w.session.doc['pages'][w.pi]['blocks']) == n and str(w.split_btn.cget('state')) == 'disabled'
    monkeypatch.setattr(app, 'why_not_change_blocks', lambda: 'Unsaved corrections')
    with mock.patch('gui_render.messagebox.showinfo') as told:
        w.join_next.invoke()
    assert told.called and not w._joining
    w.pi = next(i for i, p in enumerate(w.session.doc['pages']) if any(b['block_id'] == fig for b in p['blocks']))
    w.select_block(fig)
    assert str(w.join_next.cget('state')) == str(w.join_prev.cget('state')) == 'disabled'


def test_the_wheel_turns_pages_while_the_whole_page_is_shown(win):
    from types import SimpleNamespace as E
    import gui_touch
    gui_touch._scrolled.clear()
    a, w = win
    pump(a, lambda: w._photo and w.zoom is None)
    notch = lambda way, state=0: w.zoomer.wheel(E(delta=way, state=state, x=5, y=5))
    w.show_page(0)
    pump(a, lambda: w._drawn == (0, 0))
    notch(1)
    assert w.pi == 0                                               # no page before the first
    notch(-1)
    assert w.pi == 1
    notch(1)
    assert w.pi == 0
    notch(-1, 1)                                                   # Shift: sideways
    gui_touch._scrolled.append((time.monotonic(), 0.0, -20.0))     # two fingers
    notch(-1)
    gui_touch._scrolled.clear()
    assert w.pi == 0
    pump(a, lambda: w._drawn == (0, 0))
    scale = w._scale
    w.zoomer.zoom_to(w._fit_scale() * 2)
    pump(a, lambda: w._scale > scale * 1.5)
    pump(a, lambda: w._redraw_job is None)
    zoom, c = w.zoom, w.canvas
    c.yview_moveto(0)
    notch(1)
    assert w.pi == 0 and w.zoomer.turned is None                   # at the top of the first page: nothing
    notch(-1)
    assert w.pi == 0 and c.canvasy(0) > 0                          # zoomed in: it moves the page
    n = 0
    while c.yview()[1] < 1 and n < 200:
        notch(-1)
        n += 1
    assert w.pi == 0 and 0 < n < 200                               # as far as its bottom
    notch(-1)
    notch(-1)                                                      # before the new page is drawn: ignored
    assert w.pi == 1
    pump(a, lambda: w._drawn == (1, 0) and w.zoomer.turned is None)
    assert w.zoom == zoom and c.yview()[0] == 0                    # the next page from its top, zoomed as before
    notch(1)
    assert w.pi == 0
    pump(a, lambda: w._drawn == (0, 0) and w.zoomer.turned is None)
    assert w.zoom == zoom and c.yview()[1] == 1                    # the page before from its bottom


def _sheet_drawn(w):
    return bool(w.sheet.tiles) and all(t['photo'] for t in w.sheet.tiles)


def _on(tile):
    from types import SimpleNamespace as E
    x, y, width, high = tile['box']
    return E(x=x + width // 2, y=y + high // 2, state=0)


def test_several_pages_at_once_and_back_with_a_double_click(win):
    a, w = win
    w.set_zoom(1.0)
    pump(a, lambda: abs(w._scale - 1.0) < 1e-6)
    w.sheet_btns[2, 2].invoke()
    pump(a, lambda: _sheet_drawn(w))
    tiles = w.sheet.tiles
    assert [t['at'] for t in tiles] == [(0, 0), (1, 0), (2, 0)] and w.sheet_btns[2, 2].instate(['selected'])
    W, H = w.canvas.winfo_width(), w.canvas.winfo_height()
    boxes = [t['box'] for t in tiles]
    assert all(x >= 0 and y >= 0 and x + b <= W and y + h <= H for x, y, b, h in boxes)                 # all of it in the window
    assert boxes[0][0] + boxes[0][2] < boxes[1][0] and boxes[0][1] + boxes[0][3] < boxes[2][1]           # two rows, two columns
    assert abs(tiles[0]['photo'].width() - boxes[0][2]) <= 2
    gen = w._gen
    w._press_event(_on(tiles[1]))                                  # a click selects, and draws nothing again
    w._release_event(_on(tiles[1]))
    assert (w.pi, w.sheet.grid, w._gen) == (1, (2, 2), gen) and w.tree.selection() == ('1',)
    w._press_event(_on(tiles[2]))
    w._release_event(_on(tiles[2]))
    w._double_event(_on(tiles[2]))
    w._release_event(_on(tiles[2]))
    pump(a, lambda: w._drawn == (2, 0))
    assert (w.pi, w.sheet.grid, w.zoom, w.sel) == (2, None, None, None) and not w.sheet_btns[2, 2].instate(['selected'])
    assert w._scale == w._fit_scale() and [p[0] for p in w._panels] == ['original', 'rebuilt']           # the view it had before
    w.sheet_btns[3, 3].invoke()
    pump(a, lambda: _sheet_drawn(w))
    w.set_zoom(1.0)                                                # 1:1 leaves it, too
    pump(a, lambda: w._photo is not None)
    assert w.sheet.grid is None and w._scale == 1.0


@pytest.fixture()
def sheet():
    """A sheet over a book that is only given by the sides of its pages: show(sides, page, grid) -> PageSheet."""
    import gui_sheet
    from types import SimpleNamespace as E

    def show(sides, page, grid=(2, 2)):
        win = E(pi=page, nth=0, session=E(plan=None, doc={'pages': [{'side': x.strip()} for x in sides]}),
                _rows=lambda: [(k, 0) for k in range(len(sides))], _place_of=lambda pi, nth: pi)
        return gui_sheet.PageSheet(win, grid)
    return show


def _cells(sh):
    sides = sh._sides()
    return dict((cell, i) for i, cell in sh._cells(sh._here(sides), sides))


def _go(sh, way):
    at = sh.turn(way)
    if at is not None:
        sh.win.pi = at
    return at


def test_spreads_keep_their_sides_and_start_with_the_left_page(sheet):
    sh = sheet('LRLRLRLR', 3)                                      # a right page: from the left page beside it
    assert _cells(sh) == {0: 2, 1: 3, 2: 4, 3: 5}
    sh.win.pi = 5
    assert _cells(sh)[0] == 2                                      # another page of the same sheet: it stays
    assert _go(sh, 1) == 6 and _cells(sh) == {0: 6, 1: 7} and _go(sh, 1) is None
    assert _go(sh, -1) == 2 and _go(sh, -1) == 0 and _go(sh, -1) is None
    sh = sheet('  LRLRL R', 0)                                     # covers, a left page alone, a single page
    assert _cells(sh) == {0: 0, 1: 1, 2: 2, 3: 3}
    sh = sheet(' LRLR', 0)
    assert _cells(sh) == {0: 0, 2: 1, 3: 2}                        # the cell beside the cover stays empty
    assert _go(sh, 1) == 3 and _go(sh, -1) == 0
    assert _cells(sheet('RLR', 0)) == {1: 0, 2: 1, 3: 2}


@pytest.mark.parametrize('sides', ['LR' * 15, ' ' + 'LR' * 14 + ' ', 'RLRLL R' + 'LR' * 9, ' ' * 25, 'L' * 11, 'R' * 11])
@pytest.mark.parametrize('grid', [(2, 2), (2, 3), (3, 3)])
def test_no_page_is_left_out_between_two_sheets(sheet, sides, grid):
    for way, page in ((1, 0), (-1, len(sides) - 1)):
        sh, seen = sheet(sides, page, grid), set()
        for _ in range(60):
            cells = _cells(sh)
            assert sh.win.pi in cells.values()
            first = min(cells.values())
            assert not (first and sides[first] == 'R' and sides[first - 1] == 'L')
            assert grid[1] != 2 or all(sides[i] == ' ' or (sides[i] == 'R') == cell % 2 for cell, i in cells.items())
            seen |= set(cells.values())
            if _go(sh, way) is None:
                break
        assert seen == set(range(len(sides)))


def test_going_through_the_book_by_sheets(win, monkeypatch):
    from types import SimpleNamespace as E
    import gui_sheet
    import gui_touch
    a, w = win
    gui_touch._scrolled.clear()
    monkeypatch.setattr(gui_sheet.PageSheet, 'size', property(lambda self: 2))           # the demo has three pages
    monkeypatch.setattr(gui_sheet.PageSheet, '_sides', lambda self: ['L', 'R', 'L'])
    w.show_page(1)
    w.show_sheet((2, 2))
    pump(a, lambda: _sheet_drawn(w))
    assert [t['at'][0] for t in w.sheet.tiles] == [0, 1] and w.pi == 1 and str(w.prev_btn['state']) == 'disabled'
    w.zoomer.wheel(E(delta=-1, state=0, x=5, y=5))
    assert w.pi == 2 and str(w.next_btn['state']) == 'disabled'
    pump(a, lambda: [t['at'][0] for t in w.sheet.tiles] == [2] and _sheet_drawn(w))
    w.go(1)
    assert w.pi == 2                                               # no more pages
    w.go(-1)
    assert w.pi == 0
    w.zoomer.pinch(1.5, 50, 50)                                    # no picture to zoom
    w.zoomer.tap(50, 50)
    assert w.sheet.grid == (2, 2)
    w.nb.select(w.move_tab)
    a.update()
    assert not w.move_tab.active()                                 # nothing is moved among several pages


@pytest.mark.parametrize('position', ['centered', 'original'])
def test_a_page_has_the_place_it_is_drawn_in(win, position):
    a, w = win
    s = w.session
    page = s.doc['pages'][1]                                       # its scan is larger than those of the others
    page['width'], page['height'] = round(page['width'] * 1.3), round(page['height'] * 1.3)
    s.doc.pop('_frame_cache', None)
    s.settings['page_position'] = position
    for pi in range(3):
        W, H = s.page_size(pi)
        img = s.draw(pi, 0.5)[0]
        assert abs(img.width - W / 2) <= 1 and abs(img.height - H / 2) <= 1
    w.show_sheet((2, 2))
    pump(a, lambda: _sheet_drawn(w))
    for t in w.sheet.tiles:
        assert abs(t['photo'].width() - t['box'][2]) <= 1 and abs(t['photo'].height() - t['box'][3]) <= 1
    if position == 'centered':
        assert len({t['box'][2:] for t in w.sheet.tiles}) == 1
    w.show_page(1)
    for view in ('rebuilt', 'both'):
        w.view.set(view)
        sizes = [w._work_size(k, (1, 0)) for k in (('original', 'rebuilt') if view == 'both' else ('rebuilt',))]
        assert sum(x for x, _ in sizes) * w._fit_scale() <= w.canvas.winfo_width() and max(y for _, y in sizes) * w._fit_scale() <= w.canvas.winfo_height()


def test_closing_the_scan_settings_of_a_page_leads_back_to_render(win, monkeypatch):
    import gui_scans
    a, w = win
    close = lambda: a.tk.call(a.protocol('WM_DELETE_WINDOW'))      # what the button of the window does
    quits, asked, really = [], [], a.quit_app
    monkeypatch.setattr(a, 'quit_app', lambda: quits.append(1))
    a.open_settings()
    w.scan_btn.invoke()
    w.scan_btn.invoke()                                            # twice: still back to where the main window was
    close()
    assert not quits and a.winfo_exists() and w.winfo_exists() and 'scans' not in a.screens and a.current == 'settings'
    close()
    assert len(quits) == 1                                         # without them the button ends the program
    w.scan_btn.invoke()
    a.screens['scans']._change('layout', 'page')
    answers = [None, False]
    monkeypatch.setattr(gui_scans.messagebox, 'askyesnocancel', lambda *_a, **_k: asked.append(1) or answers.pop(0))
    close()                                                        # Cancel: they stay
    assert a.current == 'scans' and len(asked) == 1
    close()                                                        # No: back, nothing is stored
    assert a.current == 'settings' and not a.project.scans and len(quits) == 1
    w.scan_btn.invoke()
    a.show_screen('pages')                                         # the main window is used for something else
    close()
    assert len(quits) == 2
    w.scan_btn.invoke()
    w.close()                                                      # no render window to go back to
    close()
    assert len(quits) == 3
    monkeypatch.setattr(a, 'quit_app', really)


def test_a_wheel_turns_while_the_book_is_laid_out(win, monkeypatch):
    import threading
    a, w = win
    there = lambda: w.wheel.winfo_manager() == 'pack'
    pump(a, lambda: not there())                                   # the book is there: no wheel
    go, real = threading.Event(), w.session.relayout
    monkeypatch.setattr(w.session, 'relayout', lambda: go.wait(20) and real())
    for begin in (w.reload, w.relayout):
        go.clear()
        begin()
        assert there() and 'aying out the book' in w.status_lbl.cget('text')
        turned = w.wheel.turned
        pump(a, lambda: w.wheel.turned != turned)
        assert there() and w._busy
        go.set()
        pump(a, lambda: not w._busy and not there())
    monkeypatch.setattr(w.session, 'relayout', lambda: 1 / 0)      # it also ends when the layout fails
    w.relayout()
    assert there()
    pump(a, lambda: not there())
    assert 'ZeroDivisionError' in w.status_lbl.cget('text')


def test_a_right_click_copies_the_status_line(win, monkeypatch):
    from test_gui_smoke import right_click
    a, w = win
    pump(a, lambda: not w._busy)
    w.status('Something to copy', 'warn')
    assert right_click(monkeypatch, w.status_lbl) == {'Copy message': 'Something to copy'}
    w.status('')
    assert right_click(monkeypatch, w.status_lbl) is None


def test_the_scan_settings_of_a_page(win):
    a, w = win
    names = [p['source_tiff'] for p in w.session.doc['pages']]
    other = next(i for i, n in enumerate(names) if n != names[0])
    assert w.scan_btn.winfo_manager() == 'pack' and str(w.scan_btn['state']) == 'normal'
    w.show_page(other)
    w.scan_btn.invoke()
    scans = a.screens['scans']
    assert a.current == 'scans' and scans.selected() == [Path(names[other]).stem]
    w.show_page(0)
    w.scan_btn.invoke()                                            # open already: it goes to the other scan
    assert scans.selected() == [Path(names[0]).stem]
    scans.select([Path(names[other]).stem])
    w.scan_btn.invoke()                                            # also when the screen was turned to another one meanwhile
    assert scans.selected() == [Path(names[0]).stem]
    scans._change('layout', 'page')
    w.show_page(other)
    w.scan_btn.invoke()
    assert Path(names[0]).stem in scans.scans                      # what is not saved yet stays
    scans.select([Path(names[0]).stem])
    scans._change('layout', None)                                  # as it was: nothing to ask about at the end
    assert scans.scans == scans._saved
    a.show_screen('pages')
    w.session.doc['pages'][other]['source_tiff'] = 'gone.tif'
    w.scan_btn.invoke()
    assert a.current == 'pages' and 'gone.tif is not in the folder' in w.status_lbl.cget('text')
    w.show_sheet((2, 2))
    assert not w.scan_btn.winfo_manager()                          # several pages: no button
    w.open_page(0)
    assert w.scan_btn.winfo_manager() == 'pack'


def test_a_sheet_shows_the_scans_follows_the_layout_and_is_remembered(win):
    import view_state
    a, w = win
    w.show_sheet((2, 3))
    pump(a, lambda: _sheet_drawn(w))
    assert w.sheet.kind() == 'rebuilt' and w.view_btns['both'].instate(['disabled'])
    w.view.set('original')
    w.redraw()
    assert w.sheet.kind() == 'original'
    pump(a, lambda: _sheet_drawn(w))
    w.relayout()                                                   # a new layout: drawn again
    pump(a, lambda: not w._busy and w.sheet._plan is w.session.plan)
    pump(a, lambda: _sheet_drawn(w))
    w.show_blocks.set(True)
    w._overlay()
    assert len(w.canvas.find_withtag('overlay')) > 3
    w.close()
    assert view_state.load(a.project)['sheet'] == [2, 3]
    a.open_render()
    w = a.render_window
    w.withdraw()
    pump(a, lambda: _sheet_drawn(w))                               # also before the window has its size
    assert w.sheet.grid == (2, 3) and w._photo is None
