"""Phase 3 item 2 (session B): marks S1-S4 and S10 of the condition status reader, from a finished run folder. Counts only; never a page text. Dev and own sets: NOT BLIND.

    .venv\\Scripts\\python.exe tools\\ood\\status_score.py <run folder>

S1  own clean history conditions (the gold rows with context 'history'): the ones given resolved, inactive, remission, relapse or recurrence
S2  every own clean / spliced / fax condition mention: a non-active status written
S3/S4  dev (the status key of tools/ood/status_key.py): the status written beside the source status, and how many keyed conditions got any (the tie rate)
S10 regression chart: condition mentions given a status
Layout note (owner, 2026-12-22): dev conditions printed with 'date - Status' on the line ABOVE the name: how many, and what the reader does there (reported, not tuned to)."""
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, HERE)
import fact_rules as R
import paths
import status

J = lambda p: json.load(open(p, encoding='utf-8'))
NON_ACTIVE = {'resolved', 'inactive', 'remission', 'relapse', 'recurrence'}
WORD = re.compile(r'(?<![A-Za-z])(active|current|ongoing|inactive|resolved|cured|healed|remission|recurrence|recurrent|relapse)(?![A-Za-z])', re.I)


def packets(run, kind):
    for f in sorted(glob.glob(os.path.join(run, kind, '*', 'run.json'))):
        folder = os.path.dirname(f)
        yield folder, J(f)


def keys(name):
    """The name as the page prints it: the kind in brackets ("(disorder)") is the source record's, and the pipeline's name may leave it out."""
    return {R.name_key(name, 'condition'), R.name_key(re.sub(r'\s*\([a-z ]+\)\s*$', '', name or ''), 'condition')}


def own(run, kind):
    c = collections.Counter()
    hist = collections.Counter()
    for folder, rec in packets(run, kind):
        facts = [x for x in J(os.path.join(folder, 'facts.json')) if x['kind'] == 'condition']
        for x in facts:
            c['conditions'] += 1
            s = x['value'].get('status')
            c['with status'] += bool(s)
            c['non-active status'] += s in NON_ACTIVE
            c[f'status {s}'] += bool(s)
        gold_path = os.path.join(os.path.dirname(rec['source']), 'gold_facts.json')
        if kind == 'own_clean' and os.path.exists(gold_path):
            gold = [g for g in J(gold_path)['facts'] if g['kind'] == 'condition' and g['context'] == 'history']
            for g in gold:
                names = {R.name_key(n, 'condition') for n in [g['name'], g.get('printed')] + g.get('alt_names', []) if n}
                hit = [x for x in facts if x['page'] in g['pages'] and R.name_key(x['value'].get('name') or x['source_text'], 'condition') in names]
                hist['gold history conditions'] += 1
                hist['matched to a mention'] += bool(hit)
                hist['given a non-active status'] += any(x['value'].get('status') in NON_ACTIVE for x in hit)
                hist['given any status'] += any(x['value'].get('status') for x in hit)
    return c, hist


def dev(run):
    key = J(paths.get('dev_ood', 'status_key.json'))['rows']
    codes_of = {}
    for folder in glob.glob(paths.get('dev_ood', 'packets', 'packet_*')):
        for g in J(os.path.join(folder, 'gold_facts_v2.json'))['facts']:
            codes_of[g['id']] = g.get('codes') or []
    out = collections.Counter()
    pairs = collections.Counter()
    layout = collections.Counter()
    for folder, rec in packets(run, 'dev'):
        packet = os.path.basename(os.path.dirname(rec['source'])) if 'packet_' in rec['source'] else None
        facts = [x for x in J(os.path.join(folder, 'facts.json')) if x['kind'] == 'condition' and x['context'] == 'affirmed']
        pages = {p['page']: p['text'] for p in J(os.path.join(folder, 'extract_pages.json'))}
        for gid, row in key.items():
            if row['packet'] != packet:
                continue
            names = keys(row['name'])
            hit = [x for x in facts if x['page'] in row['pages'] and (not x['date'] or not row['date'] or x['date'] == row['date'])
                   and (keys(x['value'].get('name') or x['source_text']) & names or (x['code'] and ['SNOMED', x['code']] in codes_of.get(gid, [])))]
            if not hit:
                out['keyed conditions with no matching mention'] += 1
                continue
            out['keyed conditions matched'] += 1
            written = sorted({x['value'].get('status') for x in hit if x['value'].get('status')})
            if not written:
                out['  no status written'] += 1
                x = hit[0]
                text = pages[x['page']]
                ls = text.rfind('\n', 0, x['span_start']) + 1
                above = text[:ls].split('\n')[-1] if ls else ''
                below = text[text.find('\n', x['span_end']) + 1:].split('\n')[0] if text.find('\n', x['span_end']) >= 0 else ''
                a, b = WORD.search(above), WORD.match(below.strip())
                if a or b:
                    layout['no status written, a status word on the line above or starting the line below'] += 1
                    word = (a or b).group(1).lower()
                    word = {'current': 'active', 'ongoing': 'active', 'cured': 'resolved', 'healed': 'resolved', 'recurrent': 'recurrence'}.get(word, word)
                    layout[f'  that word agrees with the source status ({row["status"]})' if word == row['status'] else f'  that word differs from the source status ({row["status"]}): {word}'] += 1
                continue
            out['  a status written'] += 1
            pairs[row['status'], ' / '.join(written)] += 1
    return out, pairs, layout


MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')


def date_forms(iso):
    y, m, d = iso.split('-')
    return {iso, f'{MONTHS[int(m) - 1]} {int(d)}, {y}', f'{MONTHS[int(m) - 1]} {int(d)},{y}', f'{MONTHS[int(m) - 1]} {int(d):02d}, {y}'}


def dev_direct(run):
    """S3/S4 without the pipeline's own recall: the reader applied at every printed place of a keyed condition's name on its pages (the place with the row's date on
    its line or the line above or below, else every place). Not the pipeline's mentions: this asks whether the status reader ties the word the page prints."""
    key = J(paths.get('dev_ood', 'status_key.json'))['rows']
    out, pairs, layout = collections.Counter(), collections.Counter(), collections.Counter()
    for folder, rec in packets(run, 'dev'):
        packet = os.path.basename(os.path.dirname(rec['source']))
        pages = {p['page']: p['text'] for p in J(os.path.join(folder, 'extract_pages.json'))}
        for gid, row in key.items():
            if row['packet'] != packet:
                continue
            base = re.sub(r'\s*\([a-z ]+\)\s*$', '', row['name'])
            places = []
            for pg in row['pages']:
                text = pages.get(pg, '')
                for m in re.finditer(r'(?<![A-Za-z0-9])' + re.escape(base) + r'(?![A-Za-z0-9])', text, re.I):
                    lines = text.split('\n')
                    at = text[:m.start()].count('\n')
                    near = ' '.join(lines[max(0, at - 1):at + 2]).lower()
                    places.append((pg, m.start(), m.end(), bool(row['date']) and any(f in near for f in date_forms(row['date']))))
            if not places:
                out['name not found printed on its pages'] += 1
                continue
            use = [p for p in places if p[3]] or places
            out['keyed conditions printed'] += 1
            out['  printed with its date beside it'] += any(p[3] for p in places)
            got = sorted({st for pg, a, b, _ in use for st in [status.read_at(pages[pg], a, b)[0]] if st})
            if not got:
                out['  no status tied'] += 1
                for pg, a, b, _ in use[:1]:
                    text = pages[pg]
                    ls = text.rfind('\n', 0, a) + 1
                    above = text[:ls].split('\n')[-1] if ls else ''
                    nl = text.find('\n', b)
                    below = text[nl + 1:].split('\n')[0] if nl >= 0 else ''
                    w = WORD.search(above) or WORD.match(below.strip())
                    if w:
                        word = {'current': 'active', 'ongoing': 'active', 'cured': 'resolved', 'healed': 'resolved', 'recurrent': 'recurrence'}.get(w.group(1).lower(), w.group(1).lower())
                        layout['no status tied, and a status word is on the line above or starts the line below'] += 1
                        layout['  that word agrees with the source status' if word == row['status'] else '  that word differs from the source status'] += 1
                    else:
                        layout['no status tied, no status word on the line above or below'] += 1
                continue
            out['  a status tied'] += 1
            pairs[row['status'], ' / '.join(got)] += 1
    return out, pairs, layout


def main():
    run = sys.argv[1]
    for kind in ('own_clean', 'spliced', 'fax'):
        c, h = own(run, kind)
        print(f'{kind}: {dict(c)}')
        if h:
            print(f'  history conditions (S1): {dict(h)}')
    out, pairs, layout = dev(run)
    print('dev (S3, S4):', dict(out))
    for (src, got), n in sorted(pairs.items()):
        print(f'  source {src:9s} written {got:10s} {n}')
    print('dev layout "status on the line above / below" (owner note 4):', dict(layout))
    out, pairs, layout = dev_direct(run)
    print('dev, the reader at every printed place of a keyed name (S3, S4, direct):', dict(out))
    for (src, got), n in sorted(pairs.items()):
        print(f'  source {src:9s} written {got:18s} {n}')
    print('  what is left when no status is tied (owner note 4):', dict(layout))
    n = collections.Counter()
    for folder, rec in packets(run, 'whit'):
        for x in J(os.path.join(folder, 'facts.json')):
            if x['kind'] == 'condition':
                n['conditions'] += 1
                n['given a status'] += bool(x['value'].get('status'))
    print('regression chart (S10, counts only):', dict(n))


if __name__ == '__main__':
    main()
