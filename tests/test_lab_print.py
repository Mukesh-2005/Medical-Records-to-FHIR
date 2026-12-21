"""Step 2.7c: printed flags and reference ranges (made-up rows)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from extractor import lab_print as F


def test_flag_and_two_limits_after_the_unit():
    assert F.read('Zedium ', ' 4.0 - 11.0 L', True) == dict(ref_low='4.0', ref_high='11.0', ref_printed='4.0 - 11.0', flag='L', flag_printed='L')
    assert F.read('Zedium ', ' H 13.5-17.5', True)['flag'] == 'H'
    assert F.read('Zedium ', ' (3.5 to 5.2 mmol/L) High') == dict(ref_low='3.5', ref_high='5.2', ref_printed='3.5 to 5.2', flag='H', flag_printed='High')
    assert F.read('Zedium ', ' (H), Zedine') == dict(flag='H', flag_printed='H')
    assert F.read('Zedium ', ' *') == dict(flag='abnormal', flag_printed='*')


def test_one_limit():
    assert F.read('Zedium ', ' > 60.0 L', True) == dict(ref_low='60.0', ref_printed='> 60.0', flag='L', flag_printed='L')
    assert F.read('Zedium ', ' ref: <5') == dict(ref_high='5', ref_printed='<5')


def test_what_is_not_a_flag_or_a_range():
    for tail in ('', ' Low risk', ' High-density', ' 4.0 - 11.0', ' on 2023-12-13', ' 4,000 - 11,000', ' 129/77', ' NOT PROVIDED --', ' Normal', ' N', ' h', ' seen at 3 - 4 pm'):
        assert F.read('Zedium ', tail) == {}, tail
    assert F.read('Zedium ', ' 2023-12-13', True) == {}


def test_flag_before_the_value_needs_a_flag_column():
    assert F.read('Zedium H ', '') == {}
    assert F.read('Zedium H ', '', False, True) == dict(flag='H', flag_printed='H')


def test_rows_of_one_line_do_not_share_flags():
    text = 'Zedium 5 mmol/L (H), Zedine 7 mmol/L'
    rows = [dict(kind='lab', name='Zedium', value='5', unit_printed='mmol/L', start=0, end=15), dict(kind='lab', name='Zedine', value='7', unit_printed='mmol/L', start=21, end=36)]
    assert [r['lab_print'] for r in F.add(rows, text)] == [dict(flag='H', flag_printed='H'), {}]


def test_a_heading_of_an_earlier_page_still_counts():
    rows = lambda: [dict(kind='lab', name='Zedium', value='5', unit_printed='mmol/L', start=0, end=15)]
    text = 'Zedium 5 mmol/L 3.5 - 5.1 H'
    assert F.add(rows(), text)[0]['lab_print'] == {}
    assert F.add(rows(), text, (True, False))[0]['lab_print']['flag'] == 'H'


def test_a_limit_sign_stuck_to_the_unit():
    rows = [dict(kind='lab', name='Zedium', value='5', unit_printed='mL/min>', start=0, end=16)]
    assert F.add(rows, 'Zedium 5 mL/min> 60.0 L', (True, False))[0]['lab_print'] == dict(ref_low='60.0', ref_printed='> 60.0', flag='L', flag_printed='L')


def test_scan_noise_around_the_flag_column():
    assert F.read('Zedium ', ' 3.5-5.0 . H', True)['flag'] == 'H'
    assert F.read('Zedium ', ' 3-5-5-0 H', True, True) == dict(flag='H', flag_printed='H')
    assert F.read('Zedium ', ' 3-5-5-0 H', True) == {}
    assert F.read('Zedium ', ' seen in ward H', True, True) == {}
