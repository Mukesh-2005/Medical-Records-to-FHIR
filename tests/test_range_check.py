"""Phase 3 item 4: the flag, value and printed range of a lab row must not contradict each other (made-up facts)."""
import pytest

import s7_review as S7
from extractor import lab_print

BAD, OUTSIDE = S7.CONTRADICTION, S7.OUTSIDE_NO_FLAG


@pytest.mark.parametrize('value,flag,low,high,want', [
    ('150', 'H', '136', '145', None), ('140', 'H', '136', '145', BAD), ('120', 'H', '136', '145', BAD), ('145', 'H', '136', '145', None),
    ('120', 'L', '136', '145', None), ('140', 'L', '136', '145', BAD), ('150', 'LL', '136', '145', BAD), ('136', 'L', '136', '145', None),
    ('140', 'abnormal', '136', '145', BAD), ('140', 'critical', '136', '145', BAD), ('150', 'abnormal', '136', '145', None), ('136', 'abnormal', '136', '145', None),
    ('150', 'H', None, '200', BAD), ('250', 'H', None, '200', None), ('50', 'L', '40', None, BAD), ('30', 'L', '40', None, None),
    ('150', 'abnormal', None, '200', None),
    ('0.30', 'H', '0.1', '0.3', None), ('150', None, '136', '145', OUTSIDE), ('140', None, '136', '145', None),
    ('Negative', 'H', '1', '2', None), ('140', 'H', None, None, None)])
def test_contradictions(value, flag, low, high, want):
    v = {k: x for k, x in dict(value=value, flag=flag, ref_low=low, ref_high=high).items() if x is not None}
    before = dict(v)
    assert S7.range_check(v) == want and v == before                      # nothing is ever written: no flag is invented


def test_skipped_when_not_checkable():
    base = dict(value='140', flag='H', ref_low='136', ref_high='145')
    assert S7.range_check(dict(base, ref_bands=True)) is None and S7.range_check(dict(base, comparator='<')) is None
    assert S7.range_check(dict(value='5', flag='H', ref_reversed='9-2')) == BAD and S7.range_check(dict(value='5', ref_reversed='9-2')) is None


def test_the_reader_notes_a_reversed_range_and_a_second_range():
    assert lab_print.read('', ' H (ref 9.0-2.0)')['ref_reversed'] == '9.0-2.0' and 'ref_low' not in lab_print.read('', ' H (ref 9.0-2.0)')
    assert lab_print.read('', ' (ref 13-17) 12-15')['ref_bands'] is True
    assert 'ref_bands' not in lab_print.read('', ' H (ref 136-145) 2026-10-01') and 'ref_bands' not in lab_print.read('', ' (ref 3.5-5.1) L')
