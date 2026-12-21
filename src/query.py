"""Look something up in a packet's record. It only reads.

    .venv\\Scripts\\python.exe src\\query.py <packet folder> <query> [--page N] [--rows N] [--wide]

<packet folder> is the folder a run made for one packet (the one holding record.db). Without <query>, the queries are listed.
The first 20 rows are shown; --rows 0 shows them all. --wide does not cut long cells. page_facts needs --page.
"""
import argparse
import os
import pathlib
import sqlite3
import sys

import s6_store

# query -> (the kind of fact it lists, what a reader must know before trusting it)
ABOUT = {
    'abnormal_labs': ('lab', 'Only flags printed on the page are listed: an empty list does NOT mean every result is normal.'),
    'medication_list': ('medication', '"listed" means written down with no stop wording seen, not that it is still taken.'),
    'conditions_icd10': ('condition', 'Every ICD-10 code here is a suggestion: none has been accepted.'),
    'allergies': ('allergy', 'An empty list does NOT mean the patient has no allergies.'),
    'review_queue': (None, 'What a person still has to check, the least certain first.'),
    'page_facts': (None, 'Everything read from one page, in reading order.'),
}
ALWAYS = "Patient identity is not checked: a row can come from another person's page."
CUT = 38


def fetch(path, name, page=None):
    """(column names, rows, mentions of the same kind left out because they are not affirmed). The file is opened read-only."""
    db = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        found = db.execute(dict(s6_store.queries())[name], dict(page=page))
        columns, rows = [c[0] for c in found.description], found.fetchall()
        kind = ABOUT[name][0]
        left = db.execute("SELECT count(*) FROM facts WHERE kind = ? AND context <> 'affirmed'", (kind,)).fetchone()[0] if kind else 0
        return columns, rows, left
    finally:
        db.close()


def table(columns, rows, cut=CUT):
    cell = lambda v: '-' if v is None else ' '.join(str(v).split())
    cells = [[cell(v) if not cut or len(cell(v)) <= cut else cell(v)[:cut - 1] + '…' for v in row] for row in rows]
    widths = [max(len(c), *(len(r[n]) for r in cells)) if cells else len(c) for n, c in enumerate(columns)]
    line = lambda values: '  '.join(v.ljust(w) for v, w in zip(values, widths)).rstrip()
    return '\n'.join([line(columns), line(['-' * w for w in widths])] + [line(r) for r in cells])


def report(path, name, page=None, shown=20, cut=CUT):
    columns, rows, left = fetch(path, name, page)
    part = rows[:shown] if shown else rows
    out = [f'{name}: {len(rows)} rows' + (f', first {len(part)} shown' if len(part) < len(rows) else ''), ABOUT[name][1], ALWAYS, '',
           table(columns, part, cut)]
    if left:
        out.append(f'\nNot listed here: {left} {ABOUT[name][0]} mentions that are negated, about family, historical or uncertain (see page_facts or review_queue).')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('packet', help="a packet's run folder, or its record.db")
    ap.add_argument('query', nargs='?', choices=list(ABOUT))
    ap.add_argument('--page', type=int)
    ap.add_argument('--rows', type=int, default=20)
    ap.add_argument('--wide', action='store_true')
    a = ap.parse_args()
    path = os.path.join(a.packet, 'record.db') if os.path.isdir(a.packet) else a.packet
    if not os.path.isfile(path):
        sys.exit('no record.db there: give the folder a run made for one packet')
    if not a.query:
        print('\n'.join(f'{name:18s}{about}' for name, (_, about) in ABOUT.items()))
        return
    if a.query == 'page_facts' and a.page is None:
        sys.exit('page_facts needs --page, for example: --page 3')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(report(path, a.query, a.page, a.rows, 0 if a.wide else CUT))


if __name__ == '__main__':
    main()
