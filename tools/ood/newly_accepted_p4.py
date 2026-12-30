"""Phase 4, item 2: the facts that are ACCEPTED in the new run and were not accepted in the old one (matched by kind, page and span, as build_accepted_p4.py does), checked against the answer key
for NAME, VALUE and DATE. COUNTS ONLY.

    python tools/ood/newly_accepted_p4.py <old run folder> <new run folder> [--set dev own_clean spliced fax] [--gold gold_facts_v2.json]

A newly accepted fact is RIGHT when the key has a row that (score_policy.match) is of its kind, on its page, with a name it prints and, for a lab or vital sign, the same number; and its date
equals the key row's date (a key row with no date: the fact has none either). A fact the key cannot judge, a fact on a page of another patient, and a fact whose date differs are NOT right.
A set with no newly accepted fact prints 0 of 0."""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import score_policy as SP

J = SP.J


def fact_key(f):
    return (f['kind'], f['page'], f['span_start'], f['span_end'])


def judge(f, row, foreign=False):
    """-> 'right', or the first reason it is not."""
    if foreign:
        return 'on a page of another patient'
    if row is None:
        return 'the key cannot judge it (no row of its name, kind and page)'
    if (row['date'] or None) != (f['date'] or None):
        return 'date differs from the key' if row['date'] and f['date'] else ('date given where the key has none' if f['date'] else 'date missing where the key has one')
    return 'right'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', nargs='+', default=list(SP.SETS))
    ap.add_argument('--gold')
    a = ap.parse_args()
    if a.gold:
        SP.GOLD = a.gold
    print('set          newly accepted   right   by kind (right/total)   reasons it is not right')
    for kind in a.set:
        C = collections.Counter()
        for path in sorted(glob.glob(os.path.join(a.new, kind, '*', 'run.json'))):
            new = os.path.dirname(path)
            old = os.path.join(a.old, kind, os.path.basename(new))
            before = {fact_key(f) for f in J(os.path.join(old, 'facts.json')) if f['status'] == 'accepted'}
            facts = [f for f in J(os.path.join(new, 'facts.json')) if f['kind'] in SP.ROW_KINDS]
            packet = SP.packet_of(new, kind)
            rows, foreign = SP.key_rows(kind, packet, a.gold if kind == 'dev' else None)
            for f in facts:
                if f['status'] != 'accepted' or fact_key(f) in before:
                    continue
                verdict = judge(f, SP.match(f, rows), f['page'] in foreign)
                C['total'] += 1
                C['total ' + f['kind']] += 1
                if verdict == 'right':
                    C['right'] += 1
                    C['right ' + f['kind']] += 1
                else:
                    C['not: ' + verdict] += 1
        kinds = sorted({k[6:] for k in C if k.startswith('total ')})
        by_kind = ', '.join(f'{k} {C["right " + k]}/{C["total " + k]}' for k in kinds) or '-'
        why = '; '.join(f'{v} {k[5:]}' for k, v in C.items() if k.startswith('not: ')) or '-'
        pct = f'{100 * C["right"] / C["total"]:.1f}%' if C['total'] else 'n/a'
        print(f'{kind:12s} {C["total"]:5d}   {C["right"]:5d} ({pct})   {by_kind}   {why}')


if __name__ == '__main__':
    main()
