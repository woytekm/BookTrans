"""Regions that start on the same text line are read left to right (reading_order.py, stage 4, docmodel)."""
import stage4
from reading_order import same_line_order


def _r(oid, lines, typ='paragraph'):
    xs = [b for b, _ in lines]
    return {'object_id': oid, 'type': typ, 'translation_status': 'translate',
            'bbox': [min(b[0] for b in xs), min(b[1] for b in xs), max(b[2] for b in xs), max(b[3] for b in xs)],
            'lines': [{'bbox': b, 'text': t, 'words': [{'text': w, 'conf': 95} for w in t.split()]} for b, t in lines]}


def test_a_run_in_heading_comes_before_the_text_to_its_right():
    # Winterführer page 3: the wrapping region reaches further left (52) than the heading (62), so it sorted first
    before = _r('above', [([62, 926, 624, 946], 'Rochlitz – Grosse Hofbaude – Kesselbaude – Schüssel-'),
                          ([62, 952, 134, 971], 'baude.')])
    wrap = _r('wrap', [([502, 975, 610, 993], 'Die Ausübung des'), ([52, 1000, 610, 1024], 'Wintersports in den Vorbergen')])
    head = _r('head', [([62, 975, 368, 998], '4. Gefahren des Wintersports.')])
    after = _r('after', [([52, 1024, 624, 1047], 'am Fuss des Hochgebirges oder an dessen unteren')])
    regs = sorted([before, head, wrap, after], key=lambda r: (r['bbox'][1], r['bbox'][0]))
    assert [r['object_id'] for r in regs] == ['above', 'wrap', 'head', 'after']
    assert [r['object_id'] for r in same_line_order(regs)] == ['above', 'head', 'wrap', 'after']
    units = stage4.build_units(stage4.link_pages([{'page': 3, 'input_index': 0, 'regions': regs}]))
    texts = [u['text'] for u in units]
    assert texts.index('4. Gefahren des Wintersports.') < [k for k, t in enumerate(texts) if t.startswith('Die Ausübung')][0]


def test_other_orders_are_kept():
    a = _r('a', [([50, 100, 300, 120], 'links oben')])
    b = _r('b', [([350, 160, 600, 180], 'rechts tiefer')])                  # not on the same line
    c = _r('c', [([50, 200, 600, 220], 'ganze Zeile'), ([50, 225, 600, 245], 'noch eine')])
    d = _r('d', [([400, 200, 600, 220], 'überlappt')])                        # same line, but not wholly to the right
    assert same_line_order([a, b, c, d]) == [a, b, c, d]
    assert same_line_order([]) == []
    fig = {'block_id': 'f', 'bbox': [300, 100, 400, 200]}                    # no lines: its box
    assert same_line_order([fig, a]) == [a, fig]
