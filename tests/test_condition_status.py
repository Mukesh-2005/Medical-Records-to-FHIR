"""Phase 3 item 2: a condition's status in the bundles, the K5 conflict and the past-mention Conditions, on made-up facts."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, ROOT)
import policy
import s5_fhir
import status
from records import Fact
from tests.test_fhir import build, resources
from tests.test_fhir import fact as bundle_fact
from tests.test_policy import fact, run


def cond(n, page, st=None, date=None, **more):
    value = dict(name='pneumonia')
    if st:
        value['status'] = st
    return fact(n, 'condition', page, value, date=date, **more)


# ---------------------------------------------------------------- K5
def test_two_statuses_on_the_same_date_conflict_and_are_not_merged():
    a, b = cond(1, 1, 'resolved', '2020-01-01'), cond(2, 3, 'active', '2020-01-01')
    (c,) = run([a, b])['conflicts']
    assert c['type'] == 'condition status' and sorted(s['value'] for s in c['sides']) == ['active', 'resolved']
    assert a.merge_id is None and b.merge_id is None and a.status == b.status == 'review' and a.conflicts == ['C001']


def test_two_statuses_with_no_date_on_either_conflict_too():
    assert run([cond(1, 1, 'resolved'), cond(2, 3, 'active')])['conflicts'][0]['type'] == 'condition status'


def test_different_dates_are_a_change_over_time_not_a_conflict():
    a, b = cond(1, 1, 'active', '2020-01-01'), cond(2, 3, 'resolved', '2024-01-01')
    out = run([a, b])
    assert out['conflicts'] == [] and a.merge_id is None and b.merge_id is None


def test_the_same_status_merges_and_a_missing_status_contradicts_nothing():
    a, b = cond(1, 1, 'resolved', '2020-01-01'), cond(2, 3, 'resolved', '2020-01-01')
    assert run([a, b])['conflicts'] == [] and b.merge_id == a.fact_id
    c, d = cond(3, 1, 'resolved', '2020-01-01'), cond(4, 3, None, '2020-01-01')
    assert run([c, d])['conflicts'] == [] and d.merge_id == c.fact_id


def test_two_rows_of_one_page_with_different_statuses_are_not_a_conflict():
    assert run([cond(1, 1, 'resolved', '2020-01-01'), cond(2, 1, 'active', '2020-01-01')])['conflicts'] == []


# ---------------------------------------------------------------- bundles
def test_a_status_the_page_printed_becomes_the_clinical_status_in_the_review_bundle_only():
    f = bundle_fact(1, 'condition', status='review', value=dict(name='pneumonia', status='resolved', onset='2015'))
    accepted, review = build([f])
    (r,) = resources(review, 'Condition')
    assert r['clinicalStatus']['coding'][0] == dict(system='http://terminology.hl7.org/CodeSystem/condition-clinical', code='resolved')
    assert r['verificationStatus']['coding'][0]['code'] == 'unconfirmed' and r['onsetDateTime'] == '2015'
    assert resources(accepted, 'Condition') == []


def test_no_printed_status_means_no_clinical_status_and_no_invented_one():
    _, review = build([bundle_fact(1, 'condition', status='review', value=dict(name='pneumonia'))])
    (r,) = resources(review, 'Condition')
    assert 'clinicalStatus' not in r and 'onsetDateTime' not in r


def test_a_history_of_mention_is_a_past_mention_condition_in_the_review_bundle_only():
    f = bundle_fact(1, 'condition', status='review', context='historical', value=dict(name='asthma'))
    accepted, review = build([f])
    (r,) = resources(review, 'Condition')
    assert {'system': 'urn:frs:condition-note', 'code': 'past-mention'} == {k: v for k, v in next(t for t in r['meta']['tag'] if t['system'] == 'urn:frs:condition-note').items() if k != 'display'}
    assert 'clinicalStatus' not in r and resources(accepted, 'Condition') == []
    assert f.fhir_target.startswith('review_bundle.json: Condition.code')


def test_a_history_mention_is_never_accepted_even_if_its_status_says_accepted():
    f = bundle_fact(1, 'condition', status='accepted', context='historical', value=dict(name='asthma'))
    accepted, review = build([f])
    assert resources(accepted, 'Condition') == [] and len(resources(review, 'Condition')) == 1


def test_negated_family_and_uncertain_mentions_still_reach_no_bundle():
    facts = [bundle_fact(n, 'condition', status='review', context=c, value=dict(name=f'x{n}')) for n, c in ((1, 'negated'), (2, 'family'), (3, 'uncertain'))]
    for b in build(facts):
        assert resources(b, 'Condition') == []
