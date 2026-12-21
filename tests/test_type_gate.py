"""The "other" check (tools/type_gate.py) on made-up pages written for these tests; no packet is read."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import type_gate as TG


def page(number, lines):
    """An OCR page: one box per word, one row of boxes per line."""
    words = [[10 + 60 * i, 40 * row, 50, 20, 95, w, 0, 0, row] for row, line in enumerate(lines) for i, w in enumerate(line.split())]
    return dict(page=number, words=words), dict(page=number, text='\n'.join(lines))


def label(kind, pages, counters=None):
    ocr, records = zip(*(page(n, lines) for n, lines in enumerate(pages, 1)))
    documents = [dict(pages=list(range(1, len(pages) + 1)), type=kind)]
    return TG.label_pages(documents, list(records), list(ocr), lambda r: (counters or {}).get(r['page']))


def test_two_signs_with_one_strong_keep_the_type():
    assert label('radiology_report', [['FINDINGS clear lungs', 'IMPRESSION normal']]) == {1: 'radiology_report'}
    assert label('radiology_report', [['IMPRESSION doing well today']]) == {1: 'other'}          # one sign only
    assert label('discharge_summary', [['attending physician', 'disposition home']]) == {1: 'other'}   # two weak signs


def test_the_check_never_changes_one_of_the_seven_into_another():
    assert label('discharge_summary', [['FINDINGS clear lungs', 'IMPRESSION normal']]) == {1: 'other'}


def test_result_rows():
    for row in ('Sodium 139 mmol/L 136 - 145', 'Glucose 102 mg/dL', 'Platelets 250 K/uL', 'Potassium 4.1 3.5-5.1', 'MCV 90 fL'):
        assert TG.is_result_row(row), row
    for row in ('Aspirin 81 mg daily', 'Blood pressure 120/80', 'Collected 2026-11-01 08:00', 'Phone (555) 555-0100',
                'Return in 2 weeks', 'Oxygen saturation 98 %'):
        assert not TG.is_result_row(row), row
    rows = ['Sodium 139 mmol/L', 'Chloride 101 mmol/L', 'Glucose 102 mg/dL']
    assert label('lab_report', [rows]) == {1: 'lab_report'}
    assert label('lab_report', [rows[:2]]) == {1: 'other'}


def test_a_numbered_continuation_page_keeps_the_type_of_the_page_before():
    pages = [['FINDINGS clear', 'IMPRESSION normal'], ['continued text'], ['more text']]
    assert label('radiology_report', pages, {1: (1, 3), 2: (2, 3), 3: (3, 3)}) == {n: 'radiology_report' for n in (1, 2, 3)}
    assert label('radiology_report', pages, {1: (1, 3), 2: (1, 2)}) == {1: 'radiology_report', 2: 'other', 3: 'other'}
    assert label('radiology_report', pages) == {1: 'radiology_report', 2: 'other', 3: 'other'}


def test_document_type_needs_half_of_the_pages():
    assert TG.document_type('lab_report', [1, 2], {1: 'lab_report', 2: 'other'}) == 'lab_report'
    assert TG.document_type('lab_report', [1, 2, 3], {1: 'lab_report', 2: 'other', 3: 'other'}) == 'other'
