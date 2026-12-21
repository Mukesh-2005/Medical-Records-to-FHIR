"""Step 2.7c fix: a test name that runs over two or more lines of one table cell is read whole, or the fact goes to review.

Signals, each general to printed tables and not tied to any hospital:
  * a table puts its values in a column and a gap before them: only such a row is looked at, never a line of running text;
  * drawn borders (digital pages): the lines between two rules, holding one value, are one row, so their words in the name column are one name;
  * without borders (scans): a wrapped line starts where the name starts, has no number in the value column (that would be a row of its
    own), and the run of such lines sits much closer to its own row than to any other line (lines inside a cell are set tighter than rows);
  * wording: a test name never ends with a preposition, a conjunction or an open bracket; a line of capitals beside a mixed-case name is a
    heading; a line just below continues a name that is unfinished, or that line starts in lower case; a line ABOVE is part of it only when the wording shows it.
Outcomes: 'cell' (borders prove it), 'clear' (positions show it; accepted only if the joined name is also an official name, see s7_review),
'doubt' (a line may belong to the name: the name is left as read and the fact goes to review).
"""
import math

NEAR = 2.5          # a wrapped line is at most this many word heights from the line it continues
CLEARER = 1.5       # ... and the next line on the other side is at least this many times further away
GAP = 1.5           # a column gap, as lines.COLUMN_GAP
CONNECTIVES = {'in', 'of', 'by', 'or', 'and', 'per', 'to', 'the', 'for', 'with', 'from', 'on', 'at'}


def unfinished(name):
    """The words show that the name runs on (or began earlier): it ends on a joining word or sign, or its brackets do not pair."""
    last = name.split()[-1].lower() if name.split() else ''
    return last in CONNECTIVES or name.rstrip().endswith(('-', '/', '[', '(')) or name.count('[') != name.count(']') or name.count('(') != name.count(')')


def is_heading(line, name):
    return line.upper() == line and any(c.isalpha() for c in line) and name.upper() != name


def geometry(rows, skew=0.0):
    """Per text line, per word: (left, right, middle height) with the page's tilt taken out. rows: the page's lines of word boxes."""
    a = math.radians(skew)
    cos, sin = math.cos(a), math.sin(a)
    out = []
    for row in rows:
        line = []
        for w in row:
            cx, cy = w[0] + w[2] / 2, w[1] + w[3] / 2
            x = cx * cos + cy * sin
            line.append((x - w[2] / 2, x + w[2] / 2, -cx * sin + cy * cos))
        out.append(line)
    return out


def drawn_rules(page, scale):
    """Horizontal drawn lines of a digital page as (y, left, right) in word-box pixels: lines, thin boxes and the edges of boxes."""
    found = []
    for drawing in page.get_drawings():
        for item in drawing['items']:
            if item[0] == 'l' and abs(item[1].y - item[2].y) < 1:
                found.append((item[1].y, min(item[1].x, item[2].x), max(item[1].x, item[2].x)))
            elif item[0] == 're':
                r = item[1] * page.rotation_matrix
                edges = [(r.y0 + r.y1) / 2] if r.height < 2 else [r.y0, r.y1]
                found += [(y, r.x0, r.x1) for y in edges]
    merged = []
    for y, left, right in sorted((y * scale, a * scale, b * scale) for y, a, b in found):
        for m in merged[::-1]:
            if y - m[0] > 3:
                break
            if left <= m[2] + 3 and right >= m[1] - 3:
                m[1], m[2] = min(m[1], left), max(m[2], right)
                break
        else:
            merged.append([y, left, right])
    return [tuple(m) for m in merged if m[2] - m[1] > 20]


def _middle(line):
    return sum(w[2] for w in line) / len(line)


def is_table_row(geo, i, value_word, tall, value_lefts):
    """The value stands in a column: a gap before it, or at least two other results of the page start at the same place."""
    x = geo[i][value_word][0]
    gap = value_word > 0 and x - geo[i][value_word - 1][1] > GAP * tall
    return gap or sum(abs(v - x) <= tall for v in value_lefts) >= 3


def cell_lines(geo, rules, i, left, value_left, value_right, tall):
    """-> [(line, first word, past last word)] of the other lines of this row's bordered cell, or None when no borders prove a cell."""
    y, probe = _middle(geo[i]), left + tall / 2
    across = [r[0] for r in rules if r[1] <= probe <= r[2]]
    above, below = [r for r in across if r < y], [r for r in across if r > y]
    if not above or not below:
        return None
    top, bottom = max(above), min(below)
    inside = [j for j, line in enumerate(geo) if line and top < _middle(line) < bottom]
    holds_value = [j for j in inside if any(w[0] < value_right + tall and w[1] > value_left - tall for w in geo[j])]
    if holds_value != [i]:                                  # several results between two borders: the borders do not separate rows
        return None
    out = []
    for j in inside:
        if j == i:
            continue
        words = [k for k, w in enumerate(geo[j]) if w[0] >= left - tall and w[1] <= value_left - 0.5 * tall]
        if words:
            out.append((j, words[0], words[-1] + 1))
    return out


def _first_chunk(words, value_left, tall):
    """How many words, from the start of a line, make its first cell: up to a column gap or the value column."""
    n = 0
    while n < len(words) and words[n][1] <= value_left - 0.5 * tall and (not n or words[n][0] - words[n - 1][1] <= GAP * tall):
        n += 1
    return n


def neighbour_lines(geo, i, left, value_left, tall, own_row):
    """-> ([(line, first word, past last word)] clearly belonging to row i, whether some line might but it is not clear).
    A run of lines that start where the name starts, each close to the one before and none a row or heading itself, on either side.
    The run is the row's own when the line beyond it is clearly further away than the lines of the run are from each other.
    own_row(j): line j is a row or a heading of its own."""
    taken, doubt = [], False
    for step in (-1, 1):
        run, inner, last, j = [], 0.0, i, i + step
        while 0 <= j < len(geo) and geo[j]:
            if geo[j][0][0] >= value_left:                 # wholly right of the name column (a side panel): says nothing about the name
                j += step
                continue
            if own_row(j):
                break
            d = abs(_middle(geo[j]) - _middle(geo[last]))
            words = _first_chunk(geo[j], value_left, tall)
            if d > NEAR * tall or abs(geo[j][0][0] - left) > tall or not words:
                break
            run.append((j, 0, words))
            inner, last, j = max(inner, d), j, j + step
        if not run:
            continue
        while 0 <= j < len(geo) and geo[j] and geo[j][0][0] >= value_left:
            j += step
        other = abs(_middle(geo[j]) - _middle(geo[last])) if 0 <= j < len(geo) and geo[j] else math.inf
        if other >= CLEARER * inner:
            taken += run
        elif inner < CLEARER * other:                      # not clearly the other line's either
            doubt = True
    return sorted(taken), doubt
