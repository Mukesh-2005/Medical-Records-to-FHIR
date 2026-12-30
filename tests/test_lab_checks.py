"""Phase 4, round 7, checks B (CHANGE7_B), G (CHANGE7_G) and L (CHANGE7_L), built after the results were seen. INVENTED lines and facts only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
import s7_review
from records import Fact

B_REASON = 'the line holds a number that was not read as the value or the range'
G_REASON = 'the column of this value has a heading that the fact does not keep'
L_REASON = 'the number was read from a sentence or a medicine line, not from a result row'


def triage(text, source, value, kind='lab'):
    start = text.index(source)
    f = Fact(fact_id='p-00001', kind=kind, packet_id='p', doc_id='d', page=1, span_start=start, span_end=start + len(source), source_text=source,
             value=value, text_source='text_layer', extraction_method='row pattern', extraction_confidence=0.9)
    s7_review.triage('p', [f], [dict(page=1, doc_id='d', fate='in document', text=text, text_source='text_layer')], None, 'now')
    return f


def held(f, reason):
    return f.status == 'review' and any(r.startswith(reason) for r in f.review_reasons)


def clean(monkeypatch):
    for name in ('CHANGE7_B', 'CHANGE7_G', 'CHANGE7_L'):
        monkeypatch.delenv(name, raising=False)


ROW = 'Sodium 140 mmol/L 135 - 145'
SODIUM = dict(name='Sodium', value='140', unit='mmol/L', unit_printed='mmol/L', ref_printed='135 - 145')


def test_b_a_number_nothing_accounts_for_holds_the_lab(monkeypatch):
    clean(monkeypatch)
    line = 'Sodium 142 140 mmol/L 135 - 145'
    assert held(triage(line, line, SODIUM), B_REASON)
    assert triage(ROW, ROW, SODIUM).status == 'accepted'
    named = 'Vitamin B 12 400 pg/mL'                                        # the digits of the name are accounted for
    assert triage(named, named, dict(name='Vitamin B 12', value='400', unit='pg/mL', unit_printed='pg/mL')).status == 'accepted'
    assert triage(line, line, SODIUM, kind='vital').status == 'accepted'
    monkeypatch.setenv('CHANGE7_B', '0')
    assert triage(line, line, SODIUM).status == 'accepted'


def test_g_a_specific_column_heading_that_is_not_kept_holds_the_lab(monkeypatch):
    clean(monkeypatch)
    lost = 'Segment | Stenosis | Note\nLeft main | 40 % | mild'
    value = dict(name='Left main', value='40', unit='%', unit_printed='%')
    assert held(triage(lost, 'Left main | 40 % | mild', value), G_REASON)
    plain = 'Test | Result | Comment\nSodium | 140 mmol/L | none'
    assert triage(plain, 'Sodium | 140 mmol/L | none', dict(name='Sodium', value='140', unit='mmol/L', unit_printed='mmol/L')).status == 'accepted'
    kept = 'Segment | Stenosis | Note\nLeft main stenosis | 40 % | mild'
    assert triage(kept, 'Left main stenosis | 40 % | mild', dict(value, name='Left main stenosis')).status == 'accepted'
    monkeypatch.setenv('CHANGE7_G', '0')
    assert triage(lost, 'Left main | 40 % | mild', value).status == 'accepted'


def test_l_a_number_from_a_sentence_or_a_medicine_line_is_not_a_lab(monkeypatch):
    clean(monkeypatch)
    sentence = 'The sodium level was found to be 140 mmol/L on the morning of the visit.'
    value = dict(name='sodium level', value='140', unit='mmol/L', unit_printed='mmol/L')
    assert held(triage(sentence, sentence, value), L_REASON)
    medicine = 'lisinopril 10 mg oral tablet'
    assert held(triage(medicine, medicine, dict(name='lisinopril', value='10', unit='mg', unit_printed='mg')), L_REASON)
    assert triage(ROW, ROW, SODIUM).status == 'accepted'
    monkeypatch.setenv('CHANGE7_L', '0')
    assert triage(sentence, sentence, value).status == 'accepted'
