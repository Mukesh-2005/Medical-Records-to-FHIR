"""I139: a history or family section of medspaCy's sectionizer ends at a standard clinical heading printed without a colon (tools/ood/section_cases.py: invented pages).
Runs the real worker in the medspaCy environment; skipped when that environment is not there."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
from extractor import context
import section_cases as C

# The 'ends' and 'family' cases were committed first (bbf1949) and 11 of them failed until the worker change; nothing is pending now.
PENDING = set()


def marks():
    request = []
    for n, (cid, text, word, expected, kind) in enumerate(C.CASES, 1):
        s = text.index(word)
        request.append(dict(page=n, text=text, targets=[[s, s + len(word), f'c{n}']]))
    result, info = context.run_worker(request)
    if result is None:
        pytest.skip('the medspaCy environment is not available: ' + str(info))
    return {cid: context.context_of(result['targets'][f'c{n}']) for n, (cid, *_rest) in enumerate(C.CASES, 1)}


@pytest.fixture(scope='module')
def got():
    return marks()


@pytest.mark.parametrize('case', C.CASES, ids=[c[0] for c in C.CASES])
def test_case(case, got):
    cid, _text, _word, expected, _kind = case
    if cid in PENDING:
        pytest.xfail('written before the worker change') if got[cid] != expected else None
    assert got[cid] == expected, (cid, got[cid])
