"""Validate every generated document: page counts match the truth file, and every fact's printed text is on the page the truth file says."""
import os
import glob, json, os, re, sys, collections
import pymupdf
sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'layout_sets')
norm = lambda s: re.sub(r'\s+', ' ', s).strip().lower()
bad = collections.Counter(); total = collections.Counter(); examples = {}; pages_bad = 0; ndocs = 0
for tf in sorted(glob.glob(os.path.join(ROOT, 'L*', '*', '*.truth.json'))):
    t = json.load(open(tf, encoding='utf-8')); pdf = tf[:-len('.truth.json')] + '.pdf'; ndocs += 1
    d = pymupdf.open(pdf)
    if len(d) != t['total_pages']: pages_bad += 1; print('PAGE COUNT MISMATCH', pdf); continue
    texts = [norm(p.get_text()) for p in d]
    for f in t.get('facts', []):
        pr = f.get('printed') if f.get('printed') is not None else f.get('printed_name')
        if not pr: continue
        total[(t['document_type'], f['type'])] += 1
        if norm(str(pr)) not in texts[f['page'] - 1]:
            bad[(t['document_type'], f['type'])] += 1; examples.setdefault((t['document_type'], f['type']), (os.path.basename(pdf), f['page'], str(pr)[:70]))
print('documents', ndocs, '| page-count mismatches', pages_bad, '| facts checked', sum(total.values()), '| facts not found on their page', sum(bad.values()))
for k, v in bad.most_common(20): print(f'  {k[0]:18} {k[1]:20} {v:4}/{total[k]:<5} e.g. {examples[k]}')
