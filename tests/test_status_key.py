"""Phase 3 item 2, session A: the status key's matcher (made-up records only). Dev measuring tool, not the pipeline."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, os.path.join(ROOT, 'tools', 'ood'))
import status_key as K


def cond(name, date, status, code):
    import fact_rules as R
    return dict(key=R.name_key(name, 'condition'), name=name, date=date, status=status, codes=[('SNOMED', code)])


def fact(name, date, code):
    return dict(name=name, date=date, codes=[['SNOMED', code]])


def test_match_by_code_and_date():
    cs = [cond('Asthma (disorder)', '2010-02-03', 'active', '1'), cond('Pneumonia (disorder)', '2015-06-01', 'resolved', '2')]
    assert K.status_of(fact('Pneumonia', '2015-06-01', '2'), cs) == ('resolved', 'code+date')


def test_same_name_other_date_is_not_mixed_up():
    cs = [cond('Sinusitis', '2016-01-01', 'resolved', '3'), cond('Sinusitis', '2020-01-01', 'active', '3')]
    assert K.status_of(fact('Sinusitis', '2020-01-01', '3'), cs)[0] == 'active'


def test_records_that_disagree_are_ambiguous_and_missing_is_unmatched():
    cs = [cond('Sinusitis', '2016-01-01', 'resolved', '3'), cond('Sinusitis', '2016-01-01', 'active', '3')]
    assert K.status_of(fact('Sinusitis', '2016-01-01', '3'), cs)[0] == 'ambiguous'
    assert K.status_of(fact('Gout', '2016-01-01', '9'), cs)[0] == 'unmatched'


def test_status_not_on_the_fhir_list_is_unmatched():
    assert K.status_of(fact('Gout', '2016-01-01', '9'), [cond('Gout', '2016-01-01', 'unknown', '9')])[0] == 'unmatched'
