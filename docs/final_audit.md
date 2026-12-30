# Final audit before the public release (2026-12-30, public copy)

An internal check of the project by the assistant that helped to build it, not by an outside reviewer. This copy has the same findings and counts as the private one; private folder names were taken out and the notes marked "Update" were added.

- **Update:** after this audit RapidOCR was tried as a second reader for tables. It missed two marks and is off (`docs/phase4_rapid_rows_design.md`). So B11a stays "BUILT BUT OFF", now also in `src/`.
- **Update:** the README claims listed in part C were corrected.
- Entry numbers (I46) and code marks (`2d697e2`) belong to the private history. The main lessons are in `FAILURES.md`.

Read only: no code, switch or score was changed. Checked: the code at `2d697e2` and the files of `pipeline_runs_51` (46 packets, 2,148 pages, 21,955 facts). The closed blind sets were not opened. All figures are on practice data (NOT blind) unless they say blind.

**How it was checked:** the project's own scorers were run again on run 51; bundles, databases and facts were counted by separate throw-away scripts; five reading switches (R1, R2, F2, F1B, D3) were turned off one at a time on the saved text, in memory (word positions are not saved, so this repeat gives 1,817 dev facts where run 51 has 1,811; on own clean and the chart it is equal). All 1,012 tests pass, and the frozen version is unchanged.

**What the statuses mean.** USED: on, with proof from run 51; for a measurement, done with a figure. PARTLY: works for some of it, misses its mark, or is on but changed nothing. Size is a rough guess of the work: small (hours), medium (days), large (a week or more).

## Count

| Status | Items |
|---|---|
| USED | 48 |
| PARTLY | 36 |
| NOT DONE | 26 |
| BUILT BUT OFF | 8 |
| DROPPED ON PURPOSE | 5 |
| CANNOT TELL | 4 |
| **All** | **127** |

## Forgotten: planned or asked for, with no decision to drop them

1. **Quarantined facts are not in the review queue** (planned for Phase 3). Noted as not done in I117, then never decided.
2. **Visits and doctors.** The brief and the plan list them as facts to read; no phase was ever given the work.
3. **Misspellings.** Asked by the brief; no phase, no decision with a number. Only a comment in the code.
4. **Confusion matrix on outside pages** (planned for Phase 2).
5. **Retry of the PDF text for splitting** (planned for Phase 3).
6. **All of Phase 6:** timed rehearsal, validator without internet, report and video, the document question for a reviewer. The scope freeze names only Phase 4 and Phase 5.
7. **Phase 4 items the freeze covers in general, but that are missing from the "Next steps" list:** RapidOCR, "other" page type, retraining and boundary rules, the I42 rules, the 3 own rounds, the copy flag, handwritten pages, British spelling, long labels.
8. **Gates G4 and G10:** open questions since 2026-12-08.

## A. The brief

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| A1a | Page type, per class | **PARTLY** | Tesseract text + trained model, 7 types. Dev: 33 of 217 pages right (15.2%). There is no "other" answer, so all 186 "other" pages are wrong (147 are called discharge summary). Pages of our own types: 23 of 25 right. Own clean: 628 of 628, but the model was trained on documents of the same patients and layouts | large |
| A1b | Confusion matrix | **PARTLY** | only for our own layouts (`stage1_out`). None was ever made for outside pages; the first one is below, made for this audit | small |
| A1c | Document boundaries, precision and recall | **USED** | run 51 rescored: dev 48 of 61 right (78.7%), 48 of 72 found (66.7%), 29 of 78 documents exactly right; own clean 202 of 202 and 202 of 202 | - |
| A1d | Blank pages | **USED** | dev 6 of 6, own clean 51 of 51; 157 blank pages set aside in run 51 | - |
| A1e | Duplicate pages | **USED** | dev 5 of 6, own clean 95 of 95, 0 real pages removed. But 19 real dev pages are flagged as copies and their facts wait | - |
| A2a | Page text | **USED** | every fact of run 51 is found word for word at its place: 0 mismatches in 21,955 | - |
| A2b | Tables | **PARTLY** | rows are rebuilt line by line (`src/extractor/rows.py`), no table model. Scanned ruled tables: 4 of 65 labs on dev `packet #` (I175) | large |
| A2c | Key-value pairs and form fields | **PARTLY** | seven form readers run and save `content.json` (798 documents, 0 errors), but **nothing reads that file** (`src/s2_read.py:5`). Not one form field reaches FHIR this way | medium |
| A3a | Demographics | **PARTLY** | only name (41 of 46 packets), birth date (15 of 46) and sex (43 of 46). No address, phone or record number; no demographic fact in `facts.json` | medium |
| A3b | Encounters | **NOT DONE** | one empty placeholder per packet (46 of 46, status unknown): `src/s5_fhir.py:22` "No visit is read from any document" | medium |
| A3c | Conditions | **PARTLY** | dev found 62.8%, own clean 60.6%. 0 accepted in run 51: every one waits | large |
| A3d | Medicines with dose, route, frequency | **PARTLY** | dev found 97.7% (practice), blind 55.2%. Dev: route on 133 of 141, frequency on only 4; own clean frequency 24 of 95. 4 accepted in 434 | medium |
| A3e | Allergies | **PARTLY** | dev found 46.2%, precision 9.0% (201 listed, 18 right); own clean 40.0%. No reaction is ever read. 0 accepted | medium |
| A3f | Procedures | **PARTLY** | dev found 61.4%, own clean 71.9%; 0 of 9 on blind test 1. 0 accepted | large |
| A3g | Labs with value, unit, range, flag | **PARTLY** | own clean found 97.5%, dev 44.6%. Range on 3,749 and flag on 1,294 of 6,478 own clean labs; on dev 0 ranges and 5 flags in 214 | large |
| A3h | Vital signs | **PARTLY** | dev found 39.5%, own clean 58.3%. 0 accepted by rule | medium |
| A3i | Vaccines | **USED** | own clean found 92.0% with 100% precision; dev found 39.2%, precision 94.9%. 225 accepted in run 51 | - |
| A3j | Providers (doctors) | **NOT DONE** | 0 provider facts and no Practitioner resource. The kind is only a word in `src/records.py:7` | medium |
| A3k | Dates | **PARTLY** | read with each fact, but 6,021 of 7,742 accepted results have no date, and 102 waiting facts have an impossible year | large |
| A4a | SNOMED CT | **PARTLY** | procedures: accepted codes. Conditions: 911 suggested codes, none accepted, so none is in FHIR | medium |
| A4b | ICD-10-CM | **PARTLY** | 241 suggested codes, seen only in the database query; **0 in any FHIR bundle** (kept out on purpose: under the 98% line, I77) | medium |
| A4c | LOINC | **PARTLY** | dev 157 of 214 labs coded. **Own clean: 231 of 6,478 (3.6%); of the 3,809 accepted labs only 31 have a code.** Regression chart 0 of 27. Short names such as "Glucose" match nothing, by design | large |
| A4d | RxNorm | **PARTLY** | most medicines get a code, but only as a suggestion. 3 accepted medicines in run 51 have one | medium |
| A4e | CPT | **DROPPED ON PURPOSE** | F I11: SNOMED covers procedures; the brief says "and/or" | - |
| A4f | UCUM units | **USED** | on 99.8% of own clean labs. The validator could not confirm them (online lookup off) | - |
| A4g | Abbreviations | **NOT DONE** | tested on the code index: HTN, MI, SOB, CHF, COPD, CABG, ECG, CXR, ASA, HCTZ, Hgb, HbA1c, WBC and Na: 0 of 14 found | medium |
| A4h | Misspellings | **NOT DONE** | `src/s4_code.py`: "No spelling correction". 3 of 3 invented misspellings not found | medium |
| A4i | Brand names | **PARTLY** | "Lipitor" and "Tylenol" are found and mapped to their ingredient, but this step fired 0 times in run 51 | small |
| A4j | Unit conversion | **USED** | 8 dev labs carry a converted value; 13 approved factors, only for labs with an accepted code | - |
| A4k | A confidence on every code | **USED** | 0 codes without one. It is a fixed number per method, not measured (see B5c) | - |
| A4l | 100 or more hand-checked mappings | **NOT DONE** | the 137 checked rows are our **test phrases**, not codes the pipeline gave. Of real output only about 30 ICD-10 codes were checked (I77) | medium |
| A4m | Coverage (share that gets a code) | **PARTLY** | measured once in Phase 2 (I77); this audit counts run 51 below. It is not in the README | small |
| A5a | All 9 FHIR resource types | **PARTLY** | all 9 exist over the two bundles, but Encounter is a placeholder, and the **accepted** bundles hold 0 Condition, 0 Procedure and 0 AllergyIntolerance | large |
| A5b | Bundles and references | **USED** | 92 bundles; 0 references that point to nothing; 0 resources without Provenance | - |
| A5c | Official validator | **USED** | 46 of 46 packets valid, 92 files, 0 errors, 138,556 warnings | - |
| A6a | Queryable store | **USED** | 46 SQLite files, 6 tables each, same number of facts as `facts.json`. No extra index | - |
| A6b | At least 5 clinical queries | **USED** | 6 exist and all 6 ran for this audit on a run 51 packet. Allergies gives rows in 13 of 46 packets | - |
| A6c | Medicine list with active or stopped | **PARTLY** | 2 of 434 medicines are marked stopped; the others say only "listed" | small |
| A7a | Page and place for every fact | **USED** | 21,955 of 21,955 have page, place and quote | - |
| A7b | Review queue | **USED** | every fact not accepted is in it (for example dev 1,533 = 1,666 - 133) | - |
| A8a | Merging repeated facts | **USED** | 789 merged records in run 51 | - |
| A8b | Merging, precision and recall | **PARTLY** | measured. Wrong pairs: dev 0%, own clean 0.85%, spliced 0.89%, **fax 1.15% (limit 1%)**. Allowed pairs merged: own clean 80.9%, spliced 81.0%, **dev 78.8% and fax 71.3% (mark 80%)** | small |
| A8c | Conflict policy | **USED** | `docs/POLICY.md`; 88 conflicts in run 51, no winner is ever chosen (rules: B13) | - |
| A9a | Naive baseline and the difference | **USED** | measured for this audit on the text of run 51: facts found dev 4.6% against 57.4%, own clean 71.9% against 94.5%. Not in the README | - |
| A9b | End-to-end recovery | **PARTLY** | 94.5% on own clean is the share of facts **printed in the PDF**, not of the original Synthea record as the brief asks. It covers 7 kinds: no visits, doctors or demographics | medium |
| A9c | F1 per fact kind | **USED** | table below, from run 51. Not in the README | - |
| A9d | Comparison with medspaCy or scispaCy | **PARTLY** | scispaCy was compared on 96 practice notes only (I166): it found 68.7% of the problems, our widened rules 45.8%. Not on packets. medspaCy is used for negation, not compared | small |

**Page types on dev (run 51), true type in rows.** "Other" means none of our 7 types; the model has no such answer.

| True type | blank | discharge summary | intake form | lab report | radiology report |
|---|---|---|---|---|---|
| blank | **6** | 0 | 0 | 0 | 0 |
| intake form | 0 | 0 | **5** | 0 | 0 |
| lab report | 0 | 0 | 0 | **17** | 1 |
| radiology report | 0 | 0 | 0 | 1 | **1** |
| other | 0 | 147 | 17 | 17 | 5 |

The scorer's 33 of 217 counts copies in its own way; this table gives a copied page its true type. Own clean: every page on the diagonal (cover sheet 119, discharge 46, insurance 35, intake 39, lab 283, nursing 13, radiology 42, blank 51), on layouts the model knows.

**F1 per kind, with the naive baseline beside it.**

| Kind | Dev: ours | Dev: baseline | Own clean: ours | Own clean: baseline |
|---|---|---|---|---|
| condition | 64.2% | 0.8% | 42.4% | 39.3% |
| medicine | 93.7% | 6.7% | 62.0% | 13.8% |
| allergy | 15.0% | 1.6% | 46.2% | 6.8% |
| procedure | 66.2% | 2.4% | **44.1%** | **48.8%** |
| vaccine | 55.4% | 6.1% | 95.8% | 28.0% |
| lab | 54.4% | 0.0% | 91.9% | 79.4% |
| vital sign | 52.5% | 43.5% | **65.8%** | **77.2%** |

**On own clean the naive baseline beats us on procedures and vital signs.** The baseline read OCR text, ours the PDF text.

**Share of facts with a code in run 51** (accepted method / suggestion only).

| Kind | Dev | Own clean | Fax |
|---|---|---|---|
| condition | 0 / 136 of 198 | 0 / 264 of 264 | 0 / 203 of 203 |
| procedure | 434 / 0 of 779 | 151 / 0 of 201 | 121 / 0 of 170 |
| lab | 157 / 0 of 214 | 60 / 171 of 6,478 | 49 / 157 of 4,978 |
| vital sign | 56 / 0 of 74 | 83 / 0 of 102 | 56 / 0 of 77 |
| medicine | 0 / 139 of 141 | 2 / 89 of 95 | 2 / 55 of 80 |
| vaccine | 56 / 0 of 59 | 78 / 0 of 80 | 62 / 0 of 67 |
| allergy | 9 / 0 of 201 | 5 / 0 of 11 | 5 / 0 of 10 |

These count codes, not right codes. An accepted method here still leaves the fact in review when its kind waits by rule.

## B. Our own plan

### 10. The lines of `docs/stage_plan.md`

Lines that repeat a part of the brief are judged in A and not counted twice. Part 1 of the plan still says "Planned" for many things that were built later; it was never updated.

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| B1 | Phase 1: first scores on outside packets | **USED** | I45 | - |
| B2a | 2.1 Skeleton, all seven stages | **USED** | 46 of 46 packets, 0 stage failures | - |
| B2b | 2.2 "Other" page type | **BUILT BUT OFF** | `tools/type_gate.py:22` ENABLED = False; missed its mark (I48) | medium |
| B2c | 2.3 PDF text for splitting | **BUILT BUT OFF** | `tools/text_layer.py:25` ENABLED = False (I49). Splitting used OCR on every page: 0 text-layer pages in run 51 | small |
| B2d | 2.4 Answer table, matching code, baseline | **USED** | used for the scores above | - |
| B2e | 2.5 medspaCy sections and negation | **USED** | ran in 46 of 46 packets | - |
| B2f | 2.8 Extra record fields, one blind score | **USED** | I93 | - |
| B3a | Wrong-patient quarantine | **PARTLY** | dev 22 of 22 pages. Spliced 6 of 13 documents: 95 accepted facts belong to another patient. **Fax: 10 pages of the right patient are held back with 139 facts** | large |
| B3b | Negation, family and past history | **USED** | 32 of the chart's 103 facts and 30 of dev's are marked negated and kept out of FHIR | - |
| B3c | Never delete a real page | **USED** | 0 dropped pages in run 51 | - |
| B3d | Value, range and flag check | **USED** | 22 fax facts sent to review by it | - |
| B3e | Poorly-read page warning in the queue | **USED** | 199 dev and 1,448 fax facts | - |
| B3f | Quarantine reasons in the review queue | **NOT DONE** | planned for Phase 3, noted as not done in I117. Quarantined facts are in `quarantine.json` only, so **a reviewer of the queue never sees them** | small |
| B3g | Retry the PDF text for splitting after the duplicate fix | **NOT DONE** | planned for Phase 3, noted as not done in I117; no later decision | small |
| B3h | Phase 3 gate | **PARTLY** | not passed as written (I117, I141): 2 of 4 lines | medium |
| B4a | Wider condition and procedure name lists | **USED** | dev 689 of 1,117 rows found, 393 before (I147) | - |
| B4b | Names without a printed code tag | **PARTLY** | dev conditions 0 of 22, procedures 9.4%. Real records rarely print tags | large |
| B4c | "Other" pages again, per document | **NOT DONE** | no commit | medium |
| B4d | Boundary rules for strong signals; retraining on varied pages | **NOT DONE** | model still of 2026-12-06 | large |
| B4e | Re-check the I42 rules one by one | **NOT DONE** | no entry in FAILURES. They are on in every run | small |
| B4f | Run the 3 own-layout rounds again | **NOT DONE** | no row in `results.csv` | small |
| B4g | Sharper copy flag | **NOT DONE** | still 19 real dev pages flagged | small |
| B4h | Straighten tilted scans | **PARTLY** | only allowed for when rows are grouped; pages are not turned | medium |
| B4i | Faint handwritten pages | **NOT DONE** | no work found | small |
| B4j | Test names over two lines | **PARTLY** | joined on 68 dev labs; 28 dev and 175 fax names may still be cut and wait | small |
| B4k | Condition dates | **PARTLY** | undated conditions remain (onset read on 90 of 264 own clean) | medium |
| B4l | British spelling | **NOT DONE** | no variant list in the code | small |
| B4m | Names ended by a longer label | **NOT DONE** | recorded in I140, no work after it | small |
| B4n | Visit lines read as procedures | **NOT DONE** | dev procedure precision is 71.8% | medium |
| B4o | Trap headings | **PARTLY** | "Conditions of ..." fixed (F2); "DIAGNOSIS RELATED GROUP CODES:" not | small |
| B4p | Ruled table lines, two tries | **BUILT BUT OFF** | I176, I177; the switch is in B12 | large |
| B4q | Sentence reader | **DROPPED ON PURPOSE** | I181: off for good | - |
| B4r | More identity formats | **DROPPED ON PURPOSE** | I182, I184: off for good | - |
| B4s | "No identity goes to review" rule | **DROPPED ON PURPOSE** | I179: it would hold back about 69% of the correct facts | - |
| B4t | Phase 4 gate | **NOT DONE** | the plan says "not measured". From the figures above it is **not met**: dev boundary F1 is 72.2%, Phase 1 had 73.3% | small |
| B5a | GLiNER and Med7 | **NOT DONE** | not installed. Med7 was "only if needed" | large |
| B5b | SapBERT + FAISS (match by meaning) | **NOT DONE** | not installed | large |
| B5c | Measured confidence values | **NOT DONE** | every confidence is a fixed number per rule or method | medium |
| B5d | Official ICD-10 map (NLM) | **NOT DONE** | needs the UMLS licence; Athena links are the stopgap | medium |
| B5e | Leave out the 225 mislabelled codes | **NOT DONE** | "waits for Stage 4"; no code for it found | small |
| B5f | 100 test examples per kind | **PARTLY** | dev has 39 allergies, own clean 15 allergies, 87 vaccines and 89 procedures | small |
| B5g | Hand-labelled outside packets | **PARTLY** | the two blind packets fill this role; both are used up | medium |
| B5h | Measure negation again in the whole pipeline | **NOT DONE** | last done on blind set 3 (I102) | small |
| B5i | Small local language model | **DROPPED ON PURPOSE** | C8 in the plan, closed again in I181 | - |
| B6a | Timed rehearsal on someone else's packet | **NOT DONE** | times exist only for our own packets | small |
| B6b | Validator without internet | **CANNOT TELL** | its online lookup is off, but no test with the network off is recorded | small |
| B6c | Report and video | **NOT DONE** | only the README draft exists | medium |
| B6d | Review question "does this document belong to this patient?" | **NOT DONE** | not in the code. It matters: 1,216 of 1,991 pages that were checked gave no readable identity | medium |
| B7a | Gate G4: no patient in two rounds, on the final 44 | **CANNOT TELL** | the plan itself says UNSURE; no later record | small |
| B7b | Gate G10: the owner's review of summaries and samples | **CANNOT TELL** | no record that it was done | small |

### 11. RapidOCR

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| B11a | RapidOCR as second reader | **BUILT BUT OFF** | **All OCR text in run 51 is Tesseract.** RapidOCR is only in the old `tools/pipeline.py --readers 2`; `src/s2_read.py` passes `None` for it, and `src/` never names it. On 1,577 own fax pages it read 99.1% of decimals, Tesseract 95.1% (I23) | large |
| B11b | Set 2, page 10: Tesseract 0 of 20, RapidOCR 20 of 20 | **CANNOT TELL** | the owner's figure. The page is in a closed set, which the assistant may not open. It fits I23 and I175 | small |

### 12. Every switch (`src/extractor/switches.py`)

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| R1 | ten heading words | **USED** | off: 19 dev and 95 own clean facts disappear; marks missed, kept by the owner (I150, I152) | - |
| R2 | one-word condition with date and status | **USED** | off: 26 dev facts disappear (I150) | - |
| F2 | "conditions of ..." is no heading | **PARTLY** | on, but it changed nothing on dev, own clean or the chart (I157) | small |
| F1B | heading line with a colon holds no mention | **USED** | off: 1 more dev fact (I157) | - |
| D3 | date nearest before the name | **USED** | off: 11 dev conditions get another date (I164 round) | - |
| M1 | allergies merge whatever the date | **USED** | 2 dev allergies marked `dates_differ` by it (I164) | - |
| N1 | "no known allergies" against an allergy | **USED** | 7 conflicts (I160) | - |
| T1 | header lines do not fill a blank page | **USED** | dev blank pages 6 of 6, before 3 (I164, I178) | - |
| SCAN | scanned labs are never accepted | **USED** | 0 of 5,033 accepted (I170) | - |
| J2 | second reading mark | **USED** | on all 5,033 scanned labs (I170) | - |
| B | unexplained number on the line | **USED** | sent 142 labs to review; mark missed, the owner's decision (I174) | - |
| G | lost column heading | **USED** | sent 268 labs to review; mark missed, the owner's decision (I174) | - |
| L | lab from a sentence or medicine line | **USED** | sent 79 labs to review; mark missed, the owner's decision (I174) | - |
| D1 | lab takes the date of its block | **BUILT BUT OFF** | missed its marks (I163) | medium |
| D1F | fallback of D1 | **BUILT BUT OFF** | moved accepted facts to review (I162) | small |
| ROWS | second reading of ruled tables | **BUILT BUT OFF** | off for good: 5.18% bad rows, limit 5%. It found 310 of 334 dev labs instead of 149 (I177) | large |

Two more fixed settings are off: `type_gate` (B2b) and `text_layer` (B2c). F2, F1B, R1, R2 and D3 were not tried on spliced and fax.

### 13. Conflict rules

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| K1 | two birth dates | **USED** | 29 conflicts; own clean 9 of 9 planted ones caught | - |
| K2 | two strengths of one medicine | **PARTLY** | 12 conflicts, but **0 of the 4 planted dose conflicts**: the intake form medicine lists are not read (I120) | medium |
| K3, K4 | two results on one day; present and absent | **USED** | 38 and 1 conflicts | - |
| K5 | two statuses of one condition | **PARTLY** | on, but 0 conflicts in run 51; proven only on tests and blind set 4 | small |
| K6 | two sexes | **USED** | 1 conflict (spliced) | - |
| UM | merging without a date | **USED** | 271 records, all marked `merged_undated`. Risk the owner accepted: two episodes can become one | - |
| ND | birth date one day or one digit off | **USED** | 21 pages set to "conflict". The step 0 case (name or number agrees) fired on 0 pages | - |

### 14 to 16. Scanned labs, LLM, rules

| | Item | Status | Proof | Size |
|---|---|---|---|---|
| SL | Scanned labs never accepted | **USED** | 0 of 5,033. **Other scanned facts can be accepted:** 54 vaccines and 1 medicine on fax | - |
| SR | "Second reading agreed" | **PARTLY** | it is **Tesseract twice on the same picture**, second time on one cut-out line. It compares value, unit and range, **not the test name**. Both can make the same mistake. Fax: 3,145 agreed, 1,833 differed | medium |
| LL | LLM reader | **BUILT BUT OFF** | off by the owner's decision: 0 of 46 packets in run 51. Its facts only wait: 0 accepted in the paid one-page test. A failed page is written to `run.json` and to the queue | medium |
| IM | `src` never imports `tools/ood` | **USED** | `tests/test_import_rule.py` passes; no such import found | - |
| NM | No test-packet names in the code | **USED** | `tests/test_forbidden_tokens.py` passes. My own search for the patient names of run 51 in `src/`: 0 hits. Facility names of dev could not be searched: the keys do not list them | - |

## C. Claims in `docs/README_draft.md`

The other numbers have a file behind them, and those of run 51 were counted again: 46 packets, 2,148 pages, 52 minutes, 6,021 undated results, 0 validator errors, accepted labs 103 / 3,809 / 3,874 / 10. How many of these labs are **right** (102, 3,803, 3,773, 3) comes from `docs/run50_check.md`; it was not judged again. The 35,193 unit warnings come from the same file; my wider text search gives 35,344.

**Claims without proof, or wrong:**

| Claim | Finding |
|---|---|
| "It was built and tested on synthetic records only" | **Not true as written.** The 96 practice notes were used for tests, and the plan itself says such notes are "not clearly synthetic" (C14, G9). Their source is not written down |
| "OCR for scanned pages (Tesseract)" | **Wrong.** Stage 1 runs OCR on every page (0 text-layer pages in run 51). Only the fact finding uses the PDF text |
| The validator "needs about 3 GB of free memory" | only a comment in `scripts/run_validate.cmd`. The highest measured use in the records is 1,167 MB (I93) |
| "Most cells of scanned tables with ruled lines are lost" | measured on one dev packet only (4 of 65 labs, I175) |
| Every figure of blind tests 1 and 2, with their costs | the project holds only the output the owner pasted. The result files are in a closed folder, so they could not be checked |
| "The owner made both sets; synthetic patients only" | the owner's word; no file. The README later says an assistant wrote the documents of test 1 |

**Not wrong, but a reader would want to know, and the README does not say it:**
- only 3.6% of own clean labs get a LOINC code, and accepted bundles hold no conditions, procedures or allergies
- the page type is right on 15.2% of dev pages
- visits and doctors are not read
- the baseline, F1 per kind and recovery figures
- 10 pages of the right patient are held back on fax
- for 344 of 577 checked own clean pages no identity could be read
