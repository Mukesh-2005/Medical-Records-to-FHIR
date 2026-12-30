"""Phase 4 item 1: the diagnosis tool (tools/ood/miss_causes_p4.py), invented text only. It must read the extractor's own rule and line, never a copy of the rules."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import pytest

M = pytest.importorskip('miss_causes_p4')
from extractor import blocks, mentions

NAMES = mentions.Names(lists={'condition': ['hypertension', 'asthma attack', 'knee pain'], 'procedure': ['knee arthroscopy']})


def run(text):
    b = blocks.find_blocks(text, NAMES.is_item)
    return M.trace_find(text, NAMES, b, (), [])


def only(info):
    assert len(info) == 1
    return next(iter(info.values()))


def test_a_cue_makes_a_fact_and_the_trace_says_it_was_emitted():
    specs, info = run('Diagnosis: hypertension\n')
    assert [s['kind'] for s in specs] == ['condition']
    assert only(info)['last'] == M.LN['append']


def test_a_bare_one_word_condition_is_blocked_at_the_no_kind_line_with_its_reason():
    specs, info = run('Seen today for review hypertension\n')
    rec = only(info)
    assert not specs and rec['last'] == M.LN['nokind'] + 1
    text, line = M.why_no_kind(rec['snap'])
    assert text.startswith('condition') and line == M.LN['condline']


def test_a_known_name_on_an_item_line_without_date_or_status_is_blocked_with_that_reason():
    specs, info = run('asthma attack\n')
    rec = only(info)
    assert not specs
    assert M.why_no_kind(rec['snap'])[0] == 'condition: item line without a date or status'


def test_the_lines_come_from_the_source_of_find_not_from_numbers_in_the_tool():
    import inspect
    src = inspect.getsource(mentions.find).split('\n')
    first = inspect.getsourcelines(mentions.find)[1]
    assert 'if not kind or (kind, key, offset) in seen' in src[M.LN['nokind'] - first]
    assert 'specs.append' in src[M.LN['append'] - first]


def test_occurrences_and_splits():
    text = 'Knee\narthroscopy done; knee pain | and more\n'
    assert M.occurrences(text, 'knee arthroscopy') and M.intact(text, M.occurrences(text, 'knee arthroscopy')[0], ()) == 'line or bar'
    assert M.intact(text, M.occurrences(text, 'knee pain')[0], ()) is None
    assert M.occurrences(text, 'arthroscopy knee') == []
