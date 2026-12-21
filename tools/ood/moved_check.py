"""Step 2.8: of the accepted facts that the poorly-read line sends to review, how many are right? Counts only. DEV packets only (never sealed).

    python tools/ood/moved_check.py --packets <dev_ood>\\packets --facts <runs>\\pipeline_runs_28\\dev

A "moved" fact is one whose only review reason is the poorly-read line (it would be accepted without it). Right = it earns credit against the gold
table (tools/ood/match_facts.py). The count is taken as right(all facts) - right(all facts except the moved ones), so the greedy matching is
the scorer's own. A moved fact with no credit is not in the gold: wrong, or true but not findable (the gold holds only findable facts).
"""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
import match_facts as MF
import score_facts as SF
import s7_review


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--facts', required=True)
    a = ap.parse_args()
    C = collections.Counter()
    for folder in sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json'))):
        key, gold = SF.J(os.path.join(folder, 'answer_key.json')), SF.gold_of(folder)
        run = SF.run_folder(folder, a.facts)
        rows = SF.J(os.path.join(run, 'facts.json'))
        everything, kept = [], []
        for f in rows:
            kind = SF.FACT_KIND.get(f['kind'])
            if not kind:
                continue
            v = f.get('value') or {}
            e = dict(kind=kind, name=v.get('name') or f['source_text'], value=v.get('value'), unit=v.get('unit'), date=f.get('date'), page=f['page'],
                     context=f.get('context', 'affirmed'), prose=str(f.get('extraction_method', '')).startswith('mention:'))
            everything.append(e)
            moved = f['review_reasons'] == [s7_review.POORLY_READ]
            C['moved', kind] += moved
            if not moved:
                kept.append(e)
        duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
        wrong = set(key.get('wrong_patient_pages', []))
        tagged = set()
        all_right = MF.match(gold['facts'], everything, duplicate_of, wrong, tagged)
        kept_right = MF.match(gold['facts'], kept, duplicate_of, wrong, tagged)
        for k in {k[1] for k in all_right if k[0] == 'right'}:
            C['moved and right', k] += all_right['right', k] - kept_right['right', k]
    print('facts the poorly-read line moved from accepted to review, on the dev packets (counts only):')
    for k in sorted({k[1] for k in C}):
        print(f'  {k}: moved {C["moved", k]}, of them right (credit against the gold) {C["moved and right", k]}, not in the gold {C["moved", k] - C["moved and right", k]}')


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__}')
