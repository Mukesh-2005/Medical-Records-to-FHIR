"""Phase 3 item 2: how many gold-AFFIRMED facts does the marking turn into something else? Counts only.
    python tools/ood/context_false_marks.py --packets <folder with gold_facts.json> --runs <run folder with facts.json> [--gold <key file name>]
An extracted fact is matched to a gold fact by match_facts' own rule (kind, page, name). Only gold facts whose context is affirmed (or not
given) count; 'history' gold marked historical is right and is counted apart."""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'src'), HERE]
import match_facts as MF
import score_facts as SF

MENTIONS = ('condition', 'medication', 'allergy', 'procedure', 'immunization')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--runs', required=True)
    ap.add_argument('--gold', default=SF.GOLD, help='key file in the packet folders (default: the recorded key)')
    a = ap.parse_args()
    SF.set_gold(a.gold)
    C = collections.Counter()
    for folder in sorted(glob.glob(os.path.join(a.packets, 'packet_*'))):
        gold = SF.gold_of(folder)['facts']
        ext, _ = SF.from_facts(SF.run_folder(folder, a.runs))
        used = set()
        for g in gold:
            if g['kind'] not in MENTIONS or g.get('context') in ('negated', 'family'):
                continue
            names = MF._names(g)
            for i, e in enumerate(ext):
                if i not in used and MF._same(g, e, names):
                    used.add(i)
                    history = g.get('context') in ('history', 'historical')
                    C['history gold found' if history else 'affirmed gold found'] += 1
                    C[('history gold marked ' if history else 'affirmed gold marked ') + e['context']] += 1
                    break
    n = C['affirmed gold found'] or 1
    wrong = sum(C['affirmed gold marked ' + m] for m in ('negated', 'family', 'historical'))
    print(f'affirmed gold facts found: {C["affirmed gold found"]} | wrongly marked negated/family/historical: {wrong} ({100 * wrong / n:.1f}%) | '
          f'negated {C["affirmed gold marked negated"]}, family {C["affirmed gold marked family"]}, historical {C["affirmed gold marked historical"]}, uncertain {C["affirmed gold marked uncertain"]}')
    if C['history gold found']:
        print(f'history gold found: {C["history gold found"]} | ' + ', '.join(f'{k.split()[-1]} {v}' for k, v in sorted(C.items()) if k.startswith('history gold marked')))


if __name__ == '__main__':
    main()
