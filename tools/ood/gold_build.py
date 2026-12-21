"""Phase 2 Step 2.4: build the gold table (the true facts) for packets. NOT an extractor: nothing here may be reused by Step 2.5
or by the naive baseline (owner's rule, 2026-12-10); the patterns and lists below exist only to find true facts on pages.

A gold fact is one fact in one document: kind, name (+ other accepted names), value, unit, date, context, origin, and the packet
pages where it is printed. Only facts that can be found on the packet's pages become gold ("findable facts"). Two kinds of left-over
are kept apart, so every recall figure can be reported next to them:
  unfound        there is EVIDENCE the packet prints the fact (its name and its date together, or the truth file says so) but the
                 rest (the value) could not be confirmed on the page;
  not printed    (chart) name and date are on a dashboard page that draws the series as a chart; the value is not printed text, so the
                 fact is not findable and is neither gold nor unfound (reported on its own line);
  not evidenced  only its name is seen (a repeated test such as a weight has many dated measurements, a chart prints a few);
                 whether this instance is printed cannot be told, so it is counted but is neither gold nor unfound.

Sets:
  own bundles   from the existing page-level truth files (printed text, so nothing is unfound by construction).
  dev / sealed  benchmark_a: the patient's FHIR record, located on the pool document's own text (the digital twin of each page);
                source_b: the document's ground-truth row, located the same way. Wrong-patient documents go to `foreign`.

Locating a FHIR fact on a page (docs/gold_builder_design.md, built 2026-12-20; the rules for dates and values are in gold_layout.py):
  1. the name (bracket tag removed) must appear as a whole phrase; a name inside a longer record name of the same kind is not one;
  2. a printed name gets at most one date, from where it sits on the page (its line, its entry, the column beside it, the heading);
  3. it goes to the record with that name AND that date (and, if measured, that printed value), never by the order of the records.
     A record takes every printed copy that matches it. A date on the entry that no record holds gives no row and is listed;
  4. no printed date: a measured value gives a row with an empty date; another kind gives a row only if the patient has exactly one
     record of that name (date left empty).
"""
import collections
import glob
import json
import os
import re

import pymupdf

import fact_rules as R
import gold_layout as L

BP_NAMES = ('systolic blood pressure', 'diastolic blood pressure')
# Step 2.6a: the codes of the two halves of a blood pressure, from the HL7 FHIR Vital Signs profile (the source gives only the panel's code).
BP_CODES = (['LOINC', '8480-6'], ['LOINC', '8462-4'])
SYSTEMS = {'http://snomed.info/sct': 'SNOMED', 'http://loinc.org': 'LOINC', 'http://www.nlm.nih.gov/research/umls/rxnorm': 'RxNorm',
           'http://hl7.org/fhir/sid/cvx': 'CVX', 'http://hl7.org/fhir/sid/icd-10-cm': 'ICD10CM'}
UCUM = 'http://unitsofmeasure.org'
# Dashboard pages of the known datasets draw each series as a chart and print only the latest value: older points are NOT printed text.
ALLERGY_LOOKBACK = 400
ALLERGY_HEADING = re.compile(r'\ballerg(y|ies)\b')
LAB_NAME_NEXT = re.compile(r'\s*ige\b')
HEADER_MARKER = None      # the end of the pool documents' running header (a compiled regex); not stored here: see _header_marker()


def _header_marker():
    """The text that ends the running header of the pool documents is NOT stored in this repository: give it as a regular
    expression in the environment variable OOD_HEADER_MARKER (tests set HEADER_MARKER directly)."""
    if HEADER_MARKER is not None:
        return HEADER_MARKER
    pattern = os.environ.get('OOD_HEADER_MARKER')
    if not pattern:
        import warnings
        warnings.warn('OOD_HEADER_MARKER is not set: no running header is recognised, so title lines are not told apart from entries')
        return re.compile(r'(?!x)x')
    return re.compile(pattern)
TITLE_REACH = 120                                              # a title line starts within this many characters after the running header
DATE_ISO = re.compile(r'\d{4}-\d\d-\d\d')
QUESTION_CUE = re.compile(r'\byes (or )?no\b')
QUESTION_NUMBER = re.compile(r'\b\d{1,2}\s+$')
CHART_PAGE = re.compile(r'adaptive display scale|recorded series')


# ---------------------------------------------------------------- own bundles

def own_gold(truth):
    """Gold rows from one own bundle's truth file -> (rows, skipped counts by truth type)."""
    rows, skipped = [], collections.Counter()

    def add(f, kind, name, alt=(), value=None, unit=None, date=None, context='affirmed', codes=None, printed=None):
        if codes is None:
            codes = [[f.get('system'), f['code']]] if f.get('code') else []
        if printed is None:                                       # what the page says (the name may be an expansion of it)
            printed = f.get('printed_name') or f.get('printed') or name
        rows.append(dict(kind=kind, doc=f['doc_id'], pages=[f['bundle_page']], name=name,
                         alt_names=[a for a in alt if isinstance(a, str) and a and a != name], value=value, unit=unit, date=date,
                         context=context, origin=f.get('source') or 'synthea', code=f.get('code'),
                         codes=codes, printed=printed,
                         unit_code=(f.get('si_conversion') or {}).get('to_unit') or f.get('ucum_unit')))      # the unit as PRINTED (some are converted to SI)

    def vital(f, name, value, unit, date):
        m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*', str(value))
        if m and 'blood pressure' in name.lower():
            for half in (0, 1):
                add(f, 'vital_sign', BP_NAMES[half], (), m.group(half + 1), unit, date, codes=[BP_CODES[half]], printed=BP_NAMES[half])
        else:
            add(f, 'vital_sign', name, (), str(value), unit, date)

    short = dict(bp='Blood pressure', hr='Heart rate', rr='Respiratory rate')
    for f in truth['facts']:
        t = f['type']
        if t in ('lab_result', 'lab_mention'):
            add(f, 'lab_result', f['printed_name'], [f.get('loinc_display')], f['value_printed'], f.get('printed_unit') or f.get('ucum_unit'), f.get('collected'))
        elif t == 'vital_sign':
            vital(f, f['printed_name'], f['value_printed'], f.get('unit'), f.get('date'))
        elif t == 'vital':
            word = f['printed'].split()[0].lower()
            if word in short:
                vital(f, short[word], f['value'], f.get('unit'), None)
            else:
                skipped[t] += 1
        elif t in ('condition', 'history_condition'):
            printed = f['printed']
            plain = re.sub(r'^[A-Z]\d{2}(?:\.\w+)?\s+', '', printed)
            add(f, 'condition', f.get('expansion') or plain, [printed, plain, f.get('fhir_display')], date=f.get('onset'),
                context='history' if t == 'history_condition' else 'affirmed', printed=plain)
        elif t == 'negated_finding':
            add(f, 'condition', f.get('expansion') or f['printed'], [f['printed']], context='negated')
        elif t == 'family_history':
            add(f, 'condition', f.get('expansion') or f['printed'], [f['printed']], context='family')
        elif t == 'symptom':
            add(f, 'condition', f.get('expansion') or f['printed'], [f['printed']])
        elif t in ('medication', 'medication_prior', 'medication_given'):
            add(f, 'medication', f['printed'], [f.get('fhir_display')])
        elif t == 'allergy':
            if f.get('none_recorded'):
                skipped['allergy: none recorded'] += 1
            else:
                add(f, 'allergy', f['printed'], [f.get('expansion')])
        elif t == 'procedure':
            add(f, 'procedure', f['printed'], [f.get('fhir_display'), f.get('abbr')])
        elif t == 'immunization':
            add(f, 'immunization', f['printed'], [f.get('fhir_display')], date=f.get('date'))
        else:
            skipped[t] += 1
    for n, r in enumerate(rows, 1):
        r['id'] = f'g{n:05d}'
    return rows, skipped


# ---------------------------------------------------------------- FHIR (benchmark_a)

def _text(cc):
    cc = cc or {}
    coding = (cc.get('coding') or [{}])[0]
    return coding.get('display') or cc.get('text') or ''


def _codes(cc):
    """Every coding of a concept as [system, code], standard systems by their short name."""
    return [[SYSTEMS.get(c.get('system'), c.get('system')), c['code']] for c in (cc or {}).get('coding') or [] if c.get('code')]


def fhir_candidates(bundle):
    """Facts of the seven kinds in a patient's FHIR bundle: dicts of kind, name, value, unit, date, code. Duplicates collapsed."""
    by_url = {e.get('fullUrl'): e['resource'] for e in bundle['entry']}
    found = []

    def add(kind, name, value=None, unit=None, date=None, code=None, aliases=(), codes=(), unit_code=None):
        if name:
            found.append(dict(kind=kind, name=name, value=value, unit=unit, date=(date or '')[:10] or None, code=code, codes=list(codes), unit_code=unit_code,
                              aliases=[a for a in aliases if a and a.lower() != name.lower()]))

    for e in bundle['entry']:
        r = e['resource']
        t = r['resourceType']
        if t == 'Condition':
            add('condition', _text(r.get('code')), date=r.get('onsetDateTime') or r.get('recordedDate'), codes=_codes(r.get('code')))
        elif t == 'Procedure':
            add('procedure', _text(r.get('code')), date=r.get('performedDateTime') or (r.get('performedPeriod') or {}).get('start'), codes=_codes(r.get('code')))
        elif t == 'Immunization':
            add('immunization', _text(r.get('vaccineCode')), date=r.get('occurrenceDateTime'), codes=_codes(r.get('vaccineCode')))
        elif t == 'AllergyIntolerance':
            add('allergy', _text(r.get('code')), date=r.get('onsetDateTime') or r.get('recordedDate'), codes=_codes(r.get('code')))
        elif t == 'MedicationRequest':
            cc = r.get('medicationCodeableConcept')
            if not cc and (r.get('medicationReference') or {}).get('reference') in by_url:
                cc = by_url[r['medicationReference']['reference']].get('code')
            add('medication', _text(cc), date=r.get('authoredOn'), codes=_codes(cc))
        elif t == 'Observation':
            category = ((r.get('category') or [{}])[0].get('coding') or [{}])[0].get('code')
            kind = {'laboratory': 'lab_result', 'vital-signs': 'vital_sign'}.get(category)
            if not kind:
                continue
            panel = _text(r.get('code'))
            parts = [(panel, r.get('valueQuantity'), r.get('code'))] + [(_text(c.get('code')), c.get('valueQuantity'), c.get('code')) for c in r.get('component', [])]
            for name, q, concept in parts:
                if q and q.get('value') is not None:
                    add(kind, name, q['value'], q.get('unit'), r.get('effectiveDateTime'), (r.get('code', {}).get('coding') or [{}])[0].get('code'),
                        aliases=[panel] if r.get('component') else (),      # a record prints "Blood pressure 120/80", not the two component names
                        codes=_codes(concept), unit_code=q.get('code') if q.get('system') == UCUM else None)
    seen, out = {}, []
    for c in found:
        k = (c['kind'], R.name_key(c['name'], c['kind']), c['value'], c['date'])
        if k not in seen:
            seen[k] = c
            out.append(c)
        else:                                                             # the same fact recorded twice: either record's code is right
            seen[k]['codes'] += [x for x in c['codes'] if x not in seen[k]['codes']]
    return out


def _forms_of_value(v):
    forms = set()
    for k in range(0, 10):                      # up to 9 decimals: IgE results print as 0.025542
        s = f'{float(v):.{k}f}'
        forms.add(s)
        if '.' in s:
            forms.add(s.rstrip('0').rstrip('.'))
    return sorted(forms, key=lambda s: (-len(s), s))


def _spans(text, phrase):
    return [m.span() for m in re.finditer(r'(?<![a-z0-9])' + re.escape(phrase) + r'(?![a-z0-9])', text)]


def allergy_role(t, s, e):
    """Where an allergy name is printed: 'entry' (counts), or why it does not count (owner's rule, 2026-12-10). Layout-specific on purpose:
    gold only, built for the known datasets; never enters the pipeline.
      lab name   the name is followed by "IgE" (Peanut IgE Ab ... is a lab test, not an allergy);
      no heading no "allergy/allergies" heading within ALLERGY_LOOKBACK characters before it;
      encounter  an "encounter" lies between that heading and the name (the name is an encounter's reason)."""
    if LAB_NAME_NEXT.match(t[e:e + 12]):
        return 'lab name'
    before = t[max(0, s - ALLERGY_LOOKBACK): s]
    heads = list(ALLERGY_HEADING.finditer(before))
    if not heads:
        return 'no heading'
    return 'encounter' if 'encounter' in before[heads[-1].end():] else 'entry'


def mention_role(t, s, e):
    """Role of a condition or procedure name on a page (owner's rule, 2026-12-10; layout-specific, gold only): 'entry' counts, otherwise
    the name only sits inside
      questionnaire question   a numbered question of a yes/no questionnaire (a "yes no" within 200 characters before it and an item
                               number right before it), or
      title/header line        text right after the running header of the page (within TITLE_REACH characters) with no date between the header
                               and the name: a title, not a dated entry. A page that starts straight with its dated list is not a title.
    A name inside a prose sentence that documents a service counts as an entry: the sentence states the fact."""
    before = t[max(0, s - 200): s]
    if QUESTION_CUE.search(before) and QUESTION_NUMBER.search(before):
        return 'questionnaire question'
    heads = list(_header_marker().finditer(t[:s]))
    if heads and s - heads[-1].end() <= TITLE_REACH and not DATE_ISO.search(t[heads[-1].end(): s]):
        return 'title/header line'
    return 'entry'


_PRIORITY = ('encounter', 'no heading', 'lab name')       # a fact dropped for several reasons is reported under the one closest to passing


def _tag_free(name):
    return re.sub(r'\s+', ' ', R._TAG.sub('', name.strip().lower()))


def _values_in(text, values, bp):
    """The record value printed first in `text` -> the printed form, or None."""
    behind = r'(?<![\d.,\-])' if bp else r'(?<![\d.,/\-])'
    best = None
    for v in values:
        for form in _forms_of_value(v):
            m = re.search(behind + re.escape(form) + r'(?!\d|\.\d|,\d)', text)
            if m and (best is None or (m.start(), -len(form)) < best[0]):
                best = ((m.start(), -len(form)), form, v)
    return (best[1], best[2]) if best else None


def locate(candidates, pages, allergy_stats=None, allergy_dropped=None, mention_stats=None, mention_dropped=None, notes=None):
    """candidates: fhir_candidates(). pages: [(packet page, page text or gold_layout.Page)] of ONE document.
    -> (found rows, unfound rows, not-evidenced count). Rows lack ids and docs. `notes` (a list) collects the printed names whose date
    no record holds, and those whose date the layout cannot tell. The order of `candidates` does not change the rows."""
    pages = [pg if isinstance(pg, L.Page) else L.from_text(n, pg) for n, pg in pages]
    ambiguity = collections.Counter((c['kind'], R.name_key(c['name'], c['kind'])) for c in candidates)
    groups = collections.defaultdict(list)                                # one printed name -> the records that carry it
    for c in candidates:
        groups[c['kind'], _tag_free(c['name'])].append(c)
    for group in groups.values():
        group.sort(key=lambda c: (str(c['date']), str(c['value']), c['name'], str(c['codes'] if 'codes' in c else '')))

    phrases = {key: {key[1]} | {_tag_free(a) for c in group for a in c.get('aliases', [])} for key, group in groups.items()}
    spans = {}                                                            # (page, kind, name) -> [(start, end)]
    for pg in pages:
        hits = [(s, e, key) for key, words in phrases.items() for phrase in words if phrase for s, e in _spans(pg.text, phrase)]
        for s, e, key in sorted(set(hits)):
            inside = any(k[0] == key[0] and k != key and a <= s and e <= b and b - a > e - s for a, b, k in hits)
            if not inside:
                spans.setdefault((pg.number, key), []).append((s, e))
        pg.names = sorted({se for (n, _), found in spans.items() if n == pg.number for se in found})

    def counted(key, occ):
        """The occurrences that count (the title/questionnaire and allergy rules), with their statistics, per record."""
        kind = key[0]
        if kind in ('condition', 'procedure'):
            roles = [mention_role(pg.text, s, e) for pg, s, e in occ]
            for c in groups[key]:
                if mention_stats is not None and occ:
                    if 'entry' in roles:
                        mention_stats[kind + ' kept'] += 1
                    else:
                        mention_stats[kind + ' dropped'] += 1
                        mention_stats[kind + ' dropped: ' + roles[0]] += 1
                        if mention_dropped is not None:
                            mention_dropped.append(dict(kind=kind, name=c['name'], date=c['date'], reason=roles[0], pages=sorted({pg.number for pg, _, _ in occ})))
            return [o for o, r in zip(occ, roles) if r == 'entry']
        if kind != 'allergy':
            return occ
        roles = [allergy_role(pg.text, s, e) for pg, s, e in occ]
        for c in groups[key]:
            if allergy_stats is not None and occ:
                if 'entry' in roles:
                    allergy_stats['kept'] += 1
                else:
                    why = next(r for r in _PRIORITY if r in roles)
                    allergy_stats['dropped'] += 1
                    allergy_stats['dropped: ' + why] += 1
                    if allergy_dropped is not None:
                        allergy_dropped.append(dict(kind='allergy', name=c['name'], reason=why, pages=sorted({pg.number for pg, _, _ in occ})))
        return [o for o, r in zip(occ, roles) if r == 'entry']

    seen = {key: [L.Occurrence(pg, s, e) for pg, s, e in counted(key, [(pg, s, e) for pg in pages for s, e in spans.get((pg.number, key), [])])]
            for key in sorted(groups)}
    read, own = {}, {}                              # occurrence -> (records it can be, printed value) and (its own date, rule)
    for key, found in seen.items():
        group = groups[key]
        for o in found:
            pool, value = group, None
            if key[0] in R.NUMERIC:
                bp = key[1] in BP_NAMES
                hit = next((h for h in (_values_in(z, [c['value'] for c in group], bp) for z in L.value_zone(o)) if h), None)
                value = hit[0] if hit else None
                pool = sorted((c for c in group if hit and value in _forms_of_value(c['value'])), key=lambda c: float(c['value']) != float(value))
            read[id(o)] = pool, value
            own[id(o)] = L.own_date(o, {c['date'] for c in (pool or group) if c['date']})
    dated = collections.defaultdict(list)                                  # page -> occurrences with a date of their own (they end a heading's reach)
    for found in seen.values():
        for o in found:
            if own[id(o)][0]:
                dated[o.page.number].append(o)

    def row(c, pages_, value=None, date=None):
        return dict(kind=c['kind'], name=c['name'], alt_names=[], value=value, unit=c['unit'], date=date, context='affirmed',
                    origin='benchmark_a', code=c['code'], pages=sorted(set(pages_)), codes=c.get('codes', []), unit_code=c.get('unit_code'))

    signature = lambda c: (c['kind'], c['name'], str(c['value']), str(c['date']))
    placed, undated, governed = {}, {}, collections.defaultdict(set)      # governed: (record name) -> {(date, page)} printed on an entry
    for key, found in seen.items():
        group = groups[key]
        numeric = key[0] in R.NUMERIC
        for o in found:
            pool, value = read[id(o)]
            date, how = own[id(o)]
            unclear = date == L.UNCLEAR
            if unclear:
                date = None
                if notes is not None:
                    notes.append(dict(kind=key[0], name=group[0]['name'], page=o.page.number, date=None, why='date unclear'))
            elif date is None:
                over = L.heading(o, dated[o.page.number])
                if over and any(c['date'] == over for c in (pool or group)):     # a heading counts only if the source holds that date
                    date = over
            if date:
                governed[key].add((date, o.page.number))
            if numeric and not value:
                continue
            if date:
                match = [c for c in pool if c['date'] == date] or [c for c in pool if not c['date']]
                if match:
                    c = match[0]
                    entry = placed.setdefault(signature(c), [c, set(), value])
                    entry[1].add(o.page.number)
                elif notes is not None:
                    notes.append(dict(kind=key[0], name=group[0]['name'], page=o.page.number, date=date, why='printed date not in source',
                                      read_as=how or 'heading', at=o.s))
            elif numeric:
                if pool:
                    undated.setdefault((key, value), [pool[0], set()])[1].add(o.page.number)
            elif pool and ambiguity[key[0], R.name_key(pool[0]['name'], key[0])] == 1:
                entry = placed.setdefault(signature(pool[0]) + ('undated',), [pool[0], set(), None])
                entry[1].add(o.page.number)

    found_rows, left, vague = [], [], 0
    for sig, (c, where, value) in placed.items():
        found_rows.append(row(c, where, value, None if sig[-1] == 'undated' else c['date']))
    for (key, value), (c, where) in undated.items():                       # no date printed: which record of this value it is cannot be told
        found_rows.append(row(c, where, value, None))
    found_rows.sort(key=lambda r: (r['kind'], r['name'], str(r['date']), str(r['value']), r['pages']))

    text_of = {pg.number: pg.text for pg in pages}
    for key in sorted(groups):
        for c in groups[key]:
            if signature(c) in placed or signature(c) + ('undated',) in placed or not seen[key]:
                continue
            if c['kind'] in R.NUMERIC:
                where = {page for date, page in governed[key] if date == c['date']}
                if c['date']:
                    where |= {o.page.number for o in seen[key] if CHART_PAGE.search(o.page.text) and any(f in o.page.text for f in R.date_forms(c['date']))}
                if where:
                    r = row(c, where, c['value'])
                    if all(CHART_PAGE.search(text_of[p]) for p in r['pages']):
                        r['not_printed'] = 'chart'                    # name and date are on a dashboard, the value is only a chart point
                    left.append(r)
                    continue
                if any(k == key and val in _forms_of_value(c['value']) for k, val in undated):
                    continue
            vague += 1
    return found_rows, left, vague


# ---------------------------------------------------------------- source_b

SOURCE_B_FIELDS = (('principal_diagnosis', 'condition', None), ('principal_diagnosis_or_problem', 'condition', None),
                    ('additional_diagnoses', 'condition', '|'), ('medications', 'medication', '|'), ('new_medications', 'medication', '|'),
                    ('medications_prescribed', 'medication', '|'), ('allergies', 'allergy', ';'), ('procedure', 'procedure', None))


def source_b_row_for(pages_text, rows):
    """The ground-truth row whose document_id is printed on the document, or None."""
    hits = [r for r in rows if r.get('document_id') and r['document_id'] in pages_text]
    return hits[0] if len(hits) == 1 else None


def source_b_gold(row, pages):
    """pages: [(packet page, text)]. -> (found rows, unfound rows)."""
    found, left = [], []
    texts = [(p, re.sub(r'\s+', ' ', t.lower())) for p, t in pages]
    for field, kind, sep in SOURCE_B_FIELDS:
        value = row.get(field)
        if not value:
            continue
        for item in ([v.strip() for v in value.split(sep)] if sep else [value.strip()]):
            if not item or item.lower() in ('none', 'nil', 'n/a', 'nkda'):
                continue
            hit = [p for p, t in texts if _spans(t, re.sub(r'\s+', ' ', item.lower()))]
            code = row.get('principal_icd') if field == 'principal_diagnosis' else None
            r = dict(kind=kind, name=item, alt_names=[], value=None, unit=None, date=None, context='affirmed', origin='source_b',
                     code=code, pages=hit, codes=[['ICD10CM', code]] if code else [])
            (found if hit else left).append(r)
    return found, left


# ---------------------------------------------------------------- dev / sealed packets

def pool_pages(pool_dir, rec):
    """(text, positioned lines) of each page of a pool document's digital twin (its own text, not OCR)."""
    with pymupdf.open(os.path.join(pool_dir, rec['files']['digital'])) as pdf:
        return [L.from_pdf(i + 1, p) for i, p in enumerate(pdf)]


def pool_text(pool_dir, rec):
    """Text of each page of a pool document's digital twin (its own text, not OCR)."""
    with pymupdf.open(os.path.join(pool_dir, rec['files']['digital'])) as pdf:
        return [p.get_text() for p in pdf]


def build_packet_gold(key, pool_dir, raw_dir, caches=None):
    """-> gold dict for one packet. Needs pool_doc on every document of the key (tools/ood/link_pool.py)."""
    caches = {} if caches is None else caches
    pool = caches.setdefault('pool', {d['id']: d for d in json.load(open(os.path.join(pool_dir, 'pool.json'), encoding='utf-8'))['documents']})
    if 'source_b' not in caches:
        caches['source_b'] = [json.loads(l) for l in open(os.path.join(raw_dir, 'source_b', 'ground_truth.jsonl'), encoding='utf-8')]
    facts, unfound, not_printed, foreign, vague, excluded = [], [], [], [], collections.Counter(), collections.Counter()
    allergy_rule, allergy_dropped = collections.Counter(), []
    mention_rule, mention_dropped = collections.Counter(), []
    notes = []
    for d in key['documents']:
        if 'pool_doc' not in d:
            raise ValueError('answer key has no pool_doc: run link_pool.py first')
        rec = pool[d['pool_doc']]
        text = pool_text(pool_dir, rec)
        pages = list(zip(d['pages'], text))
        if rec['source'] == 'benchmark_a':
            pid = rec['person'].split(':')[-1]
            if pid not in caches:
                path = glob.glob(os.path.join(raw_dir, 'benchmark_a', 'data', 'fhir', 'patients', f'*{pid}.json'))[0]
                caches[pid] = fhir_candidates(json.load(open(path, encoding='utf-8')))
            stats, dropped, m_stats, m_dropped = collections.Counter(), [], collections.Counter(), []
            placed = pool_pages(pool_dir, rec)
            for number, page in zip(d['pages'], placed):
                page.number = number
            n_notes = []
            ok, left, n_vague = locate(caches[pid], list(zip(d['pages'], placed)), stats, dropped, m_stats, m_dropped, n_notes)
            if not d.get('wrong_patient'):
                notes += [dict(r, doc=d['doc']) for r in n_notes]
                vague['benchmark_a'] += n_vague
                allergy_rule.update(stats)
                allergy_dropped += [dict(r, doc=d['doc']) for r in dropped]
                mention_rule.update(m_stats)
                mention_dropped += [dict(r, doc=d['doc']) for r in m_dropped]
        else:
            row = source_b_row_for(' '.join(text), caches['source_b'])
            ok, left = source_b_gold(row, pages) if row else ([], [])
            if not row:
                excluded['source_b document with no matching truth row'] += 1
        charts = [r for r in left if r.get('not_printed')]
        left = [r for r in left if not r.get('not_printed')]
        for rows, target in ((ok, foreign if d.get('wrong_patient') else facts), (left, [] if d.get('wrong_patient') else unfound),
                             (charts, [] if d.get('wrong_patient') else not_printed)):
            for r in rows:
                r['doc'] = d['doc']
                target.append(r)
    for n, r in enumerate(facts, 1):
        r['id'] = f"{key['packet']}-g{n:05d}"
    return dict(packet=key['packet'], facts=facts, unfound=unfound, not_printed=not_printed, foreign=foreign, excluded=dict(excluded), not_evidenced=dict(vague), allergy_rule=dict(allergy_rule), allergy_dropped=allergy_dropped, mention_rule=dict(mention_rule), mention_dropped=mention_dropped,
                date_unclear=[n for n in notes if n['why'] == 'date unclear'], printed_not_in_source=[n for n in notes if n['why'] != 'date unclear'])
