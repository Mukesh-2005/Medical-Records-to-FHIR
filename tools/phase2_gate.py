"""Phase 2 gate check (Step 2.8): counts only, from the output folders of src/run.py. No page text and no fact names are printed.

    python tools/phase2_gate.py --new <runs>\\pipeline_runs_28 [--old <runs>\\pipeline_runs_27c]

--new / --old: a folder holding dev, own_clean and whit, each with one folder per packet (the packet's fingerprint is the folder name).
Checks, per set: every packet ran; the Stage 7 fields are filled; Stage 1 files equal the old run's; no fact changed except its status and
the new fields; where the status moved and why; every resource has a Provenance and every accepted record holds an accepted fact;
the six queries return what the facts say they should.
"""
import argparse
import collections
import glob
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import s6_store

NEW_FIELDS = {'fhir_target', 'ocr_confidence', 'threshold_version', 'processed_at', 'merge_id', 'conflicts'}
MOVE_FIELDS = NEW_FIELDS | {'status', 'review_reasons'}
J = lambda p: json.load(open(p, encoding='utf-8'))


def expected_counts(facts):
    """What each query must return, from facts.json alone."""
    yes = lambda f: f['context'] == 'affirmed' and f.get('merge_id') in (None, f['fact_id'])          # a merged record is one row
    return dict(abnormal_labs=sum(f['kind'] == 'lab' and yes(f) and (f['value'].get('flag') or '') != '' for f in facts),
                medication_list=sum(f['kind'] == 'medication' and yes(f) for f in facts),
                conditions_icd10=sum(f['kind'] == 'condition' and yes(f) for f in facts),
                allergies=sum(f['kind'] == 'allergy' and yes(f) for f in facts),
                review_queue=sum(f['status'] != 'accepted' for f in facts),
                page_facts=sum(f['page'] == 1 for f in facts))


def check_bundle(path, accepted, C):
    b = J(path)
    entries = [e['resource'] for e in b['entry']]
    proofs = [r for r in entries if r['resourceType'] == 'Provenance']
    things = [r for r in entries if r['resourceType'] != 'Provenance']
    targets = {t['reference'] for p in proofs for t in p['target']}
    urls = {e['fullUrl'] for e in b['entry'] if e['resource']['resourceType'] != 'Provenance'}
    C['resources'] += len(things)
    C['resources with a Provenance'] += len(urls & targets)
    for r in things:
        tags = {(t['system'], t['code']) for t in r.get('meta', {}).get('tag', [])}
        if accepted and ('urn:frs:review-status', 'needs-review') in tags:
            C['needs-review resources inside bundle.json'] += 1
    return things


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--new', required=True)
    ap.add_argument('--old')
    a = ap.parse_args()
    total = collections.Counter()
    for kind in ('dev', 'own_clean', 'whit'):
        C, moves, why = collections.Counter(), collections.Counter(), collections.Counter()
        folders = sorted(d for d in glob.glob(os.path.join(a.new, kind, '*')) if os.path.isfile(os.path.join(d, 'run.json')))
        versions = set()
        for d in folders:
            name = os.path.basename(d)
            run = J(os.path.join(d, 'run.json'))
            C['packets'] += 1
            C['facts changed apart from status and new fields'] += 0
            C['packets run without a stage failure'] += not run['failures'] and bool(run['bundle'])
            C['facts rejected on the quote check'] += run.get('facts_rejected', 0)
            facts = J(os.path.join(d, 'facts.json'))
            C['facts'] += len(facts)
            C['accepted'] += sum(f['status'] == 'accepted' for f in facts)
            for f in facts:
                C['fhir_target filled'] += bool(f.get('fhir_target'))
                C['threshold_version filled'] += bool(f.get('threshold_version'))
                C['processed_at filled'] += bool(f.get('processed_at'))
                C['code_candidates present'] += isinstance(f.get('code_candidates'), list)
                versions.add(f.get('threshold_version'))
                ok = (f.get('ocr_confidence') is None) == (f['text_source'] != 'ocr')
                C['ocr_confidence consistent with text_source'] += ok
                C['facts quoting OCR text'] += f['text_source'] == 'ocr'
                C['facts quoting the PDF own text'] += f['text_source'] != 'ocr'
            accepted_things = check_bundle(os.path.join(d, 'bundle.json'), True, C)
            check_bundle(os.path.join(d, 'review_bundle.json'), False, C)
            accepted_ids = {f['fact_id'] for f in facts if f['status'] == 'accepted'}                          # a merged record needs one accepted mention
            C['accepted records with no accepted fact'] += sum(bool(ids) and not ids & accepted_ids for ids in
                                                              ({x['value'] for x in r.get('identifier', []) if x['system'].endswith('fact-id')} for r in accepted_things))
            db = sqlite3.connect(os.path.join(d, 'record.db'))
            want = expected_counts(facts)
            for label, sql in s6_store.queries():
                got = len(db.execute(sql, dict(page=1)).fetchall())
                C['query comparisons'] += 1
                C['query comparisons that differ'] += got != want[label]
            db.close()
            if a.old and os.path.isdir(os.path.join(a.old, kind, name)):
                o = os.path.join(a.old, kind, name)
                C['packets compared with the old run'] += 1
                for part in ('pages.json', 'documents.json'):
                    C[f'{part} identical to the old run'] += J(os.path.join(d, part)) == J(os.path.join(o, part))
                old = {f['fact_id']: f for f in J(os.path.join(o, 'facts.json'))}
                new = {f['fact_id']: f for f in facts}
                C['fact ids identical'] += set(old) == set(new)
                for i in set(old) & set(new):
                    if {k: v for k, v in old[i].items() if k not in MOVE_FIELDS} != {k: v for k, v in new[i].items() if k not in MOVE_FIELDS}:
                        C['facts changed apart from status and new fields'] += 1
                    if old[i]['status'] != new[i]['status']:
                        moves[old[i]['status'] + ' -> ' + new[i]['status'], new[i]['kind']] += 1
                        for r in set(new[i]['review_reasons']) - set(old[i]['review_reasons']):
                            why[r] += 1
        C['threshold versions in use'] = len(versions)
        print(f'\n== {kind}: {len(folders)} packets')
        for k, v in C.items():
            print(f'  {k}: {v}')
        for k, v in sorted(moves.items()):
            print(f'  moved {k[0]} ({k[1]}): {v}')
        for k, v in why.items():
            print(f'  ... new reason on those: {k}: {v}')
        total.update(C)
    print('\n== all sets')
    for k in ('packets', 'packets run without a stage failure', 'facts', 'facts rejected on the quote check', 'fhir_target filled', 'threshold_version filled',
              'processed_at filled', 'code_candidates present', 'ocr_confidence consistent with text_source', 'resources', 'resources with a Provenance',
              'needs-review resources inside bundle.json', 'accepted records with no accepted fact', 'query comparisons', 'query comparisons that differ'):
        print(f'  {k}: {total[k]}')


if __name__ == '__main__':
    main()
