"""Phase 4, free sentences: tools/ood/free_text_score.py on INVENTED notes (no real file is read)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import free_text_score as F
from extractor import mentions

NAMES = mentions.Names()
TEXT = ('HISTORY OF PRESENT ILLNESS\nPatient denies chest pain and has no fever. She has a history of asthma and hypertension. '
        'She underwent appendectomy in 2019. Started on metformin. Chest x-ray was normal.\n')


def ent(word, kind, nth=0):
    start = -1
    for _ in range(nth + 1):
        start = TEXT.index(word, start + 1)
    return dict(char_start=start, char_end=start + len(word), text=word, type=kind)


def record():
    return dict(text=TEXT, filename='note_1.txt', entity=[
        ent('chest pain', 'problem'), ent('denies', 'negation'), ent('fever', 'problem'), ent('no', 'negation', 1), ent('asthma', 'problem'), ent('hypertension', 'problem'),
        ent('appendectomy', 'treatment'), ent('metformin', 'drug'), ent('Chest x-ray', 'test')])


def test_the_invented_note_is_read_as_the_tool_counts_it():
    ents = [dict(start=e['char_start'], end=e['char_end'], text=e['text'], type=e['type']) for e in record()['entity']]
    C = F.score([dict(text=TEXT, entity=ents, filename='note_1.txt')], NAMES)
    assert C['problems', 'gold', 'negated'] == 2 and C['problems', 'gold', 'affirmed'] == 2
    assert C['problems', 'found', 'negated'] == 2 and C['problems', 'found with the right context', 'negated'] == 2
    assert C['problems', 'found', 'affirmed'] == 1                                   # asthma found, hypertension missed
    assert C['problems', 'predicted'] == 4 and C['problems', 'predicted matching a gold of its type'] == 3
    assert C['problems', 'unmatched predicted, overlaps a gold of type NONE'] == 1   # the heading word ILLNESS
    assert C['procedures', 'gold', 'affirmed'] == 1 and C['procedures', 'found', 'affirmed'] == 0 and C['procedures', 'predicted'] == 0


def test_the_negation_mode_changes_which_gold_is_negated():
    ents = [dict(start=e['char_start'], end=e['char_end'], text=e['text'], type=e['type']) for e in record()['entity']]
    only_overlap = F.score([dict(text=TEXT, entity=ents, filename='x')], NAMES, 'overlap')
    assert only_overlap['problems', 'gold', 'negated'] == 0                          # the cue words do not overlap the problems
    cue = F.score([dict(text=TEXT, entity=ents, filename='x')], NAMES, 'cue')
    assert cue['problems', 'gold', 'negated'] == 2


def test_a_cue_in_another_sentence_does_not_negate():
    text = 'No fever today. Asthma is known.'
    neg = dict(start=0, end=2, text='No', type='negation')
    asthma = dict(start=text.index('Asthma'), end=text.index('Asthma') + 6, text='Asthma', type='problem')
    assert not F.negated(asthma, [neg], text, mentions.sentence_bounds(text), 'cue')


def test_match_is_one_to_one_and_exact_spans_come_first():
    golds = [dict(start=0, end=10), dict(start=5, end=10)]
    preds = [dict(start=5, end=10)]
    pairs, exact = F.match(golds, preds)
    assert pairs == {1: 0} and exact == {1}                                         # the exact gold takes it, the overlapping one gets nothing


def test_reading_both_entity_shapes_and_json_lines(tmp_path):
    rec = record()
    as_list = dict(rec, entity=[[e['char_start'], e['char_end'], e['text'], e['type']] for e in rec['entity']])
    p1, p2 = tmp_path / 'a.json', tmp_path / 'b.jsonl'
    p1.write_text(json.dumps([rec]), encoding='utf-8')
    p2.write_text(json.dumps(as_list) + '\n', encoding='utf-8')
    one, two = F.read_records(str(p1)), F.read_records(str(p2))
    assert one == two and one[0]['entity'][0]['type'] == 'problem'


def test_an_offset_that_does_not_match_its_text_is_counted():
    C = F.score([dict(text='asthma.', entity=[dict(start=0, end=3, text='asthma', type='problem')], filename='x')], NAMES)
    assert C['entities whose text differs from text[start:end]'] == 1


def test_the_private_file_must_lie_outside_the_repository_even_on_another_drive():
    assert F.inside_repository(os.path.join(F.ROOT, 'x.txt'))
    assert not F.inside_repository(os.path.join(os.environ.get('TEMP', 'C:\\Temp'), 'x.txt'))
    assert not F.inside_repository('Z:\\elsewhere\\x.txt')


def test_cue_is_the_default_and_one_cue_covers_a_whole_list():
    text = 'She denies fever, chills or cough. Asthma is known.'
    neg = dict(start=text.index('denies'), end=text.index('denies') + 6, text='denies', type='negation')
    one = lambda word: dict(start=text.index(word), end=text.index(word) + len(word), text=word, type='problem')
    bounds = mentions.sentence_bounds(text)
    assert all(F.negated(one(w), [neg], text, bounds, 'cue') for w in ('fever', 'chills', 'cough'))             # every later problem of the sentence
    assert not F.negated(one('Asthma'), [neg], text, bounds, 'cue')                                              # the next sentence is not covered
    ents = [neg] + [one(w) for w in ('fever', 'chills', 'cough')]
    C = F.score([dict(text=text, entity=ents, filename='x')], NAMES)                                              # no mode given: cue
    assert C['problems', 'gold', 'negated'] == 3 and C['problems', 'gold', 'affirmed'] == 0


def test_a_stop_word_ends_the_reach_of_a_cue():
    text = 'No fever but cough, and no rash however asthma persists.'
    negs = [dict(start=0, end=2, text='No', type='negation'), dict(start=text.index('no rash'), end=text.index('no rash') + 2, text='no', type='negation')]
    one = lambda word: dict(start=text.index(word), end=text.index(word) + len(word), text=word, type='problem')
    bounds = mentions.sentence_bounds(text)
    assert F.negated(one('fever'), negs, text, bounds, 'cue')
    assert not F.negated(one('cough'), negs[:1], text, bounds, 'cue')                                            # "but" stops the first cue
    assert F.negated(one('rash'), negs[1:], text, bounds, 'cue')
    assert not F.negated(one('asthma'), negs[1:], text, bounds, 'cue')                                           # "however" stops the second
    for word in F.STOP_WORDS:
        t = f'No fever {word} cough.'
        assert not F.negated(dict(start=t.index('cough'), end=t.index('cough') + 5, text='cough', type='problem'), [dict(start=0, end=2, text='No', type='negation')], t, mentions.sentence_bounds(t), 'cue')


def test_a_stop_word_inside_a_word_is_not_a_stop_word():
    text = 'No fever, butterfly rash, yetis.'
    neg = dict(start=0, end=2, text='No', type='negation')
    rash = dict(start=text.index('rash'), end=text.index('rash') + 4, text='rash', type='problem')
    assert F.negated(rash, [neg], text, mentions.sentence_bounds(text), 'cue')


def test_test_entities_are_reported_apart_and_never_counted_as_procedures():
    text = 'Blood pressure was 120/80 mmHg. She underwent appendectomy.\n'
    ents = [dict(start=0, end=24, text='Blood pressure was 120/80', type='test'), dict(start=text.index('appendectomy'), end=text.index('appendectomy') + 12, text='appendectomy', type='treatment')]
    C = F.score([dict(text=text, entity=ents, filename='x')], NAMES)
    assert C['test', 'gold'] == 1 and C['procedures', 'gold', 'affirmed'] == 1                                   # the test is not a gold procedure
    assert C['test', 'found as a procedure mention'] + C['test', 'found as a condition mention'] + C['test', 'found as a lab or vital row'] + C['test', 'found by none of them'] >= 1
    assert F.report_tests(C) is None
