"""Free-sentence comparison of four candidates on the PRACTICE notes (docs/phase4_free_text_comparison.md; the selection rule there was committed first). NO pipeline change: nothing under src/ is edited.

    python tools/ood/ner_compare.py traps  <traps.json>  [--seed 20261223] [--per-family 20]      invented trap pages (change2_traps), texts to a file OUTSIDE the repository
    python tools/ood/ner_compare.py a      <records.jsonl> <traps.json> <out.json>                candidate A: the rule change, run here (predictions, seconds, memory; no text)
    python tools/ood/ner_compare.py score  <records.jsonl> <A.json> [<B.json>] [<C.json>] [--private <file>]   the report: recall, precision (exact and overlap), time, memory, wrong facts by cause, trap pages

Candidate A: a list name is accepted in an ordinary sentence: the condition and procedure cue patterns of `mentions` are replaced, inside this tool only, by patterns that always match; every other rule
(a word that is never a name, one word under 4 letters, "no known", two words for a procedure, the negation / family / history context) is the reader's own. B and C are made by `ner_run_stanza.py` and
`ner_run_scispacy.py` in the environment data/envs\\ner_compare. D = A plus the better of B and C (higher affirmed-problem OVERLAP recall among those within the memory limit); predicted mentions that overlap
each other count once (the longer span kept). Printed output holds counts only; the words of wrong facts are written to `--private`."""
import argparse
import collections
import contextlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import free_text_score as FS
import memprobe

LABELS = {'B': {'problem': 'PROBLEM', 'treatment': 'TREATMENT'}, 'C': {'problem': 'DISEASE', 'treatment': 'CHEMICAL'}}
MAX_PEAK_MB = 3072
PRECISION_FLOOR = 80.0
FAMILY_NEGATION = 'negation or family'


@contextlib.contextmanager
def cue_free():
    """Candidate A: the condition and procedure cue patterns always match (inside this tool only)."""
    from extractor import mentions
    old = {k: mentions.CUE[k] for k in ('condition', 'procedure')}
    for k in old:
        mentions.CUE[k] = re.compile('')
    try:
        yield
    finally:
        mentions.CUE.update(old)


def predict_a(text, names):
    """-> [dict(start, end, kind (problem|treatment), context, evidence)] with the always-match cues."""
    from extractor import blocks as B
    from extractor import mentions
    with cue_free():
        specs, _, _ = mentions.find(text, names, B.find_blocks(text, names.is_item))
    kind = {'condition': 'problem', 'procedure': 'treatment'}
    return [dict(start=s['start'], end=s['end'], kind=kind[s['kind']], context=s['context'], evidence=s['evidence']) for s in specs if s['kind'] in kind]


def run_a(records, traps, out):
    watch = memprobe.Watch(400).start()
    from extractor import mentions
    t0 = time.perf_counter()
    names = mentions.Names()
    load = time.perf_counter() - t0
    notes = []
    for r in records:
        s = time.perf_counter()
        preds = predict_a(r['text'], names)
        notes.append(dict(filename=r['filename'], preds=preds, seconds=time.perf_counter() - s))
    trap_out = [dict(family=t['family'], existing=t['existing'], preds=predict_a(t['text'], names)) for t in traps]
    watch.stop()
    json.dump(dict(candidate='A', package='the rule change (cue patterns always match)', load_seconds=load, peak_mb=memprobe.peak_mb(), lowest_free_mb=watch.lowest, notes=notes, traps=trap_out), open(out, 'w', encoding='utf-8'))
    print(f'A: notes {len(notes)}, traps {len(trap_out)}, load {load:.1f}s, peak {memprobe.peak_mb()} MB, lowest free {watch.lowest} MB')


def make_traps(path, seed, per_family):
    import glob
    import change2_sim as CS
    import change2_traps as T
    from extractor import mentions
    names = mentions.Names()
    exclude = set()
    for label, pk, runs, gd in [('dev', 'data/eval/dev_ood/packets', 'data/runs/pipeline_runs_46/dev', 'gold_facts_v2.json'),
                                ('own clean', 'data/data/own_packets/own_clean', 'data/runs/pipeline_runs_46/own_clean', 'gold_facts.json')]:
        for folder in sorted(glob.glob(os.path.join(pk, '*'))):
            if os.path.isfile(os.path.join(folder, 'answer_key.json')):
                P = CS.packet_pages(folder, runs, gd)
                for f in P['gold']['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(CS.R.name_key(n, f['kind']))
    pages = T.trap_pages(names, exclude, seed, per_family)
    json.dump([dict(family=f, text=t, existing=e) for f, t, e in pages], open(path, 'w', encoding='utf-8'))
    print(f'{len(pages)} trap pages from seed {seed} written to the private file; families {len({f for f, _, _ in pages})}')


# ------------------------------------------------------------------ scoring
def from_model(res, which):
    """B or C: per note, {kind: [dict(start, end, context=None)]}."""
    lab = LABELS[which]
    inv = {v: k for k, v in lab.items()}
    return [{k: [dict(start=e['start'], end=e['end'], context=None) for e in n['ents'] if inv.get(e['label']) == k] for k in ('problem', 'treatment')} for n in res['notes']]


def from_a(res):
    return [{k: [dict(start=p['start'], end=p['end'], context=p['context'], evidence=p['evidence']) for p in n['preds'] if p['kind'] == k] for k in ('problem', 'treatment')} for n in res['notes']]


def union(first, second):
    """D: mentions of two candidates for one note and kind; overlapping ones count once (the longer span kept; A's context kept when A's is the longer)."""
    out = []
    for m in sorted(first + second, key=lambda m: (m['start'], -(m['end'] - m['start']))):
        if out and m['start'] < out[-1]['end']:
            if m['end'] - m['start'] > out[-1]['end'] - out[-1]['start']:
                out[-1] = m
            continue
        out.append(m)
    return out


def exact_pairs(golds, preds):
    pairs, used = {}, set()
    for gi, g in enumerate(golds):
        for pi, p in enumerate(preds):
            if pi not in used and (g['start'], g['end']) == (p['start'], p['end']):
                pairs[gi] = pi
                used.add(pi)
                break
    return pairs


def score(records, per_note, mode='cue'):
    from extractor import mentions
    C = collections.Counter()
    wrong = collections.Counter()
    private = []
    for r, preds_by in zip(records, per_note):
        text, ents = r['text'], r['entity']
        bounds = mentions.sentence_bounds(text)
        negs = [e for e in ents if e['type'] == 'negation']
        for gtype, kind in (('problem', 'problem'), ('treatment', 'treatment')):
            golds = [dict(e, neg=FS.negated(e, negs, text, bounds, mode)) for e in ents if e['type'] == gtype]
            preds = preds_by[kind]
            ov, _ = FS.match(golds, preds)
            ex = exact_pairs(golds, preds)
            C[kind, 'predicted'] += len(preds)
            C[kind, 'overlap matched predictions'] += len(ov)
            C[kind, 'exact matched predictions'] += len(ex)
            for gi, g in enumerate(golds):
                side = 'negated' if g['neg'] else 'affirmed'
                C[kind, 'gold', side] += 1
                C[kind, 'overlap found', side] += gi in ov
                C[kind, 'exact found', side] += gi in ex
                if gi in ov and preds[ov[gi]].get('context') is not None:
                    C[kind, 'context right', side] += (preds[ov[gi]]['context'] == 'negated') == g['neg']
                    C[kind, 'context assessed', side] += 1
            used = set(ov.values())
            for pi, p in enumerate(preds):
                if pi in used:
                    continue
                others = sorted({e['type'] for e in ents if e['type'] != gtype and e['start'] < p['end'] and p['start'] < e['end']})
                same = any(e['type'] == gtype and e['start'] < p['end'] and p['start'] < e['end'] for e in ents)
                cause = 'overlaps a gold of the same type that another mention already matched' if same else ('overlaps a gold of type ' + others[0]) if others else 'overlaps no gold entity'
                if p.get('evidence') and not same and not others:
                    cause += f' (evidence: {p["evidence"]})'
                wrong[kind, cause] += 1
                private.append((kind, cause, r['filename'], text[p['start']:p['end']]))
    return C, wrong, private


def pct(a, b):
    return f'{100 * a / b:.1f}%' if b else 'n/a'


def trap_counts(res, which):
    """False facts on the trap pages: (pages, pages with a fact, facts) per family group. Existing-family and negation/family pages are apart (see the report text)."""
    out = collections.defaultdict(lambda: [0, 0, 0])
    for t in res['traps']:
        if which == 'A':
            ms = [p for p in t['preds']]
            if t['family'] == FAMILY_NEGATION:
                ms = [p for p in ms if p['context'] == 'affirmed']
        else:
            lab = LABELS[which]
            ms = [e for e in t['ents'] if e['label'] in lab.values()]
        group = 'existing family (today\'s rule already makes facts)' if t['existing'] else 'negation or family lines (A: affirmed facts only; B and C: every mention)' if t['family'] == FAMILY_NEGATION else 'trap families (no mention is right)'
        out[group][0] += 1
        out[group][1] += bool(ms)
        out[group][2] += len(ms)
    return dict(out)


def trap_counts_union(res_a, res_m, which):
    """D on the trap pages: per page, the mentions of A (affirmed only on the negation/family lines) and of the model, overlapping ones counted once."""
    lab = LABELS[which]
    out = collections.defaultdict(lambda: [0, 0, 0])
    for ta, tm in zip(res_a['traps'], res_m['traps']):
        a_ms = [dict(start=p['start'], end=p['end']) for p in ta['preds'] if not (ta['family'] == FAMILY_NEGATION and p['context'] != 'affirmed')]
        m_ms = [dict(start=e['start'], end=e['end']) for e in tm['ents'] if e['label'] in lab.values()]
        ms = union(a_ms, m_ms)
        group = 'existing family (today\'s rule already makes facts)' if ta['existing'] else 'negation or family lines (A: affirmed facts only; model: every mention)' if ta['family'] == FAMILY_NEGATION else 'trap families (no mention is right)'
        out[group][0] += 1
        out[group][1] += bool(ms)
        out[group][2] += len(ms)
    return dict(out)


def memory_note(res):
    return f'peak {res["peak_mb"]} MB, lowest machine free {res["lowest_free_mb"]} MB, load {res["load_seconds"]:.1f}s'


def report(records, results, private_path=None):
    cands = {}
    for key in ('A', 'B', 'C'):
        if key in results:
            cands[key] = dict(per_note=from_a(results[key]) if key == 'A' else from_model(results[key], key), res=results[key])
    # D: A plus the better of B and C: higher affirmed-problem overlap recall among those within the memory limit
    best = None
    pool = []
    for key in ('B', 'C'):
        if key in cands:
            C0, _, _ = score(records, cands[key]['per_note'])
            rec = C0['problem', 'overlap found', 'affirmed'] / max(C0['problem', 'gold', 'affirmed'], 1)
            pool.append((key, rec, cands[key]['res']['peak_mb'] <= MAX_PEAK_MB and cands[key]['res']['lowest_free_mb'] >= 400))
    within = [x for x in pool if x[2]]
    if 'A' in cands and within:
        best = max(within, key=lambda x: x[1])[0]
        cands['D'] = dict(per_note=[{k: union(a[k], b[k]) for k in ('problem', 'treatment')} for a, b in zip(cands['A']['per_note'], cands[best]['per_note'])],
                          res=dict(candidate='D', package=f'A + {best}', peak_mb=round(cands['A']['res']['peak_mb'] + cands[best]['res']['peak_mb'], 1),
                                   lowest_free_mb=min(cands['A']['res']['lowest_free_mb'], cands[best]['res']['lowest_free_mb']), load_seconds=cands['A']['res']['load_seconds'] + cands[best]['res']['load_seconds'],
                                   notes=[dict(seconds=a['seconds'] + b['seconds']) for a, b in zip(cands['A']['res']['notes'], cands[best]['res']['notes'])], traps=None))
    print('=== free-sentence comparison on the 96 PRACTICE notes, counts only (cue mode; one to one matching). Exact = same span; overlap = any overlap.')
    print('D = A plus the better of B and C (= ' + (best or 'n/a') + '); its peak memory is the SUM of the two peaks (an upper bound: the two were not run as one process).')
    eligible = {}
    private = []
    for key, c in sorted(cands.items()):
        C, wrong, priv = score(records, c['per_note'])
        private += [(key,) + p for p in priv]
        res = c['res']
        secs = sorted(n['seconds'] for n in res['notes'])
        print(f'\n##### {key}: {res["package"]}')
        print(f'   memory: {memory_note(res)}; time per note: mean {sum(secs) / len(secs):.2f}s, median {secs[len(secs) // 2]:.2f}s (loading apart)')
        for kind, label in (('problem', 'PROBLEMS'), ('treatment', 'TREATMENTS')):
            note = ''
            if key == 'C' and kind == 'treatment':
                note = '  [CHEMICAL mapped to treatment: a drug is one kind of treatment, not a recall of treatments in general]'
            ga, gn = C[kind, 'gold', 'affirmed'], C[kind, 'gold', 'negated']
            print(f'   {label}{note}')
            for mode in ('exact', 'overlap'):
                fa, fn = C[kind, f'{mode} found', 'affirmed'], C[kind, f'{mode} found', 'negated']
                mp = C[kind, f'{mode} matched predictions']
                print(f'      {mode:7s} recall affirmed {fa}/{ga} ({pct(fa, ga)}), negated {fn}/{gn} ({pct(fn, gn)}), both {fa + fn}/{ga + gn} ({pct(fa + fn, ga + gn)}); precision {mp}/{C[kind, "predicted"]} ({pct(mp, C[kind, "predicted"])})')
            if C[kind, 'context assessed', 'affirmed'] + C[kind, 'context assessed', 'negated']:
                print(f'      context right among the overlap-found: affirmed {C[kind, "context right", "affirmed"]}/{C[kind, "context assessed", "affirmed"]}, negated {C[kind, "context right", "negated"]}/{C[kind, "context assessed", "negated"]}')
            else:
                print('      context: not assessed (this candidate gives no negation or family context)')
            causes = sorted(((v, c_) for (k, c_), v in wrong.items() if k == kind), reverse=True)
            print('      wrong facts by cause (overlap match): ' + ('; '.join(f'{v} {c_}' for v, c_ in causes) or 'none'))
        prec = 100 * C['problem', 'overlap matched predictions'] / max(C['problem', 'predicted'], 1)
        ok = prec >= PRECISION_FLOOR and res['peak_mb'] <= MAX_PEAK_MB and res['lowest_free_mb'] >= 400
        eligible[key] = (ok, 100 * C['problem', 'overlap found', 'affirmed'] / max(C['problem', 'gold', 'affirmed'], 1), res['peak_mb'])
        print(f'   ELIGIBLE: {"yes" if ok else "NO"} (problem precision {prec:.1f}% against {PRECISION_FLOOR:.0f}%; peak {res["peak_mb"]} MB against {MAX_PEAK_MB}; lowest free {res["lowest_free_mb"]} MB against 400)')
        if key == 'D' and best:
            tc = trap_counts_union(results['A'], results[best], best)
            print('   trap pages (false facts), union of A and ' + best + ' per page: ' + '; '.join(f'{g}: {v[0]} pages, {v[1]} with a fact, {v[2]} facts' for g, v in tc.items()))
        elif res.get('traps') is not None:
            tc = trap_counts(res, key)
            print('   trap pages (false facts): ' + '; '.join(f'{g}: {v[0]} pages, {v[1]} with a fact, {v[2]} facts' for g, v in tc.items()))
    ok = {k: v for k, v in eligible.items() if v[0]}
    print('\n##### WINNER (rule of section 1): ' + (', '.join(f'{k} affirmed-problem overlap recall {v[1]:.1f}%' for k, v in sorted(ok.items(), key=lambda kv: -kv[1][1])) if ok else 'no eligible candidate'))
    if ok:
        top = max(v[1] for v in ok.values())
        close = sorted((k for k, v in ok.items() if top - v[1] < 0.5), key=lambda k: ok[k][2])
        print(f'   winner: {close[0]}' + (f' (a tie of {close} within 0.5 points, broken by the lower peak memory)' if len(close) > 1 else ''))
    if private_path:
        with open(private_path, 'w', encoding='utf-8') as f:
            json.dump([list(p) for p in private], f, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('traps', 'a', 'score'))
    ap.add_argument('files', nargs='+')
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--per-family', type=int, default=20)
    ap.add_argument('--private')
    a = ap.parse_args()
    for p in a.files[-1:] + ([a.private] if a.private else []):
        if os.path.commonpath([os.path.abspath(p), ROOT]) == ROOT and a.cmd in ('traps', 'a'):
            sys.exit('STOPPED: the output file must lie outside the repository')
    if a.cmd == 'traps':
        make_traps(a.files[0], a.seed, a.per_family)
    elif a.cmd == 'a':
        recs = FS.read_records(a.files[0])
        run_a(recs, json.load(open(a.files[1], encoding='utf-8')), a.files[2])
    else:
        recs = FS.read_records(a.files[0])
        res = {}
        for path in a.files[1:]:
            d = json.load(open(path, encoding='utf-8'))
            res[d['candidate']] = d
        report(recs, res, a.private)


if __name__ == '__main__':
    main()
