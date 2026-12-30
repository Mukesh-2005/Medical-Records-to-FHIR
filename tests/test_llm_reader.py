"""The LLM reader on INVENTED pages and replies. No API is called and no saved packet is needed (docs/llm_reader_design.md, marks B4 to B8)."""
import csv
import json
import os
import sys
import types
from argparse import Namespace
from decimal import Decimal

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tests')]
import policy
import run
import s3_extract
import s5_fhir
import s7_review
from extractor import llm_facts as F, llm_reader as L, units
from records import Fact

SECRET = 'sk-invented-key-123'
GOOD = dict(conditions=['Fever (resolved)'], medications=['Naproxen 500 mg PO BID'], allergies=['Codeine (rash)'], labs=['Hemoglobin: 11.2 g/dL', 'BP: 128/82 mmHg'], procedures=[])
PAGE = 'Visit 2026-01-05\nFever since Monday\nNaproxen 500 mg PO BID\nCodeine rash\nHemoglobin 11.2 g/dL\nBP 128/82 mmHg\nMother: gout'


class Api:
    """`replies`: what each request gets: text, (text, stop reason) or an exception."""

    def __init__(self, *replies):
        self.replies, self.sent, self.messages = list(replies), 0, self

    def create(self, model, max_tokens, messages):
        self.sent += 1
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        text, stop = r if isinstance(r, tuple) else (r, 'end_turn')
        blocks = [types.SimpleNamespace(type='thinking')] + ([types.SimpleNamespace(text=text)] if text is not None else [])
        return types.SimpleNamespace(content=blocks, stop_reason=stop, usage=types.SimpleNamespace(input_tokens=1000, output_tokens=100))


def error(status=None):
    e = RuntimeError(f'secret words {SECRET}')
    e.status_code = status
    return e


def lab(name, value, number, page=1, status='accepted', start=0, **more):
    return Fact(fact_id=f'p-{number:05d}', kind=more.pop('kind', 'lab'), packet_id='p', doc_id='D1', page=page, span_start=start, span_end=start + 5, source_text='x', status=status,
                value=dict(name=name, value=value, unit='g/dL', unit_ucum='g/dL', comparator=''), extraction_method='row pattern (table unit)', extraction_confidence=0.9, **more)


def record(text=PAGE, number=1, doc='D1'):
    return dict(page=number, doc_id=doc, fate='in document', text_source='text_layer', text=text, mean_ocr_confidence=None, blocks=[])


# ---- asking (section 7 and 8) ----

def test_a_reply_is_saved_and_never_paid_twice(tmp_path):
    api = Api(json.dumps(GOOD))
    said, why = L.Reader(str(tmp_path), api).read(1, 'unknown', PAGE)
    assert why is None and said['conditions'] == ['Fever (resolved)'] and api.sent == 1
    again = L.Reader(str(tmp_path), Api(error()))
    assert again.read(1, 'unknown', PAGE) == (said, None) and again.paid == 0 and again.reused == 1
    free = L.Reader(str(tmp_path))
    assert free.read(1, 'unknown', PAGE)[1] is None and free.read(2, 'unknown', PAGE)[1] == L.NOT_SAVED
    assert L.Reader(str(tmp_path / 'none')).spent() == 0 and not (tmp_path / 'none').exists()


@pytest.mark.parametrize('bad', ['I cannot help with that', '', None, '[]', '{"error": "x"}', '{"labs": "none"}', '{"labs": [["a"]]}', ('{"labs": ["Hemoglobin: 1', 'max_tokens'), ('', 'refusal')])
def test_an_unreadable_reply_is_asked_for_once_more_and_then_is_a_failed_page(tmp_path, bad):
    api = Api(bad)
    said, why = L.Reader(str(tmp_path / 'a'), api).read(1, 'unknown', PAGE)
    assert why.startswith(L.UNREADABLE) and api.sent == 2 and not any(said.values())
    api = Api(bad, json.dumps(GOOD))
    assert L.Reader(str(tmp_path / 'b'), api).read(1, 'unknown', PAGE)[1] is None and api.sent == 2


def test_a_readable_reply_without_facts_is_not_a_failed_page():
    assert L.parse('```json\n{"conditions": [], "labs": null}\n```') == {k: [] for k in GOOD}
    assert L.parse('Here it is: {"labs": [{"test": "Na", "value": 140}]} done')['labs'] == ['Na 140']


def test_the_cap_a_refusal_and_a_dead_service_stop_the_paying(tmp_path):
    api = Api(json.dumps(GOOD))
    r = L.Reader(str(tmp_path / 'cap'), api, cap=0.07)
    assert [r.read(n, 'unknown', PAGE)[1] for n in (1, 2, 3, 4)].count(L.AT_CAP) >= 1 and r.spent() <= 0.07
    for status, sent in ((401, 1), (529, 1), (None, 1), (400, 2)):               # 400 is about one page: the next page is still asked
        api = Api(error(status))
        r = L.Reader(str(tmp_path / f's{status}'), api)
        why = [r.read(n, 'unknown', PAGE)[1] for n in (1, 2)]
        assert all(why) and api.sent == sent and SECRET not in str(why)
    r = L.Reader(str(tmp_path / 'sNone'), Api(json.dumps(GOOD)))                  # it may have been billed: never sent again silently
    assert r.read(1, 'unknown', PAGE)[1] == L.LOST and r.spent() > 0


def test_a_long_page_is_cut_and_one_unread_piece_makes_it_a_failed_page(tmp_path):
    text = 'A short sentence here. ' * 600
    pieces = L.prompts(1, 'unknown', text)
    assert len(pieces) > 1 and 'excerpt 1 of' in pieces[0] and all(len(p) < L.SET['chunk_chars'] + 3000 for p in pieces)
    said, why = L.Reader(str(tmp_path), Api(json.dumps(GOOD), 'no', 'no', json.dumps(GOOD))).read(1, 'unknown', text)
    assert why and said['conditions'] == ['Fever (resolved)']


def test_the_key_is_cleaned_and_a_set_key_alone_turns_nothing_on(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv('ANTHROPIC_API_KEY', f'  "{SECRET}" ')
    a = Namespace(llm=False, llm_saved=None, llm_cap=1.0, need_llm=False)
    assert run.llm_reader_for(a, str(tmp_path), []) == (None, None)
    assert L.take_key() == SECRET and 'ANTHROPIC_API_KEY' not in os.environ
    monkeypatch.setattr(L, 'take_key', lambda: None)
    assert run.llm_reader_for(Namespace(llm=True, llm_saved=None, llm_cap=1.0, need_llm=False), str(tmp_path), []) == (None, 'read by the rules: no key')
    with pytest.raises(run.Refused, match='Nothing was run'):
        run.llm_reader_for(Namespace(llm=True, llm_saved=None, llm_cap=1.0, need_llm=True), str(tmp_path), [])
    assert SECRET not in capsys.readouterr().out
    assert L.clean_key('a b') is None and L.take_key.__call__ and L.clean_key('') is None


# ---- placing (section 3) ----

@pytest.mark.parametrize('name,value,case,quote', [
    ('Fever', None, 1, 'Fever'), ('Hemoglobin', '11.2', 1, 'Hemoglobin 11.2'), ('Hemoglobin', '1.2', 3, None), ('Hemoglobin', '11', 3, None), ('Asthma', None, 3, None),
    ('Systolic Blood Pressure', '128', 2, 'BP'), ('Fever rash', None, 2, 'Fever'), ('Hemoglobin', 'completed', 4, None), ('', None, 3, None)])
def test_every_fact_gets_its_place_on_the_page_or_is_dropped(name, value, case, quote):
    got, start, end = F.place(name, value, None, PAGE)
    assert got == case and (PAGE[start:end] if start is not None else None) == quote


def test_the_quote_is_right_beside_capitals_and_strange_letters():
    text = 'İ ß ﬁ\nHÄMOGLOBIN x\nGlucose (fasting): 5.4 mmol/L 99'
    case, a, b = F.place('Glucose fasting', '5.4', None, text)
    assert case == 1 and text[a:b] == 'Glucose (fasting): 5.4'


def test_the_facts_of_a_page_carry_context_date_unit_and_model():
    said = dict(GOOD, conditions=['Fever (resolved)', 'Fever', 'No codeine', 'Mother: gout', 'Asthma'])
    out, dropped, cases = F.facts_of('p', record(), said, None, units.Units())
    by = {(f.kind, f.value['name']): f for f in out}
    assert by['condition', 'codeine'].context == 'negated' and by['condition', 'gout'].context == 'family'
    assert [f.value['name'] for f in out if f.kind == 'condition'].count('Fever') == 1             # one place, one fact
    hb = by['lab', 'Hemoglobin']
    assert (hb.value['value'], hb.value['unit_ucum'], hb.date) == ('11.2', 'g/dL', '2026-01-05')
    assert by['condition', 'gout'].date is None and by['vital', 'Systolic Blood Pressure'].span_start == by['vital', 'Diastolic Blood Pressure'].span_start
    med = next(f for f in out if f.kind == 'medication').value
    assert (med['name'], med['strength_value'], med['route']) == ('Naproxen', '500', 'PO')
    assert all(PAGE[f.span_start:f.span_end] == f.source_text and f.extraction_method == F.METHOD for f in out)
    assert len(dropped) == cases[3] == 1 and dropped[0]['fact'].source_text == 'Asthma'


# ---- joining and review (sections 5, 6 and 15) ----

def llm_fact(name, value, page=1, start=0, kind='lab'):
    f = lab(name, value, 0, page=page, start=start, kind=kind)
    f.fact_id, f.extraction_method = f'p-L{name}{value}{page}', F.METHOD
    return f


def test_joining_keeps_what_version_a_keeps():
    both, accepted, weak, on_failed = lab('Sodium', '140', 1), lab('Potassium', '4.1', 2, start=10), lab('Junk', '1', 3, start=20), lab('Chloride', '99', 4, page=2)
    shot = lab('Flu vaccine', None, 5, start=30, kind='immunisation')
    same, other, new = llm_fact('sodium', '140'), llm_fact('Potassium', '4.7', start=10), llm_fact('Calcium', '9', start=50)
    twin = llm_fact('Influenza shot', None, start=31, kind='medication')
    facts, out, pairs = F.join([both, accepted, weak, on_failed, shot], [same, other, new, twin], {'p-00002'}, {2: 'x'})
    assert [f.fact_id for f in facts] == ['p-00001', 'p-00002', 'p-00004', 'p-00005', other.fact_id, new.fact_id] and out == [weak]
    assert pairs == [(accepted, other)] and 'llm_other_number' in accepted.marks and 'llm_other_number' not in both.marks + shot.marks + on_failed.marks and 'llm_agreed' in both.marks and 'llm_agreed' in shot.marks and 'llm_failed_page' in on_failed.marks
    conflicts = []
    policy.two_readings(pairs, conflicts)
    assert len(conflicts) == 1 and 'read by the LLM' in conflicts[0]['sides'][1]['value']
    policy.two_readings(pairs, conflicts)
    assert len(conflicts) == 1                                                   # never twice


def test_a_fact_of_the_llm_is_never_accepted_and_one_of_the_rules_stays_unless_the_number_differs():
    text = 'Hemoglobin 11.2 g/dL'
    page = record(text)
    def one(**more):
        f = Fact(fact_id='p-1', kind='lab', packet_id='p', doc_id='D1', page=1, span_start=0, span_end=len(text), source_text=text, text_source='text_layer',
                 value=dict(name='Hemoglobin', value='11.2', unit='g/dL', unit_ucum='g/dL', comparator=''), extraction_method='row pattern (table unit)', extraction_confidence=0.9)
        for k, v in more.items():
            setattr(f, k, v)
        return s7_review.triage('p', [f], [page], [page])[0]
    plain = one()
    assert plain.status == 'accepted' and plain.threshold_version == s7_review.THRESHOLD_VERSION
    for marks in (['llm_agreed'], ['llm_failed_page']):
        assert one(marks=marks).status == 'accepted'
    ruled, read = one(marks=['llm_other_number']), one(extraction_method=F.METHOD, extraction_confidence=0.99)
    assert ruled.status == read.status == 'review' and read.review_reasons == [s7_review.LLM_READ] and ruled.threshold_version != plain.threshold_version


def test_what_the_llm_read_never_enters_an_accepted_record():
    value = dict(name='Sodium', value='140', unit='mmol/L', unit_ucum='mmol/L', comparator='')
    def one(n, page, status, method):
        f = lab('Sodium', '140', n, page=page, status=status)
        f.value, f.date, f.extraction_method = dict(value), '2026-01-05', method
        return f
    docs = [dict(doc_id='D1', pages=[1, 2, 3], type='lab_report')]
    ours, again, read, twice = one(1, 1, 'accepted', 'row'), one(2, 2, 'accepted', 'row'), one(3, 3, 'review', F.METHOD), one(4, 4, 'review', F.METHOD)
    docs[0]['pages'].append(4)
    policy.run([ours, again, read, twice], docs, None)
    assert ours.merge_id == again.merge_id is not None and read.merge_id == twice.merge_id not in (None, ours.merge_id)
    assert (ours.status, read.status) == ('accepted', 'review')


def test_a_failed_page_stands_first_in_the_review_queue(tmp_path):
    path = tmp_path / 'q.csv'
    assert s7_review.write_queue(str(path), [lab('Sodium', '140', 1, status='review')], {7: L.UNREADABLE}) == 1
    rows = list(csv.DictReader(open(path, encoding='utf-8')))
    assert rows[0]['fact_id'] == 'FAILED PAGE' and rows[0]['page'] == '7' and 'by hand' in rows[0]['review_reasons'] and len(rows) == 2


def step(monkeypatch, tmp_path, api, verdict=None, pages=None, facts=()):
    """llm_facts.run on invented pages, without the vocabulary, the context worker or the identity reader."""
    pages = pages or [record(), record('Blank words', 2), record('Another person: Fever', 3, 'D2')]
    monkeypatch.setattr(s3_extract, 'load_names', lambda: None)
    monkeypatch.setattr(s3_extract, 'mark_context', lambda f, p: (f, {}))
    monkeypatch.setattr(F.s4_code, 'run', lambda f: f)
    monkeypatch.setattr(F.identity, 'apply', lambda packet, f, *rest: (f, [], None))
    who = dict(verdict=verdict or {1: 'ok', 2: 'none', 3: 'quarantined'}, documents={'D1': 'verified', 'D2': 'quarantined'}, reference='x')
    monkeypatch.setattr(F, 'accepted_today', lambda *a: {f.fact_id for f in facts if f.status == 'accepted'})
    docs = [dict(doc_id='D1', pages=[1, 2], type='progress_note'), dict(doc_id='D2', pages=[3], type='progress_note')]
    return F.run('p', L.Reader(str(tmp_path), api), list(facts), pages, pages, docs, who)


def test_a_page_of_another_patient_is_never_sent_and_an_empty_page_is_not_a_failed_one(monkeypatch, tmp_path):
    api = Api(json.dumps(GOOD), '{"labs": []}')
    got = step(monkeypatch, tmp_path, api)
    assert api.sent == 2 and got['failed'] == {} and got['counts']['pages_without_facts'] == 1 and {f.page for f in got['facts']} == {1}


def test_when_the_llm_fails_the_rules_facts_stay_and_the_page_is_shown_as_failed(monkeypatch, tmp_path):
    weak = lab('Sodium', '140', 1, status='review')
    got = step(monkeypatch, tmp_path, Api(error(503)), facts=[weak])
    assert set(got['failed']) == {1, 2} and got['facts'] == [weak] and weak.marks == ['llm_failed_page'] and got['rules_only'] == []
    assert SECRET not in json.dumps(got['failed'])
    none = F.run('p', L.Reader(str(tmp_path / 'n'), Api(error())), [weak], [], [record()], [], None)       # whose page it is could not be checked: nothing is sent
    assert list(none['failed']) == [1] and none['counts']['pages_sent'] == 0


# ---- FHIR (section 6) ----

def test_results_in_words_or_missing_and_the_model_in_the_provenance():
    docs = [dict(doc_id='D1', pages=[1], type='lab_report')]
    facts = [llm_fact('Hemoglobin', '11.2'), llm_fact('Urine glucose', 'negative'), llm_fact('Eye exam', None), llm_fact('Heart rate', 'regular', kind='vital')]
    for f in facts:
        f.status, f.date = 'review', '2026-01-05'
    bundle, waiting = s5_fhir.run('p', docs, facts, 'test', '2026-01-01T00:00:00+00:00')
    seen = {e['resource']['code']['text']: e['resource'] for e in waiting['entry'] if e['resource']['resourceType'] == 'Observation'}
    assert seen['Hemoglobin']['valueQuantity']['value'] == Decimal('11.2') and seen['Urine glucose']['valueString'] == 'negative g/dL'
    assert 'dataAbsentReason' in seen['Eye exam'] and 'category' not in seen['Heart rate']
    assert not any(e['resource']['resourceType'] == 'Observation' for e in bundle['entry'])
    agents = [e['resource']['agent'] for e in waiting['entry'] if e['resource']['resourceType'] == 'Provenance' and len(e['resource']['agent']) == 2]
    assert len(agents) == 4 and agents[0][1]['who']['display'] == f'language model {L.MODEL}, prompt {L.PROMPT_ID}'


def test_the_prompt_file_is_the_one_the_saved_replies_were_made_with():
    assert L.PROMPT_ID == '5869db473960' and L.MODEL == 'claude-sonnet-5'
