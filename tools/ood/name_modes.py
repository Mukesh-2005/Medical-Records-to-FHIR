"""Phase 3 item 3: what do the two reader changes do, one at a time? COUNTS ONLY, read-only, no page text printed.

    python tools/ood/name_modes.py <run folder of one set> [--packets <folder with answer keys> --kind dev|spliced] [--right-packets]

Reads the saved page texts of the run (extract_pages.json, pages.json), runs identity.analyse four times:
    today     BOUNDARY off, SHAPES off      (must equal the verdicts saved in the run: the check on this tool)
    boundary  the name ends at the next label
    shape     wider name shapes (initials, "LAST, FIRST", accents, particles; titles and diagnosis phrases never a patient)
    both      the reader as built
and prints, per mode: packets with a name read on an ok page (B4); pages that print a name; verdict changes against today; right pages that become quarantined or in
conflict (B2: uses the answer keys of dev / spliced, or --right-packets: every page of the packet is right); wrong pages quarantined (B3); packets whose reference changed;
accepted facts (facts.json of the run) on pages that newly have the mark identity_conflict, or in a packet that newly has an unresolved patient (B5 proxy)."""
import argparse
import collections
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'src'))
import identity as I

MODES = (('today', False, False), ('boundary', True, False), ('shape', False, True), ('both', True, True))


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def wrong_pages(packets, kind):
    out = {}
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        d = os.path.join(packets, name)
        fp = hashlib.sha256(open(os.path.join(d, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        out[fp] = set(load(os.path.join(d, 'answer_key.json')).get('wrong_patient_pages', [])) if kind == 'dev' else set(load(os.path.join(d, 'planted.json'))['planted_pages'])
    return out


def rows_of(run):
    pages, extract = load(os.path.join(run, 'pages.json')), load(os.path.join(run, 'extract_pages.json'))
    doc_of = {p['page']: p['doc_id'] for p in pages if p.get('doc_id')}
    return [dict(page=p['page'], doc_id=doc_of[p['page']], text=p['text']) for p in extract if p['page'] in doc_of]


def run_mode(rows, boundary, shapes):
    I.BOUNDARY, I.SHAPES = boundary, shapes
    try:
        res = I.analyse(rows)
        chrome = I.chrome_lines([r['text'] for r in rows])
        named = {r['page'] for r in rows if I.read_identity(I.strip_chrome(r['text'], chrome))['names']}
    finally:
        I.BOUNDARY, I.SHAPES = True, True
    return res, named


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs')
    ap.add_argument('--packets')
    ap.add_argument('--kind', choices=('dev', 'spliced'))
    ap.add_argument('--right-packets', action='store_true')
    a = ap.parse_args()
    wrong = wrong_pages(a.packets, a.kind) if a.packets else {}
    T = {m: collections.Counter() for m, _, _ in MODES}
    for name in sorted(os.listdir(a.runs)):
        run = os.path.join(a.runs, name)
        if not os.path.isfile(os.path.join(run, 'extract_pages.json')):
            continue
        rows = rows_of(run)
        facts = load(os.path.join(run, 'facts.json'))
        saved = {int(k): v for k, v in load(os.path.join(run, 'identity.json'))['verdict'].items()}
        wp = wrong.get(name, set())
        results = {m: run_mode(rows, b, s) for m, b, s in MODES}
        base, base_named = results['today']
        for m, _, _ in MODES:
            res, named = results[m]
            c = T[m]
            c['packets'] += 1
            c['pages'] += len(rows)
            if m == 'today':
                c['today differs from the verdicts saved in the run (must be 0)'] += res['verdict'] != saved
            c['packets with a name read on an ok page'] += any(res['verdict'][p] == 'ok' and p in named for p in res['verdict'])
            c['pages that print a name'] += len(named)
            c['packets with a name read on any page'] += bool(named)
            for p, v in res['verdict'].items():
                if v != base['verdict'][p]:
                    c[f'pages {base["verdict"][p]} -> {v}'] += 1
            c['packets whose reference changed'] += res['reference'] != base['reference']
            if a.packets or a.right_packets:
                right = lambda p: p not in wp
                c['right pages quarantined or in conflict (B2)'] += sum(right(p) and v in ('quarantined', 'conflict') for p, v in res['verdict'].items())
                c['  of which new (not so today)'] += sum(right(p) and v in ('quarantined', 'conflict') and base['verdict'][p] not in ('quarantined', 'conflict') for p, v in res['verdict'].items())
            if a.packets:
                c['wrong pages quarantined (B3)'] += sum(p in wp and v == 'quarantined' for p, v in res['verdict'].items())
                c['wrong pages in a document counted quarantined'] += sum(p in wp and v in ('quarantined',) for p, v in res['verdict'].items())
            acc = [f for f in facts if f['status'] == 'accepted']
            newly = [f for f in acc if (res['verdict'].get(f['page']) == 'conflict' and base['verdict'].get(f['page']) != 'conflict')
                     or (res['reference'] == 'unresolved' and base['reference'] != 'unresolved')]
            c['accepted facts'] += len(acc)
            c['accepted facts newly marked by identity (B5)'] += len(newly)
    for m, _, _ in MODES:
        print(f'--- {m}')
        for k in sorted(T[m]):
            print(f'{k}: {T[m][k]}')


if __name__ == '__main__':
    main()
