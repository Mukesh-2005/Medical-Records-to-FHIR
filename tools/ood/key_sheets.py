"""Hand-check sheets for pass marks 2 and 4 of the fixed dev answer key (docs/gold_builder_design.md). Dev only; never sealed or blind.
The sheets hold the key and the page's own text, no pipeline output. An existing sheet is never written over.

    .venv\\Scripts\\python.exe tools\\ood\\key_sheets.py <run folder the 19 hand-checked pairs came from>

Mark 2: 40 key rows (row and page) drawn from the new key with seed 1224; the rows of the 19 pairs are left out (the run folder is
read only to know which rows those are). Mark 4: 20 printed entries and 5 spares with seed 1225: the pages of the right patient's
documents that print a source record's name, in a shuffled order, one printed name from each. A spare takes the place of a drawn name
that turns out not to be an entry (a heading, running text, a chart label), in the order drawn."""
import csv
import glob
import json
import os
import random
import re
import sys

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, HERE)
import gold_build as GB
import key_check as KC
import paths
import score_policy as S

def _seed(name):
    value = os.environ.get(name)
    if value is None:
        raise SystemExit(f'set {name} (the seed of the hand-check sample; the author\'s values are in the records)')
    return int(value)


SEED_ROWS, SEED_ENTRIES = _seed('KEY_SHEET_SEED_ROWS'), _seed('KEY_SHEET_SEED_ENTRIES')
N_ROWS, N_ENTRIES, N_SPARES = 40, 20, 5
J = S.J


def packets():
    return sorted(glob.glob(paths.get('dev_ood', 'packets', 'packet_*')))


def shown(date):
    return f'd:{date}' if date else 'd:none'          # a prefix, so that a spreadsheet does not rewrite the date


def write(name, rows, columns):
    path = paths.get('dev_ood', 'spot_check', name)
    if os.path.exists(path):
        sys.exit(f'STOPPED: {path} is already there; it is not written over')
    with open(path, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} rows written to {path}')


def rows_sheet(run):
    left_out = set()
    for packet, a, b in KC.wrong_pairs(run):
        rows, _ = S.key_rows('dev', packet, KC.NEW)
        for f in (a, b):
            r = S.match(f, rows)
            if r:
                left_out.add((packet, r['record']))
    population = []
    for folder in packets():
        packet = os.path.basename(folder)
        for f in J(os.path.join(folder, KC.NEW))['facts']:
            record = (f['kind'], S.R.name_key(f['name'], f['kind']), str(f.get('value')), str(f.get('unit')), str(f.get('date')))
            population += [(packet, page, f) for page in f['pages'] if (packet, record) not in left_out]
    population.sort(key=lambda x: (x[0], x[1], x[2]['kind'], x[2]['name'], str(x[2]['value']), str(x[2]['date'])))
    drawn = random.Random(SEED_ROWS).sample(population, N_ROWS)
    drawn.sort(key=lambda x: (x[0], x[1], x[2]['kind'], x[2]['name']))
    print(f'mark 2: {len(population)} (row, page) entries to draw from, seed {SEED_ROWS}')
    write('key_mark2_rows.csv', [dict(sample=n, packet=p, page=page, kind=f['kind'], name=f['name'], value=f['value'] or '', unit=f['unit'] or '',
                                      date=shown(f['date']), my_verdict='', note='') for n, (p, page, f) in enumerate(drawn, 1)],
          ['sample', 'packet', 'page', 'kind', 'name', 'value', 'unit', 'date', 'my_verdict', 'note'])


def printed_names(candidates, text):
    """[(start, end, {(kind, record name)})]: the record names printed in the page text that the key's own counting rules keep."""
    phrases = {}
    for c in candidates:
        for n in [c['name'], *c.get('aliases', [])]:
            phrases.setdefault((c['kind'], GB._tag_free(n)), set()).add(GB._tag_free(c['name']))
    hits = [(s, e, kind, phrase) for (kind, phrase) in phrases if phrase for s, e in GB._spans(text, phrase)]
    out = {}
    for s, e, kind, phrase in sorted(hits):
        if any(k == kind and a <= s and e <= b and b - a > e - s for a, b, k, _ in hits):
            continue
        if kind in ('condition', 'procedure') and GB.mention_role(text, s, e) != 'entry':
            continue
        if kind == 'allergy' and GB.allergy_role(text, s, e) != 'entry':
            continue
        out.setdefault((s, e), set()).update((kind, name) for name in phrases[kind, phrase])
    return [(s, e, who) for (s, e), who in sorted(out.items())]


def entry_sheet():
    pool_dir, raw = paths.get('dev_ood', 'pool'), paths.get('external_raw')
    pool = {d['id']: d for d in J(os.path.join(pool_dir, 'pool.json'))['documents']}
    candidates, pages = {}, []
    for folder in packets():
        packet = os.path.basename(folder)
        for d in J(os.path.join(folder, 'answer_key.json'))['documents']:
            rec = pool[d['pool_doc']]
            if rec['source'] != 'benchmark_a' or d.get('wrong_patient'):
                continue
            person = rec['person'].split(':')[-1]
            if person not in candidates:
                path = glob.glob(os.path.join(raw, 'benchmark_a', 'data', 'fhir', 'patients', f'*{person}.json'))[0]
                candidates[person] = GB.fhir_candidates(J(path))
            with pymupdf.open(os.path.join(pool_dir, rec['files']['digital'])) as pdf:
                for number, page in zip(d['pages'], pdf):
                    lines = [(*l['bbox'], re.sub(r'\s+', ' ', ''.join(s['text'] for s in l['spans'])).strip())
                             for b in page.get_text('dict')['blocks'] for l in b.get('lines', [])]
                    lines = [l for l in lines if l[4]]
                    text = ' '.join(l[4] for l in lines).lower()
                    found = printed_names(candidates[person], text)
                    if found:
                        pages.append((packet, number, lines, text, found, page.rect.width, page.rect.height))
    pages.sort(key=lambda p: (p[0], p[1]))
    rng = random.Random(SEED_ENTRIES)
    rng.shuffle(pages)
    out = []
    for packet, number, lines, text, found, width, height in pages[:N_ENTRIES + N_SPARES]:
        starts = []
        at = 0
        for l in lines:
            starts.append(at)
            at += len(l[4]) + 1
        line_at = lambda s: lines[max(i for i, a in enumerate(starts) if a <= s)]
        s, e, who = rng.choice(found)
        word = text[s:e]
        same = sorted((x for x in found if text[x[0]:x[1]] == word), key=lambda x: (line_at(x[0])[1], line_at(x[0])[0], x[0]))
        line = line_at(s)
        level = sorted((l for l in lines if min(l[3], line[3]) - max(l[1], line[1]) >= 0.4 * min(l[3] - l[1], line[3] - line[1])), key=lambda l: l[0])
        side = 'left' if line[0] < width / 3 else 'middle' if line[0] < 2 * width / 3 else 'right'
        gold = J(os.path.join(paths.get('dev_ood', 'packets', packet), KC.NEW))['facts']
        rows = sorted({' '.join(x for x in (str(f['value'] or ''), f['unit'] or '', shown(f['date'])) if x)
                       for f in gold if number in f['pages'] and (f['kind'], GB._tag_free(f['name'])) in who})
        out.append(dict(packet=packet, page=number, printed_name='t:' + word, which=f'{same.index((s, e, who)) + 1} of {len(same)} from the top',
                        where_on_page=f'{round(100 * line[1] / height)}% down, {side}', row_on_page='t:' + ' | '.join(l[4] for l in level),
                        kind=' / '.join(sorted({k for k, _ in who})), key_rows_for_this_name_on_this_page='; '.join(rows) or 'NONE',
                        my_verdict='', note=''))
    main_rows, spares = sorted(out[:N_ENTRIES], key=lambda r: (r['packet'], r['page'])), out[N_ENTRIES:]     # spares keep the drawn order
    out = main_rows + spares
    for n, r in enumerate(out, 1):
        r['sample'] = n if n <= N_ENTRIES else f'spare {n - N_ENTRIES}'
    print(f'mark 4: {len(pages)} pages to draw from, seed {SEED_ENTRIES}')
    write('key_mark4_entries.csv', out, ['sample', 'packet', 'page', 'printed_name', 'which', 'where_on_page', 'row_on_page', 'kind',
                                         'key_rows_for_this_name_on_this_page', 'my_verdict', 'note'])


def main():
    run = sys.argv[1]
    sealed = paths.get('sealed_test')
    if os.path.realpath(run).lower().startswith(os.path.realpath(sealed).lower()):
        sys.exit('REFUSED')
    rows_sheet(run)
    entry_sheet()


if __name__ == '__main__':
    main()
