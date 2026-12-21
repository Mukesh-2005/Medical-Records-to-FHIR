"""Compare our terminology stress set against the official Athena (OHDSI) vocabularies. READ-ONLY on Athena and on the original CSV.
Usage: python tools/check_codes.py [athena_folder]      (default: athena in paths.json)
Writes: stress_sets/terminology_stress_checked.csv  (original untouched), stress_sets/extra_codes_checked.csv
It fills in OFFICIAL facts (name, class, domain, retired?). It never fills verified(Y/N): a human decides EXACT / PARENT-CHILD / WRONG.
Athena files: tab separated, quote marks inside names -> csv.QUOTE_NONE. Nothing from Athena is copied into the project."""
import csv, os, re, sys, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import paths
sys.stdout.reconfigure(encoding='utf-8')
ATH = sys.argv[1] if len(sys.argv) > 1 else paths.get('athena')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'stress_sets', 'terminology_stress.csv')
OUT = os.path.join(ROOT, 'stress_sets', 'terminology_stress_checked.csv')
OUT2 = os.path.join(ROOT, 'stress_sets', 'extra_codes_checked.csv')
SYS = {'SNOMED CT': 'SNOMED', 'LOINC': 'LOINC', 'RxNorm': 'RxNorm', 'ICD-10-CM': 'ICD10CM', 'UCUM': 'UCUM'}
DOMAIN_OK = {'condition': {'Condition', 'Observation'}, 'procedure': {'Procedure', 'Observation', 'Measurement'}, 'lab': {'Measurement', 'Observation'},
             'medication': {'Drug'}, 'unit': {'Unit'}}
# codes we also want to check that are not in the CSV: (system, code, what_we_believed)
EXTRA = [('ICD10CM', 'I21.3', 'STEMI'), ('ICD10CM', 'I21.4', 'NSTEMI'), ('ICD10CM', 'I21.9', 'acute MI unspecified'),
         ('ICD10CM', 'T30.0', 'burn unspecified'), ('ICD10CM', 'T14.8XXA', 'other injury, initial encounter'),
         ('ICD10CM', 'S52.90XA', 'unspecified fracture of forearm'), ('ICD10CM', 'M80.00XA', 'age-related osteoporosis with fracture'),
         ('ICD10CM', 'S13.4XXA', 'sprain of cervical spine ligaments'), ('ICD10CM', 'S19.9XXA', 'unspecified injury of neck'),
         ('LOINC', '10230-1', 'left ventricular ejection fraction')]


def reader(name):
    f = open(os.path.join(ATH, name), encoding='utf-8', newline='')
    rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
    return rd, {h: i for i, h in enumerate(next(rd))}


def norm(s): return re.sub(r'\s+', ' ', re.sub(r'\(.*?\)', '', s or '').lower()).strip(' .,-')


def toks(s): return {t for t in re.findall(r'[a-z0-9]+', (s or '').lower()) if len(t) > 2}


def main():
    rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig', newline='')))
    want = {(SYS[r['expected_system']], r['expected_code']) for r in rows if r['expected_system'] in SYS and r['expected_code']}
    want |= {(s, c) for s, c, _ in EXTRA}
    brands = {r['input_text'].lower() for r in rows if r['variant_type'] == 'brand'}
    # pass 1: CONCEPT.csv -> the codes we asked about, plus RxNorm brand-name concepts matching our brand words
    rd, ix = reader('CONCEPT.csv'); found = {}; by_id = {}; brand_ids = {}; ing_by_id = {}; retired_brands = set()
    for x in rd:
        v = x[ix['vocabulary_id']]; code = x[ix['concept_code']]
        if (v, code) in want:
            rec = dict(id=x[ix['concept_id']], name=x[ix['concept_name']], domain=x[ix['domain_id']], cls=x[ix['concept_class_id']],
                       std=x[ix['standard_concept']], inv=x[ix['invalid_reason']], code=code, voc=v)
            found[(v, code)] = rec; by_id[rec['id']] = rec
        if v == 'RxNorm' and x[ix['concept_class_id']] == 'Brand Name' and x[ix['concept_name']].lower() in brands:
            if x[ix['invalid_reason']]: retired_brands.add(x[ix['concept_name']].lower())
            else: brand_ids.setdefault(x[ix['concept_name']].lower(), []).append(x[ix['concept_id']])
        if v == 'RxNorm' and x[ix['concept_class_id']] == 'Ingredient': ing_by_id[x[ix['concept_id']]] = (x[ix['concept_name']], code)
    # pass 2: relationships from the brand-name concepts to ingredients
    all_brand = {i: b for b, l in brand_ids.items() for i in l}; links = collections.defaultdict(set)
    rd, ix = reader('CONCEPT_RELATIONSHIP.csv')
    for x in rd:
        a = x[ix['concept_id_1']]
        if a in all_brand and not x[ix['invalid_reason']] and x[ix['relationship_id']] in ('Tradename of', 'Brand name of'):
            b = x[ix['concept_id_2']]
            if b in ing_by_id: links[all_brand[a]].add(ing_by_id[b])
    out = []
    for r in rows:
        r = dict(r); sysid = SYS.get(r['expected_system'])
        for k in ('official_name', 'official_class', 'official_domain', 'standard_concept', 'invalid_reason', 'auto_status', 'brand_ingredient_check', 'synthea_vs_official', 'review_flags'): r[k] = ''
        if not sysid or not r['expected_code']:
            r['auto_status'] = 'NO_LOOKUP'; out.append(r); continue
        o = found.get((sysid, r['expected_code']))
        flags = []
        if not o: r['auto_status'] = 'NOT_FOUND'; flags.append('code not in Athena')
        else:
            r.update(official_name=o['name'], official_class=o['cls'], official_domain=o['domain'], standard_concept=o['std'], invalid_reason=o['inv'])
            r['auto_status'] = 'RETIRED' if o['inv'] else 'FOUND'
            if o['inv']: flags.append('retired/invalid')
            if sysid != 'UCUM' and o['domain'] not in DOMAIN_OK.get(r['category'], {o['domain']}): flags.append(f"domain {o['domain']} unexpected for {r['category']}")
            if r['synthea_display_for_that_code']:
                r['synthea_vs_official'] = 'SAME' if norm(r['synthea_display_for_that_code']) == norm(o['name']) else 'DIFF'
                if r['synthea_vs_official'] == 'DIFF': flags.append('Synthea display differs from official name')
            if r['category'] == 'medication' and r['variant_type'] == 'brand':
                ing = links.get(r['input_text'].lower())
                if not brand_ids.get(r['input_text'].lower()):
                    if r['input_text'].lower() in retired_brands: r['brand_ingredient_check'] = 'BRAND_NAME_RETIRED_IN_RXNORM'; flags.append('brand name is retired in RxNorm (current brand name differs)')
                    else: r['brand_ingredient_check'] = 'BRAND_NOT_IN_ATHENA'; flags.append('brand name not found')
                elif not ing: r['brand_ingredient_check'] = 'NO_INGREDIENT_LINK'; flags.append('brand has no ingredient link')
                else:
                    ok = any(c == r['expected_code'] for _, c in ing)
                    r['brand_ingredient_check'] = ('LINKS_TO_EXPECTED: ' if ok else 'LINKS_ELSEWHERE: ') + '; '.join(sorted(f'{n} ({c})' for n, c in ing))
                    if not ok: flags.append('brand does not link to expected ingredient')
            elif r['category'] in ('condition', 'procedure', 'lab', 'medication') and r['variant_type'] != 'abbreviation':
                ref = r['expected_meaning_note'] if len(toks(r['expected_meaning_note'])) >= 2 and 'same concept' not in r['expected_meaning_note'] else r['input_text']
                if not (toks(ref) & toks(o['name'])): flags.append('no shared words between our text and official name')
            if r['category'] == 'lab' and r['expected_meaning_note'] and not (toks(r['expected_meaning_note']) & toks(o['name'])): flags.append('lab note vs official name: no shared words')
        r['review_flags'] = ' | '.join(dict.fromkeys(flags)); out.append(r)
    cols = list(rows[0].keys()) + ['official_name', 'official_class', 'official_domain', 'standard_concept', 'invalid_reason', 'auto_status', 'brand_ingredient_check', 'synthea_vs_official', 'review_flags']
    with open(OUT, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(out)
    ex = []
    for s, c, believed in EXTRA:
        o = found.get((s, c)); ex.append(dict(system=s, code=c, we_believed=believed, official_name=o['name'] if o else 'NOT FOUND', retired=o['inv'] if o else '', domain=o['domain'] if o else ''))
    with open(OUT2, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(ex[0].keys())); w.writeheader(); w.writerows(ex)
    # ---- summary
    print('\n=== counts by system / category ===')
    cnt = collections.Counter((r['expected_system'], r['auto_status']) for r in out)
    for k, v in sorted(cnt.items()): print(f'  {k[0]:10}{k[1]:10}{v}')
    print('\n=== extra codes (not in CSV) ===')
    for e in ex: print(f"  {e['system']:8}{e['code']:11}believed: {e['we_believed']:42} OFFICIAL: {e['official_name']}  {('RETIRED ' + e['retired']) if e['retired'] else ''}")
    print('\n=== every looked-up row: id | our text | expected code | OFFICIAL name | flags ===')
    for r in out:
        if r['auto_status'] == 'NO_LOOKUP': continue
        print(f"{r['id']} | {r['input_text']} | {r['expected_system'][:6]} {r['expected_code']} | {r['official_name'] or '-'} | {r['review_flags']}" + (f" | {r['brand_ingredient_check']}" if r['brand_ingredient_check'] else ''))
    print('\n=== rows with flags:', sum(1 for r in out if r['review_flags']), 'of', sum(1 for r in out if r['auto_status'] != 'NO_LOOKUP'), '===')
    print('written:', OUT, '\n         ', OUT2)


if __name__ == '__main__': main()
