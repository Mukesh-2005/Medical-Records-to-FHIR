"""Coverage-contract audit (read-only). Usage: python tools/contract_audit.py [fhir_folder ...]
Reports exact counts per family, the 3-round split, code systems and entity types present.
Writes stage_out-style report to audit_out/contract_audit.json and .md. Does not touch any data."""
import json, glob, os, sys, collections
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(__file__))
from variety_scan import family

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT = json.load(open(os.path.join(ROOT, 'tools', 'coverage_contract.json'), encoding='utf-8'))
# contract family name -> label produced by variety_scan.family()
MAP = {'heart_attack': 'heart attack', 'heart_failure': 'heart failure', 'injury': 'injury', 'colon_cancer': 'colon cancer',
       'lung_cancer': 'lung cancer', 'heart_valve_disease': 'heart valve disease', 'appendicitis': 'appendicitis',
       'copd_chronic_lung': 'chronic lung disease', 'stroke_neuro': 'neurological', 'infection': 'infection'}
DEFAULT = [os.path.join(ROOT, 'synthea', d, 'fhir') for d in ('output_variety', 'output_variety2')]


def usable_stays(R):
    """G2 stay quality: inpatient stay with a same-day ER visit preferred but optional (as get_episode does), a real '(disorder)' diagnosis, >=3 content items."""
    enc = R['Encounter']; ers = [e for e in enc if e['class']['code'] == 'EMER']; out = []
    for imp in (e for e in enc if e['class']['code'] == 'IMP'):
        d = imp['period']['start'][:10]
        er = next((e for e in ers if e['period']['start'][:10] == d), None)
        ids = [imp['id']] + ([er['id']] if er else [])
        link = lambda k: [r for r in R[k] if any(r.get('encounter', {}).get('reference', '').endswith(i) for i in ids)]
        reasons = [rc['coding'][0]['display'] for e in (imp, er) if e for rc in (e.get('reasonCode') or [])]
        dis = [c['code']['coding'][0]['display'] for c in link('Condition') if c['code']['coding'][0]['display'].endswith('(disorder)')]
        cand = [r for r in reasons if r.endswith('(disorder)')] or dis
        content = len(link('Procedure')) + len(link('MedicationRequest')) + len(link('Observation'))
        if cand and content >= 3: out.append((d, family(cand[0]), cand[0], content))
    return out


def main(folders):
    fam_pat = collections.defaultdict(list); sys_count = collections.Counter(); res_count = collections.Counter(); sys_codes = collections.defaultdict(set)
    n = 0; no_stay = 0; has = collections.Counter()
    for fol in folders:
        for f in sorted(glob.glob(os.path.join(fol, '*.json'))):
            if os.path.basename(f).startswith(('hospital', 'practitioner')): continue
            n += 1; b = json.load(open(f, encoding='utf-8')); R = collections.defaultdict(list)
            for e in b['entry']: R[e['resource']['resourceType']].append(e['resource'])
            for k, v in R.items(): res_count[k] += len(v)
            for k in ('AllergyIntolerance', 'Immunization', 'DiagnosticReport', 'DocumentReference', 'Procedure', 'MedicationRequest'):
                if R[k]: has[k] += 1
            for e in b['entry']:
                def walk(o):
                    if isinstance(o, dict):
                        if 'coding' in o:
                            for c in o['coding']:
                                if c.get('system') and c.get('code'): sys_count[c['system']] += 1; sys_codes[c['system']].add(c['code'])
                        for v in o.values(): walk(v)
                    elif isinstance(o, list):
                        for v in o: walk(v)
                walk(e['resource'])
            st = usable_stays(R)
            if not st: no_stay += 1; continue
            fams = collections.Counter(s[1] for s in st)
            fam_pat[fams.most_common(1)[0][0]].append((os.path.basename(f), len(st), st[0][2]))
    # 3-round split: deterministic round-robin per family, no patient in two rounds
    rows = []; rounds = {1: [], 2: [], 3: []}; gates = {}
    for fm in CONTRACT['families']:
        label = MAP[fm['name']]; pool = fam_pat.get(label, [])
        take = pool[:fm['quota']]
        for i, p in enumerate(take): rounds[i % 3 + 1].append((fm['name'], p[0]))
        got = len(take)
        status = 'OK' if got >= fm['quota'] else ('BELOW QUOTA (>= min)' if got >= fm.get('min_or_drop', 4) else 'DROP / LOG IN FAILURES.md')
        rows.append(dict(family=fm['name'], tier=fm['tier'], quota=fm['quota'], pool=len(pool), selected=got, per_round=[sum(1 for r in rounds[k] if r[0] == fm['name']) for k in (1, 2, 3)], status=status))
    all_p = [p for r in rounds.values() for _, p in r]
    gates['G1 family quotas'] = 'PASS' if all(r['status'] == 'OK' for r in rows) else 'FAIL: ' + ', '.join(r['family'] for r in rows if r['status'] != 'OK')
    gates['G4 no patient in two rounds'] = 'PASS' if len(all_p) == len(set(all_p)) else 'FAIL'
    gates['G4 every selected family in every round'] = 'PASS' if all(min(r['per_round']) > 0 for r in rows if r['selected'] >= 3) else 'FAIL: ' + ', '.join(r['family'] for r in rows if 0 < r['selected'] < 3 or (r['selected'] >= 3 and min(r['per_round']) == 0))
    out = dict(patients_scanned=n, patients_without_usable_stay=no_stay, families=rows, rounds={k: len(v) for k, v in rounds.items()},
               round_members={str(k): v for k, v in rounds.items()}, resource_types=dict(res_count), patients_with=dict(has),
               code_systems={s.split('/')[-1] or s: dict(uses=c, distinct=len(sys_codes[s])) for s, c in sys_count.most_common()},
               gates=gates)
    os.makedirs(os.path.join(ROOT, 'audit_out'), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, 'audit_out', 'contract_audit.json'), 'w', encoding='utf-8'), indent=1)
    print(f'patients scanned: {n} | without a usable stay: {no_stay}')
    print(f'{"family":22}{"tier":>5}{"quota":>6}{"pool":>6}{"chosen":>7}  rounds   status')
    for r in rows: print(f'{r["family"]:22}{r["tier"]:>5}{r["quota"]:>6}{r["pool"]:>6}{r["selected"]:>7}  {r["per_round"]}  {r["status"]}')
    print('round sizes:', out['rounds'])
    print('\ncode systems present (uses / distinct codes):')
    for s, v in out['code_systems'].items(): print(f'  {s:35}{v["uses"]:>8}{v["distinct"]:>6}')
    print('\nresource types (total):', {k: v for k, v in sorted(res_count.items(), key=lambda kv: -kv[1])})
    print('patients having:', dict(has))
    print('\ngates:'); [print(' ', k, '->', v) for k, v in gates.items()]


if __name__ == '__main__':
    main(sys.argv[1:] or DEFAULT)
