"""Stage 4: map facts to standard codes. Unmapped is acceptable; silently wrong is not.

Step 2.6b: SNOMED CT for conditions and procedures, LOINC for vital signs.
Step 2.6c: RxNorm for medicines, CVX for immunizations, RxNorm ingredient else SNOMED substance for allergies.
Step 2.6d: LOINC for lab results. Step 2.6e: ICD-10-CM for conditions. Every other kind stays unmapped.
The lookup is exact: the printed name with case, punctuation, spacing and a trailing SNOMED tag ignored. No spelling correction and no
abbreviation expansion. Signals, and why they hold on another hospital's packet:
  * conditions and procedures: the printed name IS an official SNOMED CT name, else an English synonym, of a live concept of the kind's
    domain. SNOMED CT is the same everywhere. Exactly one code -> assigned; several -> unmapped, candidates kept; none -> unmapped.
  * vital signs: the fixed LOINC codes of the HL7 FHIR R4 Vital Signs profile, found by the profile's names, their common short forms
    (the same names as extractor/vocab/vital_names.json) or the code's official LOINC name. A name that could mean two things
    ('length') is left out.
  * medicines: RxNorm, only as specific as printed, most specific first: the whole printed quote as an RxNorm name; else the name built
    from the printed parts (name + strength + form, then name + strength); else the name alone. A brand name alone takes the code of its
    ingredient (of its several-ingredient concept when it has more than one, never of one of them). Prescribing text is written the same way
    everywhere. A route is never assumed: "oral" is added to a form only when the page prints an oral route.
    A medicine read as a product of several drugs is coded only to an RxNorm drug with exactly those ingredients and strengths, whose form
    agrees with what is printed (form; an oral or other route) and whose brand is the printed one (none printed: no brand). Exactly one
    such code -> assigned; else unmapped. Never one of its drugs.
    A medicine joined to another by "/" or "+" but read alone is half of a product: it is not coded unless the whole quote names the product.
    An RxNorm code whose dose form is not all in the quoted line ("Oral Tablet" from a line that shows only "oral") is marked
    'form_inferred', and triage sends it to review. "PO" and "by mouth" show "oral"; "tab" and "cap" show "tablet" and "capsule".
  * lab results: the printed name IS the official name, else an English synonym, of a live LOINC lab test, with "%" and "#" kept (they
    tell a fraction from a count). LOINC is the same everywhere. The specimen is never guessed: a bare analyte name matches nothing.
    The unit can only REJECT a code: a code whose stated property ("[Moles/volume]", "[Mass/volume]", ...) contradicts the kind of the
    printed unit is dropped. Exactly one code left -> assigned.
  * conditions also get ICD-10-CM, in a field of its own: the printed name as an official ICD-10-CM name or synonym is a normal match
    (and the fact's code when SNOMED has nothing); else, from the assigned SNOMED code, the one ICD-10-CM code that Athena maps to it
    and to nothing else, labelled 'derived, unverified'. A derived code is a suggestion, never accepted on its own.
  * units: a lab with an ACCEPTED LOINC code of a listed substance in blood, serum or plasma, printed in the other unit system, also
    gets the value in the usual US unit (value['converted']), by the factors the owner approved (extractor/vocab/unit_factors.json:
    molar masses). The printed value and unit stay. The substance and the specimen are read from the LOINC name, not from the page.
  * immunizations: an official CVX name, else an English synonym.
  * allergies: an RxNorm ingredient, else a SNOMED CT concept of class Substance.
  * a medicine also gets value['ingredients'], the RxNorm ingredient codes of its printed name (a brand's ingredients; a salt's ingredient;
    both drugs of a two-drug product), used to tell whether two mentions are the same drug (docs/POLICY.md). Exact names only; when any part
    is not found, none is set and the printed name is compared instead.
The names and codes come from the index that tools/build_code_index.py makes from the owner's Athena download, outside the repository.
"""
import json
import os
import re
import sqlite3
import paths
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from extractor import medicines

INDEX = os.environ.get('CODE_INDEX', os.path.join(paths.get('athena_tables'), 'code_index.sqlite'))

SNOMED_KINDS = ('condition', 'procedure')
VITALS = {'8310-5': ('body temperature', 'temperature', 'temp'),
          '8867-4': ('heart rate', 'pulse rate', 'pulse'),
          '9279-1': ('respiratory rate', 'respiration rate', 'respirations', 'resp rate', 'resp'),
          '2708-6': ('oxygen saturation', 'o2 saturation', 'o2 sat', 'spo2', 'sao2', 'pulse oximetry'),
          '85354-9': ('blood pressure', 'bp'),
          '8480-6': ('systolic blood pressure', 'systolic'),
          '8462-4': ('diastolic blood pressure', 'diastolic'),
          '29463-7': ('body weight', 'weight', 'wt'),
          '8302-2': ('body height', 'height', 'stature'),
          '39156-5': ('body mass index', 'bmi'),
          '9843-4': ('head circumference',)}
# fixed confidence per method, so that review can tell the methods apart (owner-approved 2026-12-12)
CONFIDENCE = {'vital_profile': 0.99, 'official_name': 0.95, 'synonym': 0.90,
              'parts_strength_form': 0.90, 'parts_strength': 0.90, 'name_only': 0.90,          # built from medicine parts
              'brand_ingredient': 0.90, 'combination': 0.90}
DERIVED, DERIVED_CONFIDENCE = 'derived, unverified', 0.50
RANK_METHOD = {1: 'official_name', 2: 'synonym'}
MAX_CANDIDATES = 10
SYSTEM_OF = {'condition': 'SNOMED', 'procedure': 'SNOMED', 'substance': 'SNOMED', 'drug_ingredient': 'RxNorm', 'drug_name': 'RxNorm',
             'drug_product': 'RxNorm', 'vaccine': 'CVX', 'lab': 'LOINC', 'icd10': 'ICD10CM'}
# what a LOINC name says it measures, and what a UCUM unit measures; a pair that is not listed rejects nothing
PROPERTY_KINDS = {'Mass/volume': 'mass', 'Moles/volume': 'moles', '#/volume': 'count', 'Units/volume': 'units', 'Enzymatic activity/volume': 'units'}
PER_VOLUME = re.compile(r'(.*)/[fpnumcdk]?[Ll]')
TOP_KINDS = (('mass', r'[fpnumck]?g'), ('moles', r'[fpnumc]?(?:mol|eq)'), ('units', r'[fpnumck]?(?:U|\[IU\]|\[iU\])'), ('count', r'|10\*\d+|\{cells?\}'))
# prescribing words for the parts of an RxNorm name; nothing is assumed that the page does not print
FORM_WORDS = {'tablets': 'tablet', 'tab': 'tablet', 'tabs': 'tablet', 'capsules': 'capsule', 'cap': 'capsule', 'caps': 'capsule'}
ORAL_ROUTES = ('oral', 'po', 'by mouth')
ORAL_FORMS = ('tablet', 'capsule', 'solution', 'suspension')

SNOMED_TAG = re.compile(r'\s*\((?:disorder|finding|procedure|situation|regime/therapy|observable entity|event|morphologic abnormality|'
                        r'substance|organism|qualifier value|body structure|physical object|person|occupation|environment)\)\s*$', re.I)


def _load_factors():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'extractor', 'vocab', 'unit_factors.json'), encoding='utf-8') as f:
        return {(component, row['from']): row for row in json.load(f)['rows'] for component in row['components']}


FACTORS = _load_factors()
BLOOD = re.compile(r'\] (?:in|of) (?:Serum or Plasma|Serum, Plasma or Blood|Serum|Plasma|Blood|Arterial blood|Venous blood|Capillary blood)'
                   r'(?: by .+| --.+)?$')


def converted(value, unit, official):
    """The value in the usual US unit, or None. `official` is the LOINC name: it says the substance and the specimen."""
    row = FACTORS.get((official.split(' [')[0], unit))
    if not row or not BLOOD.search(official):
        return None
    try:
        printed = Decimal(str(value))
        result = printed * Decimal(row['factor'])
    except InvalidOperation:
        return None
    if not row.get('exact') and result:                      # as many significant figures as printed, at least three
        figures = max(3, len(printed.as_tuple().digits))
        for _ in range(2):                                   # twice: 0.99998 rounds up into one more place (1.000 -> 1.00)
            result = result.quantize(Decimal(1).scaleb(result.adjusted() - figures + 1), ROUND_HALF_UP)
    out = dict(value=format(result, 'f'), unit=row['to'], factor=row['factor'])
    if 'as' in row:
        out['substance'] = row['as']
    return out


def normalise(name, keep=''):
    """Lower case, a trailing SNOMED tag removed, letters and digits of any alphabet (and the signs in `keep`) separated by single spaces."""
    return ' '.join(re.findall(r'[^\W_]+' + (f'|[{keep}]' if keep else ''), SNOMED_TAG.sub('', str(name)).lower()))


def unit_kind(ucum):
    """What a UCUM unit measures ('mass', 'moles', 'count', 'units' per volume, or 'fraction'), else None."""
    if ucum == '%':
        return 'fraction'
    per = PER_VOLUME.fullmatch(ucum or '')
    return per and next((kind for kind, top in TOP_KINDS if re.fullmatch(top, per.group(1))), None)


def property_kind(official):
    """The same, from the property a LOINC name states in brackets."""
    stated = re.search(r'\[([^\]]+)\]', official)
    if not stated:
        return None
    return PROPERTY_KINDS.get(stated.group(1)) or ('fraction' if 'fraction' in stated.group(1).lower() else None)


def unit_rejects(ucum, official):
    a, b = unit_kind(ucum), property_kind(official)
    return bool(a and b and a != b)


def parts_key(components):
    """The same key for the same drugs at the same strengths, in any order: from (name, strength, unit) triples."""
    return ';'.join(sorted(f'{normalise(name)}={float(value):g} {unit.lower()}' for name, value, unit in components))


class Index:
    def __init__(self, path=None):
        path = path or INDEX
        if not os.path.isfile(path):
            raise FileNotFoundError(f'no code index at {path}: run tools/build_code_index.py')
        self.db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        self.version = dict(self.db.execute('SELECT vocabulary, version FROM versions'))
        self.vital_by_name = {normalise(n): code for code, names in VITALS.items() for n in names}
        self.brand_ingredients = {}                              # brand name's code -> [(ingredient code, name)]
        for brand, code, official in self.db.execute('SELECT brand, code, official FROM brand'):
            self.brand_ingredients.setdefault(brand, [])
            if code:
                self.brand_ingredients[brand].append((code, official))
        self.form_of = {}                                        # precise ingredient's code (a salt) -> its ingredient's code
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name = 'form_of'").fetchone():
            self.form_of = dict(self.db.execute('SELECT code, ingredient FROM form_of'))
        self.vital_names = {}
        for code, official in self.db.execute("SELECT code, official FROM names WHERE kind = 'vital'"):
            self.vital_names[code] = official
            self.vital_by_name.setdefault(normalise(official), code)

    def find(self, kinds, searches):
        """-> (rank, [(kind, code, official name)]) at the best rank that has any: official names (1) before synonyms (2)."""
        marks = lambda xs: ','.join('?' * len(xs))
        rows = self.db.execute(f'SELECT rank, kind, code, official FROM names WHERE search IN ({marks(searches)}) AND kind IN ({marks(kinds)})',
                               [*searches, *kinds]).fetchall()
        if not rows:
            return None, []
        best = min(r[0] for r in rows)
        return best, sorted({(kind, code, official) for rank, kind, code, official in rows if rank == best})

    def ingredients(self, name):
        """The set of ingredient codes a printed drug name stands for, or an empty set when the name does not settle it."""
        name = normalise(name)
        direct = {code for _, code, _ in self.find(('drug_ingredient',), [name])[1]} if name else set()
        if len(direct) == 1:
            return direct
        codes = {code for _, code, _ in self.find(('drug_name',), [name])[1]} if name else set()
        if len(codes) != 1:
            return set()
        code, = codes
        if code in self.brand_ingredients:
            return {part for part, _ in self.brand_ingredients[code]}
        return {self.form_of[code]} if code in self.form_of else set()

    def combinations(self, key):
        """[(code, official name, form, brand)] of the RxNorm drugs made of exactly these ingredients and strengths."""
        return self.db.execute('SELECT code, official, form, brand FROM combo WHERE parts = ?', (key,)).fetchall()

    def derived_icd10(self, snomed):
        """(code, official name) of the one ICD-10-CM code that stands for exactly this SNOMED condition, or None."""
        return self.db.execute('SELECT code, official FROM icd10_derived WHERE snomed = ?', (snomed,)).fetchone()

    def product_form(self, code):
        """The dose form an RxNorm product's code states, or None (an ingredient, or a name with a strength only)."""
        row = self.db.execute('SELECT form FROM product_form WHERE code = ?', (code,)).fetchone()
        return row and row[0]

    def is_drug(self, name):
        return bool(self.find(('drug_name',), [name])[1])

    def close(self):
        self.db.close()


def _look(f, index, kinds, searches, method=None, reject=None):
    """Looks the searches up among `kinds`, leaving out what `reject(official name)` refuses. Exactly one code -> assigned; several ->
    candidates kept. -> True when anything was found."""
    searches = [s for s in searches if s]
    if not searches:
        return False
    rank, found = index.find(kinds, searches)
    codes = {(SYSTEM_OF[kind], code): official for kind, code, official in found if not (reject and reject(official))}
    if len(codes) == 1:
        ((system, code), official), = codes.items()
        method = method or RANK_METHOD[rank]
        f.code_system, f.code, f.code_name = system, code, official
        f.mapping_method, f.mapping_confidence, f.code_version = method, CONFIDENCE[method], index.version.get(system)
    elif codes:
        f.code_candidates = sorted(code for _, code in codes)[:MAX_CANDIDATES]
    return bool(codes)


def _forms(value):
    """The dose-form wordings an RxNorm name could use, from the printed form and route only."""
    words = [FORM_WORDS.get(w, w) for w in normalise(value.get('dose_form') or '').split()]
    if not words:
        return []
    out = [' '.join(words)]
    route = normalise(value.get('route') or '')
    if route in ORAL_ROUTES and 'oral' not in words and words[-1] in ORAL_FORMS:
        out.append(' '.join(words[:-1] + ['oral', words[-1]]))
    return out


def _unassign(f):
    f.code_system = f.code = f.code_name = f.code_version = None
    f.mapping_method, f.mapping_confidence, f.code_candidates = 'unmapped', 0.0, []


def _from_brand(f, index):
    """"else ingredient": a brand's code is replaced by its ingredient's. Several ingredients -> the concept that names them all, never one."""
    parts = index.brand_ingredients[f.code]
    if len(parts) > 1:
        found = index.find(('drug_name',), [normalise(' '.join(sorted((n for _, n in parts), key=str.lower)))])[1]
        together = {(code, official) for _, code, official in found}
    else:
        together = set(parts)
    _unassign(f)
    if len(together) == 1:
        ((code, official),) = together
        f.code_system, f.code, f.code_name, f.code_version = 'RxNorm', code, official, index.version.get('RxNorm')
        f.mapping_method, f.mapping_confidence = 'brand_ingredient', CONFIDENCE['brand_ingredient']
    else:
        f.code_candidates = sorted(code for code, _ in parts)[:MAX_CANDIDATES]


def _combination(f, index):
    """A product of several drugs: the whole quote when it is a product's name, else its parts. Exactly one code, or none."""
    _look(f, index, ('drug_product',), [normalise(f.source_text)])
    if ' / ' in (f.code_name or ''):
        return
    _unassign(f)
    forms = [normalise(x) for x in _forms(f.value)]
    route, brand = normalise(f.value.get('route') or ''), normalise(f.value.get('brand') or '')

    def agrees(form, its_brand):
        words = normalise(form).split()
        if normalise(its_brand) != brand:
            return False
        if forms:
            return ' '.join(words) in forms
        return not route or ('oral' in words) == (route in ORAL_ROUTES)

    rows = index.combinations(parts_key((c['name'], c['strength_value'], c['strength_unit']) for c in f.value['components']))
    found = sorted({(code, official) for code, official, form, its_brand in rows if agrees(form, its_brand)})
    if len(found) == 1:
        (f.code, f.code_name), = found
        f.code_system, f.code_version = 'RxNorm', index.version.get('RxNorm')
        f.mapping_method, f.mapping_confidence = 'combination', CONFIDENCE['combination']
    else:
        f.code_candidates = [code for code, _ in found][:MAX_CANDIDATES]


def _medication(f, index, name):
    quote, printed = f.source_text, f.value.get('name') or ''
    at = quote.lower().find(printed.lower())
    if 'combination' in f.marks or at >= 0 and medicines.joined_to_another_drug(quote, at, at + len(printed), index.is_drug):
        _look(f, index, ('drug_product',), [normalise(quote)])                 # only a quote that names the whole product may be coded
        if ' / ' not in (f.code_name or ''):
            _unassign(f)
            f.value['half_of_product'] = True                                  # one drug of two: never compared or merged
        return
    if f.value.get('components'):
        _combination(f, index)
        _set_ingredients(f, [index.ingredients(c['name']) for c in f.value['components']])
        return
    _set_ingredients(f, [index.ingredients(printed)])
    _by_name(f, index, name)
    if f.code in index.brand_ingredients and f.code_system == 'RxNorm':
        _from_brand(f, index)


def _set_ingredients(f, parts):
    """value['ingredients'] from the code sets of the drug's parts; left out when any part is unknown."""
    if parts and all(parts):
        f.value['ingredients'] = sorted(set().union(*parts))


def _by_name(f, index, name):
    drug = ('drug_name', 'drug_product')
    if _look(f, index, drug, [normalise(f.source_text)]):                     # the quote itself is an RxNorm name
        return
    strength = normalise(f"{f.value.get('strength_value') or ''} {f.value.get('strength_unit') or ''}") if f.value.get('strength_value') else ''
    if strength:
        if _look(f, index, ('drug_product',), [f'{name} {strength} {form}' for form in _forms(f.value)], 'parts_strength_form'):
            return
        if _look(f, index, ('drug_product',), [f'{name} {strength}'], 'parts_strength'):
            return
        _look(f, index, ('drug_name',), [name], 'name_only')                  # less specific than printed: the method says so
    else:
        _look(f, index, ('drug_name',), [name])


def _mark_inferred_form(f, index):
    """'form_inferred' when the assigned code states a dose form that the quoted line does not show in full."""
    form = index.product_form(f.code) if f.code_system == 'RxNorm' else None
    if not form:
        return
    words = normalise(f.source_text).split()
    shown = {FORM_WORDS.get(w, w) for w in words}
    if shown & {'po', 'orally'} or 'by mouth' in ' '.join(words):
        shown.add('oral')
    if not set(form.split()) <= shown:
        f.marks.append('form_inferred')


def _icd10(f, index, name):
    """A condition's ICD-10-CM code: see the module's description."""
    rank, found = index.find(('icd10',), [name]) if name else (None, [])
    exact = found[0] if len(found) == 1 else None
    if exact and f.code is None and not f.code_candidates:                    # SNOMED has nothing: the exact ICD-10 name is the code
        f.code_system, f.code, f.code_name = 'ICD10CM', exact[1], exact[2]
        f.mapping_method, f.mapping_confidence, f.code_version = RANK_METHOD[rank], CONFIDENCE[RANK_METHOD[rank]], index.version.get('ICD10CM')
        return
    if f.code_system != 'SNOMED':
        return
    if exact:
        (f.icd10, f.icd10_name), f.icd10_method, f.icd10_confidence = exact[1:], RANK_METHOD[rank], CONFIDENCE[RANK_METHOD[rank]]
    else:
        derived = index.derived_icd10(f.code)
        if not derived:
            return
        (f.icd10, f.icd10_name), f.icd10_method, f.icd10_confidence = derived, DERIVED, DERIVED_CONFIDENCE
    f.icd10_version = index.version.get('ICD10CM')


def _code(f, index):
    _unassign(f)
    f.icd10 = f.icd10_name = f.icd10_method = f.icd10_version = None
    f.icd10_confidence = 0.0
    f.value.pop('converted', None)
    f.value.pop('ingredients', None)
    f.value.pop('half_of_product', None)
    if 'form_inferred' in f.marks:
        f.marks.remove('form_inferred')
    name = normalise(f.value.get('name') or '')
    if not name:
        return
    if f.kind == 'vital':
        code = index.vital_by_name.get(name)
        if code in index.vital_names:
            f.code_system, f.code, f.code_name = 'LOINC', code, index.vital_names[code]
            f.mapping_method, f.mapping_confidence, f.code_version = 'vital_profile', CONFIDENCE['vital_profile'], index.version.get('LOINC')
    elif f.kind in SNOMED_KINDS:
        _look(f, index, (f.kind,), [name])
        if f.kind == 'condition':
            _icd10(f, index, name)
    elif f.kind == 'medication':
        _medication(f, index, name)
        _mark_inferred_form(f, index)
    elif f.kind == 'lab':
        unit = f.value.get('unit_ucum')
        _look(f, index, ('lab',), [normalise(f.value.get('name') or '', '%#')], reject=lambda official: unit_rejects(unit, official))
        if f.mapping_method == 'official_name' and f.value.get('value') is not None:          # an accepted code only
            new = converted(f.value['value'], unit, f.code_name)
            if new:
                f.value['converted'] = new
    elif f.kind == 'immunisation':
        _look(f, index, ('vaccine',), [name])
    elif f.kind == 'allergy':
        if not _look(f, index, ('drug_ingredient',), [name]):
            _look(f, index, ('substance',), [name])


def run(facts, index_path=None):
    index = Index(index_path)
    try:
        for f in facts:
            _code(f, index)
    finally:
        index.close()
    return facts
