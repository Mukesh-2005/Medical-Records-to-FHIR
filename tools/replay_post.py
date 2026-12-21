"""Run everything AFTER text extraction again on a finished run folder, without OCR, the page models or the extractor:

    .venv\\Scripts\\python.exe tools\\replay_post.py <old run folder> <new run folder> [--set dev ...]

For each packet it reads the saved page records, documents and facts, puts the facts back to what Stage 3 left them (no code, no identity
mark, no status) and runs Stage 4, the identity check, review, conflicts and merging, FHIR, the store and the review queue, as src/run.py
does. It is exact only while Stages 1 to 3 are unchanged since the old run. The new folder has the same layout, so scripts\\run_validate.cmd
works on it. Counts only are printed."""
import argparse
import glob
import os
import shutil
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import identity
import s4_code
import s5_fhir
import s6_store
import s7_review
from records import Fact, inside, read_json, write_json
import run as R

KEPT = ('documents.json', 'content.json', 'extract_pages.json', 'rejected_facts.json', 'ocr_pages.json')
ADDED_MARKS = ('identity_conflict', 'identity_unresolved', 'merged_undated', 'date_unheaded')     # set after Stage 3


def saved_facts(folder):
    """Every fact Stage 3 found (the quarantined ones too), in the order of their ids, as before Stage 4."""
    rows = read_json(os.path.join(folder, 'facts.json')) + read_json(os.path.join(folder, 'quarantine.json'))['facts']
    facts = []
    for row in sorted(rows, key=lambda r: (r['page'], r['span_start'], r['fact_id'])):
        f = Fact(**{k: v for k, v in row.items() if k in Fact.__dataclass_fields__})
        f.marks = [m for m in f.marks if m not in ADDED_MARKS]
        f.status, f.review_reasons, f.fhir_target = 'review', [], None
        for name in ('merge_id', 'conflicts'):
            if name in Fact.__dataclass_fields__:
                setattr(f, name, None if name == 'merge_id' else [])
        facts.append(f)
    return facts


def replay(old, new, code):
    os.makedirs(new, exist_ok=True)
    for name in KEPT:
        if os.path.exists(os.path.join(old, name)):
            shutil.copyfile(os.path.join(old, name), os.path.join(new, name))
    record = read_json(os.path.join(old, 'run.json'))
    packet_id = record['packet_id']
    record.update(code=code, replayed_from=os.path.abspath(old), failures=[])
    record.pop('validation', None)
    at = lambda name: os.path.join(new, name)
    pages = read_json(os.path.join(old, 'pages.json'))
    documents = read_json(os.path.join(old, 'documents.json'))
    extract_pages = read_json(os.path.join(old, 'extract_pages.json'))
    facts = s4_code.run(saved_facts(old))
    facts, held, who = identity.apply(packet_id, facts, pages, extract_pages, documents)
    in_bundle = [d for d in documents if who['documents'].get(d['doc_id']) != 'quarantined']
    processed_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    s7_review.triage(packet_id, facts, pages, extract_pages, processed_at)
    bundle, waiting = R.finish(packet_id, facts, pages, in_bundle, who, record, at, processed_at, code, extract_pages)
    write_json(at('pages.json'), pages)
    write_json(at('facts.json'), [vars(f) for f in facts])
    write_json(at('quarantine.json'), dict(pages=[dict(page=pg, doc_id=next((p['doc_id'] for p in pages if p['page'] == pg), None), reason=who['reason'].get(pg))
                                                  for pg, v in sorted(who['verdict'].items()) if v == 'quarantined'],
                                           facts=[vars(f) for f in held]))
    write_json(at('identity.json'), R.identity_record(who))
    for name, built in (('bundle.json', bundle), ('review_bundle.json', waiting)):
        with open(at(name), 'w', encoding='utf-8') as f:
            f.write(s5_fhir.dumps(built, indent=1))
    record['query_rows'] = s6_store.run(at('record.db'), packet_id, pages, in_bundle, facts, bundle, extract_pages, waiting)
    record['review_queue'] = s7_review.write_queue(at('review_queue.csv'), facts)
    write_json(at('run.json'), record)
    return len(facts), len(held)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', nargs='+', default=['dev', 'own_clean', 'spliced', 'whit', 'fax'])
    a = ap.parse_args()
    R.check_places([a.old], a.new)
    if inside(a.old, R.SEALED) or os.path.realpath(a.old) == os.path.realpath(a.new):
        sys.exit('REFUSED: not this folder')
    code = R.code_version()
    for kind in a.set:
        packets = facts = held = 0
        for path in sorted(glob.glob(os.path.join(a.old, kind, '*', 'run.json'))):
            old = os.path.dirname(path)
            f, h = replay(old, os.path.join(a.new, kind, os.path.basename(old)), code)
            packets, facts, held = packets + 1, facts + f, held + h
        print(f'{kind}: {packets} packets, {facts} facts, {held} held in quarantine', flush=True)


if __name__ == '__main__':
    main()
