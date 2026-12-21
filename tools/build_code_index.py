"""Phase 2 Steps 2.6b and 2.6c: build the code lookup index from the Athena vocabulary download (read-only), outside the repository.

    python tools/build_code_index.py                      # reads the athena folder, writes athena_tables\\code_index.sqlite (both named in paths.json)

names(search, kind, rank, code, official):  rank 1 = official concept name, rank 2 = English synonym; live concepts only.
    condition    SNOMED concepts of domain Condition
    procedure    SNOMED concepts of domain Procedure
    vital        the LOINC codes of the FHIR Vital Signs profile (s4_code.VITALS), official names only
    drug_ingredient   RxNorm class Ingredient (allergies)
    drug_name         RxNorm names without a strength: Ingredient, Precise Ingredient, Multiple Ingredients, Brand Name
    drug_product      RxNorm drugs: clinical and branded drugs, their strength (Comp) and form concepts, quantified drugs, packs
    vaccine           CVX class CVX (the vaccine groups are left out)
    substance         SNOMED concepts of class Substance, any domain (allergies)
    lab               LOINC concepts of domain Measurement and class Lab Test; "%" and "#" stay in the search name; a synonym that is a
                      list of keywords (it has ";") is left out
brand(brand, code, official): the ingredients of each RxNorm brand name (Athena 'Brand name of'); code empty when it names none.
form_of(code, ingredient): the ingredient of each RxNorm precise ingredient, such as a salt (Athena 'Form of'). Added to an existing index
    without rebuilding it:  python tools/build_code_index.py --add-forms
combo(parts, form, brand, code, official): clinical and branded drugs of several ingredients, their parts read from the official name
    ("A 325 MG / B 10 MG Oral Tablet [Brand]"; a leading "24 HR" is dropped; packs and quantified drugs are left out).
    icd10             ICD10CM concepts, official names and English synonyms
icd10_derived(snomed, code, official): a SNOMED condition's ICD-10-CM code, only when exactly ONE ICD-10-CM code has 'Maps to' that concept
    and that code maps to nothing else (no second concept, no 'Maps to value'): a combination code would add a second illness.
product_form(code, form): the RxNorm dose form each drug product's name ends with ("Oral Tablet"; "pack" for a pack); none, no row.
versions(vocabulary, version): from VOCABULARY.csv.
Approved by the owner on 2026-12-12. Nothing is downloaded; the output is never committed and Athena is never copied.
"""
import collections
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import paths
import s4_code

ATHENA = os.environ.get('ATHENA_DIR', paths.get('athena'))
ENGLISH = '4180186'                                             # the OMOP concept id of the English language
DOMAIN_KIND = {'Condition': 'condition', 'Procedure': 'procedure'}
NAME_CLASSES = ('Ingredient', 'Precise Ingredient', 'Multiple Ingredients', 'Brand Name')
PRODUCT_CLASSES = ('Clinical Drug', 'Branded Drug', 'Clinical Drug Comp', 'Branded Drug Comp', 'Clinical Drug Form', 'Branded Drug Form',
                   'Quant Clinical Drug', 'Quant Branded Drug', 'Clinical Pack', 'Branded Pack')


def kinds_of(r):
    """The lists a concept belongs to (vital signs are handled apart)."""
    vocabulary, cls = r['vocabulary_id'], r['concept_class_id']
    if vocabulary == 'SNOMED':
        out = [DOMAIN_KIND[r['domain_id']]] if r['domain_id'] in DOMAIN_KIND else []
        return out + (['substance'] if cls == 'Substance' else [])
    if vocabulary == 'ICD10CM':
        return ['icd10']
    if vocabulary == 'LOINC':
        return ['lab'] if cls == 'Lab Test' and r['domain_id'] == 'Measurement' else []
    if vocabulary == 'RxNorm':
        if cls in NAME_CLASSES:
            return ['drug_name'] + (['drug_ingredient'] if cls == 'Ingredient' else [])
        return ['drug_product'] if cls in PRODUCT_CLASSES else []
    return ['vaccine'] if vocabulary == 'CVX' and cls == 'CVX' else []


PART = re.compile(r'^(.+?) (\d+(?:\.\d+)?) ([A-Z][A-Z/]*|%)$')
LAST_PART = re.compile(r'^(.+?) (\d+(?:\.\d+)?) ([A-Z][A-Z/]*|%) ([A-Za-z].*)$')


def combination_of(official):
    """(parts key, form, brand) of an RxNorm drug name with several ingredients, or None."""
    brand = re.search(r'\s*\[([^\]]*)\]$', official)
    body = re.sub(r'^\d+ HR ', '', official[:brand.start()] if brand else official)
    pieces = body.split(' / ')
    if len(pieces) < 2 or body.startswith('{'):
        return None
    last = LAST_PART.match(pieces[-1])
    firsts = [PART.match(x) for x in pieces[:-1]]
    if not last or not all(firsts):
        return None
    return s4_code.parts_key([m.group(1, 2, 3) for m in firsts] + [last.group(1, 2, 3)]), last.group(4), brand.group(1) if brand else ''


def form_of(official, dose_forms):
    """The longest RxNorm dose form the drug's name ends with (its brand left out), or None."""
    words = s4_code.normalise(re.sub(r'\s*\[[^\]]*\]$', '', official)).split()
    if words[-1:] == ['pack']:
        return 'pack'
    return next((' '.join(words[i:]) for i in range(len(words)) if ' '.join(words[i:]) in dose_forms), None)


def search_names(name, kinds, code, official, rank):
    """One row per kind for the search name; a lab's keeps "%" and "#"."""
    for kind in kinds:
        search = s4_code.normalise(name, '%#' if kind == 'lab' else '')
        if search:
            yield search, kind, rank, code, official


def rows(athena, name):
    with open(os.path.join(athena, name), encoding='utf-8') as f:
        head = f.readline().rstrip('\n').split('\t')
        for line in f:
            yield dict(zip(head, line.rstrip('\n').split('\t')))


def build(athena, out):
    if os.path.realpath(out).lower().startswith(os.path.realpath(ROOT).lower() + os.sep):
        sys.exit('STOPPED: the index must be written outside the repository')
    concepts, names = {}, set()                                 # concept_id -> (kinds, code, official)
    brands, ingredients = {}, {}                                # concept_id -> code / (code, official)
    precise = {}                                                # concept_id of a precise ingredient -> code
    combos, dose_forms, products = [], set(), []
    icd10, snomed_conditions = {}, {}                           # concept_id -> (code, official) / code
    for r in rows(athena, 'CONCEPT.csv'):
        if r['invalid_reason']:
            continue
        kinds = kinds_of(r)
        if r['vocabulary_id'] == 'RxNorm' and r['concept_class_id'] == 'Dose Form':
            dose_forms.add(s4_code.normalise(r['concept_name']))
        if 'icd10' in kinds:
            icd10[r['concept_id']] = (r['concept_code'], r['concept_name'])
        if 'condition' in kinds:
            snomed_conditions[r['concept_id']] = r['concept_code']
        if 'drug_product' in kinds:
            products.append((r['concept_code'], r['concept_name']))
        if r['vocabulary_id'] == 'RxNorm' and r['concept_class_id'] == 'Brand Name':
            brands[r['concept_id']] = r['concept_code']
        if r['vocabulary_id'] == 'RxNorm' and r['concept_class_id'] in ('Clinical Drug', 'Branded Drug') and ' / ' in r['concept_name']:
            read = combination_of(r['concept_name'])
            if read:
                combos.append(read + (r['concept_code'], r['concept_name']))
        if 'drug_ingredient' in kinds:
            ingredients[r['concept_id']] = (r['concept_code'], r['concept_name'])
        if r['vocabulary_id'] == 'RxNorm' and r['concept_class_id'] == 'Precise Ingredient':
            precise[r['concept_id']] = r['concept_code']
        if r['vocabulary_id'] == 'LOINC' and r['concept_code'] in s4_code.VITALS:
            kinds, synonyms = ['vital'], False                  # official name only
        else:
            synonyms = True
        if kinds and synonyms:
            concepts[r['concept_id']] = (kinds, r['concept_code'], r['concept_name'])
        names.update(search_names(r['concept_name'], kinds, r['concept_code'], r['concept_name'], 1))
    for r in rows(athena, 'CONCEPT_SYNONYM.csv'):
        found = concepts.get(r['concept_id'])
        if found and r['language_concept_id'] == ENGLISH:
            kinds, code, official = found
            text = r['concept_synonym_name']
            if not ('lab' in kinds and ';' in text):
                names.update(row for row in search_names(text, kinds, code, official, 2)
                             if row[0] != s4_code.normalise(official, '%#' if row[1] == 'lab' else ''))
    links, targets = set(), collections.defaultdict(set)        # targets: ICD-10-CM concept -> what it maps to
    forms_of = set()                                            # (precise ingredient's code, its ingredient's code)
    for r in rows(athena, 'CONCEPT_RELATIONSHIP.csv'):
        if r['invalid_reason']:
            continue
        if r['relationship_id'] == 'Brand name of' and r['concept_id_1'] in brands and r['concept_id_2'] in ingredients:
            links.add((brands[r['concept_id_1']],) + ingredients[r['concept_id_2']])
        elif r['relationship_id'] == 'Form of' and r['concept_id_1'] in precise and r['concept_id_2'] in ingredients:
            forms_of.add((precise[r['concept_id_1']], ingredients[r['concept_id_2']][0]))
        elif r['relationship_id'] in ('Maps to', 'Maps to value') and r['concept_id_1'] in icd10:
            targets[r['concept_id_1']].add((r['relationship_id'], r['concept_id_2']))
    linking = collections.defaultdict(set)                      # SNOMED condition concept -> the ICD-10-CM concepts that map to it
    for icd, to in targets.items():
        for relation, concept in to:
            if relation == 'Maps to' and concept in snomed_conditions:
                linking[concept].add(icd)
    derived = [(snomed_conditions[concept],) + icd10[min(found)] for concept, found in linking.items()
               if len(found) == 1 and targets[min(found)] == {('Maps to', concept)}]
    links |= {(code, None, None) for code in set(brands.values()) - {brand for brand, _, _ in links}}
    versions = {r['vocabulary_id']: r['vocabulary_version'] for r in rows(athena, 'VOCABULARY.csv')}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out + '.part'):
        os.remove(out + '.part')
    db = sqlite3.connect(out + '.part')
    with db:
        db.execute('CREATE TABLE names (search TEXT, kind TEXT, rank INTEGER, code TEXT, official TEXT)')
        db.executemany('INSERT INTO names VALUES (?, ?, ?, ?, ?)', sorted(names))
        db.execute('CREATE INDEX by_name ON names (search, kind)')
        db.execute('CREATE TABLE brand (brand TEXT, code TEXT, official TEXT)')
        db.executemany('INSERT INTO brand VALUES (?, ?, ?)', sorted(links, key=lambda x: (x[0], x[1] or '')))
        db.execute('CREATE TABLE form_of (code TEXT, ingredient TEXT)')
        db.executemany('INSERT INTO form_of VALUES (?, ?)', sorted(forms_of))
        db.execute('CREATE TABLE combo (parts TEXT, form TEXT, brand TEXT, code TEXT, official TEXT)')
        db.executemany('INSERT INTO combo VALUES (?, ?, ?, ?, ?)', sorted(combos))
        db.execute('CREATE INDEX by_parts ON combo (parts)')
        db.execute('CREATE TABLE icd10_derived (snomed TEXT PRIMARY KEY, code TEXT, official TEXT)')
        db.executemany('INSERT OR IGNORE INTO icd10_derived VALUES (?, ?, ?)', sorted(derived))
        db.execute('CREATE TABLE product_form (code TEXT PRIMARY KEY, form TEXT)')
        db.executemany('INSERT OR IGNORE INTO product_form VALUES (?, ?)',
                       [(code, form) for code, form in ((c, form_of(n, dose_forms)) for c, n in sorted(products)) if form])
        db.execute('CREATE TABLE versions (vocabulary TEXT, version TEXT)')
        db.executemany('INSERT INTO versions VALUES (?, ?)', sorted((k, versions[k]) for k in ('SNOMED', 'LOINC', 'RxNorm', 'CVX', 'ICD10CM') if k in versions))
    db.close()
    os.replace(out + '.part', out)
    return {(kind, rank): n for (kind, rank), n in sorted(collections.Counter((x[1], x[2]) for x in names).items())}


def add_forms(athena, out):
    """Add (or replace) the form_of table of an index that is already built; nothing else in it changes. -> number of rows."""
    precise, ingredients = {}, {}
    for r in rows(athena, 'CONCEPT.csv'):
        if r['invalid_reason'] or r['vocabulary_id'] != 'RxNorm':
            continue
        if r['concept_class_id'] == 'Precise Ingredient':
            precise[r['concept_id']] = r['concept_code']
        elif r['concept_class_id'] == 'Ingredient':
            ingredients[r['concept_id']] = r['concept_code']
    found = {(precise[r['concept_id_1']], ingredients[r['concept_id_2']]) for r in rows(athena, 'CONCEPT_RELATIONSHIP.csv')
             if not r['invalid_reason'] and r['relationship_id'] == 'Form of' and r['concept_id_1'] in precise and r['concept_id_2'] in ingredients}
    db = sqlite3.connect(out)
    with db:
        db.execute('DROP TABLE IF EXISTS form_of')
        db.execute('CREATE TABLE form_of (code TEXT, ingredient TEXT)')
        db.executemany('INSERT INTO form_of VALUES (?, ?)', sorted(found))
    db.close()
    return len(found)


if __name__ == '__main__':
    if sys.argv[1:] == ['--add-forms']:
        sys.exit(print(f'{add_forms(ATHENA, s4_code.INDEX)} precise ingredients linked to their ingredient in {s4_code.INDEX}'))
    counts = build(ATHENA, s4_code.INDEX)
    print(f'{s4_code.INDEX}: {os.path.getsize(s4_code.INDEX) / 1e6:.0f} MB; names by (kind, rank): {counts}')
