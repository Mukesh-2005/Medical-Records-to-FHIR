"""Step 2.5b: tilt correction, units, and lab/vital rows, on invented lines and word boxes."""
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
import paths
import pytest

from extractor import lines, rows
from extractor.units import DEFAULT_TABLE, Units

needs_table = pytest.mark.skipif(not os.path.exists(DEFAULT_TABLE), reason='the UCUM table is built outside the repo (tools/build_ucum_table.py)')


def words_for_rows(table, angle_deg, x_step=120, row_step=60, height=24):
    """OCR-style word boxes of a table, rotated by angle_deg about the page origin. Tesseract line ids follow the nearest printed line."""
    a = math.radians(angle_deg)
    out = []
    for r, row in enumerate(table):
        for c, word in enumerate(row):
            x, y = 100 + c * x_step, 200 + r * row_step
            xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
            out.append([xr, yr, 100, height, 95.0, word, 1, 1, r + 1])
    return out


TABLE = [['Test', 'Result', 'Unit', 'Range', 'Flag', 'Note', 'X']] + [[f'Analyte{n}', str(10 + n), 'mmol/L', '1-20', 'H', 'ok', 'x'] for n in range(1, 9)]


def test_tilt_is_estimated_and_rows_stay_whole():
    for angle in (0.0, 0.5, -0.9, 1.3):
        words = words_for_rows(TABLE, angle, x_step=300, row_step=60)
        assert abs(lines.skew_degrees(words) - (-angle)) < 0.15 or abs(lines.skew_degrees(words) - angle) < 0.15
        text, _ = lines.page_text(words)
        assert len(text.split('\n')) == len(TABLE)
        assert text.split('\n')[3].split()[:3] == ['Analyte3', '13', 'mmol/L']


def test_a_page_with_too_few_lines_is_taken_as_level():
    assert lines.skew_degrees(words_for_rows(TABLE[:2], 1.0, x_step=300)) == 0.0


@needs_table
def test_units():
    u = Units()
    assert u.normalize('mg/dL') == ('mg/dL', 'table') and u.normalize('mmHg')[0] == 'mm[Hg]' and u.normalize('K/uL')[0] == '10*3/uL'
    assert u.normalize('kU/L')[0] == 'kU/L' and u.normalize('kKU/L') == ('kU/L', 'repaired')
    assert u.normalize('mg/db') == ('mg/dL', 'repaired') and u.normalize('[pH]')[0] != 'pH'
    assert u.normalize('the') == (None, None) and u.normalize('PF') == (None, None) and u.normalize('abc/def') == (None, None)


@needs_table
def test_rows():
    u = Units()
    got = lambda line: [(f['kind'], f['name'], f['value'], f['unit']) for f in rows.rows_on_line(line, u)]
    assert got('Sodium 140 mmol/L 135-145 mmol/L H') == [('lab', 'Sodium', '140', 'mmol/L')]
    assert got('Blood pressure 120/80 mmHg') == [('vital', 'Systolic blood pressure', '120', 'mmHg'), ('vital', 'Diastolic blood pressure', '80', 'mmHg')]
    assert got('Weight 70.5 kg') == [('vital', 'Weight', '70.5', 'kg')]
    assert got('Lisinopril 10 mg daily') == [] and got('Seen 10 min ago') == [] and got('Phone 555 1234 Page 2 of 5') == [] and got('Routine 1 1') == []
    assert got('Calcium 9.1 mg/dL (8.5 - 10.5 mg/dL)') == [('lab', 'Calcium', '9.1', 'mg/dL')]
    assert got('Hemoglobin 13.2g/dL') == [('lab', 'Hemoglobin', '13.2', 'g/dL')]


@needs_table
def test_dates_come_from_the_line_or_the_lines_above():
    u = Units()
    page = 'Collected 2024-03-05\nSodium 140 mmol/L\nPotassium 4.1 mmol/L Jul 28, 2023'
    found, last = rows.extract_page(page, u)
    assert [(f['name'], f['date']) for f in found] == [('Sodium', '2024-03-05'), ('Potassium', '2023-07-28')]
    assert page[found[0]['start']:found[0]['end']] == 'Sodium 140 mmol/L' and last == '2023-07-28'
    more, _ = rows.extract_page('Sodium 141 mmol/L', u, last)
    assert more[0]['date'] == '2023-07-28'                                   # a continued report: the date of the earlier page
    born, _ = rows.extract_page('Date of Birth 1967-01-01\nSodium 141 mmol/L', u)
    assert born[0]['date'] is None                                           # a birth date is not a result date


@needs_table
def test_a_date_from_an_earlier_page_and_a_repaired_unit_are_marked_and_go_to_review(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    import s3_extract as S3
    import s7_review
    pages = [dict(page=1, doc_id='D1', fate='in document', text_source='ocr', skew=0.0, text='Collected 2024-03-05\nSodium 140 mmol/L'),
             dict(page=2, doc_id='D1', fate='in document', text_source='ocr', skew=0.0, text='Potassium 4.1 mmol/L\nCalcium 9.1 mg/db')]
    facts = S3.run('p', pages, [])
    by = {f.value['name']: f for f in facts}
    assert by['Sodium'].marks == [] and by['Potassium'].marks == ['date_inferred'] and by['Potassium'].date == '2024-03-05'
    assert by['Calcium'].marks == ['unit_repaired', 'date_inferred'] and by['Calcium'].value['unit'] == 'mg/db' and by['Calcium'].value['unit_ucum'] == 'mg/dL'
    s7_review.triage('p', facts, pages, pages)
    assert by['Sodium'].status == 'accepted' and by['Potassium'].status == 'review' and by['Calcium'].status == 'review'
    assert any('repaired' in r for r in by['Calcium'].review_reasons) and any('earlier page' in r for r in by['Potassium'].review_reasons)


@needs_table
def test_the_pdf_own_text_is_read_for_extract_when_the_page_has_one(tmp_path):
    import pymupdf
    import s3_extract as S3
    pdf = tmp_path / 'p.pdf'
    doc = pymupdf.open()
    page = doc.new_page()
    lines_ = ['Laboratory report collected 2024-03-05'] + [f'Analyte{n} {10 + n} mmol/L reference range ok' for n in range(1, 6)]
    for i, line in enumerate(lines_):
        page.insert_text((50, 80 + 20 * i), line)
    doc.new_page()                                                       # an empty page has no text layer
    doc.save(str(pdf))
    doc.close()
    ocr = [dict(page=1, source='ocr', text='garbled', words=[]), dict(page=2, source='ocr', text='', words=[])]
    fates = {1: ('D1', 'in document'), 2: ('D1', 'in document')}
    layer = S3.read_for_extract(str(pdf), ocr, fates, 'layer')
    assert [p['text_source'] for p in layer] == ['text_layer', 'ocr'] and 'Analyte3 13 mmol/L' in layer[0]['text']
    assert S3.read_for_extract(str(pdf), ocr, fates, 'ocr')[0]['text'] == 'garbled'          # OCR stays available as before
    facts = S3.run('p', layer, [])
    assert len(facts) == 5 and all(f.text_source == 'text_layer' for f in facts)
    kept, rejected = S3.check_quotes('p', facts, layer)
    assert len(kept) == 5 and not rejected


def test_medicine_rows_need_a_strength_and_a_second_cue():
    from extractor import medicines as M
    one = lambda t: [(r['name'], r['strength'], r['dose_form'], r['route'], r['frequency']) for r in M.rows_on_line(t)]
    assert one('lisinopril 10 MG oral tablet') == [('lisinopril', '10 MG', 'oral tablet', 'oral', None)]
    assert one('Take atorvastatin tablets 40 mg by mouth every 8 hours') == [('atorvastatin', '40 mg', 'tablets', 'by mouth', 'every 8 hours')]
    assert one('Hydrocortisone 1% cream twice daily')[0][:3] == ('Hydrocortisone', '1%', 'cream')
    assert one('hydrochlorothiazide 12.5 MG / lisinopril 10 MG oral tablet') == [('hydrochlorothiazide / lisinopril', '12.5 MG / 10 MG', 'oral tablet', 'oral', None)]      # one product
    assert [x[0] for x in one('taking aspirin 81 mg daily and metformin 500 mg bid')] == ['aspirin', 'metformin']
    for lab_or_plain in ('Albumin 4 g', 'Glucose 95 mg/dL', 'Sodium 140 mEq/L', 'Hemoglobin 13.2 g/dL', 'Weight 70 kg PO', 'Cream 5% daily'):
        assert one(lab_or_plain) == [], lab_or_plain


@needs_table
def test_medicine_facts_quote_their_page_and_do_not_disturb_lab_rows():
    import s3_extract as S3
    pages = [dict(page=1, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0,
                  text='Collected 2024-03-05\nSodium 140 mmol/L\nlisinopril 10 MG oral tablet once daily')]
    facts = S3.run('p', pages, [])
    assert [f.kind for f in facts] == ['lab', 'medication']
    med = facts[1]
    assert med.source_text == 'lisinopril 10 MG oral tablet once daily' and med.date == '2024-03-05' and med.value['frequency'] == 'once daily'
    kept, rejected = S3.check_quotes('p', facts, pages)
    assert len(kept) == 2 and not rejected


def test_an_amount_before_the_name_is_never_part_of_it():
    from extractor import medicines as M
    one = lambda t, **k: [(r['name'], r.get('amount'), t[r['start']:r['end']]) for r in M.rows_on_line(t, **k)]
    assert one('AB0208 0.3 ML Zedrine 1 MG/ML Auto-Injector') == [('Zedrine', '0.3 ML', '0.3 ML Zedrine 1 MG/ML Auto-Injector')]
    assert one('Take 2 tablets Zedol 500 mg daily') == [('Zedol', '2 tablets', '2 tablets Zedol 500 mg daily')]
    assert one('200 ACTUAT Zedbuterol 0.09 MG/ACTUAT inhaler')[0][:2] == ('Zedbuterol', '200 ACTUAT')
    assert one('10 units Zed insulin 100 units/ml injection')[0][:2] == ('Zed insulin', '10 units')
    assert one('1.5 ml Zedamine 250 MG / Zedulan 125 MG oral tablet')[0][:2] == ('Zedamine / Zedulan', '1.5 ml')
    assert one('Zedol 5 mg 1 tablet Zedine 10 mg daily') == [('Zedol', None, 'Zedol 5 mg'), ('Zedine', '1 tablet', '1 tablet Zedine 10 mg daily')]
    assert one('Zedol 500 mg oral tablet') == [('Zedol', None, 'Zedol 500 mg oral tablet')]


def test_a_name_never_runs_across_a_table_column_gap():
    from extractor import lines as L, medicines as M
    row = [[0, 0, 60, 10, 90, 'Cardiology'], [160, 0, 70, 10, 90, 'lisinopril'], [235, 0, 20, 10, 90, '10'], [258, 0, 20, 10, 90, 'MG'], [281, 0, 30, 10, 90, 'tablet']]
    text = ' '.join(w[5] for w in row)
    breaks = L.column_breaks([row], 10)
    assert breaks == [len('Cardiology ')] and text[breaks[0]:].startswith('lisinopril')
    assert [r['name'] for r in M.rows_on_line(text)] == ['Cardiology lisinopril']
    assert [r['name'] for r in M.rows_on_line(text, breaks)] == ['lisinopril']


def test_context_marks_use_the_worker_and_never_change_values(tmp_path):
    import os
    from extractor import context
    from records import Fact
    text = 'MEDICATIONS:\nlisinopril 10 MG oral tablet\nALLERGIES:\nNo aspirin 81 MG oral tablet'
    pages = [dict(page=1, doc_id='D1', fate='in document', text=text)]
    mk = lambda i, a, n: Fact(fact_id=i, kind='medication', packet_id='p', doc_id='D1', page=1, span_start=a, span_end=a + len(n), source_text=n, value=dict(name=n.split(' ')[0]))
    facts = [mk('a', text.index('lisinopril'), 'lisinopril 10 MG oral tablet'), mk('b', text.index('aspirin'), 'aspirin 81 MG oral tablet')]
    before = [(f.value, f.span_start, f.span_end, f.source_text) for f in facts]
    out, info = context.mark(facts, pages, python=os.path.join(paths.get('envs'), 'no_such_environment', 'python.exe'))
    assert info['available'] is False and [f.context for f in out] == ['affirmed', 'affirmed']              # missing environment: nothing is marked
    if os.path.exists(context.DEFAULT_PYTHON):
        out, info = context.mark(facts, pages)
        assert info['available'] and [f.section for f in out] == [None, None] and out[0].context == 'affirmed'      # sections come from blocks.py (2.5e)
        assert [(f.value, f.span_start, f.span_end, f.source_text) for f in out] == before
        assert [s['category'] for s in pages[0]['sections']] == ['medications', 'allergy']
