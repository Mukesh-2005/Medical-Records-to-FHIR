"""Phase 4 item 1, change 1: tools/replay_post.restage3 runs the mention step of Stage 3 again from the saved page text (no OCR, no PDF), for a changed
name list, and puts the new mention facts back where a real run would: after the page's other facts, ids numbered again over the packet. Invented pages and
invented tiny name lists only. Written and committed BEFORE the change (404a635, xfail strict); nothing is pending now."""
import copy
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools'))
import s3_extract
from extractor import mentions

LISTS = dict(condition=['asthma'], procedure=['knee arthroscopy'], substance=[], vaccine=[], ingredient=['metformin'])
OLD = mentions.Names(lists=LISTS)
NEW = mentions.Names(lists=dict(LISTS, condition=['asthma', 'stress'], condition_observation=['stress']))


def page(n, text):
    return dict(page=n, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0, text=text, breaks=[], geometry=None)


def stage3(names):
    s3_extract._NAMES[:] = [names]
    pages = [page(1, 'Seen on 2021-03-04\nDiagnosis: asthma\nMetformin 500 mg twice daily\n'), page(2, 'Diagnosis: stress\nProcedure: knee arthroscopy on 2021-04-05\n')]
    facts = s3_extract.run('pk', pages, [dict(doc_id='D1')])
    return facts, pages


def restage(facts, pages, names):
    import replay_post
    return replay_post.restage3('pk', copy.deepcopy(facts), copy.deepcopy(pages), names, context_marker=lambda f, p: (f, {}))


def show(facts):
    return [(f.fact_id, f.page, f.kind, f.source_text, f.extraction_method, tuple(f.marks)) for f in facts]


def test_the_same_list_gives_back_exactly_the_facts_of_a_real_run():
    facts, pages = stage3(OLD)
    assert any(not f.extraction_method.startswith('mention:') for f in facts) and any(f.extraction_method.startswith('mention:') for f in facts)
    again, rejected = restage(facts, pages, OLD)
    assert show(again) == show(facts) and not rejected


def test_a_new_name_appears_where_a_real_run_with_the_new_list_would_put_it():
    old_facts, pages = stage3(OLD)
    assert not any('stress' in f.source_text for f in old_facts)
    real, real_pages = stage3(NEW)
    again, rejected = restage(old_facts, pages, NEW)
    assert show(again) == show(real) and not rejected
    stress = [f for f in again if f.source_text.startswith('stress')]
    assert len(stress) == 1 and 'observation_finding' in stress[0].marks
    assert [f.fact_id for f in again] == [f'pk-{i:05d}' for i in range(1, len(again) + 1)]


def test_a_name_that_leaves_the_list_leaves_the_facts():
    facts, pages = stage3(NEW)
    again, _ = restage(facts, pages, OLD)
    assert not any(f.source_text.startswith('stress') for f in again)


def test_blocks_are_found_again_from_the_saved_text_so_a_changed_heading_rule_shows(monkeypatch):
    """Phase 4 item 1, change 2 (R1): the saved page records hold the blocks of the OLD code; the replay must find them again, as a real run does."""
    names = mentions.Names(lists=dict(LISTS, procedure=['knee arthroscopy', 'appendix removal']))
    text = 'Procedures performed:\n- Knee arthroscopy\n- Appendix removal\n'
    monkeypatch.setenv('CHANGE2_R1', '0')
    s3_extract._NAMES[:] = [names]
    pages = [page(1, text)]
    old = s3_extract.run('pk', pages, [dict(doc_id='D1')])
    assert not [f for f in old if f.extraction_method.startswith('mention:')]
    monkeypatch.setenv('CHANGE2_R1', '1')
    again, rejected = restage(old, pages, names)
    s3_extract._NAMES[:] = [names]
    real = s3_extract.run('pk', [page(1, text)], [dict(doc_id='D1')])
    assert [f.kind for f in real if f.extraction_method.startswith('mention:')] == ['procedure', 'procedure']
    assert show(again) == show(real) and not rejected
