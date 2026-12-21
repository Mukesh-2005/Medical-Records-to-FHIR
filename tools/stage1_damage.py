"""Stage 1 damage test: how much does Stage 1 depend on things an unfamiliar hospital might not print, or a bad scan might lose?
The TEST pages are damaged; the TRAINING pages and every rule/threshold stay exactly as they are. Nothing is tuned on these results.

Step 1   python tools/stage1_damage.py make            writes damaged page records to stage1_out/damage_records/<condition>/
Step 2   python tools/stage1_round.py --round N --damage     (N = 1, 2, 3)
Step 3   python tools/stage1_damage.py table           writes audit_out/damage_test.md
         python tools/stage1_damage.py zonecheck       (no images) checks what the header/footer conditions erase

Header/footer conditions, second version. The first one (fixed strips: top 13%, bottom 12%) also cut real body text and is kept
only so the mistake stays visible. The second version takes the true header and footer positions from the clean page and maps them
onto the skewed fax page with a fit on matching words. Clean PDFs and page records of the answer key are used ONLY to build the
damaged test pages; the pipeline under test never sees them.

Damage is applied to the OCR words AND to the page image (the same boxes are painted white), then the page record is rebuilt with
the same code as stage1_prep.py."""
import json, os, re, sys, pickle, collections, time, argparse, zlib
import numpy as np
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage1_pages as S
import stage1_prep as P

ROOT = P.ROOT; B = P.B; DR = os.path.join(ROOT, 'stage1_out', 'damage_records'); RO = os.path.join(ROOT, 'stage1_out', 'rounds')
# condition -> (erase page numbers, erase header and footer bands, share of the remaining words lost)
CONDITIONS = collections.OrderedDict([('no_page_numbers', (True, False, 0.0)), ('no_header_footer', (False, True, 0.0)),
                                      ('words_lost_20', (False, False, 0.20)), ('words_lost_40', (False, False, 0.40)), ('all_20', (True, True, 0.20)),
                                      ('running_header_footer', (False, 'running', 0.0)), ('header_footer', (False, 'all', 0.0)), ('all_fixed', (True, 'all', 0.20))])
# second element: False = keep; True = the first (flawed) fixed strips; 'all' = every printed header and footer, incl. the page-1 letterhead and title;
#                 'running' = every footer, but headers only on continuation pages (the page-1 letterhead and title stay)
FOOTER_BASELINE = 735      # points from the top of a 792-point page: our generators print footers at 748-759 and no body text below 722
RX_COUNT = [re.compile(r'TOTAL\s*PAGES\W{0,4}(\d{1,2})', re.I), re.compile(r'PAGES\s*\(incl[^)]*\)\W{0,4}(\d{1,2})', re.I)]


def lines_of(words, H):
    """The OCR words grouped into lines exactly as stage1_ocr_all / stage1_prep do it: (top, bottom, [word indices left to right])."""
    by = collections.OrderedDict()
    for i, w in enumerate(words): by.setdefault((w[6], w[7], w[8]), []).append(i)
    return [(min(words[i][1] for i in v) / H, max(words[i][1] + words[i][3] for i in v) / H, sorted(v, key=lambda i: words[i][0])) for v in by.values()]


def joined(words, lines, sep):
    """Join lines into one string and remember which characters belong to which word."""
    text, spans = '', []
    for n, (_, _, idx) in enumerate(lines):
        if n: text += sep
        for k, i in enumerate(idx):
            if k: text += ' '
            spans.append((len(text), len(text) + len(words[i][5]), i)); text += words[i][5]
    return text, spans


def page_number_words(words, H):
    """Indices of the words that print a page number or a page count (the same patterns Stage 1 reads, plus the cover sheet's page count)."""
    ls = lines_of(words, H); hit = set()
    def mark(text, spans, rx, valid):
        for m in rx.finditer(text):
            if valid(m): hit.update(i for a, b, i in spans if a < m.end() and b > m.start())
    def xy(m):
        x, y = P.num(m.group(1)), P.num(m.group(2)); return bool(x and y and 1 <= x <= y <= 99)
    full = joined(words, ls, '\n'); hdr = joined(words, [l for l in ls if l[0] < P.HDR_BELOW], ' '); ftr = joined(words, [l for l in ls if l[1] > P.FTR_ABOVE], ' ')
    mark(*full, P.RX_PAGE, xy); mark(*hdr, S.MARK2, xy); mark(*ftr, P.RX_SLASH, xy)
    mark(*ftr, P.RX_PG, lambda m: bool(P.num(m.group(1))))
    for rx in RX_COUNT: mark(*full, rx, lambda m: True)
    return hit


def zones(cpage, tp, p):
    """Where the header and footer really are on this page (from the clean page), and the mapping fax OCR pixel -> clean page point."""
    lines = [(l['spans'][0]['origin'][1], l['bbox'], ''.join(s['text'] for s in l['spans'])) for b in cpage.get_text('dict')['blocks'] for l in b.get('lines', []) if ''.join(s['text'] for s in l['spans']).strip()]
    base = [l[0] for l in lines]; near = lambda v: any(abs(b - v) <= 1.5 for b in base)
    if any('(cover)' in t for b, _, t in lines if b >= FOOTER_BASELINE): limit = 32              # cover sheet: only the fax transmission strip is a header
    elif any(b <= 36 for b in base): limit = 36                                                  # continuation page with just a faint patient line
    elif near(52) and near(66) and near(98): limit = 100                                         # boxed letterhead with a centred title
    else: limit = 68                                                                             # all other letterheads and compact continuation headers
    hdr = [l for l in lines if l[0] <= limit]; ftr = [l for l in lines if l[0] >= FOOTER_BASELINE]; body = [l for l in lines if limit < l[0] < FOOTER_BASELINE]
    top, bot = -1e9, 1e9
    if hdr:
        hb = max(l[1][3] for l in hdr); bt = min([l[1][1] for l in body] or [hb + 36]); top = min((hb + bt) / 2, hb + 18) if bt > hb else hb
    if ftr:
        fb = min(l[1][1] for l in ftr); bb = max([l[1][3] for l in body] or [0]); bot = max(bb + 1, fb - 8) if bb < fb else fb
    # fit fax -> clean on words that occur exactly once on both sides (the fax pages are slightly rotated and shifted)
    key = lambda w: re.sub(r'[^a-z0-9]', '', w.lower())
    cw = [(key(w[4]), (w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in cpage.get_text('words')]; ow = [(key(w[5]), w[0] + w[2] / 2, w[1] + w[3] / 2) for w in p['words']]
    cn = collections.Counter(k for k, _, _ in cw); on = collections.Counter(k for k, _, _ in ow); where = {k: (x, y) for k, x, y in cw if len(k) >= 4 and cn[k] == 1}
    s = 72 / 300; M = np.array([[s, 0], [0, s], [0, 0]], float); fit = 0
    pr = [(x, y, *where[k]) for k, x, y in ow if k in where and on[k] == 1]
    if pr:
        a = np.array(pr, float); X = np.c_[a[:, :2], np.ones(len(a))]
        for tol in (30, 10, 4):
            ok = np.hypot(*(X @ M - a[:, 2:]).T) < tol
            if ok.sum() < 6: break
            M = np.linalg.lstsq(X[ok], a[ok, 2:], rcond=None)[0]; fit = int(ok.sum())
    return dict(M=M, top=top, bot=bot, cont=(tp.get('source_page') or 1) > 1, fit=fit, lines=(hdr, body, ftr))


def damage(words, H, spec, key, z=None):
    """Returns the set of word indices that are lost under this condition."""
    nums, bands, share = spec; lost = set()
    if nums: lost |= page_number_words(words, H)
    if bands in ('all', 'running') and words:
        c = np.array([[w[0] + w[2] / 2, w[1] + w[3] / 2, 1] for w in words]) @ z['M']; top = z['top'] if bands == 'all' or z['cont'] else -1e9
        lost |= {int(i) for i in np.where((c[:, 1] < top) | (c[:, 1] > z['bot']))[0]}
    if bands is True:
        for top, bot, idx in lines_of(words, H):
            if top < P.HDR_BELOW or bot > P.FTR_ABOVE: lost.update(idx)
    if share:
        rng = np.random.default_rng(zlib.crc32(key.encode()))
        lost |= {i for i, r in enumerate(rng.random(len(words))) if r < share}
    return lost


def record(name, p, g, spec, cond, z):
    """Rebuild one page record (same fields and same code as stage1_prep.build) from the damaged words and image."""
    words = p['words']; H = p['height']; lost = damage(words, H, spec, f'{name}:{p["page"]}:{cond}', z)
    g = g.copy(); sx, sy = g.shape[1] / p['width'], g.shape[0] / H
    if spec[1] is True: g[:int(g.shape[0] * P.HDR_BELOW)] = 255; g[int(g.shape[0] * P.FTR_ABOVE):] = 255
    elif spec[1]:
        gy, gx = np.mgrid[0:g.shape[0], 0:g.shape[1]]; cy = z['M'][0, 1] * (gx / sx) + z['M'][1, 1] * (gy / sy) + z['M'][2, 1]
        top = z['top'] if spec[1] == 'all' or z['cont'] else -1e9; g[(cy < top) | (cy > z['bot'])] = 255; del gy, gx, cy
    for i in lost:
        l, t, w, h = words[i][:4]; g[max(int(t * sy) - 2, 0):int((t + h) * sy) + 3, max(int(l * sx) - 2, 0):int((l + w) * sx) + 3] = 255
    kept = [w for i, w in enumerate(words) if i not in lost]; ls = lines_of(kept, H)
    text = '\n'.join(' '.join(kept[i][5] for i in l[2]) for l in ls)
    hdr = ' '.join(' '.join(kept[i][5] for i in l[2]) for l in ls if l[0] < P.HDR_BELOW); ftr = ' '.join(' '.join(kept[i][5] for i in l[2]) for l in ls if l[1] > P.FTR_ABOVE)
    ink = S.ink_features(g)
    return dict(bundle=name, page=p['page'], text=text, mean_conf=round(float(np.mean([w[4] for w in kept])), 2) if kept else 0.0, n_words=len(kept), header_text=hdr, footer_text=ftr,
                markers=P.find_markers(text, hdr, ftr), ids=sorted(set(P.RX_ID.findall((hdr + ' ' + ftr).upper()))), font_size_max=round(max([w[3] for w in kept] or [0]) / 4.17, 1),
                inked_block_ratio=ink['inked_block_ratio'], dark_pixel_ratio=ink['dark_pixel_ratio'], cfeat=P.image_features(g)), len(words), len(lost)


def pages_of(name, kind):
    o = json.load(open(os.path.join(P.OCRC, name + '.ocr.json'), encoding='utf-8')); doc = pymupdf.open(os.path.join(B, kind, name + '.fax.pdf'))
    clean = pymupdf.open(os.path.join(B, kind, name + '.clean.pdf')); T = {x['bundle_page']: x for x in json.load(open(os.path.join(B, kind, name + '.truth.json'), encoding='utf-8'))['pages']}
    for p in o['pages']: yield p, S.gray_array(doc[p['page'] - 1]), zones(clean[p['page'] - 1], T[p['page']], p)


def build(job):
    name, kind = job
    todo = [c for c in CONDITIONS if not os.path.exists(os.path.join(DR, c, name + '.pkl'))]
    if not todo: return name, {}
    out = {c: [] for c in todo}; stats = {c: collections.Counter() for c in todo}
    for p, g, z in pages_of(name, kind):
        for c in todo:
            r, n, k = record(name, p, g, CONDITIONS[c], c, z); out[c].append(r); stats[c].update(words=n, lost=k, pages=1, with_marker=bool(r['markers']))
    for c in todo:
        f = os.path.join(DR, c, name + '.pkl'); pickle.dump(out[c], open(f + '.tmp', 'wb')); os.replace(f + '.tmp', f)
    return name, {c: dict(v) for c, v in stats.items()}


def self_check(job):
    """With no damage, the rebuild must give exactly the original page records; otherwise the test would measure this script, not the damage."""
    name, kind = job
    orig = {r['page']: r for r in pickle.load(open(os.path.join(P.OUT, name + '.pkl'), 'rb'))}; n = 0
    for p, g, z in pages_of(name, kind):
        r = record(name, p, g, (False, False, 0.0), 'none', z)[0]; o = orig[p['page']]; n += 1
        for k, v in o.items():
            same = np.allclose(r[k], v) if k == 'cfeat' else r[k] == v
            assert same, f'rebuild differs from the original record: {name} page {p["page"]} field {k}'
    return n


def test_bundles():
    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8')); kind = {b['name']: b['kind'] for b in M['bundles']}; names = []
    for r in ('1', '2', '3'):
        R = M['rounds'][r]
        names += R['test_pure'] + R['test_mixed'] + [n for n, k in kind.items() if k == 'stress' and n.split('_', 1)[1] in R['test_patients']]
    return [(n, kind[n]) for n in dict.fromkeys(names)]


def make(workers, max_seconds):
    from multiprocessing import Pool
    jobs = [j for j in test_bundles() if any(not os.path.exists(os.path.join(DR, c, j[0] + '.pkl')) for c in CONDITIONS)]
    if not jobs: print('ALL DONE'); return
    for c in CONDITIONS: os.makedirs(os.path.join(DR, c), exist_ok=True)
    for j in (jobs[0], jobs[-1]): print(f'self check (no damage = original records): {j[0]}: {self_check(j)} pages identical', flush=True)
    t0 = time.time(); total = {c: collections.Counter() for c in CONDITIONS}
    with Pool(workers, initializer=P._init) as pool:
        n = 0
        while n < len(jobs) and (not max_seconds or time.time() - t0 < max_seconds):
            for name, stats in pool.map(build, jobs[n:n + 2 * workers], chunksize=1):
                for c, v in stats.items(): total[c].update(v)
            n = min(n + 2 * workers, len(jobs)); print(f'{n}/{len(jobs)} bundles  ({time.time() - t0:.0f}s)', flush=True)
    for c, v in total.items():
        if v: print(f'{c:18s} pages {v["pages"]} | words erased {100 * v["lost"] / v["words"]:.1f}% | pages that still show a page marker {100 * v["with_marker"] / v["pages"]:.1f}%')
    print('ALL DONE' if n == len(jobs) else f'TIME LIMIT: {len(jobs) - n} bundles left, run again')


def zonecheck():
    """Before trusting a header/footer condition: how much BODY content does it erase? (the first version failed here)"""
    want = ('header_footer', 'running_header_footer', 'no_header_footer'); C = {c: collections.Counter() for c in want}; F = collections.Counter(); shown = set()
    for name, kind in test_bundles():
        tr = json.load(open(os.path.join(B, kind, name + '.truth.json'), encoding='utf-8')); T = {x['bundle_page']: x for x in tr['pages']}
        labs = collections.defaultdict(collections.Counter)
        for f in tr['facts']:
            if f['type'] == 'lab_result' and '.' in str(f.get('value_printed') or ''): labs[f['bundle_page']][str(f['value_printed'])] += 1
        o = json.load(open(os.path.join(P.OCRC, name + '.ocr.json'), encoding='utf-8')); clean = pymupdf.open(os.path.join(B, kind, name + '.clean.pdf'))
        for p in o['pages']:
            i = p['page']
            if T[i]['role'] != 'content': continue
            z = zones(clean[i - 1], T[i], p); F['pages'] += 1; F['pages without a good fit (plain scaling used)'] += z['fit'] == 0
            body_keys = collections.Counter(re.sub(r'[^a-z0-9]', '', w.lower()) for l in z['lines'][1] for w in l[2].split())
            other_keys = {re.sub(r'[^a-z0-9]', '', w.lower()) for l in z['lines'][0] + z['lines'][2] for w in l[2].split()}
            for c in want:
                lost = damage(p['words'], p['height'], CONDITIONS[c], f'{name}:{i}:{c}', z); kept = [w for k, w in enumerate(p['words']) if k not in lost]
                text = lambda ws: ' '.join(w[5] for w in ws)
                before, after = text(p['words']), text(kept)
                for v, n in labs[i].items():
                    rx = r'(?<![\d.])' + re.escape(v) + r'(?![\d]|\.\d)'; a = min(n, len(re.findall(rx, before))); b = min(n, len(re.findall(rx, after))); C[c].update(lab=a, lab_erased=max(a - b, 0))
                for k, w in enumerate(p['words']):
                    key = re.sub(r'[^a-z0-9]', '', w[5].lower())
                    if len(key) >= 4 and key in body_keys and key not in other_keys: C[c].update(body=1, body_erased=k in lost)
                C[c].update(words=len(p['words']), lost=len(lost), pages=1, emptied=bool(p['words']) and not kept, marker=bool(P.find_markers(after, '', '')))
            k = (T[i]['layout'], T[i]['doc_type'], (T[i].get('source_page') or 1) > 1)
            if k not in shown and T[i]['layout'] == 'L2':
                shown.add(k); lost = damage(p['words'], p['height'], CONDITIONS['header_footer'], '', z); ls = lines_of(p['words'], p['height'])
                gone = [' '.join(p['words'][j][5] for j in l[2] if j in lost) for l in ls]; stay = [' '.join(p['words'][j][5] for j in l[2] if j not in lost) for l in ls]
                print(f'-- {k[1]} {"continuation" if k[2] else "first page"}: erased: {" | ".join(x for x in gone if x)[:150]}\n      first line kept: {next((x for x in stay if x), "")[:80]}')
    print(dict(F))
    for c, v in C.items():
        print(f'{c:22s} words erased {100 * v["lost"] / v["words"]:5.1f}% | BODY words erased {100 * v["body_erased"] / v["body"]:5.2f}% | lab values erased {v["lab_erased"]} of {v["lab"]} | content pages emptied {v["emptied"]} of {v["pages"]}')


def table():
    """Pool the three rounds (add up the counts, then compute the scores) and write one table per set."""
    reps = []
    for r in (1, 2, 3):
        rep = json.load(open(os.path.join(RO, f'round{r}_damage_report.json'), encoding='utf-8')); f2 = os.path.join(RO, f'round{r}_damage2_report.json')
        if os.path.exists(f2):
            new = json.load(open(f2, encoding='utf-8'))['sets']
            for k, v in new.items():
                if k.startswith('none|'): assert v['boundaries'] == rep['sets'][k]['boundaries'], 'the undamaged control differs between the two runs'
            rep['sets'].update(new)
        reps.append(rep)
    names = collections.OrderedDict([('none', 'none'), ('no_page_numbers', 'no page numbers'), ('running_header_footer', 'no running headers or footers (page-1 letterhead kept)'),
                                     ('header_footer', 'no headers or footers at all (incl. page-1 letterhead and title)'), ('words_lost_20', '20% words lost'), ('words_lost_40', '40% words lost'),
                                     ('all_fixed', 'all: no headers, footers or page numbers + 20% words lost'), ('no_header_footer', 'FLAWED, cut body text: fixed top/bottom strips'),
                                     ('all_20', 'FLAWED, cut body text: strips + page numbers + 20% lost')])
    L = ['# Stage 1 damage test (three rounds pooled; test pages damaged, training and rules unchanged)', '']
    out = {}
    for sn in ('test_pure', 'test_mixed', 'test_stress'):
        L += [f'## {sn}', '| damage | page type right | blank recall | copies removed (recall / precision) | real pages lost | doc starts F1: rules | trained | CRF | docs exactly right (CRF) | CRF F1 if cleaning were perfect | wrong page types flagged |', '|---|---|---|---|---|---|---|---|---|---|---|']
        for c in names:
            ss = [r['sets'][f'{c}|{sn}'] for r in reps if f'{c}|{sn}' in r['sets']]
            if not ss: continue
            tot = collections.Counter()
            for s in ss:
                cb = s['classification']['B_text']; cm = cb['confusion_matrix']; M_ = np.array(cm['rows_true_cols_pred']); nb = [i for i, l in enumerate(cm['labels'][:len(M_)]) if l != 'blank']
                tot.update(nb_n=int(M_[nb].sum()), nb_ok=int(sum(M_[i, i] for i in nb)), err=cb['errors'], flagged=cb['errors_flagged_for_review'],
                           b_tp=s['blank_detection']['tp'], b_fn=s['blank_detection']['fn'], b_fp=s['blank_detection']['fp'],
                           d_ok=s['duplicate_pages']['ok'], d_bad=s['duplicate_pages']['bad'], d_need=s['duplicate_pages']['need'],
                           lost=s['content_pages_wrongly_removed']['n'], content=s['content_pages_wrongly_removed']['of'])
                for tag, setting, m in (('r', 'end_to_end', 'Option 1 rules'), ('g', 'end_to_end', 'Option 2 trained'), ('c', 'end_to_end', 'Option 3 CRF'), ('o', 'oracle_cleaning', 'Option 3 CRF')):
                    v = s['boundaries'][setting][m]; tot.update({tag + k: v[k] for k in ('tp', 'fp', 'fn', 'docs_exact', 'docs_truth')})
            f1 = lambda t: 2 * tot[t + 'tp'] / max(2 * tot[t + 'tp'] + tot[t + 'fp'] + tot[t + 'fn'], 1)
            row = dict(type_acc=tot['nb_ok'] / tot['nb_n'], blank_recall=tot['b_tp'] / max(tot['b_tp'] + tot['b_fn'], 1), blank_false=tot['b_fp'],
                       dup_recall=tot['d_ok'] / max(tot['d_need'], 1), dup_precision=tot['d_ok'] / max(tot['d_ok'] + tot['d_bad'], 1), lost=tot['lost'], content=tot['content'],
                       f1_rules=f1('r'), f1_trained=f1('g'), f1_crf=f1('c'), f1_crf_oracle=f1('o'), exact=tot['cdocs_exact'], docs=tot['cdocs_truth'], errors=tot['err'], errors_flagged=tot['flagged'])
            out.setdefault(sn, {})[c] = row
            prec = f'{row["dup_precision"]:.2f}' if tot['d_ok'] + tot['d_bad'] else 'nothing removed'
            L.append(f'| {names[c]} | {100 * row["type_acc"]:.1f}% | {100 * row["blank_recall"]:.0f}% | {100 * row["dup_recall"]:.0f}% / {prec} | {row["lost"]} of {row["content"]} | {row["f1_rules"]:.3f} | {row["f1_trained"]:.3f} | {row["f1_crf"]:.3f} | {row["exact"]}/{row["docs"]} ({100 * row["exact"] / row["docs"]:.0f}%) | {row["f1_crf_oracle"]:.3f} | {row["errors_flagged"]} of {row["errors"]} |')
        L.append('')
    json.dump(out, open(os.path.join(ROOT, 'audit_out', 'damage_test.json'), 'w', encoding='utf-8'), indent=1)
    open(os.path.join(ROOT, 'audit_out', 'damage_test.md'), 'w', encoding='utf-8').write('\n'.join(L)); print('\n'.join(L))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(); ap.add_argument('step', choices=['make', 'table', 'check', 'zonecheck']); ap.add_argument('--workers', type=int, default=2); ap.add_argument('--max-seconds', type=int, default=0); a = ap.parse_args()
    if a.step == 'make': make(a.workers, a.max_seconds)
    elif a.step == 'zonecheck': zonecheck()
    elif a.step == 'table': table()
    else:
        import tempfile
        j = test_bundles()[0]; print(f'self check: {self_check(j)} pages identical')
        t0 = time.time(); n = 0
        for p, g, z in pages_of(*j):
            n += 1
            for c in CONDITIONS:
                r, w, k = record(j[0], p, g, CONDITIONS[c], c, z)
                if n <= 3: print(f'page {p["page"]} {c:18s} words {w} erased {k} markers left {r["markers"]} | header: {r["header_text"][:60]!r} | footer: {r["footer_text"][:50]!r}')
            if n >= 6: break
        print(f'{(time.time() - t0) / n:.1f}s per page for all conditions')
