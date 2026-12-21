"""Render a hospital stay (ER visit -> admission -> discharge) as a Discharge Summary PDF + truth JSON.

"Style B": serif fonts, boxed header, US dates (MM/DD/YYYY), "SURNAME, FIRST" names, its own MRN.
Deliberately different from the lab report so the pipeline cannot rely on one layout.

Usage: python render_discharge_summary.py <patient_json>
"""
import json, re, sys, os, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.lib.utils import simpleSplit
from reportlab.lib import colors
from render_lab_report import clean, rng, fmt, LAB, OUT

HOSPITAL = 'Fitchburg Memorial Hospital'
HOSP_ADDR = '275 Nichols Road  |  Fitchburg, MA 01420  |  Tel (978) 555-0188'

# ---- how the document prints things (keyed by what Synthea calls them) ----
DX_PRINT = {
    'Acute ST segment elevation myocardial infarction (disorder)': 'Acute ST-elevation myocardial infarction (STEMI)',
    'Myocardial infarction (disorder)': 'Acute myocardial infarction (MI)',
}
PROC_PRINT = {
    'Assessment of cardiac status using monitoring device (procedure)': 'Continuous cardiac monitoring',
    'Electrocardiographic procedure (procedure)': '12-lead ECG',
    'Oxygen administration by mask (procedure)': 'Supplemental oxygen by face mask',
    'Plain X-ray of chest (procedure)': 'Chest X-ray',
    'Transthoracic echocardiography (procedure)': 'Transthoracic echocardiogram (TTE)',
}
PROC_SKIPPED_AS_TOO_VAGUE = {'Laboratory test (procedure)', 'Diagnostic assessment (procedure)', 'Consultation for treatment (procedure)'}
# RxNorm -> (printed name, dose, route, frequency). Frequency/route are RENDERER CHOICES: Synthea only says "Take as needed".
DC_MEDS = {
    '243670':  ('Aspirin 81 mg tablet',                     '81 mg',        'PO', 'once daily'),
    '866427':  ('Metoprolol succinate ER (Toprol-XL) 25 mg', '25 mg',        'PO', 'once daily'),
    '617311':  ('Atorvastatin (Lipitor) 40 mg tablet',      '40 mg',        'PO', 'once daily at bedtime'),
    '197885':  ('Lisinopril-HCTZ 10/12.5 mg tablet',        '1 tablet',     'PO', 'once daily'),
    '855812':  ('Prasugrel (Effient) 10 mg tablet',         '10 mg',        'PO', 'once daily'),
}
GIVEN_PRINT = {   # inpatient / ER drugs mentioned in the narrative
    '212033': 'aspirin 325 mg', '198039': 'nitroglycerin 0.4 mg sublingual', '1728805': 'morphine sulfate 2 mg injection',
    '313212': 'tenecteplase', '1361048': 'heparin', '1116635': 'ticagrelor 90 mg',
}
LAB_IN_NARRATIVE = ['89579-7', '2160-0', '18262-6', '718-7']
NARR_NAME = {'89579-7': 'troponin I', '2160-0': 'creatinine', '18262-6': 'LDL cholesterol', '718-7': 'hemoglobin'}   # troponin, creatinine, LDL, hemoglobin

NAVY = colors.HexColor('#1b3a2f')


def us(d):  # 2025-01-26... -> 01/26/2025
    return f'{d[5:7]}/{d[8:10]}/{d[:4]}'


class Writer:
    W, H = letter
    L, R, TOP1, TOP2, BOT = 54, letter[0] - 54, letter[1] - 150, letter[1] - 100, 72

    def __init__(self):
        self.pages, self.y, self.facts = [[]], self.TOP1, []

    @property
    def pg(self): return len(self.pages)

    def op(self, *a): self.pages[-1].append(a)

    def ensure(self, h):
        if self.y - h < self.BOT:
            self.pages.append([]); self.y = self.TOP2

    def fact(self, facts):
        for f in facts or []: self.facts.append({**f, 'page': self.pg})

    def heading(self, t):
        self.ensure(70); self.y -= 8
        self.op('text', self.L, self.y, 'Times-Bold', 11.5, t.upper(), NAVY)
        self.op('line', self.L, self.y - 4, self.R, self.y - 4, 0.6)
        self.y -= 20

    def para(self, text, size=10.5, lead=14, font='Times-Roman', indent=0, bullet=None, facts=None, gap=5):
        lines = simpleSplit(text, font, size, self.R - self.L - indent - (12 if bullet else 0))
        self.ensure(len(lines) * lead)
        for i, ln in enumerate(lines):
            if bullet and i == 0: self.op('text', self.L + indent, self.y, font, size, bullet, colors.black)
            self.op('text', self.L + indent + (12 if bullet else 0), self.y, font, size, ln, colors.black); self.y -= lead
        self.fact(facts); self.y -= gap

    def table_row(self, cells, widths, font='Times-Roman', size=10, lead=13, facts=None, header=False):
        wrapped = [simpleSplit(c, font, size, w - 8) for c, w in zip(cells, widths)]
        h = max(len(w) for w in wrapped) * lead + 6
        self.ensure(h)
        x = self.L
        if header: self.op('rect', self.L, self.y - h + lead - 1, sum(widths), h, colors.HexColor('#dfe9e3'))
        for w, wd in zip(wrapped, widths):
            yy = self.y
            for ln in w:
                self.op('text', x + 4, yy, {'Times-Roman': 'Times-Bold', 'Courier': 'Courier-Bold'}.get(font, 'Times-Bold') if header else font, size, ln, colors.black); yy -= lead
            x += wd
        self.op('line', self.L, self.y - h + lead - 2, self.L + sum(widths), self.y - h + lead - 2, 0.3)
        self.y -= h; self.fact(facts)


def load(path):
    b = json.load(open(path, encoding='utf-8'))
    R = collections.defaultdict(list)
    for e in b['entry']: R[e['resource']['resourceType']].append(e['resource'])
    byurl = {e.get('fullUrl'): e['resource'] for e in b['entry']}
    return R, byurl


def find_episode(R):
    for imp in (e for e in R['Encounter'] if e['class']['code'] == 'IMP'):      # the stay that has a same-day ER visit
        day = imp['period']['start'][:10]
        er = next((e for e in R['Encounter'] if e['class']['code'] == 'EMER' and e['period']['start'][:10] == day), None)
        if er: return er, imp
    raise StopIteration('no ER visit followed by an inpatient stay on the same day')


def linked(R, kind, eid):
    return [r for r in R[kind] if r.get('encounter', {}).get('reference', '').endswith(eid)]


def med_of(r, byurl):
    m = r.get('medicationCodeableConcept') or byurl[r['medicationReference']['reference']]['code']
    return m['coding'][0]['code'], m['coding'][0]['display']


def render(path):
    R, byurl = load(path)
    er, imp = find_episode(R)
    pat = R['Patient'][0]
    n = pat['name'][0]
    first, middle, last = clean(n['given'][0]), (clean(n['given'][1]) if len(n['given']) > 1 else ''), clean(n['family'])
    name_printed = f"{last.upper()}, {first.upper()}" + (f" {middle[0].upper()}." if middle else '')
    dob, sex = pat['birthDate'], pat['gender']
    adm, dis = imp['period']['start'], imp['period']['end']
    age = int(adm[:4]) - int(dob[:4]) - ((adm[5:10]) < dob[5:])
    seed = hashlib.md5(('H' + pat['id']).encode()).hexdigest()
    mrn = 'H-' + str(int(seed[:8], 16))[:7]
    attending = clean(next(p['individual']['display'] for p in imp['participant']))
    losd = (int(dis[:10].replace('-', '')) - int(adm[:10].replace('-', '')))
    mr = 'Mr.' if sex == 'male' else 'Ms.'
    pron = ('He', 'his', 'him') if sex == 'male' else ('She', 'her', 'her')

    # --- gather clinical facts from the FHIR ---
    dx = [r for r in linked(R, 'Condition', er['id']) if r['code']['coding'][0]['display'].endswith('(disorder)')]
    dx.sort(key=lambda r: 0 if 'ST segment' in r['code']['coding'][0]['display'] else 1)       # principal first
    procs = [r for r in linked(R, 'Procedure', er['id']) + linked(R, 'Procedure', imp['id'])
             if r['code']['coding'][0]['display'] in PROC_PRINT]
    given = [med_of(r, byurl)[0] for r in linked(R, 'MedicationRequest', er['id']) + linked(R, 'MedicationRequest', imp['id'])
             if med_of(r, byurl)[0] in GIVEN_PRINT]
    ER_DRUGS, INP_DRUGS = ('212033', '198039', '1728805'), ('313212', '1361048', '1116635')
    dcm = [med_of(r, byurl) for r in linked(R, 'MedicationRequest', imp['id']) if med_of(r, byurl)[0] in DC_MEDS and r['status'] == 'active']
    labs = {}
    for r in R['Observation']:
        if r.get('valueQuantity') and r['encounter']['reference'].endswith(er['id']):
            c = next((x for x in r['code']['coding'] if x['system'] == 'http://loinc.org'), None)
            if c and c['code'] in LAB_IN_NARRATIVE: labs[c['code']] = (r, c)
    allergies = R['AllergyIntolerance']

    w = Writer()
    # ---- page 1 patient box ----
    box_top = w.y + 6
    rows = [('Patient Name:', name_printed, 'Admission Date:', us(adm[:10])),
            ('Date of Birth:', us(dob), 'Discharge Date:', us(dis[:10])),
            ('Sex / Age:', f'{sex.capitalize()} / {age} yrs', 'Length of Stay:', f'{losd} day'),
            ('MRN:', mrn, 'Attending Physician:', attending),
            ('Disposition:', 'Home', 'Facility:', HOSPITAL)]
    for a, b, c2, d in rows:
        w.op('text', w.L + 6, w.y, 'Times-Bold', 10, a, colors.black); w.op('text', w.L + 92, w.y, 'Times-Roman', 10, b, colors.black)
        w.op('text', 320, w.y, 'Times-Bold', 10, c2, colors.black); w.op('text', 320 + 108, w.y, 'Times-Roman', 10, d, colors.black)
        w.y -= 16
    top_edge = box_top + 8; bottom_edge = w.y + 10
    w.op('box', w.L, top_edge, w.R - w.L, top_edge - bottom_edge)
    w.fact([dict(type='patient_name', printed=name_printed), dict(type='birth_date', printed=us(dob), iso=dob),
            dict(type='gender', printed=sex.capitalize(), value=sex), dict(type='mrn', printed=mrn),
            dict(type='admission_date', printed=us(adm[:10]), iso=adm[:10]), dict(type='discharge_date', printed=us(dis[:10]), iso=dis[:10]),
            dict(type='attending', printed=attending)])
    w.y -= 14

    # ---- diagnoses ----
    w.heading('Discharge Diagnoses')
    for i, r in enumerate(dx):
        c = r['code']['coding'][0]; pr = DX_PRINT.get(c['display'], re.sub(r' \(disorder\)$', '', c['display']))
        w.para(f"{i+1}.  {pr}" + ('   (principal)' if i == 0 else ''), bullet=None, indent=6, gap=2,
               facts=[dict(type='condition', system='SNOMED', code=c['code'], fhir_display=c['display'], printed=pr, resource_id=r['id'], principal=(i == 0))])
    w.y -= 4
    # ---- procedures ----
    w.heading('Procedures Performed')
    for r in procs:
        c = r['code']['coding'][0]; pr = PROC_PRINT[c['display']]
        w.para(pr, bullet='•', indent=6, gap=1,
               facts=[dict(type='procedure', system='SNOMED', code=c['code'], fhir_display=c['display'], printed=pr, resource_id=r['id'])])
    w.y -= 4
    # ---- allergies ----
    w.heading('Allergies')
    w.para('No known drug allergies (NKDA).' if not allergies else '; '.join(clean(a['code']['text']) for a in allergies),
           facts=[dict(type='allergy', printed='NKDA', none_recorded=True)] if not allergies else [])

    # ---- hospital course ----
    w.heading('Hospital Course')
    er_given = [GIVEN_PRINT[c] for c in given if c in ER_DRUGS]
    w.para(f"{mr} {last.title()} is a {age}-year-old {sex} who presented to the Emergency Department on {us(er['period']['start'][:10])} "
           f"with an acute myocardial infarction (MI). The 12-lead ECG was consistent with ST-elevation MI (STEMI). "
           f"{pron[0]} underwent continuous cardiac monitoring and a chest X-ray, received supplemental oxygen by face mask, "
           f"and was treated with {', '.join(er_given[:-1])} and {er_given[-1]}.",
           facts=[dict(type='medication_given', system='RxNorm', code=c, printed=GIVEN_PRINT[c], setting='ED') for c in given if c in ER_DRUGS])
    labtxt = []; labfacts = []
    for code in LAB_IN_NARRATIVE:
        if code in labs:
            r, c = labs[code]; v = r['valueQuantity']['value']; u = r['valueQuantity'].get('unit', '')
            lo, hi = rng(code, sex)
            pu = {'10*3/uL': 'x10^3/uL'}.get(u, u)
            labtxt.append(f"{NARR_NAME[code]} {fmt(v)} {pu}")
            labfacts.append(dict(type='lab_mention', system='LOINC', code=code, printed_name=LAB[code][0], value=v, value_printed=fmt(v), ucum_unit=u, resource_id=r['id']))
    w.para(f"Initial laboratory studies showed {', '.join(labtxt[:-1])} and {labtxt[-1]}. "
           f"Full results are in the separate laboratory report dated {us(er['period']['start'][:10])}.", facts=labfacts)
    inp = [GIVEN_PRINT[c] for c in given if c in INP_DRUGS]
    w.para(f"{pron[0]} was admitted on {us(adm[:10])} for management of acute STEMI and received {', '.join(inp[:-1])} and {inp[-1]}. "
           f"A transthoracic echocardiogram (TTE) was performed during the stay. {pron[0]} remained hemodynamically stable and was discharged home "
           f"on {us(dis[:10])} on the medications listed below.",
           facts=[dict(type='medication_given', system='RxNorm', code=c, printed=GIVEN_PRINT[c], setting='inpatient') for c in given if c in INP_DRUGS])

    # ---- discharge meds ----
    w.ensure(170)
    w.heading('Discharge Medications')
    widths = [200, 70, 50, 120]
    w.table_row(['Medication', 'Dose', 'Route', 'Frequency'], widths, header=True)
    for code, disp in dcm:
        pn, dose, route, freq = DC_MEDS[code]
        w.table_row([pn, dose, route, freq], widths,
                    facts=[dict(type='medication', system='RxNorm', code=code, fhir_display=disp, printed=pn, dose=dose, route=route, frequency=freq,
                                status='active', route_frequency_source='renderer_assumption (Synthea says only "Take as needed")')])
    w.y -= 6
    w.heading('Condition at Discharge and Follow-up')
    w.para('Condition at discharge: stable. Activity as tolerated; heart-healthy, low-sodium diet. Return to the Emergency Department for chest pain, '
           'shortness of breath, or fainting. Follow up with cardiology in 1-2 weeks and with the primary care physician in 2 weeks.')
    w.y -= 10
    w.ensure(60)
    w.op('line', w.L, w.y, w.L + 200, w.y, 0.5)
    w.op('text', w.L, w.y - 13, 'Times-Roman', 10, f'{attending}, MD  -  Attending Physician', colors.black)
    w.op('text', w.L, w.y - 26, 'Times-Italic', 9, f'Electronically signed {us(dis[:10])}', colors.black)

    # ---- draw ----
    total = len(w.pages)
    os.makedirs(OUT, exist_ok=True)
    acc = 'DS-' + hashlib.md5(pat['id'].encode()).hexdigest()[:6].upper()
    pdf = os.path.join(OUT, f'discharge_summary_{acc}.pdf')
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle(f'Discharge Summary {acc}')
    Wd, Ht = letter
    for pn, ops in enumerate(w.pages, 1):
        c.setFillColor(colors.black)
        if pn == 1:
            c.setFont('Times-Bold', 20); c.setFillColor(NAVY); c.drawCentredString(Wd / 2, Ht - 52, HOSPITAL.upper())
            c.setFont('Times-Roman', 9); c.setFillColor(colors.black); c.drawCentredString(Wd / 2, Ht - 66, HOSP_ADDR)
            c.setLineWidth(2); c.setStrokeColor(NAVY); c.line(w.L, Ht - 74, w.R, Ht - 74); c.setLineWidth(0.5); c.line(w.L, Ht - 77, w.R, Ht - 77)
            c.setFont('Times-Bold', 15); c.setFillColor(colors.black); c.drawCentredString(Wd / 2, Ht - 100, 'DISCHARGE SUMMARY')
        else:
            c.setFont('Times-Bold', 12); c.setFillColor(NAVY); c.drawString(w.L, Ht - 50, HOSPITAL.upper())
            c.setFont('Times-Roman', 9); c.setFillColor(colors.black); c.drawRightString(w.R, Ht - 50, 'Discharge Summary (continued)')
            c.setLineWidth(1); c.setStrokeColor(NAVY); c.line(w.L, Ht - 56, w.R, Ht - 56)
            c.setFont('Times-Roman', 9.5); c.drawString(w.L, Ht - 72, f'Patient: {name_printed}     DOB: {us(dob)}     MRN: {mrn}')
        for o in ops:
            if o[0] == 'text': _, x, y, f, s, t, col = o; c.setFont(f, s); c.setFillColor(col); c.drawString(x, y, t)
            elif o[0] == 'line': _, x1, y1, x2, y2, lw = o; c.setLineWidth(lw); c.setStrokeColor(colors.black); c.line(x1, y1, x2, y2)
            elif o[0] == 'rect': _, x, y, ww, hh, col = o; c.setFillColor(col); c.rect(x, y, ww, hh, stroke=0, fill=1)
            elif o[0] == 'box': _, x, y, ww, hh = o; c.setLineWidth(0.8); c.setStrokeColor(colors.black); c.rect(x, y - hh, ww, hh, stroke=1, fill=0)
        c.setStrokeColor(colors.black); c.setLineWidth(0.5); c.line(w.L, 58, w.R, 58)
        c.setFont('Times-Roman', 8.5); c.setFillColor(colors.black)
        c.drawString(w.L, 46, f'{name_printed}   MRN {mrn}   Discharge Summary')
        c.drawRightString(w.R, 46, f'Page {pn} of {total}')
        c.setFont('Times-Italic', 8); c.drawString(w.L, 35, 'CONFIDENTIAL - protected health information. Synthetic data for testing only.')
        c.showPage()
    c.save()

    truth = dict(pdf=os.path.basename(pdf), document_type='discharge_summary', style='B', total_pages=total, source_file=os.path.basename(path),
                 patient=dict(fhir_id=pat['id'], fhir_name=' '.join(n['given'] + [n['family']]), printed_name=name_printed,
                              birth_date=dob, gender=sex, printed_mrn=mrn),
                 episode=dict(er_encounter_id=er['id'], inpatient_encounter_id=imp['id'], admission=adm, discharge=dis),
                 filters_note=dict(
                     conditions='only SNOMED "(disorder)" conditions linked to the ER encounter; findings/situations (e.g. "History of MI (situation)") omitted',
                     procedures_omitted_as_too_vague=sorted(PROC_SKIPPED_AS_TOO_VAGUE)),
                 facts=w.facts)
    tp = pdf[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf, tp, truth


if __name__ == '__main__':
    p, t, tr = render(sys.argv[1])
    print(p); print(t)
    print('pages', tr['total_pages'], '| facts', len(tr['facts']), dict(collections.Counter(f['type'] for f in tr['facts'])))
