"""The six queries over a packet's record, on made-up facts."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import query
import s6_store
from records import Fact

PAGES = [dict(page=n, doc_id='D001', fate='in document', text='x' * 99) for n in (1, 2)]
DOCS = [dict(doc_id='D001', pages=[1, 2], type='lab_report', type_confidence=0.5, boundary_confidence=1.0, doubts=[])]


def fact(n, kind, value, status='review', context='affirmed', page=1, **more):
    return Fact(fact_id=f'F{n}', kind=kind, packet_id='abc', doc_id='D001', page=page, span_start=n, span_end=n + 1, source_text=f'words {n}',
                value=value, status=status, context=context, extraction_method='hand-made', extraction_confidence=more.pop('confidence', 0.9),
                review_reasons=[] if status == 'accepted' else ['reason one', 'reason two'], **more)


FACTS = [
    fact(1, 'lab', dict(name='zed late', value='9', unit='mg/dL', flag='H'), status='accepted', date='2021-05-05'),
    fact(2, 'lab', dict(name='zed early', value='1', unit='mg/dL', flag='L'), date='2020-01-01'),
    fact(3, 'lab', dict(name='zed undated', value='2', unit='mg/dL', flag='H')),
    fact(4, 'lab', dict(name='zed unflagged', value='3', unit='mg/dL'), status='accepted'),
    fact(5, 'medication', dict(name='Zedol', strength='5 mg', dose_form='tablet', route='oral', frequency='daily'), marks=['stopped']),
    fact(6, 'medication', dict(name='abcmed', strength=None, dose_form=None, route=None, frequency=None), status='accepted'),
    fact(7, 'medication', dict(name='never taken'), context='negated'),
    fact(8, 'condition', dict(name='zed pox'), icd10='Z99', icd10_name='Zed', icd10_method='derived, unverified', icd10_confidence=0.5),
    fact(9, 'condition', dict(name='zed itch'), code='Z90', code_system='ICD10CM', code_name='Itch', mapping_method='official_name', mapping_confidence=0.95),
    fact(10, 'condition', dict(name='zed ache'), context='family'),
    fact(11, 'allergy', dict(name='zed dust'), page=2, confidence=0.4),
]


def record(tmp_path, facts=FACTS):
    path = str(tmp_path / 'record.db')
    counts = s6_store.run(path, 'abc', PAGES, DOCS, facts, None)
    return path, counts


def rows(path, name, page=None):
    columns, found, left = query.fetch(path, name, page)
    return [dict(zip(columns, r)) for r in found], left


def test_all_six_run_and_every_row_says_accepted_or_waiting_with_its_document_and_page(tmp_path):
    path, counts = record(tmp_path)
    assert list(counts) == ['abnormal_labs', 'medication_list', 'conditions_icd10', 'allergies', 'review_queue', 'page_facts']
    for name in counts:
        found, _ = rows(path, name, page=1)
        assert found and all(r['review'] in ('accepted', 'waiting') and r['document'] == 'D001' and r['page'] in (1, 2) for r in found), name


def test_abnormal_labs_are_the_flagged_ones_oldest_first_and_undated_last(tmp_path):
    found, _ = rows(record(tmp_path)[0], 'abnormal_labs')
    assert [(r['test'], r['review']) for r in found] == [('zed early', 'waiting'), ('zed late', 'accepted'), ('zed undated', 'waiting')]


def test_medicines_say_stopped_or_listed_and_a_negated_one_is_not_listed(tmp_path):
    found, left = rows(record(tmp_path)[0], 'medication_list')
    assert [(r['medicine'], r['state']) for r in found] == [('abcmed', 'listed'), ('Zedol', 'stopped')] and left == 1


def test_conditions_show_icd10_and_how_it_was_obtained(tmp_path):
    found, left = rows(record(tmp_path)[0], 'conditions_icd10')
    assert [(r['condition'], r['icd10'], r['how_obtained']) for r in found] == [('zed itch', 'Z90', 'exact name, suggestion'), ('zed pox', 'Z99', 'derived, unverified')]
    assert left == 1


def test_the_queue_is_lowest_confidence_first_with_its_reasons_and_a_page_shows_everything(tmp_path):
    path = record(tmp_path)[0]
    queue, _ = rows(path, 'review_queue')
    assert queue[0]['printed'] == 'words 11' and queue[0]['why'] == 'reason one; reason two'
    assert [r['confidence'] for r in queue] == sorted(r['confidence'] for r in queue) and len(queue) == 8
    on_page, _ = rows(path, 'page_facts', page=1)
    assert len(on_page) == 10 and {r['context'] for r in on_page} == {'affirmed', 'negated', 'family'}


def test_an_empty_list_still_warns_and_the_record_cannot_be_changed(tmp_path):
    path = record(tmp_path, [])[0]
    text = query.report(path, 'allergies')
    assert '0 rows' in text and 'does NOT mean' in text and query.ALWAYS in text
    before = open(path, 'rb').read()
    query.report(path, 'review_queue')
    assert open(path, 'rb').read() == before
