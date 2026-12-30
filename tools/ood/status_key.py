"""Phase 3 item 2, session A: the condition-status KEY and the hand-check sheet for mark S5. A MEASURING tool for dev only, not the pipeline:
nothing here is imported by src/, and nothing here may be reused by the status reader of session B (owner's rule for the gold builder, 2026-12-10).

    .venv\\Scripts\\python.exe tools\\ood\\status_key.py key     # writes eval/dev_ood/status_key.json (never over an existing file); prints counts only
    .venv\\Scripts\\python.exe tools\\ood\\status_key.py sheet   # writes eval/dev_ood/spot_check/status_mark_s5.csv (20 rows + 5 spares, seed 1226); never over a file

The key: for every dev gold condition fact (gold_facts_v2.json, a printed condition of a right-patient document), the clinicalStatus of the source record
it comes from. The match is by the fact's codes and date, then by name and date, against the patient's own Condition resources in the benchmark_a FHIR file.
A fact whose records disagree on the status is 'ambiguous' and counts for neither side. The pipeline's output is never read here.

The sheet: 20 printed condition entries drawn from the pages of the right patients' documents, one name from each page, in a shuffled order (like mark 4 of the
answer key). The owner reads the row on the page and says whether the status WORD printed on it agrees with the source status written beside it. The sheet
holds the key and the page's own text, no pipeline output. Dates and printed text carry a prefix ('d:', 't:') so that a spreadsheet does not rewrite them."""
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
import fact_rules as R
import gold_build as GB
import key_check as KC
import paths

SEED, N_ROWS, N_SPARES = 1226, 20, 5
J = lambda p: json.load(open(p, encoding='utf-8'))
LISTED = {'active', 'inactive', 'resolved', 'remission', 'recurrence', 'relapse'}      # the FHIR condition-clinical codes


def shown(date):
    return f'd:{date}' if date else 'd:none'


def packets():
    return sorted(glob.glob(paths.get('dev_ood', 'packets', 'packet_*')))


def source_conditions(bundle):
    """[(name key, date, codes, status, name)] of the patient's own Condition resources (date = the one the gold builder gives: onset, else recorded)."""
    out = []
    for e in bundle['entry']:
        r = e['resource']
        if r['resourceType'] != 'Condition':
            continue
        status = (((r.get('clinicalStatus') or {}).get('coding') or [{}])[0]).get('code')
        name = GB._text(r.get('code'))
        date = (r.get('onsetDateTime') or r.get('recordedDate') or '')[:10] or None
        out.append(dict(key=R.name_key(name, 'condition'), name=name, date=date, status=status, codes=[tuple(c) for c in GB._codes(r.get('code'))]))
    return out


def patients():
    """{packet: {person id: source conditions}} for the right-patient benchmark_a documents of every dev packet."""
    pool = {d['id']: d for d in J(os.path.join(paths.get('dev_ood', 'pool'), 'pool.json'))['documents']}
    raw = paths.get('external_raw')
    out = {}
    for folder in packets():
        packet = os.path.basename(folder)
        for d in J(os.path.join(folder, 'answer_key.json'))['documents']:
            rec = pool[d['pool_doc']]
            if rec['source'] != 'benchmark_a' or d.get('wrong_patient'):
                continue
            person = rec['person'].split(':')[-1]
            path = glob.glob(os.path.join(raw, 'benchmark_a', 'data', 'fhir', 'patients', f'*{person}.json'))[0]
            out.setdefault(packet, {})[person] = source_conditions(J(path))
    return out


def status_of(fact, conditions):
    """('resolved' | 'active' | ..., how) or ('ambiguous', why) or ('unmatched', why) for one gold condition fact."""
    codes = {tuple(c) for c in fact.get('codes') or []}
    by_code = [c for c in conditions if c['date'] == fact['date'] and codes & set(c['codes'])]
    how = 'code+date'
    if not by_code:
        k = R.name_key(fact['name'], 'condition')
        by_code, how = [c for c in conditions if c['date'] == fact['date'] and c['key'] == k], 'name+date'
    if not by_code and not fact['date']:
        k = R.name_key(fact['name'], 'condition')
        by_code, how = [c for c in conditions if c['key'] == k], 'name only'
    if not by_code:
        return 'unmatched', 'no source record with this name and date'
    found = {c['status'] for c in by_code}
    if len(found) > 1:
        return 'ambiguous', 'records disagree: ' + '/'.join(sorted(map(str, found)))
    s = found.pop()
    return (s, how) if s in LISTED else ('unmatched', f'status {s!r} is not a listed code')


def build_key():
    out_path = paths.get('dev_ood', 'status_key.json')
    if os.path.exists(out_path):
        sys.exit(f'STOPPED: {out_path} is already there; it is not written over')
    by_packet, rows = patients(), {}
    for folder in packets():
        packet = os.path.basename(folder)
        people = by_packet.get(packet)
        if not people:
            continue
        conditions = [c for cs in people.values() for c in cs]
        for f in J(os.path.join(folder, KC.NEW))['facts']:
            if f['kind'] != 'condition' or f.get('context') != 'affirmed':
                continue
            status, how = status_of(f, conditions)
            rows[f['id']] = dict(packet=packet, name=f['name'], date=f['date'], pages=f['pages'], status=status, how=how)
    json.dump(dict(note='condition status key from the source FHIR records; dev only; made by tools/ood/status_key.py', rows=rows), open(out_path, 'w', encoding='utf-8'), indent=1)
    return rows


def counts(rows):
    import collections
    c = collections.Counter(r['status'] for r in rows.values())
    print(f'{len(rows)} affirmed gold conditions;', ', '.join(f'{k} {v}' for k, v in sorted(c.items())))
    print('matched by:', dict(collections.Counter(r['how'] for r in rows.values() if r['status'] in LISTED)))
    per = collections.Counter(r['packet'] for r in rows.values())
    print('by packet:', dict(sorted(per.items())))


def sheet():
    out_path = paths.get('dev_ood', 'spot_check', 'status_mark_s5.csv')
    if os.path.exists(out_path):
        sys.exit(f'STOPPED: {out_path} is already there; it is not written over')
    pool_dir = paths.get('dev_ood', 'pool')
    pool = {d['id']: d for d in J(os.path.join(pool_dir, 'pool.json'))['documents']}
    by_packet = patients()
    pages = []
    for folder in packets():
        packet = os.path.basename(folder)
        for d in J(os.path.join(folder, 'answer_key.json'))['documents']:
            rec = pool[d['pool_doc']]
            if rec['source'] != 'benchmark_a' or d.get('wrong_patient'):
                continue
            person = rec['person'].split(':')[-1]
            conditions = by_packet[packet][person]
            cands = GB.fhir_candidates(J(glob.glob(os.path.join(paths.get('external_raw'), 'benchmark_a', 'data', 'fhir', 'patients', f'*{person}.json'))[0]))
            cands = [c for c in cands if c['kind'] == 'condition']
            with pymupdf.open(os.path.join(pool_dir, rec['files']['digital'])) as pdf:
                for number, page in zip(d['pages'], pdf):
                    lines = [(*l['bbox'], re.sub(r'\s+', ' ', ''.join(s['text'] for s in l['spans'])).strip())
                             for b in page.get_text('dict')['blocks'] for l in b.get('lines', [])]
                    lines = [l for l in lines if l[4]]
                    text = ' '.join(l[4] for l in lines).lower()
                    found = [x for x in SK_printed(cands, text) if any(k == 'condition' for k, _ in x[2])]
                    if found:
                        pages.append((packet, number, lines, text, found, conditions, page.rect.width, page.rect.height))
    pages.sort(key=lambda p: (p[0], p[1]))
    rng = random.Random(SEED)
    rng.shuffle(pages)
    out = []
    for packet, number, lines, text, found, conditions, width, height in pages[:N_ROWS + N_SPARES]:
        starts, at = [], 0
        for l in lines:
            starts.append(at)
            at += len(l[4]) + 1
        s, e, who = rng.choice(found)
        line = lines[max(i for i, a in enumerate(starts) if a <= s)]
        level = sorted((l for l in lines if min(l[3], line[3]) - max(l[1], line[1]) >= 0.4 * min(l[3] - l[1], line[3] - line[1])), key=lambda l: l[0])
        names = {n for k, n in who if k == 'condition'}
        recs = sorted({(c['date'] or 'none', c['status']) for c in conditions if R.name_key(c['name'], 'condition') in {R.name_key(n, 'condition') for n in names}})
        side = 'left' if line[0] < width / 3 else 'middle' if line[0] < 2 * width / 3 else 'right'
        out.append(dict(packet=packet, page=number, printed_name='t:' + text[s:e], where_on_page=f'{round(100 * line[1] / height)}% down, {side}',
                        row_on_page='t:' + ' | '.join(l[4] for l in level),
                        source_records='; '.join(f'{shown(d)} {st}' for d, st in recs) or 'NONE',
                        my_verdict='', note=''))
    main_rows, spares = sorted(out[:N_ROWS], key=lambda r: (r['packet'], r['page'])), out[N_ROWS:]
    out = main_rows + spares
    for n, r in enumerate(out, 1):
        r['sample'] = n if n <= N_ROWS else f'spare {n - N_ROWS}'
    cols = ['sample', 'packet', 'page', 'printed_name', 'where_on_page', 'row_on_page', 'source_records', 'my_verdict', 'note']
    with open(out_path, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(out)
    print(f'{len(pages)} pages with a printed condition entry to draw from, seed {SEED}; {len(out)} rows written to {out_path}')


def SK_printed(cands, text):
    import key_sheets as K
    return K.printed_names(cands, text)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else ''
    if what == 'key':
        counts(build_key())
    elif what == 'sheet':
        sheet()
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
