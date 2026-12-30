"""Agreement test of the second reading (candidate J), on INVENTED readings."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import second_reading_p4 as SR


def fact(value, unit, ref, name='Bilirubin, Total'):
    return dict(value=dict(name=name, value=value, unit=unit, unit_printed=unit, ref_printed=ref))


def test_agrees_when_value_unit_and_range_are_read_again():
    assert SR.agrees(fact('1.1', 'mg/dL', '0.1 - 1.2'), 'Bilirubin, Total 1.1 mg/dL 0.1-1.2')


def test_a_lost_decimal_point_in_one_reading_is_a_disagreement():
    assert not SR.agrees(fact('11', 'mg/dL', 'O.1- 1.2'), 'Bilirubin, Total 1.1 mg/dL 0.1 - 1.2')


def test_a_value_that_is_only_part_of_a_longer_number_does_not_agree():
    assert not SR.agrees(fact('3', '/uL', ''), 'Platelet Count 360.2 x10^3/uL 150.0-400.0')


def test_split_unit_disagrees_with_the_whole_unit():
    assert not SR.agrees(fact('3', '/uL', '150.0 - 400.0'), 'Platelet Count 360.2 x10^3/uL 150.0 - 400.0')


def test_name_words_are_checked_only_in_the_option_with_the_name():
    f = fact('1.1', 'mg/dL', '0.1 - 1.2', 'Bilirubin, Totai')
    assert SR.agrees(f, 'Bilirubin, Total 1.1 mg/dL 0.1 - 1.2')
    assert not SR.agrees(f, 'Bilirubin, Total 1.1 mg/dL 0.1 - 1.2', with_name=True)
