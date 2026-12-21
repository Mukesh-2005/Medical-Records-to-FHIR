"""Stage 1 - boundary detection (Option 1 = hand-weighted rules, Option 2 = trained classifier) + duplicate-copy resolution
+ minimal grouping used only for scoring.   Not tried: Option 3 (sequence model), Option 4 (LLM).

Pipeline per bundle (clean text layer, and fax = Tesseract OCR text):
  1. drop blank pages (step 1)             2. resolve duplicate pairs: keep the copy that sits right after a cover sheet (context rule)
  3. page types from the Option-B classifier  4. clues for each pair of neighbouring remaining pages
  5. boundary = Option 1 score >= threshold, or Option 2 probability >= 0.5

Run (NOT with -I):  python stage1_boundaries.py
Writes stage1_out/boundary_report.json, boundary_table.txt, segmentation_{clean,fax}.json
"""
import os
import json, os, re, sys, glob, random, difflib, collections, itertools
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage1_pages as S
import stage1_classify as C
from sklearn.ensemble import GradientBoostingClassifier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'stage1_out')
TRAIN = os.path.join(ROOT, 'training_pages')
DOC_ID = re.compile(r'\b(?:LAB|RAD|ECH|INS|DS|REG|AUTH)-[A-Z0-9-]{4,}\b')      # accession-style identifiers (our renderers' formats)
FEATS = ['type_change', 'prob_l1', 'cosine', 'header_sim', 'docid_change', 'marker_start_next', 'marker_end_prev', 'marker_consistent',
         'next_is_cover', 'prev_is_cover', 'font_diff', 'inked_diff']
REVIEW_BELOW = 0.60


# ------------------------------------------------------------------ page features
def first_marker(rec):
    ms = [m for m in rec.get('page_markers', []) if m['kind'] == 'page_x_of_y'] or rec.get('page_markers', [])
    return (ms[0]['x'], ms[0]['y']) if ms else None


def doc_ids(rec):
    return set(DOC_ID.findall((rec.get('footer_text', '') + ' ' + rec.get('header_text', '')).upper()))


def enrich(recs, tfidf, Bmodel):
    X = tfidf.transform([r['text'] for r in recs])
    P = Bmodel.predict_proba([r['text'] for r in recs])
    for r, x, p in zip(recs, X, P):
        r['_vec'] = x; r['probs'] = dict(zip(Bmodel.classes_, p)); r['ptype'] = max(r['probs'], key=r['probs'].get)
    return recs


def pair_features(a, b):
    ma, mb = first_marker(a), first_marker(b)
    ia, ib = doc_ids(a), doc_ids(b)
    ha, hb = a.get('header_text', '').lower(), b.get('header_text', '').lower()
    cos = float((a['_vec'].multiply(b['_vec'])).sum())
    f = dict(type_change=float(a['ptype'] != b['ptype']),
             prob_l1=float(sum(abs(a['probs'][c] - b['probs'][c]) for c in a['probs'])),
             cosine=cos,
             header_sim=difflib.SequenceMatcher(None, ha, hb, autojunk=False).ratio() if ha and hb else 0.5,
             docid_change=(0.5 if not ia or not ib else float(not any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for x in ia for y in ib))),   # tolerant: OCR garbles IDs
             marker_start_next=0.5 if mb is None else float(mb[0] == 1),
             marker_end_prev=0.5 if ma is None else float(ma[0] == ma[1]),
             marker_consistent=0.5 if ma is None or mb is None else float(mb[0] == ma[0] + 1 and mb[1] == ma[1]),
             next_is_cover=float(b['ptype'] == 'cover_sheet'), prev_is_cover=float(a['ptype'] == 'cover_sheet'),
             font_diff=abs((a.get('font_size_max') or 0) - (b.get('font_size_max') or 0)) / 54.0,
             inked_diff=abs(a['inked_block_ratio'] - b['inked_block_ratio']))
    return f


# ------------------------------------------------------------------ Option 1: hand-weighted rules (weights fixed from the plan, not tuned)
def option1(f):
    s = 0.0
    if f['marker_start_next'] == 1: s += 3
    if f['marker_end_prev'] == 1: s += 2
    if f['marker_consistent'] == 1: s -= 4
    if f['type_change']: s += 2
    if f['cosine'] < 0.30: s += 1
    if f['header_sim'] < 0.5: s += 2
    if f['header_sim'] >= 0.8: s -= 2
    if f['docid_change'] == 1: s += 3
    if f['docid_change'] == 0: s -= 2
    if f['next_is_cover'] or f['prev_is_cover']: s += 3
    return s


OPT1_THRESHOLD = 3.0


# ------------------------------------------------------------------ duplicate-copy resolution (context rule agreed with the user)
def resolve_duplicates(recs, pairs):
    """For each duplicate pair keep the copy whose previous live page is a cover sheet (it sits with its own document).
    Ties (both or neither) -> keep the earlier page. Returns the set of pages to drop (flagged duplicate)."""
    by = {r['page']: r for r in recs}
    live = [r['page'] for r in recs if not r['is_blank']]
    drop, reasons = set(), []
    for a, b in pairs:
        def prev_is_cover(p):
            i = live.index(p); return i > 0 and by[live[i - 1]]['ptype'] == 'cover_sheet' and live[i - 1] != (a if p == b else b)
        ca, cb = prev_is_cover(a), prev_is_cover(b)
        keep = b if (cb and not ca) else a
        drop.add(b if keep == a else a)
        reasons.append(dict(pair=[a, b], kept=keep, dropped=(b if keep == a else a), reason='copy after a cover sheet' if ca != cb else 'tie: kept earlier page'))
    return drop, reasons


# ------------------------------------------------------------------ training sequences for Option 2 (other patients, shuffled)
def training_pairs(tfidf, Bmodel, n_perm=40, seed=0):
    rng = random.Random(seed); out = []
    for pdir in sorted(glob.glob(os.path.join(TRAIN, '*'))):
        if not os.path.isdir(pdir): continue
        recs, truths = {}, {}
        for tf in glob.glob(os.path.join(pdir, '*.truth.json')):
            t = json.load(open(tf, encoding='utf-8')); pdf = os.path.basename(t['pdf'])
            truths[pdf] = t
            recs[pdf] = enrich(S.extract_pages(os.path.join(pdir, pdf), 'x'), tfidf, Bmodel)
            for r in recs[pdf]: r.pop('_gray', None)
        groups = []
        for pdf, t in truths.items():
            if t['document_type'] == 'cover_sheet':
                members = [pdf] + [n for n in t['precedes']['pdf'].split(' + ') if n in recs]
                groups.append(members)
        patient = os.path.basename(pdir)
        for _ in range(n_perm):
            order = groups[:]; rng.shuffle(order)
            seq = []                                                     # (rec, doc_key)
            for g in order:
                for pdf in g:
                    for r in recs[pdf]: seq.append((r, pdf))
            for (a, da), (b, db) in zip(seq, seq[1:]):
                out.append((patient, pair_features(a, b), int(da != db)))
    return out


# ------------------------------------------------------------------ scoring
def prf(tp, fp, fn):
    P = tp / (tp + fp) if tp + fp else 1.0; R = tp / (tp + fn) if tp + fn else 1.0
    return dict(tp=tp, fp=fp, fn=fn, precision=round(P, 3), recall=round(R, 3), f1=round(2 * P * R / (P + R), 3) if P + R else 0.0)


def main():
    ds = [r for r in json.load(open(os.path.join(TRAIN, 'dataset.json'), encoding='utf-8')) if r['text'].strip()]
    B = C.train_B(ds); tfidf = B.steps[0][1]
    rep = dict(opt1_threshold=OPT1_THRESHOLD, features=FEATS)

    # ---- Option 2 training + an independent estimate (leave-one-patient-out on the shuffled training sequences) ----
    tp_ = training_pairs(tfidf, B)
    X = np.array([[f[k] for k in FEATS] for _, f, _ in tp_]); y = np.array([l for _, _, l in tp_]); pats = np.array([p for p, _, _ in tp_])
    gb = lambda: GradientBoostingClassifier(n_estimators=150, max_depth=3, random_state=0)
    # marker dropout: OCR loses ~1/4 of "Page X of Y" markers, so half of the training pairs also get a copy with the marker clues erased
    mk = [FEATS.index(k) for k in ('marker_start_next', 'marker_end_prev', 'marker_consistent')]
    rng = np.random.default_rng(0); sel = rng.random(len(y)) < 0.5
    Xm = X[sel].copy(); Xm[:, mk] = 0.5
    Xa, ya, pa = np.vstack([X, Xm]), np.concatenate([y, y[sel]]), np.concatenate([pats, pats[sel]])
    cnt = collections.Counter()
    for held in sorted(set(pats)):
        m = gb().fit(Xa[pa != held], ya[pa != held])
        for tag, Xt in (('markers_present', X[pats == held]), ('markers_erased', np.where(np.isin(np.arange(X.shape[1]), mk), 0.5, X[pats == held]))):
            pr = m.predict(Xt); yt = y[pats == held]
            cnt[(tag, 'tp')] += int(((pr == 1) & (yt == 1)).sum()); cnt[(tag, 'fp')] += int(((pr == 1) & (yt == 0)).sum()); cnt[(tag, 'fn')] += int(((pr == 0) & (yt == 1)).sum())
    rep['train_pairs'] = dict(n=len(y), boundary_rate=round(float(y.mean()), 3), patients=len(set(pats)), augmented_copies_with_markers_erased=int(sel.sum()))
    rep['option2_leave_one_patient_out_on_training_sequences'] = {tag: prf(cnt[(tag, 'tp')], cnt[(tag, 'fp')], cnt[(tag, 'fn')]) for tag in ('markers_present', 'markers_erased')}
    G = gb().fit(Xa, ya)
    rep['option2_feature_importance'] = {k: round(float(v), 3) for k, v in sorted(zip(FEATS, G.feature_importances_), key=lambda z: -z[1])}

    truth = json.load(open(os.path.join(S.BUNDLES, 'bundle_001.truth.json'), encoding='utf-8')); T = {r['bundle_page']: r for r in truth['pages']}
    srep = json.load(open(os.path.join(OUT, 'step_report.json'), encoding='utf-8')); orep = json.load(open(os.path.join(OUT, 'ocr_report.json'), encoding='utf-8'))
    dup_pairs = {'clean': srep['duplicates_clean']['C text-fuzzy>=0.90 + same numbers']['found'],
                 'fax': orep['duplicates_fax_ocr']['C2 fuzzy>=0.90 + numbers match (1 char tolerance) >=0.90']['found']}
    sources = {'clean': json.load(open(os.path.join(OUT, 'pages_clean.json'), encoding='utf-8')), 'fax': json.load(open(os.path.join(OUT, 'pages_fax_ocr.json'), encoding='utf-8'))}
    table, seg_out = [], {}
    for src, recs in sources.items():
        recs = enrich(recs, tfidf, B)
        drop, reasons = resolve_duplicates(recs, dup_pairs[src])
        seq = [r for r in recs if not r['is_blank'] and r['page'] not in drop]
        truth_start = {r['page'] for r in seq if T[r['page']]['is_boundary']}
        res = {'duplicate_resolution': reasons, 'sequence_pages': [r['page'] for r in seq]}
        pair_rows = []
        for a, b in zip(seq, seq[1:]):
            f = pair_features(a, b)
            s1 = option1(f); p2 = float(G.predict_proba(np.array([[f[k] for k in FEATS]]))[0][1])
            pair_rows.append(dict(a=a['page'], b=b['page'], truth_boundary=b['page'] in truth_start, opt1_score=s1, opt1_boundary=s1 >= OPT1_THRESHOLD,
                                  opt2_prob=round(p2, 3), opt2_boundary=p2 >= 0.5, opt2_review=max(p2, 1 - p2) < REVIEW_BELOW,
                                  types=f"{a['ptype'][:5]}->{b['ptype'][:5]}", feats={k: round(v, 2) for k, v in f.items()}))
        for name, key in (('Option 1 rules', 'opt1_boundary'), ('Option 2 trained', 'opt2_boundary'), ('baseline: every page a new doc', None), ('baseline: whole PDF one doc', 'never')):
            pred = [True if key is None else (False if key == 'never' else r[key]) for r in pair_rows]
            tr = [r['truth_boundary'] for r in pair_rows]
            res[name] = dict(**prf(sum(p and t for p, t in zip(pred, tr)), sum(p and not t for p, t in zip(pred, tr)), sum((not p) and t for p, t in zip(pred, tr))),
                             continuation_pairs_found=f"{sum((not p) and (not t) for p, t in zip(pred, tr))}/{sum(not t for t in tr)}")
            # grouping for scoring: documents = runs between predicted boundaries (first page always starts one)
            starts = [True] + pred
            docs, cur = [], []
            for r, st in zip(seq, starts):
                if st and cur: docs.append(cur); cur = []
                cur.append(r['page'])
            docs.append(cur)
            truth_docs = collections.defaultdict(list)
            for r in seq:
                d = T[r['page']]['doc_id']
                if d: truth_docs[d].append(r['page'])
            tset = {tuple(v) for v in truth_docs.values()}
            res[name]['documents_found'] = len(docs); res[name]['documents_truth'] = len(tset)
            res[name]['documents_exactly_right'] = sum(1 for d in docs if tuple(d) in tset)
            res[name]['_docs'] = docs
        res['pairs'] = pair_rows
        rep[src] = res; seg_out[src] = dict(dropped_duplicates=sorted(drop), blank=[r['page'] for r in recs if r['is_blank']], documents_option2=res['Option 2 trained']['_docs'], documents_option1=res['Option 1 rules']['_docs'])
        table.append(f'==== {src} | sequence {res["sequence_pages"]} | duplicates dropped {sorted(drop)}')
        table.append(f"{'pair':>8} {'types':>14} {'truth':>6} {'opt1 score':>10} {'opt1':>5} {'opt2 p':>7} {'opt2':>5} review")
        for r in pair_rows:
            table.append(f"{r['a']:>3}->{r['b']:<3} {r['types']:>14} {str(r['truth_boundary'])[0]:>6} {r['opt1_score']:>10.1f} {str(r['opt1_boundary'])[0]:>5} {r['opt2_prob']:>7.3f} {str(r['opt2_boundary'])[0]:>5} {'REVIEW' if r['opt2_review'] else ''}")
    for src in ('clean', 'fax'):
        for k in list(rep[src]):
            if isinstance(rep[src][k], dict) and '_docs' in rep[src][k]: rep[src][k].pop('_docs')
    json.dump(rep, open(os.path.join(OUT, 'boundary_report.json'), 'w', encoding='utf-8'), indent=1, default=str)
    json.dump(seg_out, open(os.path.join(OUT, 'segmentation.json'), 'w', encoding='utf-8'), indent=1)
    open(os.path.join(OUT, 'boundary_table.txt'), 'w', encoding='utf-8').write(chr(10).join(table))
    return rep


if __name__ == '__main__':
    r = main()
    print('training pairs:', r['train_pairs']); print('Option 2 leave-one-patient-out (training sequences):', r['option2_leave_one_patient_out_on_training_sequences'])
    print('feature importance:', r['option2_feature_importance'])
    for src in ('clean', 'fax'):
        print(f'\n##### {src}: duplicates', [(d['kept'], d['dropped']) for d in r[src]['duplicate_resolution']], '| sequence', r[src]['sequence_pages'])
        for name in ('Option 1 rules', 'Option 2 trained', 'baseline: every page a new doc', 'baseline: whole PDF one doc'):
            v = r[src][name]; print(f"  {name:34} P={v['precision']} R={v['recall']} F1={v['f1']} continuation-found={v['continuation_pairs_found']} docs exactly right {v['documents_exactly_right']}/{v['documents_truth']} (found {v['documents_found']})")
    print(open(os.path.join(OUT, 'boundary_table.txt'), encoding='utf-8').read())
