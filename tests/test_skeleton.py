"""The skeleton's plumbing, on hand-made data (no packet, no model, no validator). Nothing here touches the sealed_test folder."""
import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import paths
import run
import s5_fhir
import s6_store
import s7_review
from records import Fact

PAGE = 'Assessment: asthma. No known drug allergies.'
PAGES = [dict(page=1, doc_id='D001', fate='in document', text=PAGE), dict(page=2, doc_id=None, fate='set aside: blank', text='')]
DOCS = [dict(doc_id='D001', pages=[1], type='discharge_summary', type_confidence=0.5, boundary_confidence=1.0, doubts=[])]


def fact(n, start, end, words, confidence=0.9, context='affirmed'):
    return Fact(fact_id=f'F{n}', kind='condition', packet_id='abc', doc_id='D001', page=1, span_start=start, span_end=end,
                source_text=words, value=dict(name=words), context=context, extraction_method='hand-made', extraction_confidence=confidence)


def test_a_fact_keeps_its_provenance_and_doubtful_facts_stay_out(tmp_path):
    good = fact(1, PAGE.index('asthma'), PAGE.index('asthma') + 6, 'asthma')
    wrong_place = fact(2, 0, 6, 'asthma')
    unsure = fact(3, PAGE.index('asthma'), PAGE.index('asthma') + 6, 'asthma', confidence=0.3)
    facts = s7_review.triage('abc', [good, wrong_place, unsure], PAGES)
    assert [f.status for f in facts] == ['accepted', 'review', 'review']
    assert all(f.mapping_method == 'unmapped' and f.code is None for f in facts)

    db = str(tmp_path / 'record.db')
    bundle, waiting = s5_fhir.run('abc', DOCS, facts)
    counts = s6_store.run(db, 'abc', PAGES, DOCS, facts, bundle, review_bundle=waiting)
    assert counts['conditions_icd10'] == 3 and counts['review_queue'] == 2
    con = sqlite3.connect(db)
    row = con.execute(dict(s6_store.queries())['conditions_icd10']).fetchone()
    assert (row[0], row[-4], row[-2], row[-1]) == ('asthma', 'D001', 1, '1')                   # the last column lists all pages of a merged record
    assert con.execute('SELECT count(*) FROM facts').fetchone()[0] == 3
    con.close()

    queue = tmp_path / 'review_queue.csv'
    assert s7_review.write_queue(str(queue), facts) == 2
    rows = list(csv.DictReader(open(queue, encoding='utf-8', newline='')))
    assert [r['fact_id'] for r in rows] == ['F2', 'F3'] and rows[0]['page'] == '1' and rows[0]['review_reasons']


def test_an_empty_queue_still_has_its_column_names(tmp_path):
    assert s7_review.write_queue(str(tmp_path / 'q.csv'), []) == 0
    assert (tmp_path / 'q.csv').read_text(encoding='utf-8').startswith('fact_id,kind,packet_id,doc_id,page,span_start')


def test_bundle_has_a_blank_patient_and_one_reference_per_document():
    bundle, waiting = s5_fhir.run('abc', DOCS, [], recorded='2026-01-01T00:00:00+00:00')
    resources = [e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] != 'Provenance']
    assert [r['resourceType'] for r in resources] == ['Patient', 'DocumentReference', 'Encounter']
    assert 'name' not in resources[0] and 'birthDate' not in resources[0]
    assert resources[1]['subject']['reference'] == bundle['entry'][0]['fullUrl']
    assert (bundle, waiting) == s5_fhir.run('abc', DOCS, [], recorded='2026-01-01T00:00:00+00:00')   # a second run gives the same identifiers


def test_sealed_inputs_need_sealed_outputs(tmp_path):
    sealed, other, repo = tmp_path / 'sealed', tmp_path / 'runs', tmp_path / 'repo'
    for d in (sealed / 'packets', other, repo):
        d.mkdir(parents=True)
    check = lambda inputs, out: run.check_places([str(p) for p in inputs], str(out), sealed=str(sealed), repo=str(repo))
    check([sealed / 'packets'], sealed / 'runs')
    check([other], other)
    for inputs, out in (([sealed / 'packets'], other),
                        ([sealed], other),
                        ([other, sealed / 'packets' / 'p.pdf'], other),
                        ([str(sealed).upper() + os.sep + 'packets'], other),
                        ([other / '..' / 'sealed' / 'packets'], other),
                        ([sealed / 'packets'], str(sealed) + '_runs'),
                        ([other], repo / 'out')):
        with pytest.raises(run.Refused):
            check(inputs, out)
    assert run.SEALED == paths.get('sealed_test')
