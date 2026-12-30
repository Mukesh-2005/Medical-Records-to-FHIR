"""Stage 5: build a packet's two FHIR R4 bundles, with a Provenance resource for every other resource.

bundle.json          accepted facts only.
review_bundle.json   the facts waiting for a person, each visibly unconfirmed.

Only affirmed mentions become resources: negated, family, historical and uncertain ones stay in the facts table and the review queue.
Mentions that policy.py merged (merge_id) are one resource: every fact id in its identifiers, one Provenance entity per mention. A conflict
is a DetectedIssue in the review bundle that points to the records on each side and to their pages (docs/POLICY.md).
A code goes into a bundle only when its method passed the 98% line (s7_review.suggestion_only), so no suggested code and no derived
ICD-10 code is ever written. The printed name is always kept as the concept's text.

Where the standard has an element, it is used: the fact's number is the resource's identifier; its page is a DocumentReference of that
page (tied to its document), which Provenance.entity points to; how it was read is Provenance.activity; the vocabulary release is
Coding.version; review status and reasons are tags. Four things have no standard element and are extensions, defined in
src/fhir_definitions: the place of the words on the page, how a code was found, a value converted into another unit, and a flag or range
read from a scan (with the OCR confidence).

The Patient holds the packet's number and, only where the identity check confirmed them (identity.patient_details: printed on a page that agrees with the
packet's patient, disputed on no page), a name, a birth date and a gender; a disputed value is never written. Both bundles say how far the identity check reached
(tag `urn:frs:identity-check`: which reference it used and how many pages and documents it could and could not check) and, always, what it cannot do
(tag `urn:frs:identity-limit`): a page or document that prints no patient identity is not checked against this patient (docs/POLICY.md, section 7).
No visit is read from any document, so the one Encounter is a placeholder, marked as such; nothing links to it.

Signals used, none tied to one hospital: a fact's own kind, context, status and code; the predicted document type decides which
documents get a report; a blood pressure is written as two values, so a systolic and a diastolic one are one reading when they were
read from the same words, or are the only ones of their page and date (the FHIR blood-pressure profile wants both together). A vital
sign that cannot meet its profile (no date, or one half alone) is written as a plain Observation: its printed name, no code, no category.
"""
import collections
import json
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import identity
from extractor import switches
from policy import MERGED_UNDATED, read_date
from s7_review import LLM_METHOD, MIN_MAPPING_CONFIDENCE, UNTRACEABLE, suggestion_only

PACKET_SYSTEM = 'urn:frs:packet-id'
EXT = 'urn:frs:StructureDefinition:'
FACT_ID = 'urn:frs:fact-id'
HALVES = {'8480-6': 'systolic', '8462-4': 'diastolic'}
PANELS = {'85354-9'}                                                       # a code that stands for a pair of numbers: one number alone cannot carry it
UCUM = 'http://unitsofmeasure.org'
LOINC = 'http://loinc.org'
SYSTEMS = {'SNOMED': 'http://snomed.info/sct', 'LOINC': LOINC, 'RxNorm': 'http://www.nlm.nih.gov/research/umls/rxnorm',
           'CVX': 'http://hl7.org/fhir/sid/cvx', 'ICD10CM': 'http://hl7.org/fhir/sid/icd-10-cm'}
HL7 = 'http://terminology.hl7.org/CodeSystem/'
REPORTS = {'lab_report': 'lab report', 'radiology_report': 'radiology report'}


def dumps(obj, **kw):
    """JSON in which a Decimal is written as a number with the digits it was printed with (1.20 stays 1.20)."""
    text = json.dumps(obj, default=lambda d: f'\x00{d}\x00' if isinstance(d, Decimal) else str(d), **kw)
    return re.sub(r'"\\u0000(-?[0-9]+(?:\.[0-9]+)?)\\u0000"', r'\1', text)


def _urn(packet_id, name):
    return f'urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f"frs:{packet_id}:{name}")}'


def _coded(system, code):
    return dict(coding=[dict(system=system, code=code)])


def _tags(accepted, facts=()):
    tags = [dict(system='urn:frs:origin', code='machine-read'), dict(system='urn:frs:review-status', code='accepted' if accepted else 'needs-review')]
    for reason in dict.fromkeys(r for f in facts for r in f.review_reasons):
        tags.append(dict(system='urn:frs:review-reason', code=re.sub(r'[^a-z0-9]+', '-', reason.lower()).strip('-')[:64], display=reason))
    return dict(tag=tags)


def _concept(f):
    """The printed name, and the code only when it may be written."""
    out = dict(text=f.value.get('name') or f.source_text)
    if f.code and not suggestion_only(f.kind, f.mapping_method) and f.mapping_confidence >= MIN_MAPPING_CONFIDENCE and 'form_inferred' not in f.marks:
        coding = dict(extension=[dict(url=EXT + 'code-mapping', extension=[dict(url='method', valueString=f.mapping_method),
                                                                           dict(url='confidence', valueDecimal=f.mapping_confidence)])],
                      system=SYSTEMS[f.code_system], code=f.code)
        if f.code_version:
            coding['version'] = f.code_version
        if f.code_name:
            coding['display'] = f.code_name
        out['coding'] = [coding]
    return out


def _quantity(value, unit, code):
    out = dict(value=Decimal(str(value)))
    if unit:
        out['unit'] = unit
    if code:
        out.update(system=UCUM, code=code)
    return out


def _measured(f):
    out = _quantity(f.value['value'], f.value.get('unit'), f.value.get('unit_ucum'))
    if f.value.get('comparator'):
        out['comparator'] = f.value['comparator']
    return out


def _has_number(f):
    try:
        return Decimal(str(f.value.get('value'))).is_finite()
    except InvalidOperation:
        return False


def _result(r, f):
    """The printed result: a number with its unit, else the printed words ("positive"), else said to be missing."""
    if _has_number(f):
        r['valueQuantity'] = _measured(f)
    elif f.value.get('value'):
        r['valueString'] = ' '.join(str(x) for x in (f.value['value'], f.value.get('unit')) if x)
    else:
        r['dataAbsentReason'] = _coded(HL7 + 'data-absent-reason', 'unknown')


def _dated(resource, field, f):
    if f.date:
        resource[field] = f.date
    return resource


def _status(accepted):
    return 'final' if accepted else 'preliminary'


# the printed flag -> the HL7 v3 ObservationInterpretation code: H, L (high, low), HH, LL (critical high, critical low), A (abnormal, direction
# not printed: "*", "Abnormal"), AA (critical, direction not printed). Only what was printed; a flag is never worked out from a range.
INTERPRETATION = {'H': 'H', 'L': 'L', 'HH': 'HH', 'LL': 'LL', 'abnormal': 'A', 'critical': 'AA'}


def _printed_flag_and_range(f, r):
    """interpretation and referenceRange of an Observation, from what the page printed next to the result (lab_print.py)."""
    v = f.value
    if v.get('flag') in INTERPRETATION:
        r['interpretation'] = [dict(coding=[dict(system=HL7 + 'v3-ObservationInterpretation', code=INTERPRETATION[v['flag']])], text=v.get('flag_printed') or v['flag'])]
    limits = {side: _quantity(v[key], v.get('unit'), v.get('unit_ucum')) for side, key in (('low', 'ref_low'), ('high', 'ref_high')) if v.get(key) is not None}
    if limits:                                                            # the limits are in the unit of the result, as printed
        r['referenceRange'] = [dict(limits, text=v['ref_printed'])] if v.get('ref_printed') else [limits]
    for element, key in (('interpretation', 'flag_confidence'), ('referenceRange', 'limit_confidence')):      # read from a scan: say so
        if element in r and v.get(key) is not None:
            r[element][0] = dict(extension=[dict(url=EXT + 'read-from-scan', valueDecimal=Decimal(str(v[key])))], **r[element][0])


def _observation(f, accepted):
    vital = f.kind == 'vital'
    r = dict(resourceType='Observation', status=_status(accepted),
             category=[_coded(HL7 + 'observation-category', 'vital-signs' if vital else 'laboratory')], code=_concept(f))
    _dated(r, 'effectiveDateTime', f)
    _result(r, f)
    _printed_flag_and_range(f, r)
    new = f.value.get('converted')
    if new:
        parts = [dict(url='value', valueQuantity=_quantity(new['value'], new['unit'], new['unit']))]
        if new.get('substance'):
            parts.append(dict(url='substance', valueString=new['substance']))
        r['extension'] = [dict(url=EXT + 'converted-value', extension=parts)]
    return r


def _plain_observation(f, accepted):
    """A vital sign that cannot meet its profile: the printed name and value, without a code or a category."""
    r = dict(resourceType='Observation', status=_status(accepted), code=dict(text=f.value.get('name') or f.source_text))
    _dated(r, 'effectiveDateTime', f)
    _result(r, f)
    return r


def _blood_pressure(pair, accepted):
    r = dict(resourceType='Observation', status=_status(accepted), category=[_coded(HL7 + 'observation-category', 'vital-signs')],
             code=dict(coding=[dict(system=LOINC, code='85354-9')], text='Blood pressure'))
    _dated(r, 'effectiveDateTime', pair[0])
    r['component'] = [dict(code=_concept(f), valueQuantity=_measured(f)) for f in pair]
    return r


def _condition(f, accepted):
    r = dict(resourceType='Condition', verificationStatus=_coded(HL7 + 'condition-ver-status', 'confirmed' if accepted else 'unconfirmed'),
             code=_concept(f))                                            # no clinicalStatus: a document does not say it is still active
    return _dated(r, 'recordedDate', f)                                   # the date it was written, not when it began


def _medication(f, accepted):
    r = dict(resourceType='MedicationStatement', status='stopped' if 'stopped' in f.marks else 'unknown', medicationCodeableConcept=_concept(f))
    _dated(r, 'dateAsserted', f)
    dosage = dict(text=f.source_text.strip())
    if f.value.get('route'):
        dosage['route'] = dict(text=f.value['route'])
    if f.value.get('frequency'):
        dosage['timing'] = dict(code=dict(text=f.value['frequency']))
    r['dosage'] = [dosage]
    return r


def _allergy(f, accepted):
    return _dated(dict(resourceType='AllergyIntolerance',
                       clinicalStatus=_coded(HL7 + 'allergyintolerance-clinical', 'active'),        # FHIR requires one here
                       verificationStatus=_coded(HL7 + 'allergyintolerance-verification', 'confirmed' if accepted else 'unconfirmed'),
                       code=_concept(f)), 'recordedDate', f)


def _procedure(f, accepted):
    return _dated(dict(resourceType='Procedure', status='completed' if accepted else 'unknown', code=_concept(f)), 'performedDateTime', f)


def _immunisation(f, accepted):
    r = dict(resourceType='Immunization', status='completed', vaccineCode=_concept(f))
    r.update(dict(occurrenceDateTime=f.date) if f.date else dict(occurrenceString='date not read'))
    return r


BUILDERS = {'lab': _observation, 'vital': _observation, 'condition': _condition, 'medication': _medication, 'allergy': _allergy,
            'procedure': _procedure, 'immunisation': _immunisation}
PATIENT_FIELD = {'AllergyIntolerance', 'Immunization'}                    # these call the patient 'patient', the others 'subject'


def _half(f):
    return HALVES.get(f.code) if f.kind == 'vital' and 'coding' in _concept(f) else None


def _groups(facts):
    """[(how it is written, [fact, ...])]: 'pressure' a systolic with its diastolic, 'plain' a vital sign that cannot meet its profile,
    'usual' everything else."""
    days = collections.defaultdict(lambda: dict(systolic=[], diastolic=[]))
    for f in facts:
        if _half(f) and f.date:
            days[f.doc_id, f.page, f.date, f.status][_half(f)].append(f)
    partner, taken = {}, set()
    for day in days.values():
        upper, lower = day['systolic'], list(day['diastolic'])
        pairs = []
        for s in upper:                                                   # first those read from the same words
            d = next((d for d in lower if (d.span_start, d.span_end) == (s.span_start, s.span_end)), None)
            if d:
                lower.remove(d)
                pairs.append((s, d))
        rest = [s for s in upper if not any(s is a for a, _ in pairs)]
        if len(rest) == 1 and len(lower) == 1:                            # then one of each left on that page and date; more: no guess
            pairs.append((rest[0], lower[0]))
        for s, d in pairs:
            partner[s.fact_id] = d
            taken.add(d.fact_id)
    out = []
    for f in facts:
        if f.fact_id in taken:
            continue
        if f.fact_id in partner:
            out.append(('pressure', [f, partner[f.fact_id]]))
        elif f.kind in ('lab', 'vital') and f.code in PANELS and 'coding' in _concept(f):          # "blood pressure" with a single number
            out.append(('plain', [f]))
        elif f.kind == 'vital' and (not f.date or _half(f) or not f.value.get('unit') or not _has_number(f)):          # no unit: the vital-signs profiles want one
            out.append(('plain', [f]))
        else:
            out.append(('usual', [f]))
    return out


def _span(f):
    """Where on its page a fact's words stand: nothing in the standard says this."""
    parts = [('start', 'valueUnsignedInt', f.span_start), ('end', 'valueUnsignedInt', f.span_end), ('quote', 'valueString', f.source_text),
             ('text-source', 'valueCode', f.text_source), ('extraction-confidence', 'valueDecimal', f.extraction_confidence)]
    return dict(url=EXT + 'source-span', extension=[{'url': url, kind: value} for url, kind, value in parts])


def _pages(pages):
    return ', '.join(str(p) for p in pages)


def _pdf(pages, title):
    return dict(attachment=dict(contentType='application/pdf', url=f'packet.pdf#page={pages[0]}', title=title))


def _build(packet_id, documents, groups, accepted, waiting, left_out, agent, recorded, members, conflicts, everything, covered, details):
    bundle_name = 'accepted' if accepted else 'review'
    entries, proofs, seen = [], [], set()

    def add(url, resource, activity, sources=(), first=False, readers=()):
        """A resource and its Provenance. activity: how it came to be; sources: Provenance.entity entries; readers: other agents (a language model). first: put it before everything else."""
        entry = dict(fullUrl=url, resource=dict(resourceType=resource.pop('resourceType'), id=url[9:], **resource))
        entries.insert(0, entry) if first else entries.append(entry)
        proof_url = _urn(packet_id, f'provenance:{bundle_name}:{url}')
        proof = dict(resourceType='Provenance', id=proof_url[9:], target=[dict(reference=url)], recorded=recorded,
                     activity=dict(text=activity), agent=[dict(who=dict(display=a)) for a in (agent, *readers)])
        if sources:
            proof['entity'] = list(sources)
        (proofs.insert(0, dict(fullUrl=proof_url, resource=proof)) if first else proofs.append(dict(fullUrl=proof_url, resource=proof)))

    source = lambda ref: dict(role='source', what=dict(reference=ref))
    patient = _urn(packet_id, 'patient')

    docs = {}
    for d in documents:
        url = docs[d['doc_id']] = _urn(packet_id, d['doc_id'])
        add(url, dict(resourceType='DocumentReference', identifier=[dict(system=PACKET_SYSTEM, value=f'{packet_id}/{d["doc_id"]}')],
                      status='current', docStatus='preliminary', type=dict(text=f'predicted type: {d["type"].replace("_", " ")}'),
                      subject=dict(reference=patient), content=[_pdf(d['pages'], f'packet pages {_pages(d["pages"])}')]),
            'split from the packet PDF', sources=[dict(role='source', what=dict(display=f'packet PDF, pages {_pages(d["pages"])}'))])

    def page_of(page, doc_id):
        """The DocumentReference of one page, made the first time something of this bundle is read from it."""
        url = _urn(packet_id, f'page:{page}')
        if url not in seen:
            seen.add(url)
            add(url, dict(resourceType='DocumentReference', identifier=[dict(system=PACKET_SYSTEM, value=f'{packet_id}/{doc_id}/page-{page}')],
                          status='current', docStatus='preliminary', description=f'page {page} of the packet', subject=dict(reference=patient),
                          content=[_pdf([page], f'packet page {page}')], context=dict(related=[dict(reference=docs[doc_id])])),
                'one page of a document', sources=[source(docs[doc_id])])
        return url

    # The Patient (Phase 3 item 1): the packet number, and a name, birth date and gender only where identity.patient_details confirmed them. Both bundles hold the same one.
    details = details or {}
    doc_of_page = {p: d['doc_id'] for d in documents for p in d['pages']}
    resource = dict(resourceType='Patient', identifier=[dict(system=PACKET_SYSTEM, value=packet_id)])
    read_from = set()
    if details.get('name'):
        n = details['name']
        resource['name'] = [dict(text=n['text'], **({'family': n['family'], 'given': n['given']} if n.get('family') else {}))]
        read_from |= set(n['pages'])
    if details.get('birth_date'):
        resource['birthDate'] = details['birth_date']['value']
        read_from |= set(details['birth_date']['pages'])
    if details.get('gender'):
        resource['gender'] = details['gender']['value']
        read_from |= set(details['gender']['pages'])
    read_from = sorted(p for p in read_from if p in doc_of_page)
    add(patient, resource,
        ('read from a page: the fields printed on pages that agree with the packet\'s identity, and on no page that disagrees' if read_from
         else 'a placeholder: no name, birth date or gender was confirmed for this patient (the Patient holds only the packet number)'),
        sources=[source(page_of(p, doc_of_page[p])) for p in read_from], first=True)

    if accepted:
        add(_urn(packet_id, 'encounter'),
            dict(resourceType='Encounter', meta=dict(tag=[dict(system='urn:frs:origin', code='placeholder', display='no visit was read from the documents')]),
                 status='unknown', **{'class': dict(system=HL7 + 'v3-NullFlavor', code='UNK')}, subject=dict(reference=patient)),
            'a placeholder, not read from a page')

    results = collections.defaultdict(list)
    record_of = {}                                                        # fact id -> the url of the resource it is part of
    for how, group in groups:
        f = group[0]
        r = (_blood_pressure(group, accepted) if how == 'pressure' else _plain_observation(f, accepted) if how == 'plain'
             else BUILDERS[f.kind](f, accepted))
        url = _urn(packet_id, 'fact:' + f.fact_id)
        mentions = [m for x in group for m in members[x.fact_id]]         # every mention of a merged record
        r['identifier'] = [dict(system=FACT_ID, value=x.fact_id) for x in mentions]
        r['meta'] = _tags(accepted, group if accepted else mentions)      # an accepted record is tagged by the members that stand for it
        if r['resourceType'] == 'Condition':                              # Phase 3 item 2: a status the page printed for the mention (never a heading, never "since")
            said_status = next((x.value['status'] for x in mentions if x.value.get('status')), None)
            said_onset = next((x.value['onset'] for x in mentions if x.value.get('onset')), None)
            if said_status:
                r['clinicalStatus'] = _coded(HL7 + 'condition-clinical', said_status)
            if said_onset:
                r['onsetDateTime'] = said_onset                           # a partial date: the year
            if how == 'past':
                r['meta']['tag'].append(dict(system='urn:frs:condition-note', code='past-mention',
                                             display='a history-of mention: the page says it happened before, not whether it is still a problem'))
        if f.kind == 'allergy' and switches.on('m1') and len(mentions) > 1:                         # M1: a merged allergy keeps every reaction and severity and has one date or none
            said = {}
            for x in mentions:
                reaction, severity = x.value.get('reaction'), x.value.get('severity')
                if reaction or severity:
                    said.setdefault(reaction or 'not stated', set()).add(severity)
            reactions = [dict(manifestation=[dict(text=name)], **({'severity': day} if day else {})) for name, severities in said.items() for day in (sorted(v for v in severities if v) or [None])]
            if reactions:
                r['reaction'] = reactions
            days = {read_date(x) for x in mentions} - {None}
            if len(days) == 1:
                r['recordedDate'] = next(iter(days))
            else:
                r.pop('recordedDate', None)
        if any(MERGED_UNDATED in x.marks for x in mentions):
            r['meta']['tag'].append(dict(system='urn:frs:merge', code='merged-undated', display='joined without a date: two episodes may be one record'))
        r['patient' if r['resourceType'] in PATIENT_FIELD else 'subject'] = dict(reference=patient)
        for x in mentions:
            record_of[x.fact_id] = url
            if f.kind == 'lab' and url not in results[x.doc_id]:
                results[x.doc_id].append(url)
        entities = [dict(extension=[_span(x)], **source(page_of(x.page, x.doc_id))) for x in mentions]          # in the order of the identifiers
        add(url, r, 'read from a page: ' + '; '.join(dict.fromkeys(x.extraction_method for x in mentions)), sources=entities,
            readers=dict.fromkeys('language model ' + x.extraction_method[len(LLM_METHOD):].strip() for x in mentions if x.extraction_method.startswith(LLM_METHOD)))

    # A lab or radiology document gets a report: here when it has a result of this bundle; with none anywhere, in the review bundle.
    for d in documents:
        mine = results.get(d['doc_id'], [])
        if d['type'] not in REPORTS or not (mine or not accepted and d['doc_id'] not in waiting['reported']):
            continue
        r = dict(resourceType='DiagnosticReport', meta=_tags(accepted), status='unknown',
                 code=dict(text=f'predicted type: {REPORTS[d["type"]]}'), subject=dict(reference=patient))
        if mine:
            r['result'] = [dict(reference=url) for url in mine]
        add(_urn(packet_id, f'report:{bundle_name}:{d["doc_id"]}'), r, 'made from the predicted type of a document',
            sources=[source(docs[d['doc_id']])])

    if not accepted:
        doc_of = {p: d['doc_id'] for d in documents for p in d['pages']}
        for c in conflicts:
            sides = [everything[i] for i in c['facts']]
            pages = [page_of(p, d) for p, d in sorted({(x.page, x.doc_id) for x in sides} | {(p, doc_of[p]) for p in c['pages'] if p in doc_of})]
            implicated = [patient] if c['type'] in ('birth date', 'sex') else list(dict.fromkeys(record_of[i] for i in c['facts'] if i in record_of))
            said = '; '.join(f'{s["value"]} (pages {_pages(s["pages"])})' for s in c['sides'])
            r = dict(resourceType='DetectedIssue', identifier=[dict(system=PACKET_SYSTEM, value=f'{packet_id}/{c["id"]}')], status='preliminary',
                     code=dict(text=f'two records disagree: {c["type"]}'), patient=dict(reference=patient), detail=f'{c["about"]}: {said}',
                     evidence=[dict(detail=[dict(reference=url) for url in pages])], meta=_tags(False))
            if implicated:
                r['implicated'] = [dict(reference=url) for url in implicated]
            add(_urn(packet_id, f'conflict:{c["id"]}'), r, 'found by comparing the records of this packet', sources=[source(url) for url in pages])

    tags = [dict(system='urn:frs:identity-check', code=covered['check'], display=identity.check_text(covered)),
            dict(system='urn:frs:identity-limit', code='no-identity-no-check', display=identity.limit_text(covered))]
    if accepted:
        if conflicts:
            tags.append(dict(system='urn:frs:waiting-for-review', code='conflict', display=f'{len(conflicts)} conflicts are waiting for review'))
        tags += [dict(system='urn:frs:waiting-for-review', code=kind, display=f'{n} {kind} mentions are waiting for review, not in this bundle')
                 for kind, n in sorted(waiting['kinds'].items())]
        if left_out:
            tags.append(dict(system='urn:frs:bundle-note', code='not-affirmed-left-out', display=f'{left_out} negated, family, historical or uncertain mentions are in no bundle'))
    else:
        tags.append(dict(system='urn:frs:bundle-note', code='nothing-here-is-accepted'))
    return dict(resourceType='Bundle', id=packet_id if accepted else f'{packet_id}-review', meta=dict(tag=tags), type='collection', entry=entries + proofs)


ELEMENT = {'lab': 'Observation.valueQuantity', 'vital': 'Observation.valueQuantity', 'condition': 'Condition.code',
           'medication': 'MedicationStatement.medicationCodeableConcept', 'allergy': 'AllergyIntolerance.code', 'procedure': 'Procedure.code',
           'immunisation': 'Immunization.vaccineCode'}


def _set_targets(packet_id, facts, known, yes, no, members):
    """Stage 7 field `fhir_target`: the file, resource element and resource id a fact became, or why it was written nowhere."""
    for f in facts:
        if f.kind not in BUILDERS:
            f.fhir_target = f'not written: no resource is built for a {f.kind} mention'
        elif f.doc_id not in known:
            f.fhir_target = 'not written: its document is not in the packet'
        elif UNTRACEABLE & set(f.review_reasons):
            f.fhir_target = 'not written: its quoted text cannot be traced to the page'
        elif f.context != 'affirmed':
            f.fhir_target = f'not written: the mention is marked {f.context}'
    for name, groups in (('bundle.json', yes), ('review_bundle.json', no)):
        for how, group in groups:
            resource = _urn(packet_id, 'fact:' + group[0].fact_id)[9:]
            for f in (m for x in group for m in members[x.fact_id]):
                element = 'Observation.component.valueQuantity' if how == 'pressure' else ELEMENT[f.kind]
                f.fhir_target = f'{name}: {element} (resource {resource})'


def run(packet_id, documents, facts, code='', recorded=None, conflicts=(), who=None):
    """(bundle of accepted facts, bundle of the facts waiting for review). conflicts: what policy.run found. who: what the identity check found
    (identity.analyse / apply), or None when it did not run: both bundles say how far it reached and what it cannot do."""
    recorded = recorded or datetime.now(timezone.utc).isoformat(timespec='seconds')
    agent = f'record pipeline, code {code or "not recorded"}'
    known = {d['doc_id'] for d in documents}
    usable = [f for f in facts if f.kind in BUILDERS and f.doc_id in known and not UNTRACEABLE & set(f.review_reasons)]
    said = [f for f in usable if f.context == 'affirmed']
    members = collections.defaultdict(list)                               # a record's own fact id -> every mention of it, itself first
    for f in said:
        key = f.merge_id or f.fact_id
        members[key].insert(0 if f.fact_id == key else len(members[key]), f)
    past = [f for f in usable if f.kind == 'condition' and f.context == 'historical']          # Phase 3 item 2: a history-of condition is written to the review bundle only
    for f in past:
        key = f.merge_id or f.fact_id
        members[key].insert(0 if f.fact_id == key else len(members[key]), f)
    groups = _groups([f for f in said if not f.merge_id or f.merge_id == f.fact_id]) + [('past', [f]) for f in past if not f.merge_id or f.merge_id == f.fact_id]
    firm = lambda how, group: how not in ('plain', 'past') and group[0].status == 'accepted'       # a plain vital sign always waits for a person; a past mention never counts as accepted
    yes = [(how, g) for how, g in groups if firm(how, g)]
    no = [(how, g) for how, g in groups if not firm(how, g)]
    waiting = dict(kinds=collections.Counter(x.kind for _, g in no for f in g for x in members[f.fact_id]),
                   reported={x.doc_id for _, g in yes for f in g if f.kind == 'lab' for x in members[f.fact_id]})
    left_out = len(usable) - len(said) - len(past)
    _set_targets(packet_id, facts, known, yes, no, members)
    shared = (members, list(conflicts), {f.fact_id: f for f in facts}, identity.summary(who), (who or {}).get('details'))
    return (_build(packet_id, documents, yes, True, waiting, left_out, agent, recorded, *shared),
            _build(packet_id, documents, no, False, waiting, left_out, agent, recorded, *shared))
