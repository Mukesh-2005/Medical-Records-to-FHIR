"""Stage 1 prep: turn the OCR cache + the fax page images into one record per page (what every Stage 1 step reads).
Run:    python tools/stage1_prep.py [--workers 2]
Reads:  stage1_out/ocr_cache/<bundle>.ocr.json, bundles/<kind>/<bundle>.fax.pdf    (NOT the clean PDFs, NOT the truth)
Writes: stage1_out/page_records/<bundle>.pkl  (new folder only; safe to re-run, finished bundles are skipped)
Per page: text, OCR confidence, header/footer text (by position), page markers (3 generic formats), document-id-like tokens,
          a font-size estimate from word-box heights, blank-page ink ratio, and the image-layout feature vector (classifier C).
Markers are found GENERICALLY (not per layout): 'Page x of y', 'x/y' in the footer band, 'Pg x', and the fax-strip 'P.x/y'."""
import os
import json, os, re, sys, pickle, collections, time, argparse, ctypes
import numpy as np
import pymupdf
from PIL import Image, ImageFilter
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage1_pages as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles'); OCRC = os.path.join(ROOT, 'stage1_out', 'ocr_cache'); OUT = os.path.join(ROOT, 'stage1_out', 'page_records')
DIG = r'[0-9lIO|oSB]'            # digits as OCR may garble them
RX_PAGE = re.compile(rf'Page\s*({DIG}{{1,3}})\s*[o0]f\s*({DIG}{{1,3}})', re.I)
RX_SLASH = re.compile(r'(?<![\d/])([0-9lIO|]{1,2})\s*/\s*([0-9lIO|]{1,2})(?![\d/])')
RX_PG = re.compile(r'\bPg\.?\s*([0-9lIO|]{1,3})\b', re.I)
RX_ID = re.compile(r'(?<![A-Z0-9/\-])(?=[A-Z0-9/\-]{6,}(?![A-Z0-9/\-]))(?=[A-Z0-9/\-]*[A-Z])(?=(?:[A-Z/\-]*\d){3})[A-Z0-9/\-]+')
HDR_BELOW, FTR_ABOVE = 0.13, 0.88


def num(s):
    try: return int(s.translate(S.OCR_FIX))
    except ValueError: return None


def find_markers(text, header_text, footer_text):
    out = []
    for m in RX_PAGE.finditer(text):
        x, y = num(m.group(1)), num(m.group(2))
        if x and y and 1 <= x <= y <= 99: out.append(dict(kind='page_x_of_y', x=x, y=y))
    for m in RX_SLASH.finditer(footer_text):
        x, y = num(m.group(1)), num(m.group(2))
        if x and y and 1 <= x <= y <= 99: out.append(dict(kind='slash', x=x, y=y))
    for m in RX_PG.finditer(footer_text):
        x = num(m.group(1))
        if x and 1 <= x <= 99: out.append(dict(kind='pg', x=x, y=0))
    for m in S.MARK2.finditer(header_text):                      # fax-strip 'P.1/3' (pages of the transmission, not of the document)
        x, y = num(m.group(1)), num(m.group(2))
        if x and y and 1 <= x <= y <= 99: out.append(dict(kind='fax_strip', x=x, y=y))
    return out


def image_features(g):
    """Layout-only features of the page image (the same idea as the old classifier C): never reads words."""
    a = g.astype(np.float32)
    bg = np.minimum(np.percentile(a, 80, axis=1)[:, None], np.percentile(a, 80, axis=0)[None, :])
    d = np.clip(bg - a, 0, 255) / 255.0
    im = Image.fromarray((d * 255).astype(np.uint8))
    thumb = np.asarray(im.filter(ImageFilter.GaussianBlur(5)).resize((24, 31), Image.BILINEAR), np.float32).flatten() / 255.0
    ink = d > 0.18; H, W = ink.shape
    grid = np.array([ink[i * H // 10:(i + 1) * H // 10, j * W // 8:(j + 1) * W // 8].mean() for i in range(10) for j in range(8)])
    rows = np.array([ink[i * H // 40:(i + 1) * H // 40].mean() for i in range(40)]); cols = np.array([ink[:, j * W // 30:(j + 1) * W // 30].mean() for j in range(30)])
    rowfrac = ink.mean(axis=1)
    sc = np.array([ink.mean(), ink[:int(H * .12)].mean(), (rowfrac > 0.4).mean(), (ink.mean(axis=0) > 0.4).mean(), rowfrac.std(), (rowfrac > 0.02).mean()])
    return np.concatenate([thumb, grid, rows, cols, sc]).astype(np.float32)


def build(name, kind):
    final = os.path.join(OUT, name + '.pkl')
    if os.path.exists(final): return name, 0
    o = json.load(open(os.path.join(OCRC, name + '.ocr.json'), encoding='utf-8'))
    doc = pymupdf.open(os.path.join(B, kind, name + '.fax.pdf')); recs = []
    for p in o['pages']:
        H = p['height']; lines = collections.OrderedDict()
        for w in p['words']: lines.setdefault((w[6], w[7], w[8]), []).append(w)
        ls = [(min(x[1] for x in ws) / H, max(x[1] + x[3] for x in ws) / H, ' '.join(x[5] for x in sorted(ws, key=lambda z: z[0]))) for ws in lines.values()]
        hdr = ' '.join(l[2] for l in ls if l[0] < HDR_BELOW); ftr = ' '.join(l[2] for l in ls if l[1] > FTR_ABOVE)
        g = S.gray_array(doc[p['page'] - 1]); ink = S.ink_features(g)
        ids = sorted(set(RX_ID.findall((hdr + ' ' + ftr).upper())))
        recs.append(dict(bundle=name, page=p['page'], text=p['text'], mean_conf=p['mean_conf'], n_words=p['n_words'], header_text=hdr, footer_text=ftr,
                         markers=find_markers(p['text'], hdr, ftr), ids=ids, font_size_max=round(max([w[3] for w in p['words']] or [0]) / 4.17, 1),
                         inked_block_ratio=ink['inked_block_ratio'], dark_pixel_ratio=ink['dark_pixel_ratio'], cfeat=image_features(g)))
    pickle.dump(recs, open(final + '.tmp', 'wb')); os.replace(final + '.tmp', final)
    return name, len(recs)


def _init():
    try: ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception: pass


def _job(a): return build(*a)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--workers', type=int, default=2); a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8')); jobs = [(b['name'], b['kind']) for b in M['bundles']]
    t0 = time.time(); n = 0
    with Pool(a.workers, initializer=_init) as pool:
        for name, k in pool.imap_unordered(_job, jobs):
            n += 1
            if n % 10 == 0 or n == len(jobs): print(f'{n}/{len(jobs)} bundles  ({time.time() - t0:.0f}s)', flush=True)
    print('ALL DONE', flush=True)
