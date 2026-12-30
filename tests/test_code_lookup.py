"""Step 2.6b: the exact lookup, on a tiny made-up vocabulary."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import build_code_index
import s4_code
import score_codes as SC
from extractor import medicines
from records import Fact

CONCEPT = ['concept_id concept_name domain_id vocabulary_id concept_class_id concept_code invalid_reason',
           '1|Zed fever|Condition|SNOMED|Disorder|100|', '2|Zed rash|Condition|SNOMED|Disorder|200|', '3|Old zed|Condition|SNOMED|Disorder|300|D',
           '4|Red zed|Condition|SNOMED|Disorder|400|', '5|Blue zed|Condition|SNOMED|Disorder|500|', '6|Zed repair|Procedure|SNOMED|Procedure|600|',
           '7|Heart rate|Measurement|LOINC|Clinical Observation|8867-4|', '8|Body temperature|Measurement|LOINC|Clinical Observation|8310-5|',
           '10|zedol|Drug|RxNorm|Ingredient|R1|', '11|zedol 5 MG|Drug|RxNorm|Clinical Drug Comp|R2|', '12|zedol 5 MG Oral Tablet|Drug|RxNorm|Clinical Drug|R3|',
           '13|Zedex|Drug|RxNorm|Brand Name|R4|', '14|zed pollen vaccine|Drug|CVX|CVX|V1|', '15|Zed group|Drug|CVX|Vaccine Group|V9|',
           '16|Zed dust|Observation|SNOMED|Substance|900|', '17|zedol|Drug|SNOMED|Substance|901|',
           '18|abol|Drug|RxNorm|Ingredient|R8|', '19|abol / zedol|Drug|RxNorm|Multiple Ingredients|R9|', '20|Comboz|Drug|RxNorm|Brand Name|R20|',
           '21|cetol|Drug|RxNorm|Ingredient|R21|', '22|Lonez|Drug|RxNorm|Brand Name|R22|', '23|abol 2 MG / zedol 5 MG Oral Tablet|Drug|RxNorm|Clinical Drug|R23|',
           '24|abol 2 MG / zedol 5 MG Oral Tablet [Comboz]|Drug|RxNorm|Branded Drug|R24|', '25|abol 9 MG / zedol 9 MG Oral Tablet|Drug|RxNorm|Clinical Drug|R25|',
           '26|abol 9 MG / zedol 9 MG Oral Capsule|Drug|RxNorm|Clinical Drug|R26|',
           '30|Oral Tablet|Drug|RxNorm|Dose Form|F1|', '31|Oral Capsule|Drug|RxNorm|Dose Form|F2|',
           '40|Zedin [Mass/volume] in Serum|Measurement|LOINC|Lab Test|L40|', '41|Zedin [Moles/volume] in Serum|Measurement|LOINC|Lab Test|L41|',
           '42|Zedcytes/100 cells in Blood|Measurement|LOINC|Lab Test|L42|', '43|Zedcytes [#/volume] in Blood|Measurement|LOINC|Lab Test|L43|',
           '50|Zed fever, unspecified|Condition|ICD10CM|4-char billing code|Z10|', '51|Zed rash of zed|Condition|ICD10CM|4-char billing code|Z20|',
           '52|Zed rash, other|Condition|ICD10CM|4-char billing code|Z21|', '53|Red zed with blue zed|Condition|ICD10CM|4-char billing code|Z40|',
           '54|Zed itch|Condition|ICD10CM|4-char billing code|Z90|',
           '60|Hemoglobin [Mass/volume] in Blood|Measurement|LOINC|Lab Test|L60|']
RELATION = ['concept_id_1 concept_id_2 relationship_id invalid_reason', '13|10|Brand name of|', '20|10|Brand name of|', '20|18|Brand name of|',
            '22|10|Brand name of|', '22|21|Brand name of|', '50|1|Maps to|', '51|2|Maps to|', '52|2|Maps to|', '53|4|Maps to|', '53|5|Maps to|']
SYNONYM = ['concept_id concept_synonym_name language_concept_id',
           '1|Zed ague (disorder)|4180186', '1|Zed rash|4180186', '4|Shared zed|4180186', '5|Shared zed|4180186', '1|Fievre zed|4180190',
           '40|Zedin, Blood|4180186', '41|Zedin, Blood|4180186', '40|Zedin; keyword; list|4180186', '42|Zedcytes % Bld|4180186', '43|Zedcytes # Bld|4180186', '60|zed blood pigment|4180186']
VOCABULARY = ['vocabulary_id vocabulary_version', 'SNOMED|S-1', 'LOINC|L-1', 'RxNorm|R-1', 'CVX|C-1', 'ICD10CM|I-1']


@pytest.fixture(scope='module')
def index(tmp_path_factory):
    folder = tmp_path_factory.mktemp('athena')
    for name, lines in (('CONCEPT.csv', CONCEPT), ('CONCEPT_SYNONYM.csv', SYNONYM), ('CONCEPT_RELATIONSHIP.csv', RELATION), ('VOCABULARY.csv', VOCABULARY)):
        text = [lines[0].replace(' ', '\t')] + [line.replace('|', '\t') for line in lines[1:]]
        (folder / name).write_text('\n'.join(text) + '\n', encoding='utf-8')
    out = str(tmp_path_factory.mktemp('tables') / 'index.sqlite')
    build_code_index.build(str(folder), out)
    return out


def coded(index, kind, name, quote='x', **parts):
    f = Fact(fact_id='1', kind=kind, packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text=quote, value=dict(name=name, **parts))
    s4_code.run([f], index)
    return f.code_system, f.code, f.mapping_method, f.code_candidates


def test_official_name_wins_over_a_synonym_and_the_tag_and_punctuation_do_not_matter(index):
    assert coded(index, 'condition', 'ZED, rash') == ('SNOMED', '200', 'official_name', [])
    assert coded(index, 'condition', 'Zed  fever (disorder)') == ('SNOMED', '100', 'official_name', [])
    assert coded(index, 'condition', 'zed ague') == ('SNOMED', '100', 'synonym', [])


def test_several_codes_stay_unmapped_with_candidates(index):
    assert coded(index, 'condition', 'shared zed') == (None, None, 'unmapped', ['400', '500'])


def test_no_guessing(index):
    for name in ('zed fevr', 'ZF', 'old zed', 'fievre zed', 'zed repair', ''):      # misspelt, abbreviated, retired, other language, other domain
        assert coded(index, 'condition', name)[:3] == (None, None, 'unmapped'), name
    assert coded(index, 'procedure', 'zed repair')[:2] == ('SNOMED', '600')
    assert coded(index, 'medication', 'zed fever')[:2] == (None, None)        # a condition's name is not a medicine


def test_vital_signs_come_from_the_profile(index):
    assert coded(index, 'vital', 'Pulse')[:3] == ('LOINC', '8867-4', 'vital_profile')
    assert coded(index, 'vital', 'Temp')[:2] == ('LOINC', '8310-5')
    assert coded(index, 'vital', 'length')[:2] == (None, None)
    assert coded(index, 'lab', 'heart rate')[:2] == (None, None)


def test_a_medicine_is_only_as_specific_as_printed(index):
    dose = dict(strength_value='5', strength_unit='mg')
    assert coded(index, 'medication', 'Zedol', dose_form='tablets', route='PO', **dose)[:3] == ('RxNorm', 'R3', 'parts_strength_form')
    assert coded(index, 'medication', 'Zedol', dose_form='tablet', route=None, **dose)[:3] == ('RxNorm', 'R2', 'parts_strength')      # no route is assumed
    assert coded(index, 'medication', 'Zedol', strength_value='7', strength_unit='mg')[:3] == ('RxNorm', 'R1', 'name_only')
    assert coded(index, 'medication', 'Zedol')[:3] == ('RxNorm', 'R1', 'official_name')
    assert coded(index, 'medication', 'Zedex')[:3] == ('RxNorm', 'R1', 'brand_ingredient')                                             # "else ingredient"
    assert coded(index, 'medication', 'Comboz')[:3] == ('RxNorm', 'R9', 'brand_ingredient')                                            # both ingredients
    assert coded(index, 'medication', 'Lonez') == (None, None, 'unmapped', ['R1', 'R21'])                                               # never one of the two
    assert coded(index, 'medication', 'Zedol', quote='zedol 5 MG oral tablet')[:3] == ('RxNorm', 'R3', 'official_name')
    assert coded(index, 'medication', 'Zedoll', **dose)[:2] == (None, None)


def product(index, line):
    """A printed line through the reader and the lookup."""
    rows = medicines.rows_on_line(line)
    assert len(rows) == 1 and rows[0].get('components'), (line, rows)
    r = rows[0]
    value = {k: r[k] for k in ('name', 'strength_value', 'strength_unit', 'dose_form', 'route', 'components', 'brand', 'separator')}
    f = Fact(fact_id='1', kind='medication', packet_id='p', doc_id='D', page=1, span_start=r['start'], span_end=r['end'],
             source_text=line[r['start']:r['end']], value=value)
    s4_code.run([f], index)
    return f.code, f.code_candidates


def test_a_two_drug_product_is_one_medicine_and_takes_one_code(index):
    assert product(index, 'Abol 2 MG / Zedol 5 MG Oral Tablet') == ('R23', [])
    assert product(index, 'Zedol 5 MG / abol 2 MG oral tablet daily') == ('R23', [])          # the order on the page does not matter
    assert product(index, 'zedol 5 mg + abol 2 mg PO daily') == ('R23', [])                   # "+" too; an oral route picks an oral form
    assert product(index, 'abol (Comboz) 2 MG / zedol 5 MG oral tablet') == ('R24', [])       # the printed brand picks the brand's product
    assert product(index, 'abol (Otherbrand) 2 MG / zedol 5 MG oral tablet') == (None, [])
    assert product(index, 'abol 2 MG / zedol 5 MG IV daily') == (None, [])                    # an oral product for a drug given into a vein
    assert product(index, 'abol 9 MG / zedol 9 MG oral') == (None, ['R25', 'R26'])            # two fit: none assigned
    assert product(index, 'abol 2 MG / zedol 7 MG oral tablet') == (None, [])                 # no such strength: never one of the drugs


def test_what_is_not_read_as_a_product():
    read = lambda line: [(r['name'], bool(r.get('components'))) for r in medicines.rows_on_line(line)]
    assert read('zedol 5 MG / abol 2 MG oral 5 MG / PO once daily') == [('zedol / abol', True)]                  # a table's dose column is no third drug
    assert read('zedol 5 MG/ML / abol 2 MG/ML / cetol 1 MG/ML Oral Solution') == [('zedol / abol / cetol', True)]  # three drugs stay three
    assert not any(p for _, p in read('zedol 5 MG / abol 2 MG / cetol oral tablet'))                            # cut off: the third has no strength
    assert not any(p for _, p in read('/ zedol 5 MG / abol 2 MG oral tablet'))                                  # cut off at the start
    assert not any(p for _, p in read('zedol 5 MG / abol 2 MG'))                                                # no form, route or frequency
    assert not any(p for _, p in read('zedol 80 mg/dL abol 9 mg daily'))                                        # lab-like units are no joined pair
    assert read('zedol 5 mg tablet daily') == [('zedol', False)] and read('zedol 5 mg and abol 2 mg oral tablet') == [('zedol', False), ('abol', False)]


def test_a_dose_form_the_line_does_not_show_is_marked(index):
    def marked(quote, name='zedol', **parts):
        f = Fact(fact_id='1', kind='medication', packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text=quote,
                 value=dict(name=name, strength_value='5', strength_unit='mg', **parts))
        s4_code.run([f], index)
        s4_code.run([f], index)                                                      # a second run does not mark twice
        return f.code, f.marks

    assert marked('zedol 5 MG Oral Tablet', dose_form='oral tablet') == ('R3', [])
    assert marked('zedol 5 MG tab PO daily', dose_form='tab', route='PO') == ('R3', [])          # "PO" shows oral, "tab" shows tablet
    assert marked('zedol 5 MG tablet daily', dose_form='tablet') == ('R2', [])                   # no oral printed: the code without a form
    assert marked('zedol 5 MG daily') == ('R2', [])
    assert marked('zedol 5 MG / abol 2 MG oral', name='zedol / abol', route='oral', separator='/',       # the "Tablet" wrapped away
                  components=[dict(name='zedol', strength_value='5', strength_unit='MG'),
                              dict(name='abol', strength_value='2', strength_unit='MG')]) == ('R23', ['form_inferred'])


def test_icd10_is_derived_only_from_a_one_to_one_link(index):
    def both(name):
        f = Fact(fact_id='1', kind='condition', packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text='x', value=dict(name=name))
        s4_code.run([f], index)
        return f.code_system, f.code, f.icd10, f.icd10_method

    assert both('Zed fever') == ('SNOMED', '100', 'Z10', 'derived, unverified')
    assert both('Zed rash') == ('SNOMED', '200', None, None)                          # two ICD-10 codes map to it
    assert both('Red zed') == ('SNOMED', '400', None, None)                           # its ICD-10 code also means a second illness
    assert both('Zed itch') == ('ICD10CM', 'Z90', None, None)                         # no SNOMED name: the exact ICD-10 name is a match
    assert both('Zed rash of zed')[:2] == ('ICD10CM', 'Z20')
    assert both('zed nothing') == (None, None, None, None)
    assert coded(index, 'procedure', 'zed repair')[:2] == ('SNOMED', '600')


def test_a_lab_takes_a_loinc_name_and_the_unit_can_only_reject(index):
    lab = lambda name, unit=None: coded(index, 'lab', name, unit_ucum=unit)[1:]
    assert lab('Zedin [Mass/volume] in Serum', 'mg/dL') == ('L40', 'official_name', [])
    assert lab('Zedin [Mass/volume] in Serum', 'mmol/L') == (None, 'unmapped', [])            # the unit contradicts the name: rejected
    assert lab('Zedin [Mass/volume] in Serum') == ('L40', 'official_name', [])                # no unit rejects nothing
    assert lab('zedin, blood') == (None, 'unmapped', ['L40', 'L41'])
    assert lab('zedin, blood', 'mmol/L') == ('L41', 'synonym', [])                            # the unit rejected the other one
    assert lab('zedin', 'mg/dL') == (None, 'unmapped', [])                                    # a bare name: the specimen is not guessed
    assert lab('Zedcytes % Bld', '%') == ('L42', 'synonym', [])                               # "%" and "#" are part of the name
    assert lab('Zedcytes # Bld', '10*3/uL') == ('L43', 'synonym', [])
    assert lab('Zedcytes Bld') == (None, 'unmapped', [])


def test_a_code_from_a_method_below_the_line_or_never_measured_is_only_a_suggestion(monkeypatch):
    monkeypatch.setenv('CHANGE7_SCAN', '0')      # this test is about another reason; a scanned lab is otherwise never accepted (test_scanned_labs.py)
    monkeypatch.setenv('CHANGE7_B', '0')         # its made-up lab has no value read (test_lab_checks.py covers check B)
    import s7_review
    page = 'Zedin 5 mg/dL'
    def judged(kind, method):
        f = Fact(fact_id='1', kind=kind, packet_id='p', doc_id='D', page=1, span_start=0, span_end=len(page), source_text=page, value={},
                 extraction_method='row', extraction_confidence=0.9, code_system='LOINC', code='L1', mapping_method=method, mapping_confidence=0.9)
        s7_review.triage('p', [f], [dict(page=1, doc_id='D', text=page)])
        return f.status, SC.status_of(f)

    assert judged('lab', 'synonym') == ('review', 'suggestion')
    assert judged('lab', 'official_name') == ('accepted', 'accepted')
    assert judged('procedure', 'synonym') == ('accepted', 'accepted')
    assert judged('condition', 'official_name') == ('review', 'suggestion')       # below the line on one set
    assert judged('medication', 'parts_strength') == ('review', 'suggestion')     # never measured


def test_a_value_is_converted_only_for_the_listed_substance_in_blood():
    say = lambda v, u, name: (s4_code.converted(v, u, name) or {}).get('value')
    assert say('5.5', 'mmol/L', 'Glucose [Moles/volume] in Serum or Plasma') == '99.1'
    assert say('88.4', 'umol/L', 'Creatinine [Moles/volume] in Blood') == '1.00'
    assert say('5.0', 'mmol/L', 'Cholesterol in HDL [Moles/volume] in Serum or Plasma') == '193'
    assert say('140', 'mmol/L', 'Sodium [Moles/volume] in Serum or Plasma') == '140'                # exact: nothing rounded or added
    assert say('135', 'g/L', 'Hemoglobin [Mass/volume] in Blood') == '13.5'
    assert s4_code.converted('6', 'mmol/L', 'Urea [Moles/volume] in Serum or Plasma') == dict(value='16.8', unit='mg/dL', factor='2.8014', substance='Urea nitrogen')
    assert say('5.5', 'mmol/L', 'Glucose [Moles/volume] in Urine') is None                          # not blood
    assert say('99', 'mg/dL', 'Glucose [Mass/volume] in Blood') is None                             # already in the usual unit
    assert say('5.5', 'mmol/L', 'Lactate [Moles/volume] in Blood') is None                          # not listed
    assert say('text', 'mmol/L', 'Glucose [Moles/volume] in Blood') is None


def test_the_printed_value_stays_and_a_suggested_code_converts_nothing(index):
    def value(name):
        f = Fact(fact_id='1', kind='lab', packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text='x',
                 value=dict(name=name, value='135', unit_ucum='g/L', converted='old'))
        s4_code.run([f], index)
        return f.value['value'], f.value.get('converted')

    assert value('Hemoglobin [Mass/volume] in Blood')[0] == '135' and value('Hemoglobin [Mass/volume] in Blood')[1]['value'] == '13.5'
    assert value('zed blood pigment') == ('135', None)                                              # found by a synonym: no conversion


def test_what_a_unit_and_a_name_measure():
    kinds = [s4_code.unit_kind(u) for u in ('g/dL', 'ng/mL', 'meq/L', 'mmol/L', '10*3/uL', '/uL', 'U/L', 'u[IU]/mL', '%', 'fL', 'mm[Hg]', None)]
    assert kinds == ['mass', 'mass', 'moles', 'moles', 'count', 'count', 'units', 'units', 'fraction', None, None, None]
    assert s4_code.property_kind('A [Volume Fraction] of B') == 'fraction' and s4_code.property_kind('A [Presence] in B') is None
    assert not s4_code.unit_rejects('mg/dL', 'A [Presence] in B') and s4_code.unit_rejects('%', 'A [Mass/volume] in B')


def test_half_of_a_two_drug_product_is_not_coded(index):
    whole = 'abol 2 MG / zedol 5 MG Oral Tablet'
    assert coded(index, 'medication', 'zedol', quote=whole, strength_value='5', strength_unit='mg')[:2] == ('RxNorm', 'R23')      # the product itself
    for quote, name in (('zedol 5 MG / mystery 2 MG', 'zedol'), ('mystery 2 MG / zedol 5 MG', 'zedol'), ('zedol / abol', 'abol')):
        assert coded(index, 'medication', name, quote=quote, strength_value='5', strength_unit='mg')[:2] == (None, None), quote
    f = Fact(fact_id='1', kind='medication', packet_id='p', doc_id='D', page=1, span_start=0, span_end=1, source_text='zedol 5 MG', value=dict(name='zedol'),
             marks=['combination'])
    assert s4_code.run([f], index)[0].code is None                                                                                  # the page's mark


def test_the_guard_reads_the_page_around_the_name():
    drug = {'zedol', 'abol'}.__contains__
    def joined(text, name='zedol'):
        at = text.index(name)
        return medicines.joined_to_another_drug(text, at, at + len(name), drug)
    for text in ('zedol 250 MG / Mystery 125 MG Oral Tab', 'zedol 250 MG /\nabol', 'Qqq 325 MG / zedol 10 MG', 'abol / zedol', 'zedol (Brandy) 325 MG / Other Salt 10 MG', 'zedol 5 mg + abol', 'abol 2 mg + zedol'):
        assert joined(text), text
    for text in ('zedol 325 MG/5 ML', 'zedol 3+ daily', 'zedol 10 MG/ML injection', 'zedol 500 mg/day', 'zedol 5 mg PO/IV', 'zedol 5 mg daily', 'BP 120/80 zedol 5 mg'):
        assert not joined(text), text


def test_wrong_codes_are_told_apart(tmp_path):
    a = SC.Athena()
    a.ids = {('RxNorm', 'ing'): {'1'}, ('RxNorm', 'drug'): {'2'}, ('RxNorm', 'combo'): {'3'}, ('RxNorm', 'else'): {'4'}}
    a.names = {('RxNorm', 'ing'): 'x', ('RxNorm', 'drug'): 'x 5 MG Oral Tablet', ('RxNorm', 'combo'): 'x 5 MG / y 1 MG', ('RxNorm', 'else'): 'z'}
    a.load = lambda pairs: None
    a.rows = lambda name: [dict(ancestor_concept_id='1', descendant_concept_id=d) for d in ('2', '3')]
    g = lambda code: [['RxNorm', code]]
    assert SC.directions([(('RxNorm', 'ing'), g('drug')), (('RxNorm', 'drug'), g('ing')), (('RxNorm', 'ing'), g('combo')), (('RxNorm', 'else'), g('drug'))], a) == [
        'page wording broader than the source', 'narrower than the source', 'one drug of a two-drug product', 'other']


def test_vaccines_and_allergies(index):
    assert coded(index, 'immunisation', 'Zed pollen vaccine')[:2] == ('CVX', 'V1')
    assert coded(index, 'immunisation', 'Zed group')[:2] == (None, None)
    assert coded(index, 'allergy', 'zedol')[:2] == ('RxNorm', 'R1')                     # the ingredient before the substance
    assert coded(index, 'allergy', 'zed dust')[:2] == ('SNOMED', '900')
    assert coded(index, 'allergy', 'Zedex')[:2] == (None, None)                         # a brand is not an ingredient


def test_a_missing_index_stops_loudly(tmp_path):
    with pytest.raises(FileNotFoundError):
        s4_code.run([], str(tmp_path / 'none.sqlite'))
