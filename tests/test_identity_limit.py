"""Phase 3 item 4: both bundles say how far the identity check reached and what it cannot do; the old "not checked" wording is gone (made-up data)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import identity
import query
import s5_fhir

DOCS = [dict(doc_id='D001', pages=[1, 2], type='lab_report'), dict(doc_id='D002', pages=[3], type='radiology_report')]
WHO = dict(reference='majority', verdict={1: 'ok', 2: 'none', 3: 'none', 4: 'quarantined', 5: 'conflict'},
           documents={'D001': 'verified', 'D002': 'unverified', 'D003': 'quarantined', 'D004': 'conflict', 'D005': 'partly quarantined'})


def tags(bundle, system):
    return [t for t in bundle['meta']['tag'] if t['system'] == system]


def test_the_summary_counts_pages_and_documents_by_verdict():
    s = identity.summary(WHO)
    assert s['check'] == 'majority' and s['pages'] == 5
    assert (s['pages_ok'], s['pages_without_identity'], s['pages_quarantined'], s['pages_conflict']) == (1, 2, 1, 1)
    assert (s['documents'], s['documents_verified'], s['documents_unverified'], s['documents_quarantined'], s['documents_conflict'],
            s['documents_partly_quarantined']) == (5, 1, 1, 1, 1, 1)
    assert 'In this packet 2 of 5 pages and 1 of 5 documents print none' in identity.limit_text(s)


def test_every_reference_has_a_code_and_a_stage_that_did_not_run_is_said_so():
    for reference, code in (('running header', 'running-header'), ('majority', 'majority'), ('unresolved', 'unresolved'), ('none', 'none-found')):
        assert identity.summary(dict(reference=reference, verdict={}, documents={}))['check'] == code
    s = identity.summary(None)
    assert s['check'] == 'not-run' and identity.limit_text(s) == identity.LIMIT           # the limit is stated even then


def test_both_bundles_carry_the_check_and_the_limit_and_not_the_old_note():
    for who, code in ((WHO, 'majority'), (None, 'not-run')):
        for bundle in s5_fhir.run('abc', DOCS, [], 'test', '2026-01-01T00:00:00+00:00', who=who):
            check, limit = tags(bundle, 'urn:frs:identity-check'), tags(bundle, 'urn:frs:identity-limit')
            assert [t['code'] for t in check] == [code] and len(limit) == 1
            assert 'prints no patient identity' in limit[0]['display']
            assert 'patient-identity-not-checked' not in json.dumps(bundle)
            patient = next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Patient')
            assert list(patient) == ['resourceType', 'id', 'identifier']                  # still only the packet number (item 1 will add details)


def test_the_query_banner_states_the_same_limit():
    assert query.ALWAYS == identity.LIMIT_SHORT and 'not checked' in query.ALWAYS


def test_the_old_wording_stays_out_of_the_code_and_the_docs():
    """Phase 3 item 4, pass mark A1. FAILURES.md keeps its history, and the design that names the old text is the one allowed exception."""
    old = ('patient-identity-not-checked', 'no identity check yet', 'identity of the patient is not checked', 'Patient identity is not checked')
    skip = {os.path.join('docs', 'phase3_remaining_design.md'), os.path.join('tests', 'test_identity_limit.py'), os.path.join('tests', 'test_fhir.py'),
            os.path.join('tools', 'ood', 'compare_runs.py')}       # these name the old tag on purpose, to check that it is gone
    found = []
    for folder in ('src', 'docs', 'tests', 'tools', 'scripts'):
        for base, dirs, names in os.walk(os.path.join(ROOT, folder)):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for n in names:
                path = os.path.join(base, n)
                rel = os.path.relpath(path, ROOT)
                if rel in skip or not n.endswith(('.py', '.md', '.sql', '.cmd', '.txt', '.json')):
                    continue
                text = open(path, encoding='utf-8', errors='replace').read()
                found += [f'{rel}: {phrase}' for phrase in old if phrase in text]
    assert found == []


def test_the_counts_tool_for_option_c_counts_facts_in_documents_with_no_identity_page(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
    import identity_less_counts as C
    run = tmp_path / 'r'
    run.mkdir()
    json.dump(dict(verdict={'1': 'ok', '2': 'none', '3': 'none'}, documents={'D1': 'verified', 'D2': 'unverified'}), open(run / 'identity.json', 'w'))
    json.dump([dict(page=1, doc_id='D1'), dict(page=2, doc_id='D1'), dict(page=3, doc_id='D2')], open(run / 'pages.json', 'w'))
    json.dump([dict(page=1, doc_id='D1', status='accepted'), dict(page=2, doc_id='D1', status='accepted'), dict(page=3, doc_id='D2', status='accepted'),
               dict(page=3, doc_id='D2', status='review')], open(run / 'facts.json', 'w'))
    c = C.count(str(run), {3})
    assert (c['facts_on_identity_less_pages'], c['facts_in_unverified_documents'], c['accepted_in_unverified_documents']) == (3, 2, 1)
    assert (c['accepted_on_wrong_pages_in_unverified_documents'], c['accepted_right_patient_in_unverified_documents'], c['wrong_pages_in_unverified_documents']) == (1, 0, 1)
