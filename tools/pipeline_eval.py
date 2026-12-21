"""Honest check of the joined pipeline: Stage 1 finds the documents and their types by itself, then Stage 2 reads them. The answer key is used only to score.
    python tools/pipeline_eval.py --set test_mixed --readers 2        (model round3: its training never saw these patients)
    python tools/pipeline_eval.py --set test_pure --readers 1
For every document in the answer key we ask: did Stage 1 find exactly these pages as one document of the right type? If yes the document is read exactly as before
(same pages, same reader). If Stage 1 got the pages partly right (at least half the pages overlap, same type) the reader runs on what it found and is scored on the key's facts.
A document Stage 1 missed or mistyped scores nothing. 'Oracle' = the same readers fed the true pages (the numbers already reported in FAILURES.md)."""
import argparse, collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline as PL
import stage1_round as SR
import stage2_lab as LAB
import stage2_patient as PAT
import stage2_discharge as DIS
import stage2_radiology as RAD
import stage2_nursing as NUR
import stage2_intake as INT
import stage2_insurance as INS
import stage2_cover as COV

SCORERS = dict(discharge_summary=DIS.score, radiology_report=RAD.score, nursing_note=NUR.score, intake_form=INT.score, insurance=INS.score, cover_sheet=COV.score)


def score_doc(kind, content, facts, pages):
    """-> {metric: (n, ok, silent)}"""
    out = {}
    if kind == 'lab_report':
        C = collections.Counter(); w = []
        for p in pages: LAB.score_page([f for f in facts if f['type'] == 'lab_result' and f['bundle_page'] == p], [g for g in content['rows'] if g['page'] == p], C, w)
        out['result rows (value on right test)'] = (C['truth'], C['value'], C['silent_value'])
        n = ok = si = 0
        for f in PAT.FIELDS:
            t = [x for x in facts if x['type'] == f]
            if not t: continue
            g = content['details'][f]; good = g['value'] is not None and PAT.squash(f, g['value']) == PAT.squash(f, PAT.truth_value(t[0])); n += 1; ok += good; si += (not good) and g['value'] is not None and g['confidence'] != 'review'
        out['patient details'] = (n, ok, si)
        return out
    C = collections.defaultdict(collections.Counter); SCORERS[kind](content, facts, C, [], None)
    n = ok = si = 0
    for k, c in C.items():
        if k.startswith('produced') or 'anywhere' in k or 'n' not in c: continue
        n += c['n']; ok += c['ok']; si += c.get('silent', 0)
    out['details'] = (n, ok, si)
    return out


def truth_documents(T, facts):
    docs = collections.defaultdict(lambda: dict(pages=[], type=None))
    for bp, p in T.items():
        if p['role'] == 'content': d = docs[p['doc_id']]; d['pages'].append(bp); d['type'] = p['doc_type']
    for d, v in docs.items(): v['pages'].sort(); v['facts'] = [f for f in facts if f.get('doc_id') == d]
    return docs


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['test_pure', 'test_mixed'], required=True); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--round', default='3'); ap.add_argument('--stage1-only', action='store_true'); a = ap.parse_args(); a.model = 'round' + a.round
    M = PL.load_model(a.model); man = json.load(open(os.path.join(SR.B, 'manifest.json'), encoding='utf-8')); names = man['rounds'][a.round][a.set]; kind = 'mixed' if a.set == 'test_mixed' else 'pure'
    assert not set(names) & set(M['trained_on']), 'a test bundle was in training'
    tally = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0, 0, 0, 0])); docs_stat = collections.defaultdict(collections.Counter); stage1 = collections.Counter(); stray = []
    for name in names:
        recs, T, t = SR.load(name, kind); truth = truth_documents(T, t['facts']); ocr = {p['page']: p for p in json.load(open(os.path.join(PL.SR.ROOT, 'stage1_out', 'ocr_cache', name + '.ocr.json'), encoding='utf-8'))['pages']}
        pdf = os.path.join(SR.B, kind, name + '.fax.pdf'); sec = None
        if a.readers == 2:
            f = os.path.join(PL.SR.ROOT, 'stage1_out', 'rapid_cache' if kind == 'mixed' else 'rapid_pages', name + '.rapid.json'); sec = {p['page']: p for p in json.load(open(f, encoding='utf-8'))['pages']}
        res = PL.stage1(recs, M); pred = res['documents']
        content_pages = {p for d in truth.values() for p in d['pages']}; gone = content_pages & (set(res['blank']) | set(res['duplicates_dropped']))
        stage1['content pages'] += len(content_pages); stage1['content pages removed as blank/duplicate'] += len(gone)
        # connected: read what Stage 1 found
        if not a.stage1_only: PL.extract(pred, ocr, sec, pdf)
        used = set(); oracle_cache = {}
        for d, tdoc in truth.items():
            best = max(pred, key=lambda q: len(set(q['pages']) & set(tdoc['pages'])) / len(set(q['pages']) | set(tdoc['pages'])), default=None)
            jac = len(set(best['pages']) & set(tdoc['pages'])) / len(set(best['pages']) | set(tdoc['pages'])) if best else 0
            exact = best is not None and best['pages'] == tdoc['pages'] and best['type'] == tdoc['type']
            c = docs_stat[tdoc['type']]; c['documents in answer key'] += 1; c['found exactly (pages and type)'] += exact; c['found with the right type but not exactly (>= half the pages)'] += (not exact) and jac >= 0.5 and best['type'] == tdoc['type']
            c['wrong type'] += jac >= 0.5 and best['type'] != tdoc['type']; c['not found'] += jac < 0.5
            # oracle: the true pages
            if a.stage1_only:
                if exact: pass
                if jac >= 0.5 and best['type'] == tdoc['type']: used.add(id(best))
                continue
            osec = {p: sec[p] for p in tdoc['pages'] if sec and p in sec}; osec = osec if len(osec) == len(tdoc['pages']) else None
            ores = PL.parse(tdoc['type'], [ocr[p] for p in tdoc['pages']], osec, pdf); osc = score_doc(tdoc['type'], ores, tdoc['facts'], tdoc['pages'])
            ok_conn = jac >= 0.5 and best['type'] == tdoc['type'] and best.get('content')
            csc = osc if exact else score_doc(tdoc['type'], best['content'], tdoc['facts'], best['pages']) if ok_conn else {k: (v[0], 0, 0) for k, v in osc.items()}
            if ok_conn: used.add(id(best))
            for k in osc:
                T_ = tally[tdoc['type']][k]; T_[0] += osc[k][0]; T_[1] += osc[k][1]; T_[2] += osc[k][2]; T_[3] += csc[k][1]; T_[4] += csc[k][2]
        stray += [(name, q['type'], q['pages']) for q in pred if id(q) not in used]
        print(f'  {name} done', flush=True)
    L = [f'Joined pipeline, model {a.model}, {a.set} ({len(names)} bundles), {a.readers} reader(s)', '',
         f'content pages removed as blank/duplicate by mistake: {stage1["content pages removed as blank/duplicate"]} of {stage1["content pages"]}', f'documents Stage 1 found that match no document in the key ("stray"): {len(stray)}', '',
         f'{"document type":20s}{"in key":>8s}{"exact":>7s}{"right type, pages off":>22s}{"wrong type":>12s}{"missed":>8s}']
    for ty, c in sorted(docs_stat.items()): L.append(f'{ty:20s}{c["documents in answer key"]:8d}{c["found exactly (pages and type)"]:7d}{c["found with the right type but not exactly (>= half the pages)"]:22d}{c["wrong type"]:12d}{c["not found"]:8d}')
    if a.stage1_only:
        print(chr(10).join(L)); return
    L += ['', f'{"details checked":50s}{"in key":>8s}{"oracle":>9s}{"joined":>9s}{"wrong, no warning: oracle":>27s}{"joined":>8s}']
    tn = to = tj = so = sj = 0
    for ty in sorted(tally):
        for k, (n, o, so_, j, sj_, _) in tally[ty].items():
            L.append(f'{ty + ": " + k:50s}{n:8d}{100 * o / n:8.1f}%{100 * j / n:8.1f}%{so_:27d}{sj_:8d}'); tn += n; to += o; tj += j; so += so_; sj += sj_
    L.append(f'{"ALL":50s}{tn:8d}{100 * to / tn:8.1f}%{100 * tj / tn:8.1f}%{so:27d}{sj:8d}')
    L += ['', 'stray documents:'] + [f'  {s}' for s in stray[:25]]
    os.makedirs(os.path.join(PL.ROOT, 'audit_out'), exist_ok=True); text = '\n'.join(L); print(text)
    open(os.path.join(PL.ROOT, 'audit_out', f'pipeline_eval_{a.model}_{a.set}_{a.readers}r.txt'), 'w', encoding='utf-8').write(text)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
