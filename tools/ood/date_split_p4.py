"""Phase 4, item 2: dates of the labs, vital signs, conditions and allergies a run found, split by WHERE the key's date is printed. COUNTS ONLY.

    python tools/ood/date_split_p4.py <dev|own_clean> <run folder of that set>

For every gold row that has a date and that the pipeline found (date_causes_p4.iter_pairs): the date counts as printed in the row's OWN DOCUMENT when a page of the document prints it (in a
form the reader reads, or in an ambiguous numeric form it does not read); otherwise it is on a page of another document of the packet, or printed nowhere. Per kind and group: found, date right,
missing, wrong."""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import date_causes_p4 as D
from extractor import rows


def printed_in_own_document(date, pages, doc_pages):
    texts = [pages.get(p, '') for p in doc_pages]
    if any(date in [d for d, _, _ in rows.find_dates(t)] for t in texts):
        return True
    return D.unreadable_form(date, texts) in ('ambiguous day/month numeric form', 'two-digit year form')      # the exact date printed in a form the reader skips: printed. A month and a year only is not.


def main(kind, runs):
    C = collections.Counter()
    for r in D.iter_pairs(kind, runs):
        g, e = r['g'], r['e']
        group = 'own document' if printed_in_own_document(g['date'], r['pages'], r['doc_pages']) else 'not in own document'
        C[g['kind'], group, 'found'] += 1
        if e['date'] == g['date']:
            C[g['kind'], group, 'right'] += 1
        elif e['date'] is None:
            C[g['kind'], group, 'missing'] += 1
        else:
            C[g['kind'], group, 'wrong'] += 1
    print(f'=== dates by where the key date is printed, {kind} (run folder given), counts only')
    for k in sorted({(a, b) for a, b, _ in C}):
        print(f'   {k[0]:12s} {k[1]:20s} found {C[k + ("found",)]:5d}   right {C[k + ("right",)]:5d}   missing {C[k + ("missing",)]:5d}   wrong {C[k + ("wrong",)]:5d}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
