"""Step 2.7c: the printed flag and range become Observation.interpretation and referenceRange (made-up facts)."""
from records import Fact
import s5_fhir


def lab(**value):
    base = dict(name='Zedium', value='128', comparator='', unit='mmol/L', unit_ucum='mmol/L')
    f = Fact(fact_id='p-1', kind='lab', packet_id='p', doc_id='D1', page=1, span_start=0, span_end=5, source_text='Zedium', value=dict(base, **value),
             date='2025-11-20', text_source='text_layer', extraction_method='row pattern', marks=[], extraction_confidence=0.9)
    return f


def test_a_flag_and_both_limits():
    r = s5_fhir._observation(lab(flag='L', flag_printed='(L)', ref_low='136', ref_high='145', ref_printed='136-145'), True)
    assert r['interpretation'][0]['coding'][0]['code'] == 'L' and r['interpretation'][0]['text'] == '(L)'
    assert r['referenceRange'][0]['low']['value'] == 136 and r['referenceRange'][0]['high']['code'] == 'mmol/L'
    assert r['referenceRange'][0]['text'] == '136-145'


def test_one_limit_and_no_flag():
    r = s5_fhir._observation(lab(ref_high='200', ref_printed='<200'), True)
    assert 'interpretation' not in r and set(r['referenceRange'][0]) == {'high', 'text'}


def test_star_is_abnormal_and_nothing_printed_adds_nothing():
    assert s5_fhir._observation(lab(flag='abnormal', flag_printed='*'), True)['interpretation'][0]['coding'][0]['code'] == 'A'
    r = s5_fhir._observation(lab(), True)
    assert 'interpretation' not in r and 'referenceRange' not in r
