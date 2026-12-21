"""Step 2.6a: the gold keeps codes as new fields only, and the code scorer's rules (made-up data)."""
import collections
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import gold_build as GB
import match_facts as MF
import score_codes as SC
from records import Fact


class NoAthena:
    ids = {}

    def load(self, pairs):
        pass

    def same(self, a, b):
        return False


def fact(code=None, system='SNOMED', **kw):
    return Fact(fact_id='1', kind='condition', packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text='x', value={},
                code=code, code_system=system, **kw)


def test_own_gold_keeps_every_code_and_splits_blood_pressure():
    base = dict(doc_id='D1', bundle_page=1)
    truth = dict(facts=[dict(base, type='vital_sign', printed_name='Blood pressure', value_printed='120/80', unit='mm[Hg]', system='LOINC', code='85354-9'),
                        dict(base, type='condition', printed='J45.9 Zed asthma', system='SNOMED', code='111'),
                        dict(base, type='negated_finding', printed='zed pain')])
    rows, _ = GB.own_gold(truth)
    assert [r['codes'] for r in rows] == [[['LOINC', '8480-6']], [['LOINC', '8462-4']], [['SNOMED', '111']], []]
    assert [r['code'] for r in rows] == ['85354-9', '85354-9', '111', None]                    # the old field is untouched
    assert rows[2]['printed'] == 'Zed asthma'


def test_own_gold_unit_code_is_the_printed_units():
    base = dict(doc_id='D1', bundle_page=1, type='lab_result', printed_name='Zed', value_printed='5', system='LOINC', code='1-1', ucum_unit='mg/dL')
    rows, _ = GB.own_gold(dict(facts=[dict(base, printed_unit='mg/dL'), dict(base, printed_unit='mmol/L', si_conversion=dict(to_unit='mmol/L'))]))
    assert [r['unit_code'] for r in rows] == ['mg/dL', 'mmol/L']


def test_a_two_drug_name_is_matched_as_both_drugs():
    g = dict(kind='medication', name='abol 2 MG / zedol 5 MG Oral Tablet', alt_names=[], pages=[1])
    assert MF._names(g) == {'abol zedol'}
    assert MF._same(g, dict(kind='medication', name='abol / zedol', page=1), MF._names(g))
    assert not MF._same(g, dict(kind='medication', name='abol', page=1), MF._names(g))              # half of it is not the product
    assert MF._key('zedol 5 MG tablet', 'medication') == 'zedol'                                     # one drug: unchanged


def test_fhir_candidates_keep_the_components_own_codes():
    cc = lambda system, code, text: dict(coding=[dict(system=system, code=code, display=text)])
    loinc = 'http://loinc.org'
    q = lambda v: dict(value=v, unit='mm[Hg]', system=GB.UCUM, code='mm[Hg]')
    obs = dict(resourceType='Observation', category=[dict(coding=[dict(code='vital-signs')])], code=cc(loinc, 'P-1', 'Panel'),
               effectiveDateTime='2020-01-01', component=[dict(code=cc(loinc, 'C-1', 'Zed upper'), valueQuantity=q(1))])
    cond = dict(resourceType='Condition', code=cc('http://snomed.info/sct', '111', 'Zed asthma'))
    out = GB.fhir_candidates(dict(entry=[dict(resource=obs), dict(resource=cond)]))
    assert [(c['codes'], c['code'], c['unit_code']) for c in out] == [([['LOINC', 'C-1']], 'P-1', 'mm[Hg]'), ([['SNOMED', '111']], None, None)]


def test_verdicts():
    gold = [['SNOMED', '111']]
    assert SC.verdict(fact('111'), 'SNOMED condition', gold, NoAthena()) == 'right'
    assert SC.verdict(fact('222'), 'SNOMED condition', gold, NoAthena()) == 'wrong'
    assert SC.verdict(fact('111', 'LOINC'), 'SNOMED condition', gold, NoAthena()) == 'wrong'              # a code from another vocabulary
    assert SC.verdict(fact('111'), 'SNOMED condition', [], NoAthena()) == 'no gold code'


def test_same_concept_needs_a_direct_link_not_a_shared_target():
    a = SC.Athena()
    a.ids = {('X', 'narrow1'): {'1'}, ('X', 'narrow2'): {'2'}, ('Y', 'broad'): {'9'}}
    a.maps.update({'1': {'9'}, '2': {'9'}})
    assert a.same(('X', 'narrow1'), ('Y', 'broad')) and a.same(('Y', 'broad'), ('X', 'narrow1'))
    assert not a.same(('X', 'narrow1'), ('X', 'narrow2'))


def test_precision_line_is_no_wrong_code_when_there_are_few():
    f = lambda right, wrong: dict(right=right, wrong=wrong, precision=100 * right / (right + wrong) if right + wrong else None)
    assert SC.precision_met(f(10, 0)) and not SC.precision_met(f(10, 1))
    assert SC.precision_met(f(99, 1)) and not SC.precision_met(f(97, 3))


def test_stress_rows_are_grouped_by_the_owners_verdicts():
    import pytest
    if not os.path.exists(os.path.join(SC.ROOT, 'stress_sets', 'terminology_stress.csv')):
        pytest.skip('needs stress_sets/terminology_stress.csv (not published: it holds official vocabulary names)')
    groups = collections.Counter((r['category'], r['group']) for r in SC.stress_rows())
    assert groups['condition', 'checked'] == 34 and groups['procedure', 'checked'] == 9 and groups['medication', 'checked'] == 27
    assert groups['lab', 'checked'] == 3 and groups['lab', 'not exact (narrower or broader)'] == 38
    assert groups['unit', 'checked'] == 17 and groups['must_be_unmapped', 'must stay unmapped'] == 10
    assert sum(groups.values()) == 142                                                                    # 152 rows less the 10 context rows
