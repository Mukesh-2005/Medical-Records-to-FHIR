"""Stage 5: what goes into which bundle, on made-up facts. No validator, no packet."""
import json
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import s5_fhir
from records import Fact

DOCS = [dict(doc_id='D001', pages=[1, 2], type='lab_report'), dict(doc_id='D002', pages=[3], type='radiology_report'),
        dict(doc_id='D003', pages=[4], type='discharge_summary')]


def fact(n, kind, status='accepted', context='affirmed', code=None, method='unmapped', doc='D001', page=1, value=None, **more):
    system = {'lab': 'LOINC', 'vital': 'LOINC', 'immunisation': 'CVX', 'medication': 'RxNorm'}.get(kind, 'SNOMED') if code else None
    more.setdefault('span_start', n)
    more.setdefault('span_end', n + 1)
    return Fact(fact_id=f'F{n}', kind=kind, packet_id='abc', doc_id=doc, page=page, source_text=f'words {n}', value=value or dict(name=f'thing {n}'),
                status=status, context=context, code=code, code_system=system, mapping_method=method, mapping_confidence=0.95 if code else 0.0,
                extraction_method='hand-made', extraction_confidence=0.9, **more)


def lab(n, **more):
    more.setdefault('value', dict(name=f'thing {n}', value='1.20', unit='mg/dL', unit_ucum='mg/dL', comparator=''))
    return fact(n, 'lab', **more)


def resources(bundle, kind=None):
    out = [e['resource'] for e in bundle['entry']]
    return [r for r in out if r['resourceType'] == kind] if kind else out


def fact_ids(bundle):
    return sorted(i['value'] for r in resources(bundle) for i in r.get('identifier', []) if i['system'] == 'urn:frs:fact-id')


def parts(extension):
    """{sub-extension url: its value}."""
    return {x['url']: next(v for k, v in x.items() if k != 'url') for x in extension['extension']}


def build(facts):
    return s5_fhir.run('abc', DOCS, facts, 'test', '2026-01-01T00:00:00+00:00')


def test_accepted_and_waiting_facts_go_to_different_bundles_and_others_to_none():
    facts = [lab(1), fact(2, 'condition', status='review'), fact(3, 'condition', status='review', context='negated'),
             fact(4, 'condition', status='review', context='family'), fact(5, 'medication', status='review', context='historical'),
             fact(6, 'allergy', status='review', context='uncertain')]
    bundle, waiting = build(facts)
    assert fact_ids(bundle) == ['F1'] and fact_ids(waiting) == ['F2']
    assert not resources(bundle, 'Condition') and len(resources(waiting, 'Condition')) == 1
    condition = resources(waiting, 'Condition')[0]
    assert condition['verificationStatus']['coding'][0]['code'] == 'unconfirmed' and 'clinicalStatus' not in condition
    assert not any(t['code'] == 'patient-identity-not-checked' for t in bundle['meta']['tag'])        # the old, out-of-date note is gone
    assert any(t['code'] == 'condition' for t in bundle['meta']['tag'])                  # a missing kind is named, not silent


def test_every_resource_has_exactly_one_provenance_and_a_fact_keeps_its_place():
    bundle, waiting = build([lab(1), fact(2, 'procedure', status='review', doc='D003', page=4)])
    for b in (bundle, waiting):
        made = [e['fullUrl'] for e in b['entry'] if e['resource']['resourceType'] != 'Provenance']
        assert sorted(r['target'][0]['reference'] for r in resources(b, 'Provenance')) == sorted(made)
    (procedure,) = resources(waiting, 'Procedure')
    (proof,) = [r for r in resources(waiting, 'Provenance') if r['target'][0]['reference'].endswith(procedure['id'])]
    (entity,) = proof['entity']
    said = parts(entity['extension'][0])
    assert (said['start'], said['end'], said['quote']) == (2, 3, 'words 2')
    page = next(e['resource'] for e in waiting['entry'] if e['fullUrl'] == entity['what']['reference'])
    assert page['content'][0]['attachment']['url'] == 'packet.pdf#page=4' and page['context']['related'][0]['reference'].startswith('urn:uuid:')
    assert proof['activity']['text'] == 'read from a page: hand-made'


def test_only_codes_of_methods_that_passed_are_written():
    facts = [lab(1, code='1-1', method='official_name'), lab(2, code='2-2', method='synonym'),
             fact(3, 'condition', status='review', code='55', method='official_name', icd10='Z99', icd10_method='derived, unverified'),
             fact(4, 'medication', status='review', code='77', method='combination', marks=['form_inferred'])]
    bundle, waiting = build(facts)
    text = s5_fhir.dumps([bundle, waiting])
    assert '"1-1"' in text and '2-2' not in text and '"55"' not in text and 'Z99' not in text and '"77"' not in text
    assert resources(waiting, 'Condition')[0]['code'] == dict(text='thing 3')


def test_printed_digits_and_converted_values_are_kept():
    value = dict(name='zed', value='1.20', unit='mmol/L', unit_ucum='mmol/L', comparator='<', converted=dict(value='21.6', unit='mg/dL', factor='18'))
    bundle, _ = build([lab(1, value=value)])
    text = s5_fhir.dumps(bundle)
    observation = json.loads(text, parse_float=Decimal)
    observation = next(e['resource'] for e in observation['entry'] if e['resource']['resourceType'] == 'Observation')
    assert str(observation['valueQuantity']['value']) == '1.20' and observation['valueQuantity']['comparator'] == '<'
    assert str(observation['extension'][0]['extension'][0]['valueQuantity']['value']) == '21.6' and 'effectiveDateTime' not in observation


def half(n, part, date='2020-01-02', span=None, page=1):
    code = {'Systolic': '8480-6', 'Diastolic': '8462-4'}[part]
    return fact(n, 'vital', status='review', code=code, method='vital_profile', date=date, page=page, **(dict(span_start=span, span_end=span + 4) if span else {}),
                value=dict(name=f'{part} blood pressure', value='120', unit='mmHg', unit_ucum='mm[Hg]', comparator=''))


def observations(facts):
    return resources(build(facts)[1], 'Observation')


def test_the_two_halves_of_a_blood_pressure_are_one_observation_by_words_or_by_page_and_date():
    for facts in ([half(1, 'Systolic', span=5), half(2, 'Diastolic', span=5)], [half(1, 'Systolic'), half(2, 'Diastolic')]):
        (only,) = observations(facts)
        assert only['code']['coding'][0]['code'] == '85354-9' and len(only['component']) == 2 and len(only['identifier']) == 2
    two = observations([half(1, 'Systolic', span=5), half(2, 'Diastolic', span=5), half(3, 'Systolic', span=20), half(4, 'Diastolic', span=20)])
    assert [len(o['component']) for o in two] == [2, 2]                                  # two readings, paired by their words


def test_a_half_alone_or_a_vital_without_a_date_is_a_plain_observation():
    for facts in ([half(1, 'Systolic')], [half(1, 'Systolic'), half(2, 'Diastolic', page=2)],
                  [half(1, 'Systolic'), half(2, 'Systolic'), half(3, 'Diastolic')][:2],       # two of a kind: no guess
                  [half(1, 'Systolic', date=None, span=5), half(2, 'Diastolic', date=None, span=5)]):
        for o in observations(facts):
            assert 'category' not in o and 'coding' not in o['code'] and 'component' not in o and o['code']['text'].endswith('blood pressure')
    unsure = observations([half(1, 'Systolic'), half(2, 'Systolic'), half(3, 'Diastolic')])
    assert len(unsure) == 3 and all('component' not in o for o in unsure)
    accepted = fact(9, 'vital', code='8867-4', method='vital_profile', value=dict(name='Heart rate', value='60', unit='/min', unit_ucum='/min', comparator=''))
    bundle, waiting = build([accepted])
    assert not resources(bundle, 'Observation') and fact_ids(waiting) == ['F9']         # undated: left for a person


def test_a_stopped_medicine_is_stopped_and_no_medicine_is_called_active():
    _, waiting = build([fact(1, 'medication', status='review', marks=['stopped']), fact(2, 'medication', status='review')])
    assert [r['status'] for r in resources(waiting, 'MedicationStatement')] == ['stopped', 'unknown']


def test_reports_link_their_own_results_and_a_report_without_any_waits():
    bundle, waiting = build([lab(1), lab(2, status='review')])
    (yes,), (lab_waiting, radiology) = resources(bundle, 'DiagnosticReport'), resources(waiting, 'DiagnosticReport')
    observation = lambda b: [e['fullUrl'] for e in b['entry'] if e['resource']['resourceType'] == 'Observation']
    assert [r['reference'] for r in yes['result']] == observation(bundle) and [r['reference'] for r in lab_waiting['result']] == observation(waiting)
    assert 'result' not in radiology and yes['id'] != lab_waiting['id']
    assert len(resources(bundle, 'Encounter')) == 1 and not resources(waiting, 'Encounter')


def test_the_same_facts_give_the_same_bundles_and_an_untraceable_fact_is_left_out():
    facts = [lab(1), lab(2, status='review', review_reasons=['the quoted text is not at that place on the page'])]
    assert build(facts) == build(facts)
    assert fact_ids(build(facts)[1]) == []


def test_every_extension_used_has_a_definition_the_validator_loads():
    import glob
    import fhir_check
    defined = {json.load(open(f, encoding='utf-8'))['url'] for f in glob.glob(os.path.join(fhir_check.DEFINITIONS, '*.json'))}
    value = dict(name='zed', value='1', unit='mmol/L', unit_ucum='mmol/L', comparator='', converted=dict(value='18', unit='mg/dL', factor='18', substance='Zed nitrogen'),
                 flag='H', flag_printed='H', flag_confidence=60.0)
    used = set()

    def walk(x):
        if isinstance(x, dict):
            used.update(e['url'] for e in x.get('extension', []) if e['url'].startswith('urn:'))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(list(build([lab(1, value=value, code="1-1", method="official_name")])))
    assert used == defined and len(defined) == 4


def test_a_blood_pressure_with_one_number_is_written_without_the_code_of_the_pair():
    """The pair's code (85354-9) demands a systolic and a diastolic part: with one number the official validator gives 4 errors (FAILURES I191)."""
    value = dict(name='Blood pressure', value='128', unit='mmHg', unit_ucum='mm[Hg]', comparator='')
    for kind, method in (('vital', 'vital_profile'), ('lab', 'official_name')):
        for status in ('accepted', 'review'):
            bundle, waiting = build([fact(1, kind, status=status, code='85354-9', method=method, date='2026-01-05', value=value)])
            (one,) = resources(waiting, 'Observation')                       # it always waits for a person
            assert not resources(bundle, 'Observation')
            assert one['code'] == dict(text='Blood pressure') and 'category' not in one and one['valueQuantity']['value'] == Decimal('128')
    pair = [fact(n, 'vital', code=code, method='vital_profile', date='2026-01-05', value=dict(value, name=name, value=number), span_start=5, span_end=9)
            for n, code, name, number in ((1, '8480-6', 'Systolic blood pressure', '128'), (2, '8462-4', 'Diastolic blood pressure', '82'))]
    (whole,) = resources(build(pair)[0], 'Observation')                      # a real pair is written as before
    assert whole['code']['coding'][0]['code'] == '85354-9' and len(whole['component']) == 2
