"""docgen.docs_insurance - insurance paperwork in any layout: page 1 member card + benefits; then an admission-authorization notice;
L2/L3 add a coverage-rules page. Plan, IDs, benefits, dates of coverage and authorization number are INVENTED (Synthea says NO_INSURANCE);
the admission (dates, diagnosis text) is real. ICD-10 codes come from a tiny hand-made table and are UNVERIFIED.
"""
import os, sys, random, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from styles import D
from pager import Doc, HEX
from docs_lab import finish, safe, HEADER_TOP
from reportlab.lib import colors

ICD10 = {'acute st segment elevation myocardial infarction': 'I21.3', 'acute non-st segment elevation myocardial infarction': 'I21.4', 'myocardial infarction': 'I21.9',
         'epidermal burn of skin': 'T30.0', 'fracture of bone': 'T14.8XXA', 'fracture of forearm': 'S52.90XA', 'osteoporotic fracture of bone': 'M80.00XA',
         'whiplash injury to neck': 'S13.4XXA', 'injury of neck': 'S19.9XXA'}
GEN = dict(source='renderer_generated')
BEN = [('Individual deductible', '$1,500', '$3,000'), ('Out-of-pocket maximum', '$5,000', '$10,000'), ('Emergency room visit', '$250 copay', '$250 copay'),
       ('Inpatient hospital stay', '20% after deductible', '40% after deductible'), ('Primary care visit', '$25 copay', '40% after deductible'),
       ('Specialist visit', '$50 copay', '40% after deductible'), ('Prescription drugs (generic)', '$10 copay', 'Not covered'), ('Diagnostic imaging', '20% after deductible', '40% after deductible')]
RULES = [('Elective inpatient admission', 'Required', '3 business days before'), ('Emergency admission', 'Notify within 48 hours', 'After admission'), ('MRI / CT / PET imaging', 'Required', 'Before the exam'),
         ('Durable medical equipment over $500', 'Required', 'Before purchase'), ('Outpatient surgery', 'Required', '5 business days before'), ('Physical therapy beyond 20 visits', 'Required', 'After visit 20'),
         ('Specialty drugs', 'Required', 'Before first fill'), ('Primary care and routine labs', 'Not required', '-')]


def build_insurance(P, st, outdir, ep=None):
    ep = ep or get_episode(P)
    if not ep: return None
    W, org = st['words'], st['orgs']
    dd = lambda iso: D(st, 'ins', iso)
    PL = plant(P); canon_name = fmt_name(P.first, P.middle, P.last, st['name']['ins'])
    name = fmt_name(P.first, P.middle, PL['var_last'], st['name']['ins'])
    NV = dict(planted='name_variant', canonical_name=canon_name)
    dob_ins = PL['wrong_dob'] if PL['kind'] == 'dob' else P.dob
    DV = dict(planted='dob_conflict', canonical_iso=P.dob, authoritative_source='intake_form') if PL['kind'] == 'dob' else {}
    member = make_id(st['ids']['member'], P.id, 'member'); group = make_id(st['ids']['group'], P.id, 'group')
    auth = make_id(st['ids']['auth'], P.id, ep['imp']['id'])
    effective = '2024-01-01'; notice = (datetime.date.fromisoformat(ep['adm_date']) + datetime.timedelta(days=1)).isoformat()
    doc = Doc(st, HEADER_TOP[st['header']])
    pri, acc = doc.col['primary'], doc.col['accent']; fam = doc.fam
    # ---------- page 1: card + eligibility ----------
    doc.heading(W['ins_card'])
    cx, cw, ch = doc.L, 330, 176; top = doc.y + 6
    doc.rect(cx, top - ch, cw, ch, acc, None)
    doc.rect(cx, top - 44, cw, 5, HEX('#e8b04a'), None)
    doc.text(cx + 14, top - 24, org['payer'], fam['head'], 14, colors.white, bold=True)
    rows = [('MEMBER', name.upper()), ('MEMBER ID', member), ('GROUP #', group), ('PLAN', org['plan']), ('EFFECTIVE', fmt_date(effective, 'us_short'))]
    yy = top - 68
    for k, v in rows:
        doc.text(cx + 14, yy + 9, k, fam['body'], 6.5, colors.white); doc.text(cx + 14, yy - 2, v, fam['body'], 10.2, colors.white, bold=True); yy -= 23
    doc.text(cx + 14, top - ch + 9, f"Member Services {org['payer_phone']}", fam['body'], 6.8, colors.white)
    doc.fact([dict(type='plan_name', printed=org['plan'], **GEN), dict(type='member_id', printed=member, **GEN), dict(type='group_number', printed=group, **GEN),
              dict(type='subscriber_name', printed=name.upper(), **GEN, **NV), dict(type='coverage_effective', printed=fmt_date(effective, 'us_short'), iso=effective, **GEN)])
    doc.y = top - ch - 26
    doc.heading(W['ins_elig'])
    doc.kv([[('Subscriber', name), ('Coverage status', 'ACTIVE')], [('Date of birth', dd(dob_ins)), ('Effective date', dd(effective))], [('Relationship', 'Self'), ('Verified on', dd(ep['adm_date']))],
            [('Plan type', org['plan'].split('(')[-1].rstrip(')')), ('Group', group)]], boxed=False, label_w=90)
    doc.fact([dict(type='patient_name', printed=name, **NV), dict(type='birth_date', printed=dd(dob_ins), iso=dob_ins, **DV), dict(type='coverage_status', printed='ACTIVE', **GEN)])
    doc.table([('Benefit', 200, 'l'), ('In-network', 140, 'l'), ('Out-of-network', 140, 'l')],
              [dict(cells=list(b), facts=[dict(type='benefit', printed_name=b[0], in_network=b[1], out_of_network=b[2], **GEN)]) for b in BEN])
    doc.para('Benefits are a summary only and are not a guarantee of payment.', italic=True, size=st['size'] - 1.5)
    # ---------- page 2: authorization notice ----------
    doc.new_page()
    doc.heading(W['ins_auth'])
    ad = P.pat['address'][0]
    doc.para(f"Date of notice: {dd(notice)}", gap=1, facts=[dict(type='notice_date', printed=dd(notice), iso=notice, **GEN)])
    for ln in (name, ad['line'][0], f"{ad['city']}, {ad['state']} {ad['postalCode']}"): doc.para(ln, gap=0)
    doc.space(8); doc.para(f'Dear {P.first} {P.last}:')
    doc.para('We have reviewed the admission below and approved it as medically necessary. This notice is not a bill. Please keep it with your records and share it with your care team if asked about coverage.')
    los = max(ep['los'], 1)
    doc.kv([[('Authorization #', auth), ('Status', 'APPROVED')], [('Member', name), ('Member ID', member)], [('Group #', group), ('Facility', org['hospital'])],
            [('Admission date', dd(ep['adm_date'])), ('Discharge date', dd(ep['dis_date']))], [('Level of care', 'Inpatient - acute'), ('Days authorized', str(los + 1))]], boxed=True, label_w=95)
    doc.fact([dict(type='authorization_number', printed=auth, **GEN), dict(type='authorization_status', printed='APPROVED', **GEN), dict(type='member_id', printed=member, **GEN),
              dict(type='group_number', printed=group, **GEN), dict(type='facility', printed=org['hospital']), dict(type='admission_date', printed=dd(ep['adm_date']), iso=ep['adm_date']),
              dict(type='discharge_date', printed=dd(ep['dis_date']), iso=ep['dis_date']), dict(type='days_authorized', printed=str(los + 1), value=los + 1, **GEN)])
    doc.heading('Diagnosis on file')
    for d in ep['dx'][:3]:
        code = ICD10.get(d['printed'].lower())
        if code:
            doc.para(f"{code}   {d['printed']}", indent=6, gap=1, facts=[dict(type='condition', system='ICD-10-CM', code=code, printed=f"{code} {d['printed']}", snomed_equivalent=d['code'], icd10_unverified=True, **GEN)])
        else:
            doc.para(d['printed'], indent=6, gap=1, facts=[dict(type='condition', system=None, code=None, printed=d['printed'], note='no ICD-10 code in the renderer table', **GEN)])
    doc.space(8)
    doc.para(f"Questions? Call Member Services at {org['payer_phone']} and have your member ID ready. If you disagree with this decision you may request a review within 180 days of this notice.")
    doc.space(10); doc.para('Sincerely,', gap=1); doc.para('Utilization Management Department', bold=True, gap=1); doc.para(org['payer'])
    if st['key'] != 'L1':
        doc.new_page()
        doc.heading(W['ins_cov'])
        doc.table([('Service', 220, 'l'), ('Pre-authorization', 130, 'l'), ('When', 130, 'l')],
                  [dict(cells=list(r), facts=[dict(type='coverage_rule', printed_name=r[0], rule=r[1], when=r[2], **GEN)]) for r in RULES])
        doc.para('This list is not complete. Contact Member Services before scheduling any service you are unsure about.', italic=True, size=st['size'] - 1.5)
    hdr = dict(org=org['payer'], addr=f"{org['payer_addr']}  |  {org['payer_phone']}", title=W['ins_title'], right=f'Member ID {member}', patient_line=f"{name}    Member ID {member}")
    return finish(doc, P, st, outdir, 'insurance_' + safe(member), 'insurance', hdr, f"{name}   Member ID {member}",
                  extra=dict(printed_name=name, member_id=member,
                             notes=dict(insurance='INVENTED: Synthea records NO_INSURANCE for this patient', icd10='codes from a tiny hand-made table; UNVERIFIED', real_from_synthea='patient identity, admission/discharge dates, diagnosis text')))
