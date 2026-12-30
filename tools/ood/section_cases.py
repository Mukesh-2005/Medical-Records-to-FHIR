"""I139 (after blind set 4): invented pages for the rule "a history section ends at a standard clinical heading, also when the heading is printed without a colon".
Made-up pages only (CLAUDE.md rule 1), written BEFORE the worker change. Each case: (id, page text, the printed word that is the target, expected context, kind).
kind: 'ends' (a heading stands between the history heading and the target: the target is NOT inside the history section), 'stays' (no heading in between, or the heading word is
inside a sentence or only part of a line: the history mark must stay), 'family' (the same for a family-history section), 'keeps' (marks that come from cues, not from a section).
The heading words are those of medspaCy's own default section list (read from the library at run time) and HL7 C-CDA section titles; none was taken from a test page.
The worker puts the page through medspaCy's sectionizer and ConText exactly as the pipeline does (extractor/context.py)."""

HIST = 'History: history of gout, treated in 2010.\n'
FAM = 'Family History:\nMother had gout.\n'
CASES = [
    ('h01 caps, no colon', HIST + 'MEDICATIONS\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h02 two words, caps', HIST + 'DISCHARGE MEDICATIONS\nMetoprolol 50 mg oral tablet, daily\n', 'Metoprolol', 'affirmed', 'ends'),
    ('h03 mixed case', HIST + 'Discharge Medications\nMetoprolol 50 mg oral tablet, daily\n', 'Metoprolol', 'affirmed', 'ends'),
    ('h04 lower case', HIST + 'discharge medications\nMetoprolol 50 mg oral tablet, daily\n', 'Metoprolol', 'affirmed', 'ends'),
    ('h05 allergies', HIST + 'ALLERGIES\nPenicillin (rash)\n', 'Penicillin', 'affirmed', 'ends'),
    ('h06 assessment', HIST + 'Assessment\nHypertension, stable.\n', 'Hypertension', 'affirmed', 'ends'),
    ('h07 C-CDA plan of treatment', HIST + 'Plan of Treatment\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h08 C-CDA assessment and plan', HIST + 'Assessment and Plan\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h09 heading with a colon (worked before)', HIST + 'MEDICATIONS:\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h10 heading a few lines below', HIST + 'No other history.\nMEDICATIONS\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h11 trailing spaces', HIST + 'MEDICATIONS   \nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'ends'),
    ('h12 problem list heading', HIST + 'PROBLEM LIST\nHypertension, stable.\n', 'Hypertension', 'affirmed', 'ends'),
    ('s01 no heading in between', HIST + 'Warfarin 5 mg oral tablet, daily\n', 'Warfarin', 'historical', 'stays'),
    ('s02 heading words inside a sentence', HIST + 'Medications were reviewed with the patient.\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'historical', 'stays'),
    ('s03 heading words as part of a longer line', HIST + 'MEDICATIONS REVIEWED BY NURSE\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'historical', 'stays'),
    ('s04 a name that is not a heading', HIST + 'Acute Care Unit\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'historical', 'stays'),
    ('s05 heading BEFORE the history heading changes nothing', 'MEDICATIONS\nWarfarin 5 mg oral tablet, daily\n' + HIST, 'Warfarin', 'affirmed', 'keeps'),
    ('s06 a cue still marks inside a section-free line', 'MEDICATIONS\nHistory of warfarin use, stopped.\n', 'warfarin', 'historical', 'keeps'),
    ('s07 a history heading itself does not end the history section', HIST + 'PAST MEDICAL HISTORY\nColchicine 0.5 mg oral tablet, daily\n', 'Colchicine', 'historical', 'stays'),
    ('f01 family section ends at a heading', FAM + 'MEDICATIONS\nWarfarin 5 mg oral tablet, daily\n', 'Warfarin', 'affirmed', 'family'),
    ('f02 family section still marks its own lines', FAM + 'Father had hypertension.\n', 'hypertension', 'family', 'family'),
    ('f03 family section without a heading in between', FAM + 'Warfarin 5 mg oral tablet, daily\n', 'Warfarin', 'family', 'family'),
]
