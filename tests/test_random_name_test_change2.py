"""Phase 4 item 1, change 2: tools/ood/random_name_test_change2.py. Invented names and a tiny invented list only."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import random_name_test_change2 as T
from extractor import mentions

NAMES = mentions.Names(lists=dict(condition=['asthma', 'anemia', 'gout'], procedure=['knee arthroscopy', 'appendix removal'], substance=[], vaccine=[], ingredient=[]))


def test_r1_text_alternates_bullets_and_plain_items():
    assert T.r1_text('Final diagnoses:', ['asthma', 'anemia'], 0) == 'Final diagnoses:\n- Asthma\nAnemia\n'
    assert T.r1_text('Final diagnoses:', ['asthma', 'anemia'], 1) == 'Final diagnoses:\nAsthma\n- Anemia\n'


def test_r1_family_counts_names_found_only_with_the_rule_on(monkeypatch):
    T.switches(False, False)
    assert T.r1_family(NAMES, ['asthma', 'anemia'], 'condition', ['final'])['found'] == 0
    T.switches(True, False)
    c = T.r1_family(NAMES, ['asthma', 'anemia'], 'condition', ['final'])
    assert c['names'] == 2 and c['found'] == 2


def test_r2_family_finds_only_the_full_line(monkeypatch):
    T.switches(False, True)
    c = T.r2_family(NAMES, ['anemia', 'asthma'])
    assert c['full', 'found'] == 2 and c['full', 'lines'] == 2
    assert c['no date', 'found'] == c['no status', 'found'] == c['neither', 'found'] == 0
    T.switches(False, False)
    assert T.r2_family(NAMES, ['anemia'])['full', 'found'] == 0
    T.switches(True, True)
