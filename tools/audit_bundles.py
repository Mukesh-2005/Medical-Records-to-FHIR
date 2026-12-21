"""Read-only audit of bundles/ against the coverage contract (gate G6) and truth-vs-PDF consistency (G5-style).
Usage: python tools/audit_bundles.py     Writes audit_out/bundle_audit.json. Changes nothing in bundles/."""
import json, os, sys, re, collections
import pymupdf
sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles')
C = json.load(open(os.path.join(ROOT, 'tools', 'coverage_contract.json'), encoding='utf-8'))['bundle_rules']
M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8'))
JUNK = ('blank', 'duplicate')
SRC_CACHE = {}; headerless_total = collections.Counter()
norm = lambda s: re.sub(r'\s+', '', str(s)).lower()


def main():
    res = []; keyset = collections.Counter(); pagekeys = collections.Counter(); factkeys = collections.Counter(); dockeys = collections.Counter()
    for b in M['bundles']:
        name, kind = b['name'], b['kind']; d = os.path.join(B, kind)
        t = json.load(open(os.path.join(d, name + '.truth.json'), encoding='utf-8'))
        for k in t: keyset[k] += 1
        pages = t['pages']; docs = t['documents']; facts = t['facts']; probs = []
        for p in pages: pagekeys.update(p.keys())
        for f in facts: factkeys.update(f.keys())
        for x in docs: dockeys.update(x.keys())
        n = len(pages); content = [p for p in pages if p['role'] not in JUNK]
        # --- PDF page counts
        pc = {}
        for lab, fn in (('clean', t['clean_pdf']), ('fax', t['fax_pdf'])):
            doc = pymupdf.open(os.path.join(d, fn)); pc[lab] = doc.page_count
            if lab == 'clean': txt = [norm(pg.get_text()) for pg in doc]
            doc.close()
        if not (pc['clean'] == pc['fax'] == n == t['total_pages'] == b['pages']): probs.append(f'page count mismatch clean={pc["clean"]} fax={pc["fax"]} truth={n} total={t["total_pages"]} manifest={b["pages"]}')
        # --- bookkeeping: documents cover every content page exactly once, boundaries are first pages
        seen = collections.Counter(); first = set()
        for x in docs:
            pl = x['pages'] if isinstance(x['pages'], list) else json.loads(x['pages'])
            for q in pl: seen[q] += 1
            if pl: first.add(min(pl))
        cp = {p['bundle_page'] for p in content}
        if set(seen) != cp or any(v != 1 for v in seen.values()): probs.append('documents do not cover content pages exactly once')
        if {p['bundle_page'] for p in pages if p['is_boundary']} != first: probs.append('is_boundary flags != first page of each document')
        jc = collections.Counter(p['role'] for p in pages)
        if abs((jc['blank'] + jc['duplicate']) / n - t['junk_share']) > 0.002: probs.append('junk_share does not match page roles')
        # --- contract bundle rules
        types = collections.Counter(x['doc_type'] for x in docs); real_types = {k for k in types if k != 'cover_sheet'}
        planted = collections.Counter(f.get('planted') for f in facts if f.get('planted'))
        rules = {}
        lo, hi = (C['stress_bundles']['pages'] if kind == 'stress' else (C['min_pages'], 10 ** 6))
        rules['pages'] = lo <= n <= hi
        rules['types>=4'] = len(t['distinct_doc_types']) >= C['min_distinct_types']
        rules['labs>=3'] = types['lab_report'] >= C['min_lab_reports']
        rules['radiology>=2'] = types['radiology_report'] >= C['min_radiology_reports']
        rules['junk 15-25%'] = C['junk_share_pages'][0] <= t['junk_share'] <= C['junk_share_pages'][1]
        rules['conflict>=1'] = any(k.endswith('conflict') for k in planted)
        rules['name_variant>=1'] = planted.get('name_variant', 0) >= 1
        rules['layouts>=2'] = len(t['layouts_used']) >= 2 if kind != 'pure' else len(t['layouts_used']) == 1
        # headerless continuation pages: any page of a multi-page document without the doc header (look at page keys)
        # the bundle truth has no flag, so look the page up in its SOURCE document's truth (page_info.title_words_on_page == False on a continuation page)
        cont = 0; unresolved = 0
        for p in content:
            if not p.get('source_pdf'): continue
            key = (p['layout'], t['patient_key'], p['source_pdf'])
            if key not in SRC_CACHE:
                fp = os.path.join(ROOT, 'layout_sets', p['layout'], t['patient_key'], p['source_pdf'][:-4] + '.truth.json')
                SRC_CACHE[key] = json.load(open(fp, encoding='utf-8')).get('page_info') if os.path.exists(fp) else None
            pi = SRC_CACHE[key]
            if pi is None: unresolved += 1; continue
            q = next((x for x in pi if x['page'] == p['source_page']), None)
            if q and q['role'] == 'continuation' and not q['title_words_on_page']: cont += 1
        rules['headerless_cont>=1'] = cont >= 1
        if unresolved: probs.append(f'{unresolved} pages: source truth not found for headerless check')
        headerless_total[kind] += cont
        # --- truth vs clean PDF text layer: is each printed fact on its bundle page?
        miss = 0; tot = 0
        for f in facts:
            bp = f.get('bundle_page'); pr = f.get('printed')
            if bp is None or pr is None or not str(pr).strip(): continue
            tot += 1
            if norm(pr) not in txt[bp - 1]: miss += 1
        res.append(dict(name=name, kind=kind, pages=n, junk=t['junk_share'], types=len(t['distinct_doc_types']), layouts=t['layouts_used'], docs=len(docs), facts_checked=tot, facts_not_on_page=miss,
                        planted=dict(planted), rules=rules, problems=probs, patient=t['patient_key']))
    # --- splits
    sp = []
    allt = []
    for r, v in M['rounds'].items():
        tt, tr = set(v['test_patients']), set(v['train_patients'])
        if tt & tr: sp.append(f'round {r}: patient in both train and test: {sorted(tt & tr)}')
        allt += list(tt)
        names = {b['name'] for b in M['bundles']}
        for k in ('test_pure', 'train_pure', 'test_mixed'):
            miss = [x for x in v[k] if x not in names]
            if miss: sp.append(f'round {r} {k}: bundles not in manifest: {miss[:3]}')
        trl = {x.rsplit('_', 1)[1] for x in v['train_pure']}
        if v['test_layout'] in trl: sp.append(f'round {r}: test layout {v["test_layout"]} also used in train_pure')
        tm = [x for x in v['test_mixed']]
        sp.append(f'round {r}: test layout {v["test_layout"]}, test patients {len(tt)}, train patients {len(tr)}, test_pure {len(v["test_pure"])}, train_pure {len(v["train_pure"])}, test_mixed {len(tm)} | note: {v.get("note")}')
    if len(allt) != len(set(allt)): sp.append('a patient is a test patient in more than one round')
    out = dict(bundles=res, splits=sp, page_keys=dict(pagekeys), fact_keys=dict(factkeys), doc_keys=dict(dockeys))
    os.makedirs(os.path.join(ROOT, 'audit_out'), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, 'audit_out', 'bundle_audit.json'), 'w', encoding='utf-8'), indent=1)
    # --- print
    print('page keys:', dict(pagekeys)); print('fact keys:', dict(factkeys)); print('doc keys:', dict(dockeys)); print()
    for kind in ('pure', 'mixed', 'stress'):
        rs = [r for r in res if r['kind'] == kind]
        if not rs: continue
        pg = [r['pages'] for r in rs]; jk = [r['junk'] for r in rs]
        print(f'=== {kind}: {len(rs)} bundles | pages min/avg/max {min(pg)}/{sum(pg)/len(pg):.1f}/{max(pg)} | junk min/avg/max {min(jk):.3f}/{sum(jk)/len(jk):.3f}/{max(jk):.3f}')
        rc = collections.Counter();
        for r in rs:
            for k, v in r['rules'].items(): rc[(k, v)] += 1
        for k in rs[0]['rules']: print(f'   {k:20} pass {rc[(k, True)]:4}  fail {rc[(k, False)]:4}  n/a {rc[(k, None)]:4}')
        ft = sum(r['facts_checked'] for r in rs); fm = sum(r['facts_not_on_page'] for r in rs)
        print(f'   truth facts checked against clean-PDF text: {ft}, not found on their page: {fm} ({100*fm/max(ft,1):.2f}%)')
        pl = collections.Counter(); [pl.update(r['planted']) for r in rs]; print('   planted facts:', dict(pl))
        bad = [r for r in rs if r['problems']]
        print(f'   bundles with bookkeeping problems: {len(bad)}'); [print('     ', r['name'], r['problems']) for r in bad[:5]]
        fails = [(r['name'], [k for k, v in r['rules'].items() if v is False]) for r in rs if any(v is False for v in r['rules'].values())]
        print(f'   bundles failing at least one rule: {len(fails)}'); [print('     ', f) for f in fails[:6]]
    print('\n=== splits ==='); [print('  ', s) for s in sp]
    print('\nheaderless continuation pages (total per kind):', dict(headerless_total))
    print('\nlayouts per kind:', {k: collections.Counter(tuple(r['layouts']) for r in res if r['kind'] == k).most_common(4) for k in ('pure', 'mixed', 'stress')})


if __name__ == '__main__': main()
