"""Stage 7: provenance and confidence. `triage` decides which facts may be accepted; `write_queue` writes the others to a CSV file.

`triage` runs straight after Stage 4, BEFORE the bundle and the store are built, so a doubtful fact never enters them as fact.
The two thresholds are placeholders: there are no facts yet to calibrate them on.
"""
import csv
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from extractor import lab_checks, switches
from records import CONTEXTS, COPY_FATE, FACT_COLUMNS, KINDS

MIN_EXTRACTION_CONFIDENCE = 0.80
MIN_MAPPING_CONFIDENCE = 0.80
# Step 2.8: a fact quoting OCR text from a page whose mean OCR confidence (0-100) is under this line is not accepted. Set on the owner's fax
# bundles (FAILURES I91), checked on dev; never on the sealed set. A fact quoting the PDF's own text is not affected.
MIN_PAGE_OCR_CONFIDENCE = 80.0
POORLY_READ = 'the page was read poorly by OCR: its mean confidence is under the line'
MARK_REASONS = {'unit_repaired': 'the unit was repaired from a misread printed unit', 'date_inferred': 'the date was taken from an earlier page of the document', 'date_from_heading': 'the date was taken from a heading above the table, not from the fact\'s line',
                'form_inferred': 'the code states a dose form the line does not show',
                'stopped': 'the medicine is written as stopped', 'section_conflict': 'the heading above does not fit this kind of fact',
                'allergy_cue': 'an allergy wording stands before the medicine', 'combination': 'the medicine is one of two joined by "/" or "+" and was not read as a whole product', 'context_unchecked': 'negation and family wording was not checked',
                'no_unit_printed': 'the number has no unit printed: it was read from the test name or the printed range, and a person checks it',
                'unit_not_recognised': 'the printed unit is not one the unit table knows (possibly misread): a person checks it',
                'name_maybe_cut': 'the test name may run onto another line and could not be read whole with certainty',
                'identity_conflict': 'the patient details on the page only partly agree with the packet, or its birth date agrees only if day and month are swapped: a person checks whose page it is',
                'identity_unresolved': 'the packet\'s own patient could not be told from its pages, so no page could be checked against it',
                'kind_below_precision': 'this kind of fact is below its precision line: a person checks every one',
                'observation_finding': 'the name is a SNOMED finding that the OMOP vocabulary files under Observation, not Condition (it may be a social, functional or administrative finding): a person checks it'}
# The approved 2.6 design: a method's codes are accepted for a vocabulary only if their measured precision is at least 98% (at least 98%
# where 50 or more could be checked, no wrong one where fewer), on every set it was measured on. Applied once, at the 2.6 judgement
# (FAILURES I76). Every other method, the unmeasured ones too, only suggests: the code stays on the fact and the fact goes to review.
FLAG_DISAGREES = 'flag disagrees with value and range'
# Phase 4 round 7 (the owner, after no check met the fax marks): a lab read from a scan is never accepted. The second reading (extractor/second_reading.py)
# does not decide anything; its result is said in the reason.
SCANNED_LAB = 'a lab read from a scanned page is never accepted'
SECOND_READING = {'second_reading_agreed': 'second reading agreed', 'second_reading_differs': 'second reading differed'}
ERASED_SOURCE = 'ocr_lines_erased'                    # a row read only after a page's table lines were erased (extractor/ruled_rows.py)
ERASED_ONLY = 'read only after the table lines were erased: never accepted'
RAPID_SOURCE = 'ocr_rapid'                            # a table row read only by the second OCR reader (extractor/rapid_rows.py)
RAPID_ONLY = 'read only by the second OCR reader (RapidOCR): never accepted'
# The LLM reader (docs/llm_reader_design.md section 17; the owner, 2026-12-30): a fact it read is never accepted automatically. A rule of its own, not an
# effect of a confidence figure. A fact our rules accept stays accepted unless the LLM read a different number for it.
LLM_METHOD = 'llm:'                                   # how the extraction_method of a fact read by the LLM begins
LLM_READ = 'read by the LLM: never accepted automatically'
LLM_REASONS = {'llm_other_number': 'the LLM read a different number for this', 'llm_words_apart': 'the LLM\'s words are on the page, but not together'}
# 'llm_agreed' (both read it) and 'llm_failed_page' (read by the rules, the LLM failed there) only show
CONTRADICTION, OUTSIDE_NO_FLAG = 'contradiction', 'outside the range, no flag printed'


# Phase 3 item 5: the OCR engine's own confidence (0-100) in the words a flag or a limit was read from. Under the line a person checks it. A flag
# that is a lone mark ("*") can be a speck, so it has its own line. Both set on the owner's TRAINING fax bundles by a rule fixed beforehand.
MIN_SCAN_CONFIDENCE = 73.6
MIN_SCAN_MARK_CONFIDENCE = 73.6
SCAN_DOUBT = 'flag or limit read with low confidence'


def scan_doubt(value):
    """Was a flag or a limit of this lab value read from a scan with too little confidence?"""
    flag, limit = value.get('flag_confidence'), value.get('limit_confidence')
    lone = not any(c.isalnum() for c in value.get('flag_printed') or 'x')
    return (flag is not None and flag < (MIN_SCAN_MARK_CONFIDENCE if lone else MIN_SCAN_CONFIDENCE)) or (limit is not None and limit < MIN_SCAN_CONFIDENCE)


def range_check(value):
    """Phase 3 item 4: a printed flag is a statement about the value against the printed reference interval, so a disagreement is an error in
    reading or printing, whatever the layout. -> CONTRADICTION (a fact goes to review), OUTSIDE_NO_FLAG (counted only: no flag is ever invented)
    or None (consistent, or not checkable: several ranges, a value with "<" or ">", a value or limit that is no plain number).
    Exact decimal compare; a value equal to a limit is never a contradiction."""
    if value.get('ref_reversed'):
        return CONTRADICTION if value.get('flag') else None
    if value.get('ref_bands') or value.get('comparator'):
        return None
    try:
        x = Decimal(value['value'])
        low, high = (None if value.get(k) is None else Decimal(value[k]) for k in ('ref_low', 'ref_high'))
    except (InvalidOperation, KeyError, TypeError):
        return None
    if low is None and high is None:
        return None
    flag = value.get('flag')
    if not flag:
        return OUTSIDE_NO_FLAG if (low is not None and x < low) or (high is not None and x > high) else None
    if flag in ('H', 'HH'):
        wrong = x < high if high is not None else x != low
    elif flag in ('L', 'LL'):
        wrong = x > low if low is not None else x != high
    else:                                                     # abnormal, critical, "*": no direction, so only "inside both limits" contradicts
        wrong = low is not None and high is not None and low < x < high
    return CONTRADICTION if wrong else None


ACCEPTED_CODES = {('procedure', 'official_name'), ('procedure', 'synonym'),
                  ('medication', 'combination'), ('medication', 'brand_ingredient'),
                  ('immunisation', 'official_name'), ('immunisation', 'synonym'),
                  ('allergy', 'official_name'), ('lab', 'official_name'), ('vital', 'vital_profile')}


def suggestion_only(kind, method):
    return method != 'unmapped' and (kind, method) not in ACCEPTED_CODES


def _threshold_version(llm=False):
    """A short fingerprint of everything that decides a status: the three lines, the accepted-code list and the names of the marks that send a fact to review."""
    rules = dict(extraction=MIN_EXTRACTION_CONFIDENCE, mapping=MIN_MAPPING_CONFIDENCE, page_ocr=MIN_PAGE_OCR_CONFIDENCE,
                 accepted_codes=sorted(ACCEPTED_CODES), marks=sorted(MARK_REASONS), copies_to_review=True, flag_range_check=True,
                 scan=[MIN_SCAN_CONFIDENCE, MIN_SCAN_MARK_CONFIDENCE], rules=[r for r in ('scan', 'b', 'g', 'l') if r in switches.VARS and switches.on(r)])
    if llm:
        rules['llm'] = [LLM_READ, *sorted(LLM_REASONS)]
    return 'thr-' + hashlib.sha1(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:10]


THRESHOLD_VERSION = _threshold_version()


# a fact with one of these cannot be traced to its words, so it is in no bundle
UNTRACEABLE = {'source packet, document or page does not match', 'the quoted text is not at that place on the page', 'text source differs from the page record'}


def triage(packet_id, facts, pages, extract_pages=None, processed_at=None):
    """A fact quotes `extract_pages` (the text Stage 3 read) when given, else the page records.
    Also fills the Stage 7 record fields: ocr_confidence (the page's mean OCR confidence, only when the fact quotes OCR text), threshold_version
    and processed_at (one time for the whole call)."""
    source = {p['page']: p for p in (pages if extract_pages is None else extract_pages)}
    text = {k: p['text'] for k, p in source.items()}
    doc_of = {p['page']: p['doc_id'] for p in pages}
    fate = {p['page']: p.get('fate') or '' for p in pages}
    read_conf = {p['page']: p.get('mean_ocr_confidence') for p in pages}
    processed_at = processed_at or datetime.now(timezone.utc).isoformat(timespec='seconds')
    version = _threshold_version(any(f.extraction_method.startswith(LLM_METHOD) or 'llm_other_number' in f.marks for f in facts))                        # the switches may differ between two calls
    for f in facts:
        why = []
        if f.packet_id != packet_id or f.page not in text or doc_of.get(f.page) != f.doc_id:
            why.append('source packet, document or page does not match')
        elif not (0 <= f.span_start < f.span_end <= len(text[f.page])) or text[f.page][f.span_start:f.span_end] != f.source_text:
            why.append('the quoted text is not at that place on the page')
        elif source[f.page].get('text_source') not in (None, f.text_source):
            why.append('text source differs from the page record')
        if f.kind not in KINDS or f.context not in CONTEXTS:
            why.append('unknown kind or context')
        if f.context in CONTEXTS and f.context != 'affirmed':
            why.append(f'the mention is marked {f.context}')
        if not f.extraction_method or f.extraction_confidence < MIN_EXTRACTION_CONFIDENCE:
            why.append('low extraction confidence')
        if f.code is not None and f.mapping_confidence < MIN_MAPPING_CONFIDENCE:
            why.append('low mapping confidence')
        if f.code is not None and suggestion_only(f.kind, f.mapping_method):
            why.append('the code is a suggestion only: its method is under the 98% precision line, or was never measured')
        if f.kind == 'medication' and f.value.get('components') and f.code is None:
            why.append('a two-drug product with no single matching code')
        if f.kind == 'lab' and range_check(f.value) == CONTRADICTION:
            why.append(FLAG_DISAGREES)
        if f.kind == 'lab' and scan_doubt(f.value):
            why.append(SCAN_DOUBT)
        if f.extraction_method.startswith(LLM_METHOD):
            why.append(LLM_READ)
        why += [reason for mark, reason in LLM_REASONS.items() if mark in f.marks]
        if f.text_source == ERASED_SOURCE:
            why.append(ERASED_ONLY)
        if f.text_source == RAPID_SOURCE:
            why.append(RAPID_ONLY)
        if f.kind == 'lab' and f.text_source == 'ocr' and switches.on('scan'):
            said = next((words for mark, words in SECOND_READING.items() if mark in f.marks), 'no second reading')
            why.append(f'{SCANNED_LAB} ({said})')
        if f.kind == 'lab' and not UNTRACEABLE.intersection(why):
            why += lab_checks.doubts(f, source[f.page])
        if 'name_wrapped' in f.marks and f.mapping_method != 'official_name':        # joined by position alone: needs the name to confirm it
            why.append('the test name was joined from two lines and is not an official name')
        for mark, reason in MARK_REASONS.items():
            if mark in f.marks:
                why.append(reason)
        if fate.get(f.page, '').startswith(COPY_FATE):          # Phase 3 item 3: never accepted a second time
            why.append(fate[f.page][len('kept, '):])
        f.ocr_confidence = None if f.text_source not in ('ocr', ERASED_SOURCE) or read_conf.get(f.page) is None else round(float(read_conf[f.page]), 1)
        if f.ocr_confidence is not None and f.ocr_confidence < MIN_PAGE_OCR_CONFIDENCE:
            why.append(POORLY_READ)
        f.threshold_version, f.processed_at = version, processed_at
        f.review_reasons = why
        f.status = 'review' if why else 'accepted'
    return facts


def write_conflicts(path, conflicts):
    """One row per conflict: what differs, each value with its dates, documents and pages (the review queue's other half)."""
    with open(path, 'w', encoding='utf-8', newline='') as out:
        w = csv.writer(out)
        w.writerow(['conflict', 'type', 'about', 'values', 'pages', 'fact_ids'])
        for c in conflicts:
            sides = ' | '.join(f'{s["value"]} (dates: {", ".join(s["dates"]) or "none"}; documents: {", ".join(s["documents"])}; '
                               f'pages: {", ".join(map(str, s["pages"]))})' for s in c['sides'])
            w.writerow([c['id'], c['type'], c['about'], sides, ', '.join(map(str, c['pages'])), '; '.join(c['facts'])])
    return len(conflicts)


def write_queue(path, facts, failed=None):
    """failed: {page: why} of the pages the LLM could not read; they stand first, so that a failed page is never taken for an empty one."""
    waiting = [f for f in facts if f.status != 'accepted']
    with open(path, 'w', encoding='utf-8', newline='') as out:
        w = csv.writer(out)
        w.writerow(FACT_COLUMNS)
        for page, why in sorted((failed or {}).items()):
            row = dict(fact_id='FAILED PAGE', page=page, status='review', review_reasons=f'page {page}: {why}; read this page by hand')
            w.writerow([row.get(c, '') for c in FACT_COLUMNS])
        for f in waiting:
            w.writerow(['; '.join(v) if isinstance(v, list) else v for v in (getattr(f, c) for c in FACT_COLUMNS)])
    return len(waiting)
