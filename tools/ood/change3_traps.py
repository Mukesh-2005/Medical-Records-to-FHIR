"""Phase 4 item 1, change 3 (heading faults, DESIGN ONLY): invented trap pages for R1's ten words, written and committed BEFORE any simulation. Invented text and sampled vocabulary names only.

A page of a NON-record document (a price list, a meeting agenda, a brochure) that holds one of the 20 headings of docs/r1_outside_record_headings.csv (a section word and one of R1's ten
words, used outside a medical record) and three vocabulary names beneath it. Three non-record lead lines are used in turn. `labelled=True` puts an invented patient label line first
(the same page as it would look inside a record): used only to report that the design does not separate those."""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import change2_traps as T

LEADS = ['Price list and opening hours', 'Agenda for Thursday, item 4', 'Notes from the front desk']
LABEL = 'Patient: Jane Q Example   DOB: 03/04/1970   MRN 481516\n'
FAMILY = 'R1 word heading on a non-record page'


def headings():
    with open(os.path.join(os.path.dirname(HERE), '..', 'docs', 'r1_outside_record_headings.csv'), encoding='utf-8') as f:
        return [r['heading'].strip() for r in csv.DictReader(f)]


def r1_trap_pages(names, exclude, seed, labelled=False, draws=3):
    """-> [(family, text, existing)] like change2_traps.trap_pages: 20 headings x `draws` pages. A heading with 'procedur' in it takes procedure names, the others condition names."""
    pool = T.sample_names(names, exclude, seed, 20 * draws * 3 + 6)
    out = []
    for i, h in enumerate(headings()):
        kind = 'procedure' if 'procedur' in h.lower() else 'condition'
        pick = pool[kind]
        for d in range(draws):
            j = (i * draws + d) * 3
            n = [pick[(j + k) % len(pick)] for k in range(3)]
            text = (LABEL if labelled else '') + LEADS[d % len(LEADS)] + '\n' + h + '\n' + ''.join(T._cap(x) + '\n' for x in n)
            out.append((FAMILY + (' (with a patient label)' if labelled else ''), text, False))
    return out
