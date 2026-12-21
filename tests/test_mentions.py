"""Step 2.5e: blocks and clinical mentions, on invented text and tiny invented name lists."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
from extractor import blocks, mentions

NAMES = mentions.Names(lists=dict(
    condition=['essential hypertension', 'asthma', 'gout', 'chronic bronchitis', 'allergy to peanuts', 'hepatitis b'],
    procedure=['appendix removal', 'knee arthroscopy'],
    substance=['peanut', 'latex', 'penicillin'],
    vaccine=['influenza seasonal injectable', 'hep b adult', 'tetanus toxoid'],
    ingredient=['penicillin', 'metformin', 'aspirin', 'water']))


def read(text, breaks=(), taken=()):
    found, unclassified, flags = mentions.find(text, NAMES, blocks.find_blocks(text, NAMES.is_item), breaks, taken)
    return [(r['kind'], r['name'], r['context']) for r in found], unclassified, flags


def test_headings_end_blocks_even_when_unknown():
    text = 'ALLERGIES:\nLatex\nTHINGS WE BOUGHT\nAspirin\nDiagnosis and notes\n'
    found = blocks.find_blocks(text)
    assert [b['category'] for b in found] == ['allergies', None]
    assert blocks.section_at(found, text.index('Latex')) == 'allergies'
    assert blocks.section_at(found, text.index('Aspirin')) is None            # an unknown heading ends the block
    assert blocks.category('Past Medical History') == 'problems' and blocks.category('Family History') == 'family'
    assert blocks.category('CURRENT HOME MEDICATIONS') == 'medications' and blocks.category('No allergies today') is None
    assert not blocks.looks_like_heading('- ASPIRIN') and not blocks.looks_like_heading('Room 4:')


def test_an_item_in_capitals_is_not_a_heading():
    text = 'PROBLEM LIST\nASTHMA\nGOUT\n'
    assert read(text)[0] == [('condition', 'ASTHMA', 'affirmed'), ('condition', 'GOUT', 'affirmed')]


def test_a_name_alone_is_not_a_fact_without_a_cue_or_block():
    assert read('The leaflet talks about asthma and metformin in general')[:2] == ([], 1)
    assert read('Diagnosed with asthma last spring.')[0] == [('condition', 'asthma', 'affirmed')]
    assert read('Essential hypertension 2019-04-02')[0] == [('condition', 'Essential hypertension', 'affirmed')]
    assert read('Asthma 2019-04-02')[0] == []                                  # one word needs a cue or a problem block


def test_negated_family_and_history_wording_is_marked():
    assert read('She denies asthma.')[0] == [('condition', 'asthma', 'negated')]
    assert read('Never underwent knee arthroscopy.')[0] == [('procedure', 'knee arthroscopy', 'negated')]
    assert read('Mother had gout; diagnosed with it at sixty.')[0] == [('condition', 'gout', 'family')]
    assert read('FAMILY HISTORY:\nChronic bronchitis')[0] == [('condition', 'Chronic bronchitis', 'family')]


def test_drug_names_in_prose():
    assert read('Allergic to penicillin.')[0] == [('allergy', 'penicillin', 'affirmed')]
    assert read('Denies aspirin.')[0] == [('medication', 'aspirin', 'negated')]
    assert read('She stopped metformin.')[0] == [('medication', 'metformin', 'historical')]
    assert read('Currently taking metformin.')[0] == [('medication', 'metformin', 'affirmed')]
    assert read('No complaints, taking metformin.')[0] == [('medication', 'metformin', 'affirmed')]
    assert read('Metformin was discussed.')[:2] == ([], 1)
    assert read('Takes water daily.')[0] == []                                  # an everyday word is not a drug name
    assert read('No known allergies to penicillin or latex.')[0] == []


def test_allergy_labels_blocks_and_phrases():
    assert read('Allergies: penicillin, latex')[0] == [('allergy', 'penicillin', 'affirmed'), ('allergy', 'latex', 'affirmed')]
    assert read('ALLERGIES\n- Latex\n- Peanut')[0] == [('allergy', 'Latex', 'affirmed'), ('allergy', 'Peanut', 'affirmed')]
    assert read('Allergy to peanuts (finding)')[0] == [('allergy', 'Allergy to peanuts', 'affirmed')]


def test_procedures_and_immunisations():
    assert read('Underwent knee arthroscopy in May.')[0] == [('procedure', 'knee arthroscopy', 'affirmed')]
    assert read('Appendix removal 03/15/2019')[0] == [('procedure', 'Appendix removal', 'affirmed')]
    assert read('Influenza, seasonal, injectable 2020-10-02')[0] == [('immunisation', 'Influenza, seasonal, injectable', 'affirmed')]
    assert read('IMMUNIZATIONS:\nHep B, adult')[0] == [('immunisation', 'Hep B, adult', 'affirmed')]
    assert read('Hepatitis B 2018-01-05')[0] == [('condition', 'Hepatitis B', 'affirmed')]   # a disease name with no vaccine wording is not an immunisation
    assert read('Influenza, seasonal, injectable 10/02/2020')[0][0][0] == 'immunisation'   # an ambiguous date is still a date on the line


def test_a_printed_tag_never_creates_a_fact_or_changes_one():
    plain = 'PROBLEMS:\nEssential hypertension\nSomething unheard of\nAsthma'
    tagged = 'PROBLEMS:\nEssential hypertension (disorder)\nSomething unheard of (disorder)\nAsthma (disorder)'
    assert read(plain) == read(tagged)
    a = mentions.find(plain, NAMES, blocks.find_blocks(plain, NAMES.is_item))[0]
    b = mentions.find(tagged, NAMES, blocks.find_blocks(tagged, NAMES.is_item))[0]
    assert [r['confidence'] for r in a] == [0.85, 0.85] and [r['confidence'] for r in b] == [0.88, 0.88]
    for text in ('Essential hypertension 2019-04-02', 'Essential hypertension (disorder) 2019-04-02'):
        assert mentions.find(text, NAMES, [])[0][0]['confidence'] < 0.80          # the tag cannot move a fact out of review


def test_a_heading_that_contradicts_the_cue_sends_the_fact_to_review():
    spec = mentions.find('ALLERGIES:\nDiagnosed with asthma.', NAMES, blocks.find_blocks('ALLERGIES:\nDiagnosed with asthma.', NAMES.is_item))[0][0]
    assert spec['marks'] == ['section_conflict'] and spec['confidence'] < 0.80


def test_existing_medicine_facts_are_left_alone_and_only_flagged():
    text = 'Allergic to penicillin 500 MG oral tablet'
    found, _, flags = read(text, taken=[(text.index('penicillin'), len(text), 'medication')])
    assert found == [] and flags == {0: 'allergy_cue'}


def test_stage_3_builds_mention_facts_that_quote_their_page(monkeypatch):
    import s3_extract as S3
    monkeypatch.setattr(S3, '_NAMES', [NAMES])
    pages = [dict(page=1, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0, text='PROBLEM LIST\nAsthma (disorder)\nAllergic to latex.')]
    if not os.path.exists(S3.Units.__init__.__globals__['DEFAULT_TABLE']):
        return
    monkeypatch.delenv('EXTRACT_KINDS', raising=False)
    assert S3.kinds_on() == {k for k, on in S3.SWITCHES.items() if on}
    monkeypatch.setenv('EXTRACT_KINDS', 'condition,allergy')
    facts = S3.run('p', pages, [])
    assert [(f.kind, f.value['name'], f.source_text, f.section) for f in facts] == [
        ('condition', 'Asthma', 'Asthma (disorder)', 'problems'), ('allergy', 'latex', 'latex', 'problems')]
    assert len(S3.check_quotes('p', facts, pages)[0]) == 2
    monkeypatch.setenv('EXTRACT_KINDS', 'allergy')
    assert [f.kind for f in S3.run('p', pages, [])] == ['allergy']


def test_a_vaccine_entry_runs_to_the_end_of_its_line_or_cell():
    text = 'Influenza, seasonal, injectable, quadrivalent (split virus, 6+ months) 2020-10-02'
    assert read(text)[0] == [('immunisation', 'Influenza, seasonal, injectable, quadrivalent (split virus, 6+ months)', 'affirmed')]
    assert read('Hep B, adult formulation Zed completed 2020-10-02')[0] == [('immunisation', 'Hep B, adult formulation Zed', 'affirmed')]
    assert read('Hep B, adult was given in the left arm.')[0] == [('immunisation', 'Hep B, adult', 'affirmed')]          # a sentence, not an entry
    assert read('She received Hep B, adult and went home')[0] == [('immunisation', 'Hep B, adult', 'affirmed')]          # not at the start of the line
    row = 'Tetanus toxoid adsorbed Nurse Kay'
    assert read(row + ' 2020-10-02', breaks=[row.index('Nurse')])[0] == [('immunisation', 'Tetanus toxoid adsorbed', 'affirmed')]


def test_medication_is_two_kinds_for_the_rules():
    import s3_extract as S3
    from records import Fact
    mk = lambda method: Fact(fact_id='a', kind='medication', packet_id='p', doc_id='D1', page=1, span_start=0, span_end=1, source_text='x', value={}, extraction_method=method)
    assert S3.rule_kind(mk('medicine pattern (2 cues)')) == 'medication_strength' and S3.rule_kind(mk('mention: use cue')) == 'medication_prose'


def test_a_kind_below_its_precision_line_goes_to_review(monkeypatch):
    import s3_extract as S3
    import s7_review
    monkeypatch.setattr(S3, '_NAMES', [NAMES])
    monkeypatch.setattr(S3, 'REVIEW_ONLY', {'condition'})
    monkeypatch.delenv('EXTRACT_KINDS', raising=False)
    if not os.path.exists(S3.Units.__init__.__globals__['DEFAULT_TABLE']):
        return
    pages = [dict(page=1, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0, text='Diagnosed with asthma.')]
    facts = s7_review.triage('p', S3.run('p', pages, []), pages, pages)
    assert [(f.kind, f.status) for f in facts] == [('condition', 'review')]
