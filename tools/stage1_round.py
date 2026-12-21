"""Stage 1, Step 5: ONE train/test round.   Run:  python tools/stage1_round.py --round 1
TRAIN  = the 'train_pure' bundles of the round (train patients, the two layouts that are NOT the test layout).
TEST   = 'test_pure' (new patients, new layout = the honest hold-out) and 'test_mixed' (new patients, layouts partly seen) - reported separately.
Text comes from the fax OCR cache (never the clean text layer). Truth files are used ONLY to train labels (train bundles) and to score (test bundles).
Models:  A keyword rules (hand-written, never trained) | B TF-IDF + logistic regression | C image-layout random forest | B+C fusion
Boundaries (on the page sequence left after blank/duplicate removal): Option 1 hand-weighted rules | 2 gradient boosting on page pairs | 3 CRF on the whole sequence
Baselines: whole PDF = one document; every page = a document; A rules for classification.
Scored two ways: END-TO-END (our own blank/duplicate removal) and ORACLE-CLEANING (true junk removed) to isolate the boundary models.
Writes stage1_out/rounds/round<N>_report.json and round<N>_summary.md   (nothing else)."""
import os
import json, os, re, sys, pickle, random, difflib, collections, time, argparse
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage1_pages as S
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.model_selection import GroupKFold
import sklearn_crfsuite
sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles'); PR = os.path.join(ROOT, 'stage1_out', 'page_records'); RO = os.path.join(ROOT, 'stage1_out', 'rounds')
CLASSES = ['lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet', 'nursing_note']
REVIEW_BELOW = 0.60
OPT1_THRESHOLD = 3.0

# ---------------------------------------------------------------- Option A: keyword rules (written from the document types, before any result; never tuned)
RULES = {
    'lab_report': [(r'reference range', 2), (r'specimen', 2), (r'laboratory', 2), (r'collected', 1), (r'mg/dl', 1), (r'\bwbc\b', 1), (r'hemoglobin', 1), (r'accession', 1), (r'\bflag\b', 1), (r'\bpanel\b', 1), (r'\bunits?\b', 1)],
    'discharge_summary': [(r'discharge diagnos', 2), (r'hospital course', 2), (r'discharge medications', 2), (r'discharge summary', 2), (r'admission date', 1), (r'discharge date', 1), (r'attending', 1), (r'disposition', 1), (r'length of stay', 1)],
    'radiology_report': [(r'impression', 2), (r'findings', 2), (r'technique', 2), (r'radiolog|imaging', 2), (r'comparison', 1), (r'\bexam\b', 1), (r'x-ray', 1), (r'echocardiogra', 1), (r'\bct\b', 1), (r'\bmri\b', 1)],
    'intake_form': [(r'intake', 2), (r'marital status', 2), (r'medical history|past health', 2), (r'emergency contact', 2), (r'registration|face sheet', 2), (r'patient information', 1), (r'allergies', 1), (r'date of birth|\bdob\b', 1), (r'signature', 1)],
    'insurance': [(r'member id', 2), (r'coverage', 2), (r'authorization|approval', 2), (r'\bpolicy\b', 1), (r'\bclaim\b', 1), (r'group #', 1), (r'deductible', 1), (r'benefits', 1), (r'copay', 1), (r'insurance|health plan', 1)],
    'cover_sheet': [(r'\bfax\b|facsimile', 2), (r'pages \(including cover\)|\(cover\)', 3), (r'confidentiality notice', 2), (r'please reply|call us', 2), (r'comments:', 1), (r'\bto:', 1), (r'\bfrom:', 1), (r'\battn', 1), (r'urgent', 1)],
    'nursing_note': [(r'nursing', 2), (r'nurse|\brn\b', 1), (r'shift', 1), (r'c/o', 1), (r'nkda', 1), (r'denies', 2), (r'vitals?', 1), (r'fam hx|\bhx\b', 1), (r'progress notes', 2), (r'\bgiven\b', 1)],
}
COMPILED = {c: [(re.compile(p, re.I), w) for p, w in kws] for c, kws in RULES.items()}


def classify_A(text):
    sc = {c: sum(w for rx, w in kws if rx.search(text)) for c, kws in COMPILED.items()}; tot = sum(sc.values())
    if tot == 0: return None, {c: 0.0 for c in CLASSES}
    pr = {c: sc[c] / tot for c in CLASSES}; return max(pr, key=pr.get), pr


def train_B(texts, y):
    m = make_pipeline(TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, sublinear_tf=True), LogisticRegression(C=20, max_iter=3000, class_weight='balanced'))
    return m.fit(texts, y)


def probs_of(model, X):
    P = model.predict_proba(X); idx = {c: i for i, c in enumerate(model.classes_)}
    return [{c: float(p[idx[c]]) if c in idx else 0.0 for c in CLASSES} for p in P]


# ---------------------------------------------------------------- page-pair features (generic: no layout-specific id formats)
MK_ORDER = ('page_x_of_y', 'slash', 'pg', 'fax_strip')


def first_marker(r):
    for k in MK_ORDER:
        for m in r['markers']:
            if m['kind'] == k: return (m['x'], m['y'])
    return None


def id_overlap(a, b):
    ia, ib = a['ids'], b['ids']
    if not ia or not ib: return 0.5
    sim = lambda x, S_: any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for y in S_)
    return (sum(sim(x, ib) for x in ia) / len(ia) + sum(sim(y, ia) for y in ib) / len(ib)) / 2


FEATS = ['type_change', 'prob_l1', 'cosine', 'header_sim', 'id_overlap', 'marker_start_next', 'marker_end_prev', 'marker_consistent', 'next_is_cover', 'prev_is_cover', 'font_diff', 'inked_diff']


def pair_features(a, b):
    ma, mb = first_marker(a), first_marker(b); ha, hb = a['header_text'].lower(), b['header_text'].lower()
    cons = 0.5
    if ma and mb: cons = float(mb[0] == ma[0] + 1 and (mb[1] == ma[1] or 0 in (mb[1], ma[1])))
    return dict(type_change=float(a['ptype'] != b['ptype']), prob_l1=float(sum(abs(a['probs'][c] - b['probs'][c]) for c in CLASSES)),
                cosine=float(a['_vec'].multiply(b['_vec']).sum()), header_sim=difflib.SequenceMatcher(None, ha, hb, autojunk=False).ratio() if ha and hb else 0.5,
                id_overlap=id_overlap(a, b), marker_start_next=0.5 if mb is None else float(mb[0] == 1),
                marker_end_prev=0.5 if ma is None or ma[1] == 0 else float(ma[0] == ma[1]), marker_consistent=cons,
                next_is_cover=float(b['ptype'] == 'cover_sheet'), prev_is_cover=float(a['ptype'] == 'cover_sheet'),
                font_diff=abs(a['font_size_max'] - b['font_size_max']) / 54.0, inked_diff=abs(a['inked_block_ratio'] - b['inked_block_ratio']))


def option1(f):          # weights fixed from the plan, never tuned
    s = 0.0
    if f['marker_start_next'] == 1: s += 3
    if f['marker_end_prev'] == 1: s += 2
    if f['marker_consistent'] == 1: s -= 4
    if f['type_change']: s += 2
    if f['cosine'] < 0.30: s += 1
    if f['header_sim'] < 0.5: s += 2
    if f['header_sim'] >= 0.8: s -= 2
    if f['id_overlap'] < 0.5: s += 3
    if f['id_overlap'] >= 0.9: s -= 2
    if f['next_is_cover'] or f['prev_is_cover']: s += 3
    return s


# ---------------------------------------------------------------- Option 3: CRF features
def page_feats(seq, i, erase_markers=False):
    r = seq[i]; d = {'bias': 1.0, 'type=' + r['ptype']: 1.0}
    for c, p in r['probs'].items(): d['p_' + c] = p
    m = None if erase_markers else first_marker(r)
    if m: d.update(mark_present=1.0, mark_x1=float(m[0] == 1), mark_x=float(m[0]), mark_end=float(m[1] > 0 and m[0] == m[1]))
    else: d['mark_missing'] = 1.0
    for off, name in ((-1, 'prev'), (1, 'next')):
        j = i + off
        if not (0 <= j < len(seq)): continue
        o = seq[j]; d[name + '_cos'] = float(r['_vec'].multiply(o['_vec']).sum())
        ha, hb = r['header_text'].lower(), o['header_text'].lower()
        d[name + '_hdr'] = difflib.SequenceMatcher(None, ha, hb, autojunk=False).ratio() if ha and hb else 0.5
        d[name + '_type_same'] = float(o['ptype'] == r['ptype']); d[name + '_is_cover'] = float(o['ptype'] == 'cover_sheet'); d[name + '_ids'] = id_overlap(r, o)
        if name == 'prev':
            mo = None if erase_markers else first_marker(o)
            if m and mo: d['marker_continues_prev'] = float(m[0] == mo[0] + 1)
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


# ---------------------------------------------------------------- loading
def load(name, kind, folder=PR):
    recs = pickle.load(open(os.path.join(folder, name + '.pkl'), 'rb')); t = json.load(open(os.path.join(B, kind, name + '.truth.json'), encoding='utf-8'))
    return recs, {p['bundle_page']: p for p in t['pages']}, t


def enrich(recs, tfidf, probs):
    X = tfidf.transform([r['text'] for r in recs])
    for r, x, p in zip(recs, X, probs): r['_vec'] = x; r['probs'] = p; r['ptype'] = max(p, key=p.get)


def units_of(t):
    """Cover sheet + the document it announces stay together when we shuffle (that is how the bundles are built)."""
    docs = sorted(t['documents'], key=lambda d: min(d['pages'] if isinstance(d['pages'], list) else json.loads(d['pages']))); units = []
    for d in docs:
        pg = d['pages'] if isinstance(d['pages'], list) else json.loads(d['pages'])
        if d['doc_type'] == 'cover_sheet' or not units: units.append([pg])
        else: units[-1].append(pg)
    return units


# ---------------------------------------------------------------- duplicates & blanks on a test bundle
def edit1(a, b):
    if a == b: return True
    if abs(len(a) - len(b)) > 1: return False
    if len(a) == len(b): return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = (a, b) if len(a) < len(b) else (b, a); return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def num_match(ta, tb):
    tb = list(tb); hit = 0
    for t in ta:
        for j, u in enumerate(tb):
            if edit1(t, u): hit += 1; tb.pop(j); break
    return hit / max(len(ta), len(tb), 1)


def _grams(t, n=3):
    t = ' '.join(t.split()); return collections.Counter(t[i:i + n] for i in range(len(t) - n + 1))


def _cosc(a, b):
    d = sum(v * b[k] for k, v in a.items() if k in b); return d / (np.sqrt(sum(v * v for v in a.values())) * np.sqrt(sum(v * v for v in b.values())) + 1e-9)


TH_ = 24 * 31


def _thumb_corr(a, b):
    x = a['cfeat'][:TH_]; y = b['cfeat'][:TH_]; x = x - x.mean(); y = y - y.mean(); d = np.sqrt((x * x).sum() * (y * y).sum()); return float((x * y).sum() / d) if d else 0.0


def pair_signals(a, b, ga, gb):
    return dict(c3=_cosc(ga, gb), nm=num_match(S.number_tokens(a['text']), S.number_tokens(b['text'])), thumb=_thumb_corr(a, b))


C3_FLOOR, NM_FLOOR, IMG_FLOOR = 0.95, 0.60, 0.90


def fit_dup_rule(tr_seq):
    """Learn the duplicate rule from TRAINING bundles only (never from test data), with zero false matches allowed on training pairs.
    text rule: character-3-gram cosine >= c3 AND number match >= nm  (robust to OCR noise because it counts letter triples, not whole words)
    image rule, per page type: picture correlation >= a threshold halfway between the best wrong pair and the worst right pair (only for types where that gap is wide)"""
    rows = []
    for n, (recs, T, t) in tr_seq.items():
        live = [r for r in recs if not r['is_blank'] and len(S.norm_text(r['text'])) >= 30]; grp = {p: i for i, g in enumerate(truth_groups(T)) for p in g}
        G = {r['page']: _grams(S.norm_text(r['text'])) for r in live}
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if T[a['page']]['doc_type'] != T[b['page']]['doc_type']: continue
                sg = pair_signals(a, b, G[a['page']], G[b['page']])
                rows.append((int(a['page'] in grp and grp.get(a['page']) == grp.get(b['page'])), T[a['page']]['doc_type'], sg))
    y = np.array([r[0] for r in rows]); ty = np.array([r[1] for r in rows]); C = np.array([r[2]['c3'] for r in rows]); N = np.array([r[2]['nm'] for r in rows]); TC = np.array([r[2]['thumb'] for r in rows])
    best = None
    for t3 in np.arange(0.80, 1.0, 0.01):
        for tn in np.arange(0.0, 1.01, 0.05):
            m = (C >= t3) & (N >= tn)
            if int((m & (y == 0)).sum()) == 0 and (best is None or int((m & (y == 1)).sum()) >= best[2]): best = (float(t3), float(tn), int((m & (y == 1)).sum()))
    # Safety floors, chosen AFTER the first version of this rule dropped real pages in round 3 (two different cover sheets from the same sender
    # scored c3 0.92 and numbers 0.89). They apply to every round. A rule that is only 'perfect on the training pairs' is not safe enough.
    rule = dict(c3=max(best[0], C3_FLOOR) if best else 1.1, nm=max(best[1], NM_FLOOR) if best else 1.1, img={})
    for t in sorted(set(ty)):
        pos = TC[(ty == t) & (y == 1)]; neg = TC[(ty == t) & (y == 0)]
        if len(pos) >= 5 and len(neg) >= 30 and neg.max() < np.percentile(pos, 5) - 0.05: rule['img'][t] = max(IMG_FLOOR, float(neg.max() + np.percentile(pos, 5)) / 2)
    rule['train_pairs'] = len(y); rule['train_true'] = int(y.sum()); return rule


def find_duplicates(live, rule=None):
    toks = {r['page']: collections.Counter(S.norm_text(r['text']).split()) for r in live}; norm = {r['page']: S.norm_text(r['text']) for r in live}
    gr = {r['page']: _grams(norm[r['page']]) for r in live} if rule else {}
    found = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            pa, pb = a['page'], b['page']
            if len(norm[pa]) < 30 or len(norm[pb]) < 30: continue
            if rule and a.get('ptype') == b.get('ptype'):
                sg = pair_signals(a, b, gr[pa], gr[pb])
                if (sg['c3'] >= rule['c3'] and sg['nm'] >= rule['nm']) or sg['thumb'] >= rule['img'].get(a.get('ptype'), 9): found.append((pa, pb)); continue
            ca, cb = toks[pa], toks[pb]; dot = sum(v * cb[k] for k, v in ca.items() if k in cb)
            if dot / (np.sqrt(sum(v * v for v in ca.values())) * np.sqrt(sum(v * v for v in cb.values())) + 1e-9) < 0.80: continue
            sm = difflib.SequenceMatcher(None, norm[pa], norm[pb], autojunk=False)
            if sm.quick_ratio() < 0.90 or sm.ratio() < 0.90: continue
            if num_match(S.number_tokens(a['text']), S.number_tokens(b['text'])) >= 0.90: found.append((pa, pb))
    return found


def _link(a, b):
    if a is None or b is None: return [0.5] * len(FEATS) + [1.0]
    f = pair_features(a, b); return [f[k] for k in FEATS] + [0.0]


def keeper_vec(live_recs, i):
    return _link(live_recs[i - 1] if i > 0 else None, live_recs[i]) + _link(live_recs[i], live_recs[i + 1] if i + 1 < len(live_recs) else None)


def train_keeper(tr_seq):
    from sklearn.ensemble import GradientBoostingClassifier
    X, y = [], []
    for n, (recs, T, t) in tr_seq.items():
        live = [r for r in recs if not r['is_blank']]; idx = {r['page']: i for i, r in enumerate(live)}
        for g in truth_groups(T):
            for p in g:
                if p in idx: X.append(keeper_vec(live, idx[p])); y.append(int(T[p]['role'] == 'content'))
    return GradientBoostingClassifier(n_estimators=100, max_depth=3, random_state=0).fit(np.array(X), np.array(y)), len(y), int(sum(y))


def cover_support(seq, i):
    """A cover sheet says how many pages the transmission has (fax strip 'P.1/N' or 'TOTAL PAGES: N'); the document after it numbers
    its own pages 1, 2, 3 ... up to N-1. Count how many of the following pages do exactly that."""
    n = next((m['y'] for m in seq[i]['markers'] if m['kind'] == 'fax_strip' and m['y']), 0)
    if not n:
        hit = re.search(r'TOTAL\s*PAGES\W{0,4}(\d{1,2})', seq[i]['text'], re.I) or re.search(r'PAGES\s*\(incl[^)]*\)\W{0,4}(\d{1,2})', seq[i]['text'], re.I)
        n = int(hit.group(1)) if hit else 0
    best = 0
    for kind in ('page_x_of_y', 'slash', 'pg'):
        e, silent, got = 0, 0, 0
        for r in seq[i + 1:]:
            e += 1
            if n and e > n - 1: break
            same = [k for k in r['markers'] if k['kind'] == kind]
            if any(k['x'] == e and (not k['y'] or not n or k['y'] == n - 1) for k in same): got += 1; silent = 0
            elif same: break
            else:
                silent += 1
                if silent > 2: break
        best = max(best, got)
    return best


def count_support(seq, i):
    """Page-count check: starting from the page numbers printed on seq[i] (for example fax strip 'P.1/14'), how many neighbouring pages
    continue the count correctly, forwards (2/14, 3/14 ...) and backwards? A page with no readable number is tolerated (at most 2 in a row);
    a page with a CONTRADICTING number of the same kind ends the count. Best marker kind wins."""
    best = 0
    for m in seq[i]['markers']:
        total = 0
        for step in (1, -1):
            e, j, silent = m['x'], i, 0
            while True:
                e += step; j += step
                if j < 0 or j >= len(seq) or e < 1 or (m['y'] and e > m['y']): break
                same = [k for k in seq[j]['markers'] if k['kind'] == m['kind']]
                if any(k['x'] == e and (not m['y'] or k['y'] == m['y']) for k in same): total += 1; silent = 0
                elif same: break
                else:
                    silent += 1
                    if silent > 2: break
        best = max(best, total)
    return best


def dup_clusters(pairs):
    """Pages that match each other (directly or through a chain) are copies of ONE page: a cluster. Keep one per cluster."""
    par = {}
    def f(x):
        par.setdefault(x, x)
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    for a, b in pairs: par[f(a)] = f(b)
    cl = collections.defaultdict(list)
    for x in list(par): cl[f(x)].append(x)
    return [sorted(v) for v in cl.values() if len(v) > 1]


DUPRULE = None
KEEPER = None
KEEP_RULE = 'cover'   # 'cover' = keep the copy that follows a cover sheet (else the first); 'first' = always the first copy


def resolve_duplicates(recs, pairs, crf=None, oracle=None, keeper=None, count=False):
    """Keep exactly one page per cluster of copies. Which one? With a CRF: the one that makes the whole page order look most
    like real documents (the CRF's boundary decisions are the most confident). Without a CRF: the old simple rule."""
    by = {r['page']: r for r in recs}; live = [r['page'] for r in recs if not r['is_blank']]; drop = set(); clusters = dup_clusters(pairs)
    keep = {}
    for cl in clusters:
        def after_cover(p): i = live.index(p); return i > 0 and by[live[i - 1]]['ptype'] == 'cover_sheet' and live[i - 1] not in cl
        is_cover = by[cl[0]]['ptype'] == 'cover_sheet'
        keep[tuple(cl)] = next((p for p in cl if KEEP_RULE == 'cover' and not is_cover and after_cover(p)), cl[0])
    if count:   # page-count check: move away from the default choice only when another copy has clearly better page-number support
        for cl in clusters:
            others = set(live) - set(cl)
            for c2 in clusters:
                if c2 is not cl: others -= set(c2) - {keep[tuple(c2)]}
            def support(c):
                seq = [by[p] for p in live if p in others or p == c]; k = next(i for i, r in enumerate(seq) if r['page'] == c); return cover_support(seq, k) if by[c]['ptype'] == 'cover_sheet' else count_support(seq, k)
            sc = {c: support(c) for c in cl}; top = max(sc.values())
            if top > sc[keep[tuple(cl)]]: keep[tuple(cl)] = next(c for c in cl if sc[c] == top)
    if oracle is not None:   # DIAGNOSTIC ONLY: always keep the true original (uses the answer key) - shows how much a perfect keeper choice would be worth
        for cl in clusters: keep[tuple(cl)] = next((p for p in cl if oracle[p]['role'] == 'content'), cl[0])
    elif keeper is not None:
        liver = [by[p] for p in live]; idx = {p: i for i, p in enumerate(live)}
        for cl in clusters:
            pr = keeper.predict_proba(np.array([keeper_vec(liver, idx[p]) for p in cl]))[:, 1]; keep[tuple(cl)] = cl[int(np.argmax(pr))]
    elif crf is not None and KEEP_RULE != 'first':
        def score(kept_pages):
            seq = [by[p] for p in live if p in kept_pages]
            if len(seq) < 2: return 0.0
            m = crf.predict_marginals_single(seq_feats(seq))
            return float(sum(np.log(max(x['B'], 1 - x['B'], 1e-6)) for x in m[1:]))
        for cl in clusters:
            if len(cl) < 2: continue
            others = set(live) - set(cl)
            for c2 in clusters:
                if c2 is not cl: others -= set(c2) - {keep[tuple(c2)]}
            best = max(cl, key=lambda c: (score(others | {c}), -cl.index(c)))
            keep[tuple(cl)] = best
    for cl in clusters: drop |= set(cl) - {keep[tuple(cl)]}
    return drop


def truth_groups(T):
    """Truth: an original page plus all its copies = one group (copies point to the original through duplicate_of)."""
    root = {}
    def f(p):
        while root.get(p, p) != p: p = root[p]
        return p
    for p, x in T.items():
        if x['role'] == 'duplicate': root[p] = f(x['duplicate_of'])
    g = collections.defaultdict(list)
    for p, x in T.items():
        if x['role'] == 'duplicate' or p in set(root.values()): g[f(p)].append(p)
    return [sorted(v) for v in g.values() if len(v) > 1]


def score_dup_drops(drop, T):
    """Page level: a dropped page is right when it belongs to a truth group and at least one member of that group stays."""
    ok = bad = 0; need = 0; grp = {p: i for i, g in enumerate(truth_groups(T)) for p in g}; groups = truth_groups(T)
    for g in groups: need += len(g) - 1
    for p in drop:
        if p in grp and any(q not in drop for q in groups[grp[p]]): ok += 1
        else: bad += 1
    return ok, bad, need


# ---------------------------------------------------------------- duplicate tier 2: "possible duplicate" -> review queue (never dropped)
TH_ = 24 * 31
T2_FEATS = ['cos', 'quick', 'nummatch', 'thumbcorr', 'gridcorr', 'rowcorr', 'font']
T2_THRESHOLD = 0.90   # fixed in advance (not tuned on test data)


def _corr(a, b):
    a = a - a.mean(); b = b - b.mean(); d = np.sqrt((a * a).sum() * (b * b).sum()); return float((a * b).sum() / d) if d else 0.0


def tier2_candidates(live, drop):
    """All pairs of pages we kept (not dropped by tier 1) that look alike in words OR in picture. Returns (page_a, page_b, feature_vector)."""
    kept = [r for r in live if r['page'] not in drop and len(S.norm_text(r['text'])) >= 30]
    nrm = {r['page']: S.norm_text(r['text']) for r in kept}; tok = {p: collections.Counter(v.split()) for p, v in nrm.items()}
    nrm_len = {p: np.sqrt(sum(v * v for v in c.values())) for p, c in tok.items()}; out = []
    for i, a in enumerate(kept):
        for b in kept[i + 1:]:
            pa, pb = a['page'], b['page']; ca, cb = tok[pa], tok[pb]
            cos = sum(v * cb[k] for k, v in ca.items() if k in cb) / (nrm_len[pa] * nrm_len[pb] + 1e-9)
            tc = _corr(a['cfeat'][:TH_], b['cfeat'][:TH_])
            if cos < 0.5 and tc < 0.5: continue
            q = difflib.SequenceMatcher(None, nrm[pa], nrm[pb], autojunk=False).quick_ratio() if cos >= 0.5 else 0.0
            nm = num_match(S.number_tokens(a['text']), S.number_tokens(b['text'])) if cos >= 0.5 else 0.0
            out.append((pa, pb, [cos, q, nm, tc, _corr(a['cfeat'][TH_:TH_ + 80], b['cfeat'][TH_:TH_ + 80]), _corr(a['cfeat'][TH_ + 80:TH_ + 120], b['cfeat'][TH_ + 80:TH_ + 120]),
                                 abs(a['font_size_max'] - b['font_size_max']) / 54.0]))
    return out


def train_tier2(tr_seq):
    X, y = [], []
    for n, (recs, T, t) in tr_seq.items():
        for r in recs: r['text_source'] = 'ocr' if r['text'].strip() else 'none'; r['ocr_mean_conf'] = r['mean_conf']; r.update(S.detect_blank(r))
        live = [r for r in recs if not r['is_blank']]; grp = {p: i for i, g in enumerate(truth_groups(T)) for p in g}
        for pa, pb, f in tier2_candidates(live, set()):
            X.append(f); y.append(int(pa in grp and grp.get(pa) == grp.get(pb)))
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, class_weight='balanced', max_iter=2000)).fit(np.array(X), np.array(y)), len(y), int(sum(y))


# ---------------------------------------------------------------- scoring helpers
def prf(tp, fp, fn):
    P = tp / (tp + fp) if tp + fp else 1.0; R = tp / (tp + fn) if tp + fn else 1.0
    return dict(tp=tp, fp=fp, fn=fn, precision=round(P, 4), recall=round(R, 4), f1=round(2 * P * R / (P + R), 4) if P + R else 0.0)


def truth_docs(T):
    d = collections.defaultdict(list)
    for p, r in T.items():
        if r['role'] == 'content' and r['doc_id']: d[r['doc_id']].append(p)
    return [tuple(sorted(v)) for v in d.values()]


def stand_ins(kept, T):
    """A kept COPY may stand in for a dropped ORIGINAL when only junk (blank/copy pages) lies between them: for a human it is the same place in the file.
    Returns {copy: original}. A copy far from the original (real pages in between) is NOT a stand-in: that is a genuine placement error."""
    sub = {}
    for g in truth_groups(T):
        for o in g:
            if T[o]['role'] != 'content' or o in kept: continue
            for c in g:
                if c in kept and T[c]['role'] == 'duplicate' and all(T[q]['role'] in ('blank', 'duplicate') for q in range(min(o, c) + 1, max(o, c))): sub[c] = o; break
    return sub


def score_boundaries(seq_pages, pred, T, sub=None):
    """pred[i]: does seq_pages[i+1] start a document? Compare documents after removing truth-junk pages from our runs."""
    sub = sub or {}; junk = {p for p, r in T.items() if r['role'] in ('blank', 'duplicate')}; runs, cur = [], []
    for p, st in zip(seq_pages, [True] + list(pred)):
        if st and cur: runs.append(cur); cur = []
        cur.append(p)
    runs.append(cur); pdocs = [tuple(sub.get(p, p) for p in r if p in sub or p not in junk) for r in runs]; pdocs = [d for d in pdocs if d]
    tdocs = truth_docs(T); ts, ps = {min(d) for d in tdocs}, {min(d) for d in pdocs}
    return dict(**prf(len(ts & ps), len(ps - ts), len(ts - ps)), docs_found=len(pdocs), docs_truth=len(tdocs), docs_exact=len(set(pdocs) & set(tdocs)))


def add(acc, m):
    for k in ('tp', 'fp', 'fn', 'docs_found', 'docs_truth', 'docs_exact'): acc[k] = acc.get(k, 0) + m[k]


def finish(acc):
    out = dict(acc); out.update(prf(acc['tp'], acc['fp'], acc['fn'])); out['docs_exact_rate'] = round(acc['docs_exact'] / max(acc['docs_truth'], 1), 4); return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--round', type=int, default=1); ap.add_argument('--no-shuffle', action='store_true'); ap.add_argument('--old-dup-rule', action='store_true', help='use only the original tier-1 duplicate rule (for comparison)'); ap.add_argument('--keep', default='count', choices=['crf','cover','first','oracle','model','count'], help='which copy to keep: count = cover rule, overridden when the page-number count clearly supports another copy (default); cover = the copy after a real cover sheet, else the first; crf = the copy that makes the page order most document-like (tested: no gain, slower); first'); ap.add_argument('--stress', action='store_true', help='score ONLY the stress bundles whose patient is a TEST patient of this round'); ap.add_argument('--exclude', default='', help='skip TEST bundles whose name contains this text (training is unchanged)'); ap.add_argument('--damage', nargs='?', const='all', help='damage test: score the undamaged test sets and every damaged copy of them (made by stage1_damage.py make), or only the comma-separated conditions given; training is unchanged'); a = ap.parse_args()
    global KEEP_RULE; KEEP_RULE = 'first' if a.keep == 'first' else 'cover'
    tag = ('' if a.keep == 'count' else '_keep' + a.keep) + ('_without_' + a.exclude if a.exclude else '') + ('_stress' if a.stress else '') + (('_damage' if a.damage == 'all' else '_damage2') if a.damage else '')
    t0 = time.time(); os.makedirs(RO, exist_ok=True)
    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8')); kind = {b['name']: b['kind'] for b in M['bundles']}; R = M['rounds'][str(a.round)]
    # ---- leakage guards
    train_names = R['train_pure']; tp_ = {json.load(open(os.path.join(B, 'pure', n + '.truth.json'), encoding='utf-8'))['patient_key'] for n in train_names}
    assert not (tp_ & set(R['test_patients'])), 'a test patient is in training'
    assert all(not n.endswith('_' + R['test_layout']) for n in train_names), 'test layout used in training'
    print(f'round {a.round}: test layout {R["test_layout"]} | train bundles {len(train_names)} ({len(tp_)} patients) | test_pure {len(R["test_pure"])} | test_mixed {len(R["test_mixed"])}', flush=True)

    # ---- training pages
    rows = []; tr_seq = {}
    for n in train_names:
        recs, T, t = load(n, 'pure'); tr_seq[n] = (recs, T, t)
        for r in recs:
            if T[r['page']]['role'] != 'blank' and r['text'].strip(): rows.append((r, T[r['page']]['doc_type'], t['patient_key']))
    texts = [r['text'] for r, _, _ in rows]; y = np.array([l for _, l, _ in rows]); grp = np.array([g for _, _, g in rows]); Xc = np.array([r['cfeat'] for r, _, _ in rows])
    print(f'training pages {len(rows)} | by class {dict(collections.Counter(y))}', flush=True)
    Bm = train_B(texts, y); tfidf = Bm.steps[0][1]
    Cm = RandomForestClassifier(n_estimators=300, random_state=0, class_weight='balanced', n_jobs=2).fit(Xc, y)
    # cross-fitted B probabilities for the training pages (so the boundary models never see over-confident, self-predicted types)
    cf = {}
    for tr, te in GroupKFold(4).split(texts, y, grp):
        m = train_B([texts[i] for i in tr], y[tr]); P = probs_of(m, [texts[i] for i in te])
        for i, p in zip(te, P): cf[id(rows[i][0])] = p
    for n, (recs, T, t) in tr_seq.items():
        for r in recs: r['_cf'] = cf.get(id(r)) or probs_of(Bm, [r['text']])[0]
        enrich(recs, tfidf, [r['_cf'] for r in recs])
    # ---- training sequences for boundary models (true cleaning; document units shuffled a few times)
    rng = random.Random(0); pairs_X, pairs_y, crf_X, crf_Y = [], [], [], []
    for n, (recs, T, t) in tr_seq.items():
        by = {r['page']: r for r in recs}; units = units_of(t)
        orders = [list(range(len(units)))] + ([] if a.no_shuffle else [rng.sample(range(len(units)), len(units)) for _ in range(4)])
        for od in orders:
            seq, tags = [], []
            for ui in od:
                for d in units[ui]:
                    for k, p in enumerate(d): seq.append(by[p]); tags.append('B' if k == 0 else 'I')
            for x, z, tg in zip(seq, seq[1:], tags[1:]): pairs_X.append(pair_features(x, z)); pairs_y.append(int(tg == 'B'))
            f = seq_feats(seq); crf_X.append(f); crf_Y.append(tags); crf_X.append(drop_markers(f, rng)); crf_Y.append(tags)
    PX = np.array([[f[k] for k in FEATS] for f in pairs_X]); PY = np.array(pairs_y); mk = [FEATS.index(k) for k in ('marker_start_next', 'marker_end_prev', 'marker_consistent')]
    sel = np.random.default_rng(0).random(len(PY)) < 0.5; Xm = PX[sel].copy(); Xm[:, mk] = 0.5
    G = GradientBoostingClassifier(n_estimators=150, max_depth=3, random_state=0).fit(np.vstack([PX, Xm]), np.concatenate([PY, PY[sel]]))
    crf = sklearn_crfsuite.CRF(algorithm='lbfgs', c1=0.05, c2=0.05, max_iterations=150, all_possible_transitions=True).fit(crf_X, crf_Y)
    T2, t2n, t2pos = train_tier2(tr_seq); print(f'tier-2 duplicate model: {t2n} training pairs, {t2pos} true duplicate pairs | {time.time() - t0:.0f}s', flush=True)
    global KEEPER; KEEPER, kn, kpos = train_keeper(tr_seq); print(f'keeper model: {kn} training pages ({kpos} originals)', flush=True)
    global DUPRULE; DUPRULE = None if a.old_dup_rule else fit_dup_rule(tr_seq); print('duplicate rule (learned on training bundles):', DUPRULE, flush=True)
    print(f'boundary training: {len(PY)} pairs (boundary rate {PY.mean():.3f}), {len(crf_X)} CRF sequences | {time.time() - t0:.0f}s', flush=True)

    # ---- test
    report = dict(round=a.round, test_layout=R['test_layout'], train_bundles=len(train_names), train_patients=len(tp_), train_pages=len(rows), review_threshold=REVIEW_BELOW, sets={})
    sets_to_run = (('test_pure', [n for n in R['test_pure'] if not a.exclude or a.exclude not in n]), ('test_mixed', [n for n in R['test_mixed'] if not a.exclude or a.exclude not in n]))
    if a.stress:
        stress = [n for n, k in kind.items() if k == 'stress' and n.split('_', 1)[1] in R['test_patients']]; assert stress, 'no stress bundle has a test patient in this round'
        sets_to_run = (('test_stress', stress),); print('stress bundles scored:', stress, flush=True)
    sets_to_run = [(s, names, PR) for s, names in sets_to_run]
    if a.damage:
        import stage1_damage as D
        stress = [n for n, k in kind.items() if k == 'stress' and n.split('_', 1)[1] in R['test_patients']]
        base = [(s, names) for s, names, _ in sets_to_run if s != 'test_stress'] + ([('test_stress', stress)] if stress else [])
        sets_to_run = [(f'{c}|{s}', names, PR if c == 'none' else os.path.join(D.DR, c)) for c in ['none'] + (list(D.CONDITIONS) if a.damage == 'all' else a.damage.split(',')) for s, names in base]
    for setname, names, folder in sets_to_run:
        cls = {k: dict(true=[], pred=[], conf=[], cont=[]) for k in ('A_rules', 'B_text', 'C_image', 'B+C_fusion')}
        blank = dict(tp=0, fp=0, fn=0); dupp = dict(tp=0, fp=0, fn=0); dpage = dict(ok=0, bad=0, need=0, cross_group_pairs=0, swapped=0); t2 = dict(flag_pairs=0, flag_right=0, flag_pages=0, pages=0, missed_after_tier1=0, missed_flagged=0); lost = 0; content_pages = 0
        bacc = {s: {o: {} for o in ('Option 1 rules', 'Option 2 trained', 'Option 3 CRF', 'baseline: whole PDF = 1 document', 'baseline: every page = a document')} for s in ('end_to_end', 'oracle_cleaning')}
        per_bundle = []; markers_found = 0; n_pages = 0
        for n in names:
            recs, T, t = load(n, kind[n], folder)
            for r in recs: r['text_source'] = 'ocr' if r['text'].strip() else 'none'; r['ocr_mean_conf'] = r['mean_conf']; r.update(S.detect_blank(r))
            enrich(recs, tfidf, probs_of(Bm, [r['text'] for r in recs]))
            Pc = Cm.predict_proba(np.array([r['cfeat'] for r in recs])); cidx = {c: i for i, c in enumerate(Cm.classes_)}
            for r, pc in zip(recs, Pc):
                r['probs_C'] = {c: float(pc[cidx[c]]) if c in cidx else 0.0 for c in CLASSES}; r['probs_F'] = {c: 0.5 * r['probs_C'][c] + 0.5 * r['probs'][c] for c in CLASSES}
            # blank + duplicates
            tb = {p for p, x in T.items() if x['role'] == 'blank'}; fb = {r['page'] for r in recs if r['is_blank']}
            blank['tp'] += len(tb & fb); blank['fp'] += len(fb - tb); blank['fn'] += len(tb - fb)
            live = [r for r in recs if not r['is_blank']]; pairs = find_duplicates(live, DUPRULE); drop = resolve_duplicates(recs, pairs, crf=crf if a.keep == 'crf' else None, oracle=T if a.keep == 'oracle' else None, keeper=KEEPER if a.keep == 'model' else None, count=a.keep == 'count')
            tdp = {tuple(sorted((p, x['duplicate_of']))) for p, x in T.items() if x['role'] == 'duplicate'}; fdp = {tuple(sorted(p)) for p in pairs}
            dupp['tp'] += len(tdp & fdp); dupp['fp'] += len(fdp - tdp); dupp['fn'] += len(tdp - fdp)   # old pair-level (copy,original) score, kept for comparison
            cand = tier2_candidates(live, drop); tgrp2 = {p_: i for i, g_ in enumerate(truth_groups(T)) for p_ in g_}; fl = []
            if cand:
                pr_ = T2.predict_proba(np.array([f_ for _, _, f_ in cand]))[:, 1]; fl = [(a_, b_) for (a_, b_, _), q_ in zip(cand, pr_) if q_ >= T2_THRESHOLD]
            t2['flag_pairs'] += len(fl); t2['flag_right'] += sum(1 for a_, b_ in fl if a_ in tgrp2 and tgrp2.get(a_) == tgrp2.get(b_)); t2['pages'] += len(recs)
            t2['flag_pages'] += len({p_ for pr2 in fl for p_ in pr2})
            miss = {p_ for g_ in truth_groups(T) for p_ in g_ if T[p_]['role'] == 'duplicate' and p_ not in drop}   # real copies that tier 1 left in the file
            t2['missed_after_tier1'] += len(miss); t2['missed_flagged'] += len([p_ for p_ in miss if any(p_ in pr2 for pr2 in fl)])
            gok, gbad, gneed = score_dup_drops(drop, T); dpage['ok'] += gok; dpage['bad'] += gbad; dpage['need'] += gneed
            tgrp = {p_: i for i, g_ in enumerate(truth_groups(T)) for p_ in g_}; dpage['cross_group_pairs'] += sum(1 for a_, b_ in pairs if tgrp.get(a_, -1) != tgrp.get(b_, -2))
            # page classification (all truth-non-blank pages + truth blank pages, predicted 'blank' when we flagged blank)
            for r in recs:
                x = T[r['page']]; true = 'blank' if x['role'] == 'blank' else x['doc_type']; n_pages += 1; markers_found += bool(r['markers'])
                for k, pr in (('A_rules', classify_A(r['text'])), ('B_text', (r['ptype'], r['probs'])), ('C_image', (max(r['probs_C'], key=r['probs_C'].get), r['probs_C'])),
                              ('B+C_fusion', (max(r['probs_F'], key=r['probs_F'].get), r['probs_F']))):
                    pred, probs = pr; lab = 'blank' if r['is_blank'] else (pred or 'unknown')
                    cls[k]['true'].append(true); cls[k]['pred'].append(lab); cls[k]['conf'].append(max(probs.values()) if probs and not r['is_blank'] else 1.0); cls[k]['cont'].append((x.get('source_page') or 1) > 1)
            # boundaries
            junk = {p for p, x in T.items() if x['role'] in ('blank', 'duplicate')}
            for setting, seq in (('end_to_end', [r for r in recs if not r['is_blank'] and r['page'] not in drop]), ('oracle_cleaning', [r for r in recs if T[r['page']]['role'] == 'content'])):
                if setting == 'end_to_end':
                    kept = {r['page'] for r in seq}; gl = truth_groups(T); gi = {p_: g_ for g_ in gl for p_ in g_}
                    lost += sum(1 for p, x in T.items() if x['role'] == 'content' and p not in kept and not (p in gi and any(q in kept for q in gi[p])))   # really gone: no copy of it survives
                    dpage['swapped'] += sum(1 for p, x in T.items() if x['role'] == 'content' and p not in kept and p in gi and any(q in kept for q in gi[p])) - len(stand_ins(kept, T))   # original dropped, a copy kept instead
                    content_pages += sum(1 for x in T.values() if x['role'] == 'content')
                pg = [r['page'] for r in seq]; p1, p2 = [], []
                for u, v in zip(seq, seq[1:]):
                    f = pair_features(u, v); p1.append(option1(f) >= OPT1_THRESHOLD); p2.append(G.predict_proba(np.array([[f[k] for k in FEATS]]))[0][1] >= 0.5)
                p3 = [m['B'] >= 0.5 for m in crf.predict_marginals_single(seq_feats(seq))[1:]]
                preds = {'Option 1 rules': p1, 'Option 2 trained': p2, 'Option 3 CRF': p3, 'baseline: whole PDF = 1 document': [False] * len(p1), 'baseline: every page = a document': [True] * len(p1)}
                for o, pd in preds.items():
                    m = score_boundaries(pg, pd, T, sub=stand_ins(set(pg), T) if setting == 'end_to_end' else None); add(bacc[setting][o], m)
                    if setting == 'end_to_end' and o == 'Option 3 CRF': per_bundle.append((n, round(m['f1'], 3), m['docs_exact'], m['docs_truth']))
        # ---- aggregate classification
        from sklearn.metrics import confusion_matrix
        labs = CLASSES + ['blank']; creport = {}
        for k, d in cls.items():
            yt, yp = d['true'], d['pred']; per = {}
            for c in labs:
                tp = sum(1 for t_, p_ in zip(yt, yp) if t_ == c and p_ == c); fp = sum(1 for t_, p_ in zip(yt, yp) if t_ != c and p_ == c); fn = sum(1 for t_, p_ in zip(yt, yp) if t_ == c and p_ != c)
                per[c] = dict(**prf(tp, fp, fn), support=tp + fn)
            nb = [i for i, t_ in enumerate(yt) if t_ != 'blank']; wrong = [i for i in nb if yt[i] != yp[i]]
            cont = [i for i in nb if d['cont'][i]]
            creport[k] = dict(accuracy_all_pages=round(float(np.mean([a_ == b_ for a_, b_ in zip(yt, yp)])), 4), accuracy_non_blank_pages=round(float(np.mean([yt[i] == yp[i] for i in nb])), 4),
                              accuracy_continuation_pages=round(float(np.mean([yt[i] == yp[i] for i in cont])), 4), per_class=per,
                              errors=len(wrong), errors_flagged_for_review=sum(1 for i in wrong if d['conf'][i] < REVIEW_BELOW or yp[i] == 'unknown'),
                              correct_pages_sent_to_review=sum(1 for i in nb if yt[i] == yp[i] and d['conf'][i] < REVIEW_BELOW),
                              confusion_matrix=dict(labels=labs + ['unknown'], rows_true_cols_pred=confusion_matrix(yt, yp, labels=labs + ['unknown']).tolist()))
        report['sets'][setname] = dict(bundles=len(names), pages=n_pages, classification=creport, blank_detection=prf(**blank), duplicate_pairs=prf(**dupp), duplicate_tier2=dict(t2, pair_precision=round(t2['flag_right'] / max(t2['flag_pairs'], 1), 4), copies_caught_share=round(t2['missed_flagged'] / max(t2['missed_after_tier1'], 1), 4), review_share_of_pages=round(t2['flag_pages'] / max(t2['pages'], 1), 4)), duplicate_pages=dict(dpage, precision=round(dpage['ok'] / max(dpage['ok'] + dpage['bad'], 1), 4), recall=round(dpage['ok'] / max(dpage['need'], 1), 4)),
                                       content_pages_wrongly_removed=dict(n=lost, of=content_pages, share=round(lost / max(content_pages, 1), 4)),
                                       boundaries={s: {o: finish(v) for o, v in d.items()} for s, d in bacc.items()},
                                       option3_per_bundle_end_to_end_f1_min_median=[min(x[1] for x in per_bundle), float(np.median([x[1] for x in per_bundle]))],
                                       pages_with_a_marker_found=round(markers_found / n_pages, 3), per_bundle_option3_end_to_end=per_bundle)
        print(f'  {setname} done ({time.time() - t0:.0f}s)', flush=True)
    json.dump(report, open(os.path.join(RO, f'round{a.round}{tag}_report.json'), 'w', encoding='utf-8'), indent=1)
    # ---- short summary
    L = [f'# Stage 1 - round {a.round} (test layout {R["test_layout"]})', f'train: {len(tp_)} patients, {len(train_names)} bundles, {len(rows)} pages; review threshold {REVIEW_BELOW}', '']
    for sn, s in report['sets'].items():
        L += [f'## {sn} ({s["bundles"]} bundles, {s["pages"]} pages)', '', '### page classification (all pages, blank = predicted from image+OCR)', '| method | acc all | acc non-blank | continuation | errors | errors flagged for review |', '|---|---|---|---|---|---|']
        for k, v in s['classification'].items(): L.append(f'| {k} | {v["accuracy_all_pages"]} | {v["accuracy_non_blank_pages"]} | {v["accuracy_continuation_pages"]} | {v["errors"]} | {v["errors_flagged_for_review"]} |')
        L += ['', f'blank detection: {s["blank_detection"]}', f'duplicate pairs (old, copy->original): {s["duplicate_pairs"]}', f'duplicate pages dropped (group-aware): {s["duplicate_pages"]}', f'duplicate tier 2 (flag for review, never drop): {s["duplicate_tier2"]}', f'content pages wrongly removed: {s["content_pages_wrongly_removed"]}', f'pages with a page marker found: {s["pages_with_a_marker_found"]}', '', '### boundaries (document-start P/R; documents exactly right)', '| setting | method | P | R | F1 | docs exact |', '|---|---|---|---|---|---|']
        for st, d in s['boundaries'].items():
            for o, v in d.items(): L.append(f'| {st} | {o} | {v["precision"]} | {v["recall"]} | {v["f1"]} | {v["docs_exact"]}/{v["docs_truth"]} ({v["docs_exact_rate"]}) |')
        L.append('')
    open(os.path.join(RO, f'round{a.round}{tag}_summary.md'), 'w', encoding='utf-8').write('\n'.join(L)); print('\n'.join(L)); print(f'total {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
