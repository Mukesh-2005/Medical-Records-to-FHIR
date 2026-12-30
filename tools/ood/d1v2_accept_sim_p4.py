"""Phase 4, item 2, round 2, item 5: SIMULATE the second design of D1 (docs/phase4_item2_round2.md, section 5) on the facts the FIRST design newly accepted. COUNTS ONLY.

    python tools/ood/d1v2_accept_sim_p4.py <base run folder> <first-design run folder> [--set dev own_clean spliced fax]

For every lab or vital fact accepted in the first-design run and not in the base run (as newly_accepted_p4.py), the date D1v2 would give it is found from the saved page text (the row's own
line, then the block walk of date_sim_p4.block_date_v2). A fact D1v2 leaves undated is not newly accepted. The rest are judged on name, value AND date against the key (a fact the key cannot judge,
or on a page of another patient, counts as NOT right). Per set: newly accepted by the first design, still dated by D1v2, right, share right (the mark: at least 98% on every set)."""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import date_sim_p4 as DS
import newly_accepted_p4 as NA
import score_policy as SP

J = SP.J


def row_line(text, f):
    """Index of the line that holds the end of the fact (the row's value line)."""
    offset = max(f['span_end'] - 1, 0)
    return text.count('\n', 0, offset)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', nargs='+', default=['dev', 'own_clean', 'spliced', 'fax'])
    a = ap.parse_args()
    print('=== D1v2 simulated on the facts the first design newly accepted (NOT blind; src unchanged); counts only')
    print('set          first design newly accepted   still dated by D1v2   right on name, value and date   share right   dropped (left undated)   not right: reasons')
    for kind in a.set:
        C = collections.Counter()
        for path in sorted(glob.glob(os.path.join(a.new, kind, '*', 'run.json'))):
            new = os.path.dirname(path)
            old = os.path.join(a.old, kind, os.path.basename(new))
            before = {NA.fact_key(f) for f in J(os.path.join(old, 'facts.json')) if f['status'] == 'accepted'}
            pages = {p['page']: p['text'] for p in J(os.path.join(new, 'extract_pages.json'))}
            rows, foreign = SP.key_rows(kind, SP.packet_of(new, kind), 'gold_facts_v2.json' if kind == 'dev' else None)
            for f in J(os.path.join(new, 'facts.json')):
                if f['kind'] not in ('lab', 'vital') or f['status'] != 'accepted' or NA.fact_key(f) in before:
                    continue
                C['first'] += 1
                text = pages[f['page']]
                day = DS.block_date_v2(text.split('\n'), row_line(text, f))
                if day is None:
                    C['dropped'] += 1
                    continue
                C['dated'] += 1
                verdict = NA.judge(dict(f, date=day), SP.match(f, rows), f['page'] in foreign)
                if verdict == 'right':
                    C['right'] += 1
                else:
                    C['not: ' + verdict] += 1
        why = '; '.join(f'{v} {k[5:]}' for k, v in C.items() if k.startswith('not: ')) or '-'
        share = f'{100 * C["right"] / C["dated"]:.1f}%' if C['dated'] else 'n/a'
        print(f'{kind:12s} {C["first"]:6d}                      {C["dated"]:6d}                {C["right"]:6d}                          {share:>7s}       {C["dropped"]:6d}                   {why}')


if __name__ == '__main__':
    main()
