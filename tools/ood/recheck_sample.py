"""Phase 2 Step 2.4 (I51): write a CSV with only the DEV gold rows the owner needs to recheck after the value-format and allergy fixes.

    python tools/ood/recheck_sample.py --packets <dev packets> --pool <dev pool> --out <csv outside the repo> --seed <n>

Rows (same nine columns as the first spot check; the first column says what is being checked):
  allergy kept     10 allergy facts the rule kept: is it a real allergy-list entry on that page?
  allergy dropped  10 the rule dropped (all dropped for 'encounter', 4 for 'no heading', 3 for 'lab name', and the earlier Peanut row if
                   it was dropped): is it printed on that page as an allergy entry? (The rule says it is not.)
  doubtful         3 undated conditions seen only as a bare name inside a survey sentence, 3 undated procedures seen only as a bare name
                   in a referral header: is the page stating that fact?
  new lab          5 lab results found only since the 9-decimals fix (3 matched on value alone, 2 with a date): are name, value and unit printed?
Contains fact text from dev packets: keep the file outside the repo. Prints counts only.
"""
import argparse
import csv
import glob
import json
import os
import random
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--pool', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--seed', type=int, required=True)
    a = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.abspath(a.out).lower().startswith(repo.lower()):
        sys.exit('STOPPED: the CSV holds dev fact text and must be written outside the repository')
    pool = {d['id']: d for d in json.load(open(os.path.join(a.pool, 'pool.json'), encoding='utf-8'))['documents']}
    kept, dropped, survey, referral, labs_value, labs_dated = [], [], [], [], [], []
    for folder in sorted(glob.glob(os.path.join(a.packets, 'packet_*'))):
        gold = json.load(open(os.path.join(folder, 'gold_facts.json'), encoding='utf-8'))
        key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
        category = {d['doc']: pool[d['pool_doc']]['category'] for d in key['documents']}
        tag = lambda r: dict(r, packet=gold['packet'])
        dropped += [tag(r) for r in gold['allergy_dropped']]
        for r in gold['facts']:
            if r['origin'] != 'benchmark_a' or not r['pages']:
                continue
            if r['kind'] == 'allergy':
                kept.append(tag(r))
            elif r['kind'] == 'condition' and not r['date'] and category[r['doc']] == 'survey':
                survey.append(tag(r))
            elif r['kind'] == 'procedure' and not r['date'] and category[r['doc']] == 'referral':
                referral.append(tag(r))
            elif r['kind'] == 'lab_result' and r['value'] is not None and len(repr(float(r['value'])).split('.')[-1]) > 4:
                (labs_dated if r['date'] else labs_value).append(tag(r))
    rng = random.Random(a.seed)
    for rows in (kept, dropped, survey, referral, labs_value, labs_dated):
        rng.shuffle(rows)
    peanut = []      # (one named example row of the author's own check is not published)
    pick_dropped = peanut[:1]
    for reason, n in (('encounter', 3), ('no heading', 4), ('lab name', 3)):
        pick_dropped += [r for r in dropped if r['reason'] == reason and r not in pick_dropped][:n - sum(r['reason'] == reason for r in pick_dropped)]
    chosen = ([('allergy kept', r) for r in kept[:10]] + [(f"allergy dropped ({r['reason']})", r) for r in pick_dropped[:10]]
              + [('doubtful', r) for r in survey[:3] + referral[:3]] + [('new lab', r) for r in labs_value[:3] + labs_dated[:2]])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['status', 'packet', 'page', 'kind', 'name', 'value', 'unit', 'date', 'your_verdict'])
        for status, r in chosen:
            w.writerow([status, r['packet'], r['pages'][0], r['kind'], r['name'], r.get('value') if r.get('value') is not None else '', r.get('unit') or '', r.get('date') or '', ''])
    print(f"{len(chosen)} rows written: allergy kept {len(kept[:10])} (of {len(kept)}), allergy dropped {len(pick_dropped[:10])} (of {len(dropped)}), "
          f"doubtful {len(survey[:3]) + len(referral[:3])}, new labs {len(labs_value[:3]) + len(labs_dated[:2])} "
          f"(of {len(labs_value)} value-only and {len(labs_dated)} dated)")
    print('Peanut row from the first check included:', bool(peanut) and peanut[0] in pick_dropped)


if __name__ == '__main__':
    main()
