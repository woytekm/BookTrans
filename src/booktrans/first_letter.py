"""The large first letter of a chapter in the translation: which paragraph gets one, how large, and what is left of its text.

A paragraph printed with one (``block['initial']``, ``initials.py``) gets the first letter of its translation in the same way: **raised**
on its first line, as high as printed, or **dropped** beside as many lines.  A human can ask for one, or for none, with ``first_line``
of the block (``render_overrides.py``).
"""
import re

from typeset import EXTRA_FONTS, text_width

RAISED = 3.0                    # height of a raised letter asked for by hand, x a capital of the text
AIR = 0.06                      # space between a dropped letter and the lines beside it, x its size
BY_HAND = {'letter raised': 1, 'letter 2 lines': 2, 'letter 3 lines': 3, 'letter 4 lines': 4}
START = re.compile(r'((?:<(?:i|b|sp2?|f\d)>)*)([\u201e\u201a\u201c"\u00bb\u00ab(]?[^\W\d_])(?=([^\n]?))')


def wish(chain, settings):
    """(lines beside it, height in px or None, first word in capitals) of the large letter a paragraph should have, or None."""
    for _, b in chain:
        by_hand = settings['blocks'].get(b['block_id'], {}).get('first_line')
        if by_hand:
            return (BY_HAND[by_hand], None, False) if by_hand in BY_HAND else None
    ini = chain[0][1].get('initial')
    if not ini:
        return None
    return (1, float(ini['foot'] - ini['top']), bool(ini.get('capitals'))) if ini['kind'] == 'raised' else (ini['lines'], None, bool(ini.get('capitals')))


def make(chain, text, settings, fonts, ratios, size, pitch, usual=None):
    """The large letter of a paragraph set at ``size`` with lines ``pitch`` apart: {text, style, size, lines, high (px), width (px the lines beside
    it give way), indent (of the first line), rest (the text without it)}, or None.  ``usual``: the size of the book's text; a
    printed height is for that."""
    w = wish(chain, settings)
    m = START.match(text) if w else None
    if not m:
        return None
    lines, high, capitals = w
    tags, letter, after = m.groups()
    face = next((t for t in reversed(re.findall(r'<(\w+)>', tags)) if t in EXTRA_FONTS), None)
    style = face or ('bold' if '<b>' in tags else 'italic' if '<i>' in tags else 'regular')
    cap = fonts.ratios(style)['cap']
    if lines > 1:
        high = (lines - 1) * pitch + ratios['regular']['cap'] * size
    else:
        high = high * size / (usual or size) if high else RAISED * ratios['regular']['cap'] * size
    large = high / cap
    rest = text[m.end():]
    if capitals:
        rest = re.sub(r'^\s*[^\s<]+', lambda x: x.group(0).upper(), rest)
    apart = bool(after) and after.isspace()
    ref = fonts.get(style, 400)
    return {'text': letter.upper(), 'style': style, 'size': large, 'lines': lines, 'high': high,
            'width': text_width(ref, letter.upper()) * large / 400.0 + (AIR * large if lines > 1 else 0.0),
            'indent': text_width(fonts.get('regular', 400), ' ') * size / 400.0 if apart else 0.0, 'rest': tags + rest.lstrip()}


def plan_line(letter, unit, block, x, baseline):
    """The letter as a line of the plan of its own, on the baseline of the last line beside it."""
    return {'unit': unit, 'block': block, 'role': 'paragraph', 'style': letter['style'], 'size': round(letter['size'], 3), 'track': 0.0,
            'x': round(x, 2), 'baseline': round(baseline, 2), 'width': round(letter['width'], 2), 'gap': 0.0, 'hyphen': False, 'stretch': 1.0,
            'words': [[letter['text'], round(letter['width'], 3)]], 'upper': True, 'initial': True}
