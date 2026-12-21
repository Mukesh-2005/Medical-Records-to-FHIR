"""docgen.docs_discharge - GENERALISED discharge summary: built from whatever the patient's own stay contains (any diagnosis).
Narrative sentences are generic templates chosen by the kind of problem (cardiac / burn / fracture / neck injury / other).
Template text is NOT a fact and is not in the truth file. Route/frequency of drugs are renderer choices (flagged).
"""
import os, sys, random, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'tools'))
from common import *
from styles import D
from pager import Doc
from docs_lab import finish, safe, HEADER_TOP, RED
from render_lab_report import LAB, PRINT_UNIT, rng as ref_rng, fmt, flag_for

KIND = [('infarction', 'cardiac'), ('coronary', 'cardiac'), ('burn', 'burn'), ('fracture', 'fracture'), ('injury of neck', 'neck'), ('whiplash', 'neck')]
COURSE = {
    'cardiac': ["{He} was monitored on telemetry and treated per the acute coronary syndrome pathway with antiplatelet and anticoagulant therapy.",
                "Cardiac biomarkers were trended and {his} rhythm was monitored continuously throughout the stay."],
    'burn': ["The burn wound was cleansed and dressed daily and monitored for signs of infection; pain was controlled with oral analgesics.",
             "Wound care was provided by the nursing team and the area remained clean and dry without evidence of infection."],
    'fracture': ["The fracture was evaluated with plain radiographs and immobilized; analgesia was provided and orthopedic follow-up was arranged.",
                 "{He} was kept immobilized in a splint, and no neurovascular compromise was noted on serial examinations."],
    'neck': ["Cervical spine precautions were observed and symptoms were managed with analgesics and rest.",
             "Imaging was reviewed and no unstable injury was identified; outpatient physical therapy was recommended."],
    'other': ["This problem was evaluated and managed during the hospitalization with supportive care.",
              "{He} was treated and monitored, and the condition was stable at the time of discharge."],
}
INSTR = {
    'all': ["Take all medications exactly as prescribed and do not stop them without speaking to your doctor.",
            "Keep all follow-up appointments. Bring this summary and your medication list to every visit.",
            "Return to the Emergency Department or call your doctor right away for worsening pain, fever, trouble breathing, fainting, or any new symptom that worries you."],
    'cardiac': ["Follow a heart-healthy, low-sodium diet. Increase activity gradually as tolerated and avoid heavy lifting for two weeks.",
                "Do not smoke. Report chest pain, pressure, or shortness of breath immediately."],
    'burn': ["Keep the wound clean and covered with a fresh dressing as shown. Watch for increasing redness, swelling, drainage, or fever.",
             "Avoid sun exposure to the healing area and do not break blisters."],
    'fracture': ["Keep the splint clean and dry and do not put weight on the injured limb until cleared. Elevate the limb to reduce swelling.",
                 "Report numbness, tingling, blue or cold fingers or toes."],
    'neck': ["Avoid heavy lifting and sudden neck movements until symptoms settle. Use heat or cold packs as directed.",
             "Begin the physical therapy exercises you were taught once your doctor approves."],
    'other': ["Rest and increase activity gradually. Follow the diet your care team recommended."],
}
FOLLOW = {'cardiac': 'Follow up with cardiology in 1-2 weeks and with the primary care physician in 2 weeks.',
          'burn': 'Follow up with the wound care clinic in 3-5 days and with the primary care physician in 2 weeks.',
          'fracture': 'Follow up with orthopedics in 1 week for repeat imaging and with the primary care physician in 2 weeks.',
          'neck': 'Follow up with the primary care physician in 1 week; physical therapy referral provided.',
          'other': 'Follow up with the primary care physician in 1-2 weeks.'}


def kind_of(ep):
    txt = ' '.join(d['printed'].lower() for d in ep['dx'])
    return next((k for key, k in KIND if key in txt), 'other')


def build_discharge(P, st, outdir, ep=None):
    ep = ep or get_episode(P)
    if not ep or not ep['dx']: return None
    W, org = st['words'], st['orgs']
    dd = lambda iso: D(st, 'dc', iso)
    name = fmt_name(P.first, P.middle, P.last, st['name']['dc'])
    mrn = make_id(st['ids']['mrn_hosp'], P.id, 'hosp', st['key'])
    visit = make_id(st['ids']['reg'], ep['imp']['id'], st['key'])
    rng = random.Random(int(hashlib.md5((P.id + st['key']).encode()).hexdigest()[:8], 16))
    kind = kind_of(ep); He, his, him = P.pron
    age = P.age_at(ep['adm_date'])
    doc = Doc(st, HEADER_TOP[st['header']])
    doc.kv([[(W['patient'], name), (W['admit'], dd(ep['adm_date']))], [(W['dob'], dd(P.dob)), (W['discharge'], dd(ep['dis_date']))],
            [(f"{W['sex']} / {W['age']}", f"{P.sex.capitalize()} / {age} yrs"), (W['los'], f"{max(ep['los'], 1)} day" + ('s' if ep['los'] > 1 else ''))],
            [(W['mrn'], mrn), (W['attending'], ep['attending'])], [(W['disposition'], 'Home'), ('Visit No.', visit)]], boxed=(st['header'] != 'plain'))
    doc.fact([dict(type='patient_name', printed=name), dict(type='birth_date', printed=dd(P.dob), iso=P.dob), dict(type='gender', printed=P.sex.capitalize(), value=P.sex),
              dict(type='mrn', printed=mrn), dict(type='admission_date', printed=dd(ep['adm_date']), iso=ep['adm_date']), dict(type='discharge_date', printed=dd(ep['dis_date']), iso=ep['dis_date']),
              dict(type='attending', printed=ep['attending']), dict(type='visit_number', printed=visit)])

    doc.heading(W['dc_dx'])
    for i, d in enumerate(ep['dx'][:8], 1):
        doc.para(f"{i}.  {d['printed']}" + ('   (principal)' if d['principal'] else ''), indent=6, gap=1,
                 facts=[dict(type='condition', system='SNOMED', code=d['code'], fhir_display=d['display'], printed=d['printed'], resource_id=d['id'], principal=d['principal'])])
    if ep['history']:
        doc.heading(W['dc_hist'])
        for h in ep['history'][:8]:
            doc.para(f"{h['printed']}" + (f" (since {h['onset'][:4]})" if h['onset'] else ''), bullet='\u2022', indent=6, gap=1,
                     facts=[dict(type='history_condition', system='SNOMED', code=h['code'], fhir_display=h['display'], printed=h['printed'], onset=h['onset'], resource_id=h['id'])])
    if ep['procs']:
        doc.heading(W['dc_proc'])
        for p in ep['procs']:
            doc.para(p['printed'], bullet='\u2022', indent=6, gap=1, facts=[dict(type='procedure', system='SNOMED', code=p['code'], fhir_display=p['display'], printed=p['printed'], resource_id=p['id'])])
    doc.heading(W['dc_allergy'])
    seen = set(); als = [a for a in ep['allergies'] if not (a['printed'].lower() in seen or seen.add(a['printed'].lower()))]
    if als:
        for a in als[:10]:
            doc.para(a['printed'], bullet='\u2022', indent=6, gap=1, facts=[dict(type='allergy', system='SNOMED', code=a['code'], fhir_display=a['display'], printed=a['printed'], resource_id=a['id'])])
    else:
        doc.para('No known drug allergies (NKDA).', facts=[dict(type='allergy', printed='NKDA', none_recorded=True)])

    prior = prior_meds(P, ep)
    if prior:
        doc.heading(W['dc_priormeds'])
        for m in prior[:8]:
            pn = med_words(m['display'], st['key'] != 'L2')[0]
            doc.para(pn, bullet='•', indent=6, gap=1, facts=[dict(type='medication_prior', system='RxNorm', code=m['code'], fhir_display=m['display'], printed=pn, resource_id=m['id'])])

    # ---- hospital course (templates; the facts named in it are real)
    doc.heading(W['dc_course'])
    reason = (ep['reason'] or ep['dx'][0]['printed']); reason = reason[0].lower() + reason[1:]
    plist = [p['printed'].lower() for p in ep['procs'][:5]]
    given = [med_words(g['display'], False)[0].split(' ')[0].lower() for g in ep['given']][:6]
    txt = f"{P.title} {P.last} is a {age}-year-old {P.sex} who " + (f"presented to the Emergency Department on {dd(ep['er']['period']['start'][:10])} with {reason}. " if ep['er'] else f"was admitted on {dd(ep['adm_date'])} with {reason}. ")
    txt += (f"{He} underwent " + ', '.join(plist[:-1]) + (' and ' if len(plist) > 1 else '') + plist[-1] + '. ') if plist else f"{He} was evaluated by the care team. "
    doc.para(txt)
    if given:
        doc.para('Medications administered during the stay included ' + (', '.join(given[:-1]) + ' and ' + given[-1] if len(given) > 1 else given[0]) + '.',
                 facts=[dict(type='medication_given', system='RxNorm', code=g['code'], fhir_display=g['display'], printed=med_words(g['display'], False)[0].split(' ')[0].lower()) for g in ep['given'][:6]])
    for i, d in enumerate(ep['dx'][:5], 1):
        doc.para(f"Problem {i}: {d['printed']}. " + rng.choice(COURSE[kind]).format(He=He, his=his, him=him))
    if ep['history']:
        doc.para('Past medical history is notable for ' + ', '.join(h['printed'].lower() for h in ep['history'][:5]) + '. Home therapy was reviewed and reconciled at discharge.')
    doc.para(f"{He} remained clinically stable and was discharged home on {dd(ep['dis_date'])} in good condition on the medications listed below.")
    ndays = max(1, min(ep['los'] + 1, 4)); day0 = datetime.date.fromisoformat(ep['adm_date'])
    doc.heading(W['dc_daily'])
    for i in range(ndays):
        dte = (day0 + datetime.timedelta(days=i)).isoformat()
        line = ('Admitted; initial evaluation completed and treatment started.' if i == 0 else
                'Discharge planning completed; patient and family educated; discharged.' if i == ndays - 1 else 'Remained stable; treatment continued and response monitored.')
        doc.para(f"Hospital day {i + 1} ({dd(dte)}): {line}", bullet='•', indent=6, gap=2)
    vit = latest_vitals(P, ep)
    if vit:
        doc.heading(W['dc_vitals'])
        doc.table([('Measurement', 170, 'l'), ('Value', 90, 'r'), ('Unit', 80, 'l'), ('Recorded', 110, 'l')],
                  [dict(cells=[v['label'], v['value'], v['unit'], dd(v['date'])],
                        facts=[dict(type='vital_sign', system='LOINC', code=v['code'], printed_name=v['label'], value_printed=v['value'], unit=v['unit'], date=v['date'], resource_id=v['id'])]) for v in vit])

    # ---- pertinent results
    rows = []
    for o in ep['labs']:
        c = next((x for x in o['code']['coding'] if x['system'] == 'http://loinc.org'), o['code']['coding'][0]); code = c['code']
        kn = LAB.get(code)
        if not kn: continue
        v, u = o['valueQuantity']['value'], o['valueQuantity'].get('unit', ''); lo, hi = ref_rng(code, P.sex); fl = flag_for(v, lo, hi)
        rows.append((not fl, dict(cells=[kn[0], fmt(v), PRINT_UNIT.get(u, u), fl], bold=bool(fl), colors={3: RED} if fl else {},
                                  facts=[dict(type='lab_mention', system='LOINC', code=code, printed_name=kn[0], value=v, value_printed=fmt(v), ucum_unit=u, flag=fl, resource_id=o['id'])])))
    rows.sort(key=lambda r: r[0]); rows = [r[1] for r in rows[:12]]
    if rows:
        doc.heading(W['dc_results'])
        doc.table([('Test', 190, 'l'), ('Result', 80, 'r'), ('Units', 90, 'l'), ('Flag', 50, 'c')], rows)

    # ---- discharge medications
    doc.heading(W['dc_meds'])
    mr = []
    for m in ep['dc_meds'][:14]:
        pn, dose, route, freq, brand = med_words(m['display'], st['key'] != 'L2')
        mr.append(dict(cells=[pn, dose, route, freq],
                       facts=[dict(type='medication', system='RxNorm', code=m['code'], fhir_display=m['display'], printed=pn, dose=dose, route=route, frequency=freq, status='active',
                                   route_frequency_source='renderer_assumption (Synthea says only "Take as needed")', resource_id=m['id'])]))
    if mr:
        c = W['dc_med_cols']; doc.table([(c[0], 245, 'l'), (c[1], 80, 'l'), (c[2], 50, 'l'), (c[3], 130, 'l')], mr)
    else:
        doc.para('No new medications were prescribed at discharge.', facts=[dict(type='no_discharge_medications', printed='No new medications')])

    if ep['immunizations']:
        doc.heading(W['dc_immun'])
        for v in ep['immunizations']:
            doc.para(f"{dd(v['date'])}   {v['display']}", bullet='\u2022', indent=6, gap=1,
                     facts=[dict(type='immunization', system='CVX', code=v['code'], fhir_display=v['display'], printed=v['display'], date=v['date'], resource_id=v['id'])])
    doc.heading(W['dc_followup'])
    doc.para(FOLLOW[kind])
    doc.heading(W['dc_instr'])
    for t in INSTR[kind] + INSTR['all']: doc.para(t, bullet='\u2022', indent=6, gap=3)
    doc.space(10); doc.ensure(50)
    doc.line(doc.L, doc.y, doc.L + 210, doc.y, 0.6)
    doc.text(doc.L, doc.y - 13, f"{ep['attending']}, MD   -   {W['dc_sign']}", doc.fam['body'], st['size'])
    doc.text(doc.L, doc.y - 26, f"Electronically signed {dd(ep['dis_date'])}", doc.fam['body'], st['size'] - 1, italic=True)
    doc.fact([dict(type='attending_signature', printed=ep['attending'])])
    hdr = dict(org=org['hospital'], addr=org['hosp_addr'], title=W['dc_title'], right=f"Visit: {visit}", patient_line=f"{name}    {W['dob']} {dd(P.dob)}    {W['mrn']} {mrn}")
    return finish(doc, P, st, outdir, 'discharge_summary_' + safe(visit), 'discharge_summary', hdr, f"{name}   {W['mrn']} {mrn}   {W['dc_title']}",
                  extra=dict(printed_name=name, printed_mrn=mrn, visit_number=visit, problem_kind=kind,
                             episode=dict(er_encounter_id=(ep['er'] or {}).get('id'), inpatient_encounter_id=ep['imp']['id'], admission=ep['adm'], discharge=ep['dis']),
                             note='narrative sentences are generic templates (not facts); route/frequency are renderer assumptions'))
