"""Free-sentence comparison tool: candidate A's cue patterns, matching, union and the report, on invented notes and invented model output."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import ner_compare as NC
from extractor import mentions

NAMES = mentions.Names(lists={'condition': ['asthma', 'chest pain', 'rash'], 'procedure': ['knee replacement'], 'ingredient': ['aspirin']})


def test_candidate_a_accepts_a_list_name_without_a_cue_and_the_cue_patterns_come_back():
    before = mentions.CUE['condition']
    text = 'The weather was warm and the chest pain was noted by staff. He denies rash.'
    plain = [p for p in mentions.find(text, NAMES, [])[0]]
    a = NC.predict_a(text, NAMES)
    assert mentions.CUE['condition'] is before                                      # restored
    assert len(a) > len([p for p in plain if p['kind'] == 'condition'])             # more names are taken than with the cue words
    ctx = {text[p['start']:p['end']]: p['context'] for p in a}
    assert ctx.get('chest pain') == 'affirmed' and ctx.get('rash') == 'negated'     # the reader's own negation check stays


def test_union_counts_overlapping_mentions_once_and_keeps_the_longer_span():
    a = [dict(start=0, end=5, context='affirmed'), dict(start=20, end=30, context='negated')]
    b = [dict(start=0, end=12, context=None), dict(start=40, end=45, context=None)]
    u = NC.union(a, b)
    assert [(m['start'], m['end']) for m in u] == [(0, 12), (20, 30), (40, 45)]


def test_scoring_separates_exact_and_overlap_and_groups_wrong_facts_by_cause():
    text = 'No fever today. Chest pain noted. MRI done.'
    ents = [dict(start=3, end=8, text='fever', type='problem'), dict(start=16, end=26, text='Chest pain', type='problem'), dict(start=0, end=2, text='No', type='negation'),
            dict(start=34, end=37, text='MRI', type='test')]
    rec = dict(text=text, entity=ents, filename='x')
    preds = [{'problem': [dict(start=3, end=8, context=None), dict(start=16, end=22, context=None), dict(start=34, end=37, context=None)], 'treatment': []}]
    C, wrong, _ = NC.score([rec], preds)
    assert C['problem', 'exact found', 'negated'] == 1 and C['problem', 'exact found', 'affirmed'] == 0 and C['problem', 'overlap found', 'affirmed'] == 1
    assert C['problem', 'predicted'] == 3 and C['problem', 'overlap matched predictions'] == 2
    assert dict(wrong) == {('problem', 'overlaps a gold of type test'): 1}


def test_the_report_prints_counts_only(capsys):
    text = 'Seen for hydronephrosis today.'
    rec = dict(text=text, filename='x', entity=[dict(start=9, end=23, text='hydronephrosis', type='problem')])
    res = dict(candidate='B', package='invented', load_seconds=1.0, peak_mb=500.0, lowest_free_mb=900.0, notes=[dict(filename='x', ents=[dict(start=9, end=23, label='PROBLEM')], seconds=0.1)],
               traps=[dict(family='sentence, no cue', existing=False, ents=[dict(start=0, end=4, label='PROBLEM')])])
    NC.report([rec], dict(B=res))
    out = capsys.readouterr().out
    assert 'hydronephrosis' not in out and 'ELIGIBLE: yes' in out and 'winner: B' in out
