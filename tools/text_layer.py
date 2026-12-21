"""SWITCHED OFF (ENABLED = False): one pass-mark line was missed, FAILURES I49. Kept so that the scorer can still measure it.

Phase 2 Step 2.3: read a page's own text (its "text layer") when it is a digital page; otherwise OCR it as before.

Signal: a digital page carries its own characters and no large picture; a scan IS a large picture, whoever made it. So this should
hold on a packet from a different hospital. A page uses its text layer only when all three hold:
  - at least 20 visible words (invisible text, such as a scanner's hidden OCR, does not count);
  - no real picture (32 pixels wide or more) covers more than 10% of the page (logos and signatures are smaller);
  - at least 90% of the characters are ordinary letters, digits, punctuation or symbols (guards against broken fonts).
Otherwise the whole page is OCRed. A page is never read half from each.

The words are returned in the same shape as the OCR words (positions on the 150 dpi x2 picture, grouped into printed lines), so
the later steps need no change. Layer word boxes are taller than OCR's tight boxes, and the boundary model looks at text size, so
heights are multiplied by one factor measured on my own training bundles (never on an outside packet).
"""
import json
import os
import unicodedata
from multiprocessing import Pool

import pymupdf

import stage1_ocr_all as OCR

ENABLED = False          # OCR reads every page; do not switch on without a new pass mark
MIN_WORDS = 20
MAX_PICTURE = 0.10       # share of the page one real picture may cover
MIN_PICTURE_PIXELS = 32  # narrower than this is a placeholder, not a picture
MIN_ORDINARY = 0.90
HEIGHT_FACTOR = 0.78     # median OCR/layer word height, 64,696 words of my round-3 training bundles (0.71 and 0.83 by layout)


def visible_words(page):
    """(rect on the page as displayed, word) for every word a reader can see."""
    hidden = [pymupdf.Rect(s['bbox']) for s in page.get_texttrace() if s['type'] == 3 or s['opacity'] == 0]
    found = []
    for x0, y0, x1, y1, word, *_ in page.get_text('words'):
        middle = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if not any(middle in h for h in hidden):
            found.append((pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix, word))
    return found


def uses_text_layer(page, words=None):
    words = visible_words(page) if words is None else words
    if len(words) < MIN_WORDS:
        return False
    area = abs(page.rect)
    for picture in page.get_image_info():
        shown = pymupdf.Rect(picture['bbox']) * page.rotation_matrix & page.rect
        if picture['width'] >= MIN_PICTURE_PIXELS and abs(shown) / area > MAX_PICTURE:
            return False
    characters = ''.join(w for _, w in words)
    ordinary = sum(unicodedata.category(c)[0] in 'LNPS' and c != '�' for c in characters)
    return ordinary >= MIN_ORDINARY * len(characters)


def printed_lines(words):
    """Words ([left, top, width, height, ...]) grouped into printed lines, top to bottom, each left to right."""
    lines, at = [], None
    tall = sorted(w[3] for w in words)[len(words) // 2] if words else 0
    for w in sorted(words, key=lambda w: w[1] + w[3] / 2):
        middle = w[1] + w[3] / 2
        if at is None or middle - at > 0.6 * tall:
            lines.append([])
            at = middle
        lines[-1].append(w)
    return [sorted(line, key=lambda w: w[0]) for line in lines]


def layer_page(page, words=None):
    """The page record in the OCR record's shape, built from the text layer."""
    words = visible_words(page) if words is None else words
    size = (page.rect * pymupdf.Matrix(OCR.DPI / 72, OCR.DPI / 72)).irect
    width, height = size.width * OCR.SCALE, size.height * OCR.SCALE
    scale = width / page.rect.width
    boxes = []
    for rect, word in words:
        tall = rect.height * scale
        kept = tall * HEIGHT_FACTOR
        boxes.append([round(rect.x0 * scale), round(rect.y0 * scale + (tall - kept) / 2), round(rect.width * scale), round(kept), 100.0, word])
    lines = printed_lines(boxes)
    out = [w + [1, 1, n] for n, line in enumerate(lines, 1) for w in line]          # block, paragraph, line: as Tesseract gives them
    return dict(page=page.number + 1, width=width, height=height, text='\n'.join(' '.join(w[5] for w in line) for line in lines),
                mean_conf=100.0, n_words=len(out), words=out, seconds=0.0, error=None, source='text_layer')


def apply(pdf, ocr_pages):
    """The OCR page list with every digital page replaced by its text layer (for scoring both readers from one OCR run)."""
    pages = []
    with pymupdf.open(pdf) as doc:
        for p in ocr_pages:
            page = doc[p['page'] - 1]
            words = visible_words(page)
            pages.append(layer_page(page, words) if uses_text_layer(page, words) else dict(p, source='ocr'))
    return pages


def read_pages(pdf, out_dir, workers=2):
    """Every page of a new PDF: the text layer where the page qualifies, OCR (cached in out_dir/ocr_pages.json) for the rest."""
    pages, todo = {}, []
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc):
            words = visible_words(page) if ENABLED else []
            if ENABLED and uses_text_layer(page, words):
                pages[i + 1] = layer_page(page, words)
            else:
                todo.append(i + 1)
    cache = os.path.join(out_dir, 'ocr_pages.json')
    done = {}
    if os.path.exists(cache):
        with open(cache, encoding='utf-8') as f:
            done = {p['page']: p for p in json.load(f)['pages']}
    missing = [n for n in todo if n not in done]
    if missing:
        with Pool(workers, initializer=OCR.init_worker) as pool:
            done.update({p['page']: p for p in pool.map(OCR.ocr_page, [(pdf, n - 1) for n in missing])})
        with open(cache, 'w', encoding='utf-8') as f:
            json.dump(dict(pdf=pdf, pages=[done[n] for n in sorted(done)]), f)
    pages.update({n: dict(done[n], source='ocr') for n in todo})
    return [pages[n] for n in sorted(pages)]
