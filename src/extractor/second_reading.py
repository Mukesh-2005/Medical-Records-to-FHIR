"""Phase 4, round 7, the owner's fallback (switch CHANGE7_J2): a SECOND reading of the line of every lab read from a scanned page. It decides nothing (s7_review never accepts such a lab);
it leaves a mark that says whether the two readings agree, for the person who checks.

The first reading is the pipeline's own OCR (the page at 150 dpi grey, enlarged x2, Tesseract psm 4). The second cuts the fact's printed line, from the value to its end, out of the same
picture, enlarges it x2 and reads it in single-line mode (psm 7). They AGREE only when the second holds the value, the printed unit and the printed range exactly (spaces ignored).
This is the method measured as J2 in docs/phase4_round6_results.md. It is the same engine twice: it can repeat an error of the first reading."""
import collections
import difflib
import os
import re
import subprocess
import tempfile

from extractor import switches

AGREED, DIFFERS = 'second_reading_agreed', 'second_reading_differs'
FACTOR, PAD = 2.0, 14


def _squash(text):
    return re.sub(r'\s+', '', text or '')


def _runs(tokens, longest):
    return {''.join(tokens[i:i + n]) for n in range(1, longest + 1) for i in range(len(tokens) - n + 1)}


def agrees(value, second):
    """The second reading holds the fact's value as a whole token, and its printed unit and range as whole tokens or runs of neighbouring ones."""
    tokens = [t for t in re.split(r'\s+', second.strip()) if t]
    number = str(value.get('value') or '')
    if not number or number not in {t.strip('<>=\u2264\u2265,;') for t in tokens}:
        return False
    unit = _squash(value.get('unit_printed') or value.get('unit'))
    if unit and unit not in _runs(tokens, 3):
        return False
    ref = _squash(value.get('ref_printed'))
    return not ref or ref in _runs(tokens, 5)


def row_from_value(page_text, span_start, ocr_words, value):
    """The OCR words of the printed line that holds the fact (the OCR line most like it, spaces ignored), from the word that holds the value; None when there is no line."""
    lines = collections.OrderedDict()
    for w in ocr_words:
        lines.setdefault((w[6], w[7], w[8]), []).append(w)
    offset = 0
    for text in page_text.split('\n'):
        if offset <= span_start <= offset + len(text):
            want = _squash(text)
            best = max((sorted(ws, key=lambda w: w[0]) for ws in lines.values()),
                       key=lambda ws: difflib.SequenceMatcher(None, want, _squash(' '.join(w[5] for w in ws)), autojunk=False).ratio(), default=None)
            if best is None:
                return None
            number = str(value or '')
            return best[next((i for i, w in enumerate(best) if number and number in w[5]), 0):]
        offset += len(text) + 1
    return None


class _Reader:
    """read(page_no, words) -> the text of one Tesseract single-line reading of the box round the words. The page picture is made once."""

    def __init__(self, pdf, folder):
        self.pdf, self.folder, self.page_no, self.picture = pdf, folder, None, None

    def __call__(self, page_no, words):
        import numpy as np
        import pymupdf
        from PIL import Image
        from stage1_ocr_all import DPI, SCALE, TESS                    # the pipeline's own render and engine (tools/)
        if page_no != self.page_no:
            with pymupdf.open(self.pdf) as doc:
                pm = doc[page_no - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
                img = Image.fromarray(np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width).copy())
            self.picture, self.page_no = img.resize((img.width * SCALE, img.height * SCALE), Image.LANCZOS), page_no
        x0, y0 = min(w[0] for w in words) - PAD, min(w[1] for w in words) - PAD
        x1, y1 = max(w[0] + w[2] for w in words) + PAD, max(w[1] + w[3] for w in words) + PAD
        crop = self.picture.crop((max(0, x0), max(0, y0), min(self.picture.width, x1), min(self.picture.height, y1)))
        crop = crop.resize((int(crop.width * FACTOR), int(crop.height * FACTOR)), Image.LANCZOS)
        path = os.path.join(self.folder, 'second.png')
        crop.save(path)
        done = subprocess.run([TESS, path, 'stdout', '-l', 'eng', '--psm', '7', '-c', 'preserve_interword_spaces=1'], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=dict(os.environ, OMP_THREAD_LIMIT='1'), timeout=120)
        if done.returncode:
            raise RuntimeError(f'tesseract exit {done.returncode}')
        return done.stdout


def mark(facts, extract_pages, ocr, pdf, read=None):
    """Adds AGREED or DIFFERS to every lab read from a scanned page. -> the number of facts that could not be read a second time (they get no mark)."""
    if not switches.on('j2'):
        return 0
    pages = {p['page']: p for p in extract_pages}
    words = {p['page']: p.get('words') or [] for p in ocr}
    wanted = sorted((f for f in facts if f.kind == 'lab' and f.text_source == 'ocr'), key=lambda f: (f.page, f.span_start))
    failed = 0
    with tempfile.TemporaryDirectory(prefix='second_') as folder:
        read = read or _Reader(pdf, folder)
        for f in wanted:
            try:
                row = row_from_value(pages[f.page]['text'], f.span_start, words.get(f.page, []), f.value.get('value'))
                if not row:
                    f.marks.append(DIFFERS)                             # the line is not there to be read again: not confirmed
                    continue
                f.marks.append(AGREED if agrees(f.value, read(f.page, row)) else DIFFERS)
            except Exception:
                failed += 1
    return failed
