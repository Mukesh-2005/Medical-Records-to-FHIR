"""Phase 2 Step 2.4 (I51): small recheck CSV for the condition/procedure mention rule (owner's request, 2026-12-10).

    python tools/ood/recheck_mentions.py --packets <dev packets> --pool <dev pool> --out <csv outside the repo> --seed <n>

Rows (the same nine columns as the other spot checks; the first column says what is checked):
  prose kept     3 dated procedures that stay in the gold although the page prints only the bare name (no bracket tag), inside a prose
                 sentence of a notes document: does the sentence state the fact?
  header dropped 2 procedures the rule dropped because the name only sits in a document title/header line: is it only a title?
Contains fact text from dev packets: keep the file outside the repo. Prints counts only.
"""
import argparse
import csv
import glob
import json
import os
import random
import re
import sys

import fact_rules as R
import gold_build as GB


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--pool', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--seed', type=int, required=True)
    a = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.abspath(a.out).lower().startswith(repo.lower()):
        sys.exit('STOPPED: the CSV holds dev fact text and must be written outside the repository')
    pool = {d['id']: d for d in json.load(open(os.path.join(a.pool, 'pool.json'), encoding='utf-8'))['documents']}
    prose, header = [], []
    for folder in sorted(glob.glob(os.path.join(a.packets, 'packet_*'))):
        gold = json.load(open(os.path.join(folder, 'gold_facts.json'), encoding='utf-8'))
        key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
        docs = {d['doc']: d for d in key['documents']}
        header += [dict(r, packet=gold['packet']) for r in gold['mention_dropped'] if r['kind'] == 'procedure' and r['reason'] == 'title/header line']
        for r in gold['facts']:
            if r['kind'] != 'procedure' or r['origin'] != 'benchmark_a' or not r['date'] or not r['pages']:
                continue
            d = docs[r['doc']]
            if pool[d['pool_doc']]['category'] != 'notes':
                continue
            pages = dict(zip(d['pages'], GB.pool_text(a.pool, pool[d['pool_doc']])))
            full = re.sub(r'\s+', ' ', r['name'].strip().lower())
            texts = [re.sub(r'\s+', ' ', pages[p].lower()) for p in r['pages']]
            if not any(GB._spans(t, full) for t in texts):                 # printed only as a bare name: the layout in question
                prose.append(dict(r, packet=gold['packet']))
    rng = random.Random(a.seed)
    rng.shuffle(prose)
    rng.shuffle(header)
    chosen = [('prose kept', r) for r in prose[:3]] + [('header dropped', r) for r in header[:2]]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['status', 'packet', 'page', 'kind', 'name', 'value', 'unit', 'date', 'your_verdict'])
        for status, r in chosen:
            w.writerow([status, r['packet'], r['pages'][0], r['kind'], r['name'], '', '', r.get('date') or '', ''])
    print(f"{len(chosen)} rows written: prose kept {len(prose[:3])} (of {len(prose)} bare-name notes facts), header dropped {len(header[:2])} (of {len(header)})")


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
