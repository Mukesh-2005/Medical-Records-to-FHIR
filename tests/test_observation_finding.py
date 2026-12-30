"""Phase 4 item 1, change 1 (A2): a condition whose name comes only from a Clinical Finding that OMOP files under Observation carries the mark
'observation_finding' and its review reason. Invented lists and text. Written and committed BEFORE the change (404a635, xfail strict); nothing is pending now."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
from extractor import blocks, mentions
import s7_review

NAMES = mentions.Names(lists=dict(condition=['asthma', 'stress', 'full time employment'], condition_observation=['stress', 'full time employment'],
                                  procedure=['depression screening', 'knee arthroscopy'], substance=[], vaccine=[], ingredient=[]))


def read(text):
    found, _, _ = mentions.find(text, NAMES, blocks.find_blocks(text, NAMES.is_item), (), [])
    return found


def test_a_condition_from_an_observation_finding_is_marked():
    found = read('Diagnosis: stress\n')
    assert [(r['kind'], r['name'], r['marks']) for r in found] == [('condition', 'stress', ['observation_finding'])]


def test_an_ordinary_condition_is_not_marked():
    found = read('Diagnosis: asthma\n')
    assert [(r['kind'], r['marks']) for r in found] == [('condition', [])]


def test_a_procedure_is_never_marked_and_the_old_lists_still_work_without_the_extra_list():
    assert [(r['kind'], r['marks']) for r in read('Procedure: depression screening\n')] == [('procedure', [])]
    old = mentions.Names(lists=dict(condition=['asthma'], procedure=[], substance=[], vaccine=[], ingredient=[]))
    found, _, _ = mentions.find('Diagnosis: asthma\n', old, blocks.find_blocks('Diagnosis: asthma\n', old.is_item), (), [])
    assert found and found[0]['marks'] == []


def test_the_mark_has_a_review_reason():
    assert 'observation_finding' in s7_review.MARK_REASONS
    assert 'Observation' in s7_review.MARK_REASONS['observation_finding']
