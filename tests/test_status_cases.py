"""Phase 3 item 2, session A, mark S6: the invented condition-status cases are well formed and cover every word and form (the reader that must meet them is built in session B)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import status_cases as S


def test_at_least_fifty_cases_each_well_formed_with_a_unique_id():
    assert len(S.CASES) >= 50 and len({c['id'] for c in S.CASES}) == len(S.CASES)
    for c in S.CASES:
        assert 0 <= c['at'] < len(c['lines']) and c['mention'].lower() in c['lines'][c['at']].lower(), c['id']
        assert c['expect'] is None or c['expect'] in S.STATUSES
        assert c['kind'] in S.KINDS and c['context'] in S.CONTEXTS


def test_every_status_is_expected_by_some_case_and_every_form_and_trap_is_present():
    assert {c['expect'] for c in S.CASES} - {None} == S.STATUSES
    assert {c['kind'] for c in S.CASES} == S.KINDS
    assert sum(c['expect'] is None for c in S.CASES) >= 20


def test_every_listed_word_and_every_named_trap_appears():
    text = '\n'.join(' '.join(c['lines']) for c in S.CASES).lower()
    for word in ('active', 'current', 'ongoing', 'inactive', 'resolved', 'cured', 'healed', 'in remission', 'remission', 'recurrence', 'recurrent', 'relapse'):
        assert word in text, word
    for trap in ('not resolved', 'partially resolved', 'unresolved', 'resolved?', 'no resolution', 'to be resolved', 'since', 'chronic', 'resolvecl', 'medical history'):
        assert trap in text, trap
