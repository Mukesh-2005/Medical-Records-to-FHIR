"""Phase 3 item 2: clause and cue rules (context_cues.py). Invented sentences only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from extractor import context, context_cues as C


def span(text, word):
    s = text.index(word)
    return s, s + len(word)


def net(text, word, others=()):
    s, e = span(text, word)
    return C.unlinked_cue(text, s, e, [(s, e)] + [span(text, w) for w in others])


def test_a_clause_ends_at_a_sentence_stop_but_not_after_a_title():
    text = 'Seen at 9, no rash. Migraine noted; Dr. Vell saw the patient.'
    assert [text[i:].split()[0] for i in C.clause_starts(text)] == ['Migraine', 'Dr.']


def test_a_word_inside_a_mention_name_is_not_a_cue():
    text = 'Zed vaccine, preservative free, adsorbed'
    s, e = span(text, 'free')
    assert not C.keep_cue('NEGATED_EXISTENCE', s, e, text, [(0, len(text))])
    assert C.keep_cue('NEGATED_EXISTENCE', s, e, text, [(0, 3)])


def test_history_and_physical_is_not_a_history_statement():
    text = 'History and physical note: cough'
    assert not C.keep_cue('HISTORICAL', 0, 7, text, [])
    assert C.keep_cue('HISTORICAL', 0, 7, 'History of asthma', [])


@pytest.mark.parametrize('text,cue,family', [
    ('Well child visit', 'child', False),
    # the known price of the owner's rule (I104): a relative who is only present in the sentence also marks what follows
    ('Mother at the bedside, has cough', 'Mother', True),
    ('Mother had asthma', 'Mother', True), ('Fam hx: father w/ asthma', 'father', True), ('Family history of asthma', 'Family', True),
    ('Sister with asthma', 'Sister', True), ('Paternal grandfather: asthma', 'grandfather', True), ("Her mother's asthma", 'mother', True)])
def test_which_relative_words_count_as_family_cues(text, cue, family):
    s, e = span(text, cue)
    assert C.keep_cue('FAMILY', s, e, text, []) == family


def test_safety_net_holds_back_an_unlinked_cue_in_the_same_clause_only():
    assert net('No fever, chills or asthma', 'asthma')
    assert net('Asthma was ruled out', 'Asthma')
    assert not net('Asthma, no fever', 'Asthma')                              # a later "no" does not point back
    assert not net('No fever. Asthma stable', 'Asthma')                       # another sentence
    assert not net('No fever but asthma', 'asthma')                           # a contrast ends the scope
    assert not net('No fever\nAsthma', 'Asthma')                              # another printed line
    assert not net('Zed vaccine preservative free, asthma', 'asthma', ['preservative free'])
    assert not net('Well child visit', 'visit')


@pytest.mark.skipif(not os.path.exists(context.python_path()), reason='the medspaCy environment is not installed')
def test_the_worker_marks_with_the_added_rules():
    text = ('Patient denies asthma. Migraine ruled out. No N/V. Fam hx: father w/ MI.\nWell child visit\n'
            'Td vaccine, preservative free, adsorbed\nHistory and physical, then dressing change')
    words = ['asthma', 'Migraine', 'MI', 'visit', 'Td vaccine, preservative free, adsorbed', 'dressing change']
    targets = [[*span(text, w), w] for w in words]
    result, info = context.run_worker([dict(page=1, text=text, targets=targets)])
    got = {k: context.context_of(v) for k, v in result['targets'].items()}
    assert got == {'asthma': 'negated', 'Migraine': 'negated', 'MI': 'family', 'visit': 'affirmed',
                   'Td vaccine, preservative free, adsorbed': 'affirmed', 'dressing change': 'affirmed'}


def test_a_name_that_begins_with_a_cue_is_held_back():
    assert net('No known asthma', 'No known asthma')
    assert net('Family history of asthma', 'Family history of asthma')
    assert not net('Zed scan without contrast', 'Zed scan without contrast')


@pytest.mark.parametrize('text,word,over', [
    ('Gout two weeks ago, now resolved', 'Gout', True), ('Sinusitis has since resolved', 'Sinusitis', True), ('Seen with resolved otitis', 'otitis', True),
    ('Gout resolved.', 'Gout', True), ('Gout (resolved)', 'Gout', True), ('Gout Resolved', 'Gout', False),
    ('Gout has not resolved', 'Gout', False), ('Gout, partially resolved', 'Gout', False), ('Gout is resolving', 'Gout', False),
    ('He was treated for malaria in 2012', 'malaria', True), ('Treated for malaria while abroad in 2012', 'malaria', True),
    ('He is being treated for malaria diagnosed in 2012', 'malaria', False), ('Treated for malaria since 2012', 'malaria', False),
    ('Treated for malaria in 2030', 'malaria', False)])
def test_a_past_condition_is_resolved_or_treated_in_an_earlier_year(text, word, over):
    s, e = span(text, word)
    assert C.past(text, s, e, 0, len(text), [(s, e)], year=2026) == over


def test_a_pseudo_negation_is_not_a_negation_but_no_further_still_holds_the_mention_back():
    for text in ('No change in gout', 'No significant interval change of gout', 'No increase in gout', 'Not only gout'):
        assert not C.keep_cue('NEGATED_EXISTENCE', 0, 3, text, []), text
        assert not net(text, 'gout'), text
    assert not C.keep_cue('NEGATED_EXISTENCE', 0, 2, 'No further gout', [])
    assert net('No further gout', 'gout')
    assert C.keep_cue('NEGATED_EXISTENCE', 0, 2, 'No gout', []) and net('No gout', 'gout')


@pytest.mark.parametrize('text,cue,family', [('Uncle was found to have gout', 'Uncle', True), ('Her child was later seen for gout', 'child', True),
                                             ('A well child was seen for gout', 'child', False), ('Family Practice clinic for gout', 'Family', False)])
def test_a_family_member_word_counts_wherever_the_diagnosis_follows(text, cue, family):
    s, e = span(text, cue)
    assert C.keep_cue('FAMILY', s, e, text, []) == family


@pytest.mark.skipif(not os.path.exists(context.python_path()), reason='the medspaCy environment is not installed')
def test_the_worker_marks_family_past_and_pseudo_negation():
    lines = [('Uncle was later found to have gout.', 'gout', 'family'), ('There is no increase in the eczema.', 'eczema', 'affirmed'),
             ('He was treated for malaria in 2012.', 'malaria', 'historical'), ('Previous episode of cellulitis.', 'cellulitis', 'historical'),
             ('Sinusitis has now resolved.', 'Sinusitis', 'historical'), ('Resolved otitis, ongoing rhinitis.', 'rhinitis', 'affirmed'),
             ('History of shingles.', 'shingles', 'historical'), ('No further vertigo.', 'vertigo', 'affirmed')]
    text = '\n'.join(s for s, _, _ in lines)
    targets = [[*span(text, w), w] for _, w, _ in lines]
    result, info = context.run_worker([dict(page=1, text=text, targets=targets)])
    assert {k: context.context_of(v) for k, v in result['targets'].items()} == {w: m for _, w, m in lines}


@pytest.mark.parametrize('text,mark', [('There is no change in her gout.', 'affirmed'), ('She has no gout.', 'negated')])
def test_stage_3_does_not_read_a_pseudo_negation_as_a_negation(text, mark):
    from extractor import mentions
    specs, _, _ = mentions.find(text, mentions.Names(lists={'condition': ['gout']}), [])
    assert [(s['name'], s['context']) for s in specs] == [('gout', mark)]
