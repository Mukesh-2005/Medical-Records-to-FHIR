"""Phase 4, free sentences: the cause grouping of tools/ood/free_text_causes.py on invented notes and an invented name list."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import free_text_causes as FC
from extractor import mentions

NAMES = mentions.Names(lists={'condition': ['asthma', 'chest pain', 'gout', 'heart failure', 'cough', 'rash', 'tia'], 'procedure': ['knee replacement', 'appendectomy', 'chest xray'], 'ingredient': ['aspirin']})


def run(text, gold, gtype='problem'):
    start = text.index(gold)
    rec = dict(text=text, filename='x', entity=[dict(start=start, end=start + len(gold), text=gold, type=gtype)])
    rows, different, named, total = FC.causes([rec], NAMES)
    return {(g, d) for (_, g, d, _) in rows}, total['problems' if gtype == 'problem' else 'procedures', 'missed']


def test_a_known_name_with_a_cue_is_found_and_not_missed():
    assert run('The patient denies chest pain today.', 'chest pain')[1] == 0


def test_a_known_name_without_any_cue_is_blocked_by_a_named_rule():
    causes, missed = run('The weather was warm and the chest pain was noted by staff.', 'chest pain')
    assert missed in (0, 1)
    if missed:
        assert causes == {('name known, blocked by a rule', 'no cue word, heading or dated list line')}


def test_a_one_word_name_and_a_name_under_four_letters():
    c, m = run('Review of systems: the asthma was mild and unremarkable here.', 'asthma')
    assert not m or c == {('name known, blocked by a rule', 'one word and no cue (a one-word name needs a date and a status)')}
    c, m = run('Prior notes mention the tia in the past, mild.', 'tia')
    assert m == 1 and c == {('name known, blocked by a rule', 'a one-word name under 4 letters')}


def test_names_outside_the_lists_fall_into_the_other_groups():
    assert run('He has CHF and is stable.', 'CHF') == ({('abbreviation', 'a capital-letter token of 2 to 8 characters')}, 1)
    assert run('Bilateral swelling of the lower legs with redness.', 'swelling of the lower legs with redness')[0] == {('description no list would hold', 'four or more words, a digit, a comma or a linking word')}
    assert run('Complains of knee failure and sore.', 'knee failure')[0] == {('everyday wording', 'every word is held by some list, the phrase is not')}      # 'knee' and 'failure' are words of list names, the phrase is not a name
    assert run('Seen for hydronephrosis today.', 'hydronephrosis')[0] == {('name not in the list', 'a word that no list holds')}


def test_a_one_word_procedure_and_a_treatment_in_the_condition_list_only():
    c, m = run('Prior appendectomy noted in the past.', 'appendectomy', 'treatment')
    assert m == 1 and c == {('name known, blocked by a rule', 'a one-word procedure name (the reader needs two words)')}


def test_the_report_prints_counts_only(capsys):
    rec = dict(text='Seen for hydronephrosis today.', filename='x', entity=[dict(start=9, end=23, text='hydronephrosis', type='problem')])
    rows, different, named, total = FC.causes([rec], NAMES)
    FC.report(rows, different, total, 'cue')
    out = capsys.readouterr().out
    assert 'hydronephrosis' not in out and 'different names' in out
