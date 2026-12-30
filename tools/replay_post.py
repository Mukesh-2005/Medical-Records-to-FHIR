"""Run everything AFTER text extraction again on a finished run folder, without OCR, the page models or the extractor:

    .venv\\Scripts\\python.exe tools\\replay_post.py <old run folder> <new run folder> [--set dev ...]

For each packet it reads the saved page records, documents and facts, puts the facts back to what Stage 3 left them (no code, no identity
mark, no status) and runs Stage 4, the identity check, review, conflicts and merging, FHIR, the store and the review queue, as src/run.py
does. It is exact only while Stages 1 to 3 are unchanged since the old run. The new folder has the same layout, so scripts\\run_validate.cmd
works on it. Counts only are printed.

--restage3: Stage 3's MENTION step (conditions, procedures, allergies, immunizations, drug names without a strength) is found again from the saved page
text with the name lists now in use (NAME_LISTS or paths.json), the context marks (medspaCy) are put on the new mention facts only, fact ids are numbered
again as a real run numbers them, and the rest runs as above. Lab, vital and medicine-with-strength facts stay as saved (they need the page geometry,
which is not kept). Use it when only the name lists or the mention rules changed since the old run (Phase 4 item 1). Checked against a full run: with
the OLD lists it gives the old run back exactly (FAILURES I147).

--redate (Phase 4 item 2, change 2, D1): the lab and vital-sign DATES are found again by running the real row reader (`rows.extract_page`) on the saved page text, once as it was (D1 off) and once
with D1 (the block date, switch CHANGE4_D1). A saved lab or vital fact takes the new date (and loses or keeps its `date_inferred` mark and its confidence as a real run sets them) only when the
reader with D1 off gives back the date the fact has; any other fact is left as saved and counted. Everything else about the lab rows (names, values, units, flags) stays as saved."""
import argparse
import collections
import glob
import os
import shutil
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import identity
import s3_extract
from extractor import blocks
import s4_code
import status
import s5_fhir
import s6_store
import s7_review
from records import Fact, inside, is_read, read_json, write_json
import run as R

REDATE = collections.Counter()
CONFIDENCE_BY_HOW = {'table': 0.9, 'alias': 0.9, 'composite': 0.85, 'repaired': 0.8, 'no unit': 0.6, 'unit not recognised': 0.6}      # as s3_extract.run sets it
KEPT = ('documents.json', 'content.json', 'extract_pages.json', 'rejected_facts.json', 'ocr_pages.json')
ADDED_MARKS = ('identity_conflict', 'identity_unresolved', 'merged_undated', 'date_unheaded')     # set after Stage 3


def saved_facts(folder, creation_order=False):
    """Every fact Stage 3 found (the quarantined ones too), as before Stage 4: in the order of (page, offset, id), or with creation_order in the order of their ids."""
    rows = read_json(os.path.join(folder, 'facts.json')) + read_json(os.path.join(folder, 'quarantine.json'))['facts']
    facts = []
    for row in sorted(rows, key=(lambda r: r['fact_id']) if creation_order else (lambda r: (r['page'], r['span_start'], r['fact_id']))):
        f = Fact(**{k: v for k, v in row.items() if k in Fact.__dataclass_fields__})
        f.marks = [m for m in f.marks if m not in ADDED_MARKS]
        f.status, f.review_reasons, f.fhir_target = 'review', [], None
        for name in ('merge_id', 'conflicts'):
            if name in Fact.__dataclass_fields__:
                setattr(f, name, None if name == 'merge_id' else [])
        facts.append(f)
    return facts


def restage3(packet_id, saved, extract_pages, names, context_marker=None, info=None):
    """Stage 3's mention step again, from the saved page text. `saved`: the packet's facts as Stage 3 left them, in creation order. Every mention fact is
    dropped and found again with `names` (s3_extract.mention_facts, the function the real run uses), put after the page's other facts, closed with the
    same marks (s3_extract.close_facts), quote-checked and given context marks (only the new ones; the others keep theirs), and all ids are numbered
    again over the packet as a real run numbers them. -> (facts, rejected: [dict(fact, reasons)]). `info` (a dict) receives the context step's report."""
    context_marker = context_marker or s3_extract.mark_context
    by_page = {}
    for f in sorted((f for f in saved if not f.extraction_method.startswith('mention:')), key=lambda f: f.fact_id):
        by_page.setdefault(f.page, []).append(f)
    out, new = [], []
    for page in extract_pages:
        if page['doc_id'] is None or not is_read(page['fate']):
            continue
        on_page = by_page.get(page['page'], [])
        for f in on_page:
            f.fact_id = f'{packet_id}-{len(out) + 1:05d}'
            out.append(f)
        page['blocks'] = blocks.find_blocks(page['text'], names.is_item)       # as a real run does (s3_extract.run): the saved blocks are those of the OLD code, and a changed heading rule would not show
        mine = s3_extract.mention_facts(packet_id, page, names, on_page, len(out), flags_on=False)
        out.extend(mine)
        new.extend(mine)
    s3_extract.close_facts(new, {p['page']: p['text'] for p in extract_pages}, names)
    kept, rejected = s3_extract.check_quotes(packet_id, new, extract_pages)
    gone = {id(r['fact']) for r in rejected}
    out = [f for f in out if id(f) not in gone]
    if kept:
        _, report = context_marker(kept, extract_pages)
        if info is not None:
            info.update(report)
    return out, rejected


def redate(saved, extract_pages):
    """D1 replay: see the module text. `saved`: the packet's facts (changed in place). Counts go to REDATE. With the switch CHANGE4_D1 off nothing changes."""
    from extractor import rows, switches
    if not s3_extract._UNITS:
        s3_extract._UNITS.append(s3_extract.Units())
    units = s3_extract._UNITS[0]
    by_page = collections.defaultdict(list)
    for f in saved:
        if f.kind in ('lab', 'vital') and f.extraction_method.startswith('row pattern'):
            by_page[f.page].append(f)
    doc_of = {p['page']: p['doc_id'] for p in extract_pages}
    carry, touched = {}, set()
    for page in extract_pages:
        if page['doc_id'] is None or not is_read(page['fate']):
            continue
        chain = page['doc_id']
        if page['fate'] != 'in document' and page['doc_id'] not in (doc_of.get(page['page'] - 1), doc_of.get(page['page'] + 1)):     # as s3_extract.run
            chain = f"copy {page['page']}"
            if page['doc_id'] in carry:
                carry[chain] = carry[page['doc_id']]
        was, _ = rows.extract_page(page['text'], units, carry.get(chain))
        now, carry[chain] = rows.extract_page(page['text'], units, carry.get(chain), block_dates=switches.on('d1') or switches.on('d1f'), heading_mark=switches.on('d1f'))
        for a, b in zip(was, now):
            REDATE['rows read again'] += 1
            hits = [f for f in by_page[page['page']] if f.span_start <= a['start'] and a['end'] <= f.span_end]
            if len(hits) != 1 or id(hits[0]) in touched:
                REDATE['rows without exactly one saved fact (left as saved)'] += 1
                continue
            f = hits[0]
            touched.add(id(f))
            if f.date != a['date'] or ('date_inferred' in f.marks) != bool(a['date_inferred']):
                REDATE['facts whose saved date the reader does not give back (left as saved)'] += 1
                continue
            if b['date'] == a['date'] and bool(b['date_inferred']) == bool(a['date_inferred']):
                REDATE['facts whose date is the same'] += 1
                continue
            f.date = b['date']
            f.marks = [m for m in f.marks if m not in ('date_inferred', 'date_from_heading')] + (['date_inferred'] if b['date_inferred'] else []) + (['date_from_heading'] if b['date_from_heading'] else [])
            f.extraction_confidence = 0.75 if b['date_inferred'] or b['date_from_heading'] else CONFIDENCE_BY_HOW[a['how']]
            REDATE['facts that take the block date'] += 1
    return saved


def replay(old, new, code, names=None, redate_on=False):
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
    rejected, context_info = [], {}
    if names is None:
        saved = saved_facts(old)
    else:
        saved, rejected = restage3(packet_id, saved_facts(old, creation_order=True), extract_pages, names, info=context_info)
        saved.sort(key=lambda f: (f.page, f.span_start, f.fact_id))
        write_json(at('extract_pages.json'), extract_pages)
        write_json(at('rejected_facts.json'), [dict(fact=vars(r['fact']), reasons=r['reasons']) for r in rejected])
    if redate_on:
        saved = redate(saved, extract_pages)
    facts = status.read(s4_code.run(saved), extract_pages)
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
    if names is not None:
        record.update(facts=len(facts), facts_rejected=len(rejected), unclassified_mentions=sum(p.get('unclassified_mentions', 0) for p in extract_pages))
        if context_info:
            record['context'] = context_info
    record['query_rows'] = s6_store.run(at('record.db'), packet_id, pages, in_bundle, facts, bundle, extract_pages, waiting)
    record['review_queue'] = s7_review.write_queue(at('review_queue.csv'), facts)
    write_json(at('run.json'), record)
    return len(facts), len(held)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', nargs='+', default=['dev', 'own_clean', 'spliced', 'whit', 'fax'])
    ap.add_argument('--redate', action='store_true', help='find the lab and vital-sign dates again with the real row reader (D1, switch CHANGE4_D1)')
    ap.add_argument('--restage3', action='store_true', help='find the mention facts again from the saved text with the name lists now in use')
    a = ap.parse_args()
    R.check_places([a.old], a.new)
    if inside(a.old, R.SEALED) or os.path.realpath(a.old) == os.path.realpath(a.new):
        sys.exit('REFUSED: not this folder')
    code = R.code_version()
    names = s3_extract.load_names() if a.restage3 else None
    if a.restage3 and names is None:
        sys.exit('REFUSED: the name lists were not found')
    for kind in a.set:
        packets = facts = held = 0
        for path in sorted(glob.glob(os.path.join(a.old, kind, '*', 'run.json'))):
            old = os.path.dirname(path)
            f, h = replay(old, os.path.join(a.new, kind, os.path.basename(old)), code, names, a.redate)
            packets, facts, held = packets + 1, facts + f, held + h
        print(f'{kind}: {packets} packets, {facts} facts, {held} held in quarantine', flush=True)
        if a.redate:
            print('   redate: ' + '; '.join(f'{v} {k}' for k, v in sorted(REDATE.items())), flush=True)
            REDATE.clear()


if __name__ == '__main__':
    main()
