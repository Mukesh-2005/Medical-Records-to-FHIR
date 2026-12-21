"""A hand-check sheet for the dev merges the answer key calls wrong (pass mark P2): one row per merged pair whose key rows differ.

    .venv\\Scripts\\python.exe tools\\ood\\spot_check_p2.py <run folder>      # writes <dev_ood>\\spot_check\\p2_merge_check.csv (path from paths.json)

Columns: where to look (packet, the page of each mention), the line each mention was read from (the OCR text, which can differ a little from the
page image), the date the pipeline used and where it came from, what the key says for each mention, and two empty columns for the owner
(my_verdict: SAME / DIFFERENT / CANT_TELL, and note). No verdict is filled in. Changes nothing in the pipeline; dev only (never sealed or blind)."""
import collections
import csv
import glob
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(1, HERE)
import date_scope
import paths
from extractor.rows import find_dates
import score_policy as S

COLUMNS = ['pair', 'packet', 'kind', 'name', 'page_a', 'page_b', 'printed_a', 'printed_b', 'date_used_a', 'date_source_a', 'date_used_b', 'date_source_b',
           'key_a', 'key_b', 'key_rows_same_name_on_page_a', 'key_rows_same_name_on_page_b', 'why_the_key_calls_it_wrong', 'status', 'my_verdict', 'note']


def line_of(text_lines, offset):
    n = date_scope.line_number(text_lines, offset)
    return n, (text_lines[n].strip() if n is not None else '')


def source(f, lines):
    """Where the date the pipeline used was printed, in words."""
    if not f['date']:
        return 'no date'
    n = date_scope.line_number(lines, f['span_start'])
    basis = date_scope.basis(f['date'], f['span_start'], lines)
    if basis == 'line':
        return "printed on the mention's own line"
    if basis == 'table':
        up = next(k for k in range(n - 1, -1, -1) if f['date'] in [iso for iso, _, _ in find_dates(lines[k])])
        return f'taken from the line {n - up} above ("{lines[up].strip()[:70]}"): it heads the same table or block'
    return 'a date that fails the table test (counts as no date for merging; mark date_unheaded)'


def describe(r):
    if not r:
        return 'no key row found for this mention'
    return f"{r['names'][0]} | value {r['value']} {r['unit'] or ''} | date {r['date']}".replace('  ', ' ')


def same_name_rows(rows, page, r):
    if not r:
        return ''
    mine = S.R.name_tokens(r['names'][0], 'x')
    return '; '.join(sorted(f"{x['value']} {x['unit'] or ''} on {x['date']}".replace('  ', ' ') for x in rows.get(page, []) if x['type'] == r['type'] and S.R.name_tokens(x['names'][0], 'x') == mine))


def main():
    run = sys.argv[1]
    out = []
    for folder in sorted(glob.glob(os.path.join(run, 'dev', '*'))):
        packet = S.packet_of(folder, 'dev')
        facts = S.J(os.path.join(folder, 'facts.json'))
        texts = {p['page']: p['text'].split('\n') for p in S.J(os.path.join(folder, 'extract_pages.json'))}
        rows, _ = S.key_rows('dev', packet)
        groups = collections.defaultdict(list)
        for f in facts:
            if f['merge_id']:
                groups[f['merge_id']].append(f)
        for group in groups.values():
            for a, b in itertools.combinations(group, 2):
                ra, rb = S.match(a, rows), S.match(b, rows)
                if not ra or not rb or S.record_of(a, ra) == S.record_of(b, rb):
                    continue
                if (str(ra['value']), S.R.unit_key(ra['unit']), ra['date']) == (str(rb['value']), S.R.unit_key(rb['unit']), rb['date']):
                    continue
                if not ({S.R.name_key(n, None) for n in ra['names']} & {S.R.name_key(n, None) for n in rb['names']}):
                    why = 'the names differ'
                else:
                    why = '; '.join(w for w, x, y in (('the value differs', str(ra['value']), str(rb['value'])), ('the unit differs', S.R.unit_key(ra['unit']), S.R.unit_key(rb['unit'])),
                                                      ('the date differs', ra['date'], rb['date'])) if x != y)
                (a, ra), (b, rb) = sorted(((a, ra), (b, rb)), key=lambda x: (x[0]['page'], x[0]['span_start']))
                shown = []
                for f in (a, b):
                    n, line = line_of(texts[f['page']], f['span_start'])
                    shown.append(f'[line {n + 1}] {line}')
                out.append({'packet': packet, 'kind': a['kind'], 'name': a['value'].get('name') or a['source_text'], 'page_a': a['page'], 'page_b': b['page'],
                            'printed_a': shown[0], 'printed_b': shown[1], 'date_used_a': a['date'], 'date_source_a': source(a, texts[a['page']]),
                            'date_used_b': b['date'], 'date_source_b': source(b, texts[b['page']]), 'key_a': describe(ra), 'key_b': describe(rb),
                            'key_rows_same_name_on_page_a': same_name_rows(rows, a['page'], ra), 'key_rows_same_name_on_page_b': same_name_rows(rows, b['page'], rb),
                            'why_the_key_calls_it_wrong': why, 'status': 'accepted' if 'accepted' in (a['status'], b['status']) else 'waiting for review',
                            'my_verdict': '', 'note': ''})
    out.sort(key=lambda r: (r['packet'], r['page_a'], r['page_b'], r['name']))
    for n, r in enumerate(out, 1):
        r['pair'] = n
    path = paths.get('dev_ood', 'spot_check', 'p2_merge_check.csv')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(out)
    print(f'{len(out)} rows written to {path}')


if __name__ == '__main__':
    main()
