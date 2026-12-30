"""Phase 4 item 1, change 1: the random-name test of docs/phase4_item1_name_list_design.md (section 5 and mark 3), on the BUILT lists.

    python tools/ood/random_name_test.py --seed <seed> --private <file outside the repo> [--sample 300]

Same sampler, line templates and sizes as the design's dry run (tools/ood/name_list_design.random_test); what differs is that 'after' is the lists the pipeline now
loads (clinical_names.json) and 'before' is the earlier file (clinical_names_v1.json, kept beside it). A name counts as NEW when it is a class-selected official SNOMED
name that the earlier list did not hold, and not a name of any dev or own key. Marks (approved 2026-12-23): new names found in a cue line at least 90% for conditions
and for procedures; control names (already in the earlier list) not below before; trap lines with a condition or procedure fact 0; negation or family lines made
affirmed 0 and every fact they make marked; the social-group sample is reported, not marked. Counts only; the names go to --private. One seed is run once."""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import name_list_design as D
import fact_rules as R
import paths
from extractor import mentions


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, required=True)
    ap.add_argument('--private', required=True)
    ap.add_argument('--sample', type=int, default=300)
    a = ap.parse_args()
    if os.path.commonpath([os.path.abspath(a.private), D.ROOT]) == D.ROOT:
        sys.exit('STOPPED: the private file must lie outside the repository')
    tables = paths.get('athena_tables')
    before = mentions.Names(path=os.path.join(tables, 'clinical_names_v1.json'))
    after = mentions.Names(path=os.path.join(tables, 'clinical_names.json'))
    W = D.load()
    for kind in D.KINDS:                                   # the sampler draws from official names; every one must be in the lists the pipeline loads now
        missing = set(W[kind]['official']) - after.lists[kind]
        print(f'{kind}: official class-selected names {len(W[kind]["official"])}, missing from the built list {len(missing)}; built list {len(after.lists[kind])}, earlier list {len(before.lists[kind])}')
        assert not missing, 'the cached sample source and the built list disagree'
    exclude = set()
    for pk, gd in (('data/eval/dev_ood/packets', 'gold_facts_v2.json'), ('data/data/own_packets/own_clean', 'gold_facts.json')):
        for folder in glob.glob(os.path.join(pk, '*')):
            g = os.path.join(folder, gd)
            if os.path.exists(g):
                for f in json.load(open(g, encoding='utf-8'))['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(R.name_key(n, f['kind']))
    pool, out = D.random_test(a.seed, a.sample, W, before, after, after, exclude, a.private)
    out = {'before (earlier lists)': out['current list'], 'after (built lists)': out['A widened']}
    D.report_random(pool, out, a.sample)
    c_b, t_b = out['before (earlier lists)']
    c_a, t_a = out['after (built lists)']

    def pct(c, kind, key):
        return 100 * c[kind, key] / max(1, c[kind, 'names'])
    print('\n=== marks (approved 2026-12-23)')
    rows = [('new condition names found in a cue line (mark: at least 90%)', pct(c_a, 'condition', 'names found in a cue line'), 90.0),
            ('new procedure names found in a cue line (mark: at least 90%)', pct(c_a, 'procedure', 'names found in a cue line'), 90.0)]
    for label, v, need in rows:
        print(f'{label}: {v:.1f}% -> {"MET" if v >= need else "MISSED"}')
    for kind in ('condition control', 'procedure control'):
        b, af = pct(c_b, kind, 'names found in any line'), pct(c_a, kind, 'names found in any line')
        print(f'{kind} names found in any line: before {b:.1f}%, after {af:.1f}% (mark: not below before) -> {"MET" if af >= b else "MISSED"}')
        b, af = pct(c_b, kind, 'names found in a cue line'), pct(c_a, kind, 'names found in a cue line')
        print(f'{kind} names found in a cue line: before {b:.1f}%, after {af:.1f}% -> {"MET" if af >= b else "MISSED"}')
    traps = t_a['trap lines with a condition or procedure fact']
    print(f'ordinary-word trap lines with a fact: {traps} of {t_a["trap lines"]} (before {t_b["trap lines with a condition or procedure fact"]}) (mark: 0) -> {"MET" if traps == 0 else "MISSED"}')
    aff = t_a['made an AFFIRMED condition']
    print(f'negation or family lines: {t_a["negation or family lines"]}; marked negated or family {t_a["marked negated or family"]}; made an AFFIRMED condition {aff} (mark: 0) -> {"MET" if aff == 0 else "MISSED"}')


if __name__ == '__main__':
    main()
