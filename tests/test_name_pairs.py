"""I140: invented multi-page name cases (tools/ood/name_pair_cases.py): pages that share one header layout must not confirm a label word as part of the name, and real
names of two, three and more words must still be written. Made-up names only."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import name_pair_cases as C
import name_pair_run as R

# The cases were committed first (30e90fb: 14 of 27 wrote a wrong name on the code of 92d1294); nothing is pending now.
PENDING = set()


@pytest.mark.parametrize('case', C.CASES, ids=[c[0] for c in C.CASES])
def test_case(case):
    cid, bodies, allowed, _kind = case
    got = R.written(bodies)
    if cid in PENDING and got not in allowed:
        pytest.xfail('written before the change; the first run wrote a wrong name')
    assert got in allowed, (cid, got)


def test_there_are_label_cases_and_real_names_of_two_three_and_more_words():
    assert sum(c[3] == 'label' for c in C.CASES) >= 10 and sum(c[3] == 'must' for c in C.CASES) >= 8
    assert {c[3] for c in C.CASES} == {'label', 'must', 'label_must', 'mixed', 'doubt'}
