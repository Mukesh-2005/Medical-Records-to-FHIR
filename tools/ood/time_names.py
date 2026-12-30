"""Phase 4 item 1, change 1: start-up time, time per packet and peak memory of the mention step, from saved page text (no OCR, no PDF).

    set NAME_LISTS=<lists file>        (default: the lists named in paths.json)
    python tools/ood/time_names.py <run folder>          # e.g. data/runs\\pipeline_runs_44, every set found in it

Fresh process: loading the lists and building `Names` is timed alone (start-up), then `mentions.find` is run on every read page of every packet
(the time per packet is the sum over its pages). Peak memory is the process's peak working set (psutil). Counts and seconds only."""
import glob
import json
import os
import statistics
import sys
import time

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
from extractor import blocks
from extractor import mentions
import records


def peak_mb():
    info = psutil.Process().memory_info()
    return round(getattr(info, 'peak_wset', info.rss) / 2 ** 20, 1)


def main():
    root = sys.argv[1]
    lists = mentions.DEFAULT_LISTS
    before_mb = round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    t0 = time.perf_counter()
    names = mentions.Names()
    start = time.perf_counter() - t0
    after_mb = round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    print(f'lists file: {os.path.basename(lists)} ({round(os.path.getsize(lists) / 2 ** 20, 1)} MB); names per list: {{k: len(v) for k, v in names.lists.items()}}'.replace('{k: len(v) for k, v in names.lists.items()}', str({k: len(v) for k, v in names.lists.items()})))
    print(f'start-up: loading the lists and building Names {start:.2f} s; memory before {before_mb} MB, after {after_mb} MB (+{after_mb - before_mb:.1f})')
    per_packet, pages_n, facts_n = [], 0, 0
    for run in sorted(glob.glob(os.path.join(root, '*', '*', 'extract_pages.json'))):
        folder = os.path.dirname(run)
        pages = json.load(open(run, encoding='utf-8'))
        facts = json.load(open(os.path.join(folder, 'facts.json'), encoding='utf-8')) + json.load(open(os.path.join(folder, 'quarantine.json'), encoding='utf-8'))['facts']
        taken = {}
        for f in facts:
            if not str(f.get('extraction_method', '')).startswith('mention:'):
                taken.setdefault(f['page'], []).append((f['span_start'], f['span_end'], f['kind']))
        spent = 0.0
        for p in pages:
            if p['doc_id'] is None or not records.is_read(p['fate']):
                continue
            t = time.perf_counter()
            specs, _, _ = mentions.find(p['text'], names, p['blocks'], p.get('breaks', ()), taken=taken.get(p['page'], []))
            spent += time.perf_counter() - t
            pages_n += 1
            facts_n += len(specs)
        per_packet.append(spent)
    print(f'mention step on {len(per_packet)} packets, {pages_n} pages, {facts_n} mention facts: total {sum(per_packet):.1f} s; per packet mean {statistics.mean(per_packet):.2f} s, median {statistics.median(per_packet):.2f} s, max {max(per_packet):.2f} s')
    print(f'peak memory of the process (working set): {peak_mb()} MB')


if __name__ == '__main__':
    main()
