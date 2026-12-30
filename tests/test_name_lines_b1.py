"""Phase 3 item 3, step B1: 67 invented name lines (tools/ood/name_cases.py). Pass mark: at least 38 of 40 name lines right, 0 wrong (a non-name read as a name,
or a name cut or joined wrongly), and every trap stays unread."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import identity
import name_cases as C

# B1 was written and committed before the reader change (cd1be9f; 40 of the 67 lines were pending then). Nothing is pending now.
PENDING = set()   # I138 lines were pending in ebc9d68 and pass since the number-label change


def _marks(case):
    return [pytest.mark.xfail(strict=True, reason='B1 written before the reader change')] if case[0] in PENDING else []


@pytest.mark.parametrize('line,expected,kind', [pytest.param(*c, marks=_marks(c), id=c[0][:50]) for c in C.CASES])
def test_name_line(line, expected, kind):
    assert C.outcome(identity, line, expected) == 'right'


def test_there_are_at_least_forty_name_lines_and_traps_of_every_kind():
    assert sum(c[1] is not None for c in C.CASES) >= 40 and sum(c[1] is None for c in C.CASES) >= 15
    assert {c[2] for c in C.CASES} == {'plain', 'boundary', 'shape', 'both', 'trap'}
