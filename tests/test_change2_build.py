"""Phase 4 item 1, change 2 (cause e), BUILD: R1 (section-heading record-state words) and R2 (one-word entry with a date and a status), each with its own switch.
Invented text and tiny invented name lists only. The switches are the environment variables CHANGE2_R1 and CHANGE2_R2 (read at call time; '0' is off, anything else is on).
Cases written before the code."""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
from extractor import blocks, mentions

NAMES = mentions.Names(lists=dict(condition=['asthma', 'anemia', 'gout', 'chronic bronchitis'], procedure=['knee arthroscopy', 'appendix removal', 'wrist fracture repair'],
                                  substance=[], vaccine=[], ingredient=[]))
R1_WORDS = ['performed', 'documented', 'recorded', 'listed', 'done', 'completed', 'confirmed', 'final', 'principal', 'file']


def facts(text, r1='1', r2='1', monkeypatch=None):
    monkeypatch.setenv('CHANGE2_R1', r1)
    monkeypatch.setenv('CHANGE2_R2', r2)
    b = blocks.find_blocks(text, NAMES.is_item)
    specs, _, _ = mentions.find(text, NAMES, b, (), taken=[])
    return [(s['kind'], s['name'].lower(), s['evidence']) for s in specs]


def test_the_ten_words_are_the_hand_chosen_list_and_say_so():
    v = json.load(open(os.path.join(HERE, 'src', 'extractor', 'vocab', 'sections.json'), encoding='utf-8'))
    assert v['qualifiers_record_state'] == R1_WORDS
    assert 'chosen after seeing the headings on our own sets' in v['qualifiers_record_state_note']
    assert 'not evidence that it generalises' in v['qualifiers_record_state_note']
    assert not set(R1_WORDS) & set(v['qualifiers'])          # a separate list: the old qualifiers are not touched


def test_r1_each_word_opens_a_list_when_on_and_none_when_off(monkeypatch):
    for w in R1_WORDS:
        text = f'Procedures {w}:\n- Knee arthroscopy\n- Appendix removal\n'
        assert [x[0] for x in facts(text, '1', '1', monkeypatch)] == ['procedure', 'procedure'], w
        assert facts(text, '0', '1', monkeypatch) == [], w
        text = f'{w.capitalize()} diagnoses:\n- Asthma\n- Chronic bronchitis\n'
        assert [x[0] for x in facts(text, '1', '1', monkeypatch)] == ['condition', 'condition'], w
        assert facts(text, '0', '1', monkeypatch) == [], w


def test_r1_the_examples_of_the_design(monkeypatch):
    for heading, kind, items in [('Procedures performed:', 'procedure', '- Knee arthroscopy'), ('Final diagnoses:', 'condition', '- Asthma'),
                                 ('Diagnosis on file:', 'condition', '- Asthma'), ('Documented conditions:', 'condition', '- Anemia')]:
        text = f'{heading}\n{items}\n'
        assert [x[0] for x in facts(text, '1', '1', monkeypatch)] == [kind], heading
        assert facts(text, '0', '1', monkeypatch) == [], heading


def test_r1_words_outside_the_list_and_non_record_headings_open_nothing(monkeypatch):
    for heading in ['Procedures carried out:', 'Procedures reviewed:', 'Procedure consent form:', 'Procedures price list:', 'Operations manual:', 'Our services:', 'Contents:']:
        text = f'{heading}\n- Knee arthroscopy\n- Appendix removal\n'
        assert facts(text, '1', '1', monkeypatch) == [], heading


def test_r1_touches_only_the_heading_check(monkeypatch):
    monkeypatch.setenv('CHANGE2_R1', '1')
    assert blocks.category('Final diagnoses') == 'problems' and blocks.category('Procedures performed') == 'procedures'
    monkeypatch.setenv('CHANGE2_R1', '0')
    assert blocks.category('Final diagnoses') is None and blocks.category('Procedures performed') is None
    for on in ('1', '0'):
        monkeypatch.setenv('CHANGE2_R1', on)
        assert blocks.category('Active problem list') == 'problems' and blocks.category('Discharge medications') == 'medications'
        assert blocks.category('Procedure consent form') is None and blocks.category('Operations manual') is None


def test_r1_does_not_change_the_known_trap_faults_that_belong_to_the_next_change(monkeypatch):
    # "Conditions of admission:" opened the Problems block (qualifier words "of" and "admission"); change 2 left that as it was. F2 (change 3, switch CHANGE3_F2) now fixes it, so this
    # test keeps F2 off: it checks that R1 alone does not change that heading.
    monkeypatch.setenv('CHANGE3_F2', '0')
    text = 'Conditions of admission:\n- Asthma\n- Anemia\n'
    assert facts(text, '1', '1', monkeypatch) == facts(text, '0', '0', monkeypatch)
    assert facts(text, '1', '1', monkeypatch) != []


def test_r2_needs_a_date_a_status_and_five_letters(monkeypatch):
    on = facts('2021-03-04 Anemia Active\n', '1', '1', monkeypatch)
    assert on == [('condition', 'anemia', 'one-word entry with date and status')]
    assert facts('2021-03-04 Anemia Active\n', '1', '0', monkeypatch) == []
    for text in ['2021-03-04 Anemia\n', 'Anemia Active\n', 'Anemia\n', '2021-03-04 Gout Active\n', 'The leaflet describes Anemia in simple words.\n']:
        assert facts(text, '1', '1', monkeypatch) == [], text


def test_r2_a_negated_or_family_line_stays_marked_not_affirmed(monkeypatch):
    monkeypatch.setenv('CHANGE2_R1', '1')
    monkeypatch.setenv('CHANGE2_R2', '1')
    for text in ['2021-03-04 No anemia Active\n', 'Family history: 2021-03-04 Anemia Active\n']:
        b = blocks.find_blocks(text, NAMES.is_item)
        specs, _, _ = mentions.find(text, NAMES, b, (), taken=[])
        assert all(s['context'] in ('negated', 'family') for s in specs), text


def test_each_switch_alone_and_both(monkeypatch):
    text = 'Final diagnoses:\n- Asthma\n\n2021-03-04 Anemia Active\n'       # the empty line ends the heading's block, so R2 alone must carry the second line
    assert [x[1] for x in facts(text, '0', '0', monkeypatch)] == []
    assert [x[1] for x in facts(text, '1', '0', monkeypatch)] == ['asthma']
    assert [x[1] for x in facts(text, '0', '1', monkeypatch)] == ['anemia']
    assert [x[1] for x in facts(text, '1', '1', monkeypatch)] == ['asthma', 'anemia']


def test_the_switches_default_to_on_and_only_zero_turns_one_off(monkeypatch):
    from extractor import switches
    monkeypatch.delenv('CHANGE2_R1', raising=False)
    monkeypatch.delenv('CHANGE2_R2', raising=False)
    assert switches.on('r1') and switches.on('r2')
    monkeypatch.setenv('CHANGE2_R1', '0')
    assert not switches.on('r1') and switches.on('r2')
    monkeypatch.setenv('CHANGE2_R1', 'off')
    assert switches.on('r1')                       # only '0' is off: a typo must not silently switch a rule off
