"""How many REAL disease families (usable hospital stays) does a Synthea batch contain? Scans one or more FHIR folders."""
import json, glob, collections, sys, os, re
sys.stdout.reconfigure(encoding='utf-8')
FAMILY = [('myocardial infarction', 'heart attack'), ('heart failure', 'heart failure'), ('valve', 'heart valve disease'), ('coronary', 'coronary disease'),
          ('lung', 'lung cancer'), ('colon', 'colon cancer'), ('breast', 'breast cancer'), ('myeloma|leukemia|lymphoma', 'blood cancer'), ('neoplasm|carcinoma|malignan', 'other cancer'),
          ('emphysema|obstructive|copd|asthma|bronch', 'chronic lung disease'), ('appendicitis', 'appendicitis'), ('drug abuse|opioid|alcohol|substance|dependence', 'substance use'),
          ('kidney|renal', 'kidney disease'), ('fracture|injury|burn|whiplash|sprain|rupture|tear', 'injury'), ('pregnan', 'pregnancy problem'),
          ('sepsis|pneumonia|infection|cellulitis|urinary', 'infection'), ('stroke|cerebr|epilep|dementia|seizure', 'neurological'), ('diabet|neuropath', 'diabetes complication')]


def family(text):
    t = text.lower()
    return next((f for pat, f in FAMILY if re.search(pat, t)), 'other disease')


def scan(folders):
    fam_pat = collections.defaultdict(set); fam_stays = collections.Counter(); n = 0; rejected = collections.Counter()
    for fol in folders:
        for f in glob.glob(os.path.join(fol, '*.json')):
            if os.path.basename(f).startswith(('hospital', 'practitioner')): continue
            n += 1
            b = json.load(open(f, encoding='utf-8'))
            R = collections.defaultdict(list)
            for e in b['entry']: R[e['resource']['resourceType']].append(e['resource'])
            enc = R['Encounter']; ers = [e for e in enc if e['class']['code'] == 'EMER']
            for imp in (e for e in enc if e['class']['code'] == 'IMP'):
                d = imp['period']['start'][:10]
                er = next((e for e in ers if e['period']['start'][:10] == d), None)
                ids = [imp['id']] + ([er['id']] if er else [])
                link = lambda k: [r for r in R[k] if any(r.get('encounter', {}).get('reference', '').endswith(i) for i in ids)]
                reasons = [rc['coding'][0]['display'] for e in (imp, er) if e for rc in (e.get('reasonCode') or [])]
                dis = [c['code']['coding'][0]['display'] for c in link('Condition') if c['code']['coding'][0]['display'].endswith('(disorder)')]
                cand = [r for r in reasons if r.endswith('(disorder)')] or dis
                if not cand: rejected['no real disease (situation / finding / procedure only)'] += 1; continue
                content = len(link('Procedure')) + len(link('MedicationRequest')) + len(link('Observation'))
                if content < 3: rejected['stay has almost no content'] += 1; continue
                fam = family(cand[0]); fam_pat[fam].add(f); fam_stays[fam] += 1
    return n, fam_pat, fam_stays, rejected


if __name__ == '__main__':
    for label, folders in (('batch A (253 patients)', ['output_variety/fhir']), ('A + B (498 patients)', ['output_variety/fhir', 'output_variety2/fhir'])):
        n, fp, fs, rej = scan(folders)
        print(f'\n=== {label}: usable disease families = {len(fp)} | families with >=5 patients = {sum(1 for v in fp.values() if len(v) >= 5)} | with >=10 = {sum(1 for v in fp.values() if len(v) >= 10)}')
        for k, v in sorted(fp.items(), key=lambda kv: -len(kv[1])): print(f'   {len(v):3} patients ({fs[k]:3} stays)  {k}')
        print('   rejected stays:', dict(rej))
