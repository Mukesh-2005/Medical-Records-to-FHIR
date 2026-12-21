"""Stage 1 - OCR step for the FAX bundle (Tesseract), then re-run blank + duplicate detection on the OCR text.

OCR quality is measured against the exact answer: the clean bundle's text layer is the true text of every fax page.

Run (NOT with -I):  python stage1_ocr.py [bundle_tag]
Writes to stage1_out/: pages_fax_ocr.json, ocr_report.json
"""
import json, os, re, sys, subprocess, tempfile, difflib, itertools, collections, time
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage1_pages as S

TESS = r'C:/Program Files/Tesseract-OCR/tesseract.exe'
TMP = os.path.join(tempfile.gettempdir(), 'stage1_ocr'); os.makedirs(TMP, exist_ok=True)


def ocr_gray(a, scale=2, psm=4):
    """Tesseract on a grey page array. Returns (text, mean_conf, lines[(y_top_frac, y_bottom_frac, text)], n_blocks)."""
    img = Image.fromarray(a)
    if scale != 1: img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
    p = os.path.join(TMP, 'page.png'); img.save(p)
    r = subprocess.run([TESS, p, 'stdout', '-l', 'eng', '--psm', str(psm), '-c', 'preserve_interword_spaces=1', 'tsv'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    rows = [l.split('\t') for l in r.stdout.splitlines()[1:]]
    words = [(int(x[2]), int(x[3]), int(x[4]), int(x[5]), int(x[7]), int(x[9]), float(x[10]), x[11]) for x in rows if len(x) >= 12 and x[11].strip() and float(x[10]) >= 0]
    by = collections.OrderedDict()
    for blk, par, line, left, top, h, conf, t in words:
        by.setdefault((blk, par, line), []).append((left, top, h, conf, t))
    H = img.height; lines = []
    for k, ws in by.items():
        ws.sort(); lines.append((min(w[1] for w in ws) / H, max(w[1] + w[2] for w in ws) / H, ' '.join(w[4] for w in ws)))
    text = '\n'.join(l[2] for l in lines)
    conf = float(np.mean([w[6] for w in words])) if words else 0.0
    return text, conf, lines, len({w[0] for w in words})


def similarity(a, b):
    na, nb = S.norm_text(a), S.norm_text(b)
    if not na and not nb: return 1.0
    return difflib.SequenceMatcher(None, na, nb, autojunk=False).ratio()


def token_recall(truth, ocr):
    t = collections.Counter(S.norm_text(truth).split()); o = collections.Counter(S.norm_text(ocr).split())
    tot = sum(t.values()); hit = sum(min(v, o[k]) for k, v in t.items())
    nt = collections.Counter(w for w in S.norm_text(truth).split() if any(c.isdigit() for c in w))
    nh = sum(min(v, o[k]) for k, v in nt.items())
    return hit / tot if tot else 1.0, nh / sum(nt.values()) if nt else 1.0


def edit1(a, b):
    """True if a and b are equal or differ by one substitution / insertion / deletion."""
    if a == b: return True
    if abs(len(a) - len(b)) > 1: return False
    if len(a) == len(b): return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def number_match_fraction(ta, tb):
    """Share of number tokens that match (allowing 1 character of OCR damage), greedy one-to-one."""
    tb = list(tb); hit = 0
    for t in ta:
        for j, u in enumerate(tb):
            if edit1(t, u): hit += 1; tb.pop(j); break
    return hit / max(len(ta), len(tb), 1)


def main(tag='001'):
    truth = json.load(open(os.path.join(S.BUNDLES, f'bundle_{tag}.truth.json'), encoding='utf-8'))
    T = {r['bundle_page']: r for r in truth['pages']}
    truth_blank = {p for p, r in T.items() if r['role'] == 'blank'}
    truth_dups = {tuple(sorted((p, r['duplicate_of']))) for p, r in T.items() if r['role'] == 'duplicate'}
    clean = S.extract_pages(os.path.join(S.BUNDLES, f'bundle_{tag}_clean.pdf'), 'clean')
    fax = S.extract_pages(os.path.join(S.BUNDLES, f'bundle_{tag}_fax.pdf'), 'fax')
    rep = {}

    # ---- 1. choose OCR settings on a sample of content pages, scored against the true text ----
    sample = [2, 3, 4, 11, 14, 18]
    cfgs = [(1, 4), (2, 3), (2, 4), (2, 6)]
    cfg_scores = {}
    for sc, psm in cfgs:
        sims = [similarity(next(c for c in clean if c['page'] == p)['text'], ocr_gray(next(f for f in fax if f['page'] == p)['_gray'], sc, psm)[0]) for p in sample]
        cfg_scores[f'scale{sc}_psm{psm}'] = round(float(np.mean(sims)), 4)
    best = max(cfg_scores, key=cfg_scores.get); sc, psm = int(best.split('_')[0][5:]), int(best.split('psm')[1])
    rep['ocr_config_search'] = dict(sample_pages=sample, mean_similarity=cfg_scores, chosen=best)

    # ---- 2. OCR every fax page with the chosen setting ----
    t0 = time.time(); quality = []
    for f, c in zip(fax, clean):
        text, conf, lines, nblk = ocr_gray(f['_gray'], sc, psm)
        H = 1.0
        f.update(text=text, text_source='ocr' if text.strip() else 'none', n_chars=len(text.strip()), n_words=len(text.split()), n_text_blocks=nblk,
                 ocr_mean_conf=round(conf, 1), header_text=' '.join(l[2] for l in lines if l[0] < 0.13), footer_text=' '.join(l[2] for l in lines if l[1] > 0.90),
                 page_markers=S.parse_markers(text))
        # targeted second pass: header band (top 8%) and footer band (bottom 12%) at 3x, where small markers live
        band = []
        h = f['_gray'].shape[0]
        for y0, y1 in ((0, int(h * 0.08)), (int(h * 0.88), h)):
            bt, _, _, _ = ocr_gray(f['_gray'][y0:y1], 3, 6); band.append(bt)
        f['band_markers'] = S.parse_markers(chr(10).join(band))
        seen = {(m['x'], m['y']) for m in f['page_markers']}
        f['page_markers'] += [m for m in f['band_markers'] if (m['x'], m['y']) not in seen]
        if c['n_chars'] > 30:
            wr, nr = token_recall(c['text'], text)
            quality.append(dict(page=f['page'], similarity=round(similarity(c['text'], text), 4), word_recall=round(wr, 3), number_recall=round(nr, 3), conf=round(conf, 1),
                                markers_true=[(m['x'], m['y']) for m in c['page_markers']], markers_ocr=[(m['x'], m['y']) for m in f['page_markers']]))
    rep['ocr_seconds'] = round(time.time() - t0, 1)
    rep['ocr_quality_per_page'] = quality
    rep['ocr_quality_mean'] = dict(similarity=round(float(np.mean([q['similarity'] for q in quality])), 4), word_recall=round(float(np.mean([q['word_recall'] for q in quality])), 4),
                                    number_recall=round(float(np.mean([q['number_recall'] for q in quality])), 4))
    # page markers: of the true markers, how many did OCR recover exactly?
    tm = sum(len(q['markers_true']) for q in quality); ok = sum(len(set(q['markers_true']) & set(q['markers_ocr'])) for q in quality)
    rep['page_marker_recovery'] = dict(true_markers=tm, recovered_exactly=ok, wrong_extra=sum(len(set(q['markers_ocr']) - set(q['markers_true'])) for q in quality))

    # ---- 3. blank detection again, now WITH the text signal ----
    for f in fax: f.update(S.detect_blank(f))
    found = {f['page'] for f in fax if f['is_blank']}
    rep['blank_fax_with_ocr'] = dict(**S.prf(found, truth_blank), detected=sorted(found), disagreements=[f['page'] for f in fax if f['blank_signals_disagree']])

    # ---- 4. duplicates on OCR text ----
    S._cache.clear()
    pairs = S.duplicate_pairs(fax, use_text=True)
    for d in pairs:
        a, b = (next(f for f in fax if f['page'] == d['a']), next(f for f in fax if f['page'] == d['b']))
        d['num_match_frac'] = round(number_match_fraction(S.number_tokens(a['text']), S.number_tokens(b['text'])), 3)
        d['truly_duplicate'] = tuple(sorted((d['a'], d['b']))) in truth_dups
    rules = {
        'A text-exact-hash': lambda d: d.get('text_exact'),
        'B text-fuzzy>=0.90 (no check)': lambda d: d.get('text_ratio') is not None and d['text_ratio'] >= 0.90,
        'C fuzzy>=0.90 + numbers identical': lambda d: d.get('text_ratio') is not None and d['text_ratio'] >= 0.90 and d['numbers_equal'],
        'C2 fuzzy>=0.90 + numbers match (1 char tolerance) >=0.90': lambda d: d.get('text_ratio') is not None and d['text_ratio'] >= 0.90 and d['num_match_frac'] >= 0.90,
        'C3 fuzzy>=0.95 + numbers match (1 char tolerance) >=0.95': lambda d: d.get('text_ratio') is not None and d['text_ratio'] >= 0.95 and d['num_match_frac'] >= 0.95,
    }
    out = {}
    for name, fn in rules.items():
        f_ = {tuple(sorted((d['a'], d['b']))) for d in pairs if fn(d)}
        out[name] = dict(**S.prf(f_, truth_dups), found=sorted(f_))
    rep['duplicates_fax_ocr'] = out
    # separation: true duplicates vs the "look-alike" pairs (covers, and same-type pages)
    td = [d for d in pairs if d['truly_duplicate']]
    non = sorted([d for d in pairs if not d['truly_duplicate'] and d.get('text_ratio')], key=lambda d: -d['text_ratio'])[:6]
    rep['separation'] = dict(true_duplicates=[dict(pair=(d['a'], d['b']), text_ratio=d['text_ratio'], num_match_frac=d['num_match_frac'], numbers_identical=d['numbers_equal']) for d in td],
                             closest_non_duplicates=[dict(pair=(d['a'], d['b']), text_ratio=d['text_ratio'], num_match_frac=d['num_match_frac'], numbers_identical=d['numbers_equal']) for d in non])
    for f in fax: f.pop('_gray', None)
    for c in clean: c.pop('_gray', None)
    json.dump(fax, open(os.path.join(S.OUT, 'pages_fax_ocr.json'), 'w', encoding='utf-8'), indent=1)
    json.dump(rep, open(os.path.join(S.OUT, 'ocr_report.json'), 'w', encoding='utf-8'), indent=1, default=str)
    return rep


if __name__ == '__main__':
    r = main(sys.argv[1] if len(sys.argv) > 1 else '001')
    print(json.dumps({k: v for k, v in r.items() if k != 'ocr_quality_per_page'}, indent=1, default=str)[:7000])
