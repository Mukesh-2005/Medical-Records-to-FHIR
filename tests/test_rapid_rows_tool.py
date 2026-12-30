"""tools/ood/rapid_rows_p4.py: how the marks R1 to R3 are counted. INVENTED facts only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
import rapid_rows_p4 as T

GOLD = [dict(id=1, kind='lab_result', name='Anion gap', value='12', pages=[1]), dict(id=2, kind='lab_result', name='Sodium', value='140', pages=[1]),
        dict(id=3, kind='vital_sign', name='Heart rate', value='72', pages=[1])]


def fact(name, value, kind='lab', added=True, **more):
    return dict(dict(kind=kind, page=1, source_text='', value=dict(name=name, value=value), text_source='ocr_rapid' if added else 'ocr', status='review', conflicts=[], review_reasons=[]), **more)


def test_an_added_row_is_good_only_once_and_only_when_all_of_it_is_right():
    facts = [fact('Sodium', '140', added=False), fact('Aniongap', '12'), fact('Sodium', '140'), fact('Sodium', '14'), fact('Sodlum', '140'), fact('Room', '9'),
             fact('Heartrate', '72'), fact('Heartrate', '72', 'vital')]
    out = T.judge(facts, GOLD, {})
    assert out['normal'] == {'good': 1}
    assert out['added'] == {'good': 2, 'a second time': 1, 'wrong value': 1, 'name not in the key, number is': 1, 'neither name nor number in the key': 1, 'lab and vital mixed up': 1}
    assert T.judge(facts, GOLD, {}, spaces=True)['added']['good'] == 0


def test_the_only_allowed_difference_is_the_conflict_of_a_waiting_row():
    a = fact('Sodium', '740', added=False)
    assert T.differences([a], [dict(a), fact('Sodium', '140')]) == 0
    assert T.differences([a], [dict(a, conflicts=['C001'], review_reasons=['conflict'])]) == 0
    assert T.differences([a], [dict(a, date='2020-01-01', conflicts=['C001'])]) == 1
    assert T.differences([dict(a, status='accepted')], [dict(a, conflicts=['C001'])]) == 1
    assert T.differences([a], []) > 0
