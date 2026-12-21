"""Compare Tesseract and RapidOCR on the SAME fax pages of the 44 mixed bundles. The clean PDF text and the answer key are used ONLY for scoring.
Run:    python tools/ocr_compare.py
Reads:  stage1_out/ocr_cache, stage1_out/rapid_cache, bundles/mixed/<name>.clean.pdf and .truth.json
Writes: audit_out/ocr_compare.json and audit_out/ocr_compare_output.txt
Only real content pages are scored (blank pages and copies are left out). Both engines get the same text clean-up before scoring."""
import json, os, re, sys, collections, unicodedata
import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles', 'mixed')


def clean(t):
    t = unicodedata.normalize('NFKC', t)                          # full-width brackets/colons that RapidOCR (a Chinese+English model) emits
    return re.sub(r'(?<=\d)\s*\.\s*(?=\d)', '.', t)               # '17 . 5' -> '17.5'


def words(t): return re.sub(r'[^a-z0-9 ]', '', re.sub(r'\s+', ' ', t.lower())).split()


def grams(t, n=5):
    c = ''.join(words(t)); return collections.Counter(c[i:i + n] for i in range(len(c) - n + 1))


def decimals(t): return collections.Counter(re.findall(r'(?<![\d.])\d+\.\d+(?![\d])', t))


def ids(t):
    """identifiers such as accession and record numbers: 6+ characters mixing letters and digits"""
    return collections.Counter(w for w in re.findall(r'[A-Z0-9][A-Z0-9\-]{5,}', t.upper()) if re.search(r'[A-Z]', w) and len(re.findall(r'\d', w)) >= 3)


def count_value(v, text):
    return len(re.findall(r'(?<![\d.])' + re.escape(v) + r'(?![\d]|\.\d)', text))


def overlap(a, b): return sum(min(v, b[k]) for k, v in a.items())


def main():
    names = sorted(f[:-11] for f in os.listdir(os.path.join(ROOT, 'stage1_out', 'rapid_cache')) if f.endswith('.rapid.json'))
    S = collections.defaultdict(lambda: collections.Counter())      # (group, engine) -> counts
    V = collections.defaultdict(collections.Counter)                # lab values: who found them
    P = collections.Counter()                                       # precision of decimals, and of decimals both engines agree on
    n_pages = 0
    for name in names:
        R = {p['page']: p for p in json.load(open(os.path.join(ROOT, 'stage1_out', 'rapid_cache', name + '.rapid.json'), encoding='utf-8'))['pages']}
        T = {p['page']: p for p in json.load(open(os.path.join(ROOT, 'stage1_out', 'ocr_cache', name + '.ocr.json'), encoding='utf-8'))['pages']}
        truth = json.load(open(os.path.join(B, name + '.truth.json'), encoding='utf-8')); cl = pymupdf.open(os.path.join(B, name + '.clean.pdf'))
        labs = collections.defaultdict(collections.Counter)
        for f in truth['facts']:
            if f['type'] == 'lab_result' and f.get('value_printed') is not None: labs[f['bundle_page']][str(f['value_printed'])] += 1
        for pg in truth['pages']:
            if pg['role'] != 'content': continue
            i = pg['bundle_page']; n_pages += 1
            ref = clean(cl[i - 1].get_text()); txt = dict(tesseract=clean(T[i]['text']), rapidocr=clean(R[i]['text']))
            groups = ['all', 'layout ' + str(pg['layout']), 'type ' + pg['doc_type']]
            rw, rg, rd, ri = collections.Counter(words(ref)), grams(ref), decimals(ref), ids(ref)
            for e, t in txt.items():
                tw, tg, td, ti = collections.Counter(words(t)), grams(t), decimals(t), ids(t)
                for g in groups:
                    c = S[(g, e)]
                    c['w_hit'] += overlap(rw, tw); c['w_all'] += sum(rw.values()); c['g_hit'] += overlap(rg, tg); c['g_all'] += sum(rg.values())
                    c['d_hit'] += overlap(rd, td); c['d_all'] += sum(rd.values()); c['d_read'] += sum(td.values())
                    c['i_hit'] += overlap(ri, ti); c['i_all'] += sum(ri.values())
            # either engine (best case) and agreement
            td, qd = decimals(txt['tesseract']), decimals(txt['rapidocr'])
            both = td & qd; either = td | qd
            P['agree_read'] += sum(both.values()); P['agree_right'] += overlap(both, rd)
            only_t, only_r = td - qd, qd - td
            P['onlyT_read'] += sum(only_t.values()); P['onlyT_right'] += overlap(only_t, rd - both)
            P['onlyR_read'] += sum(only_r.values()); P['onlyR_right'] += overlap(only_r, rd - both)
            for g in groups:
                S[(g, 'either')]['d_hit'] += overlap(rd, either); S[(g, 'either')]['d_all'] += sum(rd.values())
            # lab result values from the answer key
            for v, k in labs[i].items():
                kind = 'decimal' if '.' in v else 'whole number'
                a = min(k, count_value(v, txt['tesseract'])); b = min(k, count_value(v, txt['rapidocr']))
                c = V[kind]; c['n'] += k; c['tesseract'] += a; c['rapidocr'] += b; c['either'] += max(a, b); c['neither'] += k - max(a, b)
                c['only tesseract'] += max(a - b, 0); c['only rapidocr'] += max(b - a, 0)

    pct = lambda a, b: round(100 * a / b, 2) if b else None
    out = dict(bundles=len(names), content_pages=n_pages, groups={}, lab_values={k: dict(v) for k, v in V.items()}, decimal_trust=dict(P))
    L = [f'Tesseract vs RapidOCR on {n_pages} content pages of {len(names)} mixed bundles (fax images). All numbers are % of what is truly on the page.', '']
    L += ['LAB RESULT VALUES (from the answer key), read exactly', f'{"kind":14s}{"count":>8s}{"Tesseract":>11s}{"RapidOCR":>10s}{"either":>9s}{"neither":>9s}']
    for k, c in V.items(): L.append(f'{k:14s}{c["n"]:8d}{pct(c["tesseract"], c["n"]):11}{pct(c["rapidocr"], c["n"]):10}{pct(c["either"], c["n"]):9}{pct(c["neither"], c["n"]):9}')
    L += ['', f'{"group":26s}{"engine":11s}{"decimals":>9s}{"IDs":>8s}{"text chunks":>13s}{"whole words":>13s}{"decimals that are right":>25s}']
    for g in sorted({g for g, _ in S}, key=lambda x: (x != 'all', x)):
        for e in ('tesseract', 'rapidocr', 'either'):
            c = S[(g, e)]
            row = dict(decimals=pct(c['d_hit'], c['d_all']), ids=pct(c['i_hit'], c['i_all']), chunks=pct(c['g_hit'], c['g_all']), words=pct(c['w_hit'], c['w_all']), decimal_precision=pct(c['d_hit'], c['d_read']) if e != 'either' else None, n_decimals=c['d_all'])
            out['groups'].setdefault(g, {})[e] = row
            f = lambda v: '-' if v is None else v
            L.append(f'{g:26s}{e:11s}{f(row["decimals"]):>9}{f(row["ids"]):>8}{f(row["chunks"]):>13}{f(row["words"]):>13}{f(row["decimal_precision"]):>25}')
    L += ['', 'WHEN CAN A DECIMAL BE TRUSTED? (share of read values that are really on the page)',
          f'  both engines read the same value : {pct(P["agree_right"], P["agree_read"])}%  of {P["agree_read"]}',
          f'  only Tesseract read it           : {pct(P["onlyT_right"], P["onlyT_read"])}%  of {P["onlyT_read"]}',
          f'  only RapidOCR read it            : {pct(P["onlyR_right"], P["onlyR_read"])}%  of {P["onlyR_read"]}']
    secs = [p['seconds'] for n in names for p in json.load(open(os.path.join(ROOT, 'stage1_out', 'rapid_cache', n + '.rapid.json'), encoding='utf-8'))['pages']]
    L += ['', f'RapidOCR time: {sum(secs) / 3600:.2f} h total, {sum(secs) / len(secs):.1f} s per page on average']
    json.dump(out, open(os.path.join(ROOT, 'audit_out', 'ocr_compare.json'), 'w', encoding='utf-8'), indent=1)
    open(os.path.join(ROOT, 'audit_out', 'ocr_compare_output.txt'), 'w', encoding='utf-8').write('\n'.join(L))
    print('\n'.join(L))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
