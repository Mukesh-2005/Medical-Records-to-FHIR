"""Phase 4, dates: the rules of tools/ood/date_sim_p4.py on invented page text."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import date_sim_p4 as S


def e(kind, text, word, date=None, marks=()):
    return dict(kind=kind, date=date, marks=list(marks), span_start=text.index(word))


def test_d1_takes_the_block_date_beyond_twelve_lines_but_stops_at_a_blank_line():
    far = 'CBC PANEL 2020-11-25 FINAL\n' + 'x\n' * 14 + 'Platelets 480 fL\n'
    assert S.d1(e('lab_result', far, 'Platelets'), far) == '2020-11-25'
    cut = 'CBC PANEL 2020-11-25 FINAL\n' + 'x\n' * 6 + '\n' + 'x\n' * 6 + 'Platelets 480 fL\n'
    assert S.d1(e('lab_result', cut, 'Platelets'), cut) is None
    assert S.d1(e('lab_result', far, 'Platelets', '2020-01-01', ['date_inferred']), far) == '2020-11-25'
    assert S.d1(e('lab_result', far, 'Platelets', '2020-01-01'), far) == '2020-01-01'


def test_d1_stops_at_a_section_heading():
    text = '2020-11-25\nMedications:\nPlatelets 480 fL\n'
    assert S.d1(e('lab_result', text, 'Platelets'), text) is None


def test_d2_needs_a_date_above_within_the_block():
    text = '2005-07-11 Active\nBee venom (substance)\n'
    assert S.d2(e('allergy', text, 'Bee'), text) == '2005-07-11'
    assert S.d2(e('allergy', text, 'Bee', '2001-01-01'), text) == '2001-01-01'
    gap = '2005-07-11 Active\n\nBee venom (substance)\n'
    assert S.d2(e('allergy', gap, 'Bee'), gap) is None


def test_d3_takes_the_date_before_the_name():
    text = '2005-07-11 Latex Active 2023-12-27 Gingival disease Resolved\n'
    assert S.d3(e('condition', text, 'Gingival', '2005-07-11'), text) == '2023-12-27'
    assert S.d3(e('condition', text, 'Latex', '2005-07-11'), text) == '2005-07-11'


def test_d4_reads_an_ambiguous_date_only_when_the_document_shows_the_order():
    page = 'Collected 04/05/2021\nSodium 140 mmol/L\n'
    stats = __import__('collections').Counter()
    shown = page + 'Seen 04/25/2021\n'
    assert S.d4(e('lab_result', page, 'Sodium'), page, [shown], stats) == '2021-04-05'
    assert S.d4(e('lab_result', page, 'Sodium'), page, [page], stats) is None
    assert stats['ambiguous dates left unread (no order shown)'] >= 1
    day = 'Collected 04/05/2021\nSodium 140 mmol/L\nSeen 25/04/2021\n'
    assert S.d4(e('lab_result', day, 'Sodium'), day, [day], stats) == '2021-05-04'


def test_d4_for_a_condition_reads_the_own_line_only():
    text = '04/05/2021 Active\nAsthma\n'
    shown = text + 'Seen 04/25/2021\n'
    import collections
    assert S.d4(e('condition', text, 'Asthma'), text, [shown], collections.Counter()) is None
    own = 'Asthma 04/05/2021\n'
    assert S.d4(e('condition', own, 'Asthma'), own, [own + 'Seen 04/25/2021\n'], collections.Counter()) == '2021-04-05'


def test_d4_for_a_lab_looks_up_twelve_lines_and_d1_d4_goes_further():
    import collections
    far = 'Collected 04/05/2021\n' + 'x\n' * 14 + 'Sodium 140 mmol/L\n'
    doc = [far + 'Seen 04/25/2021\n']
    assert S.d4(e('lab_result', far, 'Sodium'), far, doc, collections.Counter()) is None
    assert S.d14(e('lab_result', far, 'Sodium'), far, doc, collections.Counter()) == '2021-04-05'
