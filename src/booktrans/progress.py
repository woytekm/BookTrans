"""How far a running program is, read from the lines it logs (toolkit-free).

``Progress(kind)`` with ``kind`` 'pipeline', 'apply', 'translate' or 'render'; ``feed(line)`` for each line.  Then

- ``share``: 0 to 1, or None while it cannot be told (it never goes back);
- ``what``: what the program is doing, in a few words;
- ``counts``: {name: number or text} for the figures at the foot of the window;
- ``warnings``: lines that report a warning or an error;
- ``left()``: seconds that are left, or None: only from work of the same kind that was timed in this run.
"""
import re
import time

LINE = re.compile(r'\[\s*[\d.]+s\]\s+\S+\s+(.*)')               # log.py: '[  12.3s] wrap    text'
SPREAD = re.compile(r'\[(\d+)/(\d+)\] (\S+)')
STAGES = {1: 'finding text and pictures', 2: 'reading the text', 3: 'sorting captions and pictures', 4: 'joining paragraphs across pages'}
BEFORE = {1: 0.0, 2: 0.25, 3: 0.95}                             # the part of a scan that is done when its stage begins
READ, JOINED, BUILT = 0.88, 0.90, 0.92                          # the part of the pipeline that is done after the scans, stage 4, the document


def clock(seconds):
    m, s = divmod(int(seconds), 60)
    return '%d:%02d:%02d' % (m // 60, m % 60, s) if m >= 60 else '%d:%02d' % (m, s)


def about(seconds):
    """Time that is left, no more exact than it is known."""
    if seconds < 50:
        return 'under a minute left'
    m = round(seconds / 60)
    return 'about %d min left' % m if m < 90 else 'about %.0f h left' % (m / 60) if m >= 180 else 'about %d h %02d min left' % divmod(m, 60)


def is_problem(line):
    """'fail', 'warn' or None for a line of a log."""
    if 'Traceback (most recent call last)' in line or re.search(r'\bERROR\b', line) or re.match(r'\w*(Error|Exception)\b.*:', line):
        return 'fail'
    return 'warn' if re.search(r'\bWARNING\b', line) else None


class Progress:
    def __init__(self, kind, now=time.monotonic):
        self.kind, self.now = kind, now
        self.share, self.what, self.counts, self.warnings = None, 'starting', {}, 0
        self.k, self.n, self.scan = 1, 1, ''                    # the scan that is read
        self.page = 0
        self.skipped = False
        self.units, self.unit_from, self.unit_done = 0, None, 0  # equal pieces of work: how many, timed since, done since
        self.tokens = [0, 0]

    def _at(self, share):
        self.share = max(self.share or 0.0, min(share, 1.0))

    def _timed(self, total):
        self.units, self.unit_from, self.unit_done = total, self.now(), 0

    def left(self):
        if self.unit_from is None or self.unit_done < 3 or self.units < self.unit_done:
            return None
        return (self.now() - self.unit_from) / self.unit_done * (self.units - self.unit_done)

    def feed(self, line):
        if is_problem(line):
            self.warnings += 1
        m = LINE.match(line)
        if m:
            getattr(self, '_' + self.kind)(m.group(1).strip())

    # ---- the pipeline, with its OCR correction
    def _scan_at(self, inner):
        self._at(READ * (self.k - 1 + inner) / self.n)

    def _pipeline(self, t):
        m = re.match(r'book .*: (\d+) spreads ->', t)
        if m:
            self.n = max(1, int(m.group(1)))
            return
        m = SPREAD.match(t)
        if m:
            self.k, self.n, self.scan = int(m.group(1)), int(m.group(2)), m.group(3).rstrip(':')
            self.page = 0
            self.counts['Scan'] = '%d of %d' % (self.k, self.n)
            if 'skipped' in t:
                self.skipped, self.unit_from = True, None
                self.what = 'keeping the finished scans'
            else:
                if self.unit_from is None and not self.skipped:
                    self._timed(self.n - self.k + 1)
                elif not self.skipped:
                    self.unit_done += 1
                self.what = self.scan
            self._scan_at(1 if 'skipped' in t else 0)
            return
        m = re.match(r'=== stage (\d)', t)
        if m:
            stage = int(m.group(1))
            if stage in BEFORE:
                self.page = 0
                self._scan_at(BEFORE[stage])
                self.what = ('%s: ' % self.scan if self.scan else '') + STAGES[stage]
            else:
                self.unit_from = None
                self._at(READ if stage == 4 else BUILT + 0.01)
                self.what = STAGES.get(stage, 'correcting the text')
            return
        if t.startswith('=== building document'):
            self._at(JOINED)
            self.what = 'building the book, cutting out the pictures'
            return
        m = re.match(r'page (\d+) \(.*OCR of (\d+) text regions', t)
        if m:
            self.page = int(m.group(1))
            return
        m = re.match(r'region (\d+)/(\d+) ', t)
        if m and self.page:
            half = min(self.page, 2) - 1 + int(m.group(1)) / max(int(m.group(2)), 1)
            self._scan_at(BEFORE[2] + (BEFORE[3] - BEFORE[2]) * half / 2)
            return
        m = re.match(r'wrote \S*document\.json \((\d+) pages, (\d+) units\)', t)
        if m:
            self.counts.update(Pages=int(m.group(1)), Texts=int(m.group(2)))
            self._at(BUILT)
            return
        self._words(t, BUILT, 1)

    # ---- the OCR correction
    def _words(self, t, a, b):
        m = re.match(r'unit (\d+) of (\d+) \((\d+)%\)', t)
        if m:
            self._at(a + (b - a) * int(m.group(3)) / 100)
            self.what = 'looking up words, text %s of %s' % m.group(1, 2)
        m = re.match(r'(\d+) corrections, (\d+) flags', t)
        if m:
            self.counts.update(Corrected=int(m.group(1)), Uncertain=int(m.group(2)))
            self._at(b)

    def _apply(self, t):
        if t == 'loading dictionaries':
            self.what = t
        m = re.match(r'(\d+) units$', t)
        if m:
            self.counts['Texts'] = int(m.group(1))
            self.what = 'correcting the text'
        self._words(t, 0, 1)

    # ---- the translation, and the collecting of glossary candidates
    def _translate(self, t):
        m = re.match(r'(\d+) of (\d+) units go to the model', t)
        if m:
            send, every = int(m.group(1)), int(m.group(2))
            self._timed(send)
            self.counts['Texts'] = '0 of %d' % send
            if every > send:
                self.counts['Ready before'] = every - send
            self._at(0 if send else 1)
            self.what = 'waiting for the model' if send else 'nothing to translate'
            return
        m = re.match(r'\[(\d+)/(\d+)\] \S+ .*\d+ -> \d+ chars', t)
        if m and self.unit_from is not None:
            self.unit_done += 1
            self.counts['Texts'] = '%d of %d' % (self.unit_done, self.units)
            if 'FLAGS:' in t:
                self.counts['Flagged'] = self.counts.get('Flagged', 0) + 1
            self._at(self.unit_done / max(self.units, 1))
            return
        m = re.match(r'\[(\d+)/(\d+)\] (\S+?):? .*sending', t)
        if m:
            self.what = 'waiting for the model'
            return
        m = re.match(r'\[(\d+)/(\d+)\] \S+: asking', t)
        if m:
            self._at((int(m.group(1)) - 1) / max(int(m.group(2)), 1))
            self.what = 'collecting names and terms, text %s of %s' % m.group(1, 2)
            return
        m = re.match(r'model call.*?(?:input|prompt) (\d+) tok.*?(?:output|answer) (\d+) tok', t)
        if m:
            self.tokens = [a + int(b) for a, b in zip(self.tokens, m.groups())]
            self.counts['Tokens'] = ' + '.join('%.1fk' % (x / 1000) if x >= 1000 else str(x) for x in self.tokens)
            return
        m = re.search(r'(\d+) candidates ->', t)
        if m:
            self.counts['Candidates'] = int(m.group(1))

    # ---- the rendered pages
    def _render(self, t):
        if t.startswith('typesetting'):
            self.what = 'laying out the book'
        m = re.match(r'\[(\d+)/(\d+)\] page (\S+)', t)
        if m:
            if self.unit_from is None:
                self._timed(int(m.group(2)) - 1)                # timed from the end of the first page
            else:
                self.unit_done += 1
            self.counts['Pages'] = '%s of %s' % m.group(1, 2)
            self.what = 'drawing the pages'
            self._at(int(m.group(1)) / max(int(m.group(2)), 1))
