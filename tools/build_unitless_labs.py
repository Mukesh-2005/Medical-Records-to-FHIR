"""Step 2.7c row fix: which lab tests print NO unit? From the official LOINC list in Athena (read-only), written outside the repository.

    python tools/build_unitless_labs.py                   # reads the athena folder, writes athena_tables\\unitless_labs.json (paths.json)

LOINC states a PROPERTY for every lab test ('Has property'). Tests whose property is a ratio of like quantities, a relative time (INR),
a specific gravity or a pH (log molar concentration) are printed as a bare number. The file holds:
  unitless  the names (official, English synonyms, and the analyte before " in " / " of " / " [") that belong ONLY to such tests;
            a name that is also the name of a test with another property is left out ("Prothrombin time" has seconds).
  analytes  the analyte names of ALL live LOINC lab tests (the part before " in " / " of " / " ["), to tell a test name from other words.
Nothing is downloaded; the output is never committed and Athena is never copied.
"""
import collections
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]
import paths
import s4_code
from build_code_index import ATHENA, ENGLISH, kinds_of, rows

OUT = os.environ.get('UNITLESS_TABLE', os.path.join(paths.get('athena_tables'), 'unitless_labs.json'))
UNITLESS_PROPERTIES = ('Ratio', 'Relative Ratio', 'Number Ratio', 'Time Ratio', 'Relative time', 'Specific gravity', 'Log molar concentration',
                       'Multiple of the median')
STEM = re.compile(r'\s+(?:in|of)\s|\s*\[')


def stem(name):
    return s4_code.normalise(STEM.split(name, 1)[0], '%#')


def build(athena, out):
    if os.path.realpath(out).lower().startswith(os.path.realpath(ROOT).lower() + os.sep):
        sys.exit('STOPPED: the table must be written outside the repository')
    labs, properties = {}, {}
    for r in rows(athena, 'CONCEPT.csv'):
        if r['invalid_reason'] or r['vocabulary_id'] != 'LOINC':
            continue
        if r['concept_class_id'] == 'LOINC Property':
            properties[r['concept_id']] = r['concept_name']
        elif kinds_of(r):
            labs[r['concept_id']] = r['concept_name']
    has = collections.defaultdict(set)
    for r in rows(athena, 'CONCEPT_RELATIONSHIP.csv'):
        if r['relationship_id'] == 'Has property' and not r['invalid_reason'] and r['concept_id_1'] in labs and r['concept_id_2'] in properties:
            has[r['concept_id_1']].add(properties[r['concept_id_2']])
    names = collections.defaultdict(set)                        # name -> the properties of the tests it names
    def add(text, concept):
        for name in {s4_code.normalise(text, '%#'), stem(text)}:
            if name:
                names[name] |= has.get(concept, {'?'})
    for concept, official in labs.items():
        add(official, concept)
    for r in rows(athena, 'CONCEPT_SYNONYM.csv'):
        if r['concept_id'] in labs and r['language_concept_id'] == ENGLISH and ';' not in r['concept_synonym_name']:
            add(r['concept_synonym_name'], r['concept_id'])
    unitless = sorted(n for n, props in names.items() if props and props <= set(UNITLESS_PROPERTIES))
    analytes = sorted({stem(n) for n in labs.values()} - {''})
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(dict(properties=list(UNITLESS_PROPERTIES), unitless=unitless, analytes=analytes), f)
    return len(unitless), len(analytes)


if __name__ == '__main__':
    a, b = build(ATHENA, OUT)
    print(f'{OUT}: {a} unit-less names, {b} analyte names')
