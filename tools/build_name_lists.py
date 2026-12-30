"""Phase 2 Step 2.5e; changed in Phase 4 item 1, change 1 (A2): build the clinical name lists from the Athena vocabulary download (read-only), outside the repository.

    python tools/build_name_lists.py                     # reads athena\\CONCEPT.csv, writes athena_tables\\clinical_names.json (folders named in paths.json)

The lists are generated here, never committed (the output folder is outside the repository). Tests run without them.
Lists (names only, normalised: lowercase, letters and digits, single spaces):
    condition    valid SNOMED concepts of class Disorder or Clinical Finding (SNOMED's own type; the OMOP domains Race and Gender are left out because they are not
                 conditions), plus every concept of OMOP domain Condition (the earlier rule is kept, so a list only grows)
    procedure    valid SNOMED concepts of class Procedure (any OMOP domain), plus every concept of domain Procedure (earlier rule kept)
    condition_observation   the part of `condition` whose every SNOMED home is a Clinical Finding filed by OMOP under domain Observation (not Disorder, not Condition or
                 Measurement). A fact made from such a name carries the mark 'observation_finding' and its review reason (A2, owner 2026-12-23): these are the findings
                 that include social, administrative and functional ones, which structure alone cannot tell from clinical ones.
    substance    SNOMED concepts of class Substance or Organism in domain Observation (allergy objects: foods, mites, latex ...)
    vaccine      CVX
    ingredient   RxNorm class Ingredient
Why by class: the SNOMED class is a property of the concept in the international release; the OMOP domain is an analytics choice that moves 25,538 findings
and disorders and 21,666 procedures out of the lists (docs/phase4_item1_name_list_design.md). Class Context-dependent ("history of ..."), Event,
Morphologic abnormality and Observable entity stay out. Invalid (retired) concepts are left out. Approved by the owner on 2026-12-12 and, for the class rule and A2, on 2026-12-23.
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


CONDITION_CLASSES = ('Disorder', 'Clinical Finding')
LEFT_OUT_DOMAINS = ('Race', 'Gender')


def which_list(row):
    """The list a concept row belongs to ('condition', 'procedure', 'substance', 'vaccine', 'ingredient') or None. A retired concept is never listed."""
    if row.get('invalid_reason'):
        return None
    vocab, domain, cls = row['vocabulary_id'], row['domain_id'], row['concept_class_id']
    if vocab == 'SNOMED':
        if cls == 'Procedure':
            return 'procedure'
        if cls in CONDITION_CLASSES and domain not in LEFT_OUT_DOMAINS:
            return 'condition'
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


def clinical_home(row):
    """Is this condition concept a clinical condition by SNOMED or OMOP's own judgement (class Disorder, or domain Condition or Measurement)?"""
    return row['concept_class_id'] == 'Disorder' or row['domain_id'] in ('Condition', 'Measurement')


class ListBuilder:
    """Collects concept rows (CONCEPT.csv rows, as dicts) and gives the lists."""

    def __init__(self):
        self.sets = {k: set() for k in ('condition', 'procedure', 'substance', 'vaccine', 'ingredient')}
        self.clinical, self.observation = set(), set()

    def add(self, row):
        key = which_list(row)
        if not key:
            return
        name = normalise(row['concept_name'])
        if not name:
            return
        self.sets[key].add(name)
        if key == 'condition':
            (self.clinical if clinical_home(row) else self.observation).add(name)

    def lists(self):
        out = {k: set(v) for k, v in self.sets.items()}
        out['condition_observation'] = self.observation - self.clinical
        return out


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.abspath(OUT).lower().startswith(root.lower()):
        sys.exit('STOPPED: the lists must be written outside the repository')
    builder = ListBuilder()
    with open(os.path.join(ATHENA, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            builder.add(row)
    lists = builder.lists()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(dict(source='OHDSI Athena vocabulary download (CONCEPT.csv): SNOMED CT (classes Disorder, Clinical Finding and Procedure, and domains Condition and Procedure; classes Substance and Organism), CVX, '
                              'RxNorm ingredients. Licensed terminology: kept outside the repository, never committed.',
                       built=datetime.date.today().isoformat(), lists={k: sorted(v) for k, v in lists.items()}), f)
    print({k: len(v) for k, v in lists.items()}, f'-> {round(os.path.getsize(OUT) / 2 ** 20, 1)} MB')


if __name__ == '__main__':
    main()
