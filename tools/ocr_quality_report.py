"""Read-only report on the OCR cache: completeness, word/number recall per kind, per layout, per round test set, worst pages, and WHICH numbers are lost.
Usage: python tools/ocr_quality_report.py     Writes audit_out/ocr_quality.json (nothing else)."""
import os
import json, os, re, sys, collections, statistics, glob
import pymupdf
sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); C = os.path.join(ROOT, 'stage1_out', 'ocr_cache'); B = os.path.join(ROOT, 'bundles')
M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8'))
norm = lambda t: re.sub(r'[^a-z0-9 ]', '', re.sub(r'\s+', ' ', t.lower())).strip()


def kind_of(tok):
    if re.fullmatch(r'\d{1,2}\d{2}\d{4}|\d{8}', tok): return 'date_digits'
    if re.fullmatch(r'\d+\.\d+', tok): return 'decimal'
    if re.fullmatch(r'\d{1,3}', tok): return 'short_int(1-3 digits)'
    if re.fullmatch(r'\d+', tok): return 'long_int(4+ digits)'
    return 'mixed_alnum_with_digit'


def main():
    files = {os.path.basename(f)[:-9]: f for f in glob.glob(os.path.join(C, '*.ocr.json'))}
    names = [b['name'] for b in M['bundles']]; missing = [n for n in names if n not in files]
    print(f'bundles expected {len(names)}, OCR files {len(files)}, missing {len(missing)}', missing[:5])
    print('leftover partial files:', glob.glob(os.path.join(C, '*.partial.json')))
    kind = {b['name']: b['kind'] for b in M['bundles']}
    per = {}; lost = collections.Counter(); seen = collections.Counter(); worst = []; total_pages = 0; errs = 0; secs = 0; lowconf_pages = 0
    for n, f in files.items():
        o = json.load(open(f, encoding='utf-8')); per[n] = (o['mean_word_recall'], o['mean_number_recall'], o['n_pages'], o['pages_with_error'])
        total_pages += o['n_pages']; errs += o['pages_with_error']
        for p in o['pages']:
            secs += p['seconds']
            if p['mean_conf'] and p['mean_conf'] < 60 and p['n_words'] > 20: lowconf_pages += 1
        # which numbers are lost: compare against clean text, content pages only
        cdoc = pymupdf.open(os.path.join(B, kind[n], n + '.clean.pdf'))
        for p in o['pages']:
            truth = norm(cdoc[p['page'] - 1].get_text()).split(); ocr = collections.Counter(norm(p['text']).split())
            if len(truth) < 5: continue
            if p['recall_vs_clean'] is not None: worst.append((p['recall_vs_clean'], n, p['page']))
            for tok in truth:
                if any(c.isdigit() for c in tok):
                    k = kind_of(tok); seen[k] += 1
                    if ocr[tok] > 0: ocr[tok] -= 1
                    else: lost[k] += 1
    print(f'pages {total_pages}, pages with OCR error {errs}, low-confidence pages (<60 mean conf) {lowconf_pages}, total OCR seconds {secs / 3600:.2f} h')
    print('\n=== recall by bundle kind (word / number) ===')
    for k in ('pure', 'mixed', 'stress'):
        v = [per[n] for n in per if kind[n] == k]
        if v: print(f'  {k:7} n={len(v):3} word {statistics.mean(x[0] for x in v):.3f}  number {statistics.mean(x[1] for x in v):.3f}  (min word {min(x[0] for x in v):.3f}, min number {min(x[1] for x in v):.3f})')
    print('\n=== pure bundles by layout ===')
    for L in ('L1', 'L2', 'L3'):
        v = [per[n] for n in per if kind[n] == 'pure' and n.endswith('_' + L)]
        print(f'  {L}: n={len(v)} word {statistics.mean(x[0] for x in v):.3f}  number {statistics.mean(x[1] for x in v):.3f}')
    print('\n=== per round: unseen-layout TEST bundles (pure) and mixed test ===')
    for r, v in M['rounds'].items():
        tp = [per[n] for n in v['test_pure'] if n in per]; tm = [per[n] for n in v['test_mixed'] if n in per]
        print(f'  round {r} ({v["test_layout"]}): pure word {statistics.mean(x[0] for x in tp):.3f} number {statistics.mean(x[1] for x in tp):.3f} | mixed word {statistics.mean(x[0] for x in tm):.3f} number {statistics.mean(x[1] for x in tm):.3f}')
    print('\n=== stress bundles ===')
    for n in per:
        if kind[n] == 'stress': print(f'  {n}: {per[n][2]} pages, word {per[n][0]}, number {per[n][1]}, errors {per[n][3]}')
    print('\n=== which numbers are lost (token in true text but not in OCR text) ===')
    for k in seen: print(f'  {k:26} total {seen[k]:7}  lost {lost[k]:6}  = {100 * lost[k] / seen[k]:.1f}%')
    worst.sort(); print('\n=== 10 worst pages (word recall) ===')
    for w in worst[:10]: print('  ', w)
    json.dump(dict(per_bundle=per, lost=dict(lost), seen=dict(seen), worst=worst[:50]), open(os.path.join(ROOT, 'audit_out', 'ocr_quality.json'), 'w', encoding='utf-8'), indent=1)


if __name__ == '__main__': main()
