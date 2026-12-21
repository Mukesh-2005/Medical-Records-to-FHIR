"""Phase 2 Step 2.4: write a CSV for the owner's by-hand check of the DEV gold: 20 found and 20 unfound facts.

    python tools/ood/spot_check.py --packets <dev packets folder> --out <csv outside the repo> --seed <n>

Facts are drawn at random (fixed seed), spread over the kinds as evenly as the data allow. Columns: status, packet, page, kind,
name, value, unit, date, your_verdict (empty, for the owner). Contains fact text from dev packets: keep it outside the repo.
For the owner to answer, per row: found = "is this fact really printed on that page?"; unfound = "is it printed there, and in
what form?". Prints counts only.
"""
import argparse
import csv
import glob
import json
import os
import random
import sys

import fact_rules as R


def draw(rows, n, rng):
    by_kind = {k: [r for r in rows if r['kind'] == k] for k in R.KINDS}
    for v in by_kind.values():
        rng.shuffle(v)
    picked = []
    while len(picked) < n and any(by_kind.values()):
        for k in R.KINDS:
            if by_kind[k] and len(picked) < n:
                picked.append(by_kind[k].pop())
    return picked


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--seed', type=int, required=True)
    ap.add_argument('--n', type=int, default=20)
    a = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.abspath(a.out).lower().startswith(repo.lower()):
        sys.exit('STOPPED: the CSV holds dev fact text and must be written outside the repository')
    found, unfound = [], []
    for folder in sorted(glob.glob(os.path.join(a.packets, 'packet_*'))):
        gold = json.load(open(os.path.join(folder, 'gold_facts.json'), encoding='utf-8'))
        for status, rows, target in (('found', gold['facts'], found), ('unfound', gold['unfound'], unfound)):
            target += [dict(r, status=status, packet=gold['packet']) for r in rows if r['pages']]
    rng = random.Random(a.seed)
    chosen = draw(found, a.n, rng) + draw(unfound, a.n, rng)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['status', 'packet', 'page', 'kind', 'name', 'value', 'unit', 'date', 'your_verdict'])
        for r in chosen:
            w.writerow([r['status'], r['packet'], r['pages'][0], r['kind'], r['name'], r.get('value') or '', r.get('unit') or '', r.get('date') or '', ''])
    print(f"{sum(r['status'] == 'found' for r in chosen)} found and {sum(r['status'] == 'unfound' for r in chosen)} unfound facts written "
          f"(of {len(found)} found and {len(unfound)} unfound in all)")


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
