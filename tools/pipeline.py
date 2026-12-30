"""Stage 1 + Stage 2 joined: one PDF in, documents and their extracted content out. No answer key is used anywhere in `run`.
Train the page-type and document-boundary models (once):
    python tools/pipeline.py train --model all            all 132 pure bundles (for real use)
    python tools/pipeline.py train --model round3         only the round-3 training bundles (so round-3 test bundles stay unseen: for honest checks)
Run on any PDF:
    python tools/pipeline.py run path/to/file.pdf --model all --readers 2 --out pipeline_out/myfile
Steps: OCR every page (Tesseract) -> page records -> page type (text model) -> blank pages -> suspected copies (kept, never deleted) -> document boundaries (CRF)
       -> document type -> the Stage 2 reader for that type (with a second OCR reader, RapidOCR, if --readers 2) -> result.json + report.md
Everything is written into the --out folder; OCR results are cached there, so a second run on the same PDF is fast."""
import argparse, collections, ctypes, json, os, pickle, random, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duplicates as DUP
import stage1_pages as S
import stage1_prep as PREP
import stage1_round as SR
import stage1_ocr_all as OCR
import rapid_ocr_run as RAPID
import stage2_lab as LAB
import stage2_patient as PAT
import stage2_discharge as DIS
import stage2_radiology as RAD
import stage2_nursing as NUR
import stage2_intake as INT
import stage2_insurance as INS
import stage2_cover as COV
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold
import sklearn_crfsuite

ROOT = SR.ROOT
MODELS = os.path.join(ROOT, 'models')
READERS = ('lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet', 'nursing_note')
LOW_TYPE_CONF = 0.60


# ================================================================ training
def train(names, label):
    t0 = time.time(); rows = []; tr_seq = {}
    for n in names:
        recs, T, t = SR.load(n, 'pure'); tr_seq[n] = (recs, T, t)
        for r in recs:
            r['text_source'] = 'ocr' if r['text'].strip() else 'none'; r['ocr_mean_conf'] = r['mean_conf']; r.update(S.detect_blank(r))
            if T[r['page']]['role'] != 'blank' and r['text'].strip(): rows.append((r, T[r['page']]['doc_type'], t['patient_key']))
    texts = [r['text'] for r, _, _ in rows]; y = np.array([l for _, l, _ in rows]); grp = np.array([g for _, _, g in rows]); Xc = np.array([r['cfeat'] for r, _, _ in rows])
    print(f'training on {len(names)} bundles, {len(rows)} pages', flush=True)
    Bm = SR.train_B(texts, y); tfidf = Bm.steps[0][1]
    Cm = RandomForestClassifier(n_estimators=300, random_state=0, class_weight='balanced', n_jobs=2).fit(Xc, y)
    cf = {}
    for tr, te in GroupKFold(4).split(texts, y, grp):                    # page types for the training pages come from models that did not see them
        m = SR.train_B([texts[i] for i in tr], y[tr]); P = SR.probs_of(m, [texts[i] for i in te])
        for i, p in zip(te, P): cf[id(rows[i][0])] = p
    for n, (recs, T, t) in tr_seq.items():
        for r in recs: r['_cf'] = cf.get(id(r)) or SR.probs_of(Bm, [r['text']])[0]
        SR.enrich(recs, tfidf, [r['_cf'] for r in recs])
    rng = random.Random(0); crf_X, crf_Y = [], []
    for n, (recs, T, t) in tr_seq.items():
        by = {r['page']: r for r in recs}; units = SR.units_of(t)
        for od in [list(range(len(units)))] + [rng.sample(range(len(units)), len(units)) for _ in range(4)]:
            seq, tags = [], []
            for ui in od:
                for d in units[ui]:
                    for k, p in enumerate(d): seq.append(by[p]); tags.append('B' if k == 0 else 'I')
            f = SR.seq_feats(seq); crf_X.append(f); crf_Y.append(tags); crf_X.append(SR.drop_markers(f, rng)); crf_Y.append(tags)
    crf = sklearn_crfsuite.CRF(algorithm='lbfgs', c1=0.05, c2=0.05, max_iterations=150, all_possible_transitions=True).fit(crf_X, crf_Y)
    duprule = SR.fit_dup_rule(tr_seq)
    os.makedirs(MODELS, exist_ok=True)
    pickle.dump(dict(Bm=Bm, Cm=Cm, crf=crf, duprule=duprule, trained_on=list(names), label=label, built=time.strftime('%Y-%m-%d %H:%M')), open(os.path.join(MODELS, f'stage1_{label}.pkl'), 'wb'))
    print(f'saved models/stage1_{label}.pkl  ({time.time() - t0:.0f}s)')


def load_model(label): return pickle.load(open(os.path.join(MODELS, f'stage1_{label}.pkl'), 'rb'))


# ================================================================ OCR of a new PDF
def ocr_pdf(pdf, out_dir, workers=2):
    """Tesseract on every page; cached in out_dir/ocr.json (same record format as stage1_out/ocr_cache)."""
    path = os.path.join(out_dir, 'ocr.json')
    if os.path.exists(path): return json.load(open(path, encoding='utf-8'))['pages']
    import pymupdf; n = pymupdf.open(pdf).page_count; t0 = time.time(); print(f'OCR (Tesseract) of {n} pages ...', flush=True)
    from multiprocessing import Pool
    with Pool(workers, initializer=OCR.init_worker) as pool: pages = pool.map(OCR.ocr_page, [(pdf, i) for i in range(n)])
    with open(path, 'w', encoding='utf-8') as f: json.dump(dict(pdf=pdf, pages=pages), f)
    print(f'  done in {time.time() - t0:.0f}s', flush=True)
    return pages


def second_pages(pdf, out_dir, wanted):
    """RapidOCR on the wanted page numbers (cached page by page in out_dir/rapid.json). Returns {page: record} or None if it cannot start."""
    path = os.path.join(out_dir, 'rapid.json'); have = {p['page']: p for p in json.load(open(path, encoding='utf-8'))['pages']} if os.path.exists(path) else {}
    todo = [p for p in sorted(wanted) if p not in have]
    if todo:
        try:
            import pymupdf
            from rapidocr_onnxruntime import RapidOCR
            engine = RapidOCR()
        except Exception as e:
            print(f'  second reader could not start ({type(e).__name__}: {e}); continuing with one reader. Nothing is bypassed.', flush=True); return None
        doc = pymupdf.open(pdf); old = RAPID.windows_setup(); t0 = time.time()
        try:
            for k, p in enumerate(todo):
                have[p] = RAPID.read_page(engine, doc, p - 1, pymupdf, np)
                if k % 5 == 4 or k == len(todo) - 1:
                    RAPID.save(path, dict(pdf=pdf, pages=[have[q] for q in sorted(have)])); print(f'  second reader: {k + 1}/{len(todo)} pages ({time.time() - t0:.0f}s)', flush=True)
        finally: RAPID.windows_restore(old)
    return have



# ================================================================ lab report boundaries: page counter, declared total, report id
import difflib, re
REFINE = os.environ.get('PIPELINE_REFINE', '1') != '0'


def _alike(a, b): return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def _tokens(text): return PREP.RX_ID.findall(text.upper())


def _counter(r):
    """The page's own page number (x, total) from its footer markers, or None. Fax-strip numbers do not count."""
    for k in ('page_x_of_y', 'slash', 'pg'):
        for m in r['markers']:
            if m['kind'] == k: return m['x'], m['y']
    return None


def _report_ids(r, patient_level):
    """Identifiers printed in both the header and the footer of the page, minus those that also appear on pages of other document types (patient numbers)."""
    h, f = _tokens(r['header_text']), _tokens(r['footer_text'])
    return [t for t in h if any(_alike(t, u) for u in f) and not any(_alike(t, q) for q in patient_level)]


def refine_labs(seq, starts):
    """Fix lab-report document starts using clues the boundary model only sees vaguely. Only neighbouring pages that are both lab pages are touched.
    Clues for 'same report': page numbers count on (3 then 4), the report is still short of its declared total, both pages print the same report id.
    Clues for 'new report': the page number restarts or goes back, the declared total is already reached, both pages print a report id and the ids differ.
    If the clues all point one way the model's choice is overridden; if they disagree, or there are none, the model's choice stays.
    One conflict is settled on purpose: the page number restarts but the report id is the same as the page before = the first page sent again, so it is dropped as a repeat.
    Returns (starts, changes, repeats) where repeats are page numbers to remove."""
    patient = [t for r in seq if r['ptype'] != 'lab_report' for t in r['ids']]
    ids = [_report_ids(r, patient) if r['ptype'] == 'lab_report' else [] for r in seq]; out = list(starts); changed = []; repeats = []
    first = 0; prev = 0
    for i in range(1, len(seq)):
        a, b = seq[prev], seq[i]
        if a['ptype'] != 'lab_report' or b['ptype'] != 'lab_report':
            if out[i]: first = i
            prev = i; continue
        ma, mb = _counter(a), _counter(b); count = sum(1 for k in range(first, i) if seq[k]['page'] not in repeats)
        ma = ma if ma and ma[0] <= count + 1 else None; mb = mb if mb and mb[0] <= count + 2 else None          # a page number larger than the pages seen so far is a misread
        declared = next((m[1] for j in range(first, i) for m in [_counter(seq[j])] if m and m[1] > 1), 0)
        same_id = bool(ids[prev] and ids[i] and any(_alike(x, y) for x in ids[prev] for y in ids[i])); other_id = bool(ids[prev] and ids[i]) and not same_id
        same_n = bool(ma and mb and mb[0] == ma[0] + 1) + bool(declared and count < declared and not (mb and mb[0] == 1)); same = same_n + same_id
        restart = bool(mb and mb[0] == 1 and (ma is None or ma[0] >= 1)) or bool(ma and mb and mb[0] <= ma[0])
        reached = bool(declared and count >= declared); new = restart + reached + other_id
        if mb and mb[0] == 1 and restart and same_id and not same_n and not other_id and count >= 2 and not out[i]:
            repeats.append(b['page']); changed.append((b['page'], 'repeat')); continue          # not a new page of the report, not a new report
        want = out[i]
        if new and not same: want = True
        elif same and not new: want = False
        if want != out[i]: changed.append((b['page'], 'split' if want else 'join'))
        out[i] = want
        if out[i]: first = i
        prev = i
    return out, changed, repeats


# ================================================================ Stage 1 on a page list
def records_for(pdf, ocr_pages, name='input'):
    """The same per-page record that stage1_prep builds for the bundles, for any PDF."""
    import pymupdf
    doc = pymupdf.open(pdf); recs = []
    for p in ocr_pages:
        H = p['height']; lines = collections.OrderedDict()
        for w in p['words']: lines.setdefault((w[6], w[7], w[8]), []).append(w)
        ls = [(min(x[1] for x in ws) / H, max(x[1] + x[3] for x in ws) / H, ' '.join(x[5] for x in sorted(ws, key=lambda z: z[0]))) for ws in lines.values()]
        hdr = ' '.join(l[2] for l in ls if l[0] < PREP.HDR_BELOW); ftr = ' '.join(l[2] for l in ls if l[1] > PREP.FTR_ABOVE)
        g = S.gray_array(doc[p['page'] - 1]); ink = S.ink_features(g); ids = sorted(set(PREP.RX_ID.findall((hdr + ' ' + ftr).upper())))
        recs.append(dict(bundle=name, page=p['page'], text=p['text'], mean_conf=p['mean_conf'], n_words=p['n_words'], header_text=hdr, footer_text=ftr,
                         markers=PREP.find_markers(p['text'], hdr, ftr), ids=ids, font_size_max=round(max([w[3] for w in p['words']] or [0]) / 4.17, 1),
                         from_layer=p.get('source') == 'text_layer',
                         inked_block_ratio=ink['inked_block_ratio'], dark_pixel_ratio=ink['dark_pixel_ratio'], cfeat=PREP.image_features(g)))
    return recs


def second_tier(recs, live, seq, docs, repeats, M, flagged):
    """{page: the page it looks like}: what the older, looser rule finds and the strict one (duplicates.py) did not. It catches two scans of one
    page, which rarely read alike. Its pages are only marked for review: nothing is removed and no boundary changes (the older rule used to delete
    them). Its three signals: the trained similarity rule; a cover sheet straight after a near-identical cover sheet; a lab page numbered 1 again
    with the same report id. `flagged` = pages already marked; every group keeps at least one unmarked page."""
    out = {}
    pairs = SR.find_duplicates(live, M['duprule']); drop = SR.resolve_duplicates(recs, pairs, count=True)
    for cluster in SR.dup_clusters(pairs):
        free = [p for p in cluster if p not in flagged and p not in out]
        if not free: continue
        keeper = next((p for p in free if p not in drop), free[0])
        out.update({p: keeper for p in free if p != keeper})
    if REFINE:
        for a, b in zip(seq, seq[1:]):
            if a['ptype'] == b['ptype'] == 'cover_sheet' and difflib.SequenceMatcher(None, S.norm_text(a['text']), S.norm_text(b['text']), autojunk=False).ratio() >= 0.5:
                if not {a['page'], b['page']} & (flagged | set(out)): out[b['page']] = a['page']
        for page in repeats:
            first = next((d['pages'][0] for d in docs if page in d['pages']), page)
            if page != first and not {page, first} & (flagged | set(out)): out[page] = first
    return out


def stage1(recs, M):
    """Blank pages, suspected copies, page types and document boundaries. Returns documents (lists of page numbers) and everything found on the way.
    No page is ever dropped (Phase 3 item 3): a suspected copy stays in the document of the page it copies; only the boundaries are decided without it."""
    chrome = S.packet_chrome(recs)                            # T1 (CHANGE6_T1, off unless switched on): repeated header lines do not count as the page's text
    for r in recs: r['text_source'] = 'ocr' if r['text'].strip() else 'none'; r['ocr_mean_conf'] = r['mean_conf']; r.update(S.detect_blank(r, chrome))
    SR.enrich(recs, M['Bm'].steps[0][1], SR.probs_of(M['Bm'], [r['text'] for r in recs]))
    Pc = M['Cm'].predict_proba(np.array([r['cfeat'] for r in recs])); idx = {c: i for i, c in enumerate(M['Cm'].classes_)}
    for r, pc in zip(recs, Pc): r['probs_C'] = {c: float(pc[idx[c]]) if c in idx else 0.0 for c in SR.CLASSES}
    for r in recs:                                            # a page with no readable text: the picture-based model is all there is
        if r['n_words'] < 5 and not r['is_blank']: r['probs'] = dict(r['probs_C']); r['ptype'] = max(r['probs'], key=r['probs'].get); r['type_from_picture'] = True
    live = [r for r in recs if not r['is_blank']]; SR.KEEP_RULE = 'cover'
    pairs = DUP.find(live)                                    # Phase 3 item 3: never delete; a flagged page is kept (duplicates.py)
    copies = SR.resolve_duplicates(recs, pairs, count=True)
    original = {c: next(p for p in cluster if p not in copies) for cluster in SR.dup_clusters(pairs) for c in cluster if c in copies}
    seq = [r for r in live if r['page'] not in copies]; docs = []
    if seq:
        marg = M['crf'].predict_marginals_single(SR.seq_feats(seq)); starts = [True] + [m['B'] >= 0.5 for m in marg[1:]]; conf = [1.0] + [max(m['B'], 1 - m['B']) for m in marg[1:]]
        changes, repeats = [], []
        if REFINE:
            starts, changes, repeats = refine_labs(seq, starts)
            for pg, how in changes:
                if how != 'repeat': conf[[r['page'] for r in seq].index(pg)] = 0.9
        for r, s, c in zip(seq, starts, conf):
            if s: docs.append(dict(pages=[], boundary_confidence=c))
            docs[-1]['pages'].append(r['page'])
    by = {r['page']: r for r in recs}
    for d in docs:
        rs = [by[p] for p in d['pages']]; tot = collections.Counter()
        for r in rs:
            for c, v in r['probs'].items(): tot[c] += v
        d['type'] = max(tot, key=tot.get); d['type_confidence'] = round(tot[d['type']] / len(rs), 3); d['doubts'] = []
        off = [r['page'] for r in rs if r['ptype'] != d['type']]
        if d['type_confidence'] < LOW_TYPE_CONF: d['doubts'].append('the page type is uncertain')
        if off and len(rs) > 1: d['doubts'].append(f'page(s) {off} look like another type')
        a_votes = collections.Counter(SR.classify_A(r['text'])[0] for r in rs); a_votes.pop(None, None)
        if a_votes and a_votes.most_common(1)[0][0] != d['type']: d['doubts'].append(f'the keyword rules say {a_votes.most_common(1)[0][0]}')
        if any(r.get('type_from_picture') for r in rs): d['doubts'].append('some page text was unreadable: type guessed from the picture')
        if d['boundary_confidence'] < 0.75: d['doubts'].append('the start of this document is uncertain')
    for copy, first in sorted(original.items()):              # the copy goes where the content it repeats is
        home = next((d for d in docs if first in d['pages']), None) or next((d for d in reversed(docs) if d['pages'][0] < copy), None)
        if home: home['pages'] = sorted(home['pages'] + [copy])
    second = second_tier(recs, live, seq, docs, repeats if seq else [], M, set(original))
    original.update(second)                                   # flagged only: these pages were in the sequence and stay exactly where they are
    return dict(lab_boundary_changes=changes if seq else [], documents=docs, blank=[r['page'] for r in recs if r['is_blank']], duplicates_dropped=[],
                suspected_copies=original, second_tier=sorted(second), duplicate_pairs=[list(p) for p in pairs])


# ================================================================ Stage 2 on one document
def parse(kind, pages, second, pdf):
    if kind == 'lab_report': return dict(rows=LAB.parse_document(pages, second), details=PAT.parse_details(pages, second))
    if kind == 'discharge_summary': return DIS.parse_document(pages, second)
    if kind == 'radiology_report': return RAD.parse_document(pages, second)
    if kind == 'nursing_note': return NUR.parse_document(pages, second)
    if kind == 'intake_form': return INT.parse_document(pages, second, pdf)
    if kind == 'insurance': return INS.parse_document(pages, second)
    if kind == 'cover_sheet': return COV.parse_document(pages, second, pdf)
    raise ValueError(kind)


def extract(docs, ocr_by_page, second_by_page, pdf):
    """Run the reader of each document's predicted type. second_by_page: {page: record} or None."""
    for d in docs:
        pages = [ocr_by_page[p] for p in d['pages']]; sec = {p: second_by_page[p] for p in d['pages'] if second_by_page and p in second_by_page}; sec = sec if len(sec) == len(d['pages']) else None          # only when every page was read twice
        t0 = time.time()
        try: d['content'] = parse(d['type'], pages, sec, pdf); d['readers'] = 2 if sec else 1
        except Exception as e: d['content'] = None; d['error'] = f'{type(e).__name__}: {e}'[:300]; d['doubts'].append('the reader failed on this document')
        d['seconds'] = round(time.time() - t0, 1)
    return docs


def summary_line(d):
    c = d.get('content')
    if not c: return 'no content (reader failed)'
    def count(x):
        n = r = 0
        for g in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else []):
            if isinstance(g, dict) and 'confidence' in g: n += 1; r += g['confidence'] == 'review'
            elif isinstance(g, (dict, list)): a, b = count(g); n += a; r += b
        return n, r
    n, r = count(c if d['type'] != 'lab_report' else dict(c['details'])); return f'{n} items, {r} to review' + (f'; {len(c["rows"])} result rows' if d['type'] == 'lab_report' else '')


def write_report(path, res):
    L = [f'# Pipeline result: {os.path.basename(res["pdf"])}', '', f'{res["pages"]} pages | {len(res["documents"])} documents | blank pages {res["blank"]} | suspected copies (kept) {sorted(res["suspected_copies"])} | readers: {res["readers"]}', '',
         '| # | pages | type | type confidence | readers | content | doubts |', '|---|---|---|---|---|---|---|']
    for i, d in enumerate(res['documents'], 1):
        pg = f'{d["pages"][0]}' if len(d['pages']) == 1 else f'{d["pages"][0]}-{d["pages"][-1]}' + ('' if d['pages'] == list(range(d['pages'][0], d['pages'][-1] + 1)) else ' (not consecutive)')
        L.append(f'| {i} | {pg} | {d["type"]} | {d["type_confidence"]} | {d.get("readers", "")} | {summary_line(d)} | {"; ".join(d["doubts"])} |')
    L += ['', 'Full content, with trust and the reasons for every item to review: result.json']
    open(path, 'w', encoding='utf-8').write('\n'.join(L))


def run(pdf, model, readers, out):
    t0 = time.time(); os.makedirs(out, exist_ok=True); M = load_model(model)
    ocr = ocr_pdf(pdf, out); recs = records_for(pdf, ocr)
    res = stage1(recs, M); docs = res['documents']; print(f'found {len(docs)} documents in {len(recs)} pages: ' + ', '.join(f'{d["type"]}[{d["pages"][0]}-{d["pages"][-1]}]' for d in docs), flush=True)
    sec = None
    if readers == 2: sec = second_pages(pdf, out, sorted({p for d in docs for p in d['pages']}))
    extract(docs, {p['page']: p for p in ocr}, sec, pdf)
    res.update(pdf=pdf, pages=len(recs), model=model, readers=2 if sec else 1, seconds=round(time.time() - t0))
    with open(os.path.join(out, 'result.json'), 'w', encoding='utf-8') as f: json.dump(res, f, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o))
    write_report(os.path.join(out, 'report.md'), res); print(f'done in {time.time() - t0:.0f}s -> {out}\\report.md and result.json')
    return res


def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
    t = sub.add_parser('train'); t.add_argument('--model', choices=['all', 'round1', 'round2', 'round3'], required=True)
    r = sub.add_parser('run'); r.add_argument('pdf'); r.add_argument('--model', default='all'); r.add_argument('--readers', type=int, choices=[1, 2], default=2); r.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.cmd == 'train':
        M = json.load(open(os.path.join(SR.B, 'manifest.json'), encoding='utf-8'))
        names = [b['name'] for b in M['bundles'] if b['kind'] == 'pure'] if a.model == 'all' else M['rounds'][a.model[-1]]['train_pure']
        train(names, a.model)
    else: run(os.path.abspath(a.pdf), a.model, a.readers, a.out)


if __name__ == '__main__':
    main()
