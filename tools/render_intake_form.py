"""Render a hand-filled-looking ER registration / intake form (1 page) + truth JSON.

"Style D": a FORM - boxed fields with tiny printed labels, checkboxes, values in a handwriting font (Ink Free),
slightly jittered like real handwriting. Values come from the Synthea Patient / Condition / MedicationRequest records,
EXCEPT the insurance plan and the chief complaint, which the renderer writes (marked source=renderer_generated).

Usage: python render_intake_form.py <patient_json>
"""
import json, os, sys, random, hashlib, collections, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from render_lab_report import clean, OUT
from render_discharge_summary import load, find_episode, med_of, us

pdfmetrics.registerFont(TTFont('Hand', r'C:/Windows/Fonts/Inkfree.ttf'))
HOSPITAL = 'FITCHBURG MEMORIAL HOSPITAL'
INK = colors.HexColor('#16307a')
GREY = colors.HexColor('#666666')

# Synthea says NO_INSURANCE for this patient, so the plan below is INVENTED by the renderer; render_insurance reuses it.
INSURANCE = dict(plan='Bay State Health Plan (PPO)', payer='Bay State Health Plan', group='G-44817')

HISTORY_BOXES = [  # (checkbox label, keywords that tick it)
    ('High blood pressure', ['hypertension']), ('High cholesterol', ['hyperlipidemia', 'hypercholesterol']), ('Diabetes', ['diabetes']),
    ('Heart disease / heart attack', ['myocardial', 'coronary', 'heart failure']), ('Stroke', ['stroke', 'cerebrovascular']),
    ('Asthma / COPD', ['asthma', 'chronic obstructive']), ('Kidney disease', ['kidney', 'renal']), ('Cancer', ['cancer', 'carcinoma', 'neoplasm']),
    ('Thyroid problem', ['thyroid']), ('Depression / anxiety', ['depression', 'anxiety']), ('Arthritis', ['arthritis', 'osteoarthritis']), ('Other', [])]
MED_PRINT = {'lisinopril': 'Lisinopril 10 mg', 'simvastatin': 'Simvastatin 10 mg'}   # how a patient might write it


def insurance_ids(patient_id):
    h = hashlib.md5(('INS' + patient_id).encode()).hexdigest().upper()
    return 'BSH' + str(int(h[:9], 16))[:9]


def render(path):
    R, byurl = load(path)
    er, imp = find_episode(R)
    pat = R['Patient'][0]
    n = pat['name'][0]
    first, last = clean(n['given'][0]), clean(n['family'])
    mi = clean(n['given'][1])[0].upper() if len(n['given']) > 1 else ''
    dob, sex = pat['birthDate'], pat['gender']
    ad = pat['address'][0]
    street = ad['line'][0]; city, state, zipc = ad['city'], ad['state'], ad['postalCode']
    phone = pat['telecom'][0]['value']
    marital = pat['maritalStatus']['text']
    lang = pat['communication'][0]['language']['text'].replace(' (United States)', '')
    ext = {e['url'].split('/')[-1]: e for e in pat.get('extension', [])}
    race = ext['us-core-race']['extension'][0]['valueCoding']['display']
    eth = ext['us-core-ethnicity']['extension'][0]['valueCoding']['display']
    ssn = next(i['value'] for i in pat['identifier'] if i.get('type', {}).get('coding', [{}])[0].get('code') == 'SS')
    form_date = er['period']['start'][:10]
    member = insurance_ids(pat['id'])

    # history from Synthea: disorders with onset before this visit
    hist = [c for c in R['Condition'] if c['code']['coding'][0]['display'].endswith('(disorder)')
            and c.get('onsetDateTime', '9')[:10] < form_date and c['clinicalStatus']['coding'][0]['code'] == 'active']
    ticked = collections.OrderedDict()
    for c in hist:
        disp = c['code']['coding'][0]['display'].lower()
        for label, kws in HISTORY_BOXES:
            if any(k in disp for k in kws): ticked.setdefault(label, c); break
    # current meds the patient reports: prescriptions from the 13 months before this visit, de-duplicated by RxNorm code.
    # (Synthea marks yearly chronic refills 'completed', never 'active', so status can't be used.)
    import datetime as _dt
    cutoff = (_dt.date.fromisoformat(form_date) - _dt.timedelta(days=400)).isoformat()
    prior = collections.OrderedDict()
    for r in sorted(R['MedicationRequest'], key=lambda r: r['authoredOn']):
        if cutoff <= r['authoredOn'][:10] < form_date:
            code, disp = med_of(r, byurl); prior[code] = disp
    meds = []
    for code, disp in prior.items():
        printed = next((v for k, v in MED_PRINT.items() if k in disp.lower()), None)
        if printed: meds.append((code, disp, printed))

    random.seed(int(hashlib.md5(pat['id'].encode()).hexdigest()[:8], 16))
    os.makedirs(OUT, exist_ok=True)
    acc = 'REG-' + hashlib.md5((pat['id'] + 'reg').encode()).hexdigest()[:6].upper()
    pdf = os.path.join(OUT, f'intake_form_{acc}.pdf')
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle('ER Registration / Intake Form')
    W, H = letter
    facts = []

    def jitter(): return random.uniform(-0.9, 0.9), random.uniform(-2.2, 2.2)

    def hand(x, y, text, size=12):
        dx, rot = jitter()
        c.saveState(); c.translate(x + dx, y); c.rotate(rot * 0.5); c.setFont('Hand', size); c.setFillColor(INK); c.drawString(0, 0, text); c.restoreState()

    def field(x, ytop, w, h, label, value='', fact=None, size=12):
        c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.rect(x, ytop - h, w, h, stroke=1, fill=0)
        c.setFont('Helvetica', 6.5); c.setFillColor(GREY); c.drawString(x + 3, ytop - 8, label.upper())
        if value: hand(x + 5, ytop - h + 6, value, size)
        if fact: facts.append({**fact, 'page': 1})

    def check(x, y, label, on=False, fact=None, size=8.5):
        c.setStrokeColor(colors.black); c.setLineWidth(0.7); c.rect(x, y, 9, 9, stroke=1, fill=0)
        if on:
            dx, _ = jitter(); c.setStrokeColor(INK); c.setLineWidth(1.6)
            c.line(x + 1.5 + dx * .3, y + 4.5, x + 4 + dx * .3, y + 1.5); c.line(x + 4 + dx * .3, y + 1.5, x + 9.5, y + 9.5)
        c.setFont('Helvetica', size); c.setFillColor(colors.black); c.drawString(x + 13, y + 1.5, label)
        if fact: facts.append({**fact, 'page': 1})

    def section(y, title):
        c.setFillColor(colors.HexColor('#e3e3e3')); c.rect(40, y - 14, W - 80, 14, stroke=0, fill=1)
        c.setFillColor(colors.black); c.setFont('Helvetica-Bold', 8.5); c.drawString(44, y - 10.5, title)

    # ---- title ----
    c.setFont('Helvetica-Bold', 14); c.setFillColor(colors.black); c.drawString(40, H - 48, HOSPITAL)
    c.setFont('Helvetica', 8.5); c.drawString(40, H - 61, 'Emergency Department  -  Patient Registration')
    c.setFont('Helvetica-Bold', 15); c.drawRightString(W - 40, H - 48, 'PATIENT INTAKE FORM')
    c.setFont('Helvetica-Oblique', 8); c.drawRightString(W - 40, H - 61, 'PLEASE PRINT CLEARLY. Complete all sections.')
    c.setLineWidth(2); c.line(40, H - 70, W - 40, H - 70)
    field(W - 190, H - 76, 150, 26, 'Date of registration', us(form_date), dict(type='form_date', printed=us(form_date), iso=form_date), 11)

    y = H - 112
    section(y, '1.  PATIENT INFORMATION'); y -= 14
    fh = 30
    field(40, y, 190, fh, 'Last name', last, dict(type='family_name', printed=last))
    field(230, y, 150, fh, 'First name', first, dict(type='given_name', printed=first))
    field(380, y, 36, fh, 'MI', mi, dict(type='middle_initial', printed=mi))
    field(416, y, 100, fh, 'DOB (MM/DD/YYYY)', us(dob), dict(type='birth_date', printed=us(dob), iso=dob), 11)
    field(516, y, 56, fh, 'Sex', '', None)
    check(522, y - 21, 'M', sex == 'male', dict(type='gender', printed='M', value=sex) if sex == 'male' else None, 8)
    check(547, y - 21, 'F', sex == 'female', dict(type='gender', printed='F', value=sex) if sex == 'female' else None, 8)
    y -= fh
    field(40, y, 340, fh, 'Street address', street, dict(type='address_line', printed=street))
    field(380, y, 192, fh, 'Home phone', phone, dict(type='phone', printed=phone))
    y -= fh
    field(40, y, 190, fh, 'City', city, dict(type='city', printed=city))
    field(230, y, 70, fh, 'State', state, dict(type='state', printed=state))
    field(300, y, 80, fh, 'ZIP', zipc, dict(type='postal_code', printed=zipc))
    field(380, y, 192, fh, 'SSN (last 4 digits only)', 'XXX-XX-' + ssn[-4:], dict(type='ssn_last4', printed='XXX-XX-' + ssn[-4:]))
    y -= fh
    field(40, y, 340, 38, 'Marital status', '', None)
    for i, lab in enumerate(['Single', 'Married', 'Divorced', 'Widowed']):
        on = (lab == 'Single' and marital == 'Never Married') or lab.lower() == marital.lower()
        check(46 + i * 82, y - 28, lab, on, dict(type='marital_status', printed=lab, fhir_text=marital) if on else None)
    field(380, y, 192, 38, 'Preferred language', lang, dict(type='language', printed=lang))
    y -= 38
    field(40, y, 340, fh, 'Race', race, dict(type='race', printed=race), 11)
    field(380, y, 192, fh, 'Ethnicity', eth, dict(type='ethnicity', printed=eth), 11)
    y -= fh
    field(40, y, 340, fh, 'Emergency contact - name / relationship', '', dict(type='emergency_contact', printed=None, note='left blank: Synthea has no contact'))
    field(380, y, 192, fh, 'Emergency contact - phone', '', None)
    y -= fh + 10

    section(y, '2.  INSURANCE'); y -= 14
    field(40, y, 250, fh, 'Primary insurance plan', INSURANCE['plan'], dict(type='insurance_plan', printed=INSURANCE['plan'], source='renderer_generated', synthea_says='NO_INSURANCE'), 11)
    field(290, y, 170, fh, 'Member ID', member, dict(type='member_id', printed=member, source='renderer_generated'), 11)
    field(460, y, 112, fh, 'Group #', INSURANCE['group'], dict(type='group_number', printed=INSURANCE['group'], source='renderer_generated'), 11)
    y -= fh + 10

    section(y, '3.  REASON FOR VISIT'); y -= 14
    reason = 'Chest pain'
    field(40, y, W - 80, fh, 'Chief complaint (in your own words)', reason, dict(type='chief_complaint', printed=reason, source='renderer_generated'), 13)
    y -= fh + 10

    section(y, '4.  ALLERGIES'); y -= 14
    c.setStrokeColor(colors.black); c.rect(40, y - 28, W - 80, 28, stroke=1, fill=0)
    nka = len(R['AllergyIntolerance']) == 0
    check(48, y - 19, 'No known allergies', nka, dict(type='allergy', printed='No known allergies', none_recorded=True) if nka else None)
    check(190, y - 19, 'Yes - list drug / food / latex reactions:', not nka)
    c.setStrokeColor(GREY); c.setLineWidth(0.4); c.line(395, y - 22, W - 46, y - 22)
    y -= 28 + 10

    section(y, '5.  MEDICAL HISTORY  (check all that apply)'); y -= 14
    c.rect(40, y - 62, W - 80, 62, stroke=1, fill=0)
    for i, (label, _) in enumerate(HISTORY_BOXES):
        col, row = i % 3, i // 3
        on = label in ticked
        f = None
        if on:
            cc = ticked[label]['code']['coding'][0]
            f = dict(type='condition', system='SNOMED', code=cc['code'], fhir_display=cc['display'], printed=label, resource_id=ticked[label]['id'],
                     onset=ticked[label].get('onsetDateTime', '')[:10])
        check(48 + col * 175, y - 15 - row * 14, label, on, f)
    y -= 62 + 10

    section(y, '6.  CURRENT MEDICATIONS  (name and dose)'); y -= 14
    c.rect(40, y - 66, W - 80, 66, stroke=1, fill=0)
    for i in range(3):
        yy = y - 20 - i * 19
        c.setStrokeColor(GREY); c.setLineWidth(0.4); c.line(48, yy - 3, W - 48, yy - 3)
        if i < len(meds):
            code, disp, printed = meds[i]
            hand(54, yy, printed, 12.5)
            facts.append(dict(type='medication', system='RxNorm', code=code, fhir_display=disp, printed=printed, source='patient_reported', page=1))
    y -= 66 + 12

    c.setFont('Helvetica', 7.5); c.setFillColor(colors.black)
    c.drawString(40, y, 'I certify the information above is correct and consent to evaluation and treatment.')
    y -= 30
    c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.line(40, y, 330, y); c.line(360, y, 572, y)
    c.setFont('Helvetica', 6.5); c.setFillColor(GREY); c.drawString(40, y - 8, 'PATIENT SIGNATURE'); c.drawString(360, y - 8, 'DATE')
    sig = f'{first} {mi}. {last}'
    c.saveState(); c.translate(52, y + 4); c.rotate(2); c.setFont('Hand', 20); c.setFillColor(INK); c.drawString(0, 0, sig); c.restoreState()
    hand(366, y + 3, us(form_date), 12)
    facts.append(dict(type='signature', printed=sig, page=1))

    c.setStrokeColor(colors.black); c.setLineWidth(0.5); c.line(40, 56, W - 40, 56)
    c.setFont('Helvetica', 7); c.setFillColor(GREY)
    c.drawString(40, 45, 'FOR OFFICE USE ONLY   Registered by: ______________   Form ED-REG-02 rev. 03/2022')
    c.drawRightString(W - 40, 45, 'Page 1 of 1')
    c.drawString(40, 34, 'CONFIDENTIAL - protected health information. Synthetic data for testing only.')
    c.showPage(); c.save()

    truth = dict(pdf=os.path.basename(pdf), document_type='intake_form', style='D', total_pages=1, source_file=os.path.basename(path),
                 patient=dict(fhir_id=pat['id'], fhir_name=' '.join(n['given'] + [n['family']]), printed_name=f'{last}, {first} {mi}.', birth_date=dob, gender=sex),
                 notes=dict(handwriting='Ink Free font, jittered; text layer exists but the later fax step will rasterise it',
                            insurance='INVENTED: Synthea records NO_INSURANCE for this patient',
                            chief_complaint='INVENTED: Synthea gives the ER reason as myocardial infarction, not a symptom',
                            emergency_contact='blank on purpose', ssn='only last 4 printed; Synthea SSNs start 999 (never issued)'),
                 facts=facts)
    tp = pdf[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf, tp, truth


if __name__ == '__main__':
    p, t, tr = render(sys.argv[1])
    print(os.path.basename(p), '| facts', len(tr['facts']), dict(collections.Counter(f['type'] for f in tr['facts'])))
