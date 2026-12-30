"""Phase 3 item 3: the never-delete rule and the copy detector (tools/duplicates.py). Invented pages only."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]
import duplicates as D
import s1_segment
import s7_review
from records import COPY_FATE, Fact, is_read

BODY = ('Spirometry follow up visit\nPatient reports steady breathing and no night waking since the last visit.\n'
        'Peak flow {a} litres per minute, heart rate {b}, temperature 36.8, weight 71 kg.\nPlan: continue the inhaler and return in 3 months.')


def page(n, body, ptype='nursing_note', layer=True):
    return dict(page=n, text=body, ptype=ptype, from_layer=layer)


def test_a_repeated_page_is_flagged_and_a_page_of_the_same_template_with_other_values_is_not():
    first = BODY.format(a=410, b=72)
    assert D.find([page(1, first), page(2, BODY.format(a=455, b=88)), page(3, first)]) == [(1, 3)]


def test_one_changed_value_is_enough_on_a_text_page():
    assert D.find([page(1, BODY.format(a=410, b=72)), page(2, BODY.format(a=410, b=73))]) == []


def test_page_numbers_and_print_stamps_do_not_hide_a_copy():
    first = BODY.format(a=410, b=72) + '\nPage 2 of 9\nPrinted on 2024-03-01 10:15'
    again = BODY.format(a=410, b=72) + '\nPage 7 of 9\nPrinted on 2024-03-04 16:40'
    assert D.find([page(1, first), page(2, again)]) == [(1, 2)]


def test_different_page_types_or_different_patients_are_not_copies():
    body = BODY.format(a=410, b=72)
    assert D.find([page(1, body), page(2, body, ptype='lab_report')]) == []
    one = 'Patient name: Ada Quill\nDate of birth: 1970-02-03\n' + body
    two = 'Patient name: Ben Morrow\nDate of birth: 1970-02-03\n' + body
    assert D.different_patients(one, two) and not D.different_patients(one, one) and not D.different_patients(one, body)


def test_a_flagged_copy_keeps_its_document_and_is_still_read():
    documents = [dict(doc_id='D001', pages=[1, 2, 3])]
    fates = s1_segment.page_fates(4, documents, dict(blank=[4], duplicates_dropped=[], suspected_copies={3: 1}, duplicate_pairs=[[1, 3]]))
    assert fates[3] == ('D001', COPY_FATE + '1') and is_read(fates[3][1]) and fates[4] == (None, 'set aside: blank')
    assert not is_read('quarantined: patient mismatch')


def test_no_fact_of_a_flagged_copy_is_accepted(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    monkeypatch.setenv('CHANGE7_B', '0')         # its made-up lab has no value read (test_lab_checks.py covers check B)
    text = 'Sodium 140 mmol/L'
    pages = [dict(page=n, doc_id='D001', fate=fate, text=text) for n, fate in ((1, 'in document'), (2, COPY_FATE + '1'))]
    facts = [Fact(fact_id=f'p-{n}', kind='lab', packet_id='p', doc_id='D001', page=n, span_start=0, span_end=len(text), source_text=text,
                  value=dict(name='Sodium'), text_source='ocr', extraction_method='row pattern', extraction_confidence=0.9) for n in (1, 2)]
    s7_review.triage('p', facts, pages)
    assert [f.status for f in facts] == ['accepted', 'review'] and facts[1].review_reasons == ['suspected copy of page 1']


def test_the_looser_rule_only_flags_and_always_leaves_one_page_of_a_group_unflagged():
    import pipeline as PL
    text = BODY.format(a=410, b=72)
    recs = [dict(page=n, text=text, ptype='nursing_note', is_blank=False, markers={}, ids=[], header_text='', footer_text='') for n in (1, 2, 3)]
    model = dict(duprule=None)
    docs = [dict(pages=[1, 2, 3])]
    out = PL.second_tier(recs, recs, recs, docs, [], model, flagged=set())
    assert len(out) == 2 and len(set(out.values())) == 1 and not set(out.values()) & set(out)
    assert PL.second_tier(recs, recs, recs, docs, [], model, flagged={2, 3}) == {}
    fates = s1_segment.page_fates(3, [dict(doc_id='D001', pages=[1, 2, 3])], dict(blank=[], duplicates_dropped=[], suspected_copies={2: 1, 3: 1}, second_tier=[3], duplicate_pairs=[]))
    assert fates[2][1] == COPY_FATE + '1' and fates[3][1] == COPY_FATE + '1 (looser match)' and is_read(fates[3][1])
