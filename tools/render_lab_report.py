"""Render ONE Synthea encounter's lab results as a lab-report PDF + a ground-truth JSON.

Usage: python render_lab_report.py <patient_json> [encounter_id]
The PDF is "Style A" (one fake lab letterhead). Every row's page number is recorded
in the truth file, because Stage 7 needs every field traced back to its page.
"""
import os
import json, re, sys, os, hashlib, collections
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'rendered')

# LOINC -> (name as a lab prints it, panel, low, high, sex-specific override)
# Reference ranges are SIMPLIFIED adult ranges chosen by us. Synthea provides none.
LAB = {
 '6690-2':  ('WBC',                     'COMPLETE BLOOD COUNT', 4.0, 11.0),
 '789-8':   ('RBC',                     'COMPLETE BLOOD COUNT', {'male': (4.5, 5.9), 'female': (4.1, 5.1)}, None),
 '718-7':   ('Hemoglobin',              'COMPLETE BLOOD COUNT', {'male': (13.5, 17.5), 'female': (12.0, 15.5)}, None),
 '4544-3':  ('Hematocrit',              'COMPLETE BLOOD COUNT', {'male': (41, 53), 'female': (36, 46)}, None),
 '787-2':   ('MCV',                     'COMPLETE BLOOD COUNT', 80, 100),
 '785-6':   ('MCH',                     'COMPLETE BLOOD COUNT', 27, 33),
 '786-4':   ('MCHC',                    'COMPLETE BLOOD COUNT', 32, 36),
 '788-0':   ('RDW',                     'COMPLETE BLOOD COUNT', 11.5, 14.5),
 '777-3':   ('Platelet Count',          'COMPLETE BLOOD COUNT', 150, 400),
 '2345-7':  ('Glucose',                 'CHEMISTRY PANEL', 70, 99),
 '3094-0':  ('Urea Nitrogen (BUN)',     'CHEMISTRY PANEL', 7, 20),
 '2160-0':  ('Creatinine',              'CHEMISTRY PANEL', 0.7, 1.3),
 '17861-6': ('Calcium',                 'CHEMISTRY PANEL', 8.5, 10.2),
 '2951-2':  ('Sodium',                  'CHEMISTRY PANEL', 136, 145),
 '2823-3':  ('Potassium',               'CHEMISTRY PANEL', 3.5, 5.1),
 '2075-0':  ('Chloride',                'CHEMISTRY PANEL', 98, 107),
 '2028-9':  ('CO2, Total',              'CHEMISTRY PANEL', 22, 29),
 '33914-3': ('eGFR',                    'CHEMISTRY PANEL', 60, None),
 '2885-2':  ('Total Protein',           'CHEMISTRY PANEL', 6.0, 8.3),
 '1751-7':  ('Albumin',                 'CHEMISTRY PANEL', 3.5, 5.0),
 '1975-2':  ('Bilirubin, Total',        'CHEMISTRY PANEL', 0.1, 1.2),
 '6768-6':  ('Alkaline Phosphatase',    'CHEMISTRY PANEL', 44, 147),
 '1742-6':  ('ALT',                     'CHEMISTRY PANEL', 7, 56),
 '1920-8':  ('AST',                     'CHEMISTRY PANEL', 10, 40),
 '21377-7': ('Magnesium',               'CHEMISTRY PANEL', 1.7, 2.2),
 '2093-3':  ('Cholesterol, Total',      'LIPID PANEL', None, 200),
 '2571-8':  ('Triglycerides',           'LIPID PANEL', None, 150),
 '18262-6': ('LDL Cholesterol',         'LIPID PANEL', None, 100),
 '2085-9':  ('HDL Cholesterol',         'LIPID PANEL', 40, None),
 '4548-4':  ('Hemoglobin A1c',          'OTHER TESTS', 4.0, 5.6),
 '6301-6':  ('INR',                     'OTHER TESTS', 0.8, 1.1),
 '3173-2':  ('aPTT',                    'OTHER TESTS', 25, 35),
 '89579-7': ('Troponin I, cardiac',     'OTHER TESTS', None, 14),
}
PANEL_ORDER = ['COMPLETE BLOOD COUNT', 'CHEMISTRY PANEL', 'LIPID PANEL', 'OTHER TESTS']
PRINT_UNIT = {'10*3/uL': 'x10^3/uL', '10*6/uL': 'x10^6/uL', '{INR}': ''}

LAB_NAME = 'Northgate Regional Laboratory'
LAB_ADDR = '1200 Medical Park Drive, Suite 300 | Worcester, MA 01605 | Tel (508) 555-0142'


def clean(s):                       # Synthea appends digits to names (<synthea name>) - real records do not
    return re.sub(r'\d+', '', s).strip()


def rng(code, sex):
    e = LAB.get(code)
    if not e: return None, None
    lo, hi = e[2], e[3]
    if isinstance(lo, dict): lo, hi = lo.get(sex, lo['male'])
    return lo, hi


def fmt(v):
    return f'{v:.1f}' if abs(v) < 1000 else f'{v:.0f}'


def range_text(lo, hi):
    if lo is None and hi is None: return ''
    if lo is None: return f'< {fmt(hi)}'
    if hi is None: return f'> {fmt(lo)}'
    return f'{fmt(lo)} - {fmt(hi)}'


def flag_for(v, lo, hi):
    if lo is not None and v < lo: return 'L'
    if hi is not None and v > hi: return 'H'
    return ''


def load(path, enc_id=None):
    b = json.load(open(path, encoding='utf-8'))
    R = collections.defaultdict(list)
    for e in b['entry']: R[e['resource']['resourceType']].append(e['resource'])
    labs = [r for r in R['Observation'] if r.get('valueQuantity')
            and r['category'][0]['coding'][0]['code'] == 'laboratory']
    by = collections.Counter(r['encounter']['reference'].split(':')[-1] for r in labs)
    enc_id = enc_id or by.most_common(1)[0][0]
    enc = next(e for e in R['Encounter'] if e['id'] == enc_id)
    return R['Patient'][0], enc, [r for r in labs if r['encounter']['reference'].endswith(enc_id)]


def build_rows(obs, sex):
    rows = []
    for r in obs:
        c = next(x for x in r['code']['coding'] if x['system'] == 'http://loinc.org')
        v, u = r['valueQuantity']['value'], r['valueQuantity'].get('unit', '')
        lo, hi = rng(c['code'], sex)
        known = c['code'] in LAB
        rows.append(dict(loinc=c['code'], loinc_display=c['display'],
                         printed_name=LAB[c['code']][0] if known else c['display'],
                         panel=LAB[c['code']][1] if known else 'OTHER TESTS',
                         value=v, value_printed=fmt(v), ucum_unit=u, printed_unit=PRINT_UNIT.get(u, u),
                         ref_low=lo, ref_high=hi, ref_printed=range_text(lo, hi), flag=flag_for(v, lo, hi),
                         observation_id=r['id']))
    rows.sort(key=lambda x: (PANEL_ORDER.index(x['panel']), 0))   # stable: keeps Synthea order inside a panel
    return rows


def render(patient_path, enc_id=None):
    patient, enc, obs = load(patient_path, enc_id)
    sex = patient['gender']
    n = patient['name'][0]
    name = clean(' '.join(n['given'])) + ' ' + clean(n['family'])
    dob = patient['birthDate']
    when = obs[0]['effectiveDateTime']
    prov = next((p['individual'].get('display') for p in enc.get('participant', []) if p.get('individual')), 'Staff Physician')
    seed = hashlib.md5(patient['id'].encode()).hexdigest()
    acc = f'LAB-{seed[:4].upper()}-{seed[4:9].upper()}'
    mrn = 'MRN' + str(int(seed[:8], 16))[:8]
    rows = build_rows(obs, sex)

    # ---- layout ----
    W, H = letter
    L, Rm = 48, W - 48
    cols = dict(name=L + 6, value=290, unit=345, rng=425, flag=520)
    RH = 16
    pages_items = [[]]
    ycur = H - 216                      # where rows start on page 1 (below the patient block)
    page_floor = 70
    panels = collections.OrderedDict()
    for r in rows: panels.setdefault(r['panel'], []).append(r)
    for pname, prs in panels.items():
        need = 26 + RH * min(2, len(prs))                       # keep header with >= 2 rows
        if ycur - need < page_floor:
            pages_items.append([]); ycur = H - 124
        pages_items[-1].append(('panel', pname)); ycur -= 26
        for r in prs:
            if ycur - RH < page_floor:
                pages_items.append([('panel', pname + ' (continued)')]); ycur = H - 124 - 26
            pages_items[-1].append(('row', r)); ycur -= RH
    total = len(pages_items)

    os.makedirs(OUT, exist_ok=True)
    pdf_path = os.path.join(OUT, f'lab_report_{acc}.pdf')
    c = canvas.Canvas(pdf_path, pagesize=letter)
    c.setTitle(f'Laboratory Report {acc}')
    truth_rows = []
    NAVY = colors.HexColor('#12355b')

    for pg, items in enumerate(pages_items, 1):
        # letterhead (full on p1, slim on others)
        c.setFillColor(NAVY); c.rect(0, H - 62, W, 62, stroke=0, fill=1)
        c.setFillColor(colors.white); c.setFont('Helvetica-Bold', 17); c.drawString(L, H - 32, LAB_NAME)
        c.setFont('Helvetica', 8); c.drawString(L, H - 48, LAB_ADDR)
        c.setFont('Helvetica-Bold', 10); c.drawRightString(Rm, H - 32, 'LABORATORY REPORT')
        c.setFont('Helvetica', 8); c.drawRightString(Rm, H - 48, f'Accession: {acc}')
        c.setFillColor(colors.black)
        y = H - 82
        if pg == 1:
            c.setFont('Helvetica-Bold', 9); c.setFillColor(NAVY); c.drawString(L, y, 'PATIENT INFORMATION'); y -= 14
            c.setFillColor(colors.black)
            info = [('Patient Name:', name.upper()), ('Date of Birth:', dob), ('Sex:', sex.capitalize()), ('MRN:', mrn)]
            info2 = [('Accession No.:', acc), ('Collected:', when[:16].replace('T', ' ')),
                     ('Ordering Provider:', clean(prov)), ('Report Status:', 'FINAL')]
            for k, (a, b2) in enumerate(info):
                yy = y - k * 14
                c.setFont('Helvetica-Bold', 9); c.drawString(L, yy, a); c.setFont('Helvetica', 9); c.drawString(L + 85, yy, b2)
                a2, b3 = info2[k]
                c.setFont('Helvetica-Bold', 9); c.drawString(310, yy, a2); c.setFont('Helvetica', 9); c.drawString(310 + 100, yy, b3)
            y -= 4 * 14 + 8
            c.setStrokeColor(colors.HexColor('#999999')); c.line(L, y, Rm, y); y -= 14
            c.setFont('Helvetica-Oblique', 8); c.setFillColor(colors.HexColor('#555555'))
            c.drawString(L, y, 'Specimen: Venous blood / serum.  H = above reference range, L = below reference range.'); y -= 22
            c.setFillColor(colors.black)
        else:
            c.setFont('Helvetica', 8.5)
            c.drawString(L, y, f'Patient: {name.upper()}    DOB: {dob}    MRN: {mrn}    Collected: {when[:10]}'); y -= 22

        # column header (each page)
        c.setFillColor(colors.HexColor('#e8eef5')); c.rect(L, y - 4, Rm - L, 16, stroke=0, fill=1)
        c.setFillColor(colors.black); c.setFont('Helvetica-Bold', 8.5)
        c.drawString(cols['name'], y, 'TEST'); c.drawString(cols['value'], y, 'RESULT'); c.drawString(cols['unit'], y, 'UNITS')
        c.drawString(cols['rng'], y, 'REFERENCE RANGE'); c.drawString(cols['flag'], y, 'FLAG')
        y -= 20
        for kind, item in items:
            if kind == 'panel':
                c.setFont('Helvetica-Bold', 9); c.setFillColor(NAVY); c.drawString(L, y - 6, item); c.setFillColor(colors.black)
                c.setStrokeColor(colors.HexColor('#cccccc')); c.line(L, y - 9, Rm, y - 9); y -= 26
            else:
                r = item
                abn = bool(r['flag'])
                c.setFont('Helvetica-Bold' if abn else 'Helvetica', 9)
                c.drawString(cols['name'], y, r['printed_name']); c.drawString(cols['value'], y, r['value_printed'])
                c.setFont('Helvetica', 9); c.drawString(cols['unit'], y, r['printed_unit']); c.drawString(cols['rng'], y, r['ref_printed'])
                if abn:
                    c.setFillColor(colors.HexColor('#b00020')); c.setFont('Helvetica-Bold', 9); c.drawString(cols['flag'], y, r['flag'])
                    c.setFillColor(colors.black)
                y -= RH
                truth_rows.append({**r, 'page': pg, 'document_page_index': pg})
        # footer
        c.setStrokeColor(colors.HexColor('#999999')); c.line(L, 50, Rm, 50)
        c.setFont('Helvetica', 8); c.setFillColor(colors.HexColor('#555555'))
        c.drawString(L, 38, f'Patient: {name.upper()}   MRN: {mrn}   Accession: {acc}')
        c.drawRightString(Rm, 38, f'Page {pg} of {total}')
        c.drawString(L, 27, 'CONFIDENTIAL - contains protected health information. Synthetic data for testing only.')
        if pg == total:
            c.setFont('Helvetica-Bold', 8); c.drawCentredString(W / 2, 62, '*** END OF REPORT ***')
        c.setFillColor(colors.black)
        c.showPage()
    c.save()

    truth = dict(
        pdf=os.path.basename(pdf_path), document_type='lab_report', style='A', total_pages=total, source_file=os.path.basename(patient_path),
        patient=dict(fhir_id=patient['id'], fhir_name=' '.join(n['given'] + [n['family']]), printed_name=name.upper(),
                     birth_date=dob, gender=sex, printed_mrn=mrn),
        encounter_id=enc['id'], accession=acc, collected=when, ordering_provider_printed=clean(prov),
        reference_ranges_note='Chosen by the renderer (simplified adult ranges). Synthea supplies none; flags are derived.',
        results=truth_rows)
    tp = pdf_path[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf_path, tp, truth


if __name__ == '__main__':
    p, t, tr = render(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(p); print(t)
    print('pages', tr['total_pages'], '| results', len(tr['results']), '| abnormal', sum(1 for r in tr['results'] if r['flag']))
