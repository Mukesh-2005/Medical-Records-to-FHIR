"""CHANGE8_ROWS (docs/phase4_ruled_lines_design.md): finding and erasing a ruled grid, and adding lab rows from the second reading. INVENTED pictures and words only."""
import os
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
sys.path.insert(1, os.path.join(os.path.dirname(HERE), 'tools'))
import policy
import s7_review
from extractor import ruled, ruled_rows, switches

WIDE, HIGH = 1600, 900
XS, YS = (100, 700, 1100, 1500), (100, 180, 260, 340)


def page():
    img = Image.new('L', (WIDE, HIGH), 255)
    return img, ImageDraw.Draw(img)


def stroke(d, a, b, style, width):
    """A line from a to b (horizontal or vertical): solid or dotted (dots `width` wide, 8 px apart)."""
    (x0, y0), (x1, y1) = a, b
    length = max(x1 - x0, y1 - y0)
    piece, step = dict(solid=(length, length), dotted=(width - 1, width + 8))[style]
    for at in range(0, length, step):
        end = min(at + piece, length)
        d.line([(x0 + at, y0), (x0 + end, y0)] if y0 == y1 else [(x0, y0 + at), (x0, y0 + end)], fill=0, width=width)


def table(style='solid', width=3, ys=YS, xs=XS):
    img, d = page()
    for y in ys:
        stroke(d, (xs[0], y), (xs[-1], y), style, width)
    for x in xs:
        stroke(d, (x, ys[0]), (x, ys[-1]), style, width)
    font = ImageFont.load_default(size=36)
    for row, y in enumerate(ys[:-1]):
        d.text((xs[0] + 20, y + 20), f'Analyte {row} -1.7', font=font, fill=0)
        d.text((xs[1] + 20, y + 20), '-17.71', font=font, fill=0)
    return np.asarray(img)


def ink(picture, box):
    x0, y0, x1, y1 = box
    return int((picture[y0:y1, x0:x1] < 128).sum())


@pytest.mark.parametrize('style,width', [('solid', 1), ('solid', 3), ('solid', 9), ('dotted', 3)])
def test_the_lines_of_a_grid_are_erased_and_the_cells_keep_their_print(style, width):
    before = table(style, width)
    after = ruled.erase(before)
    assert after is not None
    for y in YS:
        assert ink(after, (XS[0] + 20, y - 6, XS[-1] - 20, y + 7)) == 0
    for x in XS:
        assert ink(after, (x - 6, YS[0] + 10, x + 7, YS[-1] - 10)) == 0
    for x, y in ((XS[0], YS[0]), (XS[1], YS[1])):
        cell = (x + 15, y + 15, x + 300, y + 65)
        assert ink(after, cell) == ink(before, cell) > 0


def only(draw):
    img, d = page()
    d.text((120, 60), 'Sodium 140 mmol/L and a minus -1.7 printed on its own', font=ImageFont.load_default(size=36), fill=0)
    draw(d)
    return np.asarray(img)


@pytest.mark.parametrize('draw', [
    lambda d: None,
    lambda d: d.line([(100, 120), (1500, 120)], fill=0, width=4),                                        # one rule under a heading
    lambda d: d.rectangle([100, 200, 1500, 600], outline=0, width=4),                                    # a plain box
    lambda d: [d.line([(100, y), (1500, y)], fill=0, width=3) for y in (200, 300, 400, 500)],           # rules with no vertical line
    lambda d: [d.line([(x, y), (x, y + 80)], fill=0, width=3) for x in (100, 400) for y in (200, 500)],  # short strokes
    lambda d: [d.text((100, 200 + 44 * n), '1111 llll 7777 .... ---- 1111', font=ImageFont.load_default(size=36), fill=0) for n in range(12)],
])
def test_a_page_without_a_grid_is_left_alone(draw):
    assert ruled.erase(only(draw)) is None


def test_the_box_round_each_grid():
    found = ruled.grid_mask(table())
    (x0, y0, x1, y1), = ruled.boxes(found)
    assert x0 <= XS[0] and y0 <= YS[0] and x1 >= XS[-1] and y1 >= YS[-1] and x1 - x0 < XS[-1] - XS[0] + 20


def line(number, top, *cells):
    """The words of one invented printed line: (left, text) cells."""
    return [[left, top, 14 * len(text), 30, 90.0, text, 1, 1, number] for left, text in cells]


def row(number, top, name, value, unit='mmol/L'):
    return line(number, top, (100, name), (700, value), (900, unit))


GRID = (50, 150, 1200, 400)
DOCS = [dict(doc_id='D1', type='lab_report', pages=[1])]


def reading(*words):
    return [w for group in words for w in group]


def run(first, second, boxes=(GRID,)):
    """The page as the normal reading (`first`) and the erased reading (`second`) give it: -> (normal facts, what add() returns)."""
    import s3_extract
    from extractor import lines
    ocr = [dict(page=1, source='ocr', text='', words=first, mean_conf=95.0)]
    pages = [dict(page=1, doc_id='D1', fate='in document', text='', mean_ocr_confidence=95.0)]
    extract = s3_extract.read_for_extract(None, ocr, {1: ('D1', 'in document')}, 'ocr')
    again = ruled_rows.second_pages('x.pdf', extract, ocr, reread=lambda pdf, n: (second, None, list(boxes)))
    normal = s3_extract.run('pk', extract, DOCS)
    return normal, ruled_rows.add('pk', again, normal, ocr, pages, extract, DOCS)


def added(out):
    return [(f.value['name'], f.value['value'], f.status, f.text_source) for f in out['facts']]


def test_a_row_only_the_second_reading_holds_is_added_and_never_accepted():
    normal, out = run(reading(row(1, 200, 'Sodium', '140')), reading(row(1, 200, 'Sodium', '140'), row(2, 260, 'Potassium', '4.1')))
    assert added(out) == [('Potassium', '4.1', 'review', 'ocr_lines_erased')]
    fact = out['facts'][0]
    assert s7_review.ERASED_ONLY in fact.review_reasons and fact.value['box'] == [700, 260, 742, 290] and fact.fact_id == 'pk-R0001'
    assert out['pages'][0]['text'][fact.span_start:fact.span_end] == fact.source_text and not out['pairs']
    assert not {'second_reading_agreed', 'second_reading_differs'} & set(fact.marks)


def test_two_numbers_for_one_row_are_both_kept_and_are_a_conflict():
    normal, out = run(reading(row(1, 200, 'Sodium', '740')), reading(row(1, 201, 'Sodium', '140')))
    assert added(out) == [('Sodium', '140', 'review', 'ocr_lines_erased')] and [(a.value['value'], b.value['value']) for a, b in out['pairs']] == [('740', '140')]
    found = []
    policy.two_readings(out['pairs'], found)
    assert found[0]['id'] == 'C001' and found[0]['type'] == 'two readings of one row'
    assert [s['value'].split()[0] for s in found[0]['sides']] == ['740', '140']
    for f in (normal[0], out['facts'][0]):
        assert f.status == 'review' and f.conflicts == ['C001'] and policy.CONFLICT_REASON in f.review_reasons


@pytest.mark.parametrize('first,second,boxes', [
    (row(1, 200, 'Sodium', '140'), row(1, 201, 'Sodium', '140'), (GRID,)),                   # the same row with the same number
    (row(1, 200, 'Sodium', '140'), row(1, 200, 'Sod1um', '140'), (GRID,)),                   # the name read differently, the number in the same place
    (row(1, 200, 'Heart rate', '72', 'bpm'), row(1, 200, 'Sodium', '12'), (GRID,)),          # a vital sign stands there: not touched
    (row(1, 200, 'Sodium', '140'), row(2, 600, 'Potassium', '4.1'), (GRID,)),                # outside the box round the grid
    (row(1, 200, 'Sodium', '140'), row(2, 260, 'Potassium', '4.1'), ((0, 0, 1600, 100),)),   # a grid that is a heading bar holds no row
])
def test_nothing_is_added(first, second, boxes):
    assert added(run(reading(first), reading(second), boxes)[1]) == []


def test_the_normal_page_records_are_not_changed_by_the_second_reading():
    import s3_extract
    ocr = [dict(page=1, source='ocr', text='', words=reading(row(1, 200, 'Sodium', '140')))]
    extract = s3_extract.read_for_extract(None, ocr, {1: ('D1', 'in document')}, 'ocr')
    before = repr(extract)
    pages, grids, failed = ruled_rows.second_pages('x.pdf', extract, ocr, reread=lambda pdf, n: (reading(row(1, 200, 'Urea', '5')), None, [GRID]))
    assert repr(extract) == before and pages[0]['text'].startswith('Urea') and list(grids) == [1] and not failed
    assert ruled_rows.second_pages('x.pdf', extract, ocr, reread=lambda pdf, n: (None, None, []))[1] == {}
    assert ruled_rows.second_pages('x.pdf', extract, ocr, reread=lambda pdf, n: ([], 'tesseract timeout', [GRID]))[2] == [1]


def test_the_switch_is_off_unless_asked_for(monkeypatch):
    monkeypatch.delenv('CHANGE8_ROWS', raising=False)
    assert not switches.on('rows')
    monkeypatch.setenv('CHANGE8_ROWS', '1')
    assert switches.on('rows')
