"""Phase 4, item 2, BUILD 3: M1 (allergy mentions are one record whatever their date or page) and N1 (a "no known allergies" statement against a listed allergy is a conflict), each with its own
switch (CHANGE5_M1, CHANGE5_N1; '0' off, '1' on). Invented facts and pages only. The cases were written BEFORE the code and fail without it.

M1 rule: same thing, same context, same stopped state, usable and not identity-marked: the date is not tested and the same page is no obstacle. Dated members that print two different dates give the
record no date and every member the marks `dates_differ` and `merged_undated` (MM3', round 3: MM3, "`merged_undated` is not set for allergies", is WITHDRAWN: it contradicted M5); members that read no date at all get `merged_undated`; one read date dates the record. Every mention, reaction, severity and source page stays in the record.
N1 rule: a statement read from the page text (NKA, NKDA, "no known (drug) allergies", "allergies: none") conflicts with an affirmed allergy fact of the packet that it covers: an unqualified statement
covers every allergy, a drug-qualified one only an allergy whose name is in the drug (ingredient) list; an allergy dated later than the statement is not covered. One conflict per packet, both sides to
review, nothing decided."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(1, os.path.join(HERE, 'tests'))
import policy
import s5_fhir
import test_policy as TP
from extractor import mentions

TINY = mentions.Names(lists=dict(condition=[], procedure=[], substance=['latex', 'peanut'], vaccine=[], ingredient=['penicillin', 'sulfa']))


@pytest.fixture(autouse=True)
def tiny_names(monkeypatch):
    monkeypatch.setattr(policy, '_NAMES', [TINY])               # the drug list policy.run reads, tiny and invented
    monkeypatch.setenv('CHANGE5_M1', '1')
    monkeypatch.setenv('CHANGE5_N1', '1')


def allergy(n, page, name='penicillin', date=None, context='affirmed', marks=(), status='review', **value):
    return TP.fact(n, 'allergy', page, dict(name=name, **value), date=date, context=context, marks=marks, status=status)


def run(facts, texts=None, who=TP.WHO, docs=TP.DOCS):
    return policy.run(facts, docs, who, texts)


# ------------------------------------------------------------------ M1
def test_m1_two_pages_with_two_dates_are_one_record_without_a_date_and_marked():
    a, b = allergy(1, 1, date='2005-07-11'), allergy(2, 3, date='2006-01-02')
    run([a, b])
    assert a.merge_id == b.merge_id == 'F1'
    assert 'dates_differ' in a.marks and 'dates_differ' in b.marks
    assert policy.MERGED_UNDATED in a.marks and policy.MERGED_UNDATED in b.marks                  # MM3': no record date, so the standing mark M5 applies


def test_m1_a_dated_and_an_undated_mention_are_one_record_and_neither_mark_is_set():
    a, b = allergy(1, 1, date='2005-07-11'), allergy(2, 3)
    run([a, b])
    assert a.merge_id == b.merge_id == 'F1'
    assert not ({'dates_differ', policy.MERGED_UNDATED} & set(a.marks + b.marks))                 # one read date dates the record


def test_m1_two_mentions_on_one_page_are_one_record():
    a, b = allergy(1, 1), allergy(2, 1)
    run([a, b])
    assert a.merge_id == b.merge_id == 'F1'


def test_m1_the_same_date_everywhere_sets_no_mark():
    facts = [allergy(1, 1, date='2005-07-11'), allergy(2, 1, date='2005-07-11'), allergy(3, 3, date='2005-07-11')]
    run(facts)
    assert {f.merge_id for f in facts} == {'F1'} and not any('dates_differ' in f.marks for f in facts)


def test_m1_other_names_contexts_and_stopped_states_stay_apart():
    facts = [allergy(1, 1), allergy(2, 3, name='latex'), allergy(3, 3, context='negated'), allergy(4, 3, context='historical'), allergy(5, 3, marks=['stopped'])]
    run(facts)
    assert all(f.merge_id is None for f in facts)


def test_m1_never_merges_across_patients_or_in_an_unresolved_packet():
    only_d1 = [d for d in TP.DOCS if d['doc_id'] == 'D1']                           # the second document is another patient's: quarantined, so not in the bundle documents
    a, b = allergy(1, 1), allergy(2, 3)
    run([a, b], docs=only_d1)
    assert a.merge_id is None and b.merge_id is None
    c, d = allergy(1, 1), allergy(2, 3)
    run([c, d], who=dict(reference='unresolved'))
    assert c.merge_id is None and d.merge_id is None
    e, f = allergy(1, 1, marks=['identity_conflict']), allergy(2, 3)
    run([e, f])
    assert e.merge_id is None and f.merge_id is None


def test_m1_off_keeps_todays_rules(monkeypatch):
    monkeypatch.setenv('CHANGE5_M1', '0')
    same_page, dated_then_undated, two_dates = [allergy(1, 1), allergy(2, 1)], [allergy(1, 1, date='2005-07-11'), allergy(2, 3)], [allergy(1, 1, date='2005-07-11'), allergy(2, 3, date='2006-01-02')]
    for facts in (same_page, dated_then_undated, two_dates):
        run(facts)
        assert all(f.merge_id is None and 'dates_differ' not in f.marks for f in facts)


def test_m1_changes_no_other_kind():
    a, b = TP.fact(1, 'condition', 1), TP.fact(2, 'condition', 1)
    run([a, b])
    assert a.merge_id is None and b.merge_id is None


def test_m1_a_merged_record_keeps_every_mention_reaction_severity_and_page():
    a = allergy(1, 1, date='2005-07-11', reaction='rash', severity='mild', status='accepted')
    b = allergy(2, 3, date='2005-07-11', reaction='anaphylaxis', severity='severe', status='accepted')
    c = allergy(3, 3, date='2005-07-11', reaction='rash', status='accepted')
    found = run([a, b, c])
    bundle, _ = s5_fhir.run('abc', TP.DOCS, [a, b, c], conflicts=found['conflicts'])
    (record,) = TP.resources(bundle, 'AllergyIntolerance')
    assert sorted(i['value'] for i in record['identifier']) == ['F1', 'F2', 'F3']
    reactions = {r['manifestation'][0]['text']: r.get('severity') for r in record['reaction']}
    assert reactions == {'rash': 'mild', 'anaphylaxis': 'severe'}
    (proof,) = [p for p in TP.resources(bundle, 'Provenance') if p['target'][0]['reference'].endswith(record['id'])]
    assert len(proof['entity']) == 3 and len({e['what']['reference'] for e in proof['entity']}) == 2          # one source entry for each mention, on the two pages 1 and 3
    assert record['recordedDate'] == '2005-07-11'


def test_m1_two_dates_give_the_record_no_recorded_date():
    a, b = allergy(1, 1, date='2005-07-11', status='accepted'), allergy(2, 3, date='2006-01-02', status='accepted')
    found = run([a, b])
    bundle, waiting = s5_fhir.run('abc', TP.DOCS, [a, b], conflicts=found['conflicts'])
    assert not TP.resources(bundle, 'AllergyIntolerance') and a.status == b.status == 'review'                 # a record with two dates waits for a person
    (record,) = TP.resources(waiting, 'AllergyIntolerance')
    assert 'recordedDate' not in record and policy.DATES_DIFFER_REASON in a.review_reasons


# ------------------------------------------------------------------ N1
def texts(**pages):
    return {int(p[1:]): line.split('\n') for p, line in pages.items()}


def test_n1_an_unqualified_statement_conflicts_with_any_listed_allergy():
    latex = allergy(1, 3, name='latex')
    found = run([latex], texts(p2='Allergies: No known allergies\nOther line', p3='Latex allergy'))
    (c,) = found['conflicts']
    assert c['type'] == 'allergy statement' and c['facts'] == ['F1'] and 2 in c['pages'] and 3 in c['pages']
    assert [s['facts'] for s in c['sides']] == [[], ['F1']] and policy.CONFLICT_REASON in latex.review_reasons and latex.conflicts == ['C001']


def test_n1_a_drug_qualified_statement_conflicts_only_with_a_medicine_allergy():
    latex, penicillin = allergy(1, 3, name='latex'), allergy(2, 3, name='penicillin')
    assert not run([latex], texts(p2='NKDA'))['conflicts']
    found = run([latex, penicillin], texts(p2='No known drug allergies'))
    (c,) = found['conflicts']
    assert c['facts'] == ['F2'] and latex.conflicts == []


def test_n1_each_wording_is_a_statement_and_none_is_read_inside_another():
    penicillin = allergy(1, 3, name='penicillin')
    for line in ('NKA', 'NKDA', 'No known allergies', 'No known drug allergies', 'No known medication allergies', 'Allergies: none', 'Allergies - NKDA', 'Patient denies any known allergies', 'no allergies'):
        assert run([penicillin], texts(p2=line))['conflicts'], line
    for line in ('Allergies: penicillin', 'Known allergies are listed below', 'An allergy was ruled out', 'Snakes: none'):
        assert not run([allergy(1, 3, name='penicillin')], texts(p2=line))['conflicts'], line


def test_n1_an_allergy_dated_after_the_statement_is_no_conflict_but_an_undated_one_is():
    assert not run([allergy(1, 3, name='latex', date='2021-05-05')], texts(p2='No known allergies 2020-01-01'))['conflicts']
    assert run([allergy(1, 3, name='latex', date='2019-05-05')], texts(p2='No known allergies 2020-01-01'))['conflicts']
    assert run([allergy(1, 3, name='latex')], texts(p2='No known allergies 2020-01-01'))['conflicts']


def test_n1_the_same_page_counts_and_one_conflict_is_raised_per_packet():
    a, b = allergy(1, 1, name='latex'), allergy(2, 3, name='peanut')
    found = run([a, b], texts(p1='No known allergies', p2='NKA', p3='List'))
    assert len(found['conflicts']) == 1 and sorted(found['conflicts'][0]['facts']) == ['F1', 'F2']


def test_n1_only_affirmed_usable_allergies_are_covered_and_nothing_in_an_unresolved_packet():
    negated, historical = allergy(1, 3, name='latex', context='negated'), allergy(2, 3, name='peanut', context='historical')
    assert not run([negated, historical], texts(p2='No known allergies'))['conflicts']
    assert not run([allergy(1, 3, name='latex')], texts(p2='No known allergies'), who=dict(reference='unresolved'))['conflicts']
    only_d1 = [d for d in TP.DOCS if d['doc_id'] == 'D1']
    assert not run([allergy(1, 1, name='latex')], texts(p3='No known allergies'), docs=only_d1)['conflicts']          # the statement is on a page of a document that is not in the bundle
    assert not run([allergy(1, 3, name='latex', marks=['identity_conflict'])], texts(p2='No known allergies'))['conflicts']


def test_n1_off_raises_nothing(monkeypatch):
    monkeypatch.setenv('CHANGE5_N1', '0')
    assert not run([allergy(1, 3, name='latex')], texts(p2='No known allergies'))['conflicts']


def test_n1_needs_the_page_text():
    assert not run([allergy(1, 3, name='latex')], None)['conflicts']


def test_m1_mentions_that_read_no_date_are_marked_merged_undated():
    a, b = allergy(1, 1), allergy(2, 3)
    run([a, b])
    assert a.merge_id == b.merge_id == 'F1'
    assert policy.MERGED_UNDATED in a.marks and policy.MERGED_UNDATED in b.marks and 'dates_differ' not in a.marks
