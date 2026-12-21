"""Render the insurance paperwork (2 pages) + truth JSON.

"Style E": payer letterhead, teal palette, an insurance-card graphic, benefits table, and an admission-authorization
notice. Dates are written long ("January 26, 2025"). Plan name / member ID / group # are the ones INVENTED on the intake
form (Synthea says NO_INSURANCE). Benefit amounts, effective date, authorization number and the ICD-10 code are also
renderer_generated. The admission itself (dates, facility) is real Synthea data.

Usage: python render_insurance.py <patient_json>
"""
import json, os, sys, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from render_lab_report import clean, OUT
from render_discharge_summary import load, find_episode, us
from render_intake_form import INSURANCE, insurance_ids

TEAL = colors.HexColor('#0b6e6e'); DARK = colors.HexColor('#12302f'); LIGHT = colors.HexColor('#e1f0ef'); GREY = colors.HexColor('#666666')
PAYER_PHONE = '1-800-555-0133'
PAYER_ADDR = 'PO Box 4400, Worcester, MA 01613'
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
# ICD-10-CM chosen by the renderer for the principal diagnosis (STEMI). Check before using it for scoring.
ICD10 = ('I21.3', 'ST elevation (STEMI) myocardial infarction of unspecified site')
SNOMED_STEMI = '401303003'


def long_date(iso):
    return f'{MONTHS[int(iso[5:7]) - 1]} {int(iso[8:10])}, {iso[:4]}'


def render(path):
    R, byurl = load(path)
    er, imp = find_episode(R)
    pat = R['Patient'][0]
    n = pat['name'][0]
    first, last = clean(n['given'][0]), clean(n['family'])
    mi = clean(n['given'][1])[0].upper() if len(n['given']) > 1 else ''
    dob, sex = pat['birthDate'], pat['gender']
    ad = pat['address'][0]
    adm, dis = imp['period']['start'][:10], imp['period']['end'][:10]
    member = insurance_ids(pat['id'])
    h = hashlib.md5((pat['id'] + 'auth').encode()).hexdigest().upper()
    auth = 'AUTH-' + str(int(h[:9], 16))[:8]
    notice_iso = adm[:8] + f'{int(adm[8:]) + 1:02d}'
    effective = '2024-01-01'
    name_card = f'{first.upper()} {mi} {last.upper()}'
    name_letter = f'{first} {mi}. {last}'
    facts = []

    def fact(page, **k): facts.append({**k, 'page': page})
    GEN = dict(source='renderer_generated')

    os.makedirs(OUT, exist_ok=True)
    acc = 'INS-' + hashlib.md5((pat['id'] + 'ins').encode()).hexdigest()[:6].upper()
    pdf = os.path.join(OUT, f'insurance_{acc}.pdf')
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle('Insurance Coverage & Authorization')
    W, H = letter
    L, Rm = 54, W - 54
    TOTAL = 2

    def letterhead(pg):
        c.setFillColor(TEAL); c.rect(0, H - 70, W, 70, stroke=0, fill=1)
        c.setFillColor(colors.white); c.setFont('Helvetica-Bold', 20); c.drawString(L, H - 40, INSURANCE['payer'].upper())
        c.setFont('Helvetica', 8.5); c.drawString(L, H - 55, f'Member Services {PAYER_PHONE}   |   {PAYER_ADDR}')
        c.setFont('Helvetica-Bold', 10); c.drawRightString(Rm, H - 40, 'COVERAGE & AUTHORIZATION')
        c.setFont('Helvetica', 8.5); c.drawRightString(Rm, H - 55, f'Member ID {member}')
        c.setFillColor(colors.black)

    def footer(pg):
        c.setStrokeColor(GREY); c.setLineWidth(0.5); c.line(L, 54, Rm, 54)
        c.setFont('Helvetica', 8); c.setFillColor(GREY)
        c.drawString(L, 42, f'{name_letter}   |   Member ID {member}   |   Ref {acc}')
        c.drawRightString(Rm, 42, f'Page {pg} of {TOTAL}')
        c.setFont('Helvetica-Oblique', 7.5); c.drawString(L, 31, 'CONFIDENTIAL - protected health information. Synthetic data for testing only.')
        c.setFillColor(colors.black)

    def kv(y, pairs, x0=L, xv=150, size=9.5, lead=15):
        for k, v in pairs:
            c.setFont('Helvetica-Bold', size); c.setFillColor(DARK); c.drawString(x0, y, k)
            c.setFont('Helvetica', size); c.setFillColor(colors.black); c.drawString(x0 + xv, y, v); y -= lead
        return y

    # ================= PAGE 1: card + eligibility =================
    letterhead(1)
    y = H - 110
    c.setFont('Helvetica-Bold', 12); c.setFillColor(DARK); c.drawString(L, y, 'Member ID Card'); y -= 12
    cx, cw, ch = L, 320, 212
    c.setFillColor(TEAL); c.roundRect(cx, y - ch, cw, ch, 10, stroke=0, fill=1)
    c.setFillColor(colors.HexColor('#e8b04a')); c.rect(cx, y - 50, cw, 5, stroke=0, fill=1)
    c.setFillColor(colors.white); c.setFont('Helvetica-Bold', 14); c.drawString(cx + 14, y - 24, INSURANCE['payer'])
    c.setFont('Helvetica', 8); c.drawString(cx + 14, y - 38, INSURANCE['plan'].split('(')[1].rstrip(')') + ' Plan')
    rows = [('MEMBER', name_card), ('MEMBER ID', member), ('GROUP #', INSURANCE['group']), ('PLAN', INSURANCE['plan']),
            ('EFFECTIVE', effective[5:7] + '/' + effective[8:10] + '/' + effective[2:4])]
    yy = y - 74
    for k, v in rows:
        c.setFont('Helvetica', 6.5); c.drawString(cx + 14, yy + 9, k); c.setFont('Helvetica-Bold', 10.5); c.drawString(cx + 14, yy - 2, v); yy -= 25
    c.setFont('Helvetica', 6.5); c.drawString(cx + 14, y - ch + 10, f'ER: $250 copay   |   Member Services {PAYER_PHONE}')
    fact(1, type='plan_name', printed=INSURANCE['plan'], **GEN); fact(1, type='member_id', printed=member, **GEN)
    fact(1, type='group_number', printed=INSURANCE['group'], **GEN)
    fact(1, type='subscriber_name', printed=name_card, **GEN)
    fact(1, type='coverage_effective', printed=effective[5:7] + '/' + effective[8:10] + '/' + effective[2:4], iso=effective, **GEN)
    y -= ch + 28

    c.setFont('Helvetica-Bold', 12); c.setFillColor(DARK); c.drawString(L, y, 'Eligibility & Benefits Summary'); y -= 8
    c.setStrokeColor(TEAL); c.setLineWidth(1.4); c.line(L, y, Rm, y); y -= 18
    y = kv(y, [('Subscriber:', name_letter), ('Date of birth:', long_date(dob)), ('Relationship:', 'Self'),
               ('Coverage status:', 'ACTIVE'), ('Effective date:', long_date(effective)), ('Verified on:', long_date(adm)), ('Plan type:', 'PPO - preferred provider')])
    fact(1, type='patient_name', printed=name_letter); fact(1, type='birth_date', printed=long_date(dob), iso=dob)
    fact(1, type='coverage_status', printed='ACTIVE', **GEN)
    y -= 6
    c.setFillColor(LIGHT); c.rect(L, y - 4, Rm - L, 16, stroke=0, fill=1)
    c.setFillColor(DARK); c.setFont('Helvetica-Bold', 9); c.drawString(L + 6, y, 'BENEFIT'); c.drawString(300, y, 'IN-NETWORK'); c.drawString(430, y, 'OUT-OF-NETWORK'); y -= 18
    ben = [('Individual deductible', '$1,500', '$3,000'), ('Out-of-pocket maximum', '$5,000', '$10,000'), ('Emergency room visit', '$250 copay', '$250 copay'),
           ('Inpatient hospital stay', '20% after deductible', '40% after deductible'), ('Primary care visit', '$25 copay', '40% after deductible'),
           ('Prescription drugs (generic)', '$10 copay', 'Not covered')]
    for b, a, o in ben:
        c.setFont('Helvetica', 9.5); c.setFillColor(colors.black); c.drawString(L + 6, y, b); c.drawString(300, y, a); c.drawString(430, y, o)
        c.setStrokeColor(colors.HexColor('#cccccc')); c.setLineWidth(0.4); c.line(L, y - 5, Rm, y - 5); y -= 17
        fact(1, type='benefit', printed_name=b, in_network=a, out_of_network=o, **GEN)
    y -= 6
    c.setFont('Helvetica-Oblique', 8); c.setFillColor(GREY)
    c.drawString(L, y, 'Benefits are a summary only and are not a guarantee of payment. Verification valid on the date shown.')
    footer(1); c.showPage()

    # ================= PAGE 2: authorization notice =================
    letterhead(2)
    y = H - 110
    c.setFont('Helvetica-Bold', 12); c.setFillColor(DARK); c.drawString(L, y, 'Notice of Inpatient Admission Authorization'); y -= 8
    c.setStrokeColor(TEAL); c.setLineWidth(1.4); c.line(L, y, Rm, y); y -= 20
    c.setFont('Helvetica', 9.5); c.setFillColor(colors.black)
    c.drawString(L, y, f'Date of notice: {long_date(notice_iso)}'); y -= 13
    c.drawString(L, y, f'{name_letter}'); y -= 13; c.drawString(L, y, ad['line'][0]); y -= 13; c.drawString(L, y, f"{ad['city']}, {ad['state']} {ad['postalCode']}"); y -= 24
    fact(2, type='notice_date', printed=long_date(notice_iso), iso=notice_iso, **GEN)
    c.drawString(L, y, f'Dear {first} {last}:'); y -= 18
    for line in ['We have reviewed the admission below and approved it as medically necessary. This notice is not a bill.',
                 'Please keep it with your records and share it with your care team if you are asked about coverage.']:
        c.drawString(L, y, line); y -= 13
    y -= 10
    c.setFillColor(LIGHT); c.rect(L, y - 168, Rm - L, 178, stroke=0, fill=1)
    y -= 6
    y = kv(y, [('Authorization #:', auth), ('Status:', 'APPROVED'), ('Member:', name_letter), ('Member ID:', member), ('Group #:', INSURANCE['group']),
               ('Facility:', 'Fitchburg Memorial Hospital'), ('Admission date:', long_date(adm)), ('Discharge date:', long_date(dis)),
               ('Level of care:', 'Inpatient - acute'), ('Days authorized:', '2')], x0=L + 10, xv=130)
    fact(2, type='authorization_number', printed=auth, **GEN); fact(2, type='authorization_status', printed='APPROVED', **GEN)
    fact(2, type='member_id', printed=member, **GEN); fact(2, type='group_number', printed=INSURANCE['group'], **GEN)
    fact(2, type='facility', printed='Fitchburg Memorial Hospital')
    fact(2, type='admission_date', printed=long_date(adm), iso=adm); fact(2, type='discharge_date', printed=long_date(dis), iso=dis)
    fact(2, type='days_authorized', printed='2', value=2, **GEN)
    y -= 26
    c.setFont('Helvetica-Bold', 10); c.setFillColor(DARK); c.drawString(L, y, 'Diagnosis on file'); y -= 15
    c.setFont('Helvetica', 9.5); c.setFillColor(colors.black)
    c.drawString(L + 6, y, f'{ICD10[0]}'); c.drawString(L + 70, y, f'{ICD10[1]}')
    fact(2, type='condition', system='ICD-10-CM', code=ICD10[0], printed=f'{ICD10[0]} {ICD10[1]}', snomed_equivalent=SNOMED_STEMI,
         note='ICD-10 code chosen by the renderer; Synthea records only SNOMED', **GEN)
    y -= 34
    for line in ['Questions? Call Member Services at ' + PAYER_PHONE + ' and have your member ID ready.',
                 'If you disagree with this decision you may request a review within 180 days of this notice.']:
        c.setFont('Helvetica', 9); c.drawString(L, y, line); y -= 13
    y -= 18
    c.setFont('Helvetica', 9.5); c.drawString(L, y, 'Sincerely,'); y -= 14
    c.setFont('Helvetica-Bold', 9.5); c.drawString(L, y, 'Utilization Management Department'); y -= 13
    c.setFont('Helvetica', 9.5); c.drawString(L, y, INSURANCE['payer'])
    footer(2); c.showPage(); c.save()

    truth = dict(pdf=os.path.basename(pdf), document_type='insurance', style='E', total_pages=TOTAL, source_file=os.path.basename(path),
                 patient=dict(fhir_id=pat['id'], fhir_name=' '.join(n['given'] + [n['family']]), printed_name=name_letter, birth_date=dob, gender=sex),
                 notes=dict(insurance='INVENTED: Synthea records NO_INSURANCE for this patient (all Claims/EOBs say so)',
                            icd10='I21.3 chosen by the renderer; check it before scoring',
                            real_from_synthea='patient identity, admission/discharge dates, facility'),
                 facts=facts)
    tp = pdf[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf, tp, truth


if __name__ == '__main__':
    p, t, tr = render(sys.argv[1])
    print(os.path.basename(p), '| pages', tr['total_pages'], '| facts', len(tr['facts']), dict(collections.Counter(f['type'] for f in tr['facts'])))
