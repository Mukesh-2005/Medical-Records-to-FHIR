"""Phase 3 item 5: the flag and limits read from a scan carry the OCR confidence of their words (made-up rows)."""
import s5_fhir
import s7_review as S7
from extractor import lab_print, lines
from records import Fact


def words(*items):
    """OCR word boxes on one printed line: [left, top, width, height, conf, text, block, par, line]."""
    return [[100 * i, 10, 80, 20, c, t, 1, 1, 1] for i, (t, c) in enumerate(items)]


def test_word_offsets_are_those_of_the_page_text():
    w = words(('Zedium', 96.0), ('150', 91.0), ('mmol/L', 88.0))
    text, skew = lines.page_text(w)
    spans = lines.word_confidences(lines.text_lines(w, skew)[0])
    assert [(text[a:b], c) for a, b, c in spans] == [('Zedium', 96.0), ('150', 91.0), ('mmol/L', 88.0)]


def test_a_row_takes_the_confidence_of_its_own_flag_and_limits():
    w = words(('Zedium', 96.0), ('150', 91.0), ('mmol/L', 88.0), ('H', 42.0), ('(ref', 90.0), ('136-145)', 61.0))
    text, skew = lines.page_text(w)
    row = dict(kind='lab', start=0, end=len('Zedium 150 mmol/L'), name='Zedium', value='150', unit_printed='mmol/L')
    got = lab_print.add([row], text, word_conf=lines.word_confidences(lines.text_lines(w, skew)[0]))[0]['lab_print']
    assert got['flag_confidence'] == 42.0 and got['limit_confidence'] == 61.0 and got['flag'] == 'H'
    plain = lab_print.add([dict(row)], text)[0]['lab_print']
    assert 'flag_confidence' not in plain and 'limit_confidence' not in plain


def test_a_lone_mark_has_its_own_line(monkeypatch):
    monkeypatch.setattr(S7, 'MIN_SCAN_CONFIDENCE', 50.0)
    monkeypatch.setattr(S7, 'MIN_SCAN_MARK_CONFIDENCE', 80.0)
    assert S7.scan_doubt(dict(flag_printed='*', flag_confidence=70.0)) and not S7.scan_doubt(dict(flag_printed='H', flag_confidence=70.0))
    assert S7.scan_doubt(dict(limit_confidence=49.9)) and not S7.scan_doubt(dict(limit_confidence=50.0)) and not S7.scan_doubt({})


def test_the_observation_says_it_was_read_from_a_scan():
    value = dict(name='Zed', value='150', comparator='', unit='mmol/L', unit_ucum='mmol/L', flag='H', flag_printed='H', ref_low='136', ref_high='145',
                 ref_printed='136-145', flag_confidence=42.0, limit_confidence=61.0)
    f = Fact(fact_id='p-1', kind='lab', packet_id='p', doc_id='D1', page=1, span_start=0, span_end=3, source_text='Zed', value=value, date='2025-11-20',
             text_source='ocr', extraction_method='row pattern', marks=['read_from_scan'], extraction_confidence=0.9)
    r = s5_fhir._observation(f, True)
    assert float(r['interpretation'][0]['extension'][0]['valueDecimal']) == 42.0 and float(r['referenceRange'][0]['extension'][0]['valueDecimal']) == 61.0
