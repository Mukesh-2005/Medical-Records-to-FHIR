"""Phase 4, round 7, the owner's fallback, check 1 (CHANGE7_SCAN): a lab read from a scanned page is never accepted. INVENTED facts and pages only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import s7_review
from records import Fact

LINE = 'Sodium 140 mmol/L'


def triage(kind='lab', text_source='ocr', marks=()):
    f = Fact(fact_id='p-00001', kind=kind, packet_id='p', doc_id='d', page=1, span_start=0, span_end=len(LINE), source_text=LINE,
             value=dict(name='Sodium', value='140', unit='mmol/L'), text_source=text_source, extraction_method='row pattern', extraction_confidence=0.9, marks=list(marks))
    page = dict(page=1, doc_id='d', fate='in document', text=LINE, text_source=text_source, mean_ocr_confidence=95.0 if text_source == 'ocr' else None)
    s7_review.triage('p', [f], [page], None, 'now')
    return f


def test_a_clean_scanned_lab_goes_to_review_and_the_reason_says_what_the_second_reading_found(monkeypatch):
    monkeypatch.delenv('CHANGE7_SCAN', raising=False)
    for marks, says in ((['second_reading_agreed'], 'second reading agreed'), (['second_reading_differs'], 'second reading differed'), ([], 'no second reading')):
        f = triage(marks=marks)
        assert f.status == 'review', marks
        assert f.review_reasons == [f'a lab read from a scanned page is never accepted ({says})']


def test_a_lab_from_the_pdfs_own_text_and_a_scanned_vital_are_not_touched(monkeypatch):
    monkeypatch.delenv('CHANGE7_SCAN', raising=False)
    assert triage(text_source='text_layer').status == 'accepted'
    assert triage(kind='vital').status == 'accepted'


def test_with_the_switch_off_a_scanned_lab_is_judged_as_before(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')
    assert triage().status == 'accepted'
