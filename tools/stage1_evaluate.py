"""Stage 1 evaluation table. Reads the JSON reports written by the other stage-1 scripts - nothing is typed by hand.
New methods appear automatically if their script writes classification_report_*.json / boundary_report_*.json / segmentation_*.json.

Run (NOT with -I):  python stage1_evaluate.py
Writes stage1_out/EVALUATION_STAGE1.md and stage1_out/evaluation_stage1.json
"""
import os
import json, os, glob, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'stage1_out')
J = lambda *p: json.load(open(os.path.join(*p), encoding='utf-8'))
step, ocr, cls, bnd, seg = (J(OUT, f) for f in ('step_report.json', 'ocr_report.json', 'classification_report.json', 'boundary_report.json', 'segmentation.json'))
truth = J(ROOT, 'rendered', 'bundles', 'bundle_001.truth.json')
T = {r['bundle_page']: r for r in truth['pages']}
CLASSES = ['lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet']
SRC_LABEL = {'clean': 'clean (text or image)', 'fax_ocr': 'fax, OCR text', 'fax_img': 'fax, page image'}

# ---- merge extra method reports ----
extra_stress = {}
for f in sorted(glob.glob(os.path.join(OUT, 'classification_report_*.json'))):
    e = J(f); cls['results'].update(e['results']); extra_stress[os.path.basename(f)] = e.get('stress_tests', {})
seq_rep = J(OUT, 'boundary_report_seq.json') if os.path.exists(os.path.join(OUT, 'boundary_report_seq.json')) else None
if os.path.exists(os.path.join(OUT, 'segmentation_seq.json')):
    for src, v in J(OUT, 'segmentation_seq.json').items(): seg[src].update(v)
if seq_rep:
    for src in ('clean', 'fax'): bnd[src]['Option 3 sequence (CRF)'] = seq_rep[src]['as is']['Option 3 sequence (CRF)']


def pct(x): return f'{100 * x:.0f}%' if isinstance(x, (int, float)) else str(x)


def md_table(head, rows):
    return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '|'.join('---' for _ in head) + '|'] + ['| ' + ' | '.join(str(c) for c in r) + ' |' for r in rows])


# ---------------------------------------------------------------- 1. page-level steps
b_clean, b_fax, b_ocr = step['blank_clean'], step['blank_fax'], ocr['blank_fax_with_ocr']
d_clean = step['duplicates_clean']['C text-fuzzy>=0.90 + same numbers']
d_img = step['duplicates_fax']['E pHash<=10 + NCC>=0.97']
d_ocr = ocr['duplicates_fax_ocr']['C2 fuzzy>=0.90 + numbers match (1 char tolerance) >=0.90']
d_naive = step['duplicates_clean']['B text-fuzzy>=0.90 (no check)']
rows1 = [
    ['Blank pages', 'clean (text layer + image)', f"{pct(b_clean['precision'])} / {pct(b_clean['recall'])}", f"{b_clean['tp']}/{b_clean['tp'] + b_clean['fn']} found, {b_clean['fp']} false alarms"],
    ['Blank pages', 'fax, image only', f"{pct(b_fax['precision'])} / {pct(b_fax['recall'])}", f"{b_fax['tp']}/{b_fax['tp'] + b_fax['fn']} found, {b_fax['fp']} false alarms"],
    ['Blank pages', 'fax + OCR text', f"{pct(b_ocr['precision'])} / {pct(b_ocr['recall'])}", f"{b_ocr['tp']}/{b_ocr['tp'] + b_ocr['fn']} found, {b_ocr['fp']} false alarms"],
    ['Duplicate pairs', 'clean, text rule (fuzzy + same numbers)', f"{pct(d_clean['precision'])} / {pct(d_clean['recall'])}", f"{d_clean['tp']}/{d_clean['tp'] + d_clean['fn']} pairs"],
    ['Duplicate pairs', 'clean, naive fuzzy only (no number check)', f"{pct(d_naive['precision'])} / {pct(d_naive['recall'])}", f"{d_naive['fp']} different cover sheets wrongly merged"],
    ['Duplicate pairs', 'fax, image only (hash + pixel check)', f"{pct(d_img['precision'])} / {pct(d_img['recall'])}", f"{d_img['tp']}/{d_img['tp'] + d_img['fn']} pairs"],
    ['Duplicate pairs', 'fax + OCR text rule', f"{pct(d_ocr['precision'])} / {pct(d_ocr['recall'])}", f"{d_ocr['tp']}/{d_ocr['tp'] + d_ocr['fn']} pairs (misses the handwritten intake form)"],
]
q = ocr['ocr_quality_mean']; pm = ocr['page_marker_recovery']
rows_ocr = [['Text similarity to true text', pct(q['similarity'])], ['Word recall', pct(q['word_recall'])], ['Number recall (dates, IDs)', pct(q['number_recall'])],
            ['"Page X of Y" markers recovered', f"{pm['recovered_exactly']}/{pm['true_markers']}"], ['Wrong markers invented', pm['wrong_extra']], ['OCR time (22 pages)', f"{ocr['ocr_seconds']} s"]]

# ---------------------------------------------------------------- 2. page classification
maj = collections.Counter(T[p]['doc_type'] for p in T if T[p]['role'] != 'blank').most_common(1)[0]
nb = sum(1 for p in T if T[p]['role'] != 'blank')
rows2 = [['baseline: always predict the most common type (' + maj[0] + ')', '-', pct(maj[1] / nb), '-', '-', '-']]
for k, v in cls['results'].items():
    m, s = k.split(' | ')
    rows2.append([m, SRC_LABEL.get(s, s), pct(v['accuracy']), f"{len(v['errors'])} / {len(v['per_page'])}", f"{v.get('confidence_mean', '')} (min {v.get('confidence_min', '')})", v['errors_caught_by_review_rule']])
stress_rows = []
for t in ('50% of words deleted', 'heavy character noise (15%)'):
    for m in ('A_rules', 'B_tfidf_logreg', 'B_tfidf_logreg_noise_aug'):
        s = cls['stress_tests'].get(f'{t} | {m}')
        if s: stress_rows.append([m + ' (text)', t, pct(s['accuracy_mean']), pct(s['accuracy_min'])])
for fname, st in extra_stress.items():
    for t, s in st.items(): stress_rows.append(['C_image_layout (image)', t, pct(s['accuracy_mean']), pct(s['accuracy_min'])])
perclass = []
cols = [('A_rules | fax_ocr', 'A rules (fax OCR)'), ('B_tfidf_logreg | fax_ocr', 'B TF-IDF (fax OCR)'), ('C_image_layout | fax_img', 'C image/layout (fax image)')]
cols = [c for c in cols if c[0] in cls['results']]
for c in CLASSES:
    row = [c]
    for k, _ in cols:
        v = cls['results'][k][c]; row.append(f"{pct(v['precision'])} / {pct(v['recall'])} / {v['f1']:.2f}")
    row.append(cls['results'][cols[0][0]][c]['support']); perclass.append(row)

# ---------------------------------------------------------------- 3. boundaries
ORDER = ['Option 1 rules', 'Option 2 trained', 'Option 3 sequence (CRF)', 'baseline: every page a new doc', 'baseline: whole PDF one doc']
rows3 = []
for src, label in (('clean', 'clean'), ('fax', 'fax (OCR)')):
    for name in ORDER:
        if name not in bnd[src]: continue
        v = bnd[src][name]
        rows3.append([label, name, pct(v['precision']), pct(v['recall']), f"{v['f1']:.2f}", v['continuation_pairs_found'], f"{v['documents_exactly_right']}/{v['documents_truth']} (found {v['documents_found']})"])
rows3b = []
if seq_rep:
    for scen in ('as is', 'page markers erased', 'document IDs erased', 'markers and IDs erased'):
        for name in ('Option 1 rules', 'Option 2 trained', 'Option 3 sequence (CRF)'):
            v = seq_rep['clean'][scen][name]
            rows3b.append([scen, name, pct(v['precision']), pct(v['recall']), f"{v['f1']:.2f}", f"{v['documents_exactly_right']}/{v['documents_truth']}"])

# ---------------------------------------------------------------- 4. ceiling analysis
facts = truth['facts']; total = len(facts)
tdocs = {d['doc_id']: (d['doc_type'], tuple(d['pages'])) for d in truth['documents']}
page_fact_count = collections.Counter(f['bundle_page'] for f in facts)
OPT_KEYS = [('Option 1 rules', 'documents_option1'), ('Option 2 trained', 'documents_option2'), ('Option 3 sequence (CRF)', 'documents_option3')]


def ceiling(src, docs):
    pred_type = {r['page']: r['pred'] for r in cls['results'][f"B_tfidf_logreg | {'clean' if src == 'clean' else 'fax_ocr'}"]['per_page']}
    exact_ok, loose_ok = {}, {}
    for d in docs:
        maj_t = collections.Counter(pred_type.get(p, 'unknown') for p in d).most_common(1)[0][0]
        exact = next((tid for tid, (tt, tp) in tdocs.items() if tuple(d) == tp and tt == maj_t), None)
        for p in d: loose_ok[p] = (T[p]['doc_type'] == maj_t); exact_ok[p] = exact is not None
    s = sum(c for p, c in page_fact_count.items() if exact_ok.get(p)); l = sum(c for p, c in page_fact_count.items() if loose_ok.get(p))
    return s / total, l / total


rows4 = []
for src, label in (('clean', 'clean'), ('fax', 'fax (OCR)')):
    for opt, key in OPT_KEYS:
        if key in seg[src]:
            s, l = ceiling(src, seg[src][key]); rows4.append([label, opt, pct(s), pct(l)])
nt = collections.Counter(T[p]['doc_type'] for p in T if T[p]['role'] != 'blank').most_common(1)[0][0]
rows4.append(['either', 'baseline: whole PDF = one document', '0%', pct(sum(c for p, c in page_fact_count.items() if T[p]['doc_type'] == nt) / total)])

ev = dict(blank_and_duplicates=rows1, ocr=rows_ocr, classification=rows2, classification_stress=stress_rows, per_class=perclass, boundaries=rows3, boundary_clue_removal=rows3b, ceiling=rows4, total_facts=total)
json.dump(ev, open(os.path.join(OUT, 'evaluation_stage1.json'), 'w', encoding='utf-8'), indent=1)

md = ['# Stage 1 evaluation (bundle_001: 22 pages, 11 documents, 6 types, 1 patient)', '',
      'All numbers are read from the report files by `tools/stage1_evaluate.py`. **Small test: one error on 18 pages = 5.6 points.**',
      'Every document type has ONE layout, so scores show "works on our templates", not "works on any hospital". See `FAILURES.md`.', '',
      '## 1. Blank and duplicate pages (precision / recall)', md_table(['Step', 'Version / method', 'Precision / recall', 'Detail'], rows1), '',
      '## 2. OCR quality on the fax version (Tesseract, scored against the true text)', md_table(['Measure', 'Value'], rows_ocr), '',
      '## 3. Page classification (18 non-blank pages): Option A rules, B TF-IDF, C image/layout',
      md_table(['Method', 'Input', 'Accuracy', 'Errors / pages', 'Confidence mean (min)', 'Errors caught by review rule'], rows2), '',
      'Stress tests (5 random runs each; accuracy mean / worst):', md_table(['Method', 'What was made harder', 'Mean', 'Worst'], stress_rows), '',
      'Per class on the fax version (precision / recall / F1):', md_table(['Class'] + [c[1] for c in cols] + ['Pages'], perclass), '',
      '## 4. Boundary detection (pairs of neighbouring live pages; flagged blank/duplicate pages already removed)',
      md_table(['Version', 'Method', 'Precision', 'Recall', 'F1', 'Continuation pairs found', 'Documents exactly right'], rows3), '']
if rows3b:
    md += ['Clue-removal test on the CLEAN bundle (the plain test is a tie, so we take clues away). On the fax version all four rows were identical to "as is": its markers and IDs are already mostly lost.',
           md_table(['Clues erased', 'Method', 'Precision', 'Recall', 'F1', 'Documents exactly right'], rows3b), '']
md += ['## 5. Ceiling analysis: what share of the ground-truth facts can later stages still reach?',
       f'The bundle holds {total} ground-truth facts. A fact is reachable only if its page ended up in a correctly recovered document.',
       md_table(['Version', 'Method', 'Strict (document exactly right and typed right)', 'Loose (page sits in a document with the right type)'], rows4), '',
       'Stage 3 cannot recover more than these shares. Strict is the number the brief asks us to understand.', '',
       '## Not yet tried', '- Page classification Option D (LLM check) and a true layout-language model (LayoutLM/Donut: needs PyTorch + weights). Option C here is a classical image classifier.',
       '- Boundary detection Option 4 (LLM check).']
open(os.path.join(OUT, 'EVALUATION_STAGE1.md'), 'w', encoding='utf-8').write('\n'.join(md))
print('\n'.join(md))
