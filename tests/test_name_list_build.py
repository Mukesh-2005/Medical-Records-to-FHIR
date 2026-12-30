"""Phase 4 item 1, change 1 (A2): how the name lists are built from Athena, on invented concept rows only (no Athena file is needed).

Rule (docs/phase4_item1_name_list_design.md): a valid SNOMED concept is a condition name when its SNOMED class is Disorder or Clinical Finding (domains Race and
Gender left out) OR its OMOP domain is Condition (the old rule is kept, so the list only grows); a procedure name when its class is Procedure OR its domain is
Procedure. A condition name whose every SNOMED home is a Clinical Finding filed under domain Observation is also put in the list 'condition_observation' (A2: the
fact it makes carries a visible mark). Written and committed BEFORE the change (404a635; the new-rule cases were xfail, strict); nothing is pending now."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'tools'))
import build_name_lists as B

def row(name, cls, domain, vocab='SNOMED', invalid=''):
    return dict(concept_name=name, concept_class_id=cls, domain_id=domain, vocabulary_id=vocab, invalid_reason=invalid)


@pytest.mark.parametrize('r, expected', [
    (row('Hypertensive disorder', 'Disorder', 'Condition'), 'condition'),
    (row('Odd disorder', 'Disorder', 'Observation'), 'condition'),
    (row('Stress', 'Clinical Finding', 'Observation'), 'condition'),
    (row('Pulse finding', 'Clinical Finding', 'Measurement'), 'condition'),
    (row('Caucasian', 'Clinical Finding', 'Race'), None),
    (row('Female', 'Clinical Finding', 'Gender'), None),
    (row('Depression screening', 'Procedure', 'Observation'), 'procedure'),
    (row('Visual acuity testing', 'Procedure', 'Measurement'), 'procedure'),
    (row('Knee arthroscopy', 'Procedure', 'Procedure'), 'procedure'),
    (row('History of asthma', 'Context-dependent', 'Observation'), None),
    (row('Accident', 'Event', 'Observation'), None),
    (row('Fracture', 'Morph Abnormality', 'Observation'), None),
    (row('Serum sodium', 'Observable Entity', 'Measurement'), None),
    (row('Peanut', 'Substance', 'Observation'), 'substance'),
    (row('House dust mite', 'Organism', 'Observation'), 'substance'),
    (row('Influenza vaccine', 'CVX', 'Drug', vocab='CVX'), 'vaccine'),
    (row('Metformin', 'Ingredient', 'Drug', vocab='RxNorm'), 'ingredient'),
    (row('Anything', 'Disorder', 'Condition', invalid='D'), None),
], ids=lambda x: x if isinstance(x, str) else '')
def test_which_list(r, expected):
    assert B.which_list(r) == expected


def test_condition_observation_holds_only_names_with_no_clinical_home():
    b = B.ListBuilder()
    for r in [row('Stress', 'Clinical Finding', 'Observation'),
              row('Chest pain', 'Clinical Finding', 'Condition'), row('Chest pain', 'Clinical Finding', 'Observation'),
              row('Odd disorder', 'Disorder', 'Observation'),
              row('Pulse finding', 'Clinical Finding', 'Measurement'),
              row('Depression screening', 'Procedure', 'Observation'),
              row('Old finding', 'Clinical Finding', 'Observation', invalid='D'),
              row('Full-time employment', 'Clinical Finding', 'Observation')]:
        b.add(r)
    lists = b.lists()
    assert lists['condition_observation'] == {'stress', 'full time employment'}
    assert {'stress', 'chest pain', 'odd disorder', 'pulse finding', 'full time employment'} <= lists['condition']
    assert 'old finding' not in lists['condition'] and 'depression screening' in lists['procedure'] and 'depression screening' not in lists['condition']


def test_a_name_the_old_rule_listed_stays_listed():
    b = B.ListBuilder()
    b.add(row('Odd context', 'Context-dependent', 'Condition'))        # 8 such concepts exist: the old list held them, the new list must too
    b.add(row('Odd procedure', 'Staging / Scales', 'Procedure'))
    lists = b.lists()
    assert 'odd context' in lists['condition'] and 'odd procedure' in lists['procedure']
