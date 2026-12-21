"""A number with no unit is read for review, never dropped and never accepted (made-up names; small injected lists)."""
from extractor import rows, unitless
from extractor.units import Units

TABLE = unitless.Table(unitless={'zedex', 'zed ph'}, analytes={'zedium', 'zedine'})
UNITS = Units()


def read(line):
    return [(r['name'], r['value'], r['unit'], r.get('unit_mark')) for r in rows.rows_on_line(line, UNITS, bare=TABLE)]


def test_an_official_unitless_test_is_read_without_a_unit():
    assert read('Zedex 1.0 Ref: 0.8 to 1.2') == [('Zedex', '1.0', '', 'no_unit_printed')]
    assert read('Zedex 1.02') == [('Zedex', '1.02', '', 'no_unit_printed')]


def test_a_printed_range_is_enough_for_any_name():
    assert read('Quux 7 (3-9)') == [('Quux', '7', '', 'no_unit_printed')]


def test_a_known_name_needs_a_flag_and_a_name_alone_is_not_enough():
    assert read('Zedium 128 L') == [('Zedium', '128', '', 'no_unit_printed')]
    assert read('Zedium 51') == []                                     # "Age 51" ends like this
    assert read('Quux 51') == []


def test_a_sentence_is_not_a_result():
    assert read('Zedium 128 was lower than before') == []
    assert read('Zedex 1.0 was seen in clinic') == []


def test_a_garbled_unit_goes_to_review_for_a_known_name():
    assert read('Zedium 128 zzq/zzq') == [('Zedium', '128', 'zzq/zzq', 'unit_not_recognised')]
    assert read('Quux 128 zzq/zzq') == []


def test_rows_with_a_unit_are_unchanged_and_the_second_end_of_a_range_is_not_a_result():
    assert read('Zedium 128 mmol/L 136-145') == [('Zedium', '128', 'mmol/L', None)]
    assert read('Zedex 1.0 0.8 - 1.2')[0][:2] == ('Zedex', '1.0')
    assert [r[1] for r in read('Zedex 1.0 0.8 - 1.2')] == ['1.0']


def test_dates_are_not_results():
    assert read('Zedex 2025-11-20') == []
