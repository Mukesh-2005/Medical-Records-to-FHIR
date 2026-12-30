"""Phase 4, step 0 (read-only count, NOT blind): pages whose birth date differs from the packet's reference by one day or one digit while another identifier (name or ID) agrees. Today
`identity.analyse` gives them the verdict "ok" (the `near` branch). What would move if they got "conflict" instead (never quarantined)? COUNTS ONLY.

    python tools/ood/near_date_pages.py <run folder> [<set> ...]        e.g. data/runs/pipeline_runs_44 dev own_clean spliced whit fax

The source of `src/identity.py` is read, the one `ok` of the near branch is replaced by `conflict` in memory only, and both versions are run on the saved page text of every packet
(the same rows the pipeline gives the check). Printed per set: pages that change verdict, which identifier agrees on them, documents that change, accepted facts on the pages that
change (those facts would go to review, reason "identity conflict"), and the share of the set's accepted facts. Checked on every packet: the unchanged version equals the verdicts saved in
the run, no page changes to or from "quarantined", and the only change is ok -> conflict."""
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'src'), HERE]
import identity
import name_modes as NM

NEAR_OK = "                else:\n                    out['verdict'][pg] = 'ok'\n            elif disagree and not agree:"


def variant():
    src = open(identity.__file__, encoding='utf-8').read()
    assert src.count(NEAR_OK) == 1
    new = src.replace(NEAR_OK, "                else:\n                    out['verdict'][pg], out['reason'][pg] = 'conflict', 'near birth date, name agrees'\n            elif disagree and not agree:")
    ns = {'__name__': 'identity_variant', '__file__': identity.__file__}
    exec(compile(new, identity.__file__, 'exec'), ns)
    return type('V', (), ns)


def main(runs, kinds):
    V = variant()
    for kind in kinds:
        base = os.path.join(runs, kind)
        t = collections.Counter()
        per = []
        for fp in sorted(os.listdir(base)):
            run = os.path.join(base, fp)
            if not os.path.isfile(os.path.join(run, 'facts.json')):
                continue
            rows = NM.rows_of(run)
            old, new = identity.analyse(rows), V.analyse(rows)
            saved = json.load(open(os.path.join(run, 'identity.json'), encoding='utf-8'))['verdict']
            t['packets'] += 1
            t['packets whose unchanged version differs from the saved verdicts'] += any(str(p) in saved and saved[str(p)] != v for p, v in old['verdict'].items()) or \
                any(p in saved and saved[p] != v for p, v in old['verdict'].items())
            changed = [p for p in old['verdict'] if old['verdict'][p] != new['verdict'][p]]
            t['pages that change verdict'] += len(changed)
            t['  ... to or from quarantined (must be 0)'] += sum('quarantined' in (old['verdict'][p], new['verdict'][p]) for p in changed)
            t['  ... other than ok -> conflict (must be 0)'] += sum((old['verdict'][p], new['verdict'][p]) != ('ok', 'conflict') for p in changed)
            doc_changed = [d for d in old['documents'] if old['documents'][d] != new['documents'][d]]
            t['documents that change verdict'] += len(doc_changed)
            facts = json.load(open(os.path.join(run, 'facts.json'), encoding='utf-8'))
            acc = [f for f in facts if f['status'] == 'accepted']
            moved = [f for f in acc if f['page'] in set(changed)]
            t['accepted facts on those pages'] += len(moved)
            t['accepted facts in the set'] += len(acc)
            t['facts (all statuses) on those pages'] += sum(f['page'] in set(changed) for f in facts)
            per.append((len(changed), len(moved), len(acc)))
        pct = 100 * t['accepted facts on those pages'] / t['accepted facts in the set'] if t['accepted facts in the set'] else 0
        print(f'{kind}: {t["packets"]} packets')
        for k in ('pages that change verdict', '  ... to or from quarantined (must be 0)', '  ... other than ok -> conflict (must be 0)', 'documents that change verdict',
                  'accepted facts on those pages', 'accepted facts in the set', 'packets whose unchanged version differs from the saved verdicts'):
            print(f'   {k}: {t[k]}')
        print(f'   share of the set\'s accepted facts that would move to review: {pct:.2f}%')
        print('   per packet (pages / accepted facts moved / accepted facts): ' + '; '.join(f'{a}/{b}/{c}' for a, b, c in per))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:] or ['dev', 'own_clean', 'spliced', 'whit', 'fax'])
