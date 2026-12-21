# Coverage contract: what the dataset must contain before we trust any result

Project 3 (canonical medical record structuring pipeline). Written 2026-11-24. Status: **PROPOSED, needs approval**.
Numbers marked *(measured)* come from our own files; *(estimate)* are extrapolations from the 15 patients already rendered.
Source of requirements: the assessment brief (sections P3.1-P3.8). Machine-readable copy: `tools/coverage_contract.json`.

**Rule of the contract:** if a gate in section 7 fails, we stop and report it. We do not lower the bar silently.

---

## 1. Corrections to the pasted reference table (checked against our data)

| Claim in the pasted table | What we measured | Consequence |
|---|---|---|
| Synthea gives ~150-200 **ICD-10-CM** codes | Synthea writes **no ICD-10 at all** (0 codes in 498 patients) | The brief says "ICD-10-CM **and/or** SNOMED CT": SNOMED CT alone satisfies it. ICD-10 is an optional, derived crosswalk. |
| Synthea gives ~250-320 **CPT** codes | **0 CPT codes**; procedures are SNOMED | Same: "CPT **and/or** SNOMED CT". SNOMED alone is enough. |
| SNOMED ~250-400 concepts | **893** distinct SNOMED codes in all uses (157 disease diagnoses, 302 procedures) | Use 157 / 302 as the realistic ceilings for diagnoses / procedures. |
| LOINC ~100-120 | **329** distinct (about 110 are lab tests, rest vitals / panels / surveys) | Matches for labs. |
| RxNorm ~200-250 | **226** | Matches. |
| UCUM ~40-60 units | **45** | Matches. |
| Use `-m stroke`, `-m sepsis` to target diseases | This Synthea build's help lists **no `-m` option** (only `-k` keep-matching-patients) | Targeting = generate-and-filter, or `-k` (untested). |
| "Manually inject 20-30 abnormal lab LOINC codes" | Would make the PDF disagree with the Synthea record | Vary *values and units*, not codes; anything injected is labelled `renderer_generated` and added to the truth file. |

## 2. Brief to data: what each requirement forces us to have

| Brief requirement (section) | What the data must contain | Status now |
|---|---|---|
| Input: multi-document PDF, **>= 30 pages, >= 4 distinct types** (P3.4) | Every evaluation bundle >= 30 pages and >= 4 types (target 7) | **OPEN**: one patient in one layout is only 14-30 pages (avg 21.8). Fix: mixed-source bundles (section 5). |
| The scenario names: discharge summary, **four lab reports**, **two radiology reports**, intake form, insurance paperwork, **handwritten nursing notes**, fax covers, **six source systems** (P3.1) | Bundles with 3-4 lab reports, 2+ radiology, 1 nursing-note type, 4-6 style families | **GAPS**: avg 1.7 lab reports (target 3-4); **no nursing-note document type yet**; **3 style families, brief says 6**. |
| Stage 3 entities: demographics, encounters, conditions, medications (dose / route / frequency), allergies, procedures, labs (value, unit, range, flag), vitals, immunisations, providers, dates (P3.3) | At least 100 instances of each entity type in the test set (section 6) | Mostly present; see section 6. |
| Stage 4: map to ICD-10 and/or SNOMED, LOINC, RxNorm, CPT and/or SNOMED, UCUM; handle abbreviations, brand vs generic, **unit conversion (mg/dL <-> mmol/L)**, misspellings, unmappable terms (P3.3) | Surface-form variants and unit-conversion cases planted in the documents | **GAP**: Synthea gives one unit per test; conversions and variants must be planted (section 4). |
| Stage 5: validated FHIR R4 bundle; minimum resource set (P3.3) | Truth for Patient, Encounter, Condition, Observation, MedicationStatement (or MedicationRequest), AllergyIntolerance, Procedure, DiagnosticReport, DocumentReference | Present in Synthea records (which hold MedicationRequest). |
| Dedup across sources; **documented conflict policy**; provenance for every field; **synthetic data only** (P3.4) | >= 1 planted conflict and >= 1 name-spelling variant per bundle; every fact has a source page; no real patient data | Duplicates present; **conflicts and name variants not planted yet**. |
| Evaluation: per-class page accuracy + confusion matrix, boundary P/R, entity F1 per type, **>= 100 hand-verified terminology mappings**, FHIR validation rate, dedup P/R, end-to-end recovery (P3.6) | Enough test instances per class / type (section 6) | See sections 4 and 6. |
| Acceptance test on a hidden, unseen multi-document PDF (P3.8) | Robust to bigger, messier input than our own | Add stress bundles of 100-200 pages (section 5). |

## 3. Patient cohort: families, patients, rounds

A "family" is a group of related diagnoses. Each family needs at least 6 patients so that every test round sees it at least twice (rule: patients per round = quota / 3).
*In hand* = already rendered (15 patients). *Pool* = in the 498 generated patients, not yet rendered *(measured)*.

| Tier | Family | Quota | In hand | Pool available | Still to find | Per round (3 rounds) | Source |
|---|---|---|---|---|---|---|---|
| 1 | Heart attack (MI / NSTEMI / STEMI) | 12 | 8 | 39 | 4 | 4 / 4 / 4 | select from pool |
| 1 | Heart failure | 8 | 0 | 22 | 8 | 3 / 3 / 2 | select from pool |
| 1 | Injury (burn 4, fracture 3, neck / other 3) | 10 | 7 | 31 | 3 | 4 / 3 / 3 | select from pool |
| 1 | Colon cancer | 6 | 0 | 12 | 6 | 2 / 2 / 2 | select from pool |
| 1 | Lung cancer (max 2 stays per patient) | 6 | 0 | 9 | 6 | 2 / 2 / 2 | select from pool |
| 1 | Heart valve disease (**supporting**, below 6) | 4 | 0 | 4 | 4 | 2 / 1 / 1 | select from pool (all 4) |
| 2 | Appendicitis | 6 | 0 | 0 usable | 6 | 2 / 2 / 2 | **targeted generation, may fail** |
| 2 | COPD / chronic lung disease | 6 | 0 | 1 | 6 | 2 / 2 / 2 | **targeted generation, may fail** |
| 2 | Stroke / neurological | 4 | 0 | 0 | 4 | 2 / 1 / 1 | **targeted, stretch** |
| 2 | Infection (sepsis / pneumonia / UTI) | 4 | 0 | 0 | 4 | 2 / 1 / 1 | **targeted, stretch** |
| | **Tier 1 total (minimum viable)** | **46** | 15 | | 31 | | |
| | **Target total** | **70** | 15 | | 55 | about 23 per round | |

Rules: a Tier 2 family that cannot reach 4 patients is **dropped and written up in FAILURES.md**, not padded. Optional extra test: hold one whole family (e.g. lung cancer) out of training and test on it ("a disease the model never saw").
Our 15 current patients are 8 heart attack and 7 injury only; a held-out round today would contain almost no variety.

## 4. Codes: what must appear (corrected for what Synthea can emit)

| Code system | Dictionary size (approx.) | Synthea emits *(measured, 498 patients)* | Contract target | How we verify |
|---|---|---|---|---|
| **SNOMED CT** (diagnoses) | ~350,000 | 157 disease diagnoses | >= 150 distinct across >= 8 families (we have 63 in 15 patients) | count from truth files |
| **SNOMED CT** (procedures) | | 302 | >= 200 distinct | same |
| **LOINC** (labs + vitals) | ~100,000 | 329 total, ~110 lab tests | >= 100 lab tests + the 7 vital signs | same |
| **RxNorm** | ~100,000+ (all name types) | 226 | >= 150 distinct drugs | same |
| **UCUM** | ~100 common in practice | 45 | all 45 + planted format variants (`mg/dl`, `mg / dL`, `mg%`) + **>= 10 unit-conversion cases per major analyte** (glucose, cholesterol, creatinine) | planted cases in truth files |
| **CVX** (vaccines) | ~300 | 16 | all 16 | same |
| **ICD-10-CM** | ~70,000 | **0** | optional derived crosswalk, >= 50 hand-checked, flagged `derived` | UMLS / Athena lookup |
| **CPT** | ~10,000 | **0** | optional, same | |

Terminology test (brief P3.6): **>= 100 hand-verified mappings required; plan 150**, stratified 30 each: diagnoses, medications, lab tests, procedures, units + vaccines. A person must verify them; this is the real bottleneck.
Plus a **dictionary-sampled test set**: 50 codes per system written in varied phrasing (abbreviations, misspellings, brand vs generic), labelled synthetic mentions and reported separately from the patient data.
Dictionary files themselves (UMLS, RxNav, LOINC, Athena) are still to be obtained; Stage 4 cannot run without them.

## 5. Document and page budget

Measured on the 15 rendered patients (per patient, one layout): 12.1 documents, 16.8 real pages, **21.8 pages with the 5 cover sheets** (range 14-30).

| Item | Per patient-layout | At 70 patients x 3 layouts = 210 sets |
|---|---|---|
| Lab reports | 1.7 *(measured)*, **target 3-4** | 357 now; ~735 at 3.5 |
| Radiology reports | 2.5 | ~525 |
| Discharge summaries | 1 (2-3 pages) | 210 |
| Intake forms | 1 (1-2 pages) | 210 |
| Insurance packets | 1 (2-3 pages) | 210 |
| Fax cover sheets | 5 | 1,050 |
| **Nursing notes (handwritten look)** | **0: type not built yet** | target 1-2 per set: 210-420 |
| Total documents | 12.1 | ~2,550 |
| Total pages | 21.8 | ~4,600 (before blanks / duplicates) |

**Evaluation bundles (brief: >= 30 pages, >= 4 types):**
- A single patient in a single layout averages 21.8 pages, so it cannot qualify. **Bundle = one patient, documents from >= 2 source layouts** (a referring hospital plus the home hospital), with overlapping facts (dedup test) and **>= 1 planted conflict** (different DOB or dose) and **>= 1 name-spelling variant**. Expected 35-45 pages with junk.
- Content per bundle: >= 3 lab reports (target 4), >= 2 radiology, 1 discharge, 1 intake, 1 insurance, >= 1 nursing note, >= 4 cover sheets; blanks + duplicates 15-25% of pages; at least one pair of same-type documents back to back.
- **70 mixed bundles + 3 stress bundles of 100-200 pages** (heavy patients with long lab history), because the brief describes a 200-page input and the hidden acceptance PDF may be large.
- OCR workload: only test bundles, about 23 per round, ~870 pages per round, ~2,600 pages in 3 rounds at ~2.5 s/page = **about 110 minutes** *(estimate)*.

## 6. What each patient holds, and the entity counts the test needs

Average per patient, one layout *(measured, 15 patients)*, by family; the last column is the unique-fact total at 70 patients *(estimate, uses the all-patient average)*.

| Entity (brief Stage 3) | Heart attack (8) | Burn (5) | Fracture (1) | Neck (1) | All 15 | Unique facts at 70 patients |
|---|---|---|---|---|---|---|
| Lab results (value, unit, range, flag) | 196 | 102 | 124 | 70 | 152 | ~10,600 |
| Conditions | 6.2 | 2.6 | 8 | 4 | 5.0 | ~350 |
| Procedures | 6.2 | 9.8 | 11 | 7 | 7.8 | ~550 |
| Medications (dose / route / frequency) | 6.0 | 1.8 | 3 | 0 | 4.0 | ~280 |
| Vitals | 5.2 | 7.0 | 7 | 7 | 6.1 | ~430 |
| Immunisations | 8.0 | 7.8 | 8 | 8 | 7.9 | ~550 |
| Allergies | 2.2 | 4.4 | 6 | 2 | 3.2 | ~220 |
| Radiology documents | 3.0 | 1.6 | 2 | 3 | 2.5 | ~175 |
| Real pages | 20.1 | 12.8 | 15 | 12 | 16.8 | |

Sparse cases exist and are kept on purpose: 2 patients have no vitals, 1 has no discharge medications, 1 has no procedures. Cap: at most 15% of patients may be this sparse.
Minimum per entity type in the **test** set: 100 instances (so per-type F1 is not noise). Medications (~93 per round) and allergies are the borderline ones; the contract requires reporting an instance count next to every F1.

## 7. Audit gates (automatic pass / fail before any result is reported)

| # | Gate | Threshold |
|---|---|---|
| G1 | Family quotas | Each Tier 1 family >= quota; each Tier 2 family >= 4 or dropped with a written reason |
| G2 | Stay quality | Principal diagnosis is a SNOMED disorder (not situation / finding / procedure); >= 3 linked procedures + medications + labs; <= 2 stays per patient |
| G3 | Code validity | System URIs correct; LOINC format valid; the 225 known mislabelled codes (FAILURES.md A1) excluded |
| G4 | Splits | No patient appears in two rounds; layout x patient grid complete; every family in every round (quota >= 6) |
| G5 | Truth vs PDF | >= 99.9% of facts found on their recorded page; 0 page-count mismatches (`validate_sets.py`) |
| G6 | Bundle rules | >= 30 pages; >= 4 types; >= 3 lab reports; blanks + duplicates 15-25%; >= 1 headerless continuation page; >= 1 planted conflict; >= 1 name variant |
| G7 | Entity counts | >= 100 test instances per entity type, or an explicit flag |
| G8 | Terminology sample | >= 100 mappings hand-verified (plan 150) |
| G9 | Synthetic only | Every fact is from Synthea or labelled `renderer_generated`; no a public transcription-sample set text until the assessors approve |
| G10 | Human review | You review 10 one-page patient summaries and 12 sampled documents before generation |

## 8. What the final report must state (copy of the data description)

- Patients: total, per family, per round, how many came from random generation vs targeted vs dropped, and why.
- Families that could not be filled, with the reason (e.g. "stroke: 0 usable inpatient stays in 1,000 generated patients").
- Distinct codes per terminology, against the dictionary sizes, with the line **"Synthea emits no ICD-10 or CPT; SNOMED CT used for diagnoses and procedures"**.
- Documents and pages per type; share that is invented text (hospital course, findings, measurements, benefits) vs real Synthea facts.
- The three (or six) layout families, and that they are our own styles, not real hospitals.
- Every number in `FAILURES.md` sections A, H and the new data gaps below.

## 9. New gaps this contract exposes (add to FAILURES.md)

1. **No handwritten nursing-note document type** although the brief names it. To build (can use Synthea's own clinical notes as content).
2. **3 style families vs the brief's 6 source systems.**
3. **1.7 lab reports per patient vs the brief's 4.**
4. **No planted conflicts, name variants or unit-conversion cases yet.**
5. **No ICD-10 / CPT from Synthea**: derived crosswalk only, if wanted.
6. **Tier 2 families are not guaranteed to exist** in Synthea's hospital stays.
