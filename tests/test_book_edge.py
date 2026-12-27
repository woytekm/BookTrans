"""Stacked page edges at the outer side of a page, photographs with light parts, hairlines that are not text."""
import numpy as np

import docmodel
import illustrations as I
import stage1


def _page(w=900, h=1300, edge=0, side='L'):
    g = np.full((h, w), 232, np.uint8)
    for k in range(0, edge, 9):                         # stacked page edges: long vertical lines at the border
        x = k + 4 if side == 'L' else w - 5 - k
        g[30:h - 30, x] = 120
    for y in range(200, 1100, 24):                      # a text column
        for x in range(240, 800, 12):
            g[y:y + 9, x:x + 7] = 40
    return g


def test_book_edge_band_widens_the_outer_margin_only_when_there_is_one():
    assert I.book_edge(_page(edge=0), 'L') == {'left': 0, 'right': 0}
    e = I.book_edge(_page(edge=80), 'L')
    assert 70 <= e['left'] <= 90 and e['right'] == 0
    assert I.page_ignore_margins(_page(edge=80), 'L')[0] >= e['left'] + 8
    assert I.page_ignore_margins(_page(edge=0), 'L') == I.edge_margins('L')
    r = I.book_edge(_page(edge=80, side='R'), 'R')
    assert 70 <= r['right'] <= 90 and r['left'] == 0
    g = _page()
    g[30:1270, 300] = 100                               # a vertical rule inside the page is not the book's edge
    assert I.book_edge(g, 'L')['left'] == 0


def test_a_photograph_grows_over_its_light_part_but_not_over_paper_or_text():
    g = np.full((900, 700), 230, np.uint8)
    g[100:400, 100:600] = 90                            # the dark part the threshold finds
    g[400:450, 100:600] = 200                           # a light pavement, still picture
    g[462:470, 120:500:6] = 40                          # the caption below, after a paper gap
    box = I.grow_halftone(g, [100, 100, 600, 400], 230, (10, 10, 10, 10))
    assert box[3] in (450, 451, 452) and box[0] == 100 and box[2] == 600
    shaded = np.full((900, 700), 230, np.uint8)
    shaded[:, 600:] = 205                               # a darker band of paper (page curvature) beside the photo
    shaded[100:400, 100:600] = 90
    assert I.grow_halftone(shaded, [100, 100, 600, 400], 230, (10, 10, 10, 10))[2] == 600


def test_hairlines_are_not_text_but_small_capitals_are():
    crease = np.zeros((14, 140), np.uint8)
    crease[6, ::2] = 255; crease[7, 10:30] = 255
    assert stage1.thin_line(crease)
    caps = np.zeros((22, 250), np.uint8)                 # capitals with their tops cut off by a figure's mask
    for x in range(0, 240, 14):
        caps[9:15, x:x + 2] = 255; caps[9:11, x:x + 9] = 255; caps[13:15, x:x + 9] = 255
    assert not stage1.thin_line(caps)


def test_faint_broken_edge_lines_count_and_a_pale_stripe_inside_a_photo_is_crossed():
    g = _page()
    for x in (6, 9, 12, 44, 46, 70):                     # dark edge lines, then faint broken ones further in
        for y0 in range(40, 1250, 160):
            g[y0:y0 + 140, x] = 150
    assert 60 <= I.book_edge(g, 'L')['left'] <= 80
    p = np.full((900, 800), 210, np.uint8)
    p[100:400, 100:400] = 90                            # the dark left part the threshold finds
    p[100:400, 400:404] = 205                           # a pale column, 4 px
    p[100:400, 404:520] = 140                           # the rest of the photo, mid grey
    assert I.grow_halftone(p, [100, 100, 400, 400], 210, (10, 10, 10, 10))[2] >= 518


def test_a_fixed_edge_margin_overrides_the_detection():
    g = _page(edge=80)
    assert I.page_ignore_margins(g, 'L', fixed=120) == (120, 65, 10, 65)
    assert I.page_ignore_margins(g, 'L', fixed=0)[0] == 0                 # nothing ignored at the outer side
    assert I.page_ignore_margins(g, 'R', fixed='40') == (10, 65, 40, 65)
    assert I.page_ignore_margins(g, 'L', fixed='auto') == I.page_ignore_margins(g, 'L')
    assert I.page_ignore_margins(g, 'C', fixed=120) == I.edge_margins('C')   # a crop has no book edge


def test_edge_margin_setting_is_checked_and_passed_on(tmp_path):
    import pytest
    from project import DEFAULT_PARAMS, Project, ProjectError, check_params
    assert DEFAULT_PARAMS['edge_margin'] == 'auto'
    assert check_params(dict(DEFAULT_PARAMS, edge_margin=' 90 '))['edge_margin'] == '90'
    assert check_params(dict(DEFAULT_PARAMS, edge_margin=''))['edge_margin'] == 'auto'
    for bad in ('wide', '-5', '900'):
        with pytest.raises(ProjectError):
            check_params(dict(DEFAULT_PARAMS, edge_margin=bad))
    (tmp_path / 'in').mkdir()
    p = Project.create(tmp_path / 'p', 'book', tmp_path / 'in', {'edge_margin': '90'})
    c = p.command()
    assert c[c.index('--edge-margin') + 1] == '90'
    legacy = Project.create(tmp_path / 'q', 'book', tmp_path / 'in')
    del legacy.data['params']['edge_margin']                             # a project made before the setting
    c = legacy.command()
    assert c[c.index('--edge-margin') + 1] == 'auto'


def _spread_page(flap=0, w=1100, h=1450):
    """A left page: table at the border, ``flap`` px of cover, the page, a text column."""
    g = np.full((h, w), 230, np.uint8)
    g[:, :40] = 50
    g[:, 40:40 + flap] = 130
    for y in range(200, 1250, 24):
        for x in range(420, 1040, 12):
            g[y:y + 9, x:x + 7] = 40
    return g


def test_the_cover_flap_beside_the_page_is_ignored_on_either_side():
    g = _spread_page(flap=200)
    assert 236 <= I.page_edge(g, 'L') <= 256
    assert I.page_ignore_margins(g, 'L')[0] >= 244 and I.page_ignore_margins(g, 'L')[2] == I.INNER_MARGIN
    r = g[:, ::-1]
    assert I.page_edge(r, 'R') == I.page_edge(g, 'L') and I.page_ignore_margins(r, 'R')[2] >= 244
    assert I.page_edge(g, 'P') == 0 and I.page_ignore_margins(g, 'L', fixed=30)[0] == 30     # set by hand wins


def test_a_loose_sheet_brighter_than_the_page_is_ignored_too():
    g = _spread_page()
    g[:, 40:230] = 250
    assert 226 <= I.page_edge(g, 'L') <= 246


def test_the_frame_of_a_tall_picture_is_not_the_edge_of_the_page():
    g = _spread_page()
    g[150:1300, 280:284] = 30                           # the frame's side, over 80 % of the height
    g[150:154, 280:1000] = 30
    assert I.page_edge(g, 'L') <= 60


def test_marks_beside_the_page_are_dropped():
    m = (250, 65, 10, 65)
    assert docmodel._off_page([593, 37, 625, 52], m, 1100, 1450)       # above the page
    assert docmodel._off_page([100, 700, 140, 730], m, 1100, 1450)     # on the cover
    assert not docmodel._off_page([420, 1300, 440, 1316], m, 1100, 1450)


def test_the_cover_flap_is_found_beside_a_page_with_dark_pictures():
    """The dark strips of the pictures are part of the page (Landbaukunst, page 30); only the table above and below is left out."""
    g = _spread_page(flap=200)
    g[:50], g[-60:] = 50, 50
    g[50:75] = 230                                       # the strip on the border of the book: the edge does not show there
    g[500:700, 420:1090] = 60
    g[900:1150, 420:1090] = 60
    assert 236 <= I.page_edge(g, 'L') <= 256


def _photo(sky=224, paper=233, top=300, w=1000, h=1100):
    """A house with a gable against the sky."""
    rng = np.random.default_rng(1)
    g = np.full((h, w), paper, np.float32)
    g[top:800, 150:850] = sky
    for x in range(150, 850):
        g[top + 80 + abs(x - 500) // 2:800, x] = 90
    return np.clip(g + rng.normal(0, 3, g.shape), 0, 255).astype(np.uint8)


def test_a_photograph_keeps_its_pale_sky():
    limits = (10, 10, 10, 10)
    grown = I.pale_edges(_photo(), [150, 380, 850, 800], limits)
    assert abs(grown[1] - 300) <= 4 and grown[0] == 150 and grown[2:] == [850, 800]
    found = I.detect_tonal_images(np.dstack([_photo()] * 3), 'L', limits)
    assert len(found) == 1 and abs(found[0]['bbox'][1] - 300) <= 4


def test_a_photograph_does_not_grow_over_its_caption_or_into_the_next_picture():
    limits = (10, 10, 10, 10)
    g = _photo(sky=90)                                   # dark up to its edge: nothing to add
    for x in range(200, 800, 12):
        g[815:826, x:x + 7] = 50                         # the caption under it
    g[860:] = 222                                        # a darker sheet further down
    assert I.pale_edges(g, [150, 300, 850, 800], limits) == [150, 300, 850, 800]
    p = _photo()
    assert I.pale_edges(p, [150, 380, 850, 800], limits, [[150, 200, 850, 350]])[1] == 380
