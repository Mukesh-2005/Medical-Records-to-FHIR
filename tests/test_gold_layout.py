"""The answer-key builder's date and value rules (tools/ood/gold_layout.py), on small hand-made pages (no packet is read)."""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import gold_build as GB
import gold_layout as L


def rec(kind, name, date, value=None, unit=None):
    return dict(kind=kind, name=name, value=value, unit=unit, date=date, code=None)


def build(candidates, pages, notes=None):
    return GB.locate(candidates, pages, notes=notes)[0]


def dates(rows):
    return sorted((r['name'], r['value'], r['date'], tuple(r['pages'])) for r in rows)


def boxes(number, *lines):
    """(x, y, text) lines, 10 points high."""
    return L.Page(number, [(x, y, x + 5 * len(t), y + 10, t) for x, y, t in lines])


def test_a_newest_first_list_gives_every_entry_its_own_record_in_any_order():
    c = [rec('immunization', 'Flu vaccine', d) for d in ('2021-01-06', '2022-01-07', '2023-01-08')]
    page = '2023-01-08 flu vaccine\n2022-01-07 flu vaccine\n2021-01-06 flu vaccine'
    rows = build(c, [(1, page)])
    assert [r['date'] for r in rows] == ['2021-01-06', '2022-01-07', '2023-01-08']
    assert build(list(reversed(c)), [(1, page)]) == rows


def test_the_date_of_the_next_entry_does_not_move_a_name_to_another_record():
    c = [rec('medication', 'Lisinopril', '2025-01-17'), rec('medication', 'Lisinopril', '2026-01-23')]
    page = '2026-01-23 active\nlisinopril\n\n2025-01-17 completed\nhydrochlorothiazide'
    assert dates(build(c, [(1, page)])) == [('Lisinopril', None, '2026-01-23', (1,))]


def test_a_printed_date_no_record_holds_gives_no_row_and_is_listed():
    notes = []
    assert build([rec('procedure', 'Colonoscopy', '2020-02-02')], [(1, '2021-03-03 colonoscopy completed')], notes) == []
    assert [(n['why'], n['date']) for n in notes] == [('printed date not in source', '2021-03-03')]


def test_a_heading_date_covers_rows_far_below_it():
    c = [rec('lab_result', 'Sodium', '2021-11-20', 140.0), rec('lab_result', 'Potassium', '2021-11-20', 4.1)]
    page = boxes(1, (30, 20, 'results 2021-11-20'), (30, 60, 'analyte value'), (30, 300, 'sodium'), (270, 300, '140'),
                 (30, 500, 'potassium'), (270, 500, '4.1'))
    assert dates(build(c, [(1, page)])) == [('Potassium', '4.1', '2021-11-20', (1,)), ('Sodium', '140', '2021-11-20', (1,))]


def test_a_heading_date_the_source_does_not_hold_leaves_the_entry_undated():
    c = [rec('lab_result', 'Sodium', '2021-11-20', 140.0)]
    page = boxes(1, (30, 20, 'exported 2026-08-23'), (30, 100, 'sodium'), (270, 100, '140'))
    assert dates(build(c, [(1, page)])) == [('Sodium', '140', None, (1,))]


def test_a_wrapped_name_reads_the_value_beside_its_first_line_and_the_date_tells_the_record():
    c = [rec('lab_result', 'Triglyceride in serum or plasma', '2021-12-31', 190.89),
         rec('lab_result', 'Triglyceride in serum or plasma', '2025-01-17', 190.9)]
    page = boxes(1, (30, 20, 'recorded 2025-01-17'), (30, 60, 'triglyceride in serum'), (30, 71, 'or plasma'), (270, 60, '190.9'))
    assert dates(build(c, [(1, page)])) == [('Triglyceride in serum or plasma', '190.9', '2025-01-17', (1,))]


def test_a_date_in_a_side_panel_does_not_replace_the_entrys_own_date():
    c = [rec('condition', 'Stress', '2025-01-17')]
    page = boxes(1, (30, 20, '2025-01-17 resolved'), (30, 31, 'stress'), (440, 31, '1975-08-22'))
    assert dates(build(c, [(1, page)])) == [('Stress', None, '2025-01-17', (1,))]


def test_a_value_the_page_does_not_print_for_the_name_is_not_taken_from_a_neighbour():
    c = [rec('lab_result', 'Glucose', '2021-11-20', 125.0)]
    page = boxes(1, (30, 20, 'results 2021-11-20'), (30, 50, 'systolic'), (270, 50, '125'), (30, 80, 'glucose'), (270, 80, '107.69'))
    assert build(c, [(1, page)]) == []


def test_an_iso_date_broken_at_a_line_end_is_read():
    c = [rec('condition', 'Viral sinusitis', '2026-01-30')]
    assert dates(build(c, [(1, 'viral sinusitis (disorder) (2026-\n01-30).')])) == [('Viral sinusitis', None, '2026-01-30', (1,))]


def test_the_answer_key_builder_takes_nothing_from_the_pipeline():
    pipeline = {os.path.splitext(n)[0] for n in os.listdir(os.path.join(ROOT, 'src'))}
    for name in ('gold_build.py', 'gold_layout.py', 'fact_rules.py'):
        tree = ast.parse(open(os.path.join(ROOT, 'tools', 'ood', name), encoding='utf-8').read())
        imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert not imported & pipeline, (name, imported & pipeline)
