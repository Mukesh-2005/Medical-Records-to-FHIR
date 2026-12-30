"""Phase 4 item 1, change 2 (cause e, DESIGN ONLY): where are the names printed that a rule of mentions.find blocked? READ-ONLY, counts only.

    python tools/ood/blocked_places_p4.py --packets <folder> --runs <run folder> --gold <key file> --label dev [--private <file outside the repo>]

For every gold condition or procedure row that the pipeline misses with cause e (the name is in the list and a rule blocked it: see miss_causes_p4.py), the page and place
of the blocked candidate are found by the extractor's own tracing, and the PLACE is read from the page text by structure only (never by a name or a tag):
  label line       the name stands after a "Label:" that no section heading recognises
  table cell       the line holds two or more cells (column gaps, tabs, bars)
  list item        nothing but a bullet, a number, a date or a status before the name and at most four words after it, and the line has a bullet or lies under a heading
  whole line       the same, but no bullet and no heading above
  running sentence other words stand before or after the name on its line
The same counts are printed for each blocking rule (rule text and file line), tagged and untagged apart, as rows and different names. Names go to --private."""
import argparse
import collections
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import miss_causes_p4 as M
import fact_rules as R
import match_facts as MF
import s4_code
from extractor import blocks as B
from extractor import mentions


def place_of(page, rec):
    text, breaks = page['text'], page.get('breaks', ())
    start = rec['c']['start']
    off = text.rfind('\n', 0, start) + 1
    end = text.find('\n', start)
    line = text[off:end if end >= 0 else len(text)]
    snap = rec.get('snap') or {}
    cells = list(mentions._cells(line, off, breaks))
    bullet = bool(B.BULLET.match(line))
    feats = ('item' if snap.get('item') else 'not an item') + ', ' + ('dated' if snap.get('dated') else 'no date') + ', ' + ('status' if snap.get('status') else 'no status')
    if snap.get('in_label') and not snap.get('where'):
        return 'label line (a label no heading recognises)', feats
    if len(cells) >= 2:
        return 'table cell', feats
    if snap.get('item'):
        return ('list item (bullet or under a heading)' if (bullet or snap.get('where')) else 'whole line (no bullet, no heading)'), feats
    return 'running sentence', feats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--runs', required=True)
    ap.add_argument('--gold', default='gold_facts_v2.json')
    ap.add_argument('--label', default='')
    ap.add_argument('--private')
    a = ap.parse_args()
    if a.private and os.path.commonpath([os.path.abspath(a.private), ROOT]) == ROOT:
        sys.exit('STOPPED: the private file must lie outside the repository')
    names, ix = mentions.Names(), s4_code.Index()
    rows, priv = [], []
    for n, folder in enumerate(sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json'))), 1):
        P = M.packet_rows(folder, a.runs, a.gold, names, n, ix)
        for g in (g for g in P['gold']['facts'] if g['kind'] in M.KINDS and g.get('context') not in MF.SPECIAL and g['id'] not in P['credit']):
            best = None
            for pg in g['pages']:
                c = M.classify_page(g, pg, P, names, ix)
                if best is None or M.ORDER.index(c[0]) > M.ORDER.index(best[0][0]):
                    best = (c, pg)
            (cause, detail, rule), pg = best
            if cause != 'e' or not rule:
                continue
            vs = M.variants(g)
            text = P['pages'][pg]['text']
            occ = [(k, o) for k in vs for o in M.occurrences(text, k)]
            where, feats = 'not found', ''
            if occ:
                k, (s, e) = occ[0]
                recs = [r for (st, key), r in P['info'].get(pg, {}).items() if r['c']['start'] < e and s < r['c']['name_end'] and r['c']['key'] == k]
                if recs:
                    where, feats = place_of(P['pages'][pg], recs[0])
            tag = 'tagged' if g['id'] in P['tagged'] else 'untagged'
            rows.append(dict(kind=g['kind'], tag=tag, rule=f'{rule[0]} [{rule[1].split(":")[-1]}]', place=where, feats=feats, name=R.name_key(g['name'], g['kind'])))
            priv.append(f"{g['kind']}\t{tag}\t{where}\t{rule[0]}\t{rows[-1]['name']}")
        print(f'  scored {n}', flush=True)
    print(f'\n=== blocked names by rule and place: {a.label} (run {os.path.basename(a.runs.rstrip("/"))}); cause e only; rows / different names; NOT blind ===')
    print(f'cause e rows in all: {len(rows)}')
    for kind in M.KINDS:
        for tag in ('tagged', 'untagged'):
            t = [r for r in rows if r['kind'] == kind and r['tag'] == tag]
            if not t:
                continue
            print(f'\n{kind} {tag}: rows {len(t)}, different names {len({r["name"] for r in t})}')
            by_rule = collections.defaultdict(list)
            for r in t:
                by_rule[r['rule']].append(r)
            for rule, rs in sorted(by_rule.items(), key=lambda x: -len(x[1])):
                print(f'  {rule:105s} rows {len(rs):4d} names {len({r["name"] for r in rs}):4d}')
                by_place = collections.defaultdict(list)
                for r in rs:
                    by_place[r['place']].append(r)
                for pl, ps in sorted(by_place.items(), key=lambda x: -len(x[1])):
                    print(f'        {pl:50s} rows {len(ps):4d} names {len({r["name"] for r in ps}):4d}')
                    for ft, fs in sorted(collections.Counter(r['feats'] for r in ps).items(), key=lambda x: -x[1]):
                        print(f'              line: {ft:40s} rows {fs:4d}')
    if a.private:
        with open(a.private, 'w', encoding='utf-8') as f:
            f.write('\n'.join(priv) + '\n')


if __name__ == '__main__':
    main()
