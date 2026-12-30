"""Phase 3 item 1: the FHIR Patient gets a name, birth date and gender only from identity the pipeline confirmed; a disputed value is never written (made-up data)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import identity
import policy
import s5_fhir
import run as R


def page(n, doc, text):
    return dict(page=n, doc_id=doc, text='Clinical page %d\n' % n + text)


OWN = 'Patient Name: Odalys Brennick MRN 123456\nDate of birth 1980-03-04\nSex: Female\n'
OWN_COMMA = 'Name: BRENNICK, ODALYS B. MRN 123456\nDate of birth 1980-03-04\n'
OTHER = 'Patient Name: Fenwick Alderton MRN 998877\nDate of birth 1951-07-19\nSex: Male\n'
FILLER = 'Some clinical text without any identity.\n'


def run(*bodies):
    return identity.analyse([page(i + 1, 'D%d' % (i // 2), b) for i, b in enumerate(bodies)])


# ---- the sex reader
@pytest.mark.parametrize('line,expected', [
    ('Sex: Female', ['female']), ('Sex: F', ['female']), ('Gender: M', ['male']), ('Gender: Male  Report Status: FINAL', ['male']),
    ('Sex at birth: F', ['female']), ('SEX Male', ['male']), ('Age/Sex: 43Y / M', ['male']), ('Age/Gender: 69Y/F', ['female']),
    ('Sex / Age: Female / 42 yrs', ['female']), ('Gender / Age: Male / 67 yrs', ['male']), ('DOB 1975-08-22 AGE 21 SEX Female', ['female']),
    ('Sex: Other', ['other']), ('Sex: Unknown', ['unknown']),
    ('Gender identity: Male', []), ('Sex: Not recorded', []), ('Sex:', []), ('Preferred pronouns: she/her', []), ('Mother sex: Female', []),
    ('her percentile by age and sex is 71', []), ('Sex: m', []), ('Sex: Male-to-female', []), ('Gender: Mx', []), ('Sexual history: none', []),
])
def test_sex_reader(line, expected):
    assert identity.read_sexes([line], 0) == expected


def test_a_caption_row_reads_the_end_of_the_row_below_and_never_two_values():
    assert identity.read_sexes(['DOB AGE SEX', '1975-08-22 42 Male'], 0) == ['male']
    assert identity.read_sexes(['LAST NAME FIRST NAME MI DOB SEX', 'Lee Ann B 1975-08-22 M F'], 0) == []


# ---- what is written, and when
def test_values_printed_on_ok_pages_are_written_with_their_pages():
    res = run(OWN, FILLER, OWN, FILLER)
    d = res['details']
    assert d['name']['text'] == 'Odalys Brennick' and d['birth_date']['value'] == '1980-03-04' and d['gender']['value'] == 'female'
    assert d['birth_date']['pages'] == [1, 3] and d['disputes'] == []


def test_the_comma_form_gives_family_and_given_and_the_fullest_print_wins():
    d = run(OWN, OWN_COMMA, OWN, FILLER)['details']
    assert d['name']['text'] == 'BRENNICK, ODALYS B.' and d['name']['family'] == 'BRENNICK' and d['name']['given'] == ['ODALYS', 'B.']
    assert 'family' not in run(OWN, FILLER, OWN, FILLER)['details']['name']             # no split unless the print shows it


def test_a_quarantined_page_never_gives_a_value():
    res = run(OWN, FILLER, OWN, OTHER, OWN, FILLER)
    assert res['verdict'][4] == 'quarantined'
    d = res['details']
    assert d['gender']['value'] == 'female' and d['name']['text'] == 'Odalys Brennick' and 4 not in d['gender']['pages']
    only = run(OTHER, FILLER, OWN, OWN, OWN, FILLER)['details']                    # the first page is the odd one out: it is quarantined
    assert only['gender']['value'] == 'female'


def test_two_sex_values_are_a_dispute_nothing_is_written_and_k6_names_the_pages_not_the_values():
    swapped = OWN.replace('Female', 'Male')
    res = run(OWN, FILLER, swapped, FILLER, OWN, FILLER)
    d = res['details']
    assert d['gender'] is None and d['why']['gender'] == 'disputed' and d['disputes'][0]['field'] == 'sex'
    assert d['name'] and d['birth_date']                                              # the other fields are untouched
    assert [r for r in res['verdict'].values() if r in ('quarantined', 'conflict')] == []        # sex is never an identity key
    docs = [dict(doc_id='D%d' % i, pages=[2 * i + 1, 2 * i + 2], type='other') for i in range(3)]
    found = list(policy._sex_conflicts(res, {p: d['doc_id'] for d in docs for p in d['pages']}))
    assert len(found) == 1 and found[0]['type'] == 'sex' and {s['value'] for s in found[0]['sides']} == {'one value', 'a second value'}
    assert found[0]['pages'] == [1, 3, 5]


def test_a_disputed_birth_date_is_not_written():
    other_dob = OWN.replace('1980-03-04', '1980-03-05')
    d = run(OWN, FILLER, other_dob, FILLER, OWN, FILLER)['details']
    assert d['birth_date'] is None and d['why']['birth_date'] == 'disputed' and d['gender']['value'] == 'female'


def test_a_packet_whose_patient_could_not_be_told_gets_no_details():
    res = run(OWN, FILLER, OTHER, FILLER)
    assert res['reference'] == 'unresolved'
    assert (res['details']['name'], res['details']['birth_date'], res['details']['gender']) == (None, None, None)


def test_a_sex_printed_only_on_an_identity_less_page_is_not_written():
    d = run(OWN.replace('Sex: Female\n', ''), FILLER + 'Sex: Female\n', OWN.replace('Sex: Female\n', ''), FILLER)['details']
    assert d['gender'] is None and d['name'] and d['birth_date']


# ---- the Patient in the bundles
DOCS = [dict(doc_id='D0', pages=[1, 2], type='other'), dict(doc_id='D1', pages=[3, 4], type='other')]


def test_both_bundles_hold_the_same_patient_with_a_provenance_that_lists_the_pages():
    res = run(OWN_COMMA, FILLER, OWN, FILLER)
    bundles = s5_fhir.run('abc', DOCS, [], 'test', '2026-01-01T00:00:00+00:00', who=res)
    patients = [next(e['resource'] for e in b['entry'] if e['resource']['resourceType'] == 'Patient') for b in bundles]
    assert patients[0] == patients[1]
    p = patients[0]
    assert p['name'][0]['text'] == 'BRENNICK, ODALYS B.' and p['name'][0]['family'] == 'BRENNICK' and p['birthDate'] == '1980-03-04' and p['gender'] == 'female'
    for b in bundles:
        url = next(x['fullUrl'] for x in b['entry'] if x['resource']['resourceType'] == 'Patient')
        proof = next(e['resource'] for e in b['entry'] if e['resource']['resourceType'] == 'Provenance' and e['resource']['target'][0]['reference'] == url)
        assert len(proof['entity']) >= 2 and all(x['role'] == 'source' for x in proof['entity'])
        assert b['entry'][0]['resource']['resourceType'] == 'Patient'


def test_a_packet_with_nothing_confirmed_keeps_only_its_number():
    for who in (None, run(OWN, FILLER, OTHER, FILLER)):
        for b in s5_fhir.run('abc', DOCS, [], 'test', '2026-01-01T00:00:00+00:00', who=who):
            p = next(e['resource'] for e in b['entry'] if e['resource']['resourceType'] == 'Patient')
            assert sorted(p) == ['id', 'identifier', 'resourceType']


def test_the_review_bundle_has_a_detected_issue_for_a_sex_dispute_without_the_values():
    res = run(OWN, FILLER, OWN.replace('Female', 'Male'), FILLER)
    docs = DOCS
    found = list(policy._sex_conflicts(res, {p: d['doc_id'] for d in docs for p in d['pages']}))
    for n, c in enumerate(found, 1):
        c['id'] = f'C{n:03d}'
    bundle, review = s5_fhir.run('abc', docs, [], 'test', '2026-01-01T00:00:00+00:00', conflicts=found, who=res)
    issues = [e['resource'] for e in review['entry'] if e['resource']['resourceType'] == 'DetectedIssue']
    assert len(issues) == 1 and issues[0]['code']['text'].endswith(': sex') and issues[0]['implicated']
    text = json.dumps(review)
    assert 'female' not in json.dumps(issues[0]).lower() and '"gender"' not in text


def test_identity_json_says_what_was_written_and_what_was_disputed_but_holds_no_value():
    res = run(OWN, FILLER, OWN.replace('Female', 'Male'), FILLER)
    record = R.identity_record(res)['patient']
    assert set(record['written']) == {'name', 'birth_date'} and record['disputes'][0]['field'] == 'sex' and record['not_written']['gender'] == 'disputed'
    assert 'Odalys' not in json.dumps(record) and '1980' not in json.dumps(record)
