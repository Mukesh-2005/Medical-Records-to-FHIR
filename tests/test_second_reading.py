"""Phase 4, round 7, the owner's fallback, check 2 (CHANGE7_J2): a second reading of the line of every scanned lab leaves a mark. INVENTED words and facts; no Tesseract."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
from extractor import second_reading as SR
from records import Fact

LINE = 'Sodium 140 mmol/L 135 - 145'


def words(line, block=1):
    out, x = [], 10
    for w in line.split(' '):
        out.append([x, 20, 10 * len(w), 14, 95.0, w, block, 1, 1])
        x += 10 * len(w) + 10
    return out


def lab(text_source='ocr', kind='lab'):
    return Fact(fact_id='p-00001', kind=kind, packet_id='p', doc_id='d', page=1, span_start=0, span_end=len(LINE), source_text=LINE,
                value=dict(name='Sodium', value='140', unit='mmol/L', ref_printed='135 - 145'), text_source=text_source)


def mark(monkeypatch, second, fact=None, on=None):
    monkeypatch.delenv('CHANGE7_J2', raising=False) if on is None else monkeypatch.setenv('CHANGE7_J2', on)
    f = fact or lab()
    seen = []
    def read(page_no, row):
        seen.append((page_no, [w[5] for w in row]))
        if isinstance(second, Exception):
            raise second
        return second
    SR.mark([f], [dict(page=1, text=LINE, text_source=f.text_source)], [dict(page=1, words=words('Other line 1', 2) + words(LINE))], None, read=read)
    return f, seen


def test_agreement_needs_the_value_the_unit_and_the_range_and_the_reading_starts_at_the_value(monkeypatch):
    f, seen = mark(monkeypatch, '140 mmol/L 135 - 145')
    assert f.marks == ['second_reading_agreed']
    assert seen == [(1, ['140', 'mmol/L', '135', '-', '145'])]
    for wrong in ('148 mmol/L 135 - 145', '140 mmo/L 135 - 145', '140 mmol/L 135 - 148'):
        assert mark(monkeypatch, wrong)[0].marks == ['second_reading_differs'], wrong


def test_a_failed_reading_leaves_no_mark_and_only_scanned_labs_are_read(monkeypatch):
    assert mark(monkeypatch, RuntimeError('no tesseract'))[0].marks == []
    assert mark(monkeypatch, 'x', fact=lab(text_source='text_layer'))[1] == []
    assert mark(monkeypatch, 'x', fact=lab(kind='vital'))[1] == []
    assert mark(monkeypatch, 'x', on='0')[1] == []
