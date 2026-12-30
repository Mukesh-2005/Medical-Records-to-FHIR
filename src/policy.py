"""Stage 7, second part: conflicts and fact merging (docs/POLICY.md). Runs after the review check and before the bundles.

Nothing is deleted: a conflict or a merge only adds links between mentions (`conflicts`, `merge_id`) and can only move a mention to review.
No winner is ever chosen. A packet whose patient could not be told gets neither: "the same patient" cannot be said there.

Signals, none tied to one hospital: a mention's kind, its context mark, the accepted standard code or printed name (a medicine: its RxNorm
ingredient codes, else its name), the printed number, unit, flag, range, strength, form, route and frequency, a date read from the page
(never an inferred one), the page and document it is on, and the identity check's verdicts and birth dates.
"""
import os
import re
from decimal import Decimal, InvalidOperation

import date_scope
from extractor import switches
from extractor.rows import find_dates
from s7_review import LLM_METHOD, MIN_MAPPING_CONFIDENCE, RAPID_SOURCE, UNTRACEABLE, suggestion_only

CONFLICT_REASON = 'conflicts with another record of this packet'
MERGED_UNDATED = 'merged_undated'                       # shows only: the record was joined without any date
UNHEADED = 'date_unheaded'                              # shows only: the date is not on the fact's line and heads no table or block of it (src/date_scope.py)
EVENTS = ('lab', 'vital', 'procedure', 'immunisation')  # merged only with an equal read date on both
STATES = ('condition', 'allergy', 'medication')         # merged with an equal read date, or with none at all
NEGATABLE = ('condition', 'allergy', 'medication', 'procedure', 'immunisation')
IDENTITY_MARKS = {'identity_conflict', 'identity_unresolved'}
TYPES = dict(birth='birth date', sex='sex', strength='medicine strength', measurement='measurement', negation='present and absent', status='condition status',
             allergy_statement='allergy statement', reading='two readings of one row')
DATES_DIFFER = 'dates_differ'                           # M1: the mentions of one allergy print two different read dates; the record has none
DATES_DIFFER_REASON = 'the mentions of this allergy print different dates: the record has no date'
# N1 (Phase 4 item 2, build 3): a printed statement that no allergy is known. Drug-qualified wordings cover only a medicine allergy; the others cover every allergy.
DRUG_STATEMENT = re.compile(r'(?i)\b(?:nkda|no\s+known\s+(?:drug|medication|medicine)\s+allerg\w*|denies\s+(?:any\s+)?(?:known\s+)?(?:drug|medication)\s+allerg\w*)')
ANY_STATEMENT = re.compile(r'(?i)\b(?:no\s+known\s+allerg\w*|nka\b|no\s+allergies\b|allerg\w*\s*[:\-]\s*(?:none|nil|negative)\b|denies\s+(?:any\s+)?(?:known\s+)?allerg\w*)')
_NAMES = []                                             # the vocabulary lists, loaded once: only to tell a medicine (ingredient) allergy from another

TO_MG = {'g': Decimal(1000), 'mg': Decimal(1), 'mcg': Decimal('0.001'), 'ug': Decimal('0.001')}


def name_key(text):
    """A printed name without capitals, punctuation or extra spaces; "%" and "#" stay (they tell a fraction from a count)."""
    return ' '.join(re.findall(r'[^\W_]+|[%#]', str(text or '').lower()))


def read_date(f):
    """The date that counts for this mention, else None: an inferred date is not one, nor is one that is neither on the fact's line nor heads its table."""
    return f.date if f.date and not {'date_inferred', 'date_from_heading', UNHEADED} & set(f.marks) else None


def _accepted_code(f):
    if f.code and not suggestion_only(f.kind, f.mapping_method) and f.mapping_confidence >= MIN_MAPPING_CONFIDENCE and 'form_inferred' not in f.marks:
        return f.code_system, f.code
    return None


def _drug_names(f):
    parts = f.value.get('components')
    return sorted(name_key(c['name']) for c in parts) if parts else [name_key(f.value.get('name'))]


def same_thing(a, b):
    """The same test, drug or condition? A medicine: by ingredient codes, by its name only when one side has none; never by its own code, which
    holds the strength. Everything else: by the accepted code when both have one, else by the printed name."""
    if a.kind != b.kind:
        return False
    if a.kind == 'medication':
        x, y = a.value.get('ingredients'), b.value.get('ingredients')
        return x == y if x and y else _drug_names(a) == _drug_names(b)          # two drugs: both must match
    x, y = _accepted_code(a), _accepted_code(b)
    return x == y if x and y else bool(name_key(a.value.get('name'))) and name_key(a.value.get('name')) == name_key(b.value.get('name'))


def _number(text):
    try:
        return Decimal(str(text))
    except (InvalidOperation, ValueError):
        return str(text)


def _amount(value, unit):
    """(number, unit), grams and micrograms written as milligrams."""
    number, unit = _number(value), str(unit or '').lower()
    head, slash, rest = unit.partition('/')
    if head in TO_MG and isinstance(number, Decimal):
        return number * TO_MG[head], 'mg' + slash + rest
    return number, unit


def strength(f):
    """A medicine's printed strength, comparable, or None."""
    parts = f.value.get('components')
    if parts:
        return tuple(sorted((name_key(c['name']),) + _amount(c['strength_value'], c['strength_unit']) for c in parts))
    value = f.value.get('strength_value')
    return None if value in (None, '') else _amount(value, f.value.get('strength_unit'))


def _unit(value):
    return name_key(value.get('unit_ucum') or value.get('unit')) or str(value.get('unit_ucum') or value.get('unit') or '')


def differ(a, b):
    """Two results of one test on one day: do they disagree? Different number (after conversion when one side has it) or opposite flags.
    Units that cannot be compared are not called different."""
    x, y = a.value, b.value
    flags = {str(x.get('flag') or '')[:1], str(y.get('flag') or '')[:1]}
    if flags == {'H', 'L'}:
        return True
    if _unit(x) == _unit(y):
        return _number(x.get('value')) != _number(y.get('value')) or (x.get('comparator') or '') != (y.get('comparator') or '')
    for one, other in ((x, y), (y, x)):
        new = one.get('converted')
        if new and name_key(new['unit']) == _unit(other):
            there, here = _number(other.get('value')), _number(new['value'])
            if isinstance(there, Decimal) and isinstance(here, Decimal):
                return abs(here - there) > Decimal(1).scaleb(there.as_tuple().exponent)          # beyond the last printed digit
    return False


def same_value(a, b):
    """May two mentions of one thing carry one value? A missing flag or range contradicts nothing; a missing strength, form, route or frequency
    equals only a missing one."""
    x, y = a.value, b.value
    if a.kind in ('lab', 'vital'):
        if (_number(x.get('value')), x.get('comparator') or '', _unit(x)) != (_number(y.get('value')), y.get('comparator') or '', _unit(y)):
            return False
        return all(x.get(k) is None or y.get(k) is None or _number(x[k]) == _number(y[k]) for k in ('ref_low', 'ref_high')) \
            and (not x.get('flag') or not y.get('flag') or x['flag'] == y['flag'])
    if a.kind == 'medication':
        return strength(a) == strength(b) and all(name_key(x.get(k)) == name_key(y.get(k)) for k in ('dose_form', 'route', 'frequency'))
    if a.kind == 'condition':                                    # K5: two different printed statuses are never one record; a missing one contradicts nothing
        return not x.get('status') or not y.get('status') or x['status'] == y['status']
    return True


def same_date(a, b):
    if {'date_inferred', 'date_from_heading'} & (set(a.marks) | set(b.marks)):             # never, neither as dated nor as undated
        return False
    if a.date and b.date and a.date != b.date:                   # a date that fails the table test counts as none, but two printed dates never agree
        return False
    x, y = read_date(a), read_date(b)
    if a.kind in EVENTS:
        return bool(x) and x == y
    if x or y:
        return x == y
    # no date on either (owner, 2026-12-17): both current or both past history, never negated, family or uncertain; a medicine needs a strength
    return a.context in ('affirmed', 'historical') and (a.kind != 'medication' or strength(a) is not None)


def mergeable(a, b):
    return (a.kind == b.kind and a.context == b.context and ('stopped' in a.marks) == ('stopped' in b.marks)
            and same_thing(a, b) and same_value(a, b) and same_date(a, b))


def _usable(f, documents):
    return (f.kind in EVENTS + STATES and f.doc_id in documents and not UNTRACEABLE & set(f.review_reasons)
            and not f.value.get('half_of_product') and not ('combination' in f.marks and not f.value.get('components')))


def _one_accepted_one_llm(a, b):
    llm = [x.extraction_method.startswith(LLM_METHOD) for x in (a, b)]
    return llm[0] != llm[1] and 'accepted' in (a.status, b.status)


def _clusters(facts):
    """Mentions of one thing: a mention joins the first cluster all of whose members are the same thing."""
    out = []
    for f in facts:
        for group in out:
            if all(same_thing(f, m) for m in group):
                group.append(f)
                break
        else:
            out.append([f])
    return out


def _words(f):
    v = f.value
    if f.kind in ('lab', 'vital'):
        return ' '.join(str(x) for x in (v.get('comparator'), v.get('value'), v.get('unit'), v.get('flag')) if x)
    if f.kind == 'medication' and v.get('strength'):
        return f'{v.get("name")} {v["strength"]}'
    return str(v.get('name') or f.source_text)


def _conflict(kind, about, sides):
    """sides: [(what it says, [mentions])]."""
    rows = [dict(value=value, dates=sorted({f.date for f in group if f.date}), documents=sorted({f.doc_id for f in group}),
                 pages=sorted({f.page for f in group}), facts=[f.fact_id for f in group]) for value, group in sides]
    return dict(type=TYPES[kind], about=about, sides=rows, facts=[i for r in rows for i in r['facts']],
                pages=sorted({p for r in rows for p in r['pages']}))


def _by(group, key):
    sides = {}
    for f in group:
        sides.setdefault(key(f), []).append(f)
    return list(sides.values())


def _strength_conflicts(facts):
    dosed = [f for f in facts if f.kind == 'medication' and f.context == 'affirmed' and strength(f) is not None]
    for group in _clusters(dosed):
        sides = _by(group, strength)
        if len(sides) > 1:
            yield _conflict('strength', group[0].value.get('name'), [(_words(s[0]), s) for s in sides])


def _measurement_conflicts(facts):
    days = {}
    for f in facts:
        if f.kind in ('lab', 'vital') and f.context == 'affirmed' and read_date(f):
            days.setdefault((f.kind, f.date), []).append(f)
    for day in days.values():
        for group in _clusters(day):
            if any(a.doc_id != b.doc_id and differ(a, b) for i, a in enumerate(group) for b in group[i + 1:]):
                yield _conflict('measurement', group[0].value.get('name'), [(_words(s[0]), s) for s in _by(group, _words)])


def _negation_conflicts(facts):
    for group in _clusters([f for f in facts if f.kind in NEGATABLE and f.context in ('affirmed', 'negated')]):
        yes = [f for f in group if f.context == 'affirmed']
        no = [f for f in group if f.context == 'negated']
        if any(a.page != b.page for a in yes for b in no):
            yield _conflict('negation', group[0].value.get('name'), [('present', yes), ('absent', no)])


def _birth_conflicts(who, doc_of):
    """Two birth dates that cannot be the same day, or one that agrees only under a day/month order its document does not show."""
    if not who or who.get('reference') not in ('majority', 'running header'):
        return
    births, swapped = who.get('births') or {}, set(who.get('swapped') or [])
    claims = [(page, set(s)) for page, sets in sorted(births.items()) for s in sets]
    if not swapped and not any(not a & b for i, (_, a) in enumerate(claims) for _, b in claims[i + 1:]):
        return
    sides = {}
    for page, readings in claims:
        sides.setdefault(' or '.join(sorted(readings)), set()).add(page)
    rows = [dict(value=value, dates=[], documents=sorted({doc_of[p] for p in pages if p in doc_of}), pages=sorted(pages), facts=[])
            for value, pages in sorted(sides.items())]
    yield dict(type=TYPES['birth'], about='birth date', sides=rows, facts=[], pages=sorted({p for r in rows for p in r['pages']}))


def _sex_conflicts(who, doc_of):
    """K6: two different sex values on pages that are not quarantined. Sex is never an identity key: this never moves a page or a fact. The values are not
    written anywhere (a disputed value is never written): each side is named by the pages that print it."""
    if not who or who.get('reference') not in ('majority', 'running header'):
        return
    sexes = who.get('sexes') or {}
    sides = {}
    for page, values in sorted(sexes.items()):
        for v in values:
            sides.setdefault(v, set()).add(page)
    if len(sides) < 2:
        return
    names = ('one value', 'a second value', 'a third value', 'a fourth value')
    rows = [dict(value=names[n], dates=[], documents=sorted({doc_of[p] for p in pages if p in doc_of}), pages=sorted(pages), facts=[])
            for n, (_, pages) in enumerate(sorted(sides.items(), key=lambda kv: min(kv[1])))]
    yield dict(type=TYPES['sex'], about='sex', sides=rows, facts=[], pages=sorted({p for r in rows for p in r['pages']}))


def _status_conflicts(facts):
    """K5: one condition, on the same read date or with no date on either, printed with two different statuses on different pages. On different dates it is a change
    over time (active in 2020, resolved in 2024) and no conflict. Both sides stay; no status is chosen."""
    said = [f for f in facts if f.kind == 'condition' and f.context == 'affirmed' and f.value.get('status') and 'date_inferred' not in f.marks]
    for cluster in _clusters(said):
        days = {}
        for f in cluster:
            days.setdefault(read_date(f), []).append(f)
        for day in days.values():
            sides = _by(day, lambda f: f.value['status'])
            if len(sides) > 1 and any(a.page != b.page for a in sides[0] for b in sides[1]):
                yield _conflict('status', day[0].value.get('name'), [(s[0].value['status'], s) for s in sides])


def _to_review(f, conflict_id):
    if conflict_id not in f.conflicts:
        f.conflicts.append(conflict_id)
    if CONFLICT_REASON not in f.review_reasons:
        f.review_reasons.append(CONFLICT_REASON)
    f.status = 'review'


def two_readings(pairs, conflicts):
    """pairs: [(a lab of the normal reading, the row added from the second reading)] that give different numbers for one row: both wait, and the conflict says
    what each reading gave. Appended to `conflicts`, numbered after the others."""
    for first, second in pairs:
        if set(first.conflicts) & set(second.conflicts):             # already the two sides of a conflict found above
            continue
        said = (' (read by the rules)', ' (read by the LLM)') if second.extraction_method.startswith(LLM_METHOD) else (' (first reading)', ' (RapidOCR)' if second.text_source == RAPID_SOURCE else ' (table lines erased)')
        c = _conflict('reading', first.value.get('name'), [(_words(first) + said[0], [first]), (_words(second) + said[1], [second])])
        c['id'] = f'C{len(conflicts) + 1:03d}'
        conflicts.append(c)
        _to_review(first, c['id'])
        _to_review(second, c['id'])


def _names():
    if not _NAMES:
        from extractor import mentions
        _NAMES.append(mentions.Names() if os.path.exists(mentions.DEFAULT_LISTS) else None)
    return _NAMES[0]


def _same_allergy(a, b):
    """M1: the same allergy whatever the date or the page: same thing, same context, same stopped state."""
    return a.context == b.context and ('stopped' in a.marks) == ('stopped' in b.marks) and same_thing(a, b)


def _statements(texts, doc_of):
    """N1: [(page, 'drug' | 'any', iso date on the statement's line or None)] on the pages of the bundle's documents; the drug-qualified wordings first, so that no unqualified match is read inside one."""
    out = []
    for page, lines in sorted(texts.items()):
        if page not in doc_of:
            continue
        text = '\n'.join(lines) if not isinstance(lines, str) else lines
        taken = []
        for kind, pattern in (('drug', DRUG_STATEMENT), ('any', ANY_STATEMENT)):
            for m in pattern.finditer(text):
                if any(m.start() < e and s < m.end() for s, e in taken):
                    continue
                taken.append((m.start(), m.end()))
                start, end = text.rfind('\n', 0, m.start()) + 1, text.find('\n', m.end())
                days = find_dates(text[start:end if end >= 0 else len(text)])
                out.append((page, kind, days[0][0] if days else None))
    return out


def _covers(kind, day, f, names):
    """Does a statement say the opposite of this listed (affirmed) allergy? An allergy dated after the statement is no contradiction; a drug-qualified statement covers a medicine only."""
    if day and f.date and f.date > day:
        return False
    if kind == 'any':
        return True
    return bool(names and names.which(name_key(f.value.get('name') or f.source_text)) & {'ingredient'})


def _allergy_statement_conflicts(facts, texts, doc_of):
    """N1: one conflict per packet when a statement that no allergy is known stands on a page of the bundle and an affirmed allergy of the packet is covered by it. Both sides wait."""
    if not texts or not switches.on('n1'):
        return
    said = _statements(texts, doc_of)
    if not said:
        return
    names = _names()
    listed = [f for f in facts if f.kind == 'allergy' and f.context == 'affirmed' and not IDENTITY_MARKS & set(f.marks)]
    hit = [f for f in listed if any(_covers(kind, day, f, names) for _, kind, day in said)]
    if not hit:
        return
    pages = sorted({page for page, kind, day in said if any(_covers(kind, day, f, names) for f in hit)})
    statement = dict(value='a statement that no allergy is known', dates=[], documents=sorted({doc_of[p] for p in pages}), pages=pages, facts=[])
    listed_side = _conflict('allergy_statement', 'allergy', [('allergy listed: ' + ', '.join(sorted({name_key(f.value.get('name') or f.source_text) for f in hit})), hit)])['sides'][0]
    rows = [statement, listed_side]
    yield dict(type=TYPES['allergy_statement'], about='allergy', sides=rows, facts=listed_side['facts'], pages=sorted({p for r in rows for p in r['pages']}))


def _scope_dates(facts, texts):
    """Mark a fact whose date is neither on its own line nor heads its table or block (src/date_scope.py): the date then counts as none."""
    for f in facts:
        if UNHEADED in f.marks:
            f.marks.remove(UNHEADED)
        if f.date and 'date_inferred' not in f.marks and f.page in texts and date_scope.basis(f.date, f.span_start, texts[f.page]) is None:
            f.marks.append(UNHEADED)


def run(facts, documents, who, texts=None):
    """Mark conflicts and merges on the facts (changed in place). documents: the packet's documents that are in the bundles; who: the identity
    report; texts: {page: lines of the page text the facts were read from}, to tell which dates belong to their facts.
    -> dict(conflicts=[...], merged_records=, merged_mentions=, merged_undated=)."""
    for f in facts:
        f.merge_id, f.conflicts = None, []
    out = dict(conflicts=[], merged_records=0, merged_mentions=0, merged_undated=0)
    if who and who.get('reference') == 'unresolved':
        return out
    if texts is not None:
        _scope_dates(facts, texts)
    known = {d['doc_id'] for d in documents}
    usable = sorted((f for f in facts if _usable(f, known)), key=lambda f: (f.page, f.span_start, f.fact_id))
    by_id = {f.fact_id: f for f in usable}

    doc_of = {p: d['doc_id'] for d in documents for p in d['pages']}
    found = list(_birth_conflicts(who, doc_of))
    found += [*_strength_conflicts(usable), *_measurement_conflicts(usable), *_negation_conflicts(usable), *_sex_conflicts(who, doc_of), *_status_conflicts(usable), *_allergy_statement_conflicts(usable, texts, doc_of)]     # K6, K5 last: the numbers of the others do not move
    for n, c in enumerate(found, 1):
        c['id'] = f'C{n:03d}'
        for fact_id in c['facts']:
            _to_review(by_id[fact_id], c['id'])
    out['conflicts'] = found

    groups = {}                                                  # kind -> [[mention, ...], ...]
    for f in usable:
        if IDENTITY_MARKS & set(f.marks):
            continue
        for group in groups.setdefault(f.kind, []):
            if any(_one_accepted_one_llm(f, m) for m in group):      # what the LLM read never enters an accepted record
                continue
            if f.kind == 'allergy' and switches.on('m1'):                                               # M1: the date and the page are no obstacle
                joins = all(_same_allergy(f, m) for m in group)
            else:
                joins = f.page not in {m.page for m in group} and all(mergeable(f, m) for m in group)    # two rows of one page stay two
            if joins:
                group.append(f)
                break
        else:
            groups[f.kind].append([f])

    for group in (g for kind in groups.values() for g in kind if len(g) > 1):
        for c in found:                                          # one mention in a conflict: the whole record waits
            if set(c['facts']) & {f.fact_id for f in group}:
                for f in group:
                    _to_review(f, c['id'])
                    if f.fact_id not in c['facts']:
                        c['facts'].append(f.fact_id)
        # the record's own fields: an accepted member first, then one that prints a flag or a range
        rep = min(group, key=lambda f: (f.status != 'accepted', not f.value.get('flag'), f.value.get('ref_low') is None, f.page, f.span_start))
        undated = group[0].kind in STATES and not read_date(group[0])
        if group[0].kind == 'allergy' and switches.on('m1'):                                            # M1 (MM3', round 3): the record is dated only when the members read ONE date
            undated = len({read_date(f) for f in group} - {None}) != 1                                   # no read date, or two different ones: joined without a date, marked as any such record
            if len({read_date(f) for f in group} - {None}) > 1:                                          # two read dates: the record has none, and a person looks
                for f in group:
                    if DATES_DIFFER not in f.marks:
                        f.marks.append(DATES_DIFFER)
                    if DATES_DIFFER_REASON not in f.review_reasons:
                        f.review_reasons.append(DATES_DIFFER_REASON)
                    f.status = 'review'
        for f in group:
            f.merge_id = rep.fact_id
            if undated and MERGED_UNDATED not in f.marks:
                f.marks.append(MERGED_UNDATED)
        out['merged_records'] += 1
        out['merged_mentions'] += len(group)
        out['merged_undated'] += undated
    return out
