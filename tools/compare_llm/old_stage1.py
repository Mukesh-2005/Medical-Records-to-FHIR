"""What the OLD project's Stage 1 would do with one dev packet. No API: a page its rules cannot name, for which it would ask the model, is
counted and named 'unknown'. The old file is compiled from its own folder and never written. Page numbers and counts only.

    python tools/compare_llm/old_stage1.py --old <old project folder>"""
import argparse
import contextlib
import io
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
import paths
from run_old_stage3 import load_old


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--old', required=True)
    ap.add_argument('--packet', default='packet_02')
    a = ap.parse_args()
    os.environ.setdefault('ANTHROPIC_API_KEY', 'not-set')
    old = load_old(a.old, 'stage1_segmentation')
    asked = []
    old.classify_page_with_llm = lambda text: asked.append(1) or 'unknown'
    folder = paths.get('dev_ood', 'packets', a.packet)
    with contextlib.redirect_stdout(io.StringIO()):
        result = old.segment_pdf(os.path.join(folder, 'packet.pdf'))
    with open(os.path.join(folder, 'answer_key.json'), encoding='utf-8') as f:
        key = json.load(f)
    wrong, blank, copies = set(key['wrong_patient_pages']), set(key['blank_pages']), set(key['duplicate_pages'])
    every = {p['page_num'] for p in result['pages']}
    no_text = {p['page_num'] for p in result['pages'] if p['text_length'] < 50}
    dropped = {}
    for e in result['excluded_pages']:
        dropped.setdefault(e['category'], []).append(e['page_num'])
    kept = every - {n for v in dropped.values() for n in v}
    print(f'pages {len(every)}; kept {len(kept)}; dropped {len(every) - len(kept)}; documents {len(result["documents"])}')
    print(f'pages with fewer than 50 characters of text layer (it cannot read them; it has no OCR): {len(no_text)}: {sorted(no_text)}')
    for category, numbers in sorted(dropped.items()):
        print(f'   dropped as {category}: {numbers}')
    print(f'kept: {sorted(kept)}')
    print(f'pages it would have asked the model to name: {len(asked)}')
    print('against the key:')
    print(f'   real pages lost (not blank, not another patient, not a copy): {len(every - kept - wrong - blank - copies)}: {sorted(every - kept - wrong - blank - copies)}')
    print(f'   other patient\'s pages kept: {sorted(wrong & kept)}  (dropped as another patient: {sorted(wrong & set(dropped.get("wrong_patient", [])))}; dropped only because unread: {sorted(wrong & set(dropped.get("blank", [])))})')
    print(f'   truly blank pages: {sorted(blank)}; copies: {sorted(copies)} (kept: {sorted(copies & kept)})')


if __name__ == '__main__':
    main()
