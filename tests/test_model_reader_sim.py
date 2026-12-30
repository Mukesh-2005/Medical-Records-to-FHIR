"""Phase 4, item 3: the structure filter of the design (section 3), on INVENTED text only."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'ood'))
import model_reader_sim as S


def kept(text, breaks=()):
    return [text[a:b] for a, b in S.running_sentences(text, breaks)]


def test_prose_is_kept_and_wrapped_lines_are_joined():
    text = 'The patient came in because the knee\nhad been swollen for two days. She felt well otherwise and went home.\n'
    out = kept(text)
    assert out == ['The patient came in because the knee\nhad been swollen for two days.', 'She felt well otherwise and went home.']


def test_heading_list_table_and_legend_are_left_out():
    text = ('PROBLEM LIST\n'
            '- hypertension since the year 2010 and still on treatment now\n'
            '1. asthma that began in childhood and has been mild all along\n'
            'Name: ________________\n'
            'Date of birth:\n'
            'Allergies:\n'
            'Medication      Dose     Frequency     Start date\n'
            'He has had chest pain for three days and it is worse with exertion.\n')
    assert kept(text) == ['He has had chest pain for three days and it is worse with exertion.']


def test_table_cells_by_the_page_breaks():
    line = 'penicillin allergy rash severe documented in the year two thousand'
    assert kept(line + '.\n') != []
    assert kept(line + '.\n', breaks=[20]) == []


def test_short_capitals_and_no_stop_are_left_out():
    assert kept('He is well.\n') == []
    assert kept('THE PATIENT WAS SEEN IN THE CLINIC FOR A FOLLOW UP VISIT TODAY.\n') == []
    assert kept('the patient was seen in the clinic for a routine follow up visit\nPLAN\n') == []
    assert kept('the patient was seen in the clinic for a routine follow up visit today at noon\n') != []


def test_an_abbreviation_does_not_end_a_sentence():
    out = kept('Seen by Dr. Jones in the clinic for a long standing cough and was sent home.\n')
    assert len(out) == 1


def _fact(n, page, name, date, marks=(), context='affirmed'):
    import records
    return records.Fact(fact_id=f'P-{n:05d}', kind='condition', packet_id='P', doc_id='D001', page=page, span_start=0, span_end=len(name), source_text=name, value=dict(name=name),
                        date=date, context=context, marks=list(marks), extraction_method='mention: cue', extraction_confidence=0.88)


def _merge_counts(facts, patched):
    import policy
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
    old = policy._usable
    if patched:        # the design's rule (section 6): a fact with the mark `model_found` takes no part in merging or conflicts
        policy._usable = lambda f, documents: old(f, documents) and 'model_found' not in f.marks
    try:
        documents = [dict(doc_id='D001', pages=[1, 2, 3])]
        who = dict(reference='P', verdict={1: 'ok', 2: 'ok', 3: 'ok'}, documents={'D001': 'ok'}, facts={})
        out = policy.run(facts, documents, who, {1: ['asthma'], 2: ['asthma'], 3: ['asthma']})
        return out['merged_mentions'], out['merged_records'], len(out['conflicts']), [f.merge_id for f in facts]
    finally:
        policy._usable = old


def test_a_model_fact_takes_no_part_in_a_merge():
    """Invented: two dated mentions of one event, and a model fact that repeats it. Today's rule would merge all three; the design's rule leaves the model fact out and the two merge as before."""
    def make():
        return [_fact(1, 1, 'asthma', '2020-01-05'), _fact(2, 2, 'asthma', '2020-01-05'), _fact(3, 3, 'asthma', '2020-01-05', marks=['model_found'])]
    without = _merge_counts(make(), patched=False)
    with_rule = _merge_counts(make(), patched=True)
    only_two = _merge_counts(make()[:2], patched=False)
    assert without[1] == 1 and without[0] == 3                                   # today: the model fact would join the record
    assert with_rule[:3] == only_two[:3]                                            # the design: the existing facts merge exactly as they do without it
    assert with_rule[3][2] is None and with_rule[3][:2] == only_two[3]
