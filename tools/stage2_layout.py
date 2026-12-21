"""Stage 2, shared page geometry: turn OCR word boxes back into visual rows and cells.
Why: the OCR engine's own line order is not reliable (it sometimes reads a table's left columns first and the right columns later),
and fax pages are slightly rotated, so words of one table row are not at the same height. Nothing here depends on any layout."""
import re, unicodedata
import numpy as np


def words_of(page):
    """Tesseract cache page -> list of dicts with box centre (cx, cy), size and text."""
    return [dict(x=w[0], y=w[1], w=w[2], h=w[3], conf=w[4], text=w[5], cx=w[0] + w[2] / 2, cy=w[1] + w[3] / 2) for w in page['words']]


def skew_slope(words):
    """The page's tilt: try small angles and keep the one that packs word centres into the sharpest horizontal rows."""
    if len(words) < 8: return 0.0
    x = np.array([w['cx'] for w in words]); y = np.array([w['cy'] for w in words]); h = max(float(np.median([w['h'] for w in words])), 8.0)
    def sharpness(s):
        v = y - s * x; d = (v[:, None] - v[None, :]) / (0.25 * h); return float(np.exp(-0.5 * d * d).sum())
    slopes = np.tan(np.radians(np.arange(-2.0, 2.01, 0.1)))
    return float(max(slopes, key=sharpness))


def rows_of(words, gap=1.1, slope=None):
    """Visual rows from top to bottom; each row is a list of cells (left to right); each cell is a list of words.
    A new cell starts where the horizontal gap is larger than `gap` times the usual word height."""
    if not words: return []
    s = skew_slope(words) if slope is None else slope; h = max(float(np.median([w['h'] for w in words])), 8.0)
    items = sorted(words, key=lambda w: w['cy'] - s * w['cx']); rows = []
    for w in items:
        v = w['cy'] - s * w['cx']
        if rows and v - rows[-1][0] / len(rows[-1][1]) < 0.55 * h: rows[-1][0] += v; rows[-1][1].append(w)
        else: rows.append([v, [w]])
    out = []
    for _, ws in rows:
        ws.sort(key=lambda w: w['x']); cells = [[ws[0]]]
        for w in ws[1:]:
            last = cells[-1][-1]
            if w['x'] - (last['x'] + last['w']) > gap * h: cells.append([w])
            else: cells[-1].append(w)
        out.append(cells)
    return out


def words_of_second(page, scale):
    """Second OCR reader (RapidOCR): it returns text boxes, often one per table cell. Split each box into words (positions in proportion
    to the characters), re-insert the spaces it drops around decimal numbers, and scale its pixels to the first reader's pixels."""
    out = []
    for ln in page['lines']:
        t = unicodedata.normalize('NFKC', ln['text'])
        t = re.sub(r'(\d\.\d+)(?=[A-Za-z%])', r'\1 ', t); t = re.sub(r'(?<=[A-Za-z)])(?=\d+\.\d)', ' ', t)
        l, top, r, bot = (v * scale for v in ln['box']); per = (r - l) / max(len(t), 1)
        for m in re.finditer(r'\S+', t):
            x = l + m.start() * per; w = (m.end() - m.start()) * per; h = (bot - top) * 0.75
            out.append(dict(x=x, y=top, w=w, h=h, conf=100 * ln['score'], text=m.group(), cx=x + w / 2, cy=(top + bot) / 2))
    return out


def row_words(row): return [w for c in row for w in c]


def row_text(row, sep='   '): return sep.join(' '.join(w['text'] for w in c) for c in row)
