"""Phase 2 Step 2.4: write the gold key (--name, default gold_facts_v2.json) next to every answer_key.json of a pool-built packet set.

    python tools/ood/add_gold.py --packets <packets folder> --pool <pool folder> --raw <folder with benchmark_a and source_b>

The answer keys must carry pool_doc first (tools/ood/link_pool.py). Prints counts only (no fact names, no page text).
The owner runs the same command on the sealed packets; Claude never does.
"""
import argparse
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gold_build as GB
import fact_rules as R


class Stop(Exception):
    """An error whose message is safe to print."""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--pool', required=True)
    ap.add_argument('--raw', required=True)
    ap.add_argument('--name', default='gold_facts_v2.json', help='the key file to write beside each answer_key.json')
    a = ap.parse_args()
    if a.name == 'gold_facts.json' and glob.glob(os.path.join(a.packets, 'packet_*', a.name)):
        raise Stop('a key called gold_facts.json is already there; the recorded key is never overwritten')
    folders = sorted(d for d in glob.glob(os.path.join(a.packets, 'packet_*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if not folders:
        raise Stop('no packets found in that folder')
    caches = {}
    totals = {name: collections.Counter() for name in ('gold', 'unfound', 'not_printed', 'foreign')}
    vague, excluded, rule, mention = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    rowless, unclear, unmatched = collections.Counter(), collections.Counter(), collections.Counter()
    for folder in folders:
        key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
        try:
            gold = GB.build_packet_gold(key, a.pool, a.raw, caches)
        except ValueError as e:
            raise Stop(str(e))
        with open(os.path.join(folder, a.name), 'w', encoding='utf-8') as f:
            json.dump(gold, f, indent=1)
        for name, rows in (('gold', gold['facts']), ('unfound', gold['unfound']), ('not_printed', gold['not_printed']), ('foreign', gold['foreign'])):
            totals[name].update((r['kind'], r['origin']) for r in rows)
        vague.update(gold['not_evidenced'])
        rule.update(gold.get('allergy_rule', {}))
        mention.update(gold.get('mention_rule', {}))
        excluded.update(gold['excluded'])
        rowless.update(r['kind'] for r in gold['facts'] if not r['date'])
        unclear.update(r['kind'] for r in gold['date_unclear'])
        unmatched.update(r['kind'] for r in gold['printed_not_in_source'])
        print(f"  {key['packet']}: {len(gold['facts'])} gold facts, {len(gold['unfound'])} unfound, {len(gold['not_printed'])} not printed (chart), {len(gold['foreign'])} on wrong-patient documents", flush=True)
    print('\nby kind (gold facts | evidenced but unconfirmed = unfound | wrong-patient documents):')
    for kind in R.KINDS:
        g = sum(n for (k, _), n in totals['gold'].items() if k == kind)
        u = sum(n for (k, _), n in totals['unfound'].items() if k == kind)
        f = sum(n for (k, _), n in totals['foreign'].items() if k == kind)
        share = f'{100 * u / (g + u):.0f}% unfound' if g + u else '-'
        print(f'  {kind:13s}{g:6d} | {u:5d} | {f:5d}   {share}')
    print('not printed (chart point only, neither gold nor unfound):', dict(collections.Counter(k for (k, _) in totals['not_printed'].elements())))
    print('allergy rule (name not followed by IgE; allergy heading within', GB.ALLERGY_LOOKBACK, 'characters before; no "encounter" between), allergy facts per document:')
    print(f"  kept {rule['kept']}, dropped {rule['dropped']}: lab name (followed by IgE) {rule['dropped: lab name']}, "
          f"no allergy heading before it {rule['dropped: no heading']}, 'encounter' between heading and name {rule['dropped: encounter']}")
    print('condition/procedure rule (a name only inside a questionnaire question or a title/header line does not count), facts per document that the page names:')
    for kind in ('condition', 'procedure'):
        print(f"  {kind}: kept {mention[kind + ' kept']}, dropped {mention[kind + ' dropped']}: questionnaire question "
              f"{mention[kind + ' dropped: questionnaire question']}, title/header line {mention[kind + ' dropped: title/header line']}")
    print('facts seen only by name, instance not evidenced (neither gold nor unfound):', dict(vague))
    print('documents left out of the gold:', dict(excluded) or 'none')
    print('rows with no date:', sum(rowless.values()), '| printed names with a date the layout cannot tell:', sum(unclear.values()),
          '| printed names whose date no record holds:', sum(unmatched.values()))
    print('gold facts by origin:', dict(collections.Counter(o for (_, o) in totals['gold'].elements())))


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
