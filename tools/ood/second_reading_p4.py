"""Phase 4, round 6, step 2 (candidate J): a SECOND, independent reading of the place of every accepted lab fact read from a scan. Measuring only; nothing under src/ changes.

The first reading is the pipeline's own OCR (150 dpi grey page, enlarged x2, Tesseract psm 4). The second reading cuts the fact's printed row (or the part from the value to the end of the line) out of the same
picture, enlarges it by another factor and reads it again with Tesseract in single-line mode (psm 7). The fact AGREES only when the second reading holds its value token, its printed unit and its printed range
(and, for the option with the name, its name words) exactly (spaces ignored). A fact that disagrees would go to review.

Options (all run on this 8 GB laptop with Tesseract, one process at a time; RapidOCR / OpenCV is blocked by Windows Application Control and is not used):
    J1  the whole row, enlarged x1.5 on the OCR picture (x3 of the 150 dpi render), psm 7
    J2  from the value token to the end of the line, enlarged x2 (x4 of the render), psm 7
    J3  the whole page, enlarged x1.5, psm 6 (a whole-page second reader); run on a SAMPLE of pages only, for time and memory
    J1N J1 where the row's name words must also be found (the name place is read twice as well)

    python tools/ood/second_reading_p4.py run J1 fax            writes reread_J1_fax.json under --out (fact_id -> agree)
    python tools/ood/second_reading_p4.py sample J3 fax --pages 12   time per page and lowest free memory of a whole-page option on a sample
"""
import argparse
import collections
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import memprobe
import pymupdf
from PIL import Image
import numpy as np

import blind_spot_p4 as BS

TESS = r'C:/Program Files/Tesseract-OCR/tesseract.exe'
OUT = 'data/runs/p4_round6'
DPI, SCALE = 150, 2                 # the pipeline's own render and enlargement (tools/stage1_ocr_all.py)
TMP = os.path.join(tempfile.gettempdir(), 'p4_second_reading')
os.makedirs(TMP, exist_ok=True)
PAD = 14


def squash_all(text):
    return re.sub(r'\s+', '', text or '')


def page_picture(doc, page_no):
    """The page as the first reader saw it: 150 dpi grey, enlarged x2 (LANCZOS)."""
    pm = doc[page_no - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    img = Image.fromarray(np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width))
    return img.resize((img.width * SCALE, img.height * SCALE), Image.LANCZOS)


def tesseract(img, psm, tag):
    path = os.path.join(TMP, f'{tag}.png')
    img.save(path)
    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    r = subprocess.run([TESS, path, 'stdout', '-l', 'eng', '--psm', str(psm), '-c', 'preserve_interword_spaces=1'], capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=120)
    return r.stdout


def lines_of(ocr_page):
    by = collections.OrderedDict()
    for w in ocr_page['words']:
        by.setdefault((w[6], w[7], w[8]), []).append(w)
    return [sorted(v, key=lambda w: w[0]) for v in by.values()]


def row_words(extract_text, span_start, ocr_lines):
    """The OCR words of the printed line that holds the fact (line found by the same words, spaces ignored)."""
    lines = extract_text.split('\n')
    offset = 0
    for l in lines:
        if offset <= span_start <= offset + len(l):
            want = squash_all(l)
            best = max(ocr_lines, key=lambda ws: difflib.SequenceMatcher(None, want, squash_all(' '.join(w[5] for w in ws)), autojunk=False).ratio(), default=None)
            return best
        offset += len(l) + 1
    return None


def box(words):
    x0, y0 = min(w[0] for w in words), min(w[1] for w in words)
    x1, y1 = max(w[0] + w[2] for w in words), max(w[1] + w[3] for w in words)
    return x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD


def runs_of(tokens, longest):
    """Every run of 1 to `longest` neighbouring tokens, joined without spaces."""
    return {''.join(tokens[i:i + n]) for n in range(1, longest + 1) for i in range(len(tokens) - n + 1)}


def agrees(f, second, with_name=False):
    """The second reading holds the fact's value token, printed unit and printed range as whole tokens (or runs of neighbouring tokens), exactly."""
    v = f['value']
    tokens = [t for t in re.split(r'\s+', second.strip()) if t]
    value = str(v.get('value') or '')
    if not value or value not in {t.strip('<>=\u2264\u2265,;') for t in tokens}:
        return False
    unit = squash_all(v.get('unit_printed') or v.get('unit'))
    if unit and unit not in runs_of(tokens, 3):
        return False
    ref = squash_all(v.get('ref_printed'))
    if ref and ref not in runs_of(tokens, 5):
        return False
    if with_name:
        words = re.findall(r'[A-Za-z]{3,}', v.get('name') or '')
        if words and not all(w.lower() in second.lower() for w in words):
            return False
    return True


def run(option, kind, out):
    watch = memprobe.Watch(250, stop_report=os.path.join(out, f'reread_{option}_{kind}.stopped.txt')).start()
    seconds, pages_done, result, started = 0.0, 0, {}, time.time()
    for p in BS.packets(kind):
        ocr = BS.J(os.path.join(p['folder'], 'ocr_pages.json'))
        ocr_pages = {q['page']: q for q in ocr['pages']}
        wanted = collections.defaultdict(list)
        for f in p['facts']:
            if f['status'] == 'accepted' and f['kind'] == 'lab' and p['pages'][f['page']].get('text_source') == 'ocr':
                wanted[f['page']].append(f)
        if not wanted:
            continue
        with pymupdf.open(ocr['pdf']) as doc:
            for page_no, facts in sorted(wanted.items()):
                t0 = time.time()
                img = page_picture(doc, page_no)
                ocr_lines = lines_of(ocr_pages[page_no])
                for f in facts:
                    ws = row_words(p['pages'][page_no]['text'], f['span_start'], ocr_lines)
                    if not ws:
                        result[str(f['fact_id'])] = dict(agree=False, why='row not found')
                        continue
                    if option == 'J2':
                        v = str(f['value'].get('value') or '')
                        start = next((i for i, w in enumerate(ws) if v and v in w[5]), 0)
                        ws = ws[start:]
                        factor = 2.0
                    else:
                        factor = 1.5
                    x0, y0, x1, y1 = box(ws)
                    crop = img.crop((max(0, x0), max(0, y0), min(img.width, x1), min(img.height, y1)))
                    crop = crop.resize((int(crop.width * factor), int(crop.height * factor)), Image.LANCZOS)
                    second = tesseract(crop, 7, f'{option}_{kind}')
                    result[str(f['fact_id'])] = dict(agree=agrees(f, second, with_name=option == 'J1N'))
                seconds += time.time() - t0
                pages_done += 1
                watch.progress = f'{kind} page {pages_done}'
    watch.stop()
    summary = dict(option=option, kind=kind, facts=len(result), agree=sum(r['agree'] for r in result.values()), pages=pages_done, seconds=round(seconds, 1),
                   seconds_per_page=round(seconds / max(pages_done, 1), 2), lowest_free_mb=watch.lowest, start_free_mb=None)
    json.dump(result, open(os.path.join(out, f'reread_{option}_{kind}.json'), 'w', encoding='utf-8'))
    json.dump(summary, open(os.path.join(out, f'reread_{option}_{kind}.summary.json'), 'w', encoding='utf-8'))
    print(summary)


def sample(option, kind, pages, out):
    """A whole-page second reader (J3) on a sample of pages: time per page and lowest free memory, and how many of the sampled facts it agrees with."""
    watch = memprobe.Watch(250).start()
    start_free = memprobe.free_mb()
    done, seconds, agree, total = 0, 0.0, 0, 0
    for p in BS.packets(kind):
        ocr = BS.J(os.path.join(p['folder'], 'ocr_pages.json'))
        wanted = collections.defaultdict(list)
        for f in p['facts']:
            if f['status'] == 'accepted' and f['kind'] == 'lab' and p['pages'][f['page']].get('text_source') == 'ocr':
                wanted[f['page']].append(f)
        with pymupdf.open(ocr['pdf']) as doc:
            for page_no, facts in sorted(wanted.items())[:2]:
                if done >= pages:
                    break
                t0 = time.time()
                img = page_picture(doc, page_no)
                img = img.resize((int(img.width * 1.5), int(img.height * 1.5)), Image.LANCZOS)
                second = tesseract(img, 6, 'J3_page')
                seconds += time.time() - t0
                done += 1
                for f in facts:
                    total += 1
                    agree += agrees(f, second)
        if done >= pages:
            break
    watch.stop()
    print(dict(option=option, kind=kind, pages=done, seconds_per_page=round(seconds / max(done, 1), 2), start_free_mb=start_free, lowest_free_mb=watch.lowest, facts_in_sample=total,
               agree_loose=agree, note='loose: any line of the page may supply a token; an upper bound for agreement'))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['run', 'sample'])
    ap.add_argument('option')
    ap.add_argument('kind')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--pages', type=int, default=12)
    a = ap.parse_args()
    if a.command == 'run':
        run(a.option, a.kind, a.out)
    else:
        sample(a.option, a.kind, a.pages, a.out)
