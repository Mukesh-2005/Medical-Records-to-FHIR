"""Phase 4, item 2, BUILD 1: F2 (the section phrase "conditions" directly followed by "of" is not a heading) and F1b (a heading line that ends with a colon holds no mention), each with its
own switch (CHANGE3_F2, CHANGE3_F1B; '0' off, '1' on). Invented text and tiny invented name lists only. Cases written before the code."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
from extractor import blocks, mentions, switches

NAMES = mentions.Names(lists=dict(condition=['asthma', 'gout', 'related', 'chronic bronchitis'], procedure=['knee arthroscopy'], substance=[], vaccine=[], ingredient=[]))


def facts(text, monkeypatch, f2='1', f1b='1'):
    monkeypatch.setenv('CHANGE3_F2', f2)
    monkeypatch.setenv('CHANGE3_F1B', f1b)
    b = blocks.find_blocks(text, NAMES.is_item)
    specs, _, _ = mentions.find(text, NAMES, b, (), taken=[])
    return [(s['kind'], s['name'].lower()) for s in specs]


def test_switch_values(monkeypatch):
    for var in ('CHANGE3_F2', 'CHANGE3_F1B', 'CHANGE4_D1'):
        monkeypatch.delenv(var, raising=False)
    assert switches.on('f2') and switches.on('f1b')                 # built ones are on by default
    assert not switches.on('d1')                                    # one that is not built yet is off by default
    monkeypatch.setenv('CHANGE3_F2', '0')
    assert not switches.on('f2')
    monkeypatch.setenv('CHANGE3_F2', 'O')                           # a typo leaves the default
    assert switches.on('f2')
    monkeypatch.setenv('CHANGE4_D1', '1')
    assert switches.on('d1')
    monkeypatch.setenv('CHANGE4_D1', '')
    assert not switches.on('d1')


def test_f2_conditions_of_admission_is_not_a_problems_heading(monkeypatch):
    text = 'Conditions of admission:\n- Asthma\n- Gout\n'
    assert facts(text, monkeypatch, f2='1') == []
    assert [k for k, _ in facts(text, monkeypatch, f2='0')] == ['condition', 'condition']          # today: the heading opens the Problems block


def test_f2_keeps_the_headings_that_are_real_lists(monkeypatch):
    for heading in ('Conditions:', 'List of conditions:', 'Conditions on admission:', 'Summary of conditions:', 'Chronic conditions:'):
        text = f'{heading}\n- Asthma\n- Gout\n'
        assert [k for k, _ in facts(text, monkeypatch)] == ['condition', 'condition'], heading


def test_f2_is_only_the_phrase_conditions(monkeypatch):
    text = 'Procedures of admission:\n- Knee arthroscopy\n'
    assert facts(text, monkeypatch, f2='1') == facts(text, monkeypatch, f2='0')          # the narrow variant: no other section phrase is touched


def test_f1b_a_heading_line_holds_no_mention(monkeypatch):
    text = 'DIAGNOSIS RELATED GROUP CODES:\nDRG 470 major joint\n'
    assert ('condition', 'related') in facts(text, monkeypatch, f1b='0')                              # today: the heading itself makes a fact
    assert facts(text, monkeypatch, f1b='1') == []


def test_f1b_a_line_with_something_after_the_colon_is_untouched(monkeypatch):
    for text in ('Diagnosis: asthma\n', 'DIAGNOSIS: ASTHMA\n', 'Problems: gout\n'):
        assert facts(text, monkeypatch, f1b='1') == facts(text, monkeypatch, f1b='0'), text
        assert facts(text, monkeypatch, f1b='1'), text


def test_f1b_does_not_touch_prose_or_list_items(monkeypatch):
    for text in ('She has a history of asthma and gout.\n', 'Problems:\n- Asthma\n- Gout\n', 'History of asthma:\n'):
        on, off = facts(text, monkeypatch, f1b='1'), facts(text, monkeypatch, f1b='0')
        if text.startswith('History'):
            assert on == [] and off != []                                                           # a heading phrase with a name in it: the stated risk of F1b
        else:
            assert on == off and on, text


def test_f1b_keeps_the_offsets_of_the_lines_below(monkeypatch):
    text = 'DIAGNOSIS RELATED GROUP CODES:\nProblems:\n- Asthma\n'
    monkeypatch.setenv('CHANGE3_F1B', '1')
    b = blocks.find_blocks(text, NAMES.is_item)
    specs, _, _ = mentions.find(text, NAMES, b, (), taken=[])
    assert [(text[s['start']:s['end']]) for s in specs] == ['Asthma']
