"""Stage 1 - page classification.   Option A = keyword rules.   Option B = TF-IDF + logistic regression.
Test set: the 18 non-blank pages of bundle_001 (text layer for 'clean', Tesseract OCR text for 'fax').
Training (B only): pages of OTHER patients (training_pages/dataset.json). The test patient is never in training.

Run (NOT with -I):  python stage1_classify.py
Writes: stage1_out/classification_report.json, stage1_out/confusion_matrices.png
"""
import os
import json, os, re, random, collections, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.metrics import confusion_matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'stage1_out')
CLASSES = ['lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet']
REVIEW_BELOW = 0.60            # max probability under this -> route to the review queue instead of trusting the label

# ---------------------------------------------------------------- Option A: keyword rules
# Written from the plan (telltale words per type) BEFORE looking at any result; not tuned on the test pages.
RULES = {
    'lab_report': [(r'reference range', 2), (r'specimen', 2), (r'laboratory report', 2), (r'collected', 1), (r'mg/dl', 1), (r'\bwbc\b', 1),
                   (r'hemoglobin', 1), (r'accession', 1), (r'\bflag\b', 1), (r'\bpanel\b', 1), (r'\bunits\b', 1)],
    'discharge_summary': [(r'discharge diagnos', 2), (r'hospital course', 2), (r'discharge medications', 2), (r'discharge summary', 2),
                          (r'admission date', 1), (r'discharge date', 1), (r'attending physician', 1), (r'disposition', 1), (r'length of stay', 1), (r'procedures performed', 1)],
    'radiology_report': [(r'impression', 2), (r'findings', 2), (r'technique', 2), (r'radiology', 2), (r'comparison', 1), (r'\bexam\b', 1),
                         (r'x-ray', 1), (r'echocardiogram', 1), (r'\bct\b', 1), (r'\bmri\b', 1)],
    'intake_form': [(r'intake form', 2), (r'marital status', 2), (r'medical history', 2), (r'emergency contact', 2), (r'please print', 2),
                    (r'patient information', 1), (r'allergies', 1), (r'date of birth', 1), (r'signature', 1), (r'registration', 1)],
    'insurance': [(r'member id', 2), (r'coverage', 2), (r'authorization', 2), (r'\bpolicy\b', 1), (r'\bclaim\b', 1), (r'group #', 1),
                  (r'deductible', 1), (r'benefits', 1), (r'copay', 1), (r'insurance', 1)],
    'cover_sheet': [(r'\bfax\b', 2), (r'pages \(including cover\)', 3), (r'confidentiality notice', 2), (r'please reply', 2), (r'comments:', 1),
                    (r'\bto:', 1), (r'\bfrom:', 1), (r'\battn', 1), (r'urgent', 1), (r'confidential', 1)],
}
COMPILED = {c: [(re.compile(p, re.I), w) for p, w in kws] for c, kws in RULES.items()}


def classify_A(text):
    scores = {c: sum(w for rx, w in kws if rx.search(text)) for c, kws in COMPILED.items()}
    tot = sum(scores.values())
    if tot == 0: return None, {c: 0.0 for c in CLASSES}, scores            # no keyword at all -> unknown
    probs = {c: scores[c] / tot for c in CLASSES}
    return max(probs, key=probs.get), probs, scores


# ---------------------------------------------------------------- Option B: TF-IDF + logistic regression
CONFUSE = {'l': '1', '1': 'l', 'o': '0', '0': 'o', 'i': 'l', 'e': 'c', 'a': 'o', 's': '5', 'm': 'rn', 'h': 'b'}


def add_noise(t, rng, p=0.05):
    out = []
    for ch in t:
        r = rng.random()
        if r < p * 0.4: out.append(CONFUSE.get(ch.lower(), ch))       # OCR-style confusion
        elif r < p * 0.7: continue                                    # dropped character
        elif r < p: out.append(ch + ch)                               # doubled
        else: out.append(ch)
    return ''.join(out)


def train_B(rows, augment=False, seed=0):
    texts = [r['text'] for r in rows]; y = [r['label'] for r in rows]
    if augment:
        rng = random.Random(seed)
        for _ in range(3):
            texts += [add_noise(r['text'], rng) for r in rows]; y += [r['label'] for r in rows]
    model = make_pipeline(TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                          LogisticRegression(C=20, max_iter=3000, class_weight='balanced'))
    model.fit(texts, y)
    return model


def predict_B(model, text):
    pr = model.predict_proba([text])[0]
    probs = {c: float(p) for c, p in zip(model.classes_, pr)}
    return max(probs, key=probs.get), probs


# ---------------------------------------------------------------- evaluation
def metrics(y_true, y_pred):
    out = {}
    for c in CLASSES:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == c and p == c); fp = sum(1 for t, p in zip(y_true, y_pred) if t != c and p == c)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == c and p != c)
        P = tp / (tp + fp) if tp + fp else 0.0; R = tp / (tp + fn) if tp + fn else 0.0
        out[c] = dict(precision=round(P, 3), recall=round(R, 3), f1=round(2 * P * R / (P + R), 3) if P + R else 0.0, support=tp + fn)
    out['accuracy'] = round(sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true), 3)
    return out


def main():
    ds = json.load(open(os.path.join(ROOT, 'training_pages', 'dataset.json'), encoding='utf-8'))
    ds = [r for r in ds if r['text'].strip()]
    truth = json.load(open(os.path.join(ROOT, 'rendered', 'bundles', 'bundle_001.truth.json'), encoding='utf-8'))
    T = {r['bundle_page']: r for r in truth['pages']}
    test_pages = sorted(p for p, r in T.items() if r['role'] != 'blank')
    texts = {'clean': {r['page']: r['text'] for r in json.load(open(os.path.join(OUT, 'pages_clean.json'), encoding='utf-8'))},
             'fax_ocr': {r['page']: r['text'] for r in json.load(open(os.path.join(OUT, 'pages_fax_ocr.json'), encoding='utf-8'))}}
    rep = dict(train_pages=len(ds), train_by_class=dict(collections.Counter(r['label'] for r in ds)), train_patients=sorted({r['patient'] for r in ds}),
               test_pages=len(test_pages), review_threshold=REVIEW_BELOW)

    # sanity: leave-one-patient-out on the training pages (unseen PATIENTS, same layouts)
    pats = sorted({r['patient'] for r in ds}); yt, yp = [], []
    for held in pats:
        tr = [r for r in ds if r['patient'] != held]; te = [r for r in ds if r['patient'] == held]
        m = train_B(tr)
        for r in te: yt.append(r['label']); yp.append(predict_B(m, r['text'])[0])
    rep['B_leave_one_patient_out_on_training'] = dict(accuracy=metrics(yt, yp)['accuracy'], pages=len(yt))

    B = train_B(ds); Bn = train_B(ds, augment=True)
    methods = {'A_rules': lambda t: classify_A(t)[:2], 'B_tfidf_logreg': lambda t: predict_B(B, t), 'B_tfidf_logreg_noise_aug': lambda t: predict_B(Bn, t)}
    results, mats = {}, {}
    for mname, fn in methods.items():
        for src in ('clean', 'fax_ocr'):
            y_true, y_pred, rows = [], [], []
            for p in test_pages:
                pred, probs = fn(texts[src][p]); true = T[p]['doc_type']
                conf = max(probs.values()) if probs else 0.0
                lab = pred if pred else 'unknown'
                y_true.append(true); y_pred.append(lab)
                rows.append(dict(page=p, true=true, pred=lab, confidence=round(conf, 3), review=bool(conf < REVIEW_BELOW or pred is None), correct=(lab == true),
                                 continuation=(T[p].get('source_page') or 1) > 1, duplicate=T[p]['role'] == 'duplicate'))
            m = metrics(y_true, y_pred)
            wrong = [r for r in rows if not r['correct']]
            m['errors'] = [dict(page=r['page'], true=r['true'], pred=r['pred'], confidence=r['confidence'], sent_to_review=r['review']) for r in wrong]
            m['errors_caught_by_review_rule'] = f"{sum(r['review'] for r in wrong)}/{len(wrong)}"
            m['correct_pages_sent_to_review'] = sum(1 for r in rows if r['correct'] and r['review'])
            m['continuation_pages_accuracy'] = round(float(np.mean([r['correct'] for r in rows if r['continuation']])), 3)
            results[f'{mname} | {src}'] = m
            mats[f'{mname} | {src}'] = confusion_matrix(y_true, y_pred, labels=CLASSES + ['unknown'])
            m['per_page'] = rows
    rep['results'] = results
    for k, v in results.items():
        cs = [r['confidence'] for r in v['per_page']]; v['confidence_mean'] = round(float(np.mean(cs)), 3); v['confidence_min'] = round(float(min(cs)), 3)

    # ---- stress tests: take the easy clues away (clean text, 5 random seeds each) ----
    pages_clean = {r['page']: r for r in json.load(open(os.path.join(OUT, 'pages_clean.json'), encoding='utf-8'))}

    def strip_hf(p):          # remove title/letterhead text and footer text: simulates a continuation page with no header words
        r = pages_clean[p]; t = r['text']
        for chunk in (r['header_text'], r['footer_text']):
            for part in chunk.splitlines(): t = t.replace(part.strip(), ' ') if part.strip() else t
        return t

    def drop_words(p, seed, frac=0.5):
        rng = random.Random(seed * 1000 + p); return ' '.join(w for w in texts['clean'][p].split() if rng.random() > frac)

    def noisy(p, seed, pr=0.15):
        return add_noise(texts['clean'][p], random.Random(seed * 1000 + p), pr)
    stress = {}
    tests = {'no header/footer text': lambda p, sd: strip_hf(p), '50% of words deleted': drop_words, 'heavy character noise (15%)': noisy}
    for tname, tf in tests.items():
        for mname, fn in methods.items():
            accs, rev = [], []
            for sd in range(5):
                ok = n = rv = 0
                for p in test_pages:
                    pred, probs = fn(tf(p, sd)); conf = max(probs.values()) if probs else 0.0
                    good = (pred == T[p]['doc_type']); ok += good; n += 1
                    rv += (conf < REVIEW_BELOW or pred is None) and not good        # wrong AND flagged for review
                accs.append(ok / n); rev.append(rv / max(1, n - ok))
            stress[f'{tname} | {mname}'] = dict(accuracy_mean=round(float(np.mean(accs)), 3), accuracy_min=round(float(min(accs)), 3),
                                              wrong_pages_flagged_for_review=round(float(np.mean(rev)), 3))
    rep['stress_tests'] = stress
    json.dump(rep, open(os.path.join(OUT, 'classification_report.json'), 'w', encoding='utf-8'), indent=1)

    # confusion-matrix picture
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    keys = list(mats); fig, axs = plt.subplots(2, 3, figsize=(19, 12))
    short = ['lab', 'discharge', 'radiology', 'intake', 'insurance', 'cover', 'unknown']
    for ax, k in zip(axs.flat, keys):
        M = mats[k]; ax.imshow(M, cmap='Blues', vmin=0, vmax=max(1, M.max()))
        ax.set_xticks(range(7)); ax.set_xticklabels(short, rotation=40, ha='right', fontsize=9); ax.set_yticks(range(6)); ax.set_yticklabels(short[:6], fontsize=9)
        for i in range(M.shape[0]):
            for j in range(M.shape[1]):
                if M[i, j]: ax.text(j, i, int(M[i, j]), ha='center', va='center', color='white' if M[i, j] > M.max() / 2 else 'black', fontsize=11, fontweight='bold')
        ax.set_title(f"{k}\naccuracy {results[k]['accuracy']}", fontsize=10); ax.set_xlabel('predicted'); ax.set_ylabel('true')
    fig.suptitle('Page classification - confusion matrices (rows = true type, columns = predicted)', fontsize=14)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'confusion_matrices.png'), dpi=95); plt.close(fig)
    return rep


if __name__ == '__main__':
    r = main()
    print('train pages', r['train_pages'], r['train_by_class']); print('leave-one-patient-out (training pages):', r['B_leave_one_patient_out_on_training'])
    for k, v in r['results'].items():
        print(f"\n=== {k}: accuracy {v['accuracy']} | errors {len(v['errors'])} | caught by review rule {v['errors_caught_by_review_rule']} | correct-but-reviewed {v['correct_pages_sent_to_review']} | continuation acc {v['continuation_pages_accuracy']}")
        for e in v['errors']: print('   ', e)
