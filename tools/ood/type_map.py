"""How each outside dataset's document categories map onto our page types. Fixed BEFORE anything is scored.

Anything that is not clearly one of our seven types is "other". A category missing from these tables stops the
script, so nothing is mapped by accident.
"""
OUR_TYPES = ('lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet', 'nursing_note')

BENCHMARK_A = {
    'diagnostic': 'lab_report',          # lab panels: names, values, units, reference ranges
    'contact_form': 'intake_form',       # form filled in by the patient: identity, address, phone
    'contact_info': 'other',             # typed administrative summary, not a form
    'survey': 'other',                   # social-needs questionnaire
    'notes': 'other',                    # procedure notes, not nursing notes
    'clinical_timeline': 'other',
    'email': 'other',                    # mail thread (its attachment pages look like labs, but the document is an email)
    'observation': 'other',              # charts of vital signs over time
    'referral': 'other',
    'report': 'other',                   # overview of the whole record
    'vaccination_history': 'other',
}

SOURCE_B = {
    'discharge_summary': 'discharge_summary',
    'pathology_report': 'lab_report',
    'imaging_report': 'radiology_report',
    'vascular_ultrasound_report': 'radiology_report',
    'admission_checklist': 'other', 'ambulance_record': 'other', 'anaesthetic_record': 'other',
    'audiology_assessment': 'other', 'consent_for_treatment': 'other', 'correct_patient_checklist': 'other',
    'ecg_12lead': 'other', 'ecg_report': 'other', 'ed_assessment': 'other', 'endoscopy_report': 'other',
    'external_correspondence': 'other', 'fluid_order': 'other', 'infusion_pump_checklist': 'other',
    'internal_correspondence': 'other', 'medical_certificate': 'other', 'medication_chart': 'other',
    'mental_health_assessment': 'other', 'ophthalmology_assessment': 'other', 'pathology_request': 'other',
    'patient_safety_checklist': 'other', 'physiotherapy_assessment': 'other', 'prescription': 'other',
    'progress_note': 'other',            # written by any clinician, so not counted as a nursing note
    'referral_letter': 'other', 'speech_pathology_assessment': 'other',
}
