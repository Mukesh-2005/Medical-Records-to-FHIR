"""OCR every FAX page of every bundle once and cache the result (resumable, low priority, round order).

Run:   python tools/stage1_ocr_all.py [--workers N] [--only NAME ...] [--bench]
Reads: bundles/manifest.json, bundles/<kind>/<name>.fax.pdf   (and <name>.clean.pdf ONLY to report OCR quality; never used as input to later steps)
Writes (new folder only): stage1_out/ocr_cache/<name>.ocr.json, progress.json, run.log   Nothing else is touched.

Same OCR settings as Stage 1: page rendered at 150 dpi grey, enlarged x2, Tesseract --psm 4 (measured best earlier).
Each page keeps: text, mean confidence, and EVERY WORD with its box + confidence (Stage 2 needs the boxes for provenance).
Order: round 1 (test_pure, test_mixed, train_pure), round 2, round 3, then the 3 stress bundles last. Duplicates skipped.
Safe to stop and restart at any time: finished bundles are skipped, a partly done bundle continues from its last checkpoint.
Runs at BELOW-NORMAL priority and asks Windows not to sleep while it works (released when it ends)."""
import os
import json, os, sys, time, subprocess, tempfile, collections, ctypes, argparse, re
sys.stdout.reconfigure(encoding='utf-8')
import numpy as np
import pymupdf
from PIL import Image
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles')
OUT = os.path.join(ROOT, 'stage1_out', 'ocr_cache')
TESS = r'C:/Program Files/Tesseract-OCR/tesseract.exe'
DPI, SCALE, PSM = 150, 2, 4
CHECKPOINT_EVERY = 25
BELOW_NORMAL = 0x00004000
ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def set_priority():
    try: ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL)
    except Exception: pass


def init_worker():
    set_priority()
    os.environ.setdefault('OMP_THREAD_LIMIT', '2')


def norm(t): return re.sub(r'[^a-z0-9 ]', '', re.sub(r'\s+', ' ', t.lower())).strip()


def recall(truth, ocr):
    t = collections.Counter(norm(truth).split()); o = collections.Counter(norm(ocr).split())
    tot = sum(t.values()); hit = sum(min(v, o[k]) for k, v in t.items())
    nt = collections.Counter(w for w in norm(truth).split() if any(c.isdigit() for c in w)); nh = sum(min(v, o[k]) for k, v in nt.items())
    return (round(hit / tot, 4) if tot else None), (round(nh / sum(nt.values()), 4) if nt else None)


def page_picture(pdf, i):
    """The picture of page i (from 0) that is read: rendered at DPI in grey, enlarged SCALE times."""
    doc = pymupdf.open(pdf); pg = doc[i]
    pm = pg.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width); doc.close()
    img = Image.fromarray(a); return img.resize((img.width * SCALE, img.height * SCALE), Image.LANCZOS)


def read_picture(img):
    """-> (words [left, top, width, height, conf, text, block, par, line], error or None) of one picture. Retries once on an empty/failed Tesseract run."""
    fd, tmp = tempfile.mkstemp(suffix='.png', prefix=f'ocr{os.getpid()}_'); os.close(fd)
    err = None; rows = []
    try:
        img.save(tmp)
        for attempt in (1, 2):
            try:
                r = subprocess.run([TESS, tmp, 'stdout', '-l', 'eng', '--psm', str(PSM), '-c', 'preserve_interword_spaces=1', 'tsv'],
                                   capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
                rows = [l.split('\t') for l in r.stdout.splitlines()[1:]]
                if r.returncode == 0: err = None; break
                err = f'tesseract exit {r.returncode}: {r.stderr[:120]}'
            except subprocess.TimeoutExpired: err = 'tesseract timeout'
    finally:
        try: os.remove(tmp)
        except OSError: pass
    words = []
    for x in rows:
        if len(x) >= 12 and x[11].strip() and float(x[10]) >= 0:
            words.append([int(x[6]), int(x[7]), int(x[8]), int(x[9]), round(float(x[10]), 1), x[11], int(x[2]), int(x[3]), int(x[4])])  # left,top,w,h,conf,text,block,par,line
    return words, err


def ocr_page(args):
    """args = (pdf_path, page_index). Returns the page record."""
    pdf, i = args
    t0 = time.perf_counter()
    img = page_picture(pdf, i)
    words, err = read_picture(img)
    by = collections.OrderedDict()
    for w in words: by.setdefault((w[6], w[7], w[8]), []).append(w)
    text = '\n'.join(' '.join(w[5] for w in sorted(ws, key=lambda z: z[0])) for ws in by.values())
    conf = round(float(np.mean([w[4] for w in words])), 2) if words else 0.0
    return dict(page=i + 1, width=img.width, height=img.height, text=text, mean_conf=conf, n_words=len(words), words=words, seconds=round(time.perf_counter() - t0, 2), error=err)


def order(manifest):
    names = {b['name']: b['kind'] for b in manifest['bundles']}; seq = []
    for r in ('1', '2', '3'):
        v = manifest['rounds'][r]
        for k in ('test_pure', 'test_mixed', 'train_pure'):
            for n in v[k]:
                if n not in seq: seq.append(n)
    seq += [n for n, k in names.items() if k != 'stress' and n not in seq]
    seq += [n for n, k in names.items() if k == 'stress']
    return seq, names


def log(msg):
    line = time.strftime('%H:%M:%S ') + msg; print(line, flush=True)
    with open(os.path.join(OUT, 'run.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')


def do_bundle(name, kind, pool, total_pages_all, done_pages_all, t_start):
    final = os.path.join(OUT, name + '.ocr.json'); part = os.path.join(OUT, name + '.partial.json')
    pdf = os.path.join(B, kind, name + '.fax.pdf'); clean = os.path.join(B, kind, name + '.clean.pdf')
    n = pymupdf.open(pdf).page_count; recs = {}
    if os.path.exists(part):
        try: recs = {r['page']: r for r in json.load(open(part, encoding='utf-8'))['pages']}
        except Exception: recs = {}
    todo = [i for i in range(n) if (i + 1) not in recs]
    for s in range(0, len(todo), CHECKPOINT_EVERY):
        chunk = todo[s:s + CHECKPOINT_EVERY]
        for r in pool.map(ocr_page, [(pdf, i) for i in chunk]): recs[r['page']] = r
        json.dump(dict(bundle=name, pages=list(recs.values())), open(part + '.tmp', 'w', encoding='utf-8')); os.replace(part + '.tmp', part)
        done = done_pages_all[0] + len(recs); el = time.time() - t_start; rate = (done - done_pages_all[1]) / el if el > 0 and done > done_pages_all[1] else None
        if rate: log(f'  {name}: {len(recs)}/{n} pages | total {done}/{total_pages_all} | ETA {(total_pages_all - done) / rate / 3600:.1f} h')
    # quality vs the clean text layer (reporting only)
    cdoc = pymupdf.open(clean); rr = []; nr = []; errs = 0
    for p in sorted(recs):
        recs[p]['recall_vs_clean'], recs[p]['number_recall_vs_clean'] = recall(cdoc[p - 1].get_text(), recs[p]['text'])
        if recs[p]['recall_vs_clean'] is not None and len(norm(cdoc[p - 1].get_text())) > 30: rr.append(recs[p]['recall_vs_clean'])
        if recs[p]['number_recall_vs_clean'] is not None: nr.append(recs[p]['number_recall_vs_clean'])
        if recs[p]['error']: errs += 1
    out = dict(bundle=name, kind=kind, n_pages=n, settings=dict(dpi=DPI, scale=SCALE, psm=PSM, engine='tesseract'), mean_word_recall=round(float(np.mean(rr)), 4) if rr else None,
               mean_number_recall=round(float(np.mean(nr)), 4) if nr else None, pages_with_error=errs, pages=[recs[p] for p in sorted(recs)])
    json.dump(out, open(final + '.tmp', 'w', encoding='utf-8')); os.replace(final + '.tmp', final)
    if os.path.exists(part): os.remove(part)
    return n, out['mean_word_recall'], out['mean_number_recall'], errs


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--workers', type=int, default=2); ap.add_argument('--only', nargs='*'); ap.add_argument('--bench', action='store_true')
    a = ap.parse_args(); os.makedirs(OUT, exist_ok=True); set_priority()
    try: ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except Exception: pass
    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8')); seq, kinds = order(M)
    if a.only: seq = [s for s in seq if s in a.only]
    pages = {n: next(b['pages'] for b in M['bundles'] if b['name'] == n) for n in seq}
    todo = [n for n in seq if not os.path.exists(os.path.join(OUT, n + '.ocr.json'))]
    total = sum(pages[n] for n in seq); done0 = sum(pages[n] for n in seq if n not in todo)
    log(f'start: {len(seq)} bundles / {total} pages; already done {len(seq) - len(todo)} bundles; workers={a.workers}; priority below-normal')
    t_start = time.time(); done = [done0, done0]; stats = []
    with Pool(a.workers, initializer=init_worker) as pool:
        for n in todo:
            t0 = time.time(); np_, wr, nr, er = do_bundle(n, kinds[n], pool, total, done, t_start); done[0] += np_; stats.append((n, np_, wr, nr, er))
            log(f'DONE {n} ({kinds[n]}) {np_} pages in {time.time() - t0:.0f}s | word recall {wr} | number recall {nr} | page errors {er}')
            json.dump(dict(finished=[s[0] for s in stats], pages_done=done[0], pages_total=total, updated=time.strftime('%Y-%m-%d %H:%M:%S')), open(os.path.join(OUT, 'progress.json'), 'w'))
    log(f'ALL DONE. {len(stats)} bundles OCRed this run in {(time.time() - t_start) / 3600:.2f} h')
    try: ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    except Exception: pass


if __name__ == '__main__':
    main()
