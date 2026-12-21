"""Phase 2 Step 2.5b: the tilt check. Counts, per band of true page tilt, the own lab pages (3 or more gold lab results) on which the
extractor found 3 or more lab rows. The true tilt comes from the own bundles' truth files (diagnostic only: the extractor never sees it).

    python tools/ood/tilt_check.py --packets <own packets> --facts <extractor output folder>
"""
import argparse
import collections
import glob
import hashlib
import json
import os

J = lambda p: json.load(open(p, encoding='utf-8'))
BANDS = ((0.0, 0.3), (0.3, 0.6), (0.6, 1.0), (1.0, 9.0))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--facts', required=True)
    ap.add_argument('--min_rows', type=int, default=3)
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    total, hit = collections.Counter(), collections.Counter()
    for folder in sorted(glob.glob(os.path.join(a.packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        key = J(os.path.join(folder, 'answer_key.json'))
        truth = J(os.path.join(root, 'bundles', 'mixed', key['source_bundle'] + '.truth.json'))['pages']
        gold = J(os.path.join(folder, 'gold_facts.json'))['facts']
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        rows = collections.Counter(f['page'] for f in J(os.path.join(a.facts, fp, 'facts.json')) if f['kind'] == 'lab')
        labs = collections.Counter(g['pages'][0] for g in gold if g['kind'] == 'lab_result')
        for page, n in labs.items():
            if n < a.min_rows:
                continue
            tilt = abs((truth[page - 1].get('degradation') or {}).get('rotation_deg') or 0.0)
            band = next(i for i, (lo, hi) in enumerate(BANDS) if lo <= tilt < hi)
            total[band] += 1
            hit[band] += rows[page] >= a.min_rows
    print(f'own lab pages with {a.min_rows}+ gold lab results, by true tilt: pages where the extractor found {a.min_rows}+ lab rows')
    for i, (lo, hi) in enumerate(BANDS):
        print(f'  {lo:.1f} to {hi:.1f} degrees: {hit[i]} of {total[i]}')
    print(f'  all: {sum(hit.values())} of {sum(total.values())}')


if __name__ == '__main__':
    main()
