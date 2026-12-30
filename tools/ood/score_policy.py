"""Score the pass marks of docs/POLICY.md on a run folder, against an older run of the same packets and the answer keys. Counts only.

    .venv\\Scripts\\python.exe tools\\ood\\score_policy.py <old run folder> <new run folder> [--gold <dev key file name>]

Sets: dev, own_clean, spliced, fax (whit: counts only, no key). Never sealed or blind. The keys: dev gold_facts.json; the own bundles'
answer keys (bundles/mixed/*.truth.json), whose record ids say when two printed rows are one record. P10 (validator) is read from
validation.json when the validator has run on the new folder."""
import collections
import csv
import glob
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, HERE)
import fact_rules as R
import identity
import paths
import policy
import s4_code
from records import Fact

J = lambda p: json.load(open(p, encoding='utf-8'))
GOLD = 'gold_facts.json'                       # the dev key file; --gold changes it for one run (default: the recorded key)
SETS = ('dev', 'own_clean', 'spliced', 'fax')
ROW_KINDS = {'lab': ('lab_result', 'lab_mention'), 'vital': ('vital_sign', 'vital'), 'condition': ('condition', 'history_condition'),
             'medication': ('medication', 'medication_prior'), 'allergy': ('allergy',), 'procedure': ('procedure',), 'immunisation': ('immunization',)}
GOLD_KIND = dict(lab='lab_result', vital='vital_sign', condition='condition', medication='medication', allergy='allergy', procedure='procedure', immunisation='immunization')
ADDED_VALUE = ('ingredients', 'half_of_product', 'converted')
SEEN = ('kind', 'page', 'doc_id', 'span_start', 'span_end', 'source_text', 'context', 'date')


def truth_of(bundle):
    return J(os.path.join(ROOT, 'bundles', 'mixed', bundle + '.truth.json'))


def own_packets():
    """{'packet_NN': source bundle name}."""
    keys = glob.glob(paths.get('own_packets', 'own_clean', 'packet_*', 'answer_key.json'))
    return {os.path.basename(os.path.dirname(k)): J(k)['source_bundle'] for k in keys}


def packet_of(run_folder, kind):
    """The packet's folder name (dev, own, spliced), or its own_clean folder name (fax)."""
    source = str(J(os.path.join(run_folder, 'run.json'))['source']).replace('\\', '/')
    if kind != 'fax':
        return source.split('/')[-2]
    bundle = source.split('/')[-1].replace('.fax.pdf', '')
    return next(p for p, b in own_packets().items() if b == bundle)


def number(text):
    return R.number(text)


def row(kind_name, names, value, unit, date, record, context=None):
    return dict(type=kind_name, names=[n for n in names if n], value=value, unit=unit or None, date=date or None, record=record,
                context=context or 'affirmed')


def key_rows(kind, packet, gold=None):
    """{packet page: [key rows]}, {pages that hold another patient's document}. gold: which dev key file."""
    rows, foreign = collections.defaultdict(list), set()
    if kind == 'dev':
        for g in J(paths.get('dev_ood', 'packets', packet, gold or GOLD))['facts']:
            names = [g['name'], *g.get('alt_names', [])]
            record = (g['kind'], R.name_key(g['name'], g['kind']), str(g.get('value')), str(g.get('unit')), str(g.get('date')))
            for page in g['pages']:
                rows[page].append(row(g['kind'], names, g.get('value'), g.get('unit'), g.get('date'), record, g.get('context')))
        for p in J(paths.get('dev_ood', 'packets', packet, 'answer_key.json'))['pages']:
            if p.get('role') == 'duplicate':                         # a copy has its original's rows
                rows[p['page']] = rows.get(p['duplicate_of'], [])
        return rows, foreign
    truth = truth_of(own_packets()[packet])
    for f in truth['facts']:
        name = f.get('printed_name') or f.get('printed')
        value = f.get('value_printed') or f.get('value')
        ident = f.get('observation_id') or f.get('resource_id')
        record = ident if ident not in (None, 'None') else (f['type'], R.name_key(str(name), None))
        rows[f['bundle_page']].append(row(f['type'], [str(name)], value, f.get('printed_unit') or f.get('unit'), f.get('collected') or f.get('date') or f.get('onset'), record, f.get('context')))
    for p in truth['pages']:
        if p.get('role') == 'duplicate':                             # a copy has its original's rows
            rows[p['bundle_page']] = rows.get(p['duplicate_of'], [])
    if kind == 'spliced':
        planted = J(paths.get('own_packets', 'own_spliced', packet, 'planted.json'))['planted_pages']
        moved = collections.defaultdict(list)
        for page, found in rows.items():
            for p in planted:
                page += p <= page
            moved[page] = found
        rows, foreign = moved, set(planted)
    return rows, foreign


def match(f, rows):
    """The key row a fact was read from, or None: same page and kind, a name the row prints, and for a measured value the same number."""
    kinds = ROW_KINDS[f['kind']] + (GOLD_KIND[f['kind']],)          # the own keys' row types, and dev's kinds
    words = R.name_tokens(f['value'].get('name') or f['source_text'], GOLD_KIND[f['kind']])
    best, score = None, -1
    for r in rows.get(f['page'], []):
        if r['type'] not in kinds:
            continue
        names = [R.name_tokens(n, GOLD_KIND[f['kind']]) for n in r['names']]
        if not words or not any(words <= n or (n and n <= words) for n in names):
            continue
        if f['kind'] in ('lab', 'vital') and number(f['value'].get('value')) not in [number(v) for v in str(r['value']).split('/')]:
            continue
        points = 4 * any(words == n for n in names) + 2 * (r['date'] == f['date']) + (R.unit_key(r['unit']) == R.unit_key(f['value'].get('unit')))
        if points > score:
            best, score = r, points
    return best


def record_of(f, r):
    """When two rows are one record: the key's record id; a measured value also by its number (a blood pressure is two values)."""
    return (r['record'], number(f['value'].get('value'))) if f['kind'] in ('lab', 'vital') else r['record']


def allowed(a, b):
    """docs/POLICY.md M2, M4, M5, M6 on the facts as they were read."""
    if a['page'] == b['page'] or policy.IDENTITY_MARKS & set(a['marks'] + b['marks']):
        return False
    x, y = Fact(**a), Fact(**b)
    if x.context != y.context or ('stopped' in x.marks) != ('stopped' in y.marks) or not policy.same_date(x, y):
        return False
    if x.kind == 'medication' and not x.date:
        return policy.strength(x) == policy.strength(y) and policy.name_key(x.value.get('dose_form')) == policy.name_key(y.value.get('dose_form'))
    return True


def content(f):
    return tuple(f[k] for k in SEEN) + (json.dumps({k: v for k, v in f['value'].items() if k not in ADDED_VALUE}, sort_keys=True, default=str),)


def bundle_of(folder, name):
    entries = J(os.path.join(folder, name))['entry']
    by_url = {e['fullUrl']: e['resource'] for e in entries}
    return entries, by_url


def open_conflict_types(folder):
    """The types of the conflicts a packet's `conflicts.csv` lists ('birth date', 'sex', 'medicine strength', ...); empty when the file is missing."""
    path = os.path.join(folder, 'conflicts.csv')
    if not os.path.isfile(path):
        return set()
    with open(path, encoding='utf-8', newline='') as f:
        return {row['type'] for row in csv.DictReader(f)}


def birth_date_written_in_conflict(resource, conflict_types):
    """P7 (fixed 2026-12-22): a Patient whose birthDate is written while a birth-date conflict is open in the same packet. The old line counted every Patient that had a
    birthDate, which was a test from before the Patient carried one; a written birth date is right whenever no birth-date conflict is open."""
    return resource.get('resourceType') == 'Patient' and 'birthDate' in resource and 'birth date' in conflict_types


def check_output(old, new, facts, held, C):
    """P1 and P7 on one packet."""
    before = J(os.path.join(old, 'facts.json')) + J(os.path.join(old, 'quarantine.json'))['facts']
    after = {f['fact_id']: f for f in facts + held}
    C['P1 facts before'] += len(before)
    C['P1 facts after'] += len(after)
    C['P1 facts whose content changed'] += sum(content(f) != content(after[f['fact_id']]) for f in before if f['fact_id'] in after)
    seen = collections.Counter()
    open_types = open_conflict_types(new)
    conflicted = {f['fact_id'] for f in facts if f['conflicts']}
    issues = []
    for name in ('bundle.json', 'review_bundle.json'):
        entries, by_url = bundle_of(new, name)
        proofs = {p['target'][0]['reference']: p for p in by_url.values() if p['resourceType'] == 'Provenance'}
        page_of = lambda url: int(by_url[url]['content'][0]['attachment']['url'].split('page=')[1])
        for url, r in by_url.items():
            ids = [i['value'] for i in r.get('identifier', []) if i['system'] == 'urn:frs:fact-id']
            seen.update(ids)
            if ids:
                pages = {page_of(e['what']['reference']) for e in proofs[url].get('entity', [])}
                C['P1 members whose page is not in the Provenance'] += sum(after[i]['page'] not in pages for i in ids)
            if name == 'bundle.json':
                C['P7 accepted records that are part of a conflict'] += bool(conflicted & set(ids))
                C['P7 birth dates written while in conflict'] += birth_date_written_in_conflict(r, open_types)
            if r['resourceType'] == 'DetectedIssue':
                issues.append((r, {page_of(x['reference']) for x in r['evidence'][0]['detail']},
                               {i['value'] for x in r.get('implicated', []) for i in by_url[x['reference']].get('identifier', []) if i['system'] == 'urn:frs:fact-id'}))
    for f in facts:
        n = seen[f['fact_id']]
        C['P1 facts in two resources'] += n > 1
        C['P1 facts in none without a stated reason'] += n == 0 and not str(f['fhir_target']).startswith('not written')
    with open(os.path.join(new, 'conflicts.csv'), encoding='utf-8') as fh:
        listed = max(0, sum(1 for _ in fh) - 1)
    C['P7 conflicts'] += listed
    C['P7 conflicts without a DetectedIssue'] += max(0, listed - len(issues))
    for cid in {c for f in facts for c in f['conflicts']}:
        members = [f for f in facts if cid in f['conflicts']]
        issue = next((i for i in issues if i[0]['identifier'][0]['value'].endswith('/' + cid)), None)
        if issue:
            C['P7 conflicts whose DetectedIssue misses a side'] += not ({f['page'] for f in members} <= issue[1]
                                                                        and {f['fact_id'] for f in members if f['context'] == 'affirmed'} <= issue[2])
    groups = collections.defaultdict(list)
    for f in facts:
        if f['merge_id']:
            groups[f['merge_id']].append(f)
    for g in groups.values():
        if any(f['date'] and 'date_unheaded' not in f['marks'] for f in g) or g[0]['kind'] not in policy.STATES:
            continue
        C['P1 undated merged records'] += 1
        ok = (len({(f['context'], 'stopped' in f['marks']) for f in g}) == 1 and g[0]['context'] in ('affirmed', 'historical')
              and not any('date_inferred' in f['marks'] for f in g) and all(policy.MERGED_UNDATED in f['marks'] for f in g))
        if g[0]['kind'] == 'medication':
            ok = ok and len({(policy.strength(Fact(**f)), policy.name_key(f['value'].get('dose_form'))) for f in g}) == 1 and policy.strength(Fact(**g[0])) is not None
        C['P1 undated merged records that break M5 or lack the mark'] += not ok
    return groups


def check_merges(kind, packet, facts, groups, C):
    """P2 and P3 on one packet."""
    rows, foreign = key_rows(kind, packet)
    found = {f['fact_id']: match(f, rows) for f in facts if f['kind'] in ROW_KINDS and f['page'] not in foreign}
    for g in groups.values():
        for a, b in itertools.combinations(g, 2):
            C['P2 merged pairs'] += 1
            if (a['page'] in foreign) != (b['page'] in foreign):
                C['P2 wrong: two patients'] += 1
                continue
            ra, rb = found.get(a['fact_id']), found.get(b['fact_id'])
            if not ra or not rb:
                C['P2 pairs the key cannot judge'] += 1
            elif record_of(a, ra) == record_of(b, rb):
                C['P2 right'] += 1
            elif not ({R.name_key(n, None) for n in ra['names']} & {R.name_key(n, None) for n in rb['names']}):
                C['P2 wrong: name differs'] += 1
            elif (str(ra['value']), R.unit_key(ra['unit']), ra['date']) != (str(rb['value']), R.unit_key(rb['unit']), rb['date']):
                C['P2 wrong: value, unit or date differs'] += 1
            else:
                C['P2 same print, two records in the key'] += 1
    records = collections.defaultdict(list)
    for f in facts:
        if found.get(f['fact_id']):
            records[f['kind'], record_of(f, found[f['fact_id']])].append(f)
    for members in records.values():
        for a, b in itertools.combinations(members, 2):
            if a['page'] == b['page']:
                continue
            merged = bool(a['merge_id']) and a['merge_id'] == b['merge_id']
            C['P3 pairs of one record'] += 1
            C['P3 pairs of one record merged'] += merged
            if allowed(a, b):
                C['P3 pairs allowed to merge'] += 1
                C['P3 pairs allowed and merged'] += merged


def planted(bundle, what):
    return [f for f in truth_of(bundle)['facts'] if f.get('planted') == what]


def real_run(new, C):
    """P5 and P6 on own_clean."""
    bundles = own_packets()
    for folder in glob.glob(os.path.join(new, 'own_clean', '*')):
        packet = packet_of(folder, 'own_clean')
        facts = J(os.path.join(folder, 'facts.json'))
        verdict = J(os.path.join(folder, 'identity.json'))['verdict']
        text = open(os.path.join(folder, 'conflicts.csv'), encoding='utf-8').read()
        birth = next((line for line in text.splitlines() if ',birth date,' in line), '')
        listed = {int(p) for group in re.findall(r'pages: ([\d, ]+)\)', birth) for p in group.split(', ')}
        for f in planted(bundles[packet], 'dob_conflict'):
            C['P5 planted birth dates'] += 1
            C['P5 planted birth dates: page in conflict and listed'] += verdict.get(str(f['bundle_page'])) == 'conflict' and f['bundle_page'] in listed
        for f in planted(bundles[packet], 'dose_conflict'):
            C['P6 planted doses'] += 1
            here = [x for x in facts if x['kind'] == 'medication' and x['page'] == f['bundle_page']]
            amounts = re.findall(r'\d+(?:\.\d+)?', f['printed'])
            read = [x for x in here if str(x['value'].get('strength_value')) in amounts]
            C['P6 planted doses read'] += bool(read)
            C['P6 planted doses flagged'] += any(x['conflicts'] for x in read)


def key_support(kind, folder, packet, facts, C):
    """Reported without a line: the conflicts found, by type, and whether the answer key shows the same disagreement."""
    rows, foreign = key_rows(kind, packet)
    dob = set()
    if kind != 'dev':
        dob = {f['bundle_page'] for f in planted(own_packets()[packet], 'dob_conflict')}
        if kind == 'spliced':
            for p in sorted(foreign):
                dob = {b + (p <= b) for b in dob}
    with open(os.path.join(folder, 'conflicts.csv'), encoding='utf-8') as fh:
        listed = list(csv.DictReader(fh))
    for entry in listed:
        what = entry['type']
        C[f'conflicts found: {what}'] += 1
        if what == 'birth date':
            pages = {int(p) for group in re.findall(r'pages: ([\d, ]+)\)', entry['values']) for p in group.split(', ')}
            verdict = 'key supports' if pages & dob else 'key does not support'
        else:
            found = [(f, match(f, rows)) for f in facts if entry['conflict'] in f['conflicts'] and f['page'] not in foreign]
            judged = [(f, r) for f, r in found if r]
            if what == 'medicine strength':
                said = {tuple(sorted(re.findall(r'(\d+(?:\.\d+)?) ?(?:MG|MCG|G|UNT|MEQ|mg|mcg|g)\b', ' '.join(r['names']) + ' ' + str(r['value'] or '')))) for _, r in judged}
                differs = len(said - {()}) > 1
            elif what == 'present and absent':
                differs = len({r['context'] for _, r in judged}) > 1
            else:
                differs = len({number(v) for _, r in judged for v in [str(r['value']).split('/')[0]]}) > 1
            verdict = 'key supports' if differs else 'key does not support' if len(judged) == len(found) else 'key cannot judge'
        C[f'conflicts found: {what}, {verdict}'] += 1


def oracle():
    """P4: the key's own values fed to the conflict rules (the rules alone, not the reading)."""
    C = collections.Counter()
    index = s4_code.Index()
    amount = re.compile(r'(\d+(?:\.\d+)?) ?(MG|MCG|G|UNT|MEQ)(/ML|/MG|/ACTUAT|/HR)?(?![A-Za-z])')
    for bundle in own_packets().values():
        truth = truth_of(bundle)
        documents = {}
        for f in truth['facts']:
            documents.setdefault(f['doc_id'], set()).add(f['bundle_page'])
        documents = [dict(doc_id=d, pages=sorted(p)) for d, p in documents.items()]
        facts, rows = [], []
        for n, f in enumerate(truth['facts']):
            if f['type'] not in ROW_KINDS['medication']:
                continue
            parts = [p for p in str(f['printed']).split(' / ') if amount.search(p)]
            if not parts:
                continue
            read = []
            for part in parts:
                m = amount.search(part)
                name = re.sub(r'.*\(|\{.*?\(', '', part[:m.start()]).strip(' {(') or part[:m.start()].strip()
                read.append(dict(name=name, strength_value=m.group(1), strength_unit=m.group(2) + (m.group(3) or '')))
            names = [index.ingredients(r['name']) for r in read]
            value = dict(name=' / '.join(r['name'] for r in read), strength=str(f['printed']), strength_value=read[0]['strength_value'], strength_unit=read[0]['strength_unit'])
            if len(read) > 1:
                value['components'] = read
            if all(names):
                value['ingredients'] = sorted(set().union(*names))
            facts.append(Fact(fact_id=f'K{n}', kind='medication', packet_id=bundle, doc_id=f['doc_id'], page=f['bundle_page'], span_start=n, span_end=n + 1,
                              source_text=str(f['printed']), value=value, context='affirmed'))
            rows.append(f)
        found = policy.run(facts, documents, dict(reference='majority', births={}, swapped=[]))['conflicts']
        flagged = {i for c in found if c['type'] == 'medicine strength' for i in c['facts']}
        planted_ids = {f'K{n}' for n, f in enumerate(truth['facts']) if f.get('planted') == 'dose_conflict'}
        C['planted doses'] += sum(f.get('planted') == 'dose_conflict' for f in truth['facts'])
        C['planted doses flagged'] += len(planted_ids & flagged)
        C['medicine conflicts in the key values that hold no planted row'] += sum(c['type'] == 'medicine strength' and not planted_ids & set(c['facts']) for c in found)

        texts = collections.defaultdict(list)
        labels = dict(patient_name='Patient name: ', birth_date='Date of birth: ', mrn='MRN: ')
        for f in truth['facts']:
            if f['type'] in labels:
                texts[f['bundle_page']].append(labels[f['type']] + str(f['printed']))
            for k in ('printed', 'collected', 'date', 'when'):                  # the other dates a page prints: the day/month clue
                if f['type'] not in labels and identity.NUM.search(str(f.get(k) or '')):
                    texts[f['bundle_page']].append(str(f[k]))
        doc_of = {p: d['doc_id'] for d in documents for p in d['pages']}
        pages = [dict(page=p, doc_id=doc_of[p], text='\n'.join(t)) for p, t in sorted(texts.items())]
        who = identity.analyse(pages)
        birth = list(policy._birth_conflicts(who, doc_of))
        listed = {p for c in birth for p in c['pages']}
        dob = {f['bundle_page'] for f in truth['facts'] if f.get('planted') == 'dob_conflict'}
        variants = {f['bundle_page'] for f in truth['facts'] if f.get('planted') == 'name_variant'} - dob
        C['planted birth dates'] += len(dob)
        C['planted birth dates flagged'] += sum(p in listed and who['verdict'].get(p) == 'conflict' for p in dob)
        C['name-variant pages (no planted date)'] += len(variants)
        C['name-variant pages in identity conflict'] += sum(who['verdict'].get(p) == 'conflict' for p in variants)
        C['right birth-date pages flagged by the day/month rule'] += len(set(who['swapped']) - dob)
    index.close()
    return C


def main():
    global GOLD
    args = sys.argv[1:]
    if '--gold' in args:
        i = args.index('--gold')
        GOLD = args[i + 1] if i + 1 < len(args) else ''
        del args[i:i + 2]
        if os.path.basename(GOLD) != GOLD or not GOLD.endswith('.json'):
            sys.exit('--gold must be a file name such as gold_facts_v2.json')
    old, new = args[:2]
    sealed = paths.get('sealed_test')
    if any(os.path.realpath(p).lower().startswith(os.path.realpath(sealed).lower()) for p in (old, new)):
        sys.exit('REFUSED')
    total = collections.Counter()
    for kind in SETS:
        C = collections.Counter()
        for folder in sorted(glob.glob(os.path.join(new, kind, '*'))):
            before = os.path.join(old, kind, os.path.basename(folder))
            facts = J(os.path.join(folder, 'facts.json'))
            held = J(os.path.join(folder, 'quarantine.json'))['facts']
            groups = check_output(before, folder, facts, held, C)
            check_merges(kind, packet_of(folder, kind), facts, groups, C)
            key_support(kind, folder, packet_of(folder, kind), facts, C)
            was = {f['fact_id'] for f in J(os.path.join(before, 'facts.json')) if f['status'] == 'accepted'}
            now = {f['fact_id'] for f in facts if f['status'] == 'accepted'}
            C['P8 accepted before'] += len(was)
            C['P8 accepted facts moved to review'] += len(was - now)
            C['P8 newly accepted'] += len(now - was)
            if J(os.path.join(folder, 'identity.json'))['reference'] == 'unresolved':
                C['P9 packets whose patient could not be told'] += 1
                C['P9 merged facts in them'] += sum(bool(f['merge_id']) for f in facts)
            validation = os.path.join(folder, 'validation.json')
            if os.path.exists(validation):
                v = J(validation)
                C['P10 packets validated'] += bool(v.get('ran'))
                C['P10 errors'] += v.get('errors', 0)
        print(f'\n== {kind}')
        for k in sorted(C):
            print(f'  {k}: {C[k]}')
        for name, a, b in (('P2 wrong share of judged pairs', ('P2 wrong: two patients', 'P2 wrong: name differs', 'P2 wrong: value, unit or date differs'),
                            ('P2 right', 'P2 same print, two records in the key', 'P2 wrong: two patients', 'P2 wrong: name differs', 'P2 wrong: value, unit or date differs')),
                           ('P3 recall of allowed pairs', ('P3 pairs allowed and merged',), ('P3 pairs allowed to merge',)),
                           ('reported: recall of all pairs of one record', ('P3 pairs of one record merged',), ('P3 pairs of one record',)),
                           ('P8 share moved', ('P8 accepted facts moved to review',), ('P8 accepted before',))):
            top, bottom = sum(C[k] for k in a), sum(C[k] for k in b)
            print(f'  -> {name}: {top} of {bottom}' + (f' = {100 * top / bottom:.2f}%' if bottom else ''))
        total.update(C)
    C = collections.Counter()                                      # the regression chart: no key, counts only
    for folder in glob.glob(os.path.join(new, 'whit', '*')):
        before = os.path.join(old, 'whit', os.path.basename(folder))
        facts, held = J(os.path.join(folder, 'facts.json')), J(os.path.join(folder, 'quarantine.json'))['facts']
        check_output(before, folder, facts, held, C)
        C['accepted before'] += sum(f['status'] == 'accepted' for f in J(os.path.join(before, 'facts.json')))
        C['accepted now'] += sum(f['status'] == 'accepted' for f in facts)
        C['merged records'] += len({f['merge_id'] for f in facts if f['merge_id']})
    print('\n== whit (regression, counts only)')
    for k in sorted(C):
        print(f'  {k}: {C[k]}')
    C = collections.Counter()
    real_run(new, C)
    print('\n== P5, P6 (own clean, real run)')
    for k in sorted(C):
        print(f'  {k}: {C[k]}')
    print('\n== P4 (the key\'s own values)')
    for k, v in sorted(oracle().items()):
        print(f'  {k}: {v}')
    print('\n== all sets')
    for k in sorted(total):
        if k.startswith(('P1', 'P7', 'P9', 'P10')):
            print(f'  {k}: {total[k]}')


if __name__ == '__main__':
    main()
