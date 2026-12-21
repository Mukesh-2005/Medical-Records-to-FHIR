"""docgen.docs_radiology - radiology / cardiac-imaging reports for the imaging that exists in the patient's own record
(chest X-ray, echocardiogram, coronary angiography, extremity X-ray, dental bitewings). Synthea has NO imaging reports, so the
findings, impressions and measurements are written here from templates (source = renderer_generated in the truth file).
The exam itself (type, SNOMED code, date) is real. Content depends on the patient only, so the same patient reads the same in L1/L2/L3.
"""
import os, sys, random, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from styles import D
from pager import Doc
from docs_lab import finish, safe, HEADER_TOP
from docs_discharge import kind_of

READERS = {'L1': {'rad': 'Priya Nair, MD (Diagnostic Radiology)', 'cardio': 'Daniel Okeke, MD (Cardiology)'},
           'L2': {'rad': 'Helen Marsh, MD', 'cardio': 'Anil Rao, MD, FACC'},
           'L3': {'rad': 'R. Castellano, MD', 'cardio': 'M. Feldman, MD'}}
GEN = dict(source='renderer_generated')


def content(kind, P, ep, exam, rng):
    inep = ep is not None and exam.get('enc') in ep['ids']
    cardiac = inep and kind_of(ep) == 'cardiac'
    fx = inep and kind_of(ep) == 'fracture'
    He, his, him = P.pron
    generic = {'cxr': 'Routine chest evaluation', 'echo': 'Cardiac evaluation', 'angio': 'Chest pain; evaluate for coronary disease', 'xray_ext': 'Pain after injury', 'dental': 'Routine dental examination'}
    reason = (ep['reason'] if inep and ep.get('reason') else generic.get(kind, 'Routine evaluation'))
    if kind == 'cxr':
        return dict(name='XR CHEST, 2 VIEWS (PA AND LATERAL)', ind=f'{reason[0].upper() + reason[1:]}. Evaluate for acute cardiopulmonary process.',
                    tech='Frontal and lateral views of the chest were obtained in the radiology department.', comp='None available.',
                    find=[('Lungs', ['The lungs are well expanded.'] + (['There is mild pulmonary vascular congestion without focal consolidation.'] if cardiac else ['There is no focal consolidation, mass or nodule.'])),
                          ('Pleura', ['No pleural effusion or pneumothorax is seen.']),
                          ('Heart and mediastinum', [rng.choice(['The cardiac silhouette is at the upper limit of normal in size.', 'The cardiac silhouette is normal in size.']), 'The mediastinal and hilar contours are unremarkable.']),
                          ('Bones and soft tissues', ['No acute osseous abnormality is identified.', 'The visualized upper abdomen is unremarkable.'])],
                    imp=(['Mild pulmonary vascular congestion with borderline cardiomegaly.'] if cardiac else []) + ['No focal consolidation, pleural effusion or pneumothorax.'] + (['No acute osseous abnormality.'] if not cardiac else []),
                    meas=[], recs=['Clinical correlation. Follow-up imaging only if symptoms persist or worsen.'], who='rad')
    if kind == 'echo':
        ef = rng.choice([40, 45, 50]) if cardiac else rng.choice([55, 60, 65])
        meas = [('LVEF (visual estimate)', ef, '%', '%', '10230-1'), ('LV internal diameter, diastole', round(rng.uniform(4.4, 5.6), 1), 'cm', 'cm', None),
                ('LV internal diameter, systole', round(rng.uniform(2.8, 4.0), 1), 'cm', 'cm', None), ('Interventricular septum, diastole', round(rng.uniform(0.8, 1.2), 1), 'cm', 'cm', None),
                ('Left atrial diameter', round(rng.uniform(3.0, 4.2), 1), 'cm', 'cm', None), ('RV systolic pressure (estimated)', rng.randint(24, 38), 'mmHg', 'mm[Hg]', None)]
        lv = f'Left ventricular systolic function is {"mildly reduced" if ef < 55 else "normal"}, with an ejection fraction of approximately {ef}%.'
        return dict(name='ECHOCARDIOGRAM, TRANSTHORACIC, COMPLETE', ind=f'{reason[0].upper() + reason[1:]}. Assess ventricular function and valves.',
                    tech='Complete transthoracic echocardiogram with 2D imaging, M-mode, color flow and spectral Doppler. Image quality was adequate.', comp='None available.',
                    find=[('Left ventricle', ['The left ventricular cavity size is normal.', lv] + (['There is hypokinesis of the anterior wall and apex.'] if cardiac else ['There are no regional wall motion abnormalities.'])),
                          ('Right ventricle', ['The right ventricle is normal in size with normal systolic function.']),
                          ('Atria', ['The left and right atria are normal in size.', 'No intracardiac thrombus is seen.']),
                          ('Valves', ['The aortic valve is trileaflet and opens well. There is no significant stenosis or regurgitation.', 'The mitral valve leaflets are thin with trace regurgitation.',
                                      'The tricuspid and pulmonic valves are structurally normal.']),
                          ('Great vessels', ['The aortic root and ascending aorta are normal in caliber.', 'The inferior vena cava is normal in size with normal respiratory collapse.']),
                          ('Pericardium', ['There is no pericardial effusion.'])],
                    imp=[lv.replace('with an ejection fraction of approximately', 'LVEF approximately').replace('Left ventricular systolic function is', 'LV systolic function:'),
                         ('Anterior and apical hypokinesis, consistent with the clinical history.' if cardiac else 'No regional wall motion abnormality.'), 'No significant valvular disease. No pericardial effusion.'],
                    meas=meas, recs=['Clinical correlation. Repeat echocardiography in 3 months if function was reduced.'], who='cardio')
    if kind == 'angio':
        sev = cardiac
        vessels = [('Left main', 'Normal', '0%', 'TIMI 3'), ('LAD', 'Severe stenosis' if sev else 'Mild irregularities', f'{rng.choice([90, 95, 99])}%' if sev else '20%', 'TIMI 1' if sev else 'TIMI 3'),
                   ('Left circumflex', 'Mild disease', '30%', 'TIMI 3'), ('Right coronary', 'Mild disease', '25%', 'TIMI 3')]
        return dict(name='ANGIOGRAPHY OF CORONARY ARTERIES (LEFT HEART CATHETERIZATION)', ind=f'{reason[0].upper() + reason[1:]}. Define coronary anatomy.',
                    tech='Selective coronary angiography was performed via the radial approach after local anesthesia and conscious sedation. Iodinated contrast was used. Fluoroscopy time was 6.2 minutes.',
                    comp='None available.',
                    find=[('Hemodynamics', ['Aortic pressure at baseline was 128/76 mmHg. Left ventricular end-diastolic pressure was 18 mmHg.']),
                          ('Left main', ['The left main coronary artery is angiographically normal.']),
                          ('Left anterior descending', ['There is a severe stenosis in the proximal vessel with reduced antegrade flow.' if sev else 'There are mild luminal irregularities without flow-limiting stenosis.']),
                          ('Left circumflex', ['The left circumflex artery has mild non-obstructive disease. The obtuse marginal branches are patent.']),
                          ('Right coronary artery', ['The right coronary artery is dominant with mild non-obstructive disease. The posterior descending artery is patent.']),
                          ('Complications', ['No access-site or procedural complications were observed. The patient tolerated the procedure well.'])],
                    imp=[('Severe proximal LAD stenosis consistent with the culprit lesion.' if sev else 'No flow-limiting coronary artery disease.'), 'Mild non-obstructive disease of the left circumflex and right coronary arteries.',
                         'Elevated left ventricular end-diastolic pressure.'],
                    meas=[], vessels=vessels, recs=['Medical therapy and risk-factor modification. Cardiology follow-up in 1-2 weeks.'], who='cardio')
    if kind == 'xray_ext':
        bone = 'humerus' if 'humerus' in exam['printed'].lower() else 'clavicle'
        return dict(name=f'XR {bone.upper()}, 2 VIEWS', ind=f'{reason[0].upper() + reason[1:]}. Pain after injury; evaluate for fracture.',
                    tech=f'AP and lateral views of the {bone} were obtained.', comp='None available.',
                    find=[('Bones', [f'There is an acute fracture of the {bone} with mild displacement.' if fx else f'The {bone} is intact without acute fracture or dislocation.',
                                     'Bone mineralization is normal.' if not fx else 'Bone mineralization appears mildly decreased.']),
                          ('Joints', ['The adjacent joints are congruent.']), ('Soft tissues', ['Mild soft tissue swelling is present.' if fx else 'The soft tissues are unremarkable.'])],
                    imp=[f'Acute fracture of the {bone}.' if fx else f'No acute fracture of the {bone}.'], meas=[],
                    recs=['Immobilization and orthopedic follow-up.' if fx else 'Clinical correlation.'], who='rad')
    return dict(name='DENTAL BITEWING RADIOGRAPHS (4 FILMS)', ind='Routine dental examination.', tech='Four bitewing films were obtained.', comp='None available.',
                find=[('Teeth', ['No interproximal carious lesions are identified.', 'Existing restorations are intact.']), ('Bone', ['Alveolar bone levels are within normal limits.'])],
                imp=['No radiographic evidence of caries. Normal alveolar bone levels.'], meas=[], recs=['Routine dental follow-up in 6 months.'], who='rad')


def build_radiology(P, st, outdir, ep=None, exam=None):
    ep = ep or get_episode(P)
    exams = [exam] if exam else imaging_exams(P, ep)
    out = []
    for ex in exams:
        out.append(build_one(P, st, outdir, ep, ex))
    return out


def build_one(P, st, outdir, ep, ex):
    W, org = st['words'], st['orgs']
    rng = random.Random(int(hashlib.md5((P.id + ex['kind']).encode()).hexdigest()[:8], 16))
    cont = content(ex['kind'], P, ep, ex, rng)
    dd = lambda iso: D(st, 'rad', iso)
    name = fmt_name(P.first, '', P.last, st['name']['rad'])
    mrn = make_id(st['ids']['mrn_hosp'], P.id, 'hosp', st['key'])
    acc = make_id(st['ids']['rad'], P.id, ex['id'], st['key'])
    start = ex['start'] or (ep['adm'] if ep else P.dob + 'T00:00:00')
    edate = start[:10]; age = P.age_at(edate)
    rep_iso = (datetime.date.fromisoformat(edate) + datetime.timedelta(days=1)).isoformat()
    ordering = (ep or {}).get('attending', 'Staff Physician')
    reader = READERS[st['key']][cont['who']]
    doc = Doc(st, HEADER_TOP[st['header']])
    doc.kv([[(W['patient'], name), ('Accession', acc)], [(W['dob'], dd(P.dob)), (W['rad_exam_date'], f"{dd(edate)} {fmt_time(start)}".strip())],
            [(f"{W['age']}/{W['sex']}", f"{age}Y / {P.sex[0].upper()}"), ('Report Date', dd(rep_iso) + '  (FINAL)')], [(W['mrn'], mrn), ('Ordered By', ordering)],
            [(W['rad_exam'], cont['name'])]], boxed=False, label_w=70)
    doc.fact([dict(type='patient_name', printed=name), dict(type='birth_date', printed=dd(P.dob), iso=P.dob), dict(type='gender', printed=P.sex[0].upper(), value=P.sex),
              dict(type='mrn', printed=mrn), dict(type='age', printed=f'{age}Y', value=age), dict(type='accession', printed=acc),
              dict(type='exam_date', printed=f"{dd(edate)} {fmt_time(start)}".strip(), iso=start),
              dict(type='imaging_exam', system='SNOMED', code=ex['code'], fhir_display=ex['display'], printed=cont['name'], resource_id=ex['id'], modality=ex['kind']),
              dict(type='ordering_provider', printed=ordering)])
    mono = st['fonts']['mono'] if st['key'] != 'L2' else st['fonts']['body']
    def sec(title, sentences, facts_type=None, numbered=False):
        doc.heading(title)
        for i, s in enumerate(sentences, 1):
            doc.para((f'{i}. ' if numbered else '') + s, gap=3, facts=[dict(type=facts_type, printed=s, **GEN)] if facts_type else None)
    sec(W['rad_indication'], [cont['ind']], 'indication')
    sec(W['rad_technique'], [cont['tech']])
    sec(W['rad_comparison'], [cont['comp']])
    doc.heading(W['rad_findings'])
    for sub, sents in cont['find']:
        doc.para(sub + ': ' + ' '.join(sents), gap=3, facts=[dict(type='finding', printed=s, section=sub, **GEN) for s in sents])
    if cont.get('vessels'):
        doc.heading('Vessel Summary')
        doc.table([('Vessel', 150, 'l'), ('Description', 170, 'l'), ('Stenosis', 70, 'r'), ('Flow', 70, 'l')],
                  [dict(cells=list(v), facts=[dict(type='vessel_finding', printed_name=v[0], description=v[1], stenosis=v[2], flow=v[3], **GEN)]) for v in cont['vessels']])
    if cont['meas']:
        doc.heading(W['rad_measure'])
        doc.table([('Parameter', 260, 'l'), ('Value', 80, 'r'), ('Unit', 70, 'l')],
                  [dict(cells=[n, str(v), pu], facts=[dict(type='measurement', printed_name=n, value=v, value_printed=str(v), printed_unit=pu, ucum_unit=uc, system='LOINC' if lo else None, code=lo, coded=bool(lo), **GEN)])
                   for n, v, pu, uc, lo in cont['meas']])
    sec(W['rad_impression'], cont['imp'], 'impression', numbered=True)
    sec(W['rad_recs'], cont['recs'], 'recommendation')
    doc.space(8); doc.ensure(46)
    doc.line(doc.L, doc.y, doc.L + 220, doc.y, 0.6)
    doc.text(doc.L, doc.y - 13, f"{W['rad_signed']}: {reader}", doc.fam['body'], st['size'] - 0.5)
    doc.text(doc.L, doc.y - 26, f"Signed: {dd(rep_iso)} 08:12", doc.fam['body'], st['size'] - 0.5)
    doc.fact([dict(type='radiologist', printed=reader)])
    hdr = dict(org=org['rad'], addr=org['rad_addr'], title=W['rad_title'], right=f'Accession {acc}', patient_line=f"{name}    {W['mrn']} {mrn}    {cont['name']}    Acc {acc}")
    return finish(doc, P, st, outdir, 'radiology_' + ex['kind'] + '_' + safe(acc), 'radiology_report', hdr, f"{name}   {W['mrn']} {mrn}   Acc {acc}",
                  extra=dict(subtype=ex['kind'], accession=acc, printed_name=name, printed_mrn=mrn,
                             note='findings / impression / measurements are renderer_generated; Synthea provides only the procedure record'))
