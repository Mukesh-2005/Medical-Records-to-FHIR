"""Tilt-tolerant text lines from OCR word boxes (Step 2.5b).

Signal: the printed lines of a page are parallel, so the median slope of the text lines Tesseract found is the page's tilt (skew). The word
centres are rotated back by that angle before words are grouped into rows, so a wide table row stays one row on a tilted scan. A level page
(skew near 0) is grouped as before. This holds at any hospital: it uses only the geometry of printed lines, nothing about their wording.
"""
import math
import statistics

MIN_WORDS_PER_LINE = 6          # a line shorter than this gives a noisy slope
MIN_LINES = 3                   # fewer lines than this: the page is taken as level
MAX_DEGREES = 8.0               # a larger estimate is treated as unreliable (the page is taken as level)
ROW_GAP = 0.6                   # a new row starts when the rotated centre is this many median word heights below the previous word


def skew_degrees(words):
    """Page tilt in degrees (positive = text runs downhill to the right). words: [left, top, width, height, conf, text, block, par, line]."""
    by_line = {}
    for w in words:
        by_line.setdefault((w[6], w[7], w[8]), []).append(w)
    angles = []
    for line in by_line.values():
        if len(line) < MIN_WORDS_PER_LINE:
            continue
        xs = [w[0] + w[2] / 2 for w in line]
        ys = [w[1] + w[3] / 2 for w in line]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        if var <= 0 or max(xs) - min(xs) < 200:
            continue
        angles.append(math.degrees(math.atan(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var)))
    if len(angles) < MIN_LINES:
        return 0.0
    angle = statistics.median(angles)
    return angle if abs(angle) <= MAX_DEGREES else 0.0


def text_lines(words, skew=None):
    """-> (list of lines, each a list of words left to right in the rotated frame, skew in degrees)."""
    if not words:
        return [], 0.0
    skew = skew_degrees(words) if skew is None else skew
    a = math.radians(skew)
    cos, sin = math.cos(a), math.sin(a)
    placed = []
    for w in words:
        cx, cy = w[0] + w[2] / 2, w[1] + w[3] / 2
        placed.append((-cx * sin + cy * cos, cx * cos + cy * sin, w))     # (rotated y, rotated x, word)
    tall = statistics.median(w[3] for w in words)
    lines, at = [], None
    for y, x, w in sorted(placed, key=lambda p: p[0]):
        if at is None or y - at > ROW_GAP * tall:
            lines.append([])
            at = y
        lines[-1].append((x, w))
        at = y if len(lines[-1]) == 1 else at * 0.8 + y * 0.2              # follow the row's own height a little
    return [[w for x, w in sorted(line, key=lambda p: p[0])] for line in lines], skew


def word_confidences(printed):
    """[start, end, confidence] of every word in the page text made of `printed` lines (joined as page_text joins them)."""
    out, offset = [], 0
    for line in printed:
        for w in line:
            out.append([offset, offset + len(w[5]), w[4]])
            offset += len(w[5]) + 1
    return out


def page_text(words):
    """(text with one printed line per text line, skew degrees)."""
    lines, skew = text_lines(words)
    return '\n'.join(' '.join(w[5] for w in line) for line in lines), skew


COLUMN_GAP = 1.5     # a gap wider than this many word heights between two words on one line is a gap between table columns, not between words


def column_breaks(lines, tall):
    """Offsets in the page text (lines joined by one newline, words by one space) of every word that follows a column-sized gap.
    Signal: in a printed table the cells of a row are separated by far more than a word space (measured on the layout: a word gap is under one
    word height, a column gap well over two), so a name never runs across one. Holds for any hospital that prints a table."""
    out, offset = [], 0
    for line in lines:
        for i, w in enumerate(line):
            if i and w[0] - (line[i - 1][0] + line[i - 1][2]) > COLUMN_GAP * tall:
                out.append(offset)
            offset += len(w[5]) + 1
    return out


def page_text_and_breaks(words):
    """(text, skew degrees, column breaks) for OCR words, as page_text plus the column breaks of the same lines."""
    lines, skew = text_lines(words)
    tall = statistics.median(w[3] for w in words)
    return '\n'.join(' '.join(w[5] for w in line) for line in lines), skew, column_breaks(lines, tall)
