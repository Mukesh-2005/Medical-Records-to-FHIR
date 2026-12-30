"""Phase 3 item 2, session A, mark S6: invented condition-status cases, written and committed BEFORE any reader code (made-up conditions only, CLAUDE.md rule 1).

Each case: dict(id, lines, at, mention, context, expect, kind, why)
  lines    the printed lines around the mention (a page excerpt); at = index of the line the mention is on; mention = the condition as printed on that line
  context  the ConText mark the mention already has: affirmed | negated | family | historical | uncertain (the status reader never changes it)
  expect   the FHIR Condition.clinicalStatus code the reader must write: active | inactive | resolved | remission | recurrence | relapse, or None (nothing is written)
  kind     word (a status word in a column on the mention's line) | label ("Status: ..." on the line) | caption (a caption row above, the values below)
           | end_phrase ("X, resolved in 2015") | trap (a wording that is not a status) | other_row (a status that belongs to another row) | noise (fax-style slips)
Decisions made while writing (the owner may change them before the reader is built):
  - a word that is not on the closed list is no status, whatever it looks like ("Resolvecl", "Res0lved", "Controlled", "Stable"): a wrong status costs more than a missing one;
  - an adjective in front of the name ("Active peptic ulcer disease") is not a column or a label: no status;
  - a "Status:" label on the NEXT line is not on the mention's line or row: no status (the S3 tie rate reports how often this loses a real one);
  - a status word on the same line belongs to the NEAREST mention before it: in "Asthma  Active  Pneumonia  Resolved" each word belongs to the name just before it;
  - "Chronic" is a kind, not a status; "since <year>" is an onset; a history heading is not a status; a history-of mention gets a status only if one is printed.
The words: Active, Current, Ongoing -> active; Inactive -> inactive; Resolved, Cured, Healed -> resolved; Remission, In remission -> remission; Recurrence, Recurrent -> recurrence;
Relapse -> relapse. Matching is not case-sensitive."""


def case(id, lines, at, mention, expect, kind, why='', context='affirmed'):
    return dict(id=id, lines=lines, at=at, mention=mention, context=context, expect=expect, kind=kind, why=why)


CASES = [
    # --- a status word in a column on the mention's own line
    case('w01', ['Essential hypertension  Active  2001-03-02'], 0, 'Essential hypertension', 'active', 'word'),
    case('w02', ['Asthma | Current | since 2010'], 0, 'Asthma', 'active', 'word', '"since 2010" is an onset, not a status'),
    case('w03', ['Atrial fibrillation  Ongoing'], 0, 'Atrial fibrillation', 'active', 'word'),
    case('w04', ['Migraine - Inactive'], 0, 'Migraine', 'inactive', 'word'),
    case('w05', ['Pneumonia  Resolved  2015-06-01'], 0, 'Pneumonia', 'resolved', 'word'),
    case('w06', ['Sinusitis  Cured'], 0, 'Sinusitis', 'resolved', 'word'),
    case('w07', ['Urinary tract infection  Healed'], 0, 'Urinary tract infection', 'resolved', 'word'),
    case('w08', ['Breast cancer  In remission'], 0, 'Breast cancer', 'remission', 'word'),
    case('w09', ['Colon cancer  Remission'], 0, 'Colon cancer', 'remission', 'word'),
    case('w10', ['Major depressive disorder  Recurrence'], 0, 'Major depressive disorder', 'recurrence', 'word'),
    case('w11', ['Major depressive disorder  Recurrent'], 0, 'Major depressive disorder', 'recurrence', 'word'),
    case('w12', ['Anemia  Relapse'], 0, 'Anemia', 'relapse', 'word'),
    case('w13', ['PNEUMONIA  RESOLVED'], 0, 'PNEUMONIA', 'resolved', 'word', 'capitals'),
    case('w14', ['pneumonia  resolved'], 0, 'pneumonia', 'resolved', 'word', 'lower case'),
    case('w15', ['2015-06-01 Pneumonia (disorder) Resolved'], 0, 'Pneumonia', 'resolved', 'word', 'the shape of the benchmark pages: date, name, kind, status'),
    case('w16', ['2010-02-03 Asthma (disorder) Active'], 0, 'Asthma', 'active', 'word'),
    case('w17', ['Hypothyroidism    Active'], 0, 'Hypothyroidism', 'active', 'word', 'wide spacing'),
    case('w18', ['Osteoarthritis of knee | Resolved'], 0, 'Osteoarthritis of knee', 'resolved', 'word', 'a bar between the columns'),
    case('w19', ['Asthma  Active  Pneumonia  Resolved'], 0, 'Asthma', 'active', 'word', 'two mentions on one line: each word belongs to the name just before it'),
    case('w20', ['Asthma  Active  Pneumonia  Resolved'], 0, 'Pneumonia', 'resolved', 'word', 'the same line, the second mention'),
    case('w21', ['Gastroesophageal reflux disease  Resolved.'], 0, 'Gastroesophageal reflux disease', 'resolved', 'word', 'a full stop after the word'),
    # --- a "Status:" label on the same line
    case('l01', ['Asthma    Status: Active'], 0, 'Asthma', 'active', 'label'),
    case('l02', ['Condition: Pneumonia   Status: Resolved'], 0, 'Pneumonia', 'resolved', 'label'),
    case('l03', ['Pneumonia (Status: Resolved)'], 0, 'Pneumonia', 'resolved', 'label'),
    case('l04', ['Breast cancer  Status: In remission'], 0, 'Breast cancer', 'remission', 'label'),
    case('l05', ['Major depressive disorder  Status - Recurrent'], 0, 'Major depressive disorder', 'recurrence', 'label'),
    case('l06', ['Migraine  clinical status: inactive'], 0, 'Migraine', 'inactive', 'label'),
    # --- a caption row above, the values in the row below
    case('c01', ['Condition  Status  Onset', 'Pneumonia  Resolved  2015-06-01'], 1, 'Pneumonia', 'resolved', 'caption'),
    case('c02', ['Problem   Onset   Status', 'Pneumonia   2015-06-01   Resolved'], 1, 'Pneumonia', 'resolved', 'caption', 'the status is the third column'),
    case('c03', ['Condition | Status', 'Asthma | Active'], 1, 'Asthma', 'active', 'caption'),
    case('c04', ['Condition  Onset  Status', 'Asthma  2010-02-03  Active', 'Pneumonia  2015-06-01  Resolved'], 2, 'Pneumonia', 'resolved', 'caption', 'the second row of a table'),
    case('c05', ['Condition  Onset  Status', 'Asthma  2010-02-03  Active', 'Pneumonia  2015-06-01  Resolved'], 1, 'Asthma', 'active', 'caption'),
    case('c06', ['Condition  Onset', 'Asthma  2010-02-03'], 1, 'Asthma', None, 'caption', 'the table has no status column'),
    # --- an end phrase tied to the mention
    case('e01', ['Pneumonia, resolved in 2015'], 0, 'Pneumonia', 'resolved', 'end_phrase'),
    case('e02', ['Resolved pneumonia (2015)'], 0, 'pneumonia', 'resolved', 'end_phrase'),
    case('e03', ['Pneumonia (resolved)'], 0, 'Pneumonia', 'resolved', 'end_phrase'),
    case('e04', ['Sinusitis - resolved'], 0, 'Sinusitis', 'resolved', 'end_phrase'),
    case('e05', ['Pneumonia resolved 2015-06-01'], 0, 'Pneumonia', 'resolved', 'end_phrase'),
    case('e06', ['Breast cancer in remission since 2019'], 0, 'Breast cancer', 'remission', 'end_phrase'),
    case('e07', ['History of pneumonia, resolved in 2015'], 0, 'pneumonia', 'resolved', 'end_phrase', 'a history-of mention with a printed status gets it; the context mark stays', context='historical'),
    # --- wordings that are NOT a status
    case('t01', ['MEDICAL HISTORY', 'Essential hypertension (since 2001)'], 1, 'Essential hypertension', None, 'trap', 'a history heading and "since" give no status (the 45 own history conditions are ACTIVE)', context='historical'),
    case('t02', ['PAST MEDICAL HISTORY: Asthma since 2010'], 0, 'Asthma', None, 'trap', context='historical'),
    case('t03', ['Essential hypertension (since 2001)'], 0, 'Essential hypertension', None, 'trap'),
    case('t04', ['Chronic kidney disease  Chronic'], 0, 'Chronic kidney disease', None, 'trap', '"Chronic" is a kind, not a status'),
    case('t05', ['Chronic obstructive pulmonary disease'], 0, 'Chronic obstructive pulmonary disease', None, 'trap'),
    case('t06', ['Asthma, not resolved'], 0, 'Asthma', None, 'trap'),
    case('t07', ['Pneumonia partially resolved'], 0, 'Pneumonia', None, 'trap'),
    case('t08', ['Unresolved pneumonia'], 0, 'pneumonia', None, 'trap'),
    case('t09', ['Pneumonia resolved?'], 0, 'Pneumonia', None, 'trap'),
    case('t10', ['No resolution of anemia'], 0, 'anemia', None, 'trap'),
    case('t11', ['Anemia to be resolved'], 0, 'Anemia', None, 'trap'),
    case('t12', ['Sinusitis, resolving'], 0, 'Sinusitis', None, 'trap'),
    case('t13', ['History of asthma'], 0, 'asthma', None, 'trap', 'a past-mention cue gives no status (a history of hypertension is often still hypertension)', context='historical'),
    case('t14', ['No history of asthma'], 0, 'asthma', None, 'trap', 'negated', context='negated'),
    case('t15', ['Denies pneumonia  Resolved'], 0, 'pneumonia', None, 'trap', 'a negated mention takes no status', context='negated'),
    case('t16', ['Family history: mother with breast cancer, in remission'], 0, 'breast cancer', None, 'trap', 'the status is the relative\'s', context='family'),
    case('t17', ['Type 2 diabetes mellitus  Current medication: metformin'], 0, 'Type 2 diabetes mellitus', None, 'trap', '"Current" followed by "medication" is not a status'),
    case('t18', ['Active peptic ulcer disease'], 0, 'peptic ulcer disease', None, 'trap', 'an adjective in front of the name is not a column or a label'),
    case('t19', ['Asthma  Controlled'], 0, 'Asthma', None, 'trap', 'not on the closed list'),
    case('t20', ['Asthma  Stable'], 0, 'Asthma', None, 'trap'),
    case('t21', ['Migraine  Improved'], 0, 'Migraine', None, 'trap'),
    case('t22', ['Pneumonia', 'Status: Resolved'], 0, 'Pneumonia', None, 'trap', 'a label on the NEXT line is not on the mention\'s line or row'),
    case('t23', ['Asthma  Plan: continue the inhaler until symptoms resolved'], 0, 'Asthma', None, 'trap', 'a word of the plan, not a status column'),
    case('t24', ['Pneumonia  Last visit: cough resolved'], 0, 'Pneumonia', None, 'trap', 'a symptom resolved, not the condition'),
    case('t25', ['Inactive ingredient: lactose'], 0, 'lactose', None, 'trap', 'not a condition'),
    case('t26', ['Currently under review: Asthma'], 0, 'Asthma', None, 'trap', '"Currently" is not "Current" as a column'),
    # --- a status that belongs to another row
    case('o01', ['Pneumonia', 'Asthma  Resolved'], 0, 'Pneumonia', None, 'other_row', 'the word is on the next row'),
    case('o02', ['Pneumonia', 'Asthma  Resolved'], 1, 'Asthma', 'resolved', 'other_row'),
    case('o03', ['Condition  Status', 'Asthma', 'Pneumonia  Resolved'], 1, 'Asthma', None, 'other_row', 'a wrapped row: Asthma has no status of its own'),
    case('o04', ['Condition  Status', 'Asthma  Active', 'Pneumonia'], 2, 'Pneumonia', None, 'other_row', 'the row above does not lend its status'),
    # --- fax-style noise
    case('n01', ['Pneumonia  Resolvecl'], 0, 'Pneumonia', None, 'noise', 'an OCR slip is not on the list'),
    case('n02', ['Asthma  Actlve'], 0, 'Asthma', None, 'noise'),
    case('n03', ['Pneumonia | Res0lved'], 0, 'Pneumonia', None, 'noise'),
    case('n04', ['Pneumonia   RESOLVED   2015'], 0, 'Pneumonia', 'resolved', 'noise', 'wide spacing and capitals are still the word'),
    case('n05', ['Asthma  .  Active'], 0, 'Asthma', 'active', 'noise', 'a stray mark between the columns'),
    case('n06', ['Pneumonia Resolved', 'Resolved'], 0, 'Pneumonia', 'resolved', 'noise', 'a second "Resolved" on the next line changes nothing'),
]

STATUSES = {'active', 'inactive', 'resolved', 'remission', 'recurrence', 'relapse'}
KINDS = {'word', 'label', 'caption', 'end_phrase', 'trap', 'other_row', 'noise'}
CONTEXTS = {'affirmed', 'negated', 'family', 'historical', 'uncertain'}
