"""Phase 4 item 2 (dates): tools/ood/date_causes_p4.py. Invented page text only."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import date_causes_p4 as D

PAGE = 'Collected 2021-03-04\nSodium 140 mmol/L\n\nPotassium 4.1 mmol/L 2021-03-05\nChloride 100 mmol/L\n'


def at(word):
    return PAGE.index(word)


def test_where_the_right_date_is_printed():
    assert D.where_printed('2021-03-05', PAGE, at('Potassium')) == 'own line'
    assert D.where_printed('2021-03-04', PAGE, at('Sodium')) == 'above, nearest, within reach'
    assert D.where_printed('2021-03-04', PAGE, at('Chloride')) == 'above, other nearer'
    assert D.where_printed('2021-03-05', PAGE, at('Sodium')) == 'below only'
    assert D.where_printed('2020-01-01', PAGE, at('Sodium')) is None


def test_a_far_date_is_beyond_reach():
    text = '2021-03-04\n' + '\n' * 20 + 'Sodium 140\n'
    assert D.where_printed('2021-03-04', text, text.index('Sodium')) == 'above, nearest, beyond reach'


def test_first_cause_missing_and_wrong():
    e = dict(raw_page=1, span_start=at('Chloride'), marks=[])
    sodium = dict(e, span_start=at('Sodium'))
    assert D.first_cause('2021-03-04', None, sodium, {1: PAGE}, [1]) == ('missing', 'above, nearest, within reach')
    assert D.first_cause('2021-03-05', None, sodium, {1: PAGE}, [1]) == ('missing', 'below only')
    status, cause = D.first_cause('2021-03-04', '2021-03-05', sodium, {1: PAGE}, [1])
    assert status == 'wrong' and cause == 'given: other; right date: above, nearest, within reach'
    assert D.first_cause('2021-03-09', None, e, {1: PAGE, 2: 'Seen 2021-03-09\n'}, [1, 2]) == ('missing', 'other page, document')
    assert D.first_cause('2021-03-09', None, e, {1: PAGE, 2: 'Seen 2021-03-09\n'}, [1]) == ('missing', 'other page, packet')
    assert D.first_cause('2021-03-10', None, e, {1: PAGE}, [1]) == ('missing', 'not readable: not printed anywhere')
    assert D.first_cause('2021-03-10', None, e, {1: PAGE + '10/03/2021\n'}, [1]) == ('missing', 'not readable: ambiguous day/month numeric form')


def test_the_source_of_the_given_date():
    assert D.source_of_given('2021-03-05', PAGE, at('Potassium'), []) == 'own line'
    assert D.source_of_given('2021-03-04', PAGE, at('Sodium'), []) == 'above'
    assert D.source_of_given('2021-03-04', PAGE, at('Sodium'), ['date_inferred']) == 'inferred (mark)'


def test_pairing_needs_the_name_the_page_and_the_value():
    gold = [dict(id='g1', kind='lab_result', pages=[1], name='Sodium', alt_names=[], value=140, unit='mmol/L', date='2021-03-04')]
    ok = dict(kind='lab_result', name='Sodium', value=140, unit='mmol/L', date=None, page=1)
    bad = dict(kind='lab_result', name='Sodium', value=139, unit='mmol/L', date=None, page=1)
    assert D.pair(gold, [ok]) == [(gold[0], ok)]
    assert D.pair(gold, [bad]) == []
