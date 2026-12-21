"""docgen.styles - the three layout families (L1, L2, L3). Each is a fictional health system with its own look AND wording.
A style pack changes: fonts, colours, letterhead design, how continuation pages look (compact / none / full),
date + name formats, ID formats, page-marker format, organisation names and the section titles / labels.
"""
from common import fmt_date

DEFAULT_WORDS = dict(
    # laboratory
    lab_title='LABORATORY REPORT', lab_cols=('TEST', 'RESULT', 'UNITS', 'REFERENCE RANGE', 'FLAG'), lab_collected='Collected', lab_acc='Accession No.',
    lab_note='H = above reference range, L = below reference range.', lab_specimen='Specimen: Venous blood / serum.', lab_status='FINAL',
    panel_names={'COMPLETE BLOOD COUNT': 'COMPLETE BLOOD COUNT', 'CHEMISTRY PANEL': 'CHEMISTRY PANEL', 'LIPID PANEL': 'LIPID PANEL', 'OTHER TESTS': 'OTHER TESTS'},
    lab_event='Specimen collected', lab_end='*** END OF REPORT ***', lab_ordering='Ordering Provider',
    # discharge summary
    dc_title='DISCHARGE SUMMARY', dc_dx='Discharge Diagnoses', dc_hist='Past Medical History', dc_proc='Procedures Performed', dc_allergy='Allergies',
    dc_course='Hospital Course', dc_results='Pertinent Results', dc_meds='Discharge Medications', dc_immun='Immunization Record',
    dc_followup='Follow-up', dc_instr='Patient Instructions', dc_priormeds='Medications Prior to Admission', dc_vitals='Vital Signs (most recent on record)', dc_daily='Hospital Day Summary', dc_sign='Attending Physician', dc_med_cols=('Medication', 'Dose', 'Route', 'Frequency'),
    # shared labels
    mrn='MRN', dob='Date of Birth', sex='Sex', patient='Patient Name', admit='Admission Date', discharge='Discharge Date', los='Length of Stay',
    attending='Attending Physician', disposition='Disposition', facility='Facility', age='Age',
    # radiology
    rad_title='RADIOLOGY REPORT', rad_indication='Clinical Indication', rad_technique='Technique', rad_comparison='Comparison', rad_findings='Findings',
    rad_impression='Impression', rad_measure='Measurements', rad_recs='Recommendations', rad_exam='EXAM', rad_exam_date='EXAM DATE', rad_signed='Electronically signed by',
    # intake form
    intake_title='PATIENT INTAKE FORM', intake_sub='Emergency Department - Patient Registration', intake_sec1='1. PATIENT INFORMATION', intake_sec2='2. INSURANCE',
    intake_sec3='3. REASON FOR VISIT', intake_sec4='4. ALLERGIES', intake_sec5='5. MEDICAL HISTORY  (check all that apply)', intake_sec6='6. CURRENT MEDICATIONS  (name and dose)',
    # insurance
    ins_title='COVERAGE & AUTHORIZATION', ins_card='Member ID Card', ins_elig='Eligibility & Benefits Summary', ins_auth='Notice of Inpatient Admission Authorization',
    ins_cov='Covered Services and Prior-Authorization Rules',
    # fax cover
    cover_title='FAX',
)

STYLES = {
    'L1': dict(
        key='L1', fonts=dict(body='Calibri', head='Calibri', mono='Consolas', hand='Hand1'), size=10, lead=13.5, ml=54, mr=54,
        colors=dict(primary='#12355b', accent='#0b6e6e', band_text='#ffffff', rule='#999999', zebra='#eef3f7'),
        header='banner', cont='compact', repeat_header=True, table_rules='rules', marker='Page {x} of {y}',
        date=dict(lab='iso', dc='us', rad='dmy', intake='us', ins='long', cover='long'),
        name=dict(lab='first_mi_last', dc='last_comma_first', rad='last_comma_first', ins='first_mi_last', cover='last_comma_first'),
        ids=dict(lab='LAB-{h4}-{h5}', mrn_lab='MRN{n8}', mrn_hosp='H-{n7}', rad='RAD-{h6}', member='BSH{n9}', group='G-{h5}', auth='AUTH-{n8}', reg='REG-{h6}', cover='CV-{h6}'),
        orgs=dict(hospital='Fitchburg Memorial Hospital', hosp_addr='275 Nichols Road  |  Fitchburg, MA 01420  |  Tel (978) 555-0188', hosp_short='Fitchburg Memorial Hospital',
                  lab='Northgate Regional Laboratory', lab_addr='1200 Medical Park Drive, Suite 300  |  Worcester, MA 01605  |  Tel (508) 555-0142', lab_fax='(508) 555-0144', lab_dept='Client Services',
                  rad='Fitchburg Memorial Hospital', rad_dept='DEPARTMENT OF RADIOLOGY & CARDIAC IMAGING', rad_addr='275 Nichols Road, Fitchburg, MA 01420   Tel (978) 555-0191', rad_fax='(978) 555-0192',
                  reg_dept='ED Registration', reg_fax='(978) 555-0121', him_fax='(978) 555-0110',
                  payer='Bay State Health Plan', payer_short='BSH', plan='Bay State Health Plan (PPO)', payer_addr='PO Box 4400, Worcester, MA 01613', payer_phone='1-800-555-0133', payer_fax='(508) 555-0188'),
        words={}),
    'L2': dict(
        key='L2', fonts=dict(body='Georgia', head='Georgia', mono='CourierNew', hand='Hand2'), size=9.8, lead=13.6, ml=58, mr=58,
        colors=dict(primary='#5b1a2b', accent='#8a5a44', band_text='#ffffff', rule='#777777', zebra='#f6efe9'),
        header='boxed', cont='none', repeat_header=False, table_rules='zebra', marker='{x} / {y}',
        date=dict(lab='us', dc='long', rad='iso', intake='us_short', ins='us', cover='dmy'),
        name=dict(lab='last_comma_first', dc='first_mi_last', rad='first_last', ins='last_first_title', cover='first_last'),
        ids=dict(lab='CL{n8}', mrn_lab='PT{n7}', mrn_hosp='SA{n8}', rad='IMG{n7}', member='GMH-{n6}-{h4}', group='GR{n6}', auth='{n10}', reg='NP-{n6}', cover='FX{n7}'),
        orgs=dict(hospital="St. Anne's Regional Medical Center", hosp_addr="1 Providence Way, Worcester, MA 01608  -  (508) 555-0301", hosp_short="St. Anne's Medical Center",
                  lab="St. Anne's Clinical Laboratory", lab_addr='1 Providence Way, Lower Level, Worcester, MA 01608  -  (508) 555-0377', lab_fax='(508) 555-0378', lab_dept='Laboratory Client Relations',
                  rad="St. Anne's Regional Medical Center", rad_dept='Division of Diagnostic Imaging', rad_addr='1 Providence Way, Worcester, MA 01608  -  (508) 555-0344', rad_fax='(508) 555-0345',
                  reg_dept='Patient Access', reg_fax='(508) 555-0312', him_fax='(508) 555-0399',
                  payer='Granite Mutual Health', payer_short='GMH', plan='Granite Mutual Health Choice (HMO)', payer_addr='200 Granite Street, Manchester, NH 03101', payer_phone='1-888-555-0166', payer_fax='(603) 555-0170'),
        words=dict(lab_title='Clinical Laboratory Results', lab_cols=('Test', 'Result', 'Unit', 'Normal Range', 'Abn'), lab_collected='Specimen Collected', lab_acc='Lab ID',
                   lab_note='Abn: H = high, L = low.', lab_specimen='Specimen type: serum / whole blood.', lab_status='Final', lab_end='-- end of results --', lab_ordering='Requesting Physician',
                   panel_names={'COMPLETE BLOOD COUNT': 'Hematology - CBC', 'CHEMISTRY PANEL': 'Chemistry', 'LIPID PANEL': 'Lipids', 'OTHER TESTS': 'Other Studies'},
                   dc_title='Hospital Discharge Summary', dc_dx='Final Diagnoses', dc_hist='Medical History', dc_proc='Procedures', dc_allergy='Allergy Status',
                   dc_course='Brief Hospital Course', dc_results='Significant Laboratory Findings', dc_meds='Medications on Discharge', dc_immun='Immunizations on File',
                   dc_followup='Follow-up Plan', dc_instr='Discharge Instructions', dc_priormeds='Home Medicines Before Admission', dc_vitals='Vital Signs on Record', dc_daily='Day-by-Day Summary', dc_sign='Discharging Physician', dc_med_cols=('Drug', 'Dose', 'Route', 'How often'),
                   mrn='Patient ID', dob='DOB', sex='Gender', patient='Patient', admit='Admitted', discharge='Discharged', los='Days in Hospital', attending='Attending',
                   disposition='Discharged to', facility='Hospital', age='Age',
                   rad_title='Diagnostic Imaging Report', rad_indication='Reason for Exam', rad_technique='Procedure', rad_comparison='Prior Studies', rad_findings='Results',
                   rad_impression='Conclusion', rad_measure='Measurements', rad_recs='Suggestions', rad_exam='Study', rad_exam_date='Study Date', rad_signed='Interpreted by',
                   intake_title='New Patient Registration', intake_sub='Emergency Services', intake_sec1='A. About the Patient', intake_sec2='B. Health Plan', intake_sec3='C. Why are you here today?',
                   intake_sec4='D. Allergies', intake_sec5='E. Past Health Problems', intake_sec6='F. Medicines You Take',
                   ins_title='Benefits Verification', ins_card='Health Plan Card', ins_elig='Coverage Details', ins_auth='Hospital Admission Approval Letter',
                   ins_cov='Services Requiring Pre-Approval', cover_title='FACSIMILE TRANSMITTAL')),
    'L3': dict(
        key='L3', fonts=dict(body='Verdana', head='Verdana', mono='Consolas', hand='Hand3'), size=9, lead=12.8, ml=46, mr=46,
        colors=dict(primary='#222222', accent='#c2571a', band_text='#ffffff', rule='#444444', zebra='#f3f3f3'),
        header='plain', cont='full', repeat_header=True, table_rules='none', marker='Pg {x}',
        date=dict(lab='dmy', dc='iso', rad='us', intake='us', ins='dmy', cover='us'),
        name=dict(lab='first_last', dc='last_comma_first', rad='last_comma_first', ins='first_last', cover='last_comma_first'),
        ids=dict(lab='VD-{n7}', mrn_lab='ID {n9}', mrn_hosp='{n8}', rad='PIA/{n6}', member='ACA {n8}', group='{n6}', auth='A{n9}', reg='ED{n7}', cover='T{n8}'),
        orgs=dict(hospital='Pioneer Valley Health System', hosp_addr='88 Riverside Drive, Springfield, MA 01103 | 413-555-0420', hosp_short='Pioneer Valley Health',
                  lab='Valley Diagnostics, Inc.', lab_addr='15 Commerce Park, Chicopee, MA 01020 | 413-555-0466', lab_fax='413-555-0467', lab_dept='Customer Service',
                  rad='Pioneer Imaging Associates', rad_dept='Radiology Services', rad_addr='88 Riverside Drive, Springfield, MA 01103 | 413-555-0431', rad_fax='413-555-0432',
                  reg_dept='Emergency Registration', reg_fax='413-555-0425', him_fax='413-555-0428',
                  payer='Atlantic Care Alliance', payer_short='ACA', plan='Atlantic Care Alliance Select (EPO)', payer_addr='1 Harbor Plaza, Providence, RI 02903', payer_phone='1-855-555-0188', payer_fax='401-555-0190'),
        words=dict(lab_title='LAB RESULTS', lab_cols=('Test Name', 'Value', 'Units', 'Ref. Interval', 'Flag'), lab_collected='Draw Date', lab_acc='Order #',
                   lab_note='Flags: H high / L low.', lab_specimen='', lab_status='COMPLETE', lab_end='[end of report]', lab_ordering='Ordered By',
                   panel_names={'COMPLETE BLOOD COUNT': 'CBC', 'CHEMISTRY PANEL': 'CHEM', 'LIPID PANEL': 'LIPIDS', 'OTHER TESTS': 'MISC'},
                   dc_title='DISCHARGE SUMMARY - INPATIENT', dc_dx='Diagnosis', dc_hist='PMH', dc_proc='Procedures Done', dc_allergy='Allergies / Reactions',
                   dc_course='Clinical Summary', dc_results='Key Results', dc_meds='Home Medication List', dc_immun='Vaccines', dc_followup='Disposition and Follow-up',
                   dc_instr='Instructions to Patient', dc_priormeds='Meds on Admission', dc_vitals='Vitals (last on file)', dc_daily='Daily Notes', dc_sign='Signed', dc_med_cols=('Med', 'Strength', 'Route', 'Schedule'),
                   mrn='Chart #', dob='D.O.B.', sex='Sex', patient='Name', admit='Date In', discharge='Date Out', los='LOS', attending='MD', disposition='Dispo', facility='Site', age='Age',
                   rad_title='IMAGING REPORT', rad_indication='History', rad_technique='Exam Details', rad_comparison='Priors', rad_findings='Report', rad_impression='Summary',
                   rad_measure='Data', rad_recs='Next Steps', rad_exam='Exam', rad_exam_date='Exam Date', rad_signed='Read by',
                   intake_title='ED FACE SHEET', intake_sub='Emergency Registration', intake_sec1='PATIENT', intake_sec2='INSURANCE CARRIER', intake_sec3='CHIEF COMPLAINT',
                   intake_sec4='DRUG / FOOD ALLERGIES', intake_sec5='PAST MEDICAL HISTORY', intake_sec6='HOME MEDICATIONS',
                   ins_title='Insurance Authorization', ins_card='Insurance Card', ins_elig='Plan Details', ins_auth='Inpatient Stay Pre-Certification Notice',
                   ins_cov='Pre-Certification Requirements', cover_title='TELEFAX')),
}


def style(key):
    s = dict(STYLES[key]); s['words'] = {**DEFAULT_WORDS, **s['words']}
    return s


def D(st, doc, iso): return fmt_date(iso, st['date'][doc])
