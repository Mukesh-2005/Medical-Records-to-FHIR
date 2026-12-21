"""Step 2.4: the rules, the gold builder, the matcher and the naive baseline, on small hand-made data (no packet is read)."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import fact_rules as R
import gold_build as GB
import match_facts as MF
import naive_baseline as NB
import link_pool


def test_names_numbers_units_dates():
    assert R.name_key('Essential hypertension (disorder)') == R.name_key('essential  Hypertension') == 'essential hypertension'
    assert R.name_key('Aspirin 81 MG Oral Tablet', 'medication') == R.name_key('aspirin 325 mg daily', 'medication') == 'aspirin'
    assert R.name_key('24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet', 'medication') == '24 hr metformin hydrochloride'
    assert R.name_key('Aspirin 81 MG', 'condition') == 'aspirin 81 mg'                       # the cut is for medicines only
    assert R.number('1,200') == 1200 and R.number('5,4') == 5.4 and R.number('<5.0') == 5.0 and R.number('abc') is None
    assert R.close_but_not_equal('5.0', '5.04') and not R.close_but_not_equal('5.0', '5.0') and not R.close_but_not_equal('5.0', '6.0')
    assert R.unit_key('mg / dL') == R.unit_key('MG/DL') and R.unit_key('µg/L') == 'ug/l'
    assert R.iso_date('08/24/2026') == R.iso_date('Aug 24, 2026') == R.iso_date('2026-08-24') == R.iso_date('2026-08-24T10:00:00Z') == '2026-08-24'
    assert 'aug 04, 2026' in R.date_forms('2026-08-04') and '8/4/2026' in R.date_forms('2026-08-04')
    assert R.partial_name('hypertension', 'essential hypertension') and not R.partial_name('pain', 'chest wall') and not R.partial_name('asthma', 'asthma')


def bundle():
    def cc(text):
        return dict(coding=[dict(display=text)])
    entries = [
        dict(fullUrl='urn:uuid:m1', resource=dict(resourceType='Medication', code=cc('Lisinopril 10 MG Oral Tablet'))),
        dict(resource=dict(resourceType='Condition', code=cc('Essential hypertension (disorder)'), onsetDateTime='2001-03-18T00:00:00Z')),
        dict(resource=dict(resourceType='MedicationRequest', medicationReference=dict(reference='urn:uuid:m1'), authoredOn='2020-02-01')),
        dict(resource=dict(resourceType='Observation', category=[dict(coding=[dict(code='vital-signs')])], code=cc('Blood Pressure'), effectiveDateTime='2024-07-28T09:00:00Z',
                           component=[dict(code=cc('Systolic Blood Pressure'), valueQuantity=dict(value=119, unit='mmHg')),
                                      dict(code=cc('Diastolic Blood Pressure'), valueQuantity=dict(value=95, unit='mmHg'))])),
        dict(resource=dict(resourceType='Observation', category=[dict(coding=[dict(code='laboratory')])], code=cc('Glucose'), effectiveDateTime='2024-07-28',
                           valueQuantity=dict(value=5.43, unit='mmol/L'))),
        dict(resource=dict(resourceType='Observation', category=[dict(coding=[dict(code='laboratory')])], code=cc('Glucose'), effectiveDateTime='2023-01-02',
                           valueQuantity=dict(value=6.1, unit='mmol/L'))),
        dict(resource=dict(resourceType='Observation', category=[dict(coding=[dict(code='survey')])], code=cc('Survey item'), valueQuantity=dict(value=2, unit='{score}'))),
        dict(resource=dict(resourceType='AllergyIntolerance', code=cc('Penicillin'))),
    ]
    return dict(entry=entries)


def test_fhir_facts_are_read_and_located_on_page_text():
    c = GB.fhir_candidates(bundle())
    assert sorted((x['kind'], x['name']) for x in c) == sorted([
        ('condition', 'Essential hypertension (disorder)'), ('medication', 'Lisinopril 10 MG Oral Tablet'), ('allergy', 'Penicillin'),
        ('vital_sign', 'Systolic Blood Pressure'), ('vital_sign', 'Diastolic Blood Pressure'), ('lab_result', 'Glucose'), ('lab_result', 'Glucose')])
    pages = [(7, 'Problem list\nEssential hypertension since 03/18/2001\nAllergies: penicillin'),
             (8, 'Blood Pressure 119/95 mmHg on Jul 28, 2024\nGlucose on Jul 28, 2024: 5.4 mmol/L\nGlucose 99 mmol/L on some day\nLisinopril 10 MG Oral Tablet')]
    found, unfound, vague = GB.locate(c, pages)
    by = {(f['kind'], f['name']): f for f in found}
    assert by['condition', 'Essential hypertension (disorder)']['pages'] == [7] and by['condition', 'Essential hypertension (disorder)']['date'] == '2001-03-18'
    assert by['allergy', 'Penicillin']['pages'] == [7]
    assert by['medication', 'Lisinopril 10 MG Oral Tablet']['pages'] == [8] and by['medication', 'Lisinopril 10 MG Oral Tablet']['date'] is None   # name only, unique
    assert by['vital_sign', 'Systolic Blood Pressure']['value'] == '119' and by['vital_sign', 'Diastolic Blood Pressure']['value'] == '95'
    glucose = [f for f in found if f['name'] == 'Glucose']
    assert [(f['value'], f['date']) for f in glucose] == [('5.4', '2024-07-28')]          # the other glucose is only seen by name, not evidenced
    assert unfound == [] and vague == 1


def test_a_date_seen_next_to_the_name_without_the_value_is_unfound():
    c = [dict(kind='lab_result', name='Glucose', value=5.43, unit='mmol/L', date='2024-07-28', code=None)]
    found, unfound, vague = GB.locate(c, [(1, 'Glucose 07/28/2024 high')])
    assert found == [] and len(unfound) == 1 and vague == 0


def test_a_value_with_five_decimals_is_found():
    c = [dict(kind='lab_result', name='Peanut IgE Ab', value=0.025542, unit='kU/L', date='2021-11-20', code=None)]
    found, unfound, vague = GB.locate(c, [(1, 'Recorded 2021-11-20 Peanut IgE Ab 0.025542 kU/L')])
    assert len(found) == 1 and found[0]['value'] == '0.025542' and unfound == []
    found, unfound, vague = GB.locate(c, [(1, 'Recorded 2021-11-20 Peanut IgE Ab 0.0255421 kU/L')])      # a different number is not a match
    assert found == [] and len(unfound) == 1


def test_a_dashboard_chart_point_is_labelled_not_printed():
    c = [dict(kind='vital_sign', name='Heart rate', value=99, unit='/min', date='2023-12-13', code=None)]
    found, unfound, vague = GB.locate(c, [(1, 'Heart rate 2016-11-02 2023-12-13 LATEST 97 per minute  Adaptive display scale')])
    assert found == [] and len(unfound) == 1 and unfound[0]['not_printed'] == 'chart'
    found, unfound, vague = GB.locate(c, [(1, 'Heart rate 2023-12-13 high')])
    assert found == [] and len(unfound) == 1 and 'not_printed' not in unfound[0]


def test_allergy_names_count_only_inside_an_allergy_list():
    mk = lambda name: [dict(kind='allergy', name=name, value=None, unit=None, date=None, code=None)]
    stats = {}
    import collections
    stats = collections.Counter()
    page = 'Allergies / sensitivities\n2005-07-11 Latex (substance) environment active'
    assert len(GB.locate(mk('Latex (substance)'), [(1, page)], stats)[0]) == 1 and stats['kept'] == 1
    stats = collections.Counter()
    assert GB.locate(mk('Latex (substance)'), [(1, 'Latex IgE Ab [Units/volume] in Serum 0.18 kU/L')], stats)[0] == []
    assert stats['dropped: lab name'] == 1
    stats = collections.Counter()
    assert GB.locate(mk('Latex (substance)'), [(1, 'Reason for visit: Latex (substance) finished')], stats)[0] == []
    assert stats['dropped: no heading'] == 1
    stats = collections.Counter()
    page = 'Allergy record\nEncounter for problem (procedure) Latex (substance) finished'
    assert GB.locate(mk('Latex (substance)'), [(1, page)], stats)[0] == [] and stats['dropped: encounter'] == 1


def test_condition_and_procedure_names_in_questions_and_titles_do_not_count(monkeypatch):
    import collections
    mk = lambda kind, name: [dict(kind=kind, name=name, value=None, unit=None, date=None, code=None)]
    import re
    monkeypatch.setattr(GB, 'HEADER_MARKER', re.compile(r'\(demo header\)'))
    head = 'running header (demo header) '
    stats = collections.Counter()
    page = 'Mark yes or no. 4 Has lack of transport kept you yes no 5 Stress level 6 how often do you see people'
    assert GB.locate(mk('condition', 'Stress (finding)'), [(1, page)], mention_stats=stats)[0] == [] and stats['condition dropped: questionnaire question'] == 1
    stats = collections.Counter()
    page = head + 'record copy medication reconciliation referral / 2026-10-11 / attachment 3 recent requests'
    assert GB.locate(mk('procedure', 'Medication reconciliation (procedure)'), [(1, page)], mention_stats=stats)[0] == []
    assert stats['procedure dropped: title/header line'] == 1
    stats = collections.Counter()
    page = head + '2021-04-01 procedure Colonoscopy (procedure) completed'                    # a dated list right after the header is not a title
    assert len(GB.locate(mk('procedure', 'Colonoscopy (procedure)'), [(1, page)], mention_stats=stats)[0]) == 1
    stats = collections.Counter()
    page = 'Documented services included oral health education, and 2 additional. On 2023-12-27 services were documented.'
    assert len(GB.locate(mk('procedure', 'Oral health education (procedure)'), [(1, page)], mention_stats=stats)[0]) == 1 and stats['procedure kept'] == 1


def test_one_printed_occurrence_supports_one_gold_fact():
    c = [dict(kind='lab_result', name='Glucose', value=5.4, unit=None, date='2024-07-28', code=None),
         dict(kind='lab_result', name='Glucose', value=5.4, unit=None, date='2023-01-02', code=None)]
    found, unfound, vague = GB.locate(c, [(1, 'Glucose 5.4 mmol/L Jul 28, 2024')])
    assert len(found) == 1 and found[0]['date'] == '2024-07-28' and vague == 1


def test_own_truth_becomes_gold():
    truth = dict(facts=[
        dict(type='lab_result', printed_name='WBC', loinc_display='Leukocytes', value_printed='3.8', printed_unit='x10^3/uL', collected='2019-08-25', doc_id='d1', bundle_page=3),
        dict(type='vital_sign', printed_name='Blood pressure', value_printed='119/95', unit='mmHg', date='2024-07-28', doc_id='d1', bundle_page=4),
        dict(type='condition', printed='MI', expansion='Myocardial infarction', fhir_display='Myocardial infarction (disorder)', doc_id='d1', bundle_page=4),
        dict(type='negated_finding', printed='Denies SOB', expansion='shortness of breath', source='renderer_generated', doc_id='d1', bundle_page=4),
        dict(type='allergy', none_recorded=True, printed='NKDA', doc_id='d1', bundle_page=4),
        dict(type='sender_org', printed='x', doc_id='d1', bundle_page=1)])
    rows, skipped = GB.own_gold(truth)
    assert [(r['kind'], r['name'], r['value'], r['context']) for r in rows] == [
        ('lab_result', 'WBC', '3.8', 'affirmed'), ('vital_sign', 'systolic blood pressure', '119', 'affirmed'), ('vital_sign', 'diastolic blood pressure', '95', 'affirmed'),
        ('condition', 'Myocardial infarction', None, 'affirmed'), ('condition', 'shortness of breath', None, 'negated')]
    assert 'MI' in rows[3]['alt_names'] and dict(skipped) == {'allergy: none recorded': 1, 'sender_org': 1} and rows[4]['origin'] == 'renderer_generated'


def test_source_b_row_becomes_gold():
    row = dict(document_id='DOC-1', principal_diagnosis='Heart failure, acute', medications='Furosemide 40mg | Ramipril 5mg', allergies='penicillin; latex', procedure='')
    text = 'ref DOC-1 Principal diagnosis: Heart failure, acute. Medications: Furosemide 40mg daily. Allergies: Penicillin'
    assert GB.source_b_row_for(text, [row, dict(document_id='DOC-2')]) is row
    found, unfound = GB.source_b_gold(row, [(3, text)])
    assert sorted(f['name'] for f in found) == ['Furosemide 40mg', 'Heart failure, acute', 'penicillin'] and sorted(f['name'] for f in unfound) == ['Ramipril 5mg', 'latex']


def g(i, kind, name, pages, value=None, unit=None, date=None, context='affirmed', alt=()):
    return dict(id=i, kind=kind, name=name, pages=pages, value=value, unit=unit, date=date, context=context, alt_names=list(alt))


def e(kind, name, page, value=None, unit=None, date=None, context='affirmed'):
    return dict(kind=kind, name=name, page=page, value=value, unit=unit, date=date, context=context)


def test_matching_levels_one_to_one_and_side_counts():
    gold = [g('a', 'lab_result', 'Glucose', [2], '5.4', 'mmol/L', '2024-07-28'), g('b', 'lab_result', 'Glucose', [2], '6.1', 'mmol/L'),
            g('c', 'lab_result', 'Sodium', [2], '140', 'mmol/L'), g('d', 'lab_result', 'Potassium', [2], '4.0', 'mmol/L'),
            g('f', 'condition', 'Myocardial infarction', [3], alt=['MI'], date='2001-03-18'), g('h', 'medication', 'Aspirin 81 MG Oral Tablet', [3])]
    extracted = [e('lab_result', 'glucose', 2, '5.4', 'MMOL/L', '2024-07-28'),   # details right
                 e('lab_result', 'Glucose', 2, '6.1', 'mg/dL'),                  # value right, unit wrong
                 e('lab_result', 'Sodium', 2, '150'),                            # found, value wrong
                 e('lab_result', 'Potassium', 2, '4.01'),                        # close but wrong (and found)
                 e('lab_result', 'Glucose', 2, '5.4'),                           # repeat: earns nothing
                 e('condition', 'MI', 3),                                        # found via the other name, no date
                 e('medication', 'aspirin 81 mg daily', 3)]
    C = MF.match(gold, extracted)
    assert (C['gold', 'lab_result'], C['found', 'lab_result'], C['value', 'lab_result'], C['details', 'lab_result']) == (4, 4, 2, 1)
    assert C['close but wrong', 'lab_result'] == 1
    assert (C['found', 'condition'], C['details', 'condition']) == (1, 0) and C['found', 'medication'] == 1 and C['details', 'medication'] == 1
    assert C['right', 'lab_result'] == 4 and C['extracted', 'lab_result'] == 5


def test_pages_duplicates_wrong_patient_and_marks():
    gold = [g('a', 'condition', 'Asthma', [5]), g('n', 'condition', 'Chest pain', [5], context='negated'), g('m', 'condition', 'Diabetes', [5], context='family')]
    extracted = [e('condition', 'Asthma', 9),                  # on a duplicate copy of page 5
                 e('condition', 'Chest pain', 5),              # negated mention filed as affirmed
                 e('condition', 'Diabetes', 5, context='family'),
                 e('condition', 'Asthma', 6),                  # a page of a wrong-patient document
                 e('condition', 'Asthma', 4)]                  # wrong page
    C = MF.match(gold, extracted, duplicate_of={9: 5}, wrong_pages={6})
    assert C['found', 'condition'] == 1 and C['extracted on wrong-patient pages'] == 1
    assert C['wrong without warning', 'negated'] == 1 and C['marked correctly', 'family'] == 1
    assert C['gold', 'condition'] == 1                          # negated and family facts are not part of recall
    assert C['right', 'condition'] == 2 and C['extracted', 'condition'] == 4


def test_gold_fed_back_scores_full_and_a_changed_digit_does_not():
    gold = [g('a', 'lab_result', 'Glucose', [2], '5.4', 'mmol/L', '2024-07-28'), g('b', 'vital_sign', 'Weight', [3], '70', 'kg')]
    back = [e(x['kind'], x['name'], x['pages'][0], x['value'], x['unit'], x['date']) for x in gold]
    C = MF.match(gold, back)
    assert sum(C['details', k] for k in R.KINDS) == 2 and sum(C['right', k] for k in R.KINDS) == 2
    changed = [dict(x, value=str(int(x['value'].replace('.', '')) + 1)) for x in back]
    C = MF.match(gold, changed)
    assert sum(C['value', k] for k in R.KINDS) == 0 and sum(C['found', k] for k in R.KINDS) == 2


def test_naive_baseline_reads_plain_patterns_only():
    text = ('Allergies: penicillin; latex; none\nMedications:\n- Aspirin 81 mg daily\nGlucose 95 mg/dL\nBlood pressure 120/80 mmHg\n'
            'Heart rate 72 /min\n\nImmunizations: Influenza 08/24/2026\n\nMetoprolol 25 mg twice daily')
    facts = NB.extract([(4, text)])
    seen = [(f['kind'], f['name'], f['value'], f['date']) for f in facts]
    assert ('allergy', 'penicillin', None, None) in seen and ('allergy', 'latex', None, None) in seen and not any(f[1] == 'none' for f in seen)
    assert ('medication', 'Aspirin 81 mg daily', None, None) in seen and ('medication', 'Metoprolol 25 mg', None, None) in seen
    assert ('lab_result', 'Glucose', '95', None) in seen and ('vital_sign', 'systolic blood pressure', '120', None) in seen and ('vital_sign', 'diastolic blood pressure', '80', None) in seen
    assert ('vital_sign', 'Heart rate', '72', None) in seen and ('immunization', 'Influenza', None, '2026-08-24') in seen
    assert all(f['page'] == 4 and f['context'] == 'affirmed' for f in facts) and not any('mg/dL' in f['name'] for f in facts)


def test_gold_builder_and_baseline_share_nothing():
    """The gold-building code and the extractor must not reuse each other's patterns or lists (owner's rule, 2026-12-10)."""
    imports = lambda path: re.findall(r'^\s*(?:import|from)\s+([\w.]+)', open(path, encoding='utf-8').read(), re.M)
    for name in ('fact_rules.py', 'gold_build.py', 'match_facts.py', 'add_gold.py', 'score_facts.py'):
        used = set(imports(os.path.join(ROOT, 'tools', 'ood', name))) - {'naive_baseline'} if name == 'score_facts.py' else set(imports(os.path.join(ROOT, 'tools', 'ood', name)))
        assert 'naive_baseline' not in used, name
    shared = set(imports(os.path.join(ROOT, 'tools', 'naive_baseline.py')))
    assert not shared & {'fact_rules', 'gold_build', 'match_facts', 'add_gold', 'score_facts'}


def test_link_check_ignores_only_the_new_field():
    old = dict(pages=[dict(page=1, doc='D01')], documents=[dict(doc='D01')])
    new = dict(pages=[dict(page=1, doc='D01', pool_doc='d0001')], documents=[dict(doc='D01', pool_doc='d0001')])
    assert link_pool.strip_link(old) == link_pool.strip_link(new)
    new['pages'][0]['doc'] = 'D02'
    assert link_pool.strip_link(old) != link_pool.strip_link(new)
