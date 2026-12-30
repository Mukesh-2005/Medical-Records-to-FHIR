"""I139: context marks before and after a change of the marking rules. COUNTS ONLY, read-only.

    python tools/ood/context_marks_compare.py <folder A> <folder B> [<set> ...]

Each folder holds <set>/<packet fingerprint>/facts.json (written by tools/ood/context_runs.py --rerun, or a run folder). Facts are matched by (page, span, kind). Prints per set the
number of facts by kind and context in A and in B, and how many facts changed context (from -> to, by kind). A fact found in only one folder is counted apart."""
import collections
import json
import os
import sys


def load(folder, kind):
    out = {}
    base = os.path.join(folder, kind)
    for fp in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        path = os.path.join(base, fp, 'facts.json')
        if not os.path.isfile(path):
            continue
        rows = json.load(open(path, encoding='utf-8'))
        rows = rows if isinstance(rows, list) else rows.get('facts', [])
        for r in rows:
            out[(fp, r['page'], r['span_start'], r['span_end'], r['kind'])] = r['context']
    return out


def main(a, b, kinds):
    for kind in kinds:
        A, B = load(a, kind), load(b, kind)
        print(f'== {kind}: facts A {len(A)}, B {len(B)}, only in A {len(set(A) - set(B))}, only in B {len(set(B) - set(A))}')
        for name, X in (('A', A), ('B', B)):
            c = collections.Counter((k[4], v) for k, v in X.items() if k[4] in ('medication', 'condition', 'procedure', 'allergy', 'immunisation'))
            print(f'   {name}: ' + ', '.join(f'{k[0]} {k[1]} {n}' for k, n in sorted(c.items())))
        moved = collections.Counter((k[4], A[k], B[k]) for k in A if k in B and A[k] != B[k])
        print('   changed context: ' + (', '.join(f'{k[0]} {k[1]}->{k[2]} {n}' for k, n in sorted(moved.items())) or 'none'))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3:] or ['dev', 'own_clean', 'spliced', 'fax', 'whit'])
