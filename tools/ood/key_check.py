"""Checks of the fixed dev answer key that need no hand work (docs/gold_builder_design.md, pass marks 1 and 3). Dev and own only;
never sealed or blind. It scores nothing: mark 1 looks only at the 19 hand-checked pairs.

    .venv\\Scripts\\python.exe tools\\ood\\key_check.py <run folder the 19 pairs came from>

Mark 1: for each of the 19 pairs the old key called wrong (and the owner called SAME), both mentions match rows of one record in the
new key (gold_facts_v2.json). Mark 3: every own-bundle key rebuilt into a temporary folder equals the stored one. Also: rebuilding the
dev key with the source records in reverse order gives the same key."""
import collections
import csv
import glob
import itertools
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, HERE)
import gold_build as GB
import paths
import score_policy as S

NEW = 'gold_facts_v2.json'
J = S.J


def wrong_pairs(run):
    """The pairs of P2 the OLD key calls wrong, in the order of the hand-check sheet: [(packet, fact a, fact b)]."""
    out = []
    for folder in sorted(glob.glob(os.path.join(run, 'dev', '*'))):
        packet = S.packet_of(folder, 'dev')
        rows, _ = S.key_rows('dev', packet)
        groups = collections.defaultdict(list)
        for f in J(os.path.join(folder, 'facts.json')):
            if f['merge_id']:
                groups[f['merge_id']].append(f)
        for group in groups.values():
            for a, b in itertools.combinations(group, 2):
                ra, rb = S.match(a, rows), S.match(b, rows)
                if not ra or not rb or S.record_of(a, ra) == S.record_of(b, rb):
                    continue
                if (str(ra['value']), S.R.unit_key(ra['unit']), ra['date']) == (str(rb['value']), S.R.unit_key(rb['unit']), rb['date']):
                    continue
                a2, b2 = sorted((a, b), key=lambda f: (f['page'], f['span_start']))
                out.append((packet, a2, b2))
    out.sort(key=lambda p: (p[0], p[1]['page'], p[2]['page'], p[1]['value'].get('name') or p[1]['source_text']))
    return out


def mark_1(run):
    with open(paths.get('dev_ood', 'spot_check', 'p2_merge_check.csv'), encoding='utf-8-sig', newline='') as fh:
        sheet = list(csv.DictReader(fh))
    pairs = wrong_pairs(run)
    same = [(p, a['page'], b['page']) for p, a, b in pairs] == [(r['packet'], int(r['page_a']), int(r['page_b'])) for r in sheet]
    print(f'mark 1: {len(pairs)} pairs rebuilt, {len(sheet)} rows in the sheet, same pairs in the same order: {same}')
    agree = 0
    for n, ((packet, a, b), verdict) in enumerate(zip(pairs, sheet), 1):
        rows, _ = S.key_rows('dev', packet, NEW)
        ra, rb = S.match(a, rows), S.match(b, rows)
        one = bool(ra and rb) and S.record_of(a, ra) == S.record_of(b, rb)
        ok = one == (verdict['my_verdict'] == 'SAME')
        agree += ok
        if not ok:
            print(f"  pair {n} disagrees: {packet} pages {a['page']}, {b['page']} | key dates {ra and ra['date']}, {rb and rb['date']} | verdict {verdict['my_verdict']}")
    undated = sum(1 for packet, a, b in pairs for f in (a, b) if (S.match(f, S.key_rows('dev', packet, NEW)[0]) or {}).get('date') is None)
    print(f'mark 1: the new key agrees with {agree} of {len(sheet)} verdicts (mentions matched to a row with no date: {undated} of {2 * len(pairs)})')


def mark_3():
    same = differ = 0
    with tempfile.TemporaryDirectory() as temp:
        for folder in sorted(glob.glob(paths.get('own_packets', '*', 'packet_*'))):
            stored, key = os.path.join(folder, 'gold_facts.json'), os.path.join(folder, 'answer_key.json')
            if not os.path.isfile(stored) or not os.path.isfile(key):
                continue
            old, key = J(stored), J(key)
            found = glob.glob(os.path.join(ROOT, 'bundles', '*', key['source_bundle'] + '.truth.json'))
            mixed = [p for p in found if os.path.basename(os.path.dirname(p)) == 'mixed'] or found
            rows, skipped = GB.own_gold(J(mixed[0]))
            for k, r in enumerate(rows, 1):
                r['id'] = f'{key["packet"]}-g{k:05d}'
            path = os.path.join(temp, f'{same + differ}.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(dict(packet=key['packet'], facts=rows, unfound=[], foreign=[], excluded=dict(skipped)), fh, indent=1)
            if J(path) == old:
                same += 1
            else:
                differ += 1
    print(f'mark 3: own-bundle keys rebuilt and identical: {same}, different: {differ}')


def order_and_counts():
    """The dev key built again with the source records reversed, and what the new key holds beside the old."""
    pool = paths.get('dev_ood', 'pool')
    real = GB.fhir_candidates
    identical, totals = 0, collections.Counter()
    for folder in sorted(glob.glob(paths.get('dev_ood', 'packets', 'packet_*'))):
        stored = J(os.path.join(folder, NEW))
        key = J(os.path.join(folder, 'answer_key.json'))
        GB.fhir_candidates = lambda bundle: list(reversed(real(bundle)))
        again = GB.build_packet_gold(key, pool, paths.get('external_raw'))
        GB.fhir_candidates = real
        strip = lambda g: sorted((f['doc'], f['kind'], f['name'], str(f['value']), str(f['date']), tuple(f['pages'])) for f in g['facts'])
        identical += strip(again) == strip(stored)
        for name, gold in (('old', J(os.path.join(folder, 'gold_facts.json'))), ('new', stored)):
            totals.update((name, r['kind']) for r in gold['facts'])
            totals[name, 'no date'] += sum(not r['date'] for r in gold['facts'])
        totals['unmatched'] += len(stored['printed_not_in_source'])
        totals['unclear'] += len(stored['date_unclear'])
    print(f'records in reverse order: {identical} of 6 dev keys identical')
    print('dev key rows, old -> new: ' + ', '.join(f"{k} {totals['old', k]} -> {totals['new', k]}" for k in (*GB.R.KINDS, 'no date')))
    print(f"new key: printed names whose date no record holds {totals['unmatched']}, with a date the layout cannot tell {totals['unclear']}")


def main():
    run = sys.argv[1]
    sealed = paths.get('sealed_test')
    if os.path.realpath(run).lower().startswith(os.path.realpath(sealed).lower()):
        sys.exit('REFUSED')
    mark_1(run)
    mark_3()
    order_and_counts()


if __name__ == '__main__':
    main()
