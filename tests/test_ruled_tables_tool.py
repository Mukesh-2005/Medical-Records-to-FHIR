"""The drawn-table test tool (tools/ood/ruled_tables_test.py): its drawing and scoring, with a stand-in for the pipeline."""
import os
import random
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'ood')]
import ruled_tables_test as tool  # noqa: E402

ROWS = [dict(name='Base excess', value='-1.7', top=100, bottom=150), dict(name='Urea', value='7.1', top=150, bottom=200)]
at = lambda y: [1000, 2 * y - 10, 1080, 2 * y + 10]
count = lambda correct, wrong, missed: dict(correct=correct, wrong=wrong, missed=missed)


@pytest.mark.parametrize('facts, off, on', [
    ([('-1.7', at(125), False), ('7.1', at(175), True)], count(1, 0, 1), count(2, 0, 0)),
    ([('1.7', at(125), False), ('-1.7', at(125), True)], count(0, 1, 1), count(0, 1, 1)),        # two readings disagree: still a wrong value there
    ([('1.7', at(125), True)], count(0, 0, 2), count(0, 1, 1)),
    ([('9', at(400), True)], count(0, 0, 2), count(0, 1, 2)),                                    # on no drawn row
    ([('9', None, False)], count(0, 1, 2), count(0, 1, 2)),
])
def test_one_page(facts, off, on):
    assert tool.score(ROWS, facts) == dict(off=off, on=on)


def test_every_drawn_name_is_read_as_a_lab_with_every_shape_of_value():
    from extractor import rows
    from extractor.units import Units
    units = Units()
    for name in tool.NAMES:
        for value in ('7.1', '-1.7', '171', '-17', '1.77', '117.1'):
            for unit in tool.UNITS:
                assert [(r['kind'], r['value']) for r in rows.rows_on_line(f'{name} {value} {unit} 4.0 - 9.0', units)] == [('lab', value)], (name, value, unit)


def test_values_hold_a_one_or_a_seven_and_cover_minus_and_decimals():
    rng = random.Random(3)
    values = [tool.draw_value(rng, shape) for shape in tool.SHAPES for _ in range(50)]
    assert all(('1' in v or '7' in v) and not re.match(r'-?0\d', v) for v in values)
    assert any(v.startswith('-') for v in values) and any('.' in v for v in values)


@pytest.mark.parametrize('style', tool.STYLES)
def test_a_seed_draws_the_same_page_twice(style):
    a, rows_a = tool.draw_page(random.Random(f'7-{style}'), style)
    b, rows_b = tool.draw_page(random.Random(f'7-{style}'), style)
    assert a.tobytes() == b.tobytes() and rows_a == rows_b and len(rows_a) == tool.ROWS


@pytest.mark.parametrize('fax', [False, True])
def test_a_bar_page_has_dark_bars_and_the_grid_test_may_fire_on_it(fax):
    a, b = (tool.draw_bar_page(random.Random(5), fax) for _ in range(2))
    assert a.tobytes() == b.tobytes() and (tool.np.asarray(a) < 128).mean(axis=1).max() > 0.7


def test_the_run_end_to_end_with_a_stand_in_pipeline(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(tool, 'PAGES', 1)
    monkeypatch.setattr(tool, 'BAR_PAGES', 2)
    nothing = lambda pdf, out: seen.append(os.path.basename(pdf)) or {}
    lines, t4, t5 = tool.report(1, *tool.run(1, str(tmp_path), nothing))
    assert seen == ['thin.pdf', 'thick.pdf', 'dotted.pdf', 'faxed.pdf', 'bars.pdf'] and f'0 -> 0 of {4 * tool.ROWS}' in lines[-3] and not t4 and t5
    one_row = lambda pdf, out: {1: [('5', [0, 0, 9, 9], True)]}
    assert tool.report(1, *tool.run(1, str(tmp_path), one_row))[2] is False
