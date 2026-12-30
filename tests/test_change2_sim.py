"""Phase 4 item 1, change 2 (design only): the simulation tool's variants and the trap pages, on invented text and tiny invented name lists. Nothing in src/ is changed by the tool."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
sys.path.insert(1, os.path.join(HERE, 'tools'))
import change2_sim as S
import change2_traps as T
from extractor import blocks, mentions

NAMES = mentions.Names(lists=dict(condition=['asthma', 'chronic bronchitis', 'gout flare', 'anemia'], procedure=['knee arthroscopy', 'appendix removal', 'wrist fracture repair'],
                                  substance=[], vaccine=[], ingredient=[]))


@pytest.fixture(autouse=True)
def todays_code(monkeypatch):
    """The simulation tool measures rules against TODAY's code (before change 2). Since the build, that is the real code with both switches off."""
    monkeypatch.setenv('CHANGE2_R1', '0')
    monkeypatch.setenv('CHANGE2_R2', '0')


def facts(find, text, blocks_mod=None):
    b = (blocks_mod or blocks).find_blocks(text, NAMES.is_item)
    specs, _, _ = find(text, NAMES, b, (), taken=[])
    return [(s['kind'], s['name'].lower(), s['evidence']) for s in specs]


def test_every_patch_still_applies_exactly_once_and_base_is_the_real_find():
    for old, _ in S.PATCH:
        assert S.SRC.count(old) == 1
    assert S.make_find({}) is mentions.find
    text = 'Diagnosis: asthma\n'
    assert facts(S.make_find(S.VARIANTS['all']), text) == facts(mentions.find, text)


def test_one_word_entry_needs_a_date_and_a_status():
    f = S.make_find(S.VARIANTS['one_word'])
    assert facts(mentions.find, '2021-03-04 Anemia Active\n') == []
    assert [x[2] for x in facts(f, '2021-03-04 Anemia Active\n')] == ['one-word entry with date and status']
    assert facts(f, '2021-03-04 Anemia\n') == [] and facts(f, 'Anemia Active\n') == [] and facts(f, 'Anemia\n') == []


def test_heading_qualifiers_open_a_list_under_a_heading_of_standard_words_only():
    f = S.make_find({'qualifiers': S.QUAL_WORDS})
    blk = S.make_blocks({'qualifiers': S.QUAL_WORDS})
    text = 'Procedures performed:\n- Knee arthroscopy\n- Appendix removal\n'
    assert facts(mentions.find, text) == []
    assert [x[0] for x in facts(f, text, blk)] == ['procedure', 'procedure']
    trap = 'Procedure consent form:\n- Knee arthroscopy\n- Appendix removal\n'
    assert facts(f, trap, blk) == []


def test_the_rejected_run_rule_does_fire_on_a_contents_list_which_is_why_it_is_rejected():
    f = S.make_find(S.VARIANTS['run'])
    text = 'Contents\nKnee arthroscopy 12\nAppendix removal 14\nWrist fracture repair 19\n'
    assert facts(mentions.find, text) == [] and len(facts(f, text)) == 3


def test_trap_pages_are_deterministic_and_use_only_names_outside_the_keys():
    pages = T.trap_pages(NAMES, {'asthma'}, 5, per_family=3)
    assert pages == T.trap_pages(NAMES, {'asthma'}, 5, per_family=3) and pages
    assert {f for f, _, _ in pages} >= {'table of contents', 'brochure list', 'heading with a section word, not a record list', 'sentence, no cue'}
    assert not any('asthma' in t.lower() for _, t, _ in pages)
