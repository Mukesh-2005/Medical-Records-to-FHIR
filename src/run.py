"""Run one packet, or a folder of packets, through all seven stages.

    .venv\\Scripts\\python.exe src\\run.py PACKET.pdf            --out <runs folder>
    .venv\\Scripts\\python.exe src\\run.py <folder of packets> --out <runs folder>
    ... --resume         skip a packet whose last run finished without a stage failure, with the same code, vocabulary tables and model;
                         every other packet is run again from the start (its cached OCR text is thrown away too)
    ... --llm            a language model reads the facts too (paid, docs/llm_reader_design.md). It shows the cost and asks for "yes" first. Without a key
                         the rules read the facts as always. A fact it read always waits for a person. Invented or synthetic records only.
    ... --llm-saved F    the same from the saved replies in folder F: nothing is sent or paid
    ... --no-validate    leave the bundles unchecked, to be checked later, all at once:
    .venv\\Scripts\\python.exe src\\run.py --validate-only <runs folder>

Each packet gets <out>\\<packet id>\\ (the id is a fingerprint of the file): pages.json, documents.json, content.json, facts.json,
bundle.json, validation.json, record.db, review_queue.csv and run.json. run.json lists any stage that failed; a failed stage does
not stop the run. The screen shows counts only, never file names or page text.

Packets under the sealed_test folder (paths.json) are only run when --out is under it as well.
"""
import argparse
import collections
import contextlib
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import paths
import traceback
import warnings
from datetime import datetime, timezone

warnings.filterwarnings('ignore')
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))         # the existing Stage 1 and 2 code (never tools/ood)

from records import COPY_FATE, inside, write_json

SEALED = paths.get('sealed_test')
LLM_OUTPUT = 'rules_only.json'                          # only in a run with the LLM: the rule facts that were taken out of the record
OUTPUTS = ('pages.json', 'documents.json', 'content.json', 'extract_pages.json', 'rejected_facts.json', 'facts.json', 'quarantine.json', 'identity.json', 'bundle.json', 'review_bundle.json', 'validation.json', 'record.db', 'review_queue.csv', 'conflicts.csv', 'run.json')


class Refused(Exception):
    pass


def fingerprint(model='all'):
    """One value for everything that decides a packet's result: the code in src/ and the files of tools/, the vocabulary tables and
    the Stage 1 model. Two runs with the same value over the same file give the same result."""
    from extractor import mentions, units
    import s4_code
    h = hashlib.sha256()
    tools = os.path.join(ROOT, 'tools')                                  # only its own files are used by the pipeline, no folder below it
    files = [os.path.join(tools, name) for name in os.listdir(tools)]
    files += [os.path.join(folder, name) for folder, _, names in os.walk(HERE) if os.path.basename(folder) != '__pycache__' for name in names]
    for path in sorted(f for f in files if f.endswith(('.py', '.json')) and os.path.isfile(f)):
        with open(path, 'rb') as f:
            h.update(os.path.relpath(path, ROOT).encode() + b'\0' + f.read())
    for path in (s4_code.INDEX, mentions.DEFAULT_LISTS, units.DEFAULT_TABLE, os.path.join(ROOT, 'models', f'stage1_{model}.pkl')):
        stamp = os.stat(path) if os.path.exists(path) else None
        h.update(f'{os.path.basename(path)} {stamp and stamp.st_size} {stamp and stamp.st_mtime_ns}'.encode())
    return h.hexdigest()[:16]


def packet_id_of(pdf):
    with open(pdf, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def finished(folder, version):
    """The run record of a packet that --resume may skip, else None: run.json is written last and whole, so its presence means the
    packet's run ended; it must be of this version, without a stage failure, and every output must still be there."""
    try:
        with open(os.path.join(folder, 'run.json'), encoding='utf-8') as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    whole = all(os.path.isfile(os.path.join(folder, name)) for name in OUTPUTS if name != 'validation.json')
    return record if record.get('fingerprint') == version and not record.get('failures') and record.get('bundle') and whole else None


def check_places(paths, out, sealed=SEALED, repo=ROOT):
    """Stop before anything is read or written if the output folder is not allowed for these inputs."""
    if any(inside(p, sealed) for p in paths) and not inside(out, sealed):
        raise Refused(f'the input is under {sealed}, so --out must be under {sealed} too')
    if inside(out, repo):
        raise Refused('--out must be outside the repository: the outputs hold page text')


def find_packets(path):
    if os.path.isfile(path):
        return [path]
    return sorted(glob.glob(os.path.join(glob.escape(path), '*.pdf')) + glob.glob(os.path.join(glob.escape(path), '*', 'packet.pdf')))


@contextlib.contextmanager
def silence():
    with open(os.devnull, 'w', encoding='utf-8') as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
        yield


def code_version():
    git = lambda *a: subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True).stdout.strip()
    return git('rev-parse', '--short', 'HEAD') + (' + uncommitted changes' if git('status', '--porcelain', '--', 'src', 'tools') else '')


def patient_record(details):
    """What identity.json says about the Patient's details: which fields were written and from which pages, which were disputed, why not the others. No value."""
    if not details:
        return None
    fields = {f: details[f]['pages'] for f in ('name', 'birth_date', 'gender') if details.get(f)}
    return dict(written=fields, disputes=details['disputes'], not_written=details['why'])


def identity_record(who):
    """What identity.json holds."""
    import identity
    cover = identity.summary(who or None)
    who = who or {}
    return dict(reference=who.get('reference'), chrome_lines=who.get('chrome'), pages_printing_identity=who.get('bearing'),
                verdict={str(k): v for k, v in (who.get('verdict') or {}).items()}, documents=who.get('documents'),
                reason={str(k): v for k, v in (who.get('reason') or {}).items()},
                check=cover['check'], summary={k: v for k, v in cover.items() if k not in ('check', 'meaning')}, limit=identity.limit_text(cover),
                patient=patient_record(who.get('details')))


def finish(packet_id, facts, pages, in_bundle, who, record, at, processed_at, code, extract_pages=(), added=(), readings=()):
    """Everything between the review check and the store: conflicts and merging, then the two bundles. -> (accepted bundle, review bundle).
    Also used by tools/replay_post.py. A failure of the conflict check leaves nothing accepted: an unchecked fact is not fact."""
    import policy, s5_fhir, s7_review
    try:
        found = policy.run(facts, in_bundle, who, {p['page']: p['text'].split('\n') for p in extract_pages})
    except Exception as e:
        record['failures'].append(dict(stage='7 conflicts and merging', summary=type(e).__name__, details=traceback.format_exc()))
        found = dict(conflicts=[], merged_records=0, merged_mentions=0, merged_undated=0)
        for f in facts:
            f.merge_id, f.status = None, 'review'
            f.review_reasons = f.review_reasons + ['not checked for conflicts: that stage failed']
    policy.two_readings(readings, found['conflicts'])          # rows added from a ruled page's second reading take no other part in the step above
    s7_review.write_conflicts(at('conflicts.csv'), found['conflicts'])
    record.update(merged_records=found['merged_records'], merged_mentions=found['merged_mentions'], merged_undated=found['merged_undated'],
                  conflicts=dict(collections.Counter(c['type'] for c in found['conflicts'])))
    return s5_fhir.run(packet_id, in_bundle, facts + list(added), code, processed_at, found['conflicts'], who)


def run_packet(pdf, out, model, info, llm=None):
    """All stages for one packet. llm: a llm_reader.Reader, or None (the rules read alone). Returns the run record (also written to run.json)."""
    import s1_segment, s2_read, s3_extract, s4_code, s5_fhir, s6_store, s7_review, identity, status
    from extractor import rapid_rows, ruled_rows, second_reading, switches

    started = time.time()
    packet_id = packet_id_of(pdf)
    folder = os.path.join(out, packet_id)
    os.makedirs(folder, exist_ok=True)
    for name in ('run.json', LLM_OUTPUT) + OUTPUTS:                  # never leave an earlier run's result looking like this run's (OCR text is kept)
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    record = dict(packet_id=packet_id, source=os.path.abspath(pdf), **info, failures=[])
    at = lambda name: os.path.join(folder, name)

    def fail(stage, summary, details=''):
        record['failures'].append(dict(stage=stage, summary=summary, details=details))

    def stage(name, work, otherwise):
        try:
            with silence():
                return work()
        except Exception as e:
            fail(name, type(e).__name__, traceback.format_exc())
            return otherwise

    ocr = stage('1 read pages', lambda: s1_segment.read_pages(pdf, folder), [])
    bad = sum(bool(p['error']) for p in ocr)
    if bad:
        fail('1 read pages', f'OCR failed on {bad} pages')
    documents, fates = stage('1 split', lambda: s1_segment.segment(pdf, ocr, model), ([], {}))
    for p in ocr:
        fates.setdefault(p['page'], (None, 'UNACCOUNTED'))
    lost = sum(f[1] == 'UNACCOUNTED' for f in fates.values())
    if lost:
        fail('1 split', f'{lost} pages unaccounted for')

    plain = [dict(page=p['page'], doc_id=fates[p['page']][0], fate=fates[p['page']][1], text_source=p['source'], text=p['text'],
                  mean_ocr_confidence=p['mean_conf'] if p['source'] == 'ocr' else None) for p in ocr]
    pages, content = stage('2 read content', lambda: s2_read.run(pdf, ocr, documents, fates), (plain, []))
    extract_pages = stage('3 read for extract', lambda: s3_extract.read_for_extract(pdf, ocr, fates), [])    # the text facts quote; Stage 1 keeps OCR
    second = None
    if switches.on('rows'):                              # CHANGE8_ROWS: ruled scanned pages are read once more, only to add lab rows
        second = stage('3 ruled rows: read', lambda: ruled_rows.second_pages(pdf, extract_pages, ocr), None)
        if second and second[2]:
            fail('3 ruled rows: read', f'{len(second[2])} ruled pages could not be read again')
    nothing = dict(facts=[], held=[], pairs=[], pages=[])
    table = None
    if switches.on('rapid'):                             # CHANGE9_RAPID: scanned pages are read once more by RapidOCR, only to add table rows
        asked = rapid_rows.wanted(extract_pages)
        seen, why = stage('3 second OCR reader: read', lambda: rapid_rows.read(pdf, folder, asked), ({}, None))
        if len(seen) < len(asked):
            fail('3 second OCR reader: read', f'{len(asked) - len(seen)} of {len(asked)} scanned pages were not read by RapidOCR ({why or "see the error above"})')
        table = stage('3 second OCR reader: read', lambda: rapid_rows.second_pages(extract_pages, seen), None)
    facts = stage('3 find facts', lambda: s3_extract.run(packet_id, extract_pages, documents), [])
    facts, rejected = stage('3 check quotes', lambda: s3_extract.check_quotes(packet_id, facts, extract_pages), (facts, []))
    unread = stage('3 second reading', lambda: second_reading.mark(facts, extract_pages, ocr, pdf), None)                 # Phase 4 round 7: a mark only, on scanned labs
    if unread:
        fail('3 second reading', f'{unread} scanned labs could not be read a second time')
    facts, context_info = stage('3 sections and context', lambda: s3_extract.mark_context(facts, extract_pages), (facts, dict(available=False, reason='the stage failed')))
    facts = stage('4 assign codes', lambda: s4_code.run(facts), facts)
    facts = stage('4 condition status', lambda: status.read(facts, extract_pages), facts)       # Phase 3 item 2: a status only where the page prints one for the mention
    # Phase 3 item 1: facts of a page that belongs to another patient leave the packet (quarantine.json); the page itself stays in pages.json.
    facts, held, who = stage('3 whose page', lambda: identity.apply(packet_id, facts, pages, extract_pages, documents), (facts, [], None))[:3]
    in_bundle = [d for d in documents if not who or who['documents'].get(d['doc_id']) != 'quarantined']
    tabled = stage('3 second OCR reader: add', lambda: rapid_rows.add(packet_id, table, facts + held, ocr, pages, extract_pages, documents), dict(nothing)) if table else dict(nothing)
    read = None
    if llm:                                              # after the identity check, so that another patient's page is never sent
        from extractor import llm_facts
        read = stage('3 LLM reader', lambda: llm_facts.run(packet_id, llm, facts, pages, extract_pages, documents, who, tabled['facts'], rapid_rows.for_llm(tabled)), None) or llm_facts.by_rules(facts, extract_pages, 'the LLM step failed')
        facts, held, rejected = read['facts'], held + read['held'], rejected + read['rejected']
        if read['failed']:
            fail('3 LLM reader', f'{len(read["failed"])} FAILED PAGES: the LLM did not read them (pages {", ".join(map(str, sorted(read["failed"])))})')
        record['llm'] = dict(used=True, method=llm_facts.METHOD, **read['counts'], failed_pages={str(k): v for k, v in sorted(read['failed'].items())})
        write_json(at(LLM_OUTPUT), [vars(f) for f in read['rules_only']])
    processed_at = datetime.now(timezone.utc).isoformat(timespec='seconds')               # one time for the packet: Stage 7 field and Provenance.recorded
    stage('7 check provenance', lambda: s7_review.triage(packet_id, facts, pages, extract_pages, processed_at), None)       # a fact not checked stays in review
    extra = stage('3 ruled rows: add', lambda: ruled_rows.add(packet_id, second, facts + held, ocr, pages, extract_pages, documents, processed_at), nothing) if second else nothing
    if not stage('7 check provenance', lambda: rapid_rows.close(packet_id, tabled, facts, pages, processed_at) or True, False):
        tabled = dict(nothing)                           # rows that could not be checked are not shown as facts; the failure is in the run record
    if table:
        record['table_rows'] = dict(pages_read=len(tabled['pages']), rows_added=len(tabled['facts']), rows_that_disagree=len(tabled['pairs']))
        extra = {k: extra[k] + tabled[k] for k in nothing}
    bundle, waiting = stage('5 build FHIR', lambda: finish(packet_id, facts, pages, in_bundle, who, record, at, processed_at, info.get('code', ''), extract_pages,
                                                          extra['facts'], extra['pairs'] + (read['pairs'] if read else [])), (None, None))
    facts, held = facts + extra['facts'], held + extra['held']
    if second:
        record['ruled_rows'] = dict(pages_read=len(extra['pages']), rows_added=len(extra['facts']), rows_that_disagree=len(extra['pairs']))
    if second or table:
        write_json(at('second_reading_pages.json'), [dict(page=p['page'], doc_id=p['doc_id'], text_source=p['text_source'], text=p['text']) for p in extra['pages']])

    write_json(at('pages.json'), pages)
    write_json(at('documents.json'), documents)
    write_json(at('content.json'), content)
    write_json(at('extract_pages.json'), extract_pages)
    write_json(at('rejected_facts.json'), [dict(fact=vars(r['fact']), reasons=r['reasons']) for r in rejected])
    write_json(at('facts.json'), [vars(f) for f in facts])
    write_json(at('quarantine.json'), dict(pages=[dict(page=pg, doc_id=next((p['doc_id'] for p in pages if p['page'] == pg), None), reason=(who or {}).get('reason', {}).get(pg))
                                                  for pg, v in sorted(((who or {}).get('verdict') or {}).items()) if v == 'quarantined'],
                                           facts=[vars(f) for f in held]))
    write_json(at('identity.json'), identity_record(who))
    for name, built in (('bundle.json', bundle), ('review_bundle.json', waiting)):
        if built:
            with open(at(name), 'w', encoding='utf-8') as f:
                f.write(s5_fhir.dumps(built, indent=1))
    query_rows = stage('6 store', lambda: s6_store.run(at('record.db'), packet_id, pages, in_bundle, facts, bundle, extract_pages, waiting), None)
    queued = stage('7 review queue', lambda: s7_review.write_queue(at('review_queue.csv'), facts, read and read['failed']), None)

    record.update(pages=len(pages), text_layer_pages=sum(p['source'] == 'text_layer' for p in ocr), documents=len(documents), blank=sum(f[1] == 'set aside: blank' for f in fates.values()),
                  dropped=sum(f[1].startswith('dropped') for f in fates.values()), suspected_copies=sum(f[1].startswith(COPY_FATE) for f in fates.values()), facts=len(facts), facts_rejected=len(rejected), context=context_info, kinds_on=sorted(s3_extract.kinds_on()), name_lists=s3_extract.load_names() is not None,
                  unclassified_mentions=sum(p.get('unclassified_mentions', 0) for p in extract_pages), extract_text_sources=dict(collections.Counter(p['text_source'] for p in extract_pages)), review_queue=queued,
                  flag_range_contradictions=sum(s7_review.FLAG_DISAGREES in (f.review_reasons or []) for f in facts),
                  outside_range_no_flag=sum(f.kind == 'lab' and s7_review.range_check(f.value) == s7_review.OUTSIDE_NO_FLAG for f in facts),      # counted only
                  query_rows=query_rows, readers_failed=sum(bool(c['error']) for c in content), bundle=bool(bundle),
                  seconds=round(time.time() - started))
    write_json(at('run.json'), record)
    return record


def both(results):
    """One result for a packet from the results of its two bundles: valid only when both were checked and are valid."""
    out = dict(ran=all(v['ran'] for v in results.values()), valid=all(v['valid'] for v in results.values()), files=results)
    for count in ('errors', 'warnings', 'information'):
        if out['ran']:
            out[count] = sum(v[count] for v in results.values())
    return out


def check_bundles(records, out):
    """Validate both bundles of every finished packet in one start of the validator, and print the table. records: [(number, folder, record)].
    -> the number of problems."""
    import fhir_check
    from records import read_json

    print('validating the bundles (a few minutes) ...', flush=True)
    scratch = os.path.join(out, '_tmp')
    parts = dict(accepted='bundle.json', review='review_bundle.json')
    bundles = {f'{r["packet_id"]}.{part}': os.path.join(folder, name) for _, folder, r in records if r['bundle'] for part, name in parts.items()}
    each = fhir_check.validate(bundles, os.path.join(scratch, 'validate'))
    results = {r['packet_id']: both({part: each[f'{r["packet_id"]}.{part}'] for part in parts}) for _, _, r in records if r['bundle']}

    print(f'\n{"packet":7s}{"id":14s}{"pages":>6s}{"docs":>6s}{"blank":>7s}{"dropped":>8s}{"queue":>6s}{"reader fails":>13s}{"stage fails":>12s}  validation')
    problems = 0
    for n, folder, r in records:
        v = results.get(r['packet_id'], dict(ran=False, valid=False, reason='no bundle'))
        write_json(os.path.join(folder, 'validation.json'), v)
        record = read_json(os.path.join(folder, 'run.json'))
        record['validation'] = {k: v[k] for k in v if k not in ('issues', 'files')}
        write_json(os.path.join(folder, 'run.json'), record)
        problems += len(r['failures']) + (not v['valid'])
        text = (f'{"PASS" if v["valid"] else "FAIL"}: {v["errors"]} errors, {v["warnings"]} warnings' if v['ran'] else 'NOT RUN (see validation.json)')
        print(f'{n:<7d}{r["packet_id"]:14s}{r["pages"]:>6d}{r["documents"]:>6d}{r["blank"]:>7d}{r["dropped"]:>8d}{str(r["review_queue"]):>6s}{r["readers_failed"]:>13d}{len(r["failures"]):>12d}  {text}')
        for failure in r['failures']:
            print(f'         stage {failure["stage"]}: {failure["summary"]} (details in run.json)')
    print(f'\nbundles valid: {sum(v["valid"] for v in results.values())} of {len(records)}')
    if all(v.get('ran') for v in results.values()):           # otherwise keep it: validator.log is in there
        for _ in range(5):                                    # Windows can hold a just-used folder for a moment
            shutil.rmtree(scratch, ignore_errors=True)
            if not os.path.exists(scratch):
                break
            time.sleep(1)
    return problems


def validate_only(folders):
    """The validator alone over every finished packet under the run folders: nothing of the pipeline is loaded."""
    records = []
    for top in folders:
        check_places([top], top)
        for path in sorted(glob.glob(os.path.join(glob.escape(top), '*', 'run.json'))):
            with open(path, encoding='utf-8') as f:
                records.append((len(records) + 1, os.path.dirname(os.path.abspath(path)), json.load(f)))
    if not records:
        raise Refused('no finished packet found there')
    if len({r['packet_id'] for _, _, r in records}) < len(records):          # results are kept by packet id: two runs of one packet would be mixed up
        raise Refused('the same packet is in two of these folders: validate them one after the other')
    return 1 if check_bundles(records, os.path.abspath(folders[0])) else 0


def llm_reader_for(a, out, packets):
    """-> (the reader or None, why there is none). Asks for the key and for "yes" before anything is read, so nothing is paid by accident."""
    from extractor import llm_reader as L
    say = lambda text: print(text, file=sys.__stdout__, flush=True)
    if a.llm_saved:
        if not os.path.isdir(a.llm_saved):
            raise Refused('the folder of saved replies was not found')
        return L.Reader(a.llm_saved), None
    if not a.llm:
        return None, None
    key = L.take_key()
    if not key and a.need_llm:
        raise Refused('no key was given. Nothing was run or paid.')
    if not key:
        print('READ BY THE RULES: no key')
        return None, 'read by the rules: no key'
    from anthropic import Anthropic
    api = Anthropic(api_key=key, max_retries=0)
    wrong = L.key_works(api)
    if wrong:
        raise Refused(f'{wrong}. Nothing was paid.')
    import pymupdf
    count = 0
    for pdf in packets:
        with pymupdf.open(pdf) as doc:
            count += len(doc)
    reader = L.Reader(os.path.join(out, 'llm_replies'), api, a.llm_cap, say)
    print(f'The key works (checked with a free call). {count} pages: about ${count * L.PER_PAGE:.2f}, less for blank or already saved pages. '
          f'Already spent in this folder: ${reader.spent():.2f}. It stops by itself before ${a.llm_cap:.2f}.')
    try:
        said = input('The page texts go to the API: synthetic records only. Start the paid run? Type yes and press Enter: ')
    except EOFError:
        said = ''
    if said.strip().lower() != 'yes':
        raise Refused('not started. Nothing was paid.')
    return reader, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', nargs='+', help='a packet PDF or a folder of packets; with --validate-only, run folders')
    ap.add_argument('--out', help='output folder (outside the repository)')
    ap.add_argument('--model', default='all', help="Stage 1 model: 'all' is the one in real use")
    ap.add_argument('--resume', action='store_true', help='skip packets already finished with this version of the code')
    ap.add_argument('--no-validate', action='store_true', help='do not run the FHIR validator')
    ap.add_argument('--validate-only', action='store_true', help='only run the FHIR validator over finished run folders')
    ap.add_argument('--llm', action='store_true', help='a language model reads the facts too (paid; needs a key and a yes)')
    ap.add_argument('--llm-saved', metavar='FOLDER', help='the same from saved replies only: nothing is sent or paid')
    ap.add_argument('--need-llm', action='store_true', help='with --llm: stop when there is no key, instead of reading by the rules')
    ap.add_argument('--llm-cap', type=float, default=1.00, help='stop before this many dollars (default 1.00)')
    a = ap.parse_args()
    if a.llm and a.llm_saved:
        raise Refused('give --llm or --llm-saved, not both')
    if a.validate_only:
        return validate_only(a.input)
    if len(a.input) != 1 or not a.out:
        raise Refused('give one input and --out')
    a.input = a.input[0]

    check_places([a.input], a.out)
    packets = find_packets(a.input)
    if not packets:
        raise Refused('no PDF found there')
    check_places(packets + ([a.llm_saved] if a.llm_saved else []), a.out)
    out = os.path.abspath(a.out)
    llm, no_llm = llm_reader_for(a, out, packets)

    version = fingerprint(a.model) + ('-llm' if llm else '')              # a run with the LLM is never taken for one without it
    done = {}
    if a.resume:
        for n, pdf in enumerate(packets, 1):
            folder = os.path.join(out, packet_id_of(pdf))
            record = finished(folder, version)
            if record:
                done[n] = record
                print(f'  packet {n} [{record["packet_id"]}]: already finished with this version, skipped', flush=True)

    records = [(n, os.path.join(out, r['packet_id']), r) for n, r in done.items()]
    crashes = 0
    scratch = os.path.join(out, '_tmp')
    if len(done) < len(packets):
        import pymupdf
        pymupdf.TOOLS.mupdf_display_errors(False)
        with silence():
            import pipeline as PL
            # loaded BEFORE temporary files are redirected: the boundary model unpacks itself into a temporary file that stays open
            # until the program ends (it holds the model only, nothing from a packet)
            model = PL.load_model(a.model)

        # every temporary file made from a packet (page pictures for OCR included) stays under --out
        os.makedirs(scratch, exist_ok=True)
        os.environ.update(TMP=scratch, TEMP=scratch, TMPDIR=scratch)
        tempfile.tempdir = None

        info = dict(code=code_version(), fingerprint=version, model=f'stage1_{a.model}, built {model["built"]}')
        if no_llm:
            info['llm'] = dict(used=False, why=no_llm)
        print(f'{len(packets)} packet(s) | code {info["code"]} | version {version} | model {info["model"]}', flush=True)
        for n, pdf in enumerate(packets, 1):
            if n in done:
                continue
            try:
                if a.resume:                                      # half-written or older cached OCR text is not reused
                    cache = os.path.join(out, packet_id_of(pdf), 'ocr_pages.json')
                    if os.path.exists(cache):
                        os.remove(cache)
                r = run_packet(pdf, out, model, info, llm)
                records.append((n, os.path.join(out, r['packet_id']), r))
                print(f'  packet {n} [{r["packet_id"]}]: {r["pages"]} pages, {r["documents"]} documents, {len(r["failures"])} stage failures, {r["seconds"]}s', flush=True)
                if llm and r.get('llm'):
                    x = r['llm']
                    print(f'      LLM: {x["pages_sent"]} pages sent, {len(x["failed_pages"])} FAILED PAGES, {x.get("llm_facts", 0)} facts read, {x.get("dropped_not_on_page", 0) + x.get("dropped_no_result", 0)} dropped, '
                          f'{x.get("rule_facts_taken_out", 0)} rule facts taken out ({LLM_OUTPUT}); what the LLM read waits for review', flush=True)
                    for page, why in x['failed_pages'].items():
                        print(f'      FAILED PAGE {page}: {why}', flush=True)
            except Exception as e:
                crashes += 1
                with open(os.path.join(out, 'crashes.log'), 'a', encoding='utf-8') as log:
                    log.write(f'{time.strftime("%Y-%m-%d %H:%M")} packet {n}: {pdf}\n{traceback.format_exc()}\n')
                print(f'  packet {n}: CRASHED ({type(e).__name__}; details in crashes.log under --out)', flush=True)
    if llm:
        print(f'LLM: paid requests {llm.paid}, saved replies used {llm.reused}' + (f', spent in this folder ${llm.spent():.3f}' if llm.api else ', nothing sent or paid'))
    print(f'\ncrashes: {crashes} | stage failures: {sum(len(r["failures"]) for _, _, r in records)}')
    if a.no_validate:
        for _ in range(5):
            shutil.rmtree(scratch, ignore_errors=True)
            if not os.path.exists(scratch):
                break
            time.sleep(1)
        return 1 if crashes or any(r['failures'] for _, _, r in records) else 0
    return 1 if check_bundles(sorted(records, key=lambda x: x[0]), out) + crashes else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Refused as e:
        sys.exit(f'REFUSED: {e}')
