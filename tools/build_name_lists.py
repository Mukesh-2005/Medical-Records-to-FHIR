"""Phase 2 Step 2.5e: build the clinical name lists from the Athena vocabulary download (read-only), outside the repository.

    python tools/build_name_lists.py                     # reads athena\\CONCEPT.csv, writes athena_tables\\clinical_names.json (folders named in paths.json)

Lists (names only, normalised: lowercase, letters and digits, single spaces):
    condition    SNOMED concepts of domain Condition
    procedure    SNOMED concepts of domain Procedure (measurement-type procedures sit in another domain and are left out on purpose)
    substance    SNOMED concepts of class Substance or Organism in domain Observation (allergy objects: foods, mites, latex ...)
    vaccine      CVX
    ingredient   RxNorm class Ingredient
Invalid (retired) concepts are left out. Approved by the owner on 2026-12-12; the output is never committed and Athena is never copied.
"""
import csv
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import paths

ATHENA = os.environ.get('ATHENA_DIR', paths.get('athena'))
OUT = os.environ.get('NAME_LISTS', os.path.join(paths.get('athena_tables'), 'clinical_names.json'))


def normalise(name):
    return ' '.join(re.findall(r'[a-z0-9]+', name.lower()))


def which_list(row):
    vocab, domain, cls = row['vocabulary_id'], row['domain_id'], row['concept_class_id']
    if vocab == 'SNOMED':
        if domain == 'Condition':
            return 'condition'
        if domain == 'Procedure':
            return 'procedure'
        if domain == 'Observation' and cls in ('Substance', 'Organism'):
            return 'substance'
    if vocab == 'CVX':
        return 'vaccine'
    if vocab == 'RxNorm' and cls == 'Ingredient':
        return 'ingredient'
    return None


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.abspath(OUT).lower().startswith(root.lower()):
        sys.exit('STOPPED: the lists must be written outside the repository')
    lists = {k: set() for k in ('condition', 'procedure', 'substance', 'vaccine', 'ingredient')}
    with open(os.path.join(ATHENA, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row['invalid_reason']:
                continue
            key = which_list(row)
            if key:
                name = normalise(row['concept_name'])
                if name:
                    lists[key].add(name)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(dict(source='OHDSI Athena vocabulary download (CONCEPT.csv): SNOMED CT (domains Condition and Procedure; classes Substance and Organism), CVX, '
                              'RxNorm ingredients. Licensed terminology: kept outside the repository, never committed.',
                       built=datetime.date.today().isoformat(), lists={k: sorted(v) for k, v in lists.items()}), f)
    print({k: len(v) for k, v in lists.items()}, f'-> {round(os.path.getsize(OUT) / 2 ** 20, 1)} MB')


if __name__ == '__main__':
    main()
