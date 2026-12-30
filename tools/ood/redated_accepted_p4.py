"""Phase 4, item 2, round 3, item 1: the facts that were ACCEPTED in both runs and whose DATE differs between them (a lab or vital sign accepted without a date, or with a carried one, that now has
a date from its heading), checked against the answer key for NAME, VALUE and DATE. COUNTS ONLY.

    python tools/ood/redated_accepted_p4.py <old run folder> <new run folder> [--set dev own_clean spliced fax] [--gold gold_facts_v2.json]

The judging is newly_accepted_p4.judge: a fact is RIGHT when the key has a row of its kind, on its page, with its name and number, and its date equals the key row's date. A fact the key cannot
judge, a fact on a page of another patient, a date where the key has none and a different date are NOT right. A set with no such fact prints 0 of 0."""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import newly_accepted_p4 as NA
import score_policy as SP

J = SP.J


def redated(old_facts, new_facts):
    """The facts accepted in both runs (same kind, page and span) whose date differs, as (new fact) rows."""
    before = {NA.fact_key(f): f for f in old_facts if f['status'] == 'accepted'}
    return [f for f in new_facts if f['status'] == 'accepted' and NA.fact_key(f) in before and (before[NA.fact_key(f)]['date'] or None) != (f['date'] or None)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', nargs='+', default=list(SP.SETS))
    ap.add_argument('--gold')
    a = ap.parse_args()
    if a.gold:
        SP.GOLD = a.gold
    print('set          accepted facts that now get a different date   right on the date   reasons it is not right')
    for kind in a.set:
        C = collections.Counter()
        for path in sorted(glob.glob(os.path.join(a.new, kind, '*', 'run.json'))):
            new = os.path.dirname(path)
            old = os.path.join(a.old, kind, os.path.basename(new))
            rows, foreign = SP.key_rows(kind, SP.packet_of(new, kind), a.gold if kind == 'dev' else None)
            for f in redated(J(os.path.join(old, 'facts.json')), [f for f in J(os.path.join(new, 'facts.json')) if f['kind'] in SP.ROW_KINDS]):
                verdict = NA.judge(f, SP.match(f, rows), f['page'] in foreign)
                C['total'] += 1
                if verdict == 'right':
                    C['right'] += 1
                else:
                    C['not: ' + verdict] += 1
        why = '; '.join(f'{v} {k[5:]}' for k, v in C.items() if k.startswith('not: ')) or '-'
        pct = f'{100 * C["right"] / C["total"]:.1f}%' if C['total'] else 'n/a'
        print(f'{kind:12s} {C["total"]:6d}                                        {C["right"]:6d} ({pct})   {why}')


if __name__ == '__main__':
    main()
