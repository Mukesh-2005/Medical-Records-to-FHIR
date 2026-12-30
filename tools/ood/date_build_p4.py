"""Phase 4, item 2, change 2: what D1 and D3 did to the dates of the gold rows, measured on two REAL replays (a base run and a run with the change), by the SAME definitions as the design simulation
(date_sim_p4.py). COUNTS ONLY; dev and own clean (the sets whose key has dates).

    python tools/ood/date_build_p4.py <dev|own_clean> <base run folder of that set> <new run folder of that set>

Per kind (lab_result, vital_sign, condition, allergy), for every gold row with a date that is paired with a found fact in BOTH runs:
  rows right before / after     the fact's date equals the key's
  TARGET                        wrong or missing in the base run, with the first cause the change aims at (D1: the right date is the nearest above, beyond 12 lines; D3: both on the fact's own line)
  FIXED (target)                a target that is right in the new run
  FIXED (other)                 not a target, wrong before, right now
  HARM                          right before, not right now
  NEW WRONG                     no date before, a date now, and it is not the key's
"""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import date_causes_p4 as D

TARGETS = {'lab_result': ('above, nearest, beyond reach',), 'vital_sign': ('above, nearest, beyond reach',), 'condition': ('own line',), 'allergy': ('own line',)}


def is_target(kind, cause):
    return any(cause == loc or cause.endswith('right date: ' + loc) for loc in TARGETS[kind])


def count(pairs, cause_of):
    """pairs: [(kind, gold date, base date, new date, cause of the base date or None when it was right)] -> Counter."""
    C = collections.Counter()
    for kind, gold, before, after, cause in pairs:
        C[kind, 'rows found'] += 1
        C[kind, 'right before'] += before == gold
        C[kind, 'right after'] += after == gold
        if before != gold and cause and is_target(kind, cause):
            C[kind, 'TARGET'] += 1
            C[kind, 'FIXED (target)'] += after == gold
        elif before != gold and after == gold:
            C[kind, 'FIXED (other)'] += 1
        C[kind, 'HARM'] += before == gold and after != gold
        C[kind, 'NEW WRONG'] += before is None and after is not None and after != gold
    return C


def collect(kind, base, new):
    new_by_row = {(r['fp'], r['g']['id']): r for r in D.iter_pairs(kind, new)}
    out = []
    for r in D.iter_pairs(kind, base):
        other = new_by_row.get((r['fp'], r['g']['id']))
        if other is None:
            continue
        g, e = r['g'], r['e']
        cause = None
        if e['date'] != g['date']:
            status, cause = D.first_cause(g['date'], e['date'], e, r['pages'], r['doc_pages'])
        out.append((g['kind'], g['date'], e['date'], other['e']['date'], cause))
    return out


def main(kind, base, new):
    C = count(collect(kind, base, new), None)
    print(f'=== dates of the gold rows, base run against run with the change, {kind} (NOT blind), counts only')
    for k in ('lab_result', 'vital_sign', 'condition', 'allergy'):
        print(f'{k:11s}: found {C[k, "rows found"]:5d}; right before {C[k, "right before"]:5d} after {C[k, "right after"]:5d}; TARGET {C[k, "TARGET"]:4d}, FIXED (target) {C[k, "FIXED (target)"]:4d}, '
              f'FIXED (other) {C[k, "FIXED (other)"]:4d}; HARM {C[k, "HARM"]:3d}; NEW WRONG {C[k, "NEW WRONG"]:3d}')


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
