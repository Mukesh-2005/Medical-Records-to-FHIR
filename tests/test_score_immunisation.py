"""Phase 4 item 1, change 2: tools/ood/score_immunisation_p4.py. Invented facts and keys only."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import score_immunisation_p4 as S

KEY = [dict(id='g1', kind='immunization', pages=[3], name='Influenza vaccine', alt_names=[], date='2020-01-02'),
       dict(id='g2', kind='immunization', pages=[3], name='Influenza vaccine', alt_names=[], date='2021-02-03'),
       dict(id='g3', kind='immunization', pages=[5], name='Tetanus vaccine', alt_names=[], date='2019-05-06')]


def fact(name, page, date, status='accepted', start=0, method='mention: line with date'):
    return dict(kind='immunisation', page=page, span_start=start, span_end=start + 5, extraction_method=method, status=status, source_text=name, value=dict(name=name), date=date)


def test_only_facts_that_became_accepted_are_counted():
    off = [fact('Influenza vaccine', 3, '2020-01-02', 'review', 0), fact('Tetanus vaccine', 5, '2019-05-06', 'accepted', 10)]
    new = [fact('Influenza vaccine', 3, '2020-01-02', 'accepted', 0), fact('Tetanus vaccine', 5, '2019-05-06', 'accepted', 10), fact('Influenza vaccine', 3, '2021-02-03', 'accepted', 20)]
    assert [f['span_start'] for f in S.newly_accepted(new, off)] == [0, 20]


def test_right_needs_the_name_and_the_date_and_the_page():
    C = S.score(KEY, [fact('Influenza vaccine', 3, '2020-01-02'), fact('Influenza vaccine', 3, '2022-09-09'), fact('Influenza vaccine', 4, '2020-01-02'),
                      fact('Mumps vaccine', 3, '2020-01-02'), fact('Tetanus vaccine', 5, '2019-05-06')])
    assert C['newly accepted'] == 5 and C['right'] == 2
    assert C['wrong: the name is in the key, the date is not'] == 1
    assert C['wrong: no key row with this name on this page'] == 2


def test_a_second_fact_on_one_key_row_is_a_repeat_not_right():
    C = S.score(KEY, [fact('Influenza vaccine', 3, '2020-01-02', start=0), fact('Influenza vaccine', 3, '2020-01-02', start=40)])
    assert C['right'] == 1 and C['repeat of a key row already used'] == 1


def test_a_duplicate_page_counts_as_its_original_and_a_wrong_patient_page_is_wrong():
    C = S.score(KEY, [fact('Tetanus vaccine', 9, '2019-05-06')], {9: 5})
    assert C['right'] == 1
    C = S.score(KEY, [fact('Tetanus vaccine', 5, '2019-05-06')], {}, {5})
    assert C['wrong: on a wrong-patient page'] == 1 and not C['right']


def test_spliced_pages_move_back_and_a_planted_page_is_wrong():
    moved = S.shift_pages([fact('Tetanus vaccine', 8, '2019-05-06'), fact('Tetanus vaccine', 3, '2019-05-06'), fact('Tetanus vaccine', 2, '2019-05-06')], [2, 3])
    assert [f['page'] for f in moved] == [6, -3, -2]
    C = S.score(KEY, moved, {}, {-2, -3})
    assert C['wrong: on a wrong-patient page'] == 2 and C['wrong: no key row with this name on this page'] == 1
    C = S.score(KEY, S.shift_pages([fact('Tetanus vaccine', 7, '2019-05-06')], [1, 2]), {}, {-1, -2})
    assert C['right'] == 1
