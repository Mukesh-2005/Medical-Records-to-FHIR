"""Step 2.7c fix: a flag between value and unit, and a test name over two lines of one cell (made-up names)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import s3_extract as S3
import s7_review as S7
from extractor import lines as L, rows, wrap
from extractor.units import Units

U = Units()


def test_a_flag_between_value_and_unit_never_drops_the_row():
    one = lambda t: [(r['name'], r['value'], r['unit'], r.get('flag_printed')) for r in rows.rows_on_line(t, U)]
    assert one('Zedium 10.2 (L) g/dL (13.5-17.5)') == [('Zedium', '10.2', 'g/dL', 'L')]
    assert one('Zedium 88 * U/L ref 7-56') == [('Zedium', '88', 'U/L', '*')]
    assert one('Zedium 2.3 High mg/dL ref 0.1-1.2') == [('Zedium', '2.3', 'mg/dL', 'High')]
    assert one('Zedium 146 H mmol/L') == [('Zedium', '146', 'mmol/L', 'H')]
    assert one('Zedium 4.5 L g/dL') == [('Zedium', '4.5', 'g/dL', 'L')]                    # a flag, not litres
    assert one('Zedium 12.1L g/dL') == [('Zedium', '12.1', 'g/dL', 'L')]
    assert one('Zedium 9* ng/mL') == [('Zedium', '9', 'ng/mL', '*')]
    assert one('Zedium 2.1 L') == [] and one('Zedium 2 L /min') == []                      # as before: a bare L is not read as a result


def page(cells, rules=()):
    """A made-up page: cells are (x, y, text) words of height 20."""
    words = [[x, y - 10, 10 * len(w), 20, 90, w] for x, y, t in cells for x, w in zip(_xs(x, t), t.split())]
    printed, _ = L.text_lines(words, 0.0)
    text = '\n'.join(' '.join(w[5] for w in line) for line in printed)
    return text, dict(words=wrap.geometry(printed), tall=20, rules=list(rules))


def _xs(x, text):
    for w in text.split():
        yield x
        x += 10 * len(w) + 10


def names(cells, rules=()):
    text, geo = page(cells, rules)
    found = S3.whole_names(rows.extract_page(text, U)[0], text, geo, U)
    return [(r['name'], r.get('name_marks', []), text[r.get('quote_start', r['start']):r.get('quote_end', r['end'])]) for r in found]


def test_a_wrapped_name_inside_a_bordered_cell_is_read_whole():
    rules = [(80, 0, 900), (150, 0, 900), (220, 0, 900)]
    got = names([(20, 100, 'Zedium'), (300, 100, '7.8 %'), (20, 125, 'A1c'), (20, 180, 'Zedine'), (300, 180, '5 mmol/L')], rules)
    assert [(n, m) for n, m, _ in got] == [('Zedium A1c', []), ('Zedine', [])] and 'A1c' in got[0][2]
    middle = names([(20, 95, 'Zedium'), (300, 112, '7.8 %'), (20, 128, 'A1c')], rules)                # the value centred beside the name
    assert [(n, m) for n, m, _ in middle] == [('Zedium A1c', [])]
    heading = names([(20, 100, 'Zedium'), (300, 100, '5 mmol/L'), (20, 180, 'Panel')], rules)              # the next line is in another cell
    assert [(n, m) for n, m, _ in heading] == [('Zedium', [])]


def test_without_borders_only_a_clearly_closer_line_is_joined():
    got = names([(20, 100, 'Zedium in'), (300, 100, '5 mmol/L'), (20, 135, 'Serum'), (20, 230, 'Zedine'), (300, 230, '7 mmol/L')])
    assert [(n, m) for n, m, _ in got] == [('Zedium in Serum', ['name_wrapped']), ('Zedine', [])]
    even = names([(20, 100, 'Zedium'), (300, 100, '5 mmol/L'), (20, 126, 'Panel'), (20, 152, 'Zedine'), (300, 152, '7 mmol/L')])   # could be either
    assert even[0][:2] == ('Zedium', ['name_maybe_cut'])


def test_an_uncertain_name_is_never_accepted(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    from records import Fact
    mk = lambda marks, method: Fact(fact_id='1', kind='lab', packet_id='p', doc_id='D1', page=1, span_start=0, span_end=3, source_text='abc', value={}, marks=marks,
                                    extraction_method='row', extraction_confidence=0.9, mapping_method=method, mapping_confidence=0.95 if method == 'official_name' else 0.0,
                                    code='x' if method == 'official_name' else None)
    pages = [dict(page=1, doc_id='D1', text='abc', text_source='ocr')]
    status = lambda marks, method: S7.triage('p', [mk(marks, method)], pages, pages)[0].status
    assert status(['name_maybe_cut'], 'official_name') == 'review'
    assert status(['name_wrapped'], 'unmapped') == 'review' and status(['name_wrapped'], 'official_name') == 'accepted'


def test_three_lines_and_stray_text_beside_the_name():
    got = names([(20, 100, 'Zedium in'), (300, 100, '5 mmol/L'), (20, 135, 'Serum or'), (20, 170, 'Plasma'), (600, 170, 'xx 1'), (20, 270, 'Zedine'), (300, 270, '7 mmol/L')])
    assert [(n, m) for n, m, _ in got] == [('Zedium in Serum or Plasma', ['name_wrapped']), ('Zedine', [])]


def test_rows_headings_and_unfinished_names():
    other = names([(20, 100, 'Zedium'), (300, 100, '5 mmol/L'), (20, 135, 'Zed score'), (300, 135, '6 /10'), (20, 250, 'Zedine'), (300, 250, '7 mmol/L')])
    assert other[0][:2] == ('Zedium', [])                                                  # a number in the value column: its own row
    head = names([(20, 65, 'PANEL'), (20, 100, 'Zedium'), (300, 100, '5 mmol/L'), (20, 200, 'Zedine'), (300, 200, '7 mmol/L')])
    assert head[0][:2] == ('Zedium', [])
    lost = names([(20, 100, 'Zedium in'), (300, 100, '5 mmol/L'), (20, 200, 'Zedine'), (300, 200, '7 mmol/L')])            # the second line was not read
    assert lost[0][:2] == ('Zedium in', ['name_maybe_cut'])
    up = names([(20, 65, 'Zedium'), (20, 100, 'Alpha'), (300, 100, '5 mmol/L'), (20, 250, 'Zedine'), (300, 250, '7 mmol/L')])
    assert up[0][:2] == ('Alpha', ['name_maybe_cut'])                                      # could be its first line: not joined, not accepted


def test_headers_side_panels_and_lower_case_continuations():
    head = names([(20, 65, 'Item'), (300, 65, 'Value'), (20, 100, 'Zedium'), (300, 100, '5 mmol/L'), (20, 200, 'Zedine'), (300, 200, '7 mmol/L')])
    assert head[0][:2] == ('Zedium', [])
    even = names([(20, 100, 'Zedium by Automated'), (300, 100, '5 mmol/L'), (20, 126, 'count'), (20, 152, 'Zedine'), (300, 152, '7 mmol/L')])
    assert even[0][:2] == ('Zedium by Automated count', ['name_wrapped'])
    panel = names([(20, 100, 'Zedium in'), (300, 100, '5 mmol/L'), (20, 135, 'Serum'), (900, 150, 'Office desk'), (20, 250, 'Zedine'), (300, 250, '7 mmol/L')])
    assert panel[0][:2] == ('Zedium in Serum', ['name_wrapped'])


def test_a_date_line_is_never_part_of_a_name():
    got = names([(20, 100, 'Zedium in'), (300, 100, '5 mmol/L'), (20, 135, 'Serum'), (20, 170, '2021-11-20'), (20, 270, 'Zedine'), (300, 270, '7 mmol/L')])
    assert got[0][0] == 'Zedium in Serum'


def test_a_name_taken_from_a_sentence_goes_to_review():
    assert names([(20, 100, 'Zedium was'), (140, 100, '5 mmol/L')])[0][:2] == ('Zedium was', ['name_maybe_cut'])
