"""Render fax cover sheets (1 page each) + truth JSON. Junk by design: no clinical content, but they carry
sender / recipient / date / "Pages: N" and look near-identical from one fax to the next (a trap for the duplicate detector).

"Style F": classic fax cover - big FAX title, TO/FROM table, URGENT/REVIEW/COMMENT/REPLY checkboxes, a fax-machine
header strip, small-print confidentiality notice. "Pages" (cover included) is read from the real document's truth file,
so the cover agrees with the pages that follow it.

Usage: python render_fax_cover.py <patient_json>      (writes one cover per document type already in rendered\)
"""
import json, os, sys, glob, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from render_lab_report import OUT
from render_discharge_summary import load

MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
RECIPIENT = dict(org='Greenfield Clinical Records Center', attn='Records Intake', fax='(413) 555-0166', phone='(413) 555-0150')

# one row per document we have rendered: truth-file glob, sender, sent date, subject line, comment, patient name on cover?
COVERS = [
    dict(key='lab', glob='lab_report_*.truth.json', org='Northgate Regional Laboratory', dept='Client Services', fax='(508) 555-0144',
         phone='(508) 555-0142', sent='2025-01-27', time='08:14', re='Laboratory results', with_name=True, urgent=False,
         comment='Final lab report attached as requested.'),
    dict(key='discharge', glob='discharge_summary_*.truth.json', org='Fitchburg Memorial Hospital', dept='Health Information Management', fax='(978) 555-0110',
         phone='(978) 555-0100', sent='2025-01-28', time='09:41', re='Discharge summary', with_name=True, urgent=True,
         comment='Please file under the patient chart. Call with any questions.'),
    dict(key='radiology', glob='radiology_*.truth.json', org='Fitchburg Memorial Hospital', dept='Radiology & Cardiac Imaging', fax='(978) 555-0192',
         phone='(978) 555-0191', sent='2025-01-28', time='09:47', re='Imaging reports (chest X-ray, echocardiogram)', with_name=False, urgent=False,
         comment='Two reports enclosed.'),
    dict(key='intake', glob='intake_form_*.truth.json', org='Fitchburg Memorial Hospital', dept='ED Registration', fax='(978) 555-0121',
         phone='(978) 555-0120', sent='2025-01-28', time='09:52', re='Patient registration form', with_name=True, urgent=False, comment=''),
    dict(key='insurance', glob='insurance_*.truth.json', org='Bay State Health Plan', dept='Utilization Management', fax='(508) 555-0188',
         phone='1-800-555-0133', sent='2025-01-29', time='14:05', re='Coverage verification and admission authorization', with_name=False, urgent=False,
         comment='Authorization notice and member eligibility.'),
]
CONF = ('CONFIDENTIALITY NOTICE: This facsimile contains confidential information intended only for the named recipient. If you have received it '
        'in error, please notify the sender immediately by telephone and destroy all copies. Any review, disclosure, copying or distribution '
        'by anyone other than the intended recipient is strictly prohibited.')


def wrap(c, text, font, size, width):
    from reportlab.lib.utils import simpleSplit
    return simpleSplit(text, font, size, width)


def render_cover(spec, patient_name, doc_truth):
    W, H = letter
    L, Rm = 54, W - 54
    pages_total = doc_truth['total_pages'] + 1                              # cover counted, as fax machines do
    d = spec['sent']
    date_long = f'{MON[int(d[5:7]) - 1]} {int(d[8:10])}, {d[:4]}'
    tag = hashlib.md5((spec['key'] + doc_truth['pdf']).encode()).hexdigest()[:6].upper()
    pdf = os.path.join(OUT, f"fax_cover_{spec['key']}_{tag}.pdf")
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle('Fax Cover Sheet')
    facts = []

    def fact(**k): facts.append({**k, 'page': 1})

    # fax-machine header strip (what the transmitting machine prints at the very top)
    strip = f"{MON[int(d[5:7]) - 1].upper()} {int(d[8:10]):02d} {d[:4]} {spec['time']}   FROM: {spec['org'].upper()[:26]}  {spec['fax']}   TO: {RECIPIENT['fax']}   P.1/{pages_total}"
    c.setFont('Courier', 7.5); c.setFillColor(colors.black); c.drawString(L, H - 28, strip)
    c.setLineWidth(0.4); c.line(L, H - 33, Rm, H - 33)

    c.setFont('Helvetica-Bold', 54); c.drawString(L, H - 105, 'FAX')
    c.setFont('Helvetica-Bold', 13); c.drawRightString(Rm, H - 70, spec['org'].upper())
    c.setFont('Helvetica', 9.5); c.drawRightString(Rm, H - 85, spec['dept'])
    c.drawRightString(Rm, H - 98, f"Tel {spec['phone']}    Fax {spec['fax']}")
    c.setLineWidth(2.5); c.line(L, H - 118, Rm, H - 118)
    fact(type='sender_org', printed=spec['org']); fact(type='sender_department', printed=spec['dept'])
    fact(type='sender_fax', printed=spec['fax']); fact(type='sender_phone', printed=spec['phone'])

    # TO / FROM table
    y = H - 150
    rows = [('DATE:', date_long, 'PAGES (including cover):', str(pages_total)),
            ('TO:', RECIPIENT['org'], 'FAX:', RECIPIENT['fax']),
            ('ATTN:', RECIPIENT['attn'], 'PHONE:', RECIPIENT['phone']),
            ('FROM:', f"{spec['org']} - {spec['dept']}", 'FAX:', spec['fax']),
            ('RE:', spec['re'] + (f' - {patient_name}' if spec['with_name'] else ''), 'PHONE:', spec['phone'])]
    c.setStrokeColor(colors.black)
    for a, b, a2, b2 in rows:
        c.setFont('Helvetica-Bold', 10); c.drawString(L + 4, y, a); c.setFont('Helvetica', 10)
        for i, ln in enumerate(wrap(c, b, 'Helvetica', 10, 205)[:2]): c.drawString(L + 56, y - i * 11, ln)
        c.setFont('Helvetica-Bold', 10); c.drawString(330, y, a2); c.setFont('Helvetica', 10); c.drawString(330 + (128 if len(a2) > 8 else 50), y, b2)
        c.setLineWidth(0.4); c.line(L, y - 15, Rm, y - 15); y -= 30
    fact(type='sent_date', printed=date_long, iso=d); fact(type='pages_declared', printed=str(pages_total), value=pages_total,
                                                           follows_pdf=doc_truth['pdf'])
    fact(type='recipient_org', printed=RECIPIENT['org']); fact(type='recipient_fax', printed=RECIPIENT['fax'])
    fact(type='subject', printed=spec['re'])
    if spec['with_name']: fact(type='patient_name_on_cover', printed=patient_name)

    # checkboxes
    y -= 6
    for i, (lab, on) in enumerate([('URGENT', spec['urgent']), ('FOR REVIEW', not spec['urgent']), ('PLEASE COMMENT', False), ('PLEASE REPLY', False)]):
        x = L + 6 + i * 128
        c.setLineWidth(0.8); c.rect(x, y - 2, 11, 11, stroke=1, fill=0)
        if on:
            c.setLineWidth(1.8); c.line(x + 2, y + 4, x + 5, y + 1); c.line(x + 5, y + 1, x + 10, y + 10)
        c.setFont('Helvetica-Bold', 9); c.drawString(x + 16, y, lab)
    fact(type='priority', printed='URGENT' if spec['urgent'] else 'FOR REVIEW')
    y -= 36

    # comments
    c.setFont('Helvetica-Bold', 10); c.drawString(L, y, 'COMMENTS:'); y -= 8
    c.setLineWidth(0.8); c.rect(L, y - 120, Rm - L, 120, stroke=1, fill=0)
    if spec['comment']:
        c.setFont('Helvetica', 10)
        for i, ln in enumerate(wrap(c, spec['comment'], 'Helvetica', 10, Rm - L - 16)): c.drawString(L + 8, y - 18 - i * 13, ln)
    y -= 150
    # confidentiality notice
    c.setFont('Helvetica', 7.5); c.setFillColor(colors.HexColor('#333333'))
    for i, ln in enumerate(wrap(c, CONF, 'Helvetica', 7.5, Rm - L)): c.drawString(L, y - i * 10, ln)
    c.setFont('Helvetica', 8); c.setFillColor(colors.HexColor('#666666'))
    c.drawString(L, 42, 'Synthetic data for testing only.'); c.drawRightString(Rm, 42, f'Page 1 of 1  (cover)')
    c.showPage(); c.save()

    truth = dict(pdf=os.path.basename(pdf), document_type='cover_sheet', style='F', total_pages=1,
                 precedes=dict(pdf=doc_truth['pdf'], document_type=doc_truth['document_type'], pages=doc_truth['total_pages']),
                 clinical_facts='none (junk page by design)',
                 note='All near-identical in layout: the duplicate detector must NOT merge covers that differ only in sender, date or page count.',
                 facts=facts)
    tp = pdf[:-4] + '.truth.json'
    json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)
    return pdf, tp, truth


if __name__ == '__main__':
    R, _ = load(sys.argv[1])
    n = R['Patient'][0]['name'][0]
    import re
    clean = lambda s: re.sub(r'\d+', '', s).strip()
    pname = f"{clean(n['family']).upper()}, {clean(n['given'][0]).upper()} {clean(n['given'][1])[0].upper()}." if len(n['given']) > 1 else clean(n['family']).upper()
    for spec in COVERS:
        for tf in sorted(glob.glob(os.path.join(OUT, spec['glob']))):
            if spec['key'] == 'radiology' and 'echo' in tf: continue     # one cover for the pair; pages = both reports
            dt = json.load(open(tf, encoding='utf-8'))
            if spec['key'] == 'radiology':                                   # two 1-page reports travel together
                echo = json.load(open(glob.glob(os.path.join(OUT, 'radiology_echo_*.truth.json'))[0], encoding='utf-8'))
                dt = {**dt, 'total_pages': dt['total_pages'] + echo['total_pages'], 'pdf': dt['pdf'] + ' + ' + echo['pdf']}
            p, t, tr = render_cover(spec, pname, dt)
            print(os.path.basename(p), '| precedes', tr['precedes']['document_type'], tr['precedes']['pages'], 'p | declares', [f['printed'] for f in tr['facts'] if f['type'] == 'pages_declared'][0])
