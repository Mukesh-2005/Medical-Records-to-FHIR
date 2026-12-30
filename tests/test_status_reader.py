"""Phase 3 item 2, mark S6: the reader meets every invented case as written (tools/ood/status_cases.py, committed before the reader)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, os.path.join(ROOT, 'tools', 'ood'))
import status
import status_cases as S


def run_case(c):
    text = '\n'.join(c['lines'])
    start = sum(len(x) + 1 for x in c['lines'][:c['at']]) + c['lines'][c['at']].lower().index(c['mention'].lower())
    return status.read_at(text, start, start + len(c['mention']), c['context'])[0]


def test_every_invented_case_as_written():
    wrong = [(c['id'], c['expect'], run_case(c)) for c in S.CASES if run_case(c) != c['expect']]
    assert not wrong, wrong


def test_since_year_is_an_onset_and_never_a_status():
    assert status.read_line('', ' (since 2001)') == (None, '2001')
    assert status.read_line('', ' | Current | since 2010') == ('active', '2010')
    assert status.read_line('', ' resolved in 2015') == ('resolved', None)


def test_only_affirmed_and_history_mentions_are_read():
    for c in ('negated', 'family', 'uncertain'):
        assert status.read_line('', '  Resolved', context=c) == (None, None)
    assert status.read_line('', '  Resolved', context='historical')[0] == 'resolved'
