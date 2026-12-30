"""One switch per rule, so each rule can be measured alone and together (Phase 4 item 1, change 2; item 2, builds 1 to 4).

    R1   CHANGE2_R1   section-heading record-state words (extractor/blocks.py, vocab/sections.json 'qualifiers_record_state')
    R2   CHANGE2_R2   one-word condition entry with a date and a status (extractor/mentions.py)
    F2   CHANGE3_F2   the section phrase "conditions" directly followed by "of" is not a heading (extractor/blocks.py)
    F1B  CHANGE3_F1B  a heading line that ends with a colon holds no mention (extractor/mentions.py)
    D1   CHANGE4_D1   a lab or vital row with no date within DATE_REACH lines takes the date that heads its block, at any distance (extractor/rows.py)
    D1F  CHANGE4_D1F  the fallback of D1: the same date, but marked date_from_heading and left in review, never used for merging (OFF; it moved accepted facts to review)
    D3   CHANGE4_D3   a condition or allergy on a line with several dates takes the date nearest before its name (extractor/mentions.py)
    M1   CHANGE5_M1   allergy mentions are one record whatever their date or page (policy.py)
    N1   CHANGE5_N1   a "no known allergies" statement against a listed allergy is a conflict (policy.py)
    T1   CHANGE6_T1   repeated header lines do not count as text on a page when it is judged blank (tools/stage1_pages.py)
    SCAN CHANGE7_SCAN  a lab read from a scanned page is never accepted (s7_review.py; Phase 4 round 7, the owner's fallback)
    J2   CHANGE7_J2    a second reading of the line of every scanned lab leaves a mark that it agreed or differed (extractor/second_reading.py)
    B    CHANGE7_B     a lab line with a number nothing accounts for goes to review (extractor/lab_checks.py)
    G    CHANGE7_G     a lab whose specific column heading is not kept goes to review (extractor/lab_checks.py)
    L    CHANGE7_L     a lab read from a sentence or a medicine line goes to review (extractor/lab_checks.py)
    ROWS CHANGE8_ROWS  lab rows are added from a second reading of a ruled scanned page with its lines erased (extractor/ruled_rows.py; OFF for good: it missed a mark)
    RAPID CHANGE9_RAPID  lab and vital rows of tables on scanned pages are added from a second OCR reader, RapidOCR (extractor/rapid_rows.py; OFF for good: it missed two marks)

The value '0' switches a rule off and '1' switches it on; anything else (a typo, an empty value) leaves the rule at its DEFAULT, so that a typo never changes a rule. A rule that missed its
marks has its name taken out of DEFAULT_ON. The variable is read at call time, so a test or a replay can change it between calls. The switches exist for measurement; a normal run leaves them alone.
"""
import os

VARS = dict(r1='CHANGE2_R1', r2='CHANGE2_R2', f2='CHANGE3_F2', f1b='CHANGE3_F1B', d1='CHANGE4_D1', d1f='CHANGE4_D1F', d3='CHANGE4_D3', m1='CHANGE5_M1', n1='CHANGE5_N1', t1='CHANGE6_T1', scan='CHANGE7_SCAN', j2='CHANGE7_J2', b='CHANGE7_B', g='CHANGE7_G', l='CHANGE7_L', rows='CHANGE8_ROWS', rapid='CHANGE9_RAPID')
DEFAULT_ON = {'r1', 'r2', 'f2', 'f1b', 'd3', 'n1', 'm1', 't1', 'scan', 'j2', 'b', 'g', 'l'}


def on(rule):
    rule = rule.lower()
    value = os.environ.get(VARS[rule])
    if value == '0':
        return False
    if value == '1':
        return True
    return rule in DEFAULT_ON
