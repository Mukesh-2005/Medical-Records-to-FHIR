"""Step 2.8: Stage 7 record fields (fhir_target, ocr_confidence, threshold_version, processed_at), the poorly-read line, and a vital sign with no unit."""
import dataclasses
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import s5_fhir
import s7_review
from records import FACT_COLUMNS, Fact

TEXT = 'Zedex 14 zzq/zzq'
DOC = [dict(doc_id='D', type='lab_report', pages=[1], page_types=['lab_report'], type_confidence=1.0, boundary_confidence=1.0, doubts=[])]


def fact(kind='lab', text_source='ocr', unit='zzq/zzq', n=1, **more):
    value = dict(name='Zedex', value='14', unit=unit)
    return Fact(fact_id=f'f{n}', kind=kind, packet_id='p', doc_id='D', page=1, span_start=0, span_end=len(TEXT), source_text=TEXT, value=value,
                extraction_method='row pattern', extraction_confidence=0.95, text_source=text_source, **more)


def pages(conf, source='ocr'):
    return [dict(page=1, doc_id='D', text=TEXT, text_source=source, mean_ocr_confidence=conf)]


def test_new_columns_exist_in_the_record_and_the_queue():
    for name in ('fhir_target', 'ocr_confidence', 'threshold_version', 'processed_at', 'code_candidates'):
        assert name in FACT_COLUMNS


def test_triage_fills_fields_for_ocr_and_text_layer_facts():
    a, b = fact(n=1), fact(n=2, text_source='text_layer')
    s7_review.triage('p', [a, b], pages(88.04), None, '2026-12-15T10:00:00+00:00')
    assert a.ocr_confidence == 88.0 and b.ocr_confidence is None            # the PDF's own text has no OCR confidence
    assert a.threshold_version == b.threshold_version == s7_review.THRESHOLD_VERSION and a.threshold_version.startswith('thr-')
    assert a.processed_at == b.processed_at == '2026-12-15T10:00:00+00:00'


def test_poorly_read_page_sends_ocr_facts_to_review_but_not_text_layer_facts(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    monkeypatch.setattr(s7_review, 'MIN_PAGE_OCR_CONFIDENCE', 80.0)
    a, b, c = fact(n=1), fact(n=2, text_source='text_layer'), fact(n=3)
    s7_review.triage('p', [a], pages(70.0))
    s7_review.triage('p', [b], pages(70.0, 'text_layer'))
    s7_review.triage('p', [c], pages(90.0))
    assert a.status == 'review' and s7_review.POORLY_READ in a.review_reasons
    assert b.status == 'accepted' and c.status == 'accepted'


def test_threshold_version_changes_with_the_line(monkeypatch):
    before = s7_review._threshold_version()
    monkeypatch.setattr(s7_review, 'MIN_PAGE_OCR_CONFIDENCE', 55.5)
    assert s7_review._threshold_version() != before


def build(facts, how_accepted=True):
    s7_review.triage('p', facts, pages(95.0))
    return s5_fhir.run('p', DOC, facts)


def test_vital_sign_without_unit_is_a_plain_observation_and_has_a_target():
    f = fact('vital', unit=None)
    f.date = '2026-01-01'
    accepted, review = build([f])
    obs = [e['resource'] for e in review['entry'] if e['resource']['resourceType'] == 'Observation']
    assert len(obs) == 1 and 'category' not in obs[0] and 'coding' not in obs[0]['code']          # no vital-signs profile can apply
    assert f.fhir_target.startswith('review_bundle.json: Observation.valueQuantity (resource ')


def test_target_for_accepted_lab_and_for_a_fact_left_out(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    a, b = fact(n=1), fact(n=2, context='negated')
    build([a, b])
    assert a.status == 'accepted' and a.fhir_target.startswith('bundle.json: Observation.valueQuantity (resource ')
    assert b.fhir_target == 'not written: the mention is marked negated'
