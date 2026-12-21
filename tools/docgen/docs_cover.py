"""docgen.docs_cover - fax cover sheets in any layout. Junk by design: no clinical facts, near-identical to each other.
'Pages' (cover included) is read from the real document's truth file so the cover agrees with the pages that follow it.
"""
import os, sys, random, hashlib, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from common import *
from styles import D
from pager import Doc, HEX
from docs_lab import safe

RECIPIENT = dict(org='Greenfield Clinical Records Center', attn='Records Intake', fax='(413) 555-0166', phone='(413) 555-0150')
CONF = ('CONFIDENTIALITY NOTICE: This facsimile contains confidential information intended only for the named recipient. If you have received it in error, '
        'please notify the sender immediately by telephone and destroy all copies. Any review, disclosure, copying or distribution by anyone other than the intended recipient is strictly prohibited.')
SUBJECT = {'lab_report': 'Laboratory results', 'discharge_summary': 'Discharge summary', 'radiology_report': 'Imaging reports', 'intake_form': 'Patient registration form', 'insurance': 'Coverage verification and admission authorization'}
COMMENT = {'lab_report': 'Final lab report attached as requested.', 'discharge_summary': 'Please file under the patient chart. Call with any questions.', 'radiology_report': 'Reports enclosed.',
           'intake_form': '', 'insurance': 'Authorization notice and member eligibility.'}
OFFSET = {'lab_report': 1, 'discharge_summary': 2, 'radiology_report': 2, 'intake_form': 2, 'insurance': 3}


def sender(st, dtype):
    o = st['orgs']
    return {'lab_report': (o['lab'], o['lab_dept'], o['lab_fax'], o['lab_addr'].split('|')[-1].split('-')[-1].strip()), 'discharge_summary': (o['hospital'], 'Health Information Management', o['him_fax'], o['hosp_addr'].split('|')[-1].split('-')[-1].strip()),
            'radiology_report': (o['rad'], o['rad_dept'].title(), o['rad_fax'], o['rad_addr'].split('Tel')[-1].strip()), 'intake_form': (o['hospital'], o['reg_dept'], o['reg_fax'], o['hosp_addr'].split('|')[-1].split('-')[-1].strip()),
            'insurance': (o['payer'], 'Utilization Management', o['payer_fax'], o['payer_phone'])}[dtype]


def build_cover(P, st, outdir, group, ep):
    """group = list of truth dicts (the document(s) this cover announces; same type)."""
    W = st['words']; dtype = group[0]['document_type']
    org_name, dept, fax, phone = sender(st, dtype)
    pages = 1 + sum(t['total_pages'] for t in group)
    sent = (datetime.date.fromisoformat(ep['dis_date']) + datetime.timedelta(days=OFFSET[dtype])).isoformat()
    rng = random.Random(int(hashlib.md5((P.id + dtype + st['key']).encode()).hexdigest()[:8], 16))
    hh, mm = rng.randint(7, 16), rng.randint(0, 59)
    dd = lambda iso: D(st, 'cover', iso)
    pname = fmt_name(P.first, P.middle, P.last, st['name']['cover'])
    with_name = dtype in ('lab_report', 'discharge_summary', 'intake_form') if st['key'] != 'L3' else dtype in ('discharge_summary', 'insurance')
    urgent = dtype == 'discharge_summary' and st['key'] != 'L2'
    tag = make_id(st['ids']['cover'], P.id, dtype, st['key'])
    pdf = os.path.join(outdir, f'fax_cover_{dtype}_{safe(tag)}.pdf'); os.makedirs(outdir, exist_ok=True)
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle('Fax Cover Sheet')
    Wd, Ht = letter; L, R = 54, Wd - 54
    fam = st['fonts']['body']; head = st['fonts']['head']; pri = HEX(st['colors']['primary']); acc = HEX(st['colors']['accent'])
    facts = []
    def fact(**k): facts.append({**k, 'page': 1})
    mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(sent[5:7]) - 1]
    strip = f"{mon.upper()} {int(sent[8:10]):02d} {sent[:4]} {hh:02d}:{mm:02d}   FROM: {org_name.upper()[:26]}  {fax}   TO: {RECIPIENT['fax']}   P.1/{pages}"
    c.setFont(FN('CourierNew'), 7.5); c.setFillColor(colors.black); c.drawString(L, Ht - 28, strip); c.setLineWidth(0.4); c.line(L, Ht - 33, R, Ht - 33)
    key = st['key']
    if key == 'L1':
        c.setFont(FN(head, True), 54); c.drawString(L, Ht - 105, W['cover_title'])
        c.setFont(FN(head, True), 13); c.drawRightString(R, Ht - 70, org_name.upper()); c.setFont(FN(fam), 9.5); c.drawRightString(R, Ht - 85, dept); c.drawRightString(R, Ht - 98, f'Tel {phone}    Fax {fax}')
        c.setLineWidth(2.5); c.line(L, Ht - 118, R, Ht - 118); y = Ht - 150
    elif key == 'L2':
        c.setFillColor(pri); c.setFont(FN(head, True), 20); c.drawCentredString(Wd / 2, Ht - 70, W['cover_title']); c.setFillColor(colors.black)
        c.setFont(FN(head, True), 12); c.drawCentredString(Wd / 2, Ht - 92, org_name); c.setFont(FN(fam), 9); c.drawCentredString(Wd / 2, Ht - 106, f'{dept}  -  Tel {phone}  -  Fax {fax}')
        c.setStrokeColor(pri); c.setLineWidth(1.5); c.line(L, Ht - 116, R, Ht - 116); y = Ht - 150
    else:
        c.setFillColor(acc); c.setFont(FN(head, True), 30); c.drawString(L, Ht - 80, W['cover_title']); c.setFillColor(colors.black)
        c.setFont(FN(head, True), 10.5); c.drawRightString(R, Ht - 62, org_name); c.setFont(FN(fam), 8.5); c.drawRightString(R, Ht - 75, f'{dept} | {phone} | {fax}')
        c.setStrokeColor(acc); c.setLineWidth(1.6); c.line(L, Ht - 92, R, Ht - 92); y = Ht - 125
    fact(type='sender_org', printed=org_name); fact(type='sender_department', printed=dept); fact(type='sender_fax', printed=fax); fact(type='sender_phone', printed=phone)
    subject = SUBJECT[dtype] + (f' - {pname}' if with_name else '')
    rows = [('DATE:', dd(sent), 'PAGES (incl. cover):' if key != 'L3' else 'TOTAL PAGES:', str(pages)), ('TO:', RECIPIENT['org'], 'FAX:', RECIPIENT['fax']), ('ATTN:', RECIPIENT['attn'], 'PHONE:', RECIPIENT['phone']),
            ('FROM:', f'{org_name} - {dept}', 'FAX:', fax), ('RE:', subject, 'PHONE:', phone)]
    for a, b, a2, b2 in rows:
        c.setFillColor(pri if key != 'L1' else colors.black); c.setFont(FN(fam, True), 10); c.drawString(L + 4, y, a)
        c.setFillColor(colors.black); c.setFont(FN(fam), 10)
        for i, ln in enumerate(simpleSplit(b, FN(fam), 10, 205)[:2]): c.drawString(L + 58, y - i * 11, ln)
        c.setFont(FN(fam, True), 10); c.drawString(330, y, a2); c.setFont(FN(fam), 10); c.drawString(330 + (122 if len(a2) > 8 else 50), y, b2)
        if key == 'L1': c.setLineWidth(0.4); c.line(L, y - 15, R, y - 15)
        elif key == 'L2': c.setLineWidth(0.4); c.setStrokeColor(HEX('#999999')); c.rect(L, y - 17, R - L, 26, stroke=1, fill=0)
        y -= 30
    fact(type='sent_date', printed=dd(sent), iso=sent); fact(type='pages_declared', printed=str(pages), value=pages, follows_pdf=' + '.join(t['pdf'] for t in group))
    fact(type='recipient_org', printed=RECIPIENT['org']); fact(type='recipient_fax', printed=RECIPIENT['fax']); fact(type='subject', printed=SUBJECT[dtype])
    if with_name: fact(type='patient_name_on_cover', printed=pname)
    y -= 6
    for i, (lab, on) in enumerate([('URGENT', urgent), ('FOR REVIEW', not urgent), ('PLEASE COMMENT', False), ('PLEASE REPLY', False)]):
        x = L + 6 + i * 128; c.setStrokeColor(colors.black); c.setLineWidth(0.8); c.rect(x, y - 2, 11, 11, stroke=1, fill=0)
        if on: c.setLineWidth(1.8); c.line(x + 2, y + 4, x + 5, y + 1); c.line(x + 5, y + 1, x + 10, y + 10)
        c.setFillColor(colors.black); c.setFont(FN(fam, True), 9); c.drawString(x + 16, y, lab)
    fact(type='priority', printed='URGENT' if urgent else 'FOR REVIEW'); y -= 36
    c.setFont(FN(fam, True), 10); c.drawString(L, y, 'COMMENTS:' if key != 'L2' else 'Message:'); y -= 8
    c.setLineWidth(0.8); c.setStrokeColor(colors.black); c.rect(L, y - 120, R - L, 120, stroke=1, fill=0)
    if COMMENT[dtype]:
        c.setFont(FN(fam), 10)
        for i, ln in enumerate(simpleSplit(COMMENT[dtype], FN(fam), 10, R - L - 16)): c.drawString(L + 8, y - 18 - i * 13, ln)
    y -= 150
    c.setFont(FN(fam), 7.5); c.setFillColor(HEX('#333333'))
    for i, ln in enumerate(simpleSplit(CONF, FN(fam), 7.5, R - L)): c.drawString(L, y - i * 10, ln)
    c.setFont(FN(fam), 8); c.setFillColor(HEX('#666666')); c.drawString(L, 42, 'Synthetic data for testing only.')
    marker = st['marker'].format(x=1, y=1); c.drawRightString(R, 42, f'{marker}  (cover)')
    c.showPage(); c.save()
    truth = dict(pdf=os.path.basename(pdf), document_type='cover_sheet', layout=key, total_pages=1, clinical_facts='none (junk page by design)',
                 precedes=dict(pdfs=[t['pdf'] for t in group], document_type=dtype, pages=sum(t['total_pages'] for t in group)),
                 page_info=[dict(page=1, role='first', marker=marker, title_words_on_page=True)],
                 note='near-identical layout across covers: the duplicate detector must NOT merge covers that differ only in sender, date or page count', facts=facts)
    json.dump(truth, open(pdf[:-4] + '.truth.json', 'w', encoding='utf-8'), indent=1)
    return pdf, truth
