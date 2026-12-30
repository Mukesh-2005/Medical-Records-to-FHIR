"""The old-LLM comparison tools on INVENTED replies and pages: no API, no packet. The old Stage 3 file is used where it is on this machine."""
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for folder in ('tools/compare_llm', 'tools/ood', 'tools', 'src'):
    sys.path.insert(0, os.path.join(ROOT, folder))
import match_facts as MF
import run_old_stage3 as C
import score_distinct as SD
import score_notes_llm as SN

OLD = os.path.join(os.path.expanduser('~'), 'Downloads', 'project-3-fhir-pipeline-main')
PAGE = 'Visit Date: 03/04/2024\nProblems\nAnemia (disorder)\nHemoglobin 11.2 g/dL\nBP: 128/82 mmHg'


class Api:
    def __init__(self, error=None, out=100):
        self.messages, self.sent, self.error, self.out = self, 0, error, out

    def create(self, model, max_tokens, messages):
        self.sent += 1
        if self.error:
            raise self.error
        return types.SimpleNamespace(content=[types.SimpleNamespace(text='{"conditions": ["x"]}')], stop_reason='end_turn',
                                     usage=types.SimpleNamespace(input_tokens=1000, output_tokens=self.out))


def ask(store, prompt='p', max_tokens=6000):
    return store.create(model='claude-sonnet-5', max_tokens=max_tokens, messages=[dict(role='user', content=prompt)])


def test_a_saved_reply_is_never_paid_again_and_the_cap_stops_the_run_before_it_is_passed(tmp_path):
    api = Api()
    assert ask(C.Store(str(tmp_path), api)).content[0].text == ask(C.Store(str(tmp_path), api)).content[0].text
    assert api.sent == 1 and round(C.Store(str(tmp_path)).spent(), 6) == 0.003
    with pytest.raises(C.Halt, match='cost cap'):
        ask(C.Store(str(tmp_path), api, cap=0.05), prompt='other')
    assert api.sent == 1


def test_a_lost_reply_is_not_sent_again_and_a_refused_request_costs_nothing(tmp_path):
    with pytest.raises(C.Halt, match='may have been billed'):
        ask(C.Store(str(tmp_path / 'lost'), Api(error=RuntimeError('timeout'))))
    again = Api()
    with pytest.raises(C.Halt, match='not sent again'):
        ask(C.Store(str(tmp_path / 'lost'), again))
    assert again.sent == 0
    refused = RuntimeError('no')
    refused.status_code = 401
    with pytest.raises(C.Halt, match='nothing was billed'):
        ask(C.Store(str(tmp_path / 'refused'), Api(error=refused)))
    assert C.Store(str(tmp_path / 'refused')).spent() == 0


def test_a_lab_string_gives_name_value_and_unit_and_a_pressure_pair_is_two_facts():
    assert C.lab_parts('Hemoglobin: 11.2 g/dL') == [('Hemoglobin', '11.2', 'g/dL')]
    assert C.lab_parts('Culture: no growth') == [('Culture', 'no growth', None)]
    assert [(n, v) for n, v, _ in C.lab_parts('BP: 128/82 mmHg')] == [('Systolic Blood Pressure', '128'), ('Diastolic Blood Pressure', '82')]


def test_the_scorer_and_the_distinct_figure_on_invented_facts():
    gold = [dict(id='1', kind='condition', name='Anemia (disorder)', pages=[1], context='affirmed'),
            dict(id='2', kind='condition', name='Anemia (disorder)', pages=[1], context='affirmed'),
            dict(id='3', kind='lab_result', name='Hemoglobin', value='11.2', unit='g/dL', pages=[1], context='affirmed')]
    ext = [dict(kind='condition', name='Anemia', page=1), dict(kind='lab_result', name='Hemoglobin', value='11.2', unit='g/dL', page=1)]
    counts = MF.match(gold, ext, {}, set(), set())
    assert (counts['found', 'condition'], counts['found', 'lab_result'], counts['value', 'lab_result']) == (1, 1, 1)       # once for two dates
    assert SD.distinct(gold, ext) == (2, 2, 2)


@pytest.mark.skipif(not os.path.isfile(os.path.join(OLD, 'stage3_entity_extraction.py')), reason='the old project is not on this machine')
def test_the_old_stage3_on_invented_replies_gives_located_dated_and_checked_facts(tmp_path, monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'not-set')
    old = C.load_old(OLD)
    replies = dict(conditions=['Anemia (disorder)', 'Gout'], labs=['Hemoglobin: 11.2 g/dL', 'BP: 128/82 mmHg'], medications=[], allergies=[], procedures=[])
    old.client = C.Store(str(tmp_path), C.Mock({'*': replies}))
    raw = C.page_text(7, PAGE)
    entities, chunks, failed = old.extract_entities(raw, 'discharge_summary')
    facts = C.facts_of(old, 7, raw, entities, None)
    by = {f['value']['name']: f for f in facts}
    assert (chunks, failed, len(facts)) == (1, 0, 5)
    assert by['Anemia (disorder)']['page'] == 7 and by['Anemia (disorder)']['printed'] and by['Anemia (disorder)']['date'] == '2024-03-04'
    assert by['Gout']['page'] == 0 and not by['Gout']['printed']
    assert by['Hemoglobin']['kind'] == 'lab' and by['Systolic Blood Pressure']['kind'] == 'vital'
    assert not os.path.exists(os.path.join(OLD, '__pycache__', 'stage3_entity_extraction.cpython-311.pyc'))


def test_a_quarantined_or_empty_page_is_not_sent():
    pages = [dict(page=n, doc_id='D1', text=t) for n, t in ((1, 'a'), (2, 'b'), (3, '  '))]
    assert [p for p, _, _ in C.pages_to_send(pages, {2}, [dict(doc_id='D1', type='lab_report')])] == [1]


def test_one_stop_covers_both_parts_and_each_note_and_page_has_its_tokens_and_cost(tmp_path, capsys):
    store = C.Store(str(tmp_path / 'r'), Api())
    for unit, prompt in (('note 3', 'a'), ('page 1', 'b')):
        store.unit = unit
        ask(store, prompt=prompt)
    assert 'running total $0.006' in capsys.readouterr().out.splitlines()[-1]
    store.write_usage(str(tmp_path / 'tokens.csv'))
    rows = (tmp_path / 'tokens.csv').read_text().splitlines()
    assert rows[1] == 'note 3,1,1000,100,0.003000' and rows[2].startswith('page 1,1,1000,100,')


def test_the_note_sample_is_fixed():
    assert C.sample_indices(96) == C.sample_indices(96) and len(set(C.sample_indices(96))) == 20


def test_a_listed_condition_takes_every_printed_place_and_one_printed_nowhere_is_dropped_and_counted():
    text = 'Anemia was noted.  The anemia\nimproved. No fever.'
    spans, unprinted = SN.listed_spans(text, ['anemia', 'anemia', 'gout'])
    assert (len(spans), unprinted) == (2, 1)
    gold = [dict(type='problem', start=0, end=6), dict(type='problem', start=23, end=29), dict(type='negation', start=40, end=42), dict(type='problem', start=43, end=48)]
    counts, added, negated = SN.count(text, gold, [], spans + [dict(start=43, end=48)])
    assert (counts['affirmed'], counts['found'], counts['added'], counts['added_right']) == (2, 2, 3, 3) and len(negated) == 1
