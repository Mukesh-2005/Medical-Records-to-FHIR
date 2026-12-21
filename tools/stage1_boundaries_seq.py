"""Stage 1 - boundary detection Option 3: SEQUENCE MODEL (linear-chain CRF, tags B = page starts a document, I = continues one).
It labels the whole run of pages at once, so each page's decision sees its neighbours (a pair model sees only two pages).

Also runs a clue-removal test on Options 1, 2 and 3 together (markers erased / document IDs erased / both), because on the plain
bundle the methods tie.

Run (NOT with -I):  python stage1_boundaries_seq.py
Writes stage1_out/boundary_report_seq.json and stage1_out/segmentation_seq.json
"""
import os
import json, os, sys, glob, random, difflib, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sklearn_crfsuite
from sklearn.ensemble import GradientBoostingClassifier
import stage1_pages as S
import stage1_classify as C
import stage1_boundaries as BD

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'stage1_out')
TRAIN = os.path.join(ROOT, 'training_pages')
REVIEW_BELOW = 0.60


# ------------------------------------------------------------------ per-page features with context
def similar_ids(a, b):
    return any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for x in a for y in b)


def page_feats(seq, i, erase_markers=False, erase_ids=False):
    r = seq[i]
    d = {'bias': 1.0, 'type=' + r['ptype']: 1.0}
    for c, p in r['probs'].items(): d['p_' + c] = float(p)
    m = None if erase_markers else BD.first_marker(r)
    if m: d.update(mark_present=1.0, mark_x1=float(m[0] == 1), mark_end=float(m[0] == m[1]), mark_x=float(m[0]))
    else: d['mark_missing'] = 1.0
    ids = set() if erase_ids else BD.doc_ids(r)
    for off, name in ((-1, 'prev'), (1, 'next')):
        j = i + off
        if not (0 <= j < len(seq)): continue
        o = seq[j]; oi = set() if erase_ids else BD.doc_ids(o)
        d[name + '_cos'] = float(r['_vec'].multiply(o['_vec']).sum())
        ha, hb = r.get('header_text', '').lower(), o.get('header_text', '').lower()
        d[name + '_hdr'] = difflib.SequenceMatcher(None, ha, hb, autojunk=False).ratio() if ha and hb else 0.5
        d[name + '_type_same'] = float(o['ptype'] == r['ptype']); d[name + '_is_cover'] = float(o['ptype'] == 'cover_sheet')
        if ids and oi: d[name + '_id_same'] = float(similar_ids(ids, oi))
        else: d[name + '_id_unknown'] = 1.0
        if name == 'prev':
            mo = None if erase_markers else BD.first_marker(o)
            if m and mo: d['marker_continues_prev'] = float(m[0] == mo[0] + 1 and m[1] == mo[1])
    return d


def seq_feats(seq, **kw): return [page_feats(seq, i, **kw) for i in range(len(seq))]


def drop_markers(feats, rng, p=0.35):
    out = []
    for f in feats:
        f = dict(f)
        if rng.random() < p:
            for k in ('mark_present', 'mark_x1', 'mark_end', 'mark_x', 'marker_continues_prev'): f.pop(k, None)
            f['mark_missing'] = 1.0
        out.append(f)
    return out


# ------------------------------------------------------------------ training sequences (other patients, shuffled)
def training_sequences(tfidf, B, n_perm=40, seed=0):
    rng = random.Random(seed); out = []
    for pdir in sorted(glob.glob(os.path.join(TRAIN, '*'))):
        if not os.path.isdir(pdir): continue
        recs, truths = {}, {}
        for tf in glob.glob(os.path.join(pdir, '*.truth.json')):
            t = json.load(open(tf, encoding='utf-8')); pdf = os.path.basename(t['pdf']); truths[pdf] = t
            recs[pdf] = BD.enrich(S.extract_pages(os.path.join(pdir, pdf), 'x'), tfidf, B)
            for r in recs[pdf]: r.pop('_gray', None)
        groups = [[pdf] + [n for n in t['precedes']['pdf'].split(' + ') if n in recs] for pdf, t in truths.items() if t['document_type'] == 'cover_sheet']
        for _ in range(n_perm):
            order = groups[:]; rng.shuffle(order)
            seq, keys = [], []
            for g in order:
                for pdf in g:
                    for r in recs[pdf]: seq.append(r); keys.append(pdf)
            tags = ['B' if i == 0 or keys[i] != keys[i - 1] else 'I' for i in range(len(seq))]
            out.append((os.path.basename(pdir), seq, tags))
    return out


def fit_crf(data, seed=0):
    rng = random.Random(seed); X, Y = [], []
    for _, seq, tags in data:
        f = seq_feats(seq)
        X.append(f); Y.append(tags)                       # as is
        X.append(drop_markers(f, rng)); Y.append(tags)    # with ~1/3 of the page markers lost, as OCR does
    crf = sklearn_crfsuite.CRF(algorithm='lbfgs', c1=0.05, c2=0.05, max_iterations=150, all_possible_transitions=True)
    crf.fit(X, Y); return crf


def prf(tp, fp, fn):
    P = tp / (tp + fp) if tp + fp else 1.0; R = tp / (tp + fn) if tp + fn else 1.0
    return dict(tp=tp, fp=fp, fn=fn, precision=round(P, 3), recall=round(R, 3), f1=round(2 * P * R / (P + R), 3) if P + R else 0.0)


def score(seq_pages, pred, T):
    """pred[i] True if page i+1 of the sequence starts a document. Returns metrics + the documents found."""
    truth_start = [T[p]['is_boundary'] for p in seq_pages[1:]]
    m = prf(sum(a and b for a, b in zip(pred, truth_start)), sum(a and not b for a, b in zip(pred, truth_start)), sum((not a) and b for a, b in zip(pred, truth_start)))
    m['continuation_pairs_found'] = f"{sum((not a) and (not b) for a, b in zip(pred, truth_start))}/{sum(not b for b in truth_start)}"
    docs, cur = [], []
    for p, st in zip(seq_pages, [True] + list(pred)):
        if st and cur: docs.append(cur); cur = []
        cur.append(p)
    docs.append(cur)
    td = collections.defaultdict(list)
    for p in seq_pages:
        if T[p]['doc_id']: td[T[p]['doc_id']].append(p)
    tset = {tuple(v) for v in td.values()}
    m.update(documents_found=len(docs), documents_truth=len(tset), documents_exactly_right=sum(1 for d in docs if tuple(d) in tset))
    return m, docs


def main():
    ds = [r for r in json.load(open(os.path.join(TRAIN, 'dataset.json'), encoding='utf-8')) if r['text'].strip()]
    B = C.train_B(ds); tfidf = B.steps[0][1]
    rep = {}
    data = training_sequences(tfidf, B)
    rep['train_sequences'] = dict(n=len(data), pages=sum(len(s) for _, s, _ in data), patients=len({p for p, _, _ in data}))

    # --- independent estimate: leave-one-patient-out on the training sequences ---
    pats = sorted({p for p, _, _ in data}); tp = fp = fn = 0
    for held in pats:
        crf = fit_crf([d for d in data if d[0] != held])
        for _, seq, tags in [d for d in data if d[0] == held][:10]:
            for variant in (seq_feats(seq),):
                pred = crf.predict_single(variant)
                for a, b in zip(pred[1:], tags[1:]): tp += (a == 'B' and b == 'B'); fp += (a == 'B' and b == 'I'); fn += (a == 'I' and b == 'B')
    rep['option3_leave_one_patient_out_on_training_sequences'] = prf(tp, fp, fn)
    crf = fit_crf(data)

    # --- Option 2 (retrained here so all three share one test harness) ---
    tp_ = BD.training_pairs(tfidf, B)
    FE = BD.FEATS; X = np.array([[f[k] for k in FE] for _, f, _ in tp_]); y = np.array([l for _, _, l in tp_])
    mk = [FE.index(k) for k in ('marker_start_next', 'marker_end_prev', 'marker_consistent')]
    rng = np.random.default_rng(0); sel = rng.random(len(y)) < 0.5; Xm = X[sel].copy(); Xm[:, mk] = 0.5
    G = GradientBoostingClassifier(n_estimators=150, max_depth=3, random_state=0).fit(np.vstack([X, Xm]), np.concatenate([y, y[sel]]))

    truth = json.load(open(os.path.join(S.BUNDLES, 'bundle_001.truth.json'), encoding='utf-8')); T = {r['bundle_page']: r for r in truth['pages']}
    srep = json.load(open(os.path.join(OUT, 'step_report.json'), encoding='utf-8')); orep = json.load(open(os.path.join(OUT, 'ocr_report.json'), encoding='utf-8'))
    dup_pairs = {'clean': srep['duplicates_clean']['C text-fuzzy>=0.90 + same numbers']['found'],
                 'fax': orep['duplicates_fax_ocr']['C2 fuzzy>=0.90 + numbers match (1 char tolerance) >=0.90']['found']}
    sources = {'clean': json.load(open(os.path.join(OUT, 'pages_clean.json'), encoding='utf-8')), 'fax': json.load(open(os.path.join(OUT, 'pages_fax_ocr.json'), encoding='utf-8'))}
    seg = {}

    def run_all(seq, erase_markers=False, erase_ids=False):
        pages = [r['page'] for r in seq]
        p1, p2 = [], []
        for a, b in zip(seq, seq[1:]):
            f = BD.pair_features(a, b)
            if erase_markers:
                for k in ('marker_start_next', 'marker_end_prev', 'marker_consistent'): f[k] = 0.5
            if erase_ids: f['docid_change'] = 0.5
            p1.append(BD.option1(f) >= BD.OPT1_THRESHOLD)
            p2.append(G.predict_proba(np.array([[f[k] for k in FE]]))[0][1] >= 0.5)
        marg = crf.predict_marginals_single(seq_feats(seq, erase_markers=erase_markers, erase_ids=erase_ids))
        pB = [m['B'] for m in marg[1:]]
        p3 = [x >= 0.5 for x in pB]
        return pages, {'Option 1 rules': p1, 'Option 2 trained': p2, 'Option 3 sequence (CRF)': p3}, pB

    for src, recs in sources.items():
        recs = BD.enrich(recs, tfidf, B)
        drop, _ = BD.resolve_duplicates(recs, dup_pairs[src])
        seq = [r for r in recs if not r['is_blank'] and r['page'] not in drop]
        rep[src] = {}
        for scen, kw in (('as is', {}), ('page markers erased', dict(erase_markers=True)), ('document IDs erased', dict(erase_ids=True)), ('markers and IDs erased', dict(erase_markers=True, erase_ids=True))):
            pages, preds, pB = run_all(seq, **kw)
            rep[src][scen] = {}
            for name, pred in preds.items():
                m, docs = score(pages, pred, T); rep[src][scen][name] = m
                if scen == 'as is' and name.startswith('Option 3'):
                    seg[src] = dict(documents_option3=docs)
                    rep[src]['option3_pairs'] = [dict(a=a['page'], b=b['page'], truth_boundary=T[b['page']]['is_boundary'], opt3_prob=round(p, 3), opt3_boundary=p >= 0.5, review=max(p, 1 - p) < REVIEW_BELOW)
                                                 for a, b, p in zip(seq, seq[1:], pB)]
    json.dump(rep, open(os.path.join(OUT, 'boundary_report_seq.json'), 'w', encoding='utf-8'), indent=1, default=str)
    json.dump(seg, open(os.path.join(OUT, 'segmentation_seq.json'), 'w', encoding='utf-8'), indent=1)
    return rep


if __name__ == '__main__':
    r = main()
    print('training sequences:', r['train_sequences']); print('Option 3 leave-one-patient-out:', r['option3_leave_one_patient_out_on_training_sequences'])
    for src in ('clean', 'fax'):
        for scen, res in r[src].items():
            if scen == 'option3_pairs': continue
            print(f'\n## {src} | {scen}')
            for name, m in res.items(): print(f"   {name:26} P={m['precision']} R={m['recall']} F1={m['f1']} continuation={m['continuation_pairs_found']} docs exact {m['documents_exactly_right']}/{m['documents_truth']} (found {m['documents_found']})")
    for p in r['fax']['option3_pairs']:
        if p['truth_boundary'] != p['opt3_boundary']: print('Option 3 wrong on fax:', p)
