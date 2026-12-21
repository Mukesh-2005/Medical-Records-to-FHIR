"""Which printed date and value belong to a printed name, read from where the text sits on the page (answer-key building only,
docs/gold_builder_design.md). Every rule uses layout: lines, their positions, and the dates and names on them. No page title,
heading word, class name or vendor string. Nothing here is imported from src/, and nothing in src/ may import it.

A name gets at most ONE date, the first of these that exists:
  after    a date in brackets right after the name;
  line     on the name's own line: the nearest date left of it, else right of it with no other record name in between
           (a date in another column counts only if the source holds it for that name, else the next rule is tried);
  entry    on another line of the same entry, above the name before below it (an entry: lines that start at the same left edge and sit
           close together, stopping at another record's name unless that line is running prose);
  beside   in a column beside any line of the entry, if that date is not part of another name's entry;
  heading  (second step, `heading`) the nearest date above on a line with no record name, with no dated name in between.
Two dates the layout cannot tell apart give UNCLEAR.
"""
import re

import fact_rules as R

DATE = r'(?:\d{4}- ?\d\d- ?\d\d|\d{1,2}/\d{1,2}/\d{4}|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec) \d{1,2}, \d{4})'
_DATE = re.compile(r'(?<![\d/\-])' + DATE + r'(?![\d/\-])')
_AFTER = re.compile(r'(?:\s*\([a-z /,\-]+\))?\s*\(\s*(' + DATE + r')')
UNCLEAR = 'unclear'
EDGE = 4.0          # points: lines of one column start at the same left edge
TIGHT = 0.8         # lines of one entry are closer together than this many line heights
CARD_REACH = 3.0    # a measured value may sit this many line heights under its name (a card: name, then a large number)
PROSE_WORDS = 8


def _iso(printed):
    return R.iso_date(printed.replace('- ', '-'))


class Line:
    def __init__(self, i, x0, y0, x1, y1, text, start):
        self.i, self.x0, self.y0, self.x1, self.y1, self.text, self.start = i, x0, y0, x1, y1, text, start
        self.end, self.h = start + len(text), max(y1 - y0, 1.0)
        bare = _DATE.sub(' ', text)
        self.prose = len(bare.split()) >= PROSE_WORDS and bool(re.search(r'[,.](?=\s|$)', bare))


class Page:
    """lines: (x0, y0, x1, y1, text) in the order the PDF gives them. text: the lines joined by one space, lowercased."""

    def __init__(self, number, boxes):
        self.number, self.lines, parts, at = number, [], [], 0
        for x0, y0, x1, y1, text in boxes:
            text = re.sub(r'\s+', ' ', text).strip().lower()
            if text:
                self.lines.append(Line(len(self.lines), x0, y0, x1, y1, text, at))
                parts.append(text)
                at += len(text) + 1
        self.text = ' '.join(parts)
        self.dates = []                                             # (iso, start, end, line number)
        for m in _DATE.finditer(self.text):
            iso = _iso(m.group())
            if iso:
                self.dates.append((iso, m.start(), m.end(), self.line_of(m.start()).i))
        self.names = []                                             # (start, end) of every record name on the page; set by the builder

    def line_of(self, offset):
        return next((l for l in self.lines if offset < l.end + 1), self.lines[-1])

    def lines_of(self, s, e):
        return [l for l in self.lines if l.start < e and s < l.end] or [self.line_of(s)]


def from_pdf(number, pdf_page):
    boxes = []
    for block in pdf_page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            boxes.append((*line['bbox'], ''.join(s['text'] for s in line['spans'])))
    return Page(number, boxes)


def from_text(number, text):
    """A page from plain text, one line per newline, all at one left edge (used by the tests). An empty line makes a gap."""
    return Page(number, [(0, 12 * i, 6 * len(t), 12 * i + 10, t) for i, t in enumerate(text.split('\n'))])


def level(a, b):
    return min(a.y1, b.y1) - max(a.y0, b.y0) >= 0.4 * min(a.h, b.h)


def _next(page, line, step):
    """The nearest line under (step 1) or over (step -1) `line` that starts at the same left edge."""
    near = [l for l in page.lines if l is not line and abs(l.x0 - line.x0) <= EDGE and step * (l.y0 - line.y0) > 0.5 * min(l.h, line.h)]
    return min(near, key=lambda l: step * (l.y0 - line.y0), default=None)


def _gap(a, b):
    upper, lower = (a, b) if a.y0 <= b.y0 else (b, a)
    return lower.y0 - upper.y1


class Occurrence:
    """One printed name: page, start, end."""

    def __init__(self, page, s, e):
        self.page, self.s, self.e = page, s, e
        self.lines = page.lines_of(s, e)
        self.first, self.last = self.lines[0], self.lines[-1]
        self.named = {l.i for a, b in page.names if not (a < e and s < b) for l in page.lines_of(a, b)}     # lines holding OTHER names

    def stack(self, start, step):
        """Lines of the same entry over or under `start`, nearest first."""
        out, line = [], start
        while True:
            other = _next(self.page, line, step)
            if other is None or _gap(line, other) > TIGHT * min(line.h, other.h) or (other.i in self.named and not other.prose):
                return out
            out.append(other)
            line = other

    def entry(self):
        return self.stack(self.first, -1), self.lines[1:] + self.stack(self.last, 1)

    def span(self, lines):
        """One box around the lines of an entry."""
        return Line(-1, self.first.x0, min(l.y0 for l in lines), max(l.x1 for l in lines), max(l.y1 for l in lines), '', 0)

    def free(self, line):
        """A date line that is not part of another name's entry."""
        if line.i in self.named:
            return False
        for step in (-1, 1):
            at = line
            while True:
                other = _next(self.page, at, step)
                if other is None or _gap(at, other) > TIGHT * min(at.h, other.h):
                    break
                if other.i in self.named:
                    return False
                at = other
        return True

    def dates_in(self, line, lo=None, hi=None):
        return [d for d in self.page.dates if d[3] == line.i and (lo is None or d[1] >= lo) and (hi is None or d[2] <= hi)]

    def level_left(self, line):
        near = lambda l: (-round(l.x1 / 8), abs(l.y0 - self.first.y0))      # the nearest column, then the nearest to the name
        for other in sorted((l for l in self.page.lines if l is not line and level(l, line) and l.x1 <= line.x0 + 2), key=near):
            found = self.dates_in(other)
            if found and self.free(other):
                return found[-1][0]
        return None

    def level_right(self, line):
        for other in sorted((l for l in self.page.lines if l is not line and level(l, line) and l.x0 >= line.x1 - 2), key=lambda l: l.x0):
            found = self.dates_in(other)
            if other.i in self.named:                              # another name's line: only a date before that name counts
                first = min((a for a, _ in self.page.names if other.start <= a < other.end), default=other.start)
                return next((d[0] for d in found if d[2] <= first), None)
            if found and self.free(other):
                return found[0][0]
        return None


def own_date(o, held=frozenset()):
    """(iso date, UNCLEAR or None, how): the date the name's own line or entry prints for it.

    `held`: the dates the source gives for this name (and value). A date in the name's own text line or column is taken as printed.
    A date in ANOTHER column beside it (a side panel, a neighbouring card) is taken only if the source holds it; otherwise the search
    goes on, and that date is the answer only when nothing else is found."""
    page, aside = o.page, []

    def beside(date):
        if date and date not in held:
            aside.append(date)
        return date in held if date else False

    m = _AFTER.match(page.text[o.e:o.e + 60])
    if m and _iso(m.group(1)):
        return _iso(m.group(1)), 'after'
    before = o.dates_in(o.first, hi=o.s)
    if before:
        return before[-1][0], 'line'
    for line in o.lines:                                             # a wrapped name: the cell beside any of its lines
        left = o.level_left(line)
        if beside(left):
            return left, 'beside'
    after = o.dates_in(o.last, lo=o.e)
    if after and not any(o.e <= a < after[0][1] for a, _ in page.names):
        return after[0][0], 'line'
    for line in o.lines:
        right = o.level_right(line)
        if beside(right):
            return right, 'beside'
    up, down = o.entry()
    above = next(((o.dates_in(l)[-1][0], l) for l in up if o.dates_in(l)), None)
    below = next(((o.dates_in(l)[0][0], l) for l in down if o.dates_in(l)), None)
    if above and below:
        if above[1].prose or below[1].prose or above[0] == below[0]:
            return above[0], 'entry'                                # running text is read from the top
        a, b = _gap(above[1], o.first), _gap(o.last, below[1])
        if abs(a - b) <= 1.0:
            return UNCLEAR, 'unclear'
        return (above[0], 'entry') if a < b else (below[0], 'entry')
    if above:
        return above[0], 'entry'
    whole = o.span(o.lines + up + down)                             # beside the entry as a whole: a date can sit between two of its lines
    date = o.level_left(whole) if up or down else None
    if beside(date):
        return date, 'beside'
    if below:
        return below[0], 'entry'
    for line in up + down:
        date = o.level_right(line)
        if beside(date):
            return date, 'beside'
    return (aside[0], 'beside') if aside else (None, None)


def heading(o, dated):
    """The date of the heading over this name, or None. `dated`: the occurrences on the page that have a date of their own."""
    named = o.named | {l.i for l in o.lines}
    over = [d for d in o.page.dates if o.page.lines[d[3]].y1 <= o.first.y0 + 2
            and not any(l.i in named for l in o.page.lines if level(l, o.page.lines[d[3]]))]
    if not over:
        return None
    best = max(over, key=lambda d: (o.page.lines[d[3]].y1, d[1]))
    top = o.page.lines[best[3]].y1
    if any(top - 1 < other.first.y0 < o.first.y0 - 1 for other in dated):
        return None
    return best[0]


def value_zone(o):
    """The stretches of text where this name's measured value may be printed, in the order they are searched (dates blanked)."""
    page = o.page
    spans = [(o.e, o.last.end)]

    def right_of(line):
        for other in sorted((l for l in page.lines if l is not line and level(l, line) and l.x0 >= line.x1 - 2), key=lambda l: l.x0):
            if other.i in o.named:
                return
            spans.append((other.start, other.end))

    for line in o.lines:                                            # a wrapped name: the value is level with any of its lines
        right_of(line)
    for line in o.entry()[1]:
        spans.append((line.start, line.end))
        right_of(line)
    line = o.last
    while True:                                                     # a card: the value under its name, past a wider gap
        other = _next(page, line, 1)
        if other is None or _gap(line, other) > CARD_REACH * min(line.h, other.h) or other.i in o.named:
            break
        spans.append((other.start, other.end))
        right_of(other)
        line = other
    spans.append((o.first.start, o.s))
    return [_DATE.sub(lambda m: ' ' * len(m.group()), page.text[a:b]) for a, b in spans if b > a]
