"""Stage 1 - page classification Option C: IMAGE / LAYOUT classifier (classical, no deep learning).
It never reads the words: only how the page LOOKS (ink thumbnail, ink grid, row/column profiles, header band, ruled lines).
NOT a LayoutLM/Donut model: those need PyTorch + downloaded weights, which are not installed here.

Trained on pages of OTHER patients (clean renders + degraded fax-like copies); tested on the 18 non-blank pages of bundle_001
(clean render and the fax image). Also tested on stronger degradation and layout shifts, and fused with the text model B.

Run (NOT with -I):  python stage1_image_classify.py
Writes stage1_out/classification_report_C.json
"""
import os
import json, os, sys, random, collections
import numpy as np
import pymupdf
from PIL import Image, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import stage1_classify as CL
from assemble_bundle import degrade

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'stage1_out')
TRAIN = os.path.join(ROOT, 'training_pages')
BUND = os.path.join(ROOT, 'rendered', 'bundles')
CLASSES = CL.CLASSES
REVIEW_BELOW = CL.REVIEW_BELOW
DPI = 150


def render_gray(page):
    pm = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width)


def features(g):
    """g: 2-D uint8 page image (any size). Darkness is measured against the local background so streaks/gutter shadows do not count."""
    a = g.astype(np.float32)
    bg = np.minimum(np.percentile(a, 80, axis=1)[:, None], np.percentile(a, 80, axis=0)[None, :])
    d = np.clip(bg - a, 0, 255) / 255.0
    im = Image.fromarray((d * 255).astype(np.uint8))
    thumb = np.asarray(im.filter(ImageFilter.GaussianBlur(5)).resize((24, 31), Image.BILINEAR), np.float32).flatten() / 255.0
    ink = (d > 0.18)
    H, W = ink.shape
    grid = np.array([ink[i * H // 10:(i + 1) * H // 10, j * W // 8:(j + 1) * W // 8].mean() for i in range(10) for j in range(8)])
    rows = np.array([ink[i * H // 40:(i + 1) * H // 40].mean() for i in range(40)])
    cols = np.array([ink[:, j * W // 30:(j + 1) * W // 30].mean() for j in range(30)])
    rowfrac = ink.mean(axis=1)
    scalars = np.array([ink.mean(), ink[:int(H * .12)].mean(), (rowfrac > 0.4).mean(), (ink.mean(axis=0) > 0.4).mean(), rowfrac.std(), (rowfrac > 0.02).mean()])
    return np.concatenate([thumb, grid, rows, cols, scalars])


def shift_scale(g, rng, shift=0.04, scale=(0.93, 1.07)):
    """Move / resize the page content inside the sheet: simulates a different margin/layout."""
    s = rng.uniform(*scale); H, W = g.shape
    im = Image.fromarray(g).resize((int(W * s), int(H * s)), Image.BILINEAR)
    canvas = Image.new('L', (W, H), 255)
    ox = int((W - im.width) / 2 + rng.uniform(-shift, shift) * W); oy = int((H - im.height) / 2 + rng.uniform(-shift, shift) * H)
    canvas.paste(im, (ox, oy)); return np.asarray(canvas)


def strong_degrade(g, rng):
    """Harsher than the bundle's fax: bigger rotation, heavy noise, fade, always thresholded."""
    ang = rng.uniform(-3, 3)
    im = Image.fromarray(g).rotate(ang, resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(rng.uniform(0.9, 1.4)))
    a = np.asarray(im).astype(np.float32)
    a = 255 - (255 - a) * rng.uniform(0.6, 0.8)
    a += np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(16, 26), a.shape)
    return np.where(a < 170, 0, 255).astype(np.uint8)


def prf_rows(y_true, y_pred):
    return CL.metrics(y_true, y_pred)


def main():
    ds = json.load(open(os.path.join(TRAIN, 'dataset.json'), encoding='utf-8'))
    # ---------------- training matrix: clean render + 3 degraded copies per page ----------------
    rng = random.Random(0); X, y, pat = [], [], []
    for r in ds:
        doc = pymupdf.open(os.path.join(TRAIN, r['patient'], r['pdf'])); g = render_gray(doc[r['page'] - 1])
        X.append(features(g)); y.append(r['label']); pat.append(r['patient'])
        for _ in range(3):
            gd, _ = degrade(Image.fromarray(g), rng); X.append(features(np.asarray(gd))); y.append(r['label']); pat.append(r['patient'])
    X, y, pat = np.array(X), np.array(y), np.array(pat)
    rep = dict(train_pages=len(ds), train_rows_with_augmentation=len(y))

    # ---------------- choose the model by leave-one-patient-out on training data ----------------
    models = {'random_forest': lambda: RandomForestClassifier(n_estimators=300, random_state=0, class_weight='balanced', n_jobs=1),
              'logistic_regression': lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=3000, class_weight='balanced'))}
    lopo = {}
    for name, mk in models.items():
        ok = n = 0
        for held in sorted(set(pat)):
            m = mk().fit(X[pat != held], y[pat != held]); te = pat == held
            ok += int((m.predict(X[te]) == y[te]).sum()); n += int(te.sum())
        lopo[name] = round(ok / n, 3)
    best = max(lopo, key=lopo.get)
    rep['leave_one_patient_out_accuracy'] = lopo; rep['chosen_model'] = best
    M = models[best]().fit(X, y)

    # ---------------- test pages ----------------
    truth = json.load(open(os.path.join(BUND, 'bundle_001.truth.json'), encoding='utf-8')); T = {r['bundle_page']: r for r in truth['pages']}
    test_pages = sorted(p for p, r in T.items() if r['role'] != 'blank')
    imgs = {'clean': pymupdf.open(os.path.join(BUND, 'bundle_001_clean.pdf')), 'fax_img': pymupdf.open(os.path.join(BUND, 'bundle_001_fax.pdf'))}
    G = {k: {p: render_gray(d[p - 1]) for p in test_pages} for k, d in imgs.items()}
    texts = {'clean': {r['page']: r['text'] for r in json.load(open(os.path.join(OUT, 'pages_clean.json'), encoding='utf-8'))},
             'fax_img': {r['page']: r['text'] for r in json.load(open(os.path.join(OUT, 'pages_fax_ocr.json'), encoding='utf-8'))}}
    ds_txt = [r for r in ds if r['text'].strip()]; B = CL.train_B(ds_txt)

    def probs_C(g): return dict(zip(M.classes_, M.predict_proba([features(g)])[0]))

    def rows_for(fn, src):
        rows = []
        for p in test_pages:
            pr = fn(p, src); pred = max(pr, key=pr.get); conf = pr[pred]
            rows.append(dict(page=p, true=T[p]['doc_type'], pred=pred, confidence=round(float(conf), 3), review=bool(conf < REVIEW_BELOW), correct=(pred == T[p]['doc_type']),
                             continuation=(T[p].get('source_page') or 1) > 1, duplicate=T[p]['role'] == 'duplicate'))
        return rows

    def pack(rows):
        yt = [r['true'] for r in rows]; yp = [r['pred'] for r in rows]; m = prf_rows(yt, yp); wrong = [r for r in rows if not r['correct']]
        m['errors'] = [dict(page=r['page'], true=r['true'], pred=r['pred'], confidence=r['confidence'], sent_to_review=r['review']) for r in wrong]
        m['errors_caught_by_review_rule'] = f"{sum(r['review'] for r in wrong)}/{len(wrong)}"; m['correct_pages_sent_to_review'] = sum(1 for r in rows if r['correct'] and r['review'])
        m['continuation_pages_accuracy'] = round(float(np.mean([r['correct'] for r in rows if r['continuation']])), 3)
        cs = [r['confidence'] for r in rows]; m['confidence_mean'] = round(float(np.mean(cs)), 3); m['confidence_min'] = round(float(min(cs)), 3); m['per_page'] = rows
        return m
    fuse = lambda p, src: {c: 0.5 * probs_C(G[src][p])[c] + 0.5 * dict(zip(B.classes_, B.predict_proba([texts[src][p]])[0]))[c] for c in CLASSES}
    res = {}
    for src in ('clean', 'fax_img'):
        res[f'C_image_layout | {src}'] = pack(rows_for(lambda p, s: probs_C(G[s][p]), src))
        res[f'B+C_fusion (text+image) | {src}'] = pack(rows_for(fuse, src))
    rep['results'] = res

    # ---------------- stress tests (image only; the text methods cannot be run here without re-running OCR) ----------------
    tests = {'harsher fax degradation (rot 3deg, noise, fade, threshold)': lambda g, r: strong_degrade(g, r),
             'layout shift (content moved 4% and scaled 0.93-1.07)': lambda g, r: shift_scale(g, r),
             'both: shifted AND harshly degraded': lambda g, r: strong_degrade(shift_scale(g, r), r)}
    stress = {}
    for tname, tf in tests.items():
        accs = []
        for sd in range(5):
            r_ = random.Random(sd); ok = 0
            for p in test_pages:
                ok += (max(probs_C(tf(G['clean'][p], r_)).items(), key=lambda kv: kv[1])[0] == T[p]['doc_type'])
            accs.append(ok / len(test_pages))
        stress[tname] = dict(accuracy_mean=round(float(np.mean(accs)), 3), accuracy_min=round(float(min(accs)), 3))
    rep['stress_tests'] = stress
    # what the image model looks at
    rep['text_methods_if_OCR_returns_nothing'] = 'cannot classify (no words); image model is unaffected'
    json.dump(rep, open(os.path.join(OUT, 'classification_report_C.json'), 'w', encoding='utf-8'), indent=1)
    return rep


if __name__ == '__main__':
    r = main()
    print('train', r['train_pages'], 'rows', r['train_rows_with_augmentation'], '| LOPO', r['leave_one_patient_out_accuracy'], '| chosen', r['chosen_model'])
    for k, v in r['results'].items():
        print(f"{k:45} acc {v['accuracy']} errors {len(v['errors'])} conf mean {v['confidence_mean']} min {v['confidence_min']} caught {v['errors_caught_by_review_rule']}")
        for e in v['errors']: print('     ', e)
    for k, v in r['stress_tests'].items(): print(f'STRESS {k:62} mean {v["accuracy_mean"]} worst {v["accuracy_min"]}')
