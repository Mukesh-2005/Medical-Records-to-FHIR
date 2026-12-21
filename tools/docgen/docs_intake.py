"""docgen.docs_intake - ER registration / intake form, hand-filled look, any layout. L1: one page, boxed fields.
L2: two pages, underlined fields. L3: two pages, boxed fields, history + medications + consent on page 2.
Values come from the patient's own record; the insurance plan/IDs and the chief complaint are INVENTED (flagged).
"""
import os, sys, re, random, hashlib, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from common import *
from styles import D
from pager import Doc, HEX
from docs_lab import HEADER_TOP, safe

HISTORY_BOXES = [('High blood pressure', ['hypertension']), ('High cholesterol', ['hyperlipidemia', 'hypercholesterol']), ('Diabetes', ['diabetes']),
                 ('Heart disease / heart attack', ['myocardial', 'coronary', 'heart failure', 'ischemic heart']), ('Stroke', ['stroke', 'cerebrovascular']),
                 ('Asthma / COPD', ['asthma', 'chronic obstructive']), ('Kidney disease', ['kidney', 'renal']), ('Cancer', ['cancer', 'carcinoma', 'neoplasm']),
                 ('Thyroid problem', ['thyroid']), ('Depression / anxiety', ['depression', 'anxiety']), ('Arthritis', ['arthritis', 'osteoarthritis']), ('Other', [])]
HAND = {'Hand1': (12, 1.0), 'Hand2': (10.5, 1.0), 'Hand3': (13.5, 1.0)}
INK = {'L1': '#16307a', 'L2': '#1f3d1f', 'L3': '#3a3a3a'}


def build_intake(P, st, outdir, ep=None):
    ep = ep or get_episode(P)
    W, org = st['words'], st['orgs']
    dd = lambda iso: D(st, 'intake', iso)
    form_iso = ((ep['er'] or ep['imp'])['period']['start'][:10]) if ep else P.pat['birthDate']
    key = st['key']; two_pages = key in ('L2', 'L3'); line_fields = (key == 'L2')
    hand = st['fonts']['hand']; hsize, _ = HAND[hand]; ink = HEX(INK[key])
    rng = random.Random(int(hashlib.md5((P.id + key + 'intake').encode()).hexdigest()[:8], 16))
    ad = P.pat['address'][0]; phone = P.pat['telecom'][0]['value']
    marital = P.pat['maritalStatus']['text']; lang = P.pat['communication'][0]['language']['text'].replace(' (United States)', '')
    ext = {e['url'].split('/')[-1]: e for e in P.pat.get('extension', [])}
    race = ext['us-core-race']['extension'][0]['valueCoding']['display']; eth = ext['us-core-ethnicity']['extension'][0]['valueCoding']['display']
    ssn = next(i['value'] for i in P.pat['identifier'] if i.get('type', {}).get('coding', [{}])[0].get('code') == 'SS')
    member = make_id(st['ids']['member'], P.id, 'member'); group = make_id(st['ids']['group'], P.id, 'group')
    chief = ((ep or {}).get('reason') or 'Not stated'); chief = chief[0].upper() + chief[1:]
    hist = (ep or {}).get('history', [])
    ticked = {}
    for h in hist:
        for label, kws in HISTORY_BOXES:
            if any(k in h['display'].lower() for k in kws): ticked.setdefault(label, h); break
    meds = prior_meds(P, ep) if ep else []
    allergies = (ep or {}).get('allergies', [])
    reg = make_id(st['ids']['reg'], P.id, 'reg', key)

    doc = Doc(st, HEADER_TOP[st['header']])
    pri = doc.col['primary']; GREY = HEX('#666666')
    pdf = os.path.join(outdir, 'intake_form_' + safe(reg) + '.pdf'); os.makedirs(outdir, exist_ok=True)
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle(W['intake_title'])
    Wd, Ht = letter; L, R = 40, Wd - 40
    facts = []
    total = 2 if two_pages else 1
    info = dict(org=org['hospital'], addr=f"{W['intake_sub']}  -  {org['reg_dept']}", title=W['intake_title'], right=f'Reg. {reg}',
                patient_line=f"{P.last}, {P.first}    {W['dob']} {dd(P.dob)}")
    page = [1]

    def fact(**k): facts.append({**k, 'page': page[0]})

    def hw(x, y, text, size=None):
        c.saveState(); c.translate(x + rng.uniform(-0.8, 0.8), y); c.rotate(rng.uniform(-1.0, 1.0)); c.setFont(hand, size or hsize); c.setFillColor(ink); c.drawString(0, 0, text); c.restoreState()

    def field(x, ytop, w, h, label, value='', f=None, size=None):
        if line_fields:
            c.setStrokeColor(HEX('#555555')); c.setLineWidth(0.5); c.line(x, ytop - h + 4, x + w - 6, ytop - h + 4)
        else:
            c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.rect(x, ytop - h, w, h, stroke=1, fill=0)
        c.setFont(FN(st['fonts']['body']), 6.5); c.setFillColor(GREY); c.drawString(x + 3, ytop - 8, label.upper())
        if value: hw(x + 5, ytop - h + 7, value, size)
        if f: fact(**f)

    def check(x, y, label, on=False, f=None):
        c.setStrokeColor(colors.black); c.setLineWidth(0.7); c.rect(x, y, 9, 9, stroke=1, fill=0)
        if on:
            c.setStrokeColor(ink); c.setLineWidth(1.6); c.line(x + 1.5, y + 4.5, x + 4, y + 1.5); c.line(x + 4, y + 1.5, x + 9.5, y + 9.5)
        c.setFont(FN(st['fonts']['body']), 8.3); c.setFillColor(colors.black); c.drawString(x + 13, y + 1.5, label)
        if f: fact(**f)

    def section(y, title):
        c.setFillColor(HEX(st['colors']['zebra'])); c.rect(L, y - 14, R - L, 14, stroke=0, fill=1)
        c.setFillColor(pri); c.setFont(FN(st['fonts']['head'], True), 8.8); c.drawString(L + 4, y - 10.5, title)

    # ================= page 1 =================
    doc._header(c, info, 1, 'first')
    y = Ht - doc.first_top - 6
    field(R - 150, y + 6, 150, 26, 'Date of registration', dd(form_iso), dict(type='form_date', printed=dd(form_iso), iso=form_iso), hsize - 1)
    y -= 26
    section(y, W['intake_sec1']); y -= 14
    fh = 30
    field(L, y, 190, fh, 'Last name', P.last, dict(type='family_name', printed=P.last)); field(L + 190, y, 150, fh, 'First name', P.first, dict(type='given_name', printed=P.first))
    mi = P.middle[0].upper() if P.middle else ''
    field(L + 340, y, 36, fh, 'MI', mi, dict(type='middle_initial', printed=mi))
    field(L + 376, y, 100, fh, 'DOB', dd(P.dob), dict(type='birth_date', printed=dd(P.dob), iso=P.dob), hsize - 1)
    field(L + 476, y, 56, fh, 'Sex', '')
    check(L + 482, y - 21, 'M', P.sex == 'male', dict(type='gender', printed='M', value=P.sex) if P.sex == 'male' else None)
    check(L + 507, y - 21, 'F', P.sex == 'female', dict(type='gender', printed='F', value=P.sex) if P.sex == 'female' else None)
    y -= fh
    field(L, y, 340, fh, 'Street address', ad['line'][0], dict(type='address_line', printed=ad['line'][0])); field(L + 340, y, R - L - 340, fh, 'Home phone', phone, dict(type='phone', printed=phone))
    y -= fh
    field(L, y, 190, fh, 'City', ad['city'], dict(type='city', printed=ad['city'])); field(L + 190, y, 70, fh, 'State', ad['state'], dict(type='state', printed=ad['state']))
    field(L + 260, y, 80, fh, 'ZIP', ad['postalCode'], dict(type='postal_code', printed=ad['postalCode']))
    ssn4 = 'XXX-XX-' + ssn[-4:]; field(L + 340, y, R - L - 340, fh, 'SSN (last 4 digits only)', ssn4, dict(type='ssn_last4', printed=ssn4))
    y -= fh
    field(L, y, 340, 38, 'Marital status', '')
    for i, lab in enumerate(['Single', 'Married', 'Divorced', 'Widowed']):
        on = (lab == 'Single' and marital == 'Never Married') or lab.lower() == marital.lower()
        check(L + 6 + i * 82, y - 28, lab, on, dict(type='marital_status', printed=lab, fhir_text=marital) if on else None)
    field(L + 340, y, R - L - 340, 38, 'Preferred language', lang, dict(type='language', printed=lang))
    y -= 38
    field(L, y, 340, fh, 'Race', race, dict(type='race', printed=race), hsize - 1); field(L + 340, y, R - L - 340, fh, 'Ethnicity', eth, dict(type='ethnicity', printed=eth), hsize - 1)
    y -= fh
    field(L, y, 340, fh, 'Emergency contact - name / relationship', '', dict(type='emergency_contact', printed=None, note='left blank: Synthea has no contact')); field(L + 340, y, R - L - 340, fh, 'Emergency contact - phone', '')
    y -= fh + 10
    section(y, W['intake_sec2']); y -= 14
    field(L, y, 250, fh, 'Primary insurance plan', org['plan'], dict(type='insurance_plan', printed=org['plan'], source='renderer_generated', synthea_says='NO_INSURANCE'), hsize - 1)
    field(L + 250, y, 170, fh, 'Member ID', member, dict(type='member_id', printed=member, source='renderer_generated'), hsize - 1)
    field(L + 420, y, R - L - 420, fh, 'Group #', group, dict(type='group_number', printed=group, source='renderer_generated'), hsize - 1)
    y -= fh + 10
    section(y, W['intake_sec3']); y -= 14
    field(L, y, R - L, fh, 'Chief complaint (in your own words)', chief, dict(type='chief_complaint', printed=chief, source='renderer_generated'), hsize + 0.5)
    y -= fh + 10
    section(y, W['intake_sec4']); y -= 14
    c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.rect(L, y - 30, R - L, 30, stroke=1, fill=0)
    nka = not allergies
    check(L + 8, y - 20, 'No known allergies', nka, dict(type='allergy', printed='No known allergies', none_recorded=True) if nka else None)
    check(L + 150, y - 20, 'Yes - list:', not nka)
    if not nka:
        txt = ', '.join(dict.fromkeys(a['printed'] for a in allergies))[:60]
        hw(L + 215, y - 21, txt, hsize - 1.5)
        for a in list(dict.fromkeys(a['printed'] for a in allergies))[:3]:
            al = next(x for x in allergies if x['printed'] == a); fact(type='allergy', system='SNOMED', code=al['code'], fhir_display=al['display'], printed=a, resource_id=al['id'])
    y -= 30 + 10

    def history_block(y):
        section(y, W['intake_sec5']); y -= 14
        c.setStrokeColor(colors.black); c.rect(L, y - 62, R - L, 62, stroke=1, fill=0)
        for i, (label, _) in enumerate(HISTORY_BOXES):
            col, row = i % 3, i // 3; on = label in ticked; f = None
            if on:
                h = ticked[label]; f = dict(type='condition', system='SNOMED', code=h['code'], fhir_display=h['display'], printed=label, resource_id=h['id'], onset=h['onset'])
            check(L + 8 + col * 175, y - 15 - row * 14, label, on, f)
        y -= 62 + 10
        section(y, W['intake_sec6']); y -= 14
        c.rect(L, y - 66, R - L, 66, stroke=1, fill=0)
        for i in range(3):
            yy = y - 20 - i * 19; c.setStrokeColor(GREY); c.setLineWidth(0.4); c.line(L + 8, yy - 3, R - 8, yy - 3)
            if i < len(meds):
                m = meds[i]; txt = re.sub(r'\s+', ' ', re.sub(r'\b(oral|tablet|extended release|capsule|gel)\b', '', med_words(m['display'], False)[0], flags=re.I)).strip()
                extra = {}
                if i == 0 and plant(P)['kind'] == 'dose' and re.search(r'\d', txt):
                    canon = txt; txt = re.sub(r'(\d+(?:\.\d+)?)', lambda mm: f'{float(mm.group(1)) * 2:g}', txt, count=1)
                    extra = dict(planted='dose_conflict', canonical_printed=canon, authoritative_source='discharge_summary or pharmacy record (see POLICY)')
                hw(L + 14, yy, txt, hsize + 0.5); fact(type='medication', system='RxNorm', code=m['code'], fhir_display=m['display'], printed=txt, source='patient_reported', resource_id=m['id'], **extra)
        return y - 66 - 12

    def signature(y):
        c.setFont(FN(st['fonts']['body']), 7.8); c.setFillColor(colors.black)
        c.drawString(L, y, 'I certify the information above is correct and consent to evaluation and treatment.'); y -= 30
        c.setStrokeColor(colors.black); c.setLineWidth(0.6); c.line(L, y, L + 290, y); c.line(L + 320, y, R, y)
        c.setFont(FN(st['fonts']['body']), 6.5); c.setFillColor(GREY); c.drawString(L, y - 8, 'PATIENT SIGNATURE'); c.drawString(L + 320, y - 8, 'DATE')
        sig = f'{P.first} {mi + ". " if mi else ""}{P.last}'
        c.saveState(); c.translate(L + 12, y + 4); c.rotate(2); c.setFont(hand, hsize + 7); c.setFillColor(ink); c.drawString(0, 0, sig); c.restoreState()
        hw(L + 326, y + 3, dd(form_iso), hsize); fact(type='signature', printed=sig)

    if not two_pages:
        y = history_block(y); signature(y)
    else:
        c.setFont(FN(st['fonts']['body'], italic=True), 8); c.setFillColor(GREY); c.drawString(L, y - 4, 'Continued on page 2: medical history, medications, consent.')
    doc._footer(c, f"{P.last}, {P.first}   Reg. {reg}   {W['intake_title']}", 1, total); c.showPage()
    # ================= page 2 =================
    if two_pages:
        page[0] = 2
        doc._header(c, info, 2, 'continuation')
        y = Ht - doc.cont_top - 8
        y = history_block(y)
        section(y, 'FAMILY HISTORY / PHARMACY' if key == 'L3' else 'G. Pharmacy and Preferred Contact'); y -= 14
        field(L, y, 340, fh, 'Preferred pharmacy', '', None); field(L + 340, y, R - L - 340, fh, 'Pharmacy phone', '', None); y -= fh + 14
        c.setFont(FN(st['fonts']['body']), 8); c.setFillColor(colors.black)
        for t in ['CONSENT TO TREAT: I authorize the hospital and its clinicians to provide the care they consider necessary.',
                  'ASSIGNMENT OF BENEFITS: I authorize payment of insurance benefits directly to the hospital for services provided.',
                  'PRIVACY NOTICE: I have been offered a copy of the Notice of Privacy Practices.']:
            c.drawString(L, y, t); y -= 14
        y -= 16; signature(y)
        doc._footer(c, f"{P.last}, {P.first}   Reg. {reg}   {W['intake_title']}", 2, total); c.showPage()
    c.save()
    truth = dict(pdf=os.path.basename(pdf), document_type='intake_form', layout=key, total_pages=total, source_file=os.path.basename(P.path),
                 patient=dict(fhir_id=P.id, fhir_name=P.fhir_name, birth_date=P.dob, gender=P.sex), printed_name=f'{P.last}, {P.first} {mi}.', registration=reg,
                 page_info=[dict(page=i + 1, role='first' if i == 0 else 'continuation', marker=st['marker'].format(x=i + 1, y=total), title_words_on_page=(i == 0 or st['cont'] in ('full', 'compact'))) for i in range(total)],
                 notes=dict(handwriting=f'{hand} font, jittered', insurance='INVENTED: Synthea records NO_INSURANCE for this patient', chief_complaint='INVENTED: derived from the encounter reason',
                            emergency_contact='blank on purpose', ssn='only last 4 printed'), facts=facts)
    json.dump(truth, open(pdf[:-4] + '.truth.json', 'w', encoding='utf-8'), indent=1)
    return pdf, truth
