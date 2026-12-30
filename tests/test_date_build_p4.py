"""The before/after date counts of change 2, on invented pairs (kind, key date, base date, new date, cause of the base date)."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import date_build_p4 as B

BEYOND = 'missing: above, nearest, beyond reach'


def test_a_target_fixed_a_harm_and_a_new_wrong_are_counted_apart():
    pairs = [('lab_result', '2021-01-01', None, '2021-01-01', 'above, nearest, beyond reach'),                # target, fixed
             ('lab_result', '2021-01-01', '2020-01-01', '2021-01-01', 'given: inferred; right date: above, nearest, beyond reach'),     # target (a carried date), fixed
             ('lab_result', '2021-01-01', None, '2021-01-02', 'above, nearest, beyond reach'),                  # target, still wrong: and a NEW WRONG
             ('lab_result', '2021-01-01', '2021-01-01', '2021-01-05', None),                                     # harm
             ('lab_result', '2021-01-01', None, '2021-01-01', 'other page, document'),                           # fixed, not a target
             ('vital_sign', '2021-01-01', '2021-01-01', '2021-01-01', None),
             ('condition', '2005-07-11', '2023-12-27', '2005-07-11', 'given: own line; right date: own line')]
    C = B.count(pairs, None)
    assert [C['lab_result', k] for k in ('rows found', 'right before', 'right after', 'TARGET', 'FIXED (target)', 'FIXED (other)', 'HARM', 'NEW WRONG')] == [5, 1, 3, 3, 2, 1, 1, 1]
    assert [C['vital_sign', k] for k in ('right before', 'right after', 'HARM')] == [1, 1, 0]
    assert [C['condition', k] for k in ('TARGET', 'FIXED (target)')] == [1, 1]


def test_each_kind_has_its_own_target_cause():
    assert B.is_target('lab_result', 'above, nearest, beyond reach') and not B.is_target('lab_result', 'own line')
    assert B.is_target('condition', 'given: own line; right date: own line') and not B.is_target('condition', 'above, nearest, beyond reach')


def test_d1v2_sim_a_measurement_line_and_an_unreadable_date_end_the_reach():
    import date_sim_p4 as S
    L = lambda *x: list(x)
    fill = ['Specimen received'] * 14
    assert S.block_date_v2(L('Collected 2021-03-04', *fill, 'Sodium 140 mmol/L'), 15) == '2021-03-04'
    assert S.block_date_v2(L('Pain score 10 /10 April 1, 2006', 'RESULTS', *fill, 'Sodium 140 mmol/L'), 16) is None            # a date on a line with its own number
    assert S.block_date_v2(L('Collected 2021-01-29', 'Specimen collected: 06/03/2026 22:14 Lab ID CL4132', *fill, 'Sodium 140 mmol/L'), 16) is None   # another specimen, date not read
    assert S.block_date_v2(L('Collected 2021-03-04 reported 2021-03-06', *fill, 'x'), 15) == '2021-03-06'
    assert S.block_date_v2(L('Collected 2021-03-04', '', *fill, 'x'), 16) is None
    assert S.own_number('Pain score 10 /10 April 1, 2006') and not S.own_number('Specimen collected: 01/29/2026 16:14 Lab ID CL37898098')
    assert not S.own_number('Reported: 2021-03-09 by Dr Smith') and S.own_number('Page 3 of 7  Collected 2021-03-04')
