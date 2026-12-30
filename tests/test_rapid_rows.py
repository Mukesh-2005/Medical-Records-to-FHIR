"""CHANGE9_RAPID (docs/phase4_rapid_rows_design.md): lab and vital rows added from the second OCR reader. INVENTED words and replies only; the engine is never started."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
sys.path.insert(1, os.path.join(os.path.dirname(HERE), 'tools'))
import policy
import s3_extract
import s7_review
from extractor import llm_facts, rapid_rows, rapid_worker, switches

DOCS = [dict(doc_id='D1', type='lab_report', pages=[1])]
PAGES = [dict(page=1, doc_id='D1', fate='in document', text='', mean_ocr_confidence=95.0)]


def tess(top, name, value, unit='mmol/L'):
    """One printed row as Tesseract gives it (pixels at 300 dpi)."""
    return [[left, top, 14 * len(text), 30, 90.0, text, 1, 1, top] for left, text in ((150, name), (750, value), (900, unit))]


def cells(top, name, value, unit='mmol/L', score=0.95, left=500):
    """The same row as RapidOCR gives it: a box per cell (pixels at 200 dpi)."""
    y = top * 2 // 3
    return [dict(box=[x, y, x + 9 * len(text), y + 20], text=text, score=score) for x, text in ((100, name), (left, value), (600, unit))]


TABLE = (('Sodium', '140'), ('Potassium', '4.1'), ('Chloride', '101'))


def table(*rows):
    return [c for n, row in enumerate(rows) for c in cells(300 + 60 * n, *row)]


def run(first, second):
    """-> (Tesseract's facts, what add() returns)."""
    ocr = [dict(page=1, source='ocr', text='', words=[w for r in first for w in r] or tess(1500, 'Page', 'end', 'here'), mean_conf=95.0)]
    extract = s3_extract.read_for_extract(None, ocr, {1: ('D1', 'in document')}, 'ocr')
    before = repr(extract)
    again = rapid_rows.second_pages(extract, {1: second})
    assert repr(extract) == before                                   # Tesseract's page record is not changed
    normal = s3_extract.run('pk', extract, DOCS)
    return normal, rapid_rows.add('pk', again, normal, ocr, PAGES, extract, DOCS)


def rows(out):
    return [(f.kind, f.value['name'], f.value['value']) for f in out['facts']]


def test_rows_only_the_second_reader_holds_are_added_and_never_accepted():
    normal, out = run([tess(300, 'Sodium', '140')], table(*TABLE))
    assert rows(out) == [('lab', 'Potassium', '4.1'), ('lab', 'Chloride', '101')] and not out['pairs']
    rapid_rows.close('pk', out, normal, PAGES)
    for f in out['facts']:
        assert f.status == 'review' and s7_review.RAPID_ONLY in f.review_reasons and f.text_source == 'ocr_rapid' and f.extraction_method.startswith('RapidOCR')
        assert out['pages'][0]['text'][f.span_start:f.span_end] == f.source_text and f.value['reader_score'] == 0.95
    assert out['facts'][0].fact_id == 'pk-Q0001' and out['facts'][0].value['box'][:2] == [750, 360]


def test_two_numbers_for_one_row_both_wait_and_are_a_conflict():
    normal, out = run([tess(300, 'Sodium', '740')], table(*TABLE))
    assert rows(out)[0] == ('lab', 'Sodium', '140') and [(a.value['value'], b.value['value']) for a, b in out['pairs']] == [('740', '140')]
    rapid_rows.close('pk', out, normal, PAGES)
    found = []
    policy.two_readings(out['pairs'], found)
    assert found[0]['type'] == 'two readings of one row' and 'RapidOCR' in found[0]['sides'][1]['value']
    assert normal[0].status == out['facts'][0].status == 'review' and normal[0].conflicts == out['facts'][0].conflicts == ['C001']
    out['pairs'] = [(normal[0], out['facts'][0])]
    rapid_rows.close('pk', out, [], PAGES)                           # Tesseract's fact has left the packet since
    assert out['pairs'] == []


def test_names_are_compared_without_spaces():
    first = [[left, 300, 14 * len(t), 30, 90.0, t, 1, 1, 300] for left, t in ((150, 'Anion'), (260, 'gap'), (760, '12'), (900, 'mmol/L'))]
    assert rapid_rows.name_key('Anion gap') == rapid_rows.name_key('Aniongap')
    normal, out = run([first], table(('Aniongap', '12'), *TABLE[1:]))
    assert [f.value['name'] for f in normal] == ['Anion gap'] and [r[1] for r in rows(out)] == ['Potassium', 'Chloride']


@pytest.mark.parametrize('second', [
    table(*TABLE[:2]),                                                                                                     # two rows are not a table
    [c for n, r in enumerate(TABLE) for c in cells(300 + 60 * n, *r, left=300 + 90 * n)],                                 # the numbers do not stand in one column
    [c for n, r in enumerate(TABLE) for c in cells(300 + 60 * n, *r, score=0.7)],                                         # badly read
    [dict(box=[100, 200 + 40 * n, 500, 220 + 40 * n], text=f'{a} {b} mmol/L', score=0.95) for n, (a, b) in enumerate(TABLE)],      # name and number in one box: running text
    [],
])
def test_nothing_is_added(second):
    assert rows(run([], second)[1]) == []


def test_vital_rows_are_added_too():
    out = run([], table(('Heartrate', '72', 'bpm'), ('Respiratoryrate', '16', '/min'), ('Sodium', '140')))[1]
    assert ('lab', 'Sodium', '140') in rows(out) and any(kind == 'vital' for kind, _, _ in rows(out))


def test_only_scanned_pages_of_a_document_are_asked_for():
    page = lambda n, source, fate, doc='D1': dict(page=n, text_source=source, fate=fate, doc_id=doc)
    assert rapid_rows.wanted([page(1, 'ocr', 'in document'), page(2, 'text_layer', 'in document'), page(3, 'ocr', 'set aside: blank', None)]) == [1]


def test_saved_readings_are_used_again_and_a_stopped_reader_is_reported(tmp_path, monkeypatch):
    path = tmp_path / rapid_rows.SAVED
    path.write_text(json.dumps(dict(settings=rapid_worker.SETTINGS, pages=[dict(page=1, lines=[])])))
    monkeypatch.setattr(rapid_rows.subprocess, 'run', lambda *a, **k: pytest.fail('nothing to read'))
    assert rapid_rows.read('x.pdf', str(tmp_path), [1]) == ({1: []}, None)
    stopped = type('Done', (), dict(returncode=9, stderr='stopped: only 200 MB of memory free\n'))
    monkeypatch.setattr(rapid_rows.subprocess, 'run', lambda *a, **k: stopped)
    assert rapid_rows.read('x.pdf', str(tmp_path), [1, 2]) == ({1: []}, 'stopped: only 200 MB of memory free')
    path.write_text(json.dumps(dict(settings=dict(dpi=1), pages=[dict(page=1, lines=[])])))              # read with other settings: not used
    assert rapid_rows.read('x.pdf', str(tmp_path), [1])[0] == {}


def test_the_llm_gets_the_added_rows_and_an_equal_fact_is_kept_once():
    _, out = run([tess(300, 'Sodium', '140')], table(('Sodium', '140'), ('Aniongap', '12'), ('Chloride', '101')))
    under = rapid_rows.for_llm(out)
    assert list(under) == [1] and under[1].split('\n')[2:] == [rapid_rows.HEADING, 'Aniongap 12 mmol/L', 'Chloride 101 mmol/L']
    page = dict(page=1, doc_id='D1', text='Anion gap was measured', text_source='ocr')
    said = {k: [] for k in llm_facts.LISTS}
    said['labs'] = ['Anion gap: 12 mmol/L', 'Urea: 5 mmol/L']
    kept, dropped, _ = llm_facts.facts_of('pk', page, said, None, s3_extract._UNITS[0])
    left, gone = llm_facts.give_rows(out['facts'], kept, dropped)
    assert left == [] and [d['fact'].value['name'] for d in gone] == ['Urea']
    assert [f.marks.count('llm_agreed') for f in out['facts']] == [1, 0]
    assert rapid_rows.for_llm(dict(facts=[], held=[], pairs=[], pages=[])) == {}


def test_the_switch_is_off_unless_asked_for(monkeypatch):
    monkeypatch.delenv('CHANGE9_RAPID', raising=False)
    assert not switches.on('rapid')
