"""Render the episode's two imaging procedures as radiology reports (chest X-ray, echocardiogram).

"Style C": old-RIS printout look - Helvetica labels, Courier body, ALL-CAPS section labels, dates as 26-JAN-2025.
Synthea has no imaging reports or findings, so FINDINGS / IMPRESSION / echo MEASUREMENTS are written by this
renderer from a template and are marked source=renderer_generated in the truth file.

Usage: python render_radiology.py <patient_json>      (writes 2 PDFs + 2 truth files)
"""
import json, os, sys, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from render_lab_report import clean, OUT
from render_discharge_summary import Writer, load, find_episode, linked

HOSPITAL = 'FITCHBURG MEMORIAL HOSPITAL'
DEPT = 'DEPARTMENT OF RADIOLOGY & CARDIAC IMAGING'
ADDR = '275 Nichols Road, Fitchburg, MA 01420   Tel (978) 555-0191'
RADIOLOGIST = {'xray': 'Priya Nair, MD (Diagnostic Radiology)', 'echo': 'Daniel Okeke, MD (Cardiology)'}
MON = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

EXAMS = {
    'xray': dict(snomed_display='Plain X-ray of chest (procedure)', printed='XR CHEST, PORTABLE 1 VIEW', modality='DX', accprefix='RAD-X',
                 indication='Acute myocardial infarction (MI), ST-elevation. Evaluate for pulmonary edema.',
                 technique='Single portable AP view of the chest obtained in the emergency department.',
                 comparison='None available.',
                 findings=['Cardiac silhouette is at the upper limit of normal in size.',
                           'Mild pulmonary vascular congestion.',
                           'No focal consolidation, pleural effusion, or pneumothorax.',
                           'Mediastinal contours are within normal limits.',
                           'No acute osseous abnormality.'],
                 impression=['Mild pulmonary vascular congestion with borderline cardiomegaly.',
                             'No focal consolidation, pleural effusion, or pneumothorax.'],
                 measurements=[]),
    'echo': dict(snomed_display='Transthoracic echocardiography (procedure)', printed='ECHO TRANSTHORACIC COMPLETE (TTE)', modality='US', accprefix='ECH',
                 indication='Acute ST-elevation myocardial infarction (STEMI). Assess left ventricular function.',
                 technique='Complete transthoracic echocardiogram with 2D, M-mode, color and spectral Doppler imaging.',
                 comparison='None available.',
                 findings=['Left ventricle: normal cavity size with mildly reduced systolic function.',
                           'Hypokinesis of the anterior wall and apex.',
                           'Right ventricle: normal size and function.',
                           'Atria: normal size.',
                           'Valves: no significant stenosis or regurgitation.',
                           'Pericardium: no pericardial effusion.'],
                 impression=['Mildly reduced left ventricular systolic function, LVEF approximately 45%.',
                             'Anterior and apical hypokinesis, consistent with the clinical history of acute MI.',
                             'No significant valvular disease. No pericardial effusion.'],
                 # (printed name, value, printed unit, UCUM unit, LOINC or None). Only LVEF has a code we are sure of;
                 # the others are deliberately left UNCODED to test "unmapped is acceptable".
                 measurements=[('LVEF (visual estimate)', 45, '%', '%', '10230-1'),
                               ('LV internal diameter, diastole', 5.2, 'cm', 'cm', None),
                               ('Left atrial diameter', 3.8, 'cm', 'cm', None),
                               ('Interventricular septum, diastole', 1.1, 'cm', 'cm', None)]),
}


def dmy(iso):   # 2025-01-26 -> 26-JAN-2025
    return f'{iso[8:10]}-{MON[int(iso[5:7]) - 1]}-{iso[:4]}'


class RW(Writer):
    TOP1 = letter[1] - 140
    TOP2 = letter[1] - 96

    def label(self, t):
        self.ensure(50); self.y -= 6
        self.op('text', self.L, self.y, 'Helvetica-Bold', 9.5, t.upper() + ':', colors.black); self.y -= 14


def render_one(path, kind):
    R, byurl = load(path)
    er, imp = find_episode(R)
    ex = EXAMS[kind]
    pat = R['Patient'][0]
    proc = next(p for e in (er, imp) for p in linked(R, 'Procedure', e['id']) if p['code']['coding'][0]['display'] == ex['snomed_display'])
    pc = proc['code']['coding'][0]
    n = pat['name'][0]
    first, last = clean(n['given'][0]), clean(n['family'])
    name_printed = f'{last.upper()}, {first.upper()}'
    dob, sex = pat['birthDate'], pat['gender']
    start = proc['performedPeriod']['start']
    exam_date = start[:10]
    age = int(exam_date[:4]) - int(dob[:4]) - ((exam_date[5:10]) < dob[5:])
    mrn = 'H-' + str(int(hashlib.md5(('H' + pat['id']).encode()).hexdigest()[:8], 16))[:7]          # same hospital as the discharge summary
    acc = ex['accprefix'] + '-' + hashlib.md5((pat['id'] + kind).encode()).hexdigest()[:7].upper()
    rep_iso = f"{exam_date[:8]}{int(exam_date[8:]) + 1:02d}"                                           # reported next day
    ordering = clean(next(p['individual']['display'] for p in er['participant']))

    w = RW()
    top = w.y + 4
    info = [('PATIENT:', name_printed, 'ACCESSION:', acc), ('DOB:', dmy(dob), 'EXAM DATE:', f"{dmy(exam_date)} {start[11:16]}"),
            ('AGE/SEX:', f"{age}Y / {sex[0].upper()}", 'REPORT DATE:', dmy(rep_iso)), ('MRN:', mrn, 'ORDERED BY:', ordering),
            ('EXAM:', ex['printed'], 'STATUS:', 'FINAL')]
    for a, b, c2, d in info:
        w.op('text', w.L, w.y, 'Helvetica-Bold', 9, a, colors.black); w.op('text', w.L + 62, w.y, 'Courier', 9.5, b, colors.black)
        w.op('text', 330, w.y, 'Helvetica-Bold', 9, c2, colors.black); w.op('text', 330 + 78, w.y, 'Courier', 9.5, d, colors.black)
        w.y -= 14
    w.op('line', w.L, top + 10, w.R, top + 10, 0.8); w.op('line', w.L, w.y + 6, w.R, w.y + 6, 0.8)
    w.fact([dict(type='patient_name', printed=name_printed), dict(type='birth_date', printed=dmy(dob), iso=dob),
            dict(type='gender', printed=sex[0].upper(), value=sex), dict(type='mrn', printed=mrn), dict(type='age', printed=f'{age}Y', value=age),
            dict(type='exam_date', printed=f"{dmy(exam_date)} {start[11:16]}", iso=start),
            dict(type='imaging_exam', system='SNOMED', code=pc['code'], fhir_display=pc['display'], printed=ex['printed'], resource_id=proc['id'], modality=ex['modality']),
            dict(type='ordering_provider', printed=ordering)])
    w.y -= 6
    GEN = dict(source='renderer_generated')
    w.label('Clinical indication'); w.para(ex['indication'], font='Courier', size=9.5, lead=13, facts=[dict(type='indication', printed=ex['indication'], **GEN)])
    w.label('Technique'); w.para(ex['technique'], font='Courier', size=9.5, lead=13)
    w.label('Comparison'); w.para(ex['comparison'], font='Courier', size=9.5, lead=13)
    w.label('Findings')
    for f in ex['findings']:
        w.para(f, font='Courier', size=9.5, lead=13, gap=2, facts=[dict(type='finding', printed=f, **GEN)])
    if ex['measurements']:
        w.label('Measurements'); w.y -= 2
        widths = [250, 80, 70]
        w.table_row(['Parameter', 'Value', 'Unit'], widths, font='Courier', size=9, lead=12, header=True)
        for nm, v, pu, uc, lo in ex['measurements']:
            w.table_row([nm, str(v), pu], widths, font='Courier', size=9, lead=12,
                        facts=[dict(type='measurement', printed_name=nm, value=v, value_printed=str(v), printed_unit=pu, ucum_unit=uc,
                                    system='LOINC' if lo else None, code=lo, coded=bool(lo), **GEN)])
    w.label('Impression')
    for i, t in enumerate(ex['impression'], 1):
        w.para(f'{i}. {t}', font='Courier', size=9.5, lead=13, gap=3, facts=[dict(type='impression', printed=t, **GEN)])
    w.y -= 8; w.ensure(50)
    w.op('line', w.L, w.y, w.L + 220, w.y, 0.5)
    w.op('text', w.L, w.y - 12, 'Helvetica', 8.5, f'Electronically signed by: {RADIOLOGIST[kind]}', colors.black)
    w.op('text', w.L, w.y - 24, 'Helvetica', 8.5, f'Signed: {dmy(rep_iso)} 08:12', colors.black)
    w.fact([dict(type='radiologist', printed=RADIOLOGIST[kind])])

    total = len(w.pages)
    os.makedirs(OUT, exist_ok=True)
    pdf = os.path.join(OUT, f'radiology_{kind}_{acc}.pdf')
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle(f'Radiology Report {acc}')
    Wd, Ht = letter
    for pn, ops in enumerate(w.pages, 1):
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 13); c.drawString(w.L, Ht - 46, HOSPITAL)
        c.setFont('Helvetica-Bold', 9); c.drawString(w.L, Ht - 60, DEPT)
        c.setFont('Helvetica', 8); c.drawString(w.L, Ht - 72, ADDR)
        c.setFont('Helvetica-Bold', 12); c.drawRightString(w.R, Ht - 46, 'RADIOLOGY REPORT')
        c.setFont('Helvetica', 8.5); c.drawRightString(w.R, Ht - 60, f'Accession {acc}')
        c.setLineWidth(1.6); c.setStrokeColor(colors.black); c.line(w.L, Ht - 80, w.R, Ht - 80)
        if pn > 1:
            c.setFont('Courier', 9); c.drawString(w.L, Ht - 94, f'{name_printed}  MRN {mrn}  {ex["printed"]}  (cont.)')
        for o in ops:
            if o[0] == 'text': _, x, y, f, s, t, col = o; c.setFont(f, s); c.setFillColor(col); c.drawString(x, y, t)
            elif o[0] == 'line': _, x1, y1, x2, y2, lw = o; c.setLineWidth(lw); c.setStrokeColor(colors.black); c.line(x1, y1, x2, y2)
            elif o[0] == 'rect': _, x, y, ww, hh, col = o; c.setFillColor(col); c.rect(x, y, ww, hh, stroke=0, fill=1)
        c.setStrokeColor(colors.black); c.setLineWidth(0.5); c.line(w.L, 54, w.R, 54)
        c.setFillColor(colors.black); c.setFont('Courier', 8); c.drawString(w.L, 42, f'{name_printed}  MRN {mrn}  ACC {acc}')
        c.drawRightString(w.R, 42, f'Page {pn} of {total}')
        c.setFont('Helvetica-Oblique', 7.5); c.drawString(w.L, 31, 'CONFIDENTIAL - protected health information. Synthetic data for testing only.')
        c.showPage()
    c.save()
    truth = dict(pdf=os.path.basename(pdf), document_type='radiology_report', subtype=kind, style='C', total_pages=total, source_file=os.path.basename(path),
                 patient=dict(fhir_id=pat['id'], fhir_name=' '.join(n['given'] + [n['family']]), printed_name=name_printed, birth_date=dob, gender=sex, printed_mrn=mrn),
                 accession=acc, note='findings/impression/measurements are renderer_generated; Synthea provides only the procedure record.', facts=w.facts)
    tp = pdf[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf, tp, truth


if __name__ == '__main__':
    for kind in ('xray', 'echo'):
        p, t, tr = render_one(sys.argv[1], kind)
        print(os.path.basename(p), '| pages', tr['total_pages'], '| facts', len(tr['facts']), dict(collections.Counter(f['type'] for f in tr['facts'])))
