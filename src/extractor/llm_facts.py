"""The LLM reader, from what the model listed to facts (docs/llm_reader_design.md sections 3 to 5 and 17): find each fact's place on its page, then join
with the facts of our rules (version A). A fact the LLM read always waits in review; one our rules
accept stays accepted unless the LLM read a different number for it (section 17; s7_review.triage).

Signal of the placement: the page's own words. A fact is kept only if the page prints its words and its number, whatever the hospital or layout."""
import collections
import copy
import re

import identity
import policy
import s3_extract
import s4_code
import s7_review
import status
from extractor import llm_reader, medicines, mentions, rows
from records import Fact, is_read

LISTS = {'conditions': 'condition', 'medications': 'medication', 'allergies': 'allergy', 'labs': 'lab', 'procedures': 'procedure'}
METHOD = f'{s7_review.LLM_METHOD} {llm_reader.MODEL}, prompt {llm_reader.PROMPT_ID}'
NUMERIC = ('lab', 'vital')
TOGETHER, APART, NOT_THERE, NO_RESULT = 1, 2, 3, 4
DROPPED = {NOT_THERE: 'a word or the number is not on the page', NO_RESULT: 'an order state, not a result'}
CONFIDENCE = {TOGETHER: 0.77, APART: 0.64}         # share of right rows on dev packet_02 (NOT BLIND): under the line of acceptance on purpose

STATE = re.compile(r'^(?:completed|done|pending|ordered|scheduled|see\s.*|n/?a|not\s+(?:provided|done|available|performed)|\d+\s+linked\b.*)(?!\w)', re.I)
STATUS = re.compile(r'\s*\((?:resolved|active|inactive|recurrent|completed|current|past|disorder|finding|situation|procedure|substance)\)\s*$', re.I)
NUMBER = re.compile(r'^\s*([<>]?\s*-?\d[\d,]*(?:\.\d+)?)\s*(.*)$')
PRESSURE = re.compile(r'^\s*(\d{2,3})\s*/\s*(\d{2,3})(?!\d)\s*(.*)$')
TOKEN = re.compile(r'[a-z0-9.]+')

# a name that itself says "no" or "family": the model has no other way to mark such a fact
_REL = (r'(?:(?:maternal|paternal|biological|half|older|younger)[\s-]+)*(?:mother|father|mom|dad|parents?|brothers?|sisters?|siblings?|sons?|daughters?|'
        r'grand(?:mother|father|parent)s?|aunts?|uncles?|cousins?|relatives?|family)')
_FH = r'(?:family\s+(?:medical\s+)?(?:history|hx)|fhx|fh(?=\s*(?::|of\b)))'
SAYS = {'negated': (re.compile(r'^\s*(?:no\s+(?:evidence|signs?|history|hx)\s+of|no|denies|denied|negative\s+for|without|absence\s+of)\s+(?=\w)', re.I),
                    re.compile(r'\s*[-:,(]\s*(?:denied|denies|absent|none|negative|ruled\s+out)\s*\)?\s*$', re.I)),
        'family': (re.compile(rf"^\s*(?:{_FH}\s*(?:of\b|for\b|[:,(-])?|{_REL}(?:'s\b|\s*[:,(-]|\s+(?:has|had|have|with|died\s+(?:of|from))\b))\s*(?:(?:a\s+)?(?:history|hx)\s+of\s+)?(?=\w)", re.I),
                   re.compile(rf"\s*(?:[-:,(]|\bin\b)\s*(?:(?:his|her|the|patient's)\s+)?(?:{_FH}|{_REL}(?:\s*(?:,|/|&|\band\b)\s*{_REL})*)\s*\)?\s*$", re.I))}
AGE = re.compile(r'\s*[,(]?\s*(?:diagnosed\s+)?(?:at\s+)?age\s+\d+\s*\)?\s*$', re.I)
NO_ALLERGY = re.compile(r'^\s*(?:nkda|nka)\s*$', re.I)


def own_context(name, kind):
    """-> (the name without its own "no" or "family", its context). "Negative" is a result for a lab, so labs are left alone."""
    if kind in NUMERIC:
        return name, 'affirmed'
    if NO_ALLERGY.match(name):
        return name, 'negated'
    said = set()
    while True:
        for mark, patterns in SAYS.items():
            bare = name
            for pattern in patterns:
                bare = pattern.sub('', bare)
            if bare != name and mark == 'family' or 'family' in said:
                bare = AGE.sub('', bare)
            if bare != name and policy.name_key(bare):
                name = bare
                said.add(mark)
                break
        else:
            return name, 'family' if 'family' in said else 'negated' if said else 'affirmed'


def lab_parts(item):
    """"name: value unit" -> [(name, value, unit)]; a blood pressure pair is two facts."""
    name, _, result = re.sub(r'\s+', ' ', item).strip().partition(':')
    name, result = name.strip(), result.strip()
    pair = PRESSURE.match(result)
    if pair and ('bp' in name.lower() or 'blood pressure' in name.lower()):
        unit = pair.group(3).strip() or None
        return [('Systolic Blood Pressure', pair.group(1), unit), ('Diastolic Blood Pressure', pair.group(2), unit)]
    number = NUMBER.match(result)
    if not number:
        return [(name, result or None, None)]
    return [(name, number.group(1).replace(' ', ''), number.group(2).strip() or None)]


def is_vaccine(name, names):
    words = re.sub(r'[^a-z0-9]+', ' ', name.lower()).split()
    return bool(names and words) and ('vaccine' in names.which(' '.join(words)) or (words[0] in names.vaccine_first and set(words) <= names.vaccine_words))


def _norm(text):
    """The text as small letters, digits and dots, one space between words, and for every character of it its place in `text`."""
    out, at = [], []
    for m in TOKEN.finditer(text.lower()) if len(text.lower()) == len(text) else TOKEN.finditer(''.join(c.lower() if len(c.lower()) == 1 else ' ' for c in text)):
        if out:
            out.append(' ')
            at.append(m.start())
        out += m.group()
        at += range(m.start(), m.end())
    return ''.join(out), at


def _numbers(value, line):
    said = _norm(str(value))[0]
    return [m.span() for m in re.finditer(r'(?<![\d.])' + re.escape(said) + r'(?!\.?\d)', line)] if said else []


def place(name, value, unit, text):
    """-> (case, start, end) of one fact on its page; start and end are None when it is dropped. The quote of case 1 holds the name and the number."""
    if value is not None and STATE.match(f'{value} {unit or ""}'.strip()):
        return NO_RESULT, None, None
    words = _norm(name)[0]
    if not words:
        return NOT_THERE, None, None
    lines, offset, best = [], 0, None
    for raw in text.split('\n'):
        line, at = _norm(raw)
        lines.append((offset, line, at))
        hit = f' {line} '.find(f' {words} ')
        if hit >= 0:
            span = (hit, hit + len(words))
            if value is None:
                return TOGETHER, offset + at[span[0]], offset + at[span[1] - 1] + 1
            near = sorted(_numbers(value, line), key=lambda n: (n[0] < span[1], abs(n[0] - span[1])))      # the first one after the name, else the closest
            near = [n for n in near if n[1] <= span[0] or n[0] >= span[1]] or near
            if near:
                a, b = min(span[0], near[0][0]), max(span[1], near[0][1])
                return TOGETHER, offset + at[a], offset + at[b - 1] + 1
            best = best or (offset + at[span[0]], offset + at[span[1] - 1] + 1)
        offset += len(raw) + 1
    page = ' '.join(line for _, line, _ in lines if line)
    wanted, there = {w.strip('.') for w in words.split()} - {''}, {w.strip('.') for w in page.split()}
    if 'blood pressure' in words and re.search(r'\bbp\b|\bblood pressure\b', page):
        wanted = {'bp'} if re.search(r'\bbp\b', page) else {'blood', 'pressure'}
    elif not wanted or not wanted <= there:
        return NOT_THERE, None, None
    if value is not None and not _numbers(value, page):
        return NOT_THERE, None, None
    if best is None:                                                                # the line that holds most of the name's words, and the number if it can
        def score(entry):
            return len(wanted & {w.strip('.') for w in entry[1].split()}), bool(value is not None and _numbers(value, entry[1]))
        offset, line, at = max(lines, key=score)
        hits = [m.span() for m in re.finditer(r'\S+', line) if m.group().strip('.') in wanted]
        best = offset + at[hits[0][0]], offset + at[hits[-1][1] - 1] + 1
    return (APART, *best)


def _date(kind, text, start, end):
    """Our own date rules at the fact's place: a date of its line; for a measurement or a medicine also one a few lines above it."""
    lines, first = text.split('\n'), text.rfind('\n', 0, start) + 1
    number = text.count('\n', 0, start)
    dates = rows.find_dates(lines[number])
    if kind not in NUMERIC + ('medication',):
        return mentions._date_of(dates, first, start, kind)
    if dates:
        return dates[0][0]
    for above in range(number - 1, max(-1, number - rows.DATE_REACH - 1), -1):
        found = rows.find_dates(lines[above])
        if found:
            return found[-1][0]
    return None


def _medicine(name):
    """The parts of a medicine as the model wrote it."""
    read = medicines.rows_on_line(name)
    if len(read) == 1 and read[0]['start'] == 0:
        keys = ('name', 'strength', 'strength_value', 'strength_unit', 'dose_form', 'route', 'frequency')
        return dict({k: read[0][k] for k in keys}, **{k: read[0][k] for k in ('components', 'brand', 'separator', 'amount') if k in read[0]})
    strength = medicines.STRENGTH.search(name)
    out = dict(name=name, strength=None, strength_value=None, strength_unit=None, dose_form=None, route=None, frequency=None)
    if strength and policy.name_key(name[:strength.start()]):
        out.update(name=name[:strength.start()].strip(' ,:-'), strength=strength.group(), strength_value=strength.group(1), strength_unit=strength.group(2))
    return out


def _measurement(name, value, unit, units):
    comparator, number = '', value
    m = re.fullmatch(r'([<>]?)(-?\d[\d,]*(?:\.\d+)?)', value or '')
    if m:
        comparator, number = m.group(1), re.sub(r'(?<=\d),(?=\d{3}(?!\d))', '', m.group(2))
    code, how = units.normalize(unit) if unit else (None, None)
    return dict(name=name, value=number, comparator=comparator, unit=unit, unit_ucum=None if how == 'repaired' else code, unit_printed=unit, unit_confidence=0.9 if code else 0.0)


def facts_of(packet_id, page, said, names, units, number=0):
    """-> (facts with a place on the page, [dict(fact, reasons)] dropped, counts of the ladder). `said`: what Reader.read returned for the page."""
    out, dropped, cases = [], [], collections.Counter()
    text = page['text']
    for list_name, first_kind in LISTS.items():
        for item in said[list_name]:
            whole = re.sub(r'\s+', ' ', item).strip()
            for name, value, unit in (lab_parts(whole) if first_kind == 'lab' else [(whole, None, None)]):
                if not name:
                    continue
                kind = first_kind
                if kind == 'lab' and rows.VITAL.search(name.lower()):
                    kind = 'vital'
                elif kind in ('medication', 'procedure') and is_vaccine(name, names):
                    kind = 'immunisation'
                name, context = own_context(name, kind)
                name = STATUS.sub('', name)
                case, start, end = place(name, value, unit, text)
                cases[case] += 1
                kept = case in CONFIDENCE
                f = Fact(fact_id=f'{packet_id}-L{number + len(out) + len(dropped) + 1:04d}', kind=kind, packet_id=packet_id, doc_id=page['doc_id'], page=page['page'],
                         span_start=start if kept else 0, span_end=end if kept else 0, source_text=text[start:end] if kept else whole,
                         value=_measurement(name, value, unit, units) if kind in NUMERIC else _medicine(name) if kind == 'medication' else dict(name=name),
                         date=_date(kind, text, start, end) if kept else None, context=context, text_source=page['text_source'], extraction_method=METHOD,
                         extraction_confidence=CONFIDENCE.get(case, 0.0), marks=['llm_words_apart'] if case == APART else [])
                if not kept:
                    dropped.append(dict(fact=f, reasons=['read by the LLM: ' + DROPPED[case]]))
                elif not any(_same(f, g) and _overlap(f, g) for g in out):              # "Fever" and "Fever (resolved)" at one place are one fact
                    out.append(f)
    return out, dropped, cases


def _group(kind):
    return 'measurement' if kind in NUMERIC else kind


def _value(f):
    return (policy._number(f.value.get('value')), f.value.get('comparator') or '') if f.kind in NUMERIC else None


def _overlap(a, b):
    return a.span_start < b.span_end and b.span_start < a.span_end


def _same(a, b):
    """One fact, on one page: same kind, same name, same number, both said of the patient or both not."""
    return a.page == b.page and _group(a.kind) == _group(b.kind) and a.context == b.context and policy.name_key(a.value.get('name')) == policy.name_key(b.value.get('name')) and _value(a) == _value(b)


def _same_place(rule, llm):
    """The same words read by both under another name. Only for a rule fact that stays in any case."""
    kinds = _group(rule.kind) == _group(llm.kind) or rule.kind == 'immunisation' and llm.kind in ('medication', 'procedure')
    return rule.page == llm.page and kinds and rule.context == llm.context and _value(rule) == _value(llm) and _overlap(rule, llm)


def disputed(rule, llm):
    """The LLM's facts that give another number for this one: same page and name, and none of them has the rule's number."""
    if rule.kind not in NUMERIC:
        return []
    named = [e for e in llm if e.page == rule.page and e.kind in NUMERIC and policy.name_key(e.value.get('name')) == policy.name_key(rule.value.get('name'))]
    return [] if any(_value(e)[0] == _value(rule)[0] for e in named) else [e for e in named if not isinstance(_value(e)[0], str)]


def join(rules, llm, accepted, failed):
    """Version A. rules: every fact of our rules; accepted: the ids of those they would accept today; failed: the pages the LLM did not read.
    A rule fact stays if the LLM read it too, or it is a vaccine, or accepted today, or on a failed page. -> (facts, rule facts taken out, [(rule fact, LLM fact)] that disagree)."""
    kept, out, pairs, joined = [], [], [], set()
    for f in rules:
        stays = f.kind == 'immunisation' or f.fact_id in accepted or f.page in failed
        twins = [e for e in llm if id(e) not in joined and (_same(f, e) or stays and _same_place(f, e))]
        if not stays and not twins:
            out.append(f)
            continue
        joined.update(id(e) for e in twins)
        others = disputed(f, llm) if f.fact_id in accepted and not twins else []
        f.marks = list(f.marks) + ['llm_other_number'] * bool(others) + ['llm_agreed'] * bool(twins) + ['llm_failed_page'] * (f.page in failed)
        kept.append(f)
        pairs += [(f, e) for e in others]
    left = [e for e in llm if id(e) not in joined]
    return kept + left, out, [(f, e) for f, e in pairs if id(e) not in joined]


def accepted_today(packet_id, facts, pages, extract_pages, documents, who):
    """The ids of the rule facts that would be accepted without the LLM, conflicts included. Works on copies: nothing is changed."""
    trial = copy.deepcopy(facts)
    s7_review.triage(packet_id, trial, pages, extract_pages)
    policy.run(trial, documents, who, {p['page']: p['text'].split('\n') for p in extract_pages})
    return {f.fact_id for f in trial if f.status == 'accepted'}


def by_rules(facts, extract_pages, why):
    """Nothing could be read by the LLM: every fact of our rules stays as it is, and every page is a failed page."""
    pages = {p['page']: why for p in extract_pages if p['doc_id'] is not None and is_read(p['fate']) and p['text'].strip()}
    for f in facts:
        f.marks = list(f.marks) + ['llm_failed_page']
    return dict(facts=facts, held=[], rejected=[], rules_only=[], pairs=[], failed=pages, counts=dict(pages_sent=0))


def sendable(extract_pages, verdict):
    """The pages the LLM is asked about: read pages with text that are not held as another patient's."""
    return [p for p in extract_pages if p['doc_id'] is not None and is_read(p['fate']) and p['text'].strip() and verdict.get(p['page']) != 'quarantined']


def give_rows(added, joined, dropped):
    """added: table rows only the second OCR reader gave (rapid_rows.py; its names have no spaces). What the LLM lists with the same page, name and number is
    that row: the added row stays, marked, and still waits in review. -> (the other facts, the other dropped ones)."""
    def row(e):
        if e.kind not in NUMERIC or not e.extraction_method.startswith(s7_review.LLM_METHOD):
            return None
        key = lambda f: (f.page, policy.name_key(f.value.get('name')).replace(' ', ''), _value(f))
        return next((f for f in added if key(f) == key(e)), None)
    twins = [f for f in map(row, joined + [d['fact'] for d in dropped]) if f is not None]
    for f in added:
        if any(f is t for t in twins):
            f.marks = list(f.marks) + ['llm_agreed']
    return [e for e in joined if row(e) is None], [d for d in dropped if row(d['fact']) is None]


def run(packet_id, reader, facts, pages, extract_pages, documents, who, added=(), under={}):
    """The LLM step of one packet, after the identity check: a page held as another patient's is never sent. facts: the rules' facts of the other pages.
    added, under: the table rows only the second OCR reader gave, and {page: those rows as text}, which goes under the page's own text.
    -> dict(facts, held, rejected, rules_only, pairs, failed: {page: why}, counts)."""
    if not who:
        return by_rules(facts, extract_pages, 'not asked: the check whose page it is did not run')
    names = s3_extract.load_names()
    if not s3_extract._UNITS:
        s3_extract._UNITS.append(s3_extract.Units())
    in_bundle = [d for d in documents if who['documents'].get(d['doc_id']) != 'quarantined']
    kind_of = {d['doc_id']: d.get('type') or 'unknown' for d in documents}
    send = sendable(extract_pages, who['verdict'])
    found, dropped, failed, cases, empty = [], [], {}, collections.Counter(), 0
    for n, page in enumerate(send, 1):
        said, why = reader.read(page['page'], kind_of.get(page['doc_id'], 'unknown'), page['text'] + under.get(page['page'], ''))
        if why:
            failed[page['page']] = why
        new, gone, c = facts_of(packet_id, page, said, names, s3_extract._UNITS[0], len(found) + len(dropped))
        empty += not why and not any(said.values())
        found += new
        dropped += gone
        cases += c
        reader.say(f'      LLM: page {n} of {len(send)}')
    found, rejected = s3_extract.check_quotes(packet_id, found, extract_pages)
    if found:
        found, _ = s3_extract.mark_context(found, extract_pages)
        for f in found:                                                             # the heading a fact stands under, as for a rule fact
            f.section = f.section or next((s3_extract.blocks.section_at(p['blocks'], f.span_start) for p in send if p['page'] == f.page and p.get('blocks') is not None), None)
        found = status.read(s4_code.run(found), extract_pages)
        found, held = identity.apply(packet_id, found, pages, extract_pages, documents)[:2]
    else:
        held = []
    accepted = accepted_today(packet_id, facts, pages, extract_pages, in_bundle, who)
    joined, out, pairs = join(facts, found, accepted, failed)
    joined, dropped = give_rows(added, joined, dropped)
    pairs = [(f, e) for f, e in pairs if any(e is j for j in joined)]
    counts = dict(pages_sent=len(send), pages_failed=len(failed), pages_without_facts=empty, llm_facts=sum(cases.values()), words_together=cases[TOGETHER], words_apart=cases[APART],
                  dropped_not_on_page=cases[NOT_THERE], dropped_no_result=cases[NO_RESULT], rule_facts_kept=len(facts) - len(out), rule_facts_taken_out=len(out),
                  read_by_both=sum('llm_agreed' in f.marks for f in joined), numbers_that_disagree=len(pairs))
    return dict(facts=joined, held=held, rejected=dropped + rejected, rules_only=out, pairs=pairs, failed=failed, counts=counts)
