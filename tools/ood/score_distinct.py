"""Distinct facts of one packet (docs/compare_llm_rule.md; decides nothing): each kind, name, value and unit counted once, whatever its page or date.

    python tools/ood/score_distinct.py --packets <folder> --facts <folder of runs> [--gold gold_facts_v2.json]"""
import argparse
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fact_rules as R
import score_facts as SF


def key(kind, name, value):
    return (kind, R.name_key(name, kind), R.number(value) if kind in R.NUMERIC else None)


def distinct(gold, extracted):
    """-> (gold keys, extracted keys, keys in both). A gold fact's alternative names count as that one fact."""
    wanted, alias = set(), {}
    for g in gold:
        if g.get('context') in ('negated', 'family'):
            continue
        main = key(g['kind'], g['name'], g.get('value'))
        wanted.add(main)
        for other in g.get('alt_names', []):
            alias[key(g['kind'], other, g.get('value'))] = main
    got = {alias.get(k, k) for k in (key(e['kind'], e['name'], e.get('value')) for e in extracted)}
    return len(wanted), len(got), len(wanted & got)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--facts', required=True)
    ap.add_argument('--gold', default='gold_facts_v2.json')
    a = ap.parse_args()
    SF.set_gold(a.gold)
    for folder in sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json'))):
        extracted, _ = SF.from_facts(SF.run_folder(folder, a.facts))
        wanted, got, both = distinct(SF.gold_of(folder)['facts'], extracted)
        print(f'distinct facts: recall {both}/{wanted} = {100 * both / wanted:.1f}%; precision {both}/{got} = {100 * both / got if got else 0:.1f}%')


if __name__ == '__main__':
    main()
