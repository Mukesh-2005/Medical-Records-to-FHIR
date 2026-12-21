"""Step 2.5a: the quote check, the extract-text records, and the scorer reading facts.json. Hand-made data only."""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import s3_extract as S3
import s7_review
from records import Fact

TEXT = 'Assessment: asthma. Sodium 140 mmol/L'
PAGES = [dict(page=1, doc_id='D001', text_source='ocr', text=TEXT)]


def fact(start, end, words, **kw):
    base = dict(fact_id='F1', kind='condition', packet_id='abc', doc_id='D001', page=1, span_start=start, span_end=end, source_text=words,
                value=dict(name=words), extraction_method='hand-made', extraction_confidence=0.9)
    base.update(kw)
    return Fact(**base)


def test_read_for_extract_gives_one_record_per_page_with_its_source():
    ocr = [dict(page=1, source='ocr', text='a'), dict(page=2, source='ocr', text='b')]
    fates = {1: ('D001', 'in document'), 2: (None, 'set aside: blank')}
    out = S3.read_for_extract('x.pdf', ocr, fates, 'ocr')
    assert [(p['page'], p['doc_id'], p['text_source'], p['text']) for p in out] == [(1, 'D001', 'ocr', 'a'), (2, None, 'ocr', 'b')]


def test_an_exact_quote_is_kept_and_every_other_fact_is_rejected_with_a_reason():
    i = TEXT.index('asthma')
    good = fact(i, i + 6, 'asthma')
    bad = [fact(0, 6, 'asthma'), fact(i, i + 6, 'asthma', page=9), fact(i, i + 6, 'asthma', doc_id='D002'), fact(i, i + 6, 'asthma', packet_id='zzz'),
           fact(i, i + 6, 'asthma', text_source='text_layer'), fact(i, 999, 'asthma'), fact(i, i + 6, 'asthma', kind='nonsense'), fact(i, i + 6, 'asthma', context='maybe')]
    kept, rejected = S3.check_quotes('abc', [good] + bad, PAGES)
    assert kept == [good] and len(rejected) == len(bad) and all(r['reasons'] for r in rejected)


def test_a_fact_quotes_the_extract_text_not_the_page_record():
    other = [dict(page=1, doc_id='D001', fate='in document', text='different words here', text_source='ocr')]
    i = TEXT.index('asthma')
    f = fact(i, i + 6, 'asthma')
    s7_review.triage('abc', [f], other, PAGES)
    assert 'the quoted text is not at that place on the page' not in f.review_reasons
    f2 = fact(i, i + 6, 'asthma')
    s7_review.triage('abc', [f2], other)                              # without the extract text it is checked against the page record
    assert 'the quoted text is not at that place on the page' in f2.review_reasons


def test_the_scorer_reads_facts_json(tmp_path):
    import score_facts as SF
    fact_row = lambda **kw: dict(dict(kind='lab', page=3, source_text='Sodium 140', value=dict(name='Sodium', value=140, unit='mmol/L'), date='2024-01-02',
                                      context='affirmed', text_source='ocr'), **kw)
    (tmp_path / 'facts.json').write_text(json.dumps([fact_row(), fact_row(kind='vital', text_source='text_layer'), fact_row(kind='provider')]), encoding='utf-8')
    (tmp_path / 'run.json').write_text(json.dumps(dict(facts_rejected=2)), encoding='utf-8')
    facts, seen = SF.from_facts(str(tmp_path))
    assert [f['kind'] for f in facts] == ['lab_result', 'vital_sign'] and facts[0]['name'] == 'Sodium' and facts[0]['unit'] == 'mmol/L' and facts[0]['page'] == 3
    assert seen['source ocr'] == 2 and seen['source text_layer'] == 1 and seen['left out: other kind'] == 1 and seen['rejected on the quote check'] == 2


def test_the_extractor_does_not_import_the_gold_builder_or_the_baseline():
    banned = ('gold_build', 'gold_layout', 'gold_build_v1', 'naive_baseline', 'fact_rules', 'match_facts')
    for name in os.listdir(os.path.join(HERE, 'src')):
        if name.endswith('.py'):
            code = open(os.path.join(HERE, 'src', name), encoding='utf-8').read()
            assert not any(f'import {b}' in code or f'from {b}' in code for b in banned), name
