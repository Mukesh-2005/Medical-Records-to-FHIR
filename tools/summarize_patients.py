"""Turn each Synthea FHIR patient file into a short, human-readable summary."""
import os
import json, glob, os, collections, sys
sys.stdout.reconfigure(encoding='utf-8')
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'synthea', 'output_batch', 'fhir')
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'summaries')
os.makedirs(OUT, exist_ok=True)

def disp(cc):
    if not cc: return '?'
    c = (cc.get('coding') or [{}])[0]
    return f"{cc.get('text') or c.get('display','?')}  [{c.get('system','').split('/')[-1]} {c.get('code','')}]"

index = []
for f in sorted(x for x in glob.glob(f'{SRC}/*.json') if not os.path.basename(x).startswith(('hospital','practitioner'))):
    b = json.load(open(f, encoding='utf-8'))
    R = collections.defaultdict(list)
    for e in b['entry']: R[e['resource']['resourceType']].append(e['resource'])
    p = R['Patient'][0]
    n = p['name'][0]; name = ' '.join(n['given'] + [n['family']])
    L = [f"PATIENT: {name}", f"  born {p['birthDate']}, {p['gender']}, "
         f"{'DECEASED ' + p['deceasedDateTime'][:10] if 'deceasedDateTime' in p else 'alive'}",
         f"  file: {os.path.basename(f)} ({os.path.getsize(f)/1e6:.1f} MB)", "",
         "RESOURCE COUNTS: " + ', '.join(f'{k}={len(v)}' for k, v in sorted(R.items(), key=lambda x: -len(x[1])))]
    enc = sorted(R['Encounter'], key=lambda r: r['period']['start'])
    L += ["", f"ENCOUNTERS ({len(enc)}) - first 3 and last 3:"]
    for r in enc[:3] + enc[-3:]:
        L.append(f"  {r['period']['start'][:10]}  {r.get('class',{}).get('code','')}  {disp(r.get('type',[{}])[0])}")
    L += ["", f"CONDITIONS ({len(R['Condition'])}):"]
    for r in sorted(R['Condition'], key=lambda r: r.get('onsetDateTime', ''))[:15]:
        L.append(f"  {r.get('onsetDateTime','')[:10]}  {r['clinicalStatus']['coding'][0]['code']:9} {disp(r['code'])}")
    L += ["", f"MEDICATIONS ({len(R['MedicationRequest'])}) - distinct:"]
    seen = {}
    byurl = {e.get('fullUrl'): e['resource'] for e in b['entry']}
    for r in R['MedicationRequest']:
        m = r.get('medicationCodeableConcept') or byurl.get(r.get('medicationReference', {}).get('reference'), {}).get('code')
        seen.setdefault(disp(m), r['status'])
    for k, v in list(seen.items())[:15]: L.append(f"  {v:10} {k}")
    L += ["", f"ALLERGIES ({len(R['AllergyIntolerance'])}):"] + [f"  {disp(r['code'])}" for r in R['AllergyIntolerance'][:10]]
    labs = [r for r in R['Observation'] if r.get('valueQuantity') and
            r['category'][0]['coding'][0]['code'] == 'laboratory']
    L += ["", f"LAB RESULTS ({len(labs)}) - 8 most recent:"]
    for r in sorted(labs, key=lambda r: r['effectiveDateTime'])[-8:]:
        q = r['valueQuantity']
        L.append(f"  {r['effectiveDateTime'][:10]}  {disp(r['code'])} = {q['value']:.1f} {q.get('unit','')}")
    open(f"{OUT}/{os.path.basename(f)[:-5]}.txt", 'w', encoding='utf-8').write('\n'.join(L))
    index.append((len(b['entry']), name, p['birthDate'], len(enc), len(R['Condition']), len(labs), os.path.basename(f)))

index.sort()
with open(f'{OUT}/_INDEX.txt', 'w', encoding='utf-8') as o:
    o.write(f"{'entries':>8} {'encs':>5} {'conds':>5} {'labs':>6}  {'born':10}  name\n")
    for e, nm, bd, ne, nc, nl, fn in index: o.write(f"{e:8} {ne:5} {nc:5} {nl:6}  {bd}  {nm}\n")
print(f'{len(index)} summaries written to {OUT}')
