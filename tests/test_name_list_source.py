"""Phase 4 item 1, change 1: the name lists are not hand-made.

1. (always runs) The build script holds no word list of its own: the only string constants in `which_list`, `clinical_home` and `ListBuilder` are Athena column names and
   Athena vocabulary, class and domain labels. The code that decides what goes in a list has no clinical term in it.
2. (runs when the Athena download and the built lists are on this machine; skipped otherwise, so the suite still runs without them) Every name in every list of
   `clinical_names.json` comes from a valid Athena CONCEPT row of the approved kind: condition = SNOMED class Disorder or Clinical Finding (not domain Race or Gender) or
   domain Condition; procedure = SNOMED class Procedure or domain Procedure; condition_observation = a subset of condition whose rows are all Clinical Finding / Observation;
   substance, vaccine and ingredient as in the script. And the reverse: the lists hold every such name (nothing was added or left out by hand)."""
import ast
import csv
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'tools'))
sys.path.insert(0, os.path.join(HERE, 'src'))
import build_name_lists as B

ALLOWED_WORDS = {'concept_name', 'concept_class_id', 'domain_id', 'vocabulary_id', 'invalid_reason', 'SNOMED', 'CVX', 'RxNorm',
                 'Procedure', 'Disorder', 'Clinical Finding', 'Race', 'Gender', 'Condition', 'Observation', 'Measurement', 'Substance', 'Organism', 'Ingredient',
                 'condition', 'procedure', 'substance', 'vaccine', 'ingredient', 'condition_observation'}


def test_the_build_script_holds_no_word_list_of_its_own():
    tree = ast.parse(open(os.path.join(HERE, 'tools', 'build_name_lists.py'), encoding='utf-8').read())
    strings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in ('which_list', 'clinical_home', 'ListBuilder'):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub is not (node.body[0].value if isinstance(node.body[0], ast.Expr) else None):
                    strings.add(sub.value)
    for sub in ast.walk(tree):                                       # the module-level tuples that name classes and domains
        if isinstance(sub, ast.Assign) and any(getattr(t, 'id', '') in ('CONDITION_CLASSES', 'LEFT_OUT_DOMAINS') for t in sub.targets):
            strings |= {c.value for c in ast.walk(sub.value) if isinstance(c, ast.Constant)}
    docstrings = {ast.get_docstring(n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module))}
    assert {'Disorder', 'Clinical Finding', 'Procedure'} <= strings, 'the check did not read the rule'
    extra = {s for s in strings if s not in ALLOWED_WORDS and s not in docstrings and not (s.endswith('?') or len(s.split()) > 3)}
    assert not extra, f'a string in the list rule that is not an Athena label: {sorted(extra)[:10]}'


def athena_files():
    try:
        import paths
        concept = os.path.join(paths.get('athena'), 'CONCEPT.csv')
        built = os.path.join(paths.get('athena_tables'), 'clinical_names.json')
    except Exception:
        return None
    return (concept, built) if os.path.exists(concept) and os.path.exists(built) else None


@pytest.mark.skipif(athena_files() is None, reason='the Athena download or the built lists are not on this machine')
def test_every_name_in_the_built_lists_comes_from_an_athena_row_of_the_approved_class():
    concept, built = athena_files()
    lists = {k: set(v) for k, v in json.load(open(built, encoding='utf-8'))['lists'].items()}
    seen = {k: set() for k in ('condition', 'procedure', 'substance', 'vaccine', 'ingredient')}
    clinical, observation = set(), set()
    with open(concept, encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row['invalid_reason']:
                continue
            vocab, cls, dom = row['vocabulary_id'], row['concept_class_id'], row['domain_id']
            # the approved rule, written out again here from the design (docs/phase4_item1_name_list_design.md), not by calling the script
            key = None
            if vocab == 'SNOMED':
                if cls == 'Procedure' or dom == 'Procedure':
                    key = 'procedure'
                elif (cls in ('Disorder', 'Clinical Finding') and dom not in ('Race', 'Gender')) or dom == 'Condition':
                    key = 'condition'
                elif dom == 'Observation' and cls in ('Substance', 'Organism'):
                    key = 'substance'
            elif vocab == 'CVX':
                key = 'vaccine'
            elif vocab == 'RxNorm' and cls == 'Ingredient':
                key = 'ingredient'
            if key:
                name = B.normalise(row['concept_name'])
                if name:
                    seen[key].add(name)
                    if key == 'condition':
                        (clinical if (cls == 'Disorder' or dom in ('Condition', 'Measurement')) else observation).add(name)
    for key, names in seen.items():
        assert lists[key] == names, f'{key}: {len(lists[key] - names)} names in the list come from no approved Athena row, {len(names - lists[key])} approved names are missing'
    assert lists['condition_observation'] == observation - clinical
    assert lists['condition_observation'] <= lists['condition']
    assert set(lists) == set(seen) | {'condition_observation'}, 'a list the script does not make'
