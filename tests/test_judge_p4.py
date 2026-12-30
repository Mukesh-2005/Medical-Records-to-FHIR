"""The fixed accepted-fact scorer (round 6, step 1) on INVENTED facts and key rows: a differing value, unit or name is WRONG, never 'cannot judge'."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import judge_p4 as J


def fact(name, value, unit, date=None):
    return dict(kind='lab', page=1, source_text=f'{name} {value} {unit}', date=date, value=dict(name=name, value=value, unit=unit))


def key(name, value, unit, date=None):
    return dict(type='lab_result', names=[name], value=value, unit=unit, date=date, record=(name, value), context='affirmed')


ROWS = [key('Bilirubin, Total', '1.1', 'mg/dL', '2020-03-01'), key('Platelet Count', '360.2', 'x10^3/uL', '2020-03-01'), key('Glucose', '5.4', 'mmol/L', '2020-03-01')]


def test_right():
    assert J.key_class(fact('Glucose', '5.4', 'mmol/L', '2020-03-01'), ROWS)[0] == 'RIGHT'


def test_lost_decimal_point_is_wrong_not_unjudged():
    assert J.key_class(fact('Bilirubin, Total', '11', 'mg/dL'), ROWS)[0] == 'VALUE'


def test_unit_differs_is_wrong():
    assert J.key_class(fact('Glucose', '5.4', 'mg/dL'), ROWS)[0] == 'UNIT'


def test_garbled_name_with_right_value_and_unit_is_wrong():
    assert J.key_class(fact('Glucoze', '5.4', 'mmol/L'), ROWS)[0] == 'NAME'


def test_date_differs_is_wrong_but_no_date_is_not():
    assert J.key_class(fact('Glucose', '5.4', 'mmol/L', '2020-03-02'), ROWS)[0] == 'DATE'
    assert J.key_class(fact('Glucose', '5.4', 'mmol/L', None), ROWS)[0] == 'RIGHT'


def test_a_name_the_key_does_not_hold_stays_unjudged_by_the_key():
    assert J.key_class(fact('Zinc', '9.9', 'umol/L'), ROWS) is None


def test_clean_page_classes():
    clean = [dict(name='Platelet Count', value='360.2', unit='x10^3/uL', date='2020-03-01'), dict(name='Bilirubin, Total', value='1.1', unit='mg/dL', date='2020-03-01')]
    assert J.clean_class(fact('Platelet Count x10*', '3', '/uL'), clean)[0] in ('VALUE', 'NOT_A_RESULT', 'UNIT', 'NAME')
    assert J.clean_class(fact('Bilirubin, Total', '11', 'mg/dL'), clean)[0] == 'VALUE'
    assert J.clean_class(fact('Bilirubin, Total', '1.1', 'mg/dL', '2020-03-01'), clean)[0] == 'RIGHT'
    assert J.clean_class(fact('Bilirubin, Total', '1.1', 'mg/dL', '2020-04-01'), clean)[0] == 'DATE'
    assert J.clean_class(fact('Bilirubin, Totai', '1.1', 'mg/dL'), clean)[0] == 'NAME'
    assert J.clean_class(fact('Bilirubin, Total', '1.1', 'mg/d'), clean)[0] == 'UNIT'


def test_structure_classes():
    assert J.structure_class('insurance', False, False, False, False) == 'NOT_A_RESULT'
    assert J.structure_class('radiology_report', False, True, False, False) == 'NOT_A_RESULT'
    assert J.structure_class('radiology_report', True, False, False, False) == 'SENTENCE'
    assert J.structure_class('radiology_report', False, False, False, True) == 'NAME'
    assert J.structure_class('radiology_report', False, False, False, False) == 'RIGHT_PRINTED'
    assert J.structure_class('intake_form', False, False, False, False, 'Address Main Street Suite') == 'NOT_A_RESULT'
