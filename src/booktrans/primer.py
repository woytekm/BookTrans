"""The Fraktur primer: pictures of the printed letters and what is known about them (the window is ``gui_primer.py``).

``assets/fraktur_letters.png`` holds single letters cut from three printed books, each in a typeface of its own, and the plain letters of a
typeface of today; ``tools/fraktur_letters/collect.py`` made it.  All have the same height of the small letters and one baseline, so words can
be set from them (``compose``).
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops

from pageindex import line_words_ok

ASSETS = Path(__file__).resolve().parents[2] / 'assets'
TYPES = {'helmigk': 'Helmigk, Landbaukunst', 'springer': 'Kunstdenkmäler', 'koeniger': 'Königer, Kunst in Oberschlesien',
         'drawn': 'typeface of today'}
BOOKS = [t for t in TYPES if t != 'drawn']
CAPITALS = 'A B C D E F G H I J K L M N O P Q R S T U V W X Y Z Ü'.split()
SMALL = 'a b c d e f g h i j k l m n o p q r ſ s t u v w x y z ä ö ü ß'.split()
DIGITS = '0 1 2 3 4 5 6 7 8 9'.split()
LIGATURES = 'ch ck ſt tz ſſ ſi ff fi fl ft ll ß'.split()
ALWAYS = ('ch', 'ck', 'ſt', 'tz')              # stay together also in s p a c e d words

NOTES = {
    'A': 'A long bow at the left, closed at the top right. U is open at the top.',
    'B': 'Two bowls at the right, both closed. V has one bowl and no waist.',
    'C': 'One hook inside, nothing in the middle. E has a short bar there. Rare as a single capital: mostly Ch.',
    'D': 'The stroke at the left bends over to the right and closes the letter. O is rounder, with a corner at the left.',
    'E': 'Like C, with a short bar in the middle.',
    'F': 'Goes below the line in some types; a bar in the middle. J has no bar.',
    'G': 'Round and closed at the right. S is open there; E has the bar.',
    'H': 'A tall stroke with a bow that ends below the line, like a large h.',
    'I': 'In most types the same letter as J. A consonant follows: I (In, Ihr); a vowel follows: J (Jahr, Jesus).',
    'J': 'In most types the same letter as I. A vowel follows: J (Jahr, Jesus); a consonant follows: I (In, Ihr).',
    'K': 'A curl over the top and a small bar. R has a closed bowl at the top right.',
    'L': 'A loop at the top and a foot along the line. Looks like a round E without its bar.',
    'M': 'Three strokes; the last one ends with a foot on the line. W is closed at the bottom right.',
    'N': 'Two strokes, open between them. R has a bowl and a leg at the right.',
    'O': 'One round stroke with a corner at the left. Q has a tail.',
    'P': 'The stem goes below the line, a bowl at the right. B stands on the line.',
    'Q': 'An O with a tail at the lower right. Always followed by u.',
    'R': 'A closed bowl at the top right and a leg. N has no bowl, K has a curl over the top.',
    'S': 'Open, drawn in one swing. G is closed at the right.',
    'T': 'A round stroke at the left under a wavy roof. C has no roof.',
    'U': 'Open at the top. A is closed there.',
    'V': 'One bowl at the right. B has two.',
    'W': 'A V with one more stroke, closed at the lower right. M is open there.',
    'X': 'Rare: in names and foreign words.',
    'Y': 'Rare: in names (Ypern, York).',
    'Z': 'Like a 3 that goes below the line in some types. A number has 3 among other digits.',
    'Ü': 'The dots of Ä, Ö and Ü are small; many books print Ae, Oe and Ue instead.',
    'a': 'Closed at the top. u is open there; o has no foot at the right.',
    'b': 'Closed at the bottom. h is open there, with a tail below the line; v is lower.',
    'c': 'Nearly always in ch or ck. An e has a small stroke inside.',
    'd': 'The stem leans to the left at the top. v and o have no such stem.',
    'e': 'A small slanted stroke inside, often faint: then it looks like c.',
    'f': 'The bar goes through the stem to the right. The long s (ſ) has at most a small nick at the left.',
    'g': 'Open at the top right, with a loop below. q has a straight stem below, y a thin tail.',
    'h': 'The bow ends below the line. b is closed on the line, y has no tall stem.',
    'i': 'Only its dot tells it from the strokes of n, m and u.',
    'j': 'An i that goes below the line.',
    'k': 'Like an l with a small loop and a bar at the top right. t is lower, without the loop.',
    'l': 'A plain stem with a small foot. t has a bar; k has a loop.',
    'm': 'Three strokes, open at the bottom. w is closed there.',
    'n': 'Open at the bottom. u is open at the top; when both are worn, only the word decides.',
    'o': 'Closed, with a corner at the left. a has a foot, v a higher stroke at the left.',
    'p': 'The stem goes below the line. v ends on the line.',
    'q': 'A straight stem below the line at the right, always before u. g has a loop.',
    'r': 'One stroke with a small flag, nothing below the line. x looks the same but has a tail there.',
    'ſ': 'The long s, inside and at the beginning of a word or a syllable: ſein, Kunſt, Waſſer. f has a bar at the right of the stem.',
    's': 'The round s, only at the end of a word or a syllable: das, Hausrat, Donnerstag.',
    't': 'A bar on the height of the small letters. k and l are taller.',
    'u': 'Open at the top. n is open at the bottom.',
    'v': 'A higher stroke at the left, closed below. b is taller, o has no high stroke.',
    'w': 'A v with one more stroke, closed below. m is open there.',
    'x': 'Rare. Like r with a tail below the line: in some types a thin straight stroke down to the left, in others a small curled hook. The bar through the middle in the '
         'typeface of today is missing in these books. Axt, Max, Existenz.',
    'y': 'Like a v with a thin tail below the line. h has a tall stem.',
    'z': 'A loop below the line, like a small 3.',
    'ä': 'An a with two small strokes or dots, easily lost in a worn print.', 'ö': 'An o with two small strokes or dots.',
    'ü': 'A u with two small strokes or dots; without them it reads as u.',
    'ß': 'Grown from ſ and z. Never at the beginning of a word. tz has the bar of the t and is lower.',
    '0': 'The digits of these books are those of ordinary type, not Fraktur.',
    '1': 'In old-style digits like a small capital I.', '3': 'Z looks like it, but stands at the beginning of words.',
    'ch': 'c and h in one. ck has the loop of the k at the top right and no tail below the line.',
    'ck': 'c and k in one. ch has a tail below the line.',
    'ſt': 'The long s and t in one. The bar belongs to the t.',
    'tz': 'The z hangs on the t. Taken for ß, but it is lower and has the bar of the t.',
    'ſſ': 'Two long s: Waſſer. ff has a bar through both stems.',
    'ſi': 'The long s and i: only the dot shows the i. Taken for fi, ſt or ſſ.',
    'ff': 'The bar goes through both stems. ſſ has none.',
    'fi': 'f and i in one; the dot can melt into the bow of the f.',
    'fl': 'f and l in one. ſſ and ff have no foot at the right.',
    'ft': 'Both letters have a bar. ſt has only that of the t.',
    'll': 'Two l close together, without a bar.'}
NOTES.update({d: NOTES['0'] for d in DIGITS if d not in NOTES})

# (letters, how to tell them apart); the letters most often taken for each other
CONFUSED = [
    (('ſ', 'f'), 'f has a bar that goes to the right of the stem; the long s has at most a nick at the left. auf or aus: at the end of a '
                 'word an s is round, so a tall letter there is f.'),
    (('B', 'V'), 'B has two bowls and a waist between them, V has one bowl.'),
    (('N', 'R'), 'R has a closed bowl at the top and a leg; N is open between its strokes.'),
    (('K', 'R'), 'K has a curl over the top and a small bar; R has a bowl.'),
    (('A', 'U'), 'A is closed at the top and has a long bow at the left; U is open.'),
    (('C', 'E'), 'E has a short bar in the middle.'),
    (('G', 'S'), 'G is closed at the right; S is one open swing.'),
    (('D', 'O', 'Q'), 'D has a stroke that bends over from the left; O has a corner at the left; Q has a tail.'),
    (('M', 'W'), 'W is closed at the lower right; M stands on feet.'),
    (('I', 'J'), 'The same letter in most types. Before a vowel it is J, before a consonant I.'),
    (('n', 'u'), 'n is open at the bottom, u at the top. In a worn print the word decides.'),
    (('a', 'o'), 'a has a foot at the right.'),
    (('b', 'h'), 'b is closed on the line; the bow of h goes below it.'),
    (('b', 'v'), 'b is taller.'),
    (('k', 't', 'l'), 'k is tall with a loop at the top right; t is low with a bar; l is tall and plain.'),
    (('r', 'x'), 'The same body. x has a tail below the line, a thin stroke to the left or a small curled hook; r has nothing there.'),
    (('m', 'w'), 'w is closed below; m is open.'),
    (('g', 'q', 'y'), 'g has a loop, q a straight stem, y a thin tail.'),
    (('c', 'e'), 'e has a small stroke inside. A single c is rare.'),
    (('ch', 'ck'), 'ch has a tail below the line; ck has the loop of the k at the top right.'),
    (('tz', 'ß'), 'ß is taller and begins with a long s; tz has the bar of the t.'),
    (('ſſ', 'ff', 'll'), 'ff has a bar, ſſ has none, ll stands on feet.'),
    (('ſi', 'fi', 'ſt'), 'The dot shows the i; the bar shows the f or the t.'),
    (('Z', '3'), 'Z stands at the beginning of a word.')]

VOWELS = 'aeiouäöüy'


def long_s(word):
    """The word with the long s where print usually has it: everywhere but at the end and before most consonants inside the word.  Where two
    words are joined (Hausanlage), a round s can stand that this rule does not know."""
    out = ''
    for i, c in enumerate(word):
        after = word[i + 1:i + 2].lower()
        long = c == 's' and after and after.isalpha() and (i == 0 or after in VOWELS or after in 'spt' or word[i + 1:i + 3].lower() == 'ch')
        out += 'ſ' if long else c
    return out


@lru_cache(1)
def sheet():
    """(data, picture in grey) of the letters."""
    data = json.loads((ASSETS / 'fraktur_letters.json').read_text(encoding='utf-8'))
    with Image.open(ASSETS / 'fraktur_letters.png') as im:
        return data, im.convert('L')


def letter(kind, label):
    """The picture of a letter in a typeface, black on white, or None."""
    data, pic = sheet()
    t = data['types'][kind]
    place = t['letters'].get(label)
    if place is None:
        return None
    y = t['row'] * data['height']
    return pic.crop((place[0], y, place[0] + place[1], y + data['height']))


def is_one(kind, label):
    """Whether a typeface prints the letters of ``label`` as one (None: not seen in the book)."""
    place = sheet()[0]['types'][kind]['letters'].get(label)
    return None if place is None else len(place) == 2


def split(word, kind):
    """The word as the pieces of type it is set from: ligatures where the typeface has them."""
    out, i = [], 0
    while i < len(word):
        two = word[i:i + 2]
        n = 2 if len(two) == 2 and two in LIGATURES and is_one(kind, two) else 1
        out.append(word[i:i + n])
        i += n
    return out


def compose(word, kind, gap=-3):
    """A word set in the letters of a typeface, black on white.  A letter the book did not show is taken from the typeface of today; what no
    typeface has leaves a space."""
    high, x, parts = sheet()[0]['height'], 0, []
    for piece in split(long_s(word), kind):
        im = letter(kind, piece) or letter('drawn', piece)
        if im is not None:
            parts.append((x, im))
        x += im.width + gap if im is not None else 18
    out = Image.new('L', (max(1, x - gap), high), 255)
    for at, im in parts:
        there = (at, 0, at + im.width, high)
        out.paste(ImageChops.darker(out.crop(there), im), there)             # neighbours may overlap: the ink of both stays
    return out


def tinted(im, ink, paper):
    """A grey picture in two colours of the interface."""
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (ink, paper))
    return Image.merge('RGB', [im.point([round(a[k] + (b[k] - a[k]) * v / 255) for v in range(256)]) for k in range(3)])


def pattern(label):
    """What to look for in the text of a book, which has no long s."""
    if label == 'ſ':
        return re.compile(r'^\W*s')                          # inside a word it can be either
    if label == 's':
        return re.compile(r's\W*$')
    return re.compile(re.escape(label.replace('ſ', 's')))


def words_with(index, label, page, most=6, pages=3):
    """Words of the book with a letter, well read, the pages next to ``page`` first -> [(page, word, box)]."""
    rx, found, seen = pattern(label), [], set()
    used = 0
    for n in sorted(index.page_by_no, key=lambda k: (abs(k - page), k)):
        here = [(w['text'].strip('.,;:-()„“”»«'), w['bbox']) for b in index.page_by_no[n].get('blocks', []) for ln in b.get('lines', [])
                if line_words_ok(ln) and not ln.get('turn') for w in ln['words'] if w.get('conf', 0) >= 88 and rx.search(w['text'])]
        fresh = []
        for text, box in here:
            if 2 < len(text) < 16 and text.lower() not in seen:
                seen.add(text.lower())
                fresh.append((n, text, box))
        if fresh:
            found += fresh
            used += 1
            if len(found) >= most or used == pages:
                break
    return found[:most]
