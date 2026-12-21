"""Counts only: what the old and the new sealed answer keys hold. The OWNER runs this; Claude never does and never opens the sealed folder.

    scripts\\run_sealed_key_counts.cmd          (or: .venv\\Scripts\\python.exe tools\\ood\\sealed_key_counts.py)

It reads gold_facts.json and gold_facts_v2.json in every packet folder under <sealed_test>\\packets and prints numbers by kind: rows in each key,
rows with no date, and, for the new key, the printed names whose date the layout cannot tell ("unclear") and whose date no source record
holds ("unmatched"), the rows left out as unfound or not printed, and the rows of wrong-patient documents. It scores nothing, runs nothing and
writes nothing. No fact name, date, value or page text is printed or read into the output (only kind names, which are a fixed list)."""
import argparse
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import paths

SEALED = paths.get('sealed_test')
OLD, NEW = 'gold_facts.json', 'gold_facts_v2.json'
KINDS = ('condition', 'medication', 'allergy', 'procedure', 'immunization', 'lab_result', 'vital_sign')


class Stop(Exception):
    """An error whose message is safe to print."""


def under_sealed(path):
    p = os.path.abspath(path).lower().rstrip('\\')
    return p == SEALED.lower() or p.startswith(SEALED.lower() + '\\')


def counts(packets):
    """-> (packet folders found, Counter keyed (what, kind)). Only the kind and the presence of a date are read from a row."""
    folders = sorted(d for d in glob.glob(os.path.join(packets, 'packet_*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if not folders:
        raise Stop('no packets with an answer key were found')
    C = collections.Counter()
    for d in folders:
        for name, tag in ((OLD, 'old'), (NEW, 'new')):
            path = os.path.join(d, name)
            if not os.path.isfile(path):
                raise Stop(f'a packet has no {name}')
            key = json.load(open(path, encoding='utf-8'))
            for r in key['facts']:
                C[tag + ' rows', r['kind']] += 1
                C[tag + ' rows with no date', r['kind']] += not r.get('date')
            for field, label in (('unfound', 'unfound'), ('not_printed', 'not printed (chart)'), ('foreign', 'wrong-patient rows')):
                for r in key.get(field, []):
                    C[f'{tag} {label}', r['kind']] += 1
            if tag == 'new':
                for field, label in (('date_unclear', 'unclear date'), ('printed_not_in_source', 'unmatched date')):
                    for r in key.get(field, []):
                        C['new ' + label, r['kind']] += 1
    return len(folders), C


def report(n, C):
    rows = (('rows in the key', 'rows'), ('rows with no date', 'rows with no date'), ('unfound', 'unfound'), ('not printed (chart)', 'not printed (chart)'),
            ('wrong-patient rows', 'wrong-patient rows'))
    lines = [f'{n} packets. Counts by kind: old key / new key']
    lines.append(f"{'':16s}" + ''.join(f'{k[:11]:>13s}' for k in KINDS) + f"{'all':>8s}")
    for label, what in rows:
        old = [C['old ' + what, k] for k in KINDS]
        new = [C['new ' + what, k] for k in KINDS]
        lines.append(f'{label}')
        lines.append(f"{'  old':16s}" + ''.join(f'{v:13d}' for v in old) + f'{sum(old):8d}')
        lines.append(f"{'  new':16s}" + ''.join(f'{v:13d}' for v in new) + f'{sum(new):8d}')
    for label, what in (('new key: printed names whose date the layout cannot tell (unclear)', 'unclear date'),
                        ('new key: printed names whose date no source record holds (unmatched)', 'unmatched date')):
        vals = [C['new ' + what, k] for k in KINDS]
        lines.append(label)
        lines.append(f"{'  new':16s}" + ''.join(f'{v:13d}' for v in vals) + f'{sum(vals):8d}')
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', default=SEALED + '\\packets')
    a = ap.parse_args()
    if not under_sealed(a.packets):
        raise Stop('--packets must be under the sealed_test folder named in paths.json')
    print('\n'.join(report(*counts(a.packets))))


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so no file name or page text is printed)')
