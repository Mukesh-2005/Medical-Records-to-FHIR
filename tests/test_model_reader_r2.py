"""Phase 4, item 3, last round: the changes N, H, L, S, R, W on INVENTED text only (committed before the simulation is run)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'ood'))
import model_reader_r2 as M


def kept(text, breaks=()):
    return [text[a:b] for a, b in M.running_sentences(text, breaks)]


def cue(text, name):
    start = text.index(name)
    return M.own_cue(text, start, start + len(name))


@pytest.mark.parametrize('text, name, context', [
    ('Negative chest pain, nausea or fever.', 'chest pain', 'uncertain'),
    ('Negative chest pain, nausea or fever.', 'fever', 'uncertain'),
    ('- Negative chest pain.', 'chest pain', 'uncertain'),
    ('Exam today: negative edema.', 'edema', 'uncertain'),
    ('She has gram negative sepsis.', 'sepsis', 'affirmed'),                      # describes the word before it
    ('Negative swelling. He has asthma.', 'asthma', 'affirmed'),                  # another sentence
    ('Negative swelling but he has asthma.', 'asthma', 'affirmed'),
    ('He had a prior stroke.', 'stroke', 'historical'),
    ('He had a previous small stroke.', 'stroke', 'historical'),
    ('She had chest pain prior to surgery.', 'chest pain', 'affirmed'),
    ('She was well prior to stroke onset.', 'stroke', 'affirmed'),                # "prior to" is about time, not history
    ('She was well prior to the stroke.', 'stroke', 'affirmed'),
    ('Seen by the prior team, she has asthma.', 'asthma', 'affirmed'),
])
def test_the_added_cues(text, name, context):
    assert cue(text, name) == context


def test_prior_to_surgery_does_not_make_the_surgery_history():
    assert cue('The antibiotic was given prior to surgery.', 'surgery') == 'affirmed'


@pytest.mark.parametrize('text, name, context', [
    ('Negative for pneumonia.', 'pneumonia', 'negated'),
    ('The patient tested negative for pneumonia.', 'pneumonia', 'negated'),
    ('The patient is negative for pneumonia.', 'pneumonia', 'uncertain'),        # a gap of the existing check ("is negative for"): never affirmed, not changed by this round
    ('No prior stroke.', 'stroke', 'negated'),                                   # a negation wins over "prior"
])
def test_the_existing_check_still_wins(text, name, context):
    start = text.index(name)
    try:
        out = M.marks_of([dict(page=1, text=text, targets=[[start, start + len(name), 'x']])])
    except SystemExit:
        pytest.skip('the medspaCy environment is not here')
    assert out['x'] == context


@pytest.mark.parametrize('text', ['Negative for pneumonia.', 'The patient tested negative for pneumonia.', 'The patient is negative for pneumonia.', '- Negative for pneumonia.'])
def test_the_new_negative_rule_does_not_touch_negative_for(text):
    assert cue(text, 'pneumonia') == 'affirmed'                                  # the added rule says nothing: the existing check decides


def test_separate_lines_are_not_one_sentence_and_wrapped_prose_is():
    assert kept('Chronic cough in the elderly patient\nHeart failure and its care\nAsthma in the young patient\n') == []
    assert kept('He signed the form on asthma care\nPlease return it to the desk today.\n') == []
    wrapped = 'The patient came in because the left knee had been\nswollen for two days and she could not walk.\n'
    assert kept(wrapped) == [wrapped.strip()]


def test_a_sentence_needs_a_stop_and_a_tie_to_a_patient():
    assert kept('the patient was seen in the clinic for a routine follow up visit today at noon\n') == []
    assert kept('The chancroid of the old building was painted last week.\n') == []
    assert kept('This booklet explains asthma in simple words for visitors.\n') == []
    assert kept('He has had chest pain for three days now.\n') != []
    assert kept('This pleasant elderly woman came with a painful swollen knee.\n') != []
    assert kept('CT of the chest showed a small left pleural effusion.\n') != []


def test_the_sentence_after_a_tied_one_is_read_but_the_tie_is_not_passed_on():
    text = 'She came in with a very painful left knee. The swelling was worse in the early morning. The weather was cold during the whole week.\n'
    assert len(kept(text)) == 2


def test_short_and_bulleted_sentences_need_their_own_tie():
    assert kept('Denies chest pain.\n') == ['Denies chest pain.']
    assert kept('Swelling was noted.\n') == []
    assert kept('He coughs.\n') == []                                            # under three words
    assert kept('- She has had a dry cough for two weeks.\n') == ['She has had a dry cough for two weeks.']
    assert kept('- The booklet explains asthma in simple words.\n') == []
    assert kept('- asthma\n- heart failure\n') == []


class Names:
    lists = {'removal of tumor of breast': {'procedure'}, 'tumor of breast': {'condition'}, 'tumor': {'condition'}, 'fracture of arm': {'condition', 'procedure'}}

    def which(self, text):
        return self.lists.get(text, set())


@pytest.mark.parametrize('text, name, inside', [
    ('She had removal of tumor of breast last year.', 'tumor', True),
    ('She has a tumor of breast.', 'tumor', False),
    ('She has a fracture of arm.', 'fracture', False),                           # also a condition
])
def test_a_name_inside_a_procedure_name(text, name, inside):
    start = text.index(name)
    assert M.inside_procedure(text, start, start + len(name), Names()) is inside


def test_without_the_changes_the_filter_is_the_first_rounds(monkeypatch):
    from extractor import prose
    monkeypatch.setattr(M, 'changes', frozenset())
    text = ('Contents\nChronic cough in the elderly 12\nHeart failure and its care 14\n\n- a dry cough for two weeks now and then.\n'
            'The patient came in because the knee\nhad been swollen for two days. She felt well otherwise and went home.\nplain text of ten words or more without any stop at all\n')
    assert M.running_sentences(text) == prose.running_sentences(text)
