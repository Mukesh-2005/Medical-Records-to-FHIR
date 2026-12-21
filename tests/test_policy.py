"""docs/POLICY.md: conflicts, merging, the day/month rule and how they appear in the output, on made-up facts and pages."""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import identity
import policy
import s5_fhir
import s6_store
from records import Fact

DOCS = [dict(doc_id='D1', pages=[1, 2], type='lab_report', type_confidence=0.9, boundary_confidence=1.0, doubts=[]),
        dict(doc_id='D2', pages=[3, 4], type='discharge_summary', type_confidence=0.9, boundary_confidence=1.0, doubts=[])]
WHO = dict(reference='majority', births={}, swapped=[])


def fact(n, kind='condition', page=1, value=None, status='accepted', context='affirmed', date=None, marks=(), **more):
    doc = 'D1' if page <= 2 else 'D2'
    return Fact(fact_id=f'F{n}', kind=kind, packet_id='abc', doc_id=doc, page=page, span_start=n, span_end=n + 1, source_text=f'w{n}',
                value=value or dict(name='asthma'), status=status, context=context, date=date, marks=list(marks), extraction_method='hand-made',
                extraction_confidence=0.9, **more)


def med(n, page, amount='25', ingredients=('111',), name='zedrine', unit='MG', form='tablet', **more):
    value = dict(name=name, strength=f'{amount} {unit}' if amount else None, strength_value=amount, strength_unit=unit if amount else None,
                 dose_form=form, route=None, frequency=None)
    if ingredients:
        value['ingredients'] = list(ingredients)
    return fact(n, 'medication', page, value, **more)


def lab(n, page, result='4.1', date='2020-01-01', flag=None, unit='mmol/L', **more):
    value = dict(name='potassium', value=result, unit=unit, unit_ucum=unit, comparator='')
    if flag:
        value['flag'] = flag
    return fact(n, 'lab', page, value, date=date, **more)


def run(facts, who=WHO):
    return policy.run(facts, DOCS, who)


# ---------------------------------------------------------------- conflicts
def test_two_strengths_of_one_ingredient_conflict_whatever_the_name_says_and_nobody_wins():
    a, b = med(1, 1, '25', name='zedrine'), med(2, 3, '50', name='brandname')
    found = run([a, b])
    (c,) = found['conflicts']
    assert c['type'] == 'medicine strength' and sorted(s['value'] for s in c['sides']) == ['brandname 50 MG', 'zedrine 25 MG']
    assert [a.status, b.status] == ['review', 'review'] and a.conflicts == b.conflicts == ['C001'] and a.merge_id is None
    assert policy.CONFLICT_REASON in a.review_reasons


def test_the_name_is_used_only_without_a_code_and_two_drug_products_need_both_ingredients():
    assert run([med(1, 1, '25', ingredients=None), med(2, 3, '50', ingredients=('999',))])['conflicts']
    assert not run([med(1, 1, '25', ingredients=('111',)), med(2, 3, '50', ingredients=('222',))])['conflicts']
    assert not run([med(1, 1, '25', ingredients=('111', '222')), med(2, 3, '50', ingredients=('111',))])['conflicts']
    assert run([med(1, 1, '25', ingredients=('111', '222')), med(2, 3, '50', ingredients=('111', '222'))])['conflicts']


def test_the_same_amount_in_another_unit_is_one_strength():
    a, b = med(1, 1, '0.5', unit='G', date='2020-01-01'), med(2, 3, '500', unit='MG', date='2020-01-01')
    assert not run([a, b])['conflicts'] and a.merge_id == b.merge_id == 'F1'


def test_a_measurement_conflicts_only_across_documents_on_one_read_date():
    assert run([lab(1, 1, '4.1'), lab(2, 3, '5.9')])['conflicts'][0]['type'] == 'measurement'
    assert not run([lab(1, 1, '4.1'), lab(2, 2, '5.9')])['conflicts']                                   # one document: serial readings
    assert not run([lab(1, 1, '4.1'), lab(2, 3, '5.9', date='2020-01-02')])['conflicts']
    assert not run([lab(1, 1, '4.1'), lab(2, 3, '5.9', marks=['date_inferred'])])['conflicts']           # an inferred date is not a date
    assert run([lab(1, 1, '4.1', flag='H'), lab(2, 3, '4.1', flag='L')])['conflicts']


def test_present_on_one_page_and_absent_on_another():
    yes, no = fact(1, page=1), fact(2, page=3, context='negated', status='review')
    (c,) = run([yes, no])['conflicts']
    assert c['type'] == 'present and absent' and yes.status == 'review' and yes.conflicts == no.conflicts
    assert not run([fact(1, page=1), fact(2, page=1, context='negated', status='review')])['conflicts']
    assert not run([fact(1, page=1), fact(2, page=3, context='family', status='review')])['conflicts']


def test_birth_dates_conflict_when_they_cannot_be_one_day_or_need_a_swap():
    who = dict(WHO, births={1: [['1950-01-02']], 3: [['1950-01-03']]})
    (c,) = run([], who)['conflicts']
    assert c['type'] == 'birth date' and [s['pages'] for s in c['sides']] == [[1], [3]]
    assert not run([], dict(WHO, births={1: [['1950-01-02']], 3: [['1950-01-02']]}))['conflicts']
    assert run([], dict(WHO, births={1: [['1950-01-02']], 3: [['1950-01-02', '1950-02-01']]}, swapped=[3]))['conflicts']


def test_a_packet_whose_patient_is_unknown_gets_neither():
    facts = [med(1, 1, '25'), med(2, 3, '50'), fact(3, page=1), fact(4, page=3)]
    found = run(facts, dict(reference='unresolved', births={}, swapped=[]))
    assert not found['conflicts'] and not found['merged_records'] and all(f.merge_id is None and f.status == 'accepted' for f in facts)


# ---------------------------------------------------------------- merging
def test_equal_results_on_two_pages_are_one_record_and_two_rows_of_one_page_stay_two():
    a, b, c = lab(1, 1), lab(2, 1), lab(3, 3, status='review')
    found = run([a, b, c])
    assert a.merge_id == c.merge_id == 'F1' and b.merge_id is None and c.status == 'review' and found['merged_records'] == 1


def test_events_need_an_equal_read_date_on_both():
    for one, two in ((dict(date=None), dict(date=None)), (dict(date=None), dict()), (dict(marks=['date_inferred']), dict())):
        a, b = lab(1, 1, **one), lab(2, 3, **two)
        run([a, b])
        assert a.merge_id is None and b.merge_id is None


def test_undated_states_merge_only_under_the_owner_conditions():
    a, b = fact(1, page=1), fact(2, page=3)
    found = run([a, b])
    assert a.merge_id == b.merge_id == 'F1' and found['merged_undated'] == 1 and policy.MERGED_UNDATED in a.marks and policy.MERGED_UNDATED in b.marks
    refused = [(fact(1, page=1), fact(2, page=3, date='2020-01-01')),                                       # one dated
               (fact(1, page=1), fact(2, page=3, context='historical', status='review')),                    # current and past
               (fact(1, page=1, context='negated', status='review'), fact(2, page=3, context='negated', status='review')),
               (med(1, 1, None), med(2, 3, None)),                                                          # no strength
               (med(1, 1, form='tablet'), med(2, 3, form=None)),
               (med(1, 1, marks=['stopped']), med(2, 3)),
               (fact(1, page=1, marks=['date_inferred'], date='2020-01-01'), fact(2, page=3, marks=['date_inferred'], date='2020-01-01'))]
    for a, b in refused:
        run([a, b])
        assert a.merge_id is None and b.merge_id is None, (a, b)


def test_a_page_under_an_identity_doubt_is_never_merged():
    a, b = fact(1, page=1), fact(2, page=3, marks=['identity_conflict'], status='review')
    run([a, b])
    assert a.merge_id is None and b.merge_id is None


# ---------------------------------------------------------------- the output
def resources(bundle, kind):
    return [e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == kind]


def test_a_merged_record_is_one_resource_with_every_mention_and_the_store_counts_it_once(tmp_path):
    facts = [fact(1, page=1), fact(2, page=3, status='review')]
    found = run(facts)
    bundle, waiting = s5_fhir.run('abc', DOCS, facts, conflicts=found['conflicts'])
    (condition,) = resources(bundle, 'Condition')
    assert [i['value'] for i in condition['identifier']] == ['F1', 'F2'] and not resources(waiting, 'Condition')
    assert any(t['code'] == 'merged-undated' for t in condition['meta']['tag'])
    assert not any(t['code'] == 'needs-review' for t in condition['meta']['tag'])
    (proof,) = [p for p in resources(bundle, 'Provenance') if p['target'][0]['reference'].endswith(condition['id'])]
    assert len(proof['entity']) == 2 and len({e['what']['reference'] for e in proof['entity']}) == 2
    assert all('bundle.json' in f.fhir_target and condition['id'] in f.fhir_target for f in facts)
    db = str(tmp_path / 'r.db')
    pages = [dict(page=p, doc_id=d['doc_id'], fate='in document', text='') for d in DOCS for p in d['pages']]
    assert s6_store.run(db, 'abc', pages, DOCS, facts, bundle, review_bundle=waiting)['conditions_icd10'] == 1
    row = sqlite3.connect(db).execute(dict(s6_store.queries())['conditions_icd10']).fetchone()
    assert row[-1] == '1, 3'


def test_a_conflict_is_one_detected_issue_pointing_to_both_sides_and_their_pages():
    facts = [med(1, 1, '25'), med(2, 3, '50'), fact(3, page=2), fact(4, page=4, context='negated', status='review')]
    found = run(facts)
    bundle, waiting = s5_fhir.run('abc', DOCS, facts, conflicts=found['conflicts'])
    assert not resources(bundle, 'MedicationStatement') and not resources(bundle, 'Condition') and not resources(bundle, 'DetectedIssue')
    issues = resources(waiting, 'DetectedIssue')
    assert len(issues) == 2 and [len(i['implicated']) for i in issues] == [2, 1] and [len(i['evidence'][0]['detail']) for i in issues] == [2, 2]
    urls = {e['fullUrl'] for e in waiting['entry']}
    assert all(r['reference'] in urls for i in issues for r in i['implicated'] + i['evidence'][0]['detail'])
    assert any(t['code'] == 'conflict' for t in bundle['meta']['tag'])
    targets = {p['target'][0]['reference'] for p in resources(waiting, 'Provenance')}
    assert {e['fullUrl'] for e in waiting['entry'] if e['resource']['resourceType'] == 'DetectedIssue'} <= targets


def test_a_birth_date_conflict_points_to_the_patient_and_no_birth_date_is_written():
    found = run([], dict(WHO, births={1: [['1950-01-02']], 3: [['1950-01-03']]}))
    bundle, waiting = s5_fhir.run('abc', DOCS, [], conflicts=found['conflicts'])
    (issue,) = resources(waiting, 'DetectedIssue')
    patient = next(e['fullUrl'] for e in waiting['entry'] if e['resource']['resourceType'] == 'Patient')
    assert issue['implicated'] == [dict(reference=patient)] and not any('birthDate' in p for p in resources(bundle, 'Patient'))


# ---------------------------------------------------------------- day and month (identity check)
def pages(*texts, docs=None):
    return [dict(page=n, doc_id=(docs or ['D1'] * len(texts))[n - 1], text=t) for n, t in enumerate(texts, 1)]


HEAD = 'Patient name: Ada Fernsby\nMRN: 778812\n'
ISO_PAGE = HEAD + 'Date of birth: 1950-02-01'


def verdict(last, docs):
    res = identity.analyse(pages(ISO_PAGE, ISO_PAGE, last, docs=docs))
    return res['verdict'][3], res['swapped']


def test_a_swapped_match_is_a_conflict_and_the_order_comes_from_the_same_document_only():
    day_first = HEAD + 'Date of birth: 01/02/1950\nVisit 25/03/2020'
    month_first = HEAD + 'Date of birth: 01/02/1950\nVisit 03/25/2020'
    assert verdict(day_first, ['D1', 'D1', 'D2']) == ('ok', [])                      # its own document shows day first
    assert verdict(month_first, ['D1', 'D1', 'D2']) == ('conflict', [3])            # reads 2 January: agrees only by swapping
    res = identity.analyse(pages(ISO_PAGE, HEAD + 'Date of birth: 1950-02-01\nVisit 25/03/2020', HEAD + 'Date of birth: 01/02/1950', docs=['D1', 'D1', 'D2']))
    assert res['verdict'][3] == 'conflict' and res['swapped'] == [3]                # no clue in its document: none is borrowed
    assert verdict(HEAD + 'Date of birth: 01/02/1950\nVisit 25/03/2020\nSeen 03/25/2020', ['D1', 'D1', 'D2'])[0] == 'conflict'       # both orders


def test_a_date_that_reads_one_way_needs_no_clue():
    assert verdict(ISO_PAGE, ['D1', 'D1', 'D2']) == ('ok', [])
    assert verdict(HEAD + 'Date of birth: 1 February 1950', ['D1', 'D1', 'D2']) == ('ok', [])


# ---------------------------------------------------------------- the ingredient codes
def test_a_salt_and_a_brand_resolve_to_the_ingredient(tmp_path):
    import build_code_index
    import s4_code
    tables = {
        'CONCEPT': ['concept_id|concept_name|domain_id|vocabulary_id|concept_class_id|standard_concept|concept_code|invalid_reason',
                    '1|zedrine|Drug|RxNorm|Ingredient|S|111|', '2|zedrine sodium|Drug|RxNorm|Precise Ingredient||222|', '3|Zedco|Drug|RxNorm|Brand Name||333|'],
        'CONCEPT_SYNONYM': ['concept_id|concept_synonym_name|language_concept_id'],
        'CONCEPT_RELATIONSHIP': ['concept_id_1|concept_id_2|relationship_id|invalid_reason', '2|1|Form of|', '3|1|Brand name of|'],
        'VOCABULARY': ['vocabulary_id|vocabulary_version', 'RxNorm|test'],
    }
    athena = tmp_path / 'athena'
    athena.mkdir()
    for name, rows in tables.items():
        (athena / f'{name}.csv').write_text('\n'.join(r.replace('|', '\t') for r in rows) + '\n', encoding='utf-8')
    out = str(tmp_path / 'index.sqlite')
    build_code_index.build(str(athena), out)
    for _ in range(2):
        index = s4_code.Index(out)
        assert [index.ingredients(n) for n in ('zedrine', 'Zedrine sodium', 'Zedco', 'unheard of')] == [{'111'}, {'111'}, {'111'}, set()]
        index.close()
        assert build_code_index.add_forms(str(athena), out) == 1                     # added again to a built index: the same answer


# ---------------------------------------------------------------- which dates count (src/date_scope.py)
import date_scope


def where(lines, n):
    return sum(len(x) + 1 for x in lines[:n])


def test_a_date_counts_on_the_facts_own_line_or_at_the_head_of_its_table_until_a_break():
    head = ['Recorded: 2021-11-20 | Final', 'Test / observation Result Unit', 'TEST RESULT UNITS REFERENCE RANGE FLAG', 'COMPLETE BLOOD COUNT', 'Potassium 4.1 mmol/L']
    assert date_scope.basis('2021-11-20', where(head, 4), head) == 'table'                # a column header and a panel title do not break it
    assert date_scope.basis('2021-11-20', where(head, 0) + 3, head) == 'line'
    for breaker in ('', 'MEDICATIONS', 'Medications:', 'Collected 2021-12-01'):
        lines = head[:3] + [breaker] + head[3:]
        assert date_scope.basis('2021-11-20', where(lines, 5), lines) is None, breaker
    assert date_scope.basis('2021-11-20', where(head[1:], 3), head[1:]) is None            # no date above at all


def facts_with_dates(date_a, date_b, text_a, text_b):
    a, b = med(1, 1, date=date_a), med(2, 3, date=date_b)
    a.span_start, b.span_start = where(text_a, len(text_a) - 1), where(text_b, len(text_b) - 1)
    return a, b, {1: text_a, 3: text_b}


GOOD = ['Recorded: 2021-07-01', 'zedrine 25 MG tablet']
CUT = ['Recorded: 2021-07-01', '', 'zedrine 25 MG tablet']


def test_a_date_that_heads_no_table_counts_as_none_so_labs_are_never_merged_on_it():
    a, b = lab(1, 1), lab(2, 3)
    a.span_start, b.span_start = where(['Recorded: 2020-01-01', 'potassium'], 1), where(['Recorded: 2020-01-01', '', 'potassium'], 2)
    policy.run([a, b], DOCS, WHO, {1: ['Recorded: 2020-01-01', 'potassium'], 3: ['Recorded: 2020-01-01', '', 'potassium']})
    assert 'date_unheaded' not in a.marks and 'date_unheaded' in b.marks and a.merge_id is None and b.merge_id is None
    a, b = lab(1, 1), lab(2, 3)
    a.span_start = b.span_start = 21
    policy.run([a, b], DOCS, WHO, {1: ['Recorded: 2020-01-01', 'potassium'], 3: ['Recorded: 2020-01-01', 'potassium']})
    assert a.merge_id == b.merge_id is not None


def test_a_failing_date_still_blocks_a_merge_with_a_different_printed_date_but_two_equal_ones_merge_undated():
    a, b, texts = facts_with_dates('2021-07-01', '2024-02-10', CUT, ['Recorded: 2024-02-10', '', 'zedrine 25 MG tablet'])
    policy.run([a, b], DOCS, WHO, texts)
    assert 'date_unheaded' in a.marks and 'date_unheaded' in b.marks and a.merge_id is None and b.merge_id is None
    a, b, texts = facts_with_dates('2021-07-01', '2021-07-01', CUT, CUT)
    policy.run([a, b], DOCS, WHO, texts)
    assert a.merge_id == b.merge_id is not None and 'merged_undated' in a.marks and a.date == '2021-07-01'      # the date itself is kept
    a, b, texts = facts_with_dates('2021-07-01', '2021-07-01', GOOD, CUT)
    policy.run([a, b], DOCS, WHO, texts)
    assert a.merge_id is None and b.merge_id is None                                       # one dated, one counted as undated: never
