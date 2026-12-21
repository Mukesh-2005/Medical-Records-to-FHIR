import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'diagrams')
C = {'cond': '#e76f51', 'lab': '#2a9d8f', 'med': '#457b9d', 'proc': '#8e6bbf',
     'none': '#8d99ae', 'imm': '#c9971c', 'bad': '#c1121f', 'ink': '#1d2d44', 'bg': '#fbfaf7'}


def box(ax, x, y, w, h, text, fc, fs=10, tc='white', bold=False, ec=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.0,rounding_size=0.012',
                                fc=fc, ec=ec or fc, lw=1.2))
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs, color=tc,
            fontweight='bold' if bold else 'normal', linespacing=1.35)


def arrow(ax, x1, y1, x2, y2, color):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle='-|>', mutation_scale=14,
                                 color=color, lw=1.6))


# ---------- Diagram 1: field -> raw value -> canonical value ----------
fig, ax = plt.subplots(figsize=(15, 9.6))
fig.patch.set_facecolor(C['bg'])
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)
ax.axis('off')
ax.text(0.5, 0.975, 'How one fact travels: field  \u2192  raw text  \u2192  canonical code', ha='center',
        fontsize=19, fontweight='bold', color=C['ink'])
ax.text(0.5, 0.94, 'Same idea as ML: a field is the variable, what the PDF says is the raw value, '
        'and the canonical code is the cleaned, standard value', ha='center', fontsize=10.5, color='#555')

for x, t in [(0.015, '1. FIELD (the variable)\nwhat kind of fact is it?'),
             (0.285, '2. RAW VALUE (what the PDF says)\nmessy, different in every document'),
             (0.665, '3. CANONICAL VALUE (standard code)\nthe ONE official form')]:
    ax.text(x, 0.895, t, fontsize=11, fontweight='bold', color=C['ink'], va='center')

rows = [
    ('cond', 'Condition', 'diagnosis', ['"high triglycerides"', '"HTG"', '"hypertriglyceridemia"'],
     'SNOMED CT  302870006', 'Hypertriglyceridemia (disorder)', '0.96', 0.72),
    ('lab', 'Lab result', 'name + value + unit', ['"Total chol  105 mg/dl"', '"Cholesterol, serum: 105"', '"CHOL 2.72 mmol/L"'],
     'LOINC  2093-3    unit: UCUM mg/dL', 'Cholesterol [Mass/volume] in Serum or Plasma', '0.93', 0.50),
    ('med', 'Medication', 'drug + dose', ['"Toprol XL 100 mg"', '"metoprolol ER 100mg"', '"metoprolol succ. 100 MG tab"'],
     'RxNorm  866412', 'metoprolol succinate 100 MG ER Oral Tablet', '0.90', 0.28),
]
for key, f1, f2, raws, code, disp, conf, y in rows:
    col = C[key]
    box(ax, 0.015, y, 0.20, 0.13, f'{f1}\n({f2})', col, fs=11.5, bold=True)
    arrow(ax, 0.215, y + 0.065, 0.28, y + 0.065, col)
    for i, r in enumerate(raws):
        by = y + 0.088 - i * 0.046
        box(ax, 0.285, by, 0.215, 0.032, r, 'white', fs=10, tc=C['ink'], ec=col)
        arrow(ax, 0.50, by + 0.016, 0.655, y + 0.065, col)
    ax.text(0.578, y + 0.14, f'confidence {conf}', fontsize=9, color=col, fontweight='bold', ha='center')
    box(ax, 0.665, y, 0.32, 0.13, f'{code}\n{disp}', col, fs=10.5)

# danger row
y = 0.075
box(ax, 0.015, y, 0.20, 0.13, 'Condition\n(ambiguous!)', C['bad'], fs=11.5, bold=True)
arrow(ax, 0.215, y + 0.065, 0.28, y + 0.065, C['bad'])
box(ax, 0.285, y + 0.047, 0.215, 0.036, '"MI"', 'white', fs=10, tc=C['ink'], ec=C['bad'])
arrow(ax, 0.50, y + 0.065, 0.655, y + 0.10, C['bad'])
arrow(ax, 0.50, y + 0.065, 0.655, y + 0.035, C['bad'])
box(ax, 0.665, y + 0.075, 0.32, 0.055, 'myocardial infarction (heart attack)?   0.55', 'white', fs=9.5, tc=C['bad'], ec=C['bad'])
box(ax, 0.665, y, 0.32, 0.055, 'mitral insufficiency (valve problem)?   0.40', 'white', fs=9.5, tc=C['bad'], ec=C['bad'])
ax.text(0.5, 0.025, 'Low confidence  \u2192  do NOT write a code silently. Send it to the REVIEW QUEUE (or leave it unmapped).   '
        '"Unmapped is acceptable. Silently wrong is not."', ha='center', fontsize=10.5, color=C['bad'], fontweight='bold')
fig.savefig(f'{OUT}/1_field_raw_canonical.png', dpi=130, bbox_inches='tight', facecolor=C['bg'])
plt.close(fig)

# ---------- Diagram 2: map of Stage 3 fields -> which dictionary ----------
fig, ax = plt.subplots(figsize=(15, 9.6))
fig.patch.set_facecolor(C['bg'])
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)
ax.axis('off')
ax.text(0.5, 0.975, 'Map: every Stage 3 field and the dictionary that makes it canonical', ha='center',
        fontsize=19, fontweight='bold', color=C['ink'])
ax.text(0.5, 0.94, 'Left = the fields we extract (variables).  Right = the standard dictionary used to normalise them.',
        ha='center', fontsize=10.5, color='#555')
ax.text(0.02, 0.895, 'STAGE 3 FIELD', fontsize=11, fontweight='bold', color=C['ink'])
ax.text(0.40, 0.895, 'WHAT IT HOLDS', fontsize=11, fontweight='bold', color=C['ink'])
ax.text(0.72, 0.895, 'CANONICAL DICTIONARY (Stage 4)', fontsize=11, fontweight='bold', color=C['ink'])

M = [
    ('cond', 'Condition / diagnosis', 'diabetes, hypertension', 'SNOMED CT  and/or  ICD-10-CM'),
    ('lab', 'Lab result', 'test + value + unit + range + flag', 'LOINC (test)   +   UCUM (unit)'),
    ('lab', 'Vitals', 'blood pressure, heart rate, temp', 'LOINC (measure)   +   UCUM (unit)'),
    ('med', 'Medication', 'drug, dose, route, frequency', 'RxNorm (drug)   +   UCUM (dose unit)'),
    ('cond', 'Allergy', 'penicillin, peanuts', 'SNOMED CT / RxNorm (substance)'),
    ('proc', 'Procedure', 'colonoscopy, surgery', 'CPT  and/or  SNOMED CT'),
    ('imm', 'Immunisation', 'flu vaccine', 'CVX vaccine codes (not named in the brief)'),
    ('none', 'Demographics', 'name, DOB, gender, address', 'no big dictionary: clean + standard format'),
    ('none', 'Encounter', 'a visit or hospital stay', 'no big dictionary: type + dates'),
    ('none', 'Providers', 'doctors, nurses', 'no big dictionary: names + provider IDs'),
]
y0, h, gap = 0.80, 0.063, 0.015
for i, (k, f, what, dic) in enumerate(M):
    y = y0 - i * (h + gap)
    col = C[k]
    box(ax, 0.02, y, 0.33, h, f, col, fs=12, bold=True)
    ax.text(0.40, y + h / 2, what, fontsize=10.5, va='center', color=C['ink'])
    arrow(ax, 0.64, y + h / 2, 0.70, y + h / 2, col)
    box(ax, 0.705, y, 0.285, h, dic, 'white', fs=9.3, tc=C['ink'], ec=col)
ax.text(0.02, 0.01, 'Orange = diagnoses   Teal = measurements   Blue = drugs   Purple = procedures   Gold = vaccines   '
        'Grey = no big code dictionary (standardise the format only)', fontsize=9.5, color='#444')
fig.savefig(f'{OUT}/2_field_to_dictionary_map.png', dpi=130, bbox_inches='tight', facecolor=C['bg'])
plt.close(fig)
print('ok')
