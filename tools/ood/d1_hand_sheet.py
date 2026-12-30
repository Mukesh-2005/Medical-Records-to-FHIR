"""Phase 4, round 3, item 3: the SHEET for the owner's hand check of D1 (the second design, run with CHANGE4_D1=1). One row for every fact that was accepted both without and with D1 and whose NEW date the answer key
cannot judge (no row of its name, kind and page): the rows counted "not right" by the extra mark MX. The sheet is written OUTSIDE the repository (the packets are invented, but the sheet is the owner's work file).

    python tools/ood/d1_hand_sheet.py <old run folder> <new run folder> <csv file outside the repository>

Columns: set, packet, pdf_file (the full path of the PDF the row belongs to; for a repeat shown once, both), page, test_name, value, new_date (prefix d:, so a spreadsheet keeps it as text), where_printed (the page, the number of lines above the row and the line that prints the date),
my_verdict (RIGHT / WRONG / CANT_TELL, left empty), note (left empty). A row that is the same fact in own clean and in spliced (the same source packet, test name, value and new date) is shown ONCE, with both
pages. Fax rows are shown on their own."""
import argparse
import csv
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import newly_accepted_p4 as NA
import redated_accepted_p4 as RA
import score_policy as SP

J = SP.J
CAN_NOT_JUDGE = 'the key cannot judge it'


def row_line(text, fact):
    return text.count('\n', 0, max(fact['span_end'] - 1, 0))


def where_printed(text, number):
    """-> (lines above, the line that prints the date, in any form) for the first dated line above `number` in the block, or None (the block ends at an empty line or a section heading)."""
    import date_scope
    from extractor import rows
    lines = text.split('\n')
    for k in range(number - 1, -1, -1):
        if not lines[k].strip() or date_scope._section_heading(lines[k]):
            return None
        if rows.find_dates(lines[k]) or rows.ANY_DATE_TOKEN.search(lines[k]):
            return number - k, ' '.join(lines[k].split())[:90]
    return None


def describe(text, fact):
    found = where_printed(text, row_line(text, fact))
    return f'page {fact["page"]}, {found[0]} lines above the row: "{found[1]}"' if found else f'page {fact["page"]}: no dated line above the row in its block'


def collect(old, new, kind):
    out = []
    for path in sorted(glob.glob(os.path.join(new, kind, '*', 'run.json'))):
        nd = os.path.dirname(path)
        pdf = str(J(path)['source'])
        od = os.path.join(old, kind, os.path.basename(nd))
        pages = {p['page']: p['text'] for p in J(os.path.join(nd, 'extract_pages.json'))}
        rows, foreign = SP.key_rows(kind, SP.packet_of(nd, kind), None)
        for f in RA.redated(J(os.path.join(od, 'facts.json')), [x for x in J(os.path.join(nd, 'facts.json')) if x['kind'] in SP.ROW_KINDS]):
            if NA.judge(f, SP.match(f, rows), f['page'] in foreign).startswith(CAN_NOT_JUDGE):
                v = f['value']
                out.append(dict(set=kind, source=SP.packet_of(nd, kind), packet=os.path.basename(nd)[:6], pdf=pdf, page=f['page'], name=v.get('name', ''), value=f'{v.get("value", "")} {v.get("unit_printed") or v.get("unit", "")}'.strip(),
                                date=f['date'], where=describe(pages[f['page']], f)))
    return out


def merge(own, spliced):
    """Own clean and spliced rows of the same source packet, test name, value and new date are one row (both pages kept). -> list of rows."""
    index = {(r['source'], r['name'], r['value'], r['date']): r for r in own}
    rows = [dict(r, set='own clean') for r in own]
    for r in spliced:
        k = (r['source'], r['name'], r['value'], r['date'])
        if k in index:
            twin = next(x for x in rows if (x['source'], x['name'], x['value'], x['date']) == k and 'spliced' not in x['set'])
            twin['set'] = 'own clean + spliced'
            twin['packet'] += ' / ' + r['packet']
            twin['pdf'] = 'own clean: ' + twin['pdf'] + '  ||  spliced: ' + r['pdf']
            twin['page'] = f'{twin["page"]} / {r["page"]}'
            twin['where'] += '  ||  spliced: ' + r['where']
        else:
            rows.append(dict(r, set='spliced only'))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('csv')
    a = ap.parse_args()
    if os.path.commonpath([os.path.abspath(a.csv), ROOT]) == ROOT:
        sys.exit('the sheet must be written outside the repository')
    own, spliced, fax = (collect(a.old, a.new, k) for k in ('own_clean', 'spliced', 'fax'))
    rows = merge(own, spliced) + [dict(r, set='fax') for r in fax]
    os.makedirs(os.path.dirname(os.path.abspath(a.csv)), exist_ok=True)
    with open(a.csv, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['set', 'packet', 'pdf_file', 'page', 'test_name', 'value', 'new_date', 'where_printed', 'my_verdict', 'note'])
        for r in rows:
            w.writerow([r['set'], r['packet'], r['pdf'], r['page'], r['name'], r['value'], 'd:' + str(r['date']), r['where'], '', ''])
    print(f'own clean {len(own)}, spliced {len(spliced)}, fax {len(fax)} rows to judge; {len(rows)} rows on the sheet after showing the own clean + spliced repeats once')


if __name__ == '__main__':
    main()
