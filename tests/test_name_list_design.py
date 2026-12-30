"""Phase 4 item 1, change 1: the design measuring tool (tools/ood/name_list_design.py), invented values only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import pytest

D = pytest.importorskip('name_list_design')


def test_bucket_takes_the_most_clinical_home_of_a_name():
    assert D.bucket('condition', {('Disorder', 'Observation'), ('Clinical Finding', 'Observation')}) == 'Disorder (any domain)'
    assert D.bucket('condition', {('Clinical Finding', 'Condition')}) == 'Clinical Finding, domain Condition or Measurement'
    assert D.bucket('condition', {('Clinical Finding', 'Observation')}) == 'Clinical Finding, domain Observation'
    assert D.bucket('procedure', {('Procedure', 'Measurement')}) == 'Procedure, domain Measurement'
    assert D.bucket('procedure', {('Procedure', 'Procedure'), ('Procedure', 'Observation')}) == 'Procedure, domain Procedure'


def test_norm_keeps_letters_and_digits_only():
    assert D.norm('Type 2 diabetes-mellitus (disorder)') == 'type 2 diabetes mellitus disorder'
    assert D.strip_norm('Type 2 diabetes-mellitus (disorder)') == 'type 2 diabetes mellitus'


def test_make_names_adds_the_widened_names_without_changing_the_base():
    base = {'condition': ['hypertension'], 'procedure': ['knee arthroscopy'], 'substance': [], 'vaccine': [], 'ingredient': []}
    W = {'condition': {'official': ['stress'], 'synonyms': ['high blood pressure']}, 'procedure': {'official': ['depression screening'], 'synonyms': []}}
    a = D.make_names(base, W, False)
    b = D.make_names(base, W, True)
    assert a.which('stress') == {'condition'} and a.which('depression screening') == {'procedure'} and a.which('hypertension') == {'condition'}
    assert not a.which('high blood pressure') and b.which('high blood pressure') == {'condition'}
    assert base['condition'] == ['hypertension']
