"""What the OCR correction found out about single words, kept between runs (``ocr_words.json`` beside the document).

Looking up an unknown word (is it a compound, what could it be, Hunspell's suggestions) takes up to several seconds and is
nearly all the time of ``ocrfix.py run``.  Its result depends on the word, the dictionaries and the program only, not on the
paragraph or the book, so it is stored per word.  Everything that looks at the text around a word or at the whole book (names,
a human's decisions, accepted words) is worked out afresh in every run: a run with a store gives what a run without gives.

``signature`` identifies dictionaries, word lists, programs and options; a store with another signature is not used.
"""
import hashlib
import json
import os
import time
from pathlib import Path

NAME = 'ocr_words.json'
SAVE_EVERY = 30        # seconds: a stopped run keeps what it has worked out


def signature(files, **options):
    """A hash over the contents of ``files`` (missing ones count as such) and the ``options``."""
    h = hashlib.sha256(json.dumps(options, sort_keys=True).encode('utf-8'))
    for f in files:
        f = Path(f)
        h.update(b'\0' + f.name.encode('utf-8') + b'\0')
        h.update(hashlib.sha256(f.read_bytes()).digest() if f.is_file() else b'-')
    return h.hexdigest()


class WordStore:
    """word -> any JSON value.  Without a ``path`` it only remembers within the run."""

    def __init__(self, path=None, sign=''):
        self.path, self.sign = Path(path) if path else None, sign
        self.words, self.reused, self.new = {}, 0, 0
        self.on_new = None                      # called after each word that was looked up
        self._saved = time.monotonic()
        if self.path:
            try:
                d = json.loads(self.path.read_text(encoding='utf-8'))
                if d['signature'] == sign and isinstance(d['words'], dict):
                    self.words = d['words']
            except (OSError, ValueError, KeyError, TypeError):
                pass                            # none yet, or not readable: every word is looked up
        self._old = set(self.words)

    def get(self, word, work):
        """The stored value of ``word``, or ``work()``, which is stored."""
        if word in self.words:
            if word in self._old:
                self._old.discard(word)
                self.reused += 1
            return self.words[word]
        r = self.words[word] = work()
        self.new += 1
        if self.path and time.monotonic() - self._saved > SAVE_EVERY:
            self.save()
        if self.on_new:
            self.on_new()
        return r

    def save(self):
        """Write it (temp file + rename).  A store that cannot be written costs time later, not this run."""
        self._saved = time.monotonic()
        if not self.path:
            return
        tmp = self.path.with_name(self.path.name + '.tmp')
        try:
            tmp.write_text(json.dumps({'signature': self.sign, 'words': self.words}, ensure_ascii=False), encoding='utf-8')
            os.replace(str(tmp), str(self.path))
        except OSError:
            pass
