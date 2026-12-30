# Stage plan: the original plan, and how the recovery phases carry it

Written 2026-12-08, after Phase 2 Step 2.1 (commit 14daa1d). Updated 2026-12-08 with your answers: verdicts C1–C15 agreed, and a new Phase 2 order (Part 3).
The aim: the recovery phases *carry out* the original plan, changing it only where outside data showed it was wrong.

## SCOPE FREEZE (owner, 2026-12-25). Stop date: 8 January 2027

**Phase 5 and the remaining Phase 4 items are NEXT STEPS, not work before the stop date.** What they are is listed at the end of this document ("Next steps"), with the comparison on a fresh sealed set, which IS before the stop date.

One exception was allowed: erasing ruled table lines before OCR, one round (`docs/phase4_ruled_lines_design.md`). It met the two lab marks and missed three others (medicines found, one wrong accepted name, pages without tables changed), so it was left off. A second try the owner approved (`CHANGE8_ROWS`: the second reading only adds lab rows for review; designed after seeing the first result, not blind) missed the mark on wrong added rows and is off for good. Both results are in that document.

**Sealed comparison (run once by the owner, recorded 2026-12-30): by the committed rule, THE LLM IS BETTER.** Ours found 38.5% with precision 46.3%, the LLM 85.1% and 65.9% (195 facts, one packet). Limits and figures by kind: `docs/sealed_comparison_results.md` (I188). Not run again.

**Rule changed (owner, 2026-12-30):** "no paid LLM or API" becomes "an LLM reader is allowed as an option; without a key the pipeline works with the rules".

**Third exception to the scope freeze (owner, 2026-12-30):** the LLM reader, `docs/llm_reader_design.md`. Design only until approved. Built and tested by 5 January 2027, or it becomes a next step. A second, smaller sealed set tests it once, blind.

## How to read this

**Sources** (the tag at the end of a line says where it came from):

| Tag | Source |
|---|---|
| P5 | `plan.pdf` page 5: "Project 3 Architecture Clarification: Pretrained-Model Cascade", written in a separate Claude chat and given by you on 2026-11-24. Scanned; I read it by OCR (`plan_pages/p05.txt`), so exact wording may be slightly off |
| CC §7 | `COVERAGE_CONTRACT.md` section 7 (`tools/coverage_contract.json` is its machine copy) |
| F I42 | `FAILURES.md` entry I42 |
| Chat 11-24 | our conversation of 2026-11-24 |
| Mem | my memory notes |
| RP | `docs/recovery_plan.md` |
| CM | `CLAUDE.md` |
| Brief P3.x | the assessment brief |

**Status:** **Tested** = built and scored (the line says on what data) · **Built** = built, not scored · **Planned** = nothing built.
"Own data" means my own three page layouts. Those scores do **not** show how the pipeline reads someone else's documents (F I44, I45).

**What "original plan" means here.** There is no single signed-off document. It is `plan.pdf`, the four-stage diagram of 11-24, the coverage contract, and the decisions we made since. Your recorded decisions are: no paid LLM or API (Chat 11-21, 11-24; changed 2026-12-30: allowed as an option), models must suit an 8 GB laptop (Chat 11-24), drop CPT codes (Chat 11-24), drop the four disease families Synthea cannot supply (F I12), build nursing notes (Chat 11-24).
**UNSURE:** whether you approved the rest of `plan.pdf` item by item. I have treated it as the working plan.

## The stages and their two numberings

| Plan name | Brief stages | Job in plain words |
|---|---|---|
| SEGMENT | 1 and 2 | Cut the packet into documents and read their text |
| EXTRACT | 3 | Find the medical facts in the text |
| CODE (3A lookup, 3B small model) | 4 | Give each fact its standard code |
| BUILD | 5, 6, 7 | Make the FHIR bundle, store it, keep proof of where everything came from |

(P14–P16; Chat 11-24)

---

# Part 1. The original plan

## 1.0 Things that apply to every stage

| Item | Plan | Source | Status |
|---|---|---|---|
| Shape of the pipeline | Rules and exact dictionary lookup first; a neural matcher only for what lookup misses; a small language model optional and never needed for the demo. No training required | P1 | Followed so far |
| Hardware | 8 GB RAM (about 3 GB free with apps closed), Intel i5, no usable GPU: the plan's smallest tier. Small language model **off by default** (C8); doubtful cases go to review | Chat 11-24; P6; your answer 12-08 | Decided |
| Data | Synthea patients rendered into PDFs by our own generators | CC; F H | Built: 44 patients × 3 layouts, 7 document types, 132 single-layout + 44 mixed + 3 long bundles (F I16) |
| Answer table ("gold") | Turn each patient's Synthea record into a flat table of true facts, plus code that matches extracted facts to it | P16 | **Planned.** The page-level truth files exist; the matching code does not |
| Naive baseline | Whole PDF as one document, pattern-matching extraction, no coding. Build it early | P9, P16; Brief P3.6 | Only the "one document" half exists (F I45). **Extraction baseline planned** |
| Main headline number | End-to-end recovery: how much of the original Synthea record comes back | P9; Brief P3.6 | **Planned** |
| No leakage | Tune only on training data, freeze, then score; a change made after seeing test errors is logged | P11 | Partly followed (F I24, I28, I30 mark figures that were not blind) |
| Speed | A whole 30-page packet live, for example under 5 minutes; record time per stage | P7 | Total time per packet recorded; per stage not |
| Writing up | `FAILURES.md` as we go; report and video at the end | CM; P16 | `FAILURES.md` kept up to date |

## 1.1 SEGMENT (brief stages 1 and 2)

**Method and models**

| Part | Plan | Source | Status |
|---|---|---|---|
| OCR | Tesseract; RapidOCR as a second reader for numbers | P14; F I23 | Tested, own data |
| Straighten rotated pages | Detect and correct rotation | P14 | **Planned** |
| Blank pages | Rules on ink and text | P14 | Tested, own and outside data |
| Duplicate pages | Near-duplicate matching (text or picture fingerprints) | P14 | Tested. Built differently: a learned text-and-picture rule (F I21). **Open safety bug** (F I46) |
| Page type | A small trained text model; keyword rules as cross-check; picture model when OCR fails. 7 types | P14; Mem | Tested |
| Document boundaries | CRF (a model that looks at the page sequence), chosen over rules and gradient boosting as the most stable | F I18 | Tested |
| Content extraction | A reader per document type: lab table rows, labelled fields, tick boxes, headed sections | P9; F I27–I39 | Tested, own data (7 readers) |
| Not tried | Language-model checks for type and boundaries (cost); layout-aware neural model (no PyTorch) | F E6, F8 | Planned only |

**Training data:** the single-layout bundles of the training patients; in each of 3 rounds one layout and one patient group are held out (CC; F I17).

**Metrics and gates:** accuracy per page type with confusion matrix; boundary precision and recall, reported separately; blank and duplicate precision and recall (P14; Brief P3.6).

**Results**

| Measure | Own data | Outside data |
|---|---|---|
| Boundaries | document-start F1 0.95–0.99 (F I18) | sealed: precision 72.1%, recall 68.8%, document F1 38.0% (F I45) |
| Page type | 100% (F I18) | sealed: our 7 types 46/46; all pages 22.3% (F I45) |
| Details read, whole chain | 96.0% (F I42) | not measured; failed on the assessors' chart (F I43, regression only) |

**Decisions and why**
- Never delete a real page; a doubtful copy goes to review, because losing a page is worse than keeping a duplicate (F I17, I19). **Today's code breaks this on outside data (F I46).**
- CRF for boundaries: most stable across layouts (F I18).
- Skip language models: cost and memory (F E6; Chat 11-21).
- Do not fine-tune the fact finder on our layouts; spend layout effort on SEGMENT and the table parsers (P11).

## 1.2 EXTRACT (brief stage 3)

**What it produces:** facts with their details (value, unit, range, flag; dose, route, frequency; date; status; negated / past / family), page, character position and confidence (P14).

**Entities required:** demographics, encounters, conditions, medications, allergies, procedures, labs, vitals, immunisations, providers, dates, source documents (P10; Brief P3.3).

**Method, in this order** (P14)

| Step | What it is | Status |
|---|---|---|
| 1. Parsers per document type | tables, vitals blocks, medicine, allergy and immunisation lists, form fields, headers | Tested, own data, but they output raw page content, **not** fact records |
| 2. medspaCy: sections, word lists, ConText | ConText marks "no chest pain", "history of", "father had" | **Planned**, not installed |
| Word lists | from Synthea names, LOINC/RxNorm/SNOMED names and an abbreviation list | **Planned** |
| 3. Med7 | a small model for dose, route and frequency in running text | **Planned**, not installed. **UNSURE** it runs here: it needs an old spaCy version (P4) |
| 4. GLiNER-BioMed (optional) | a model that finds medical phrases without training, for running text only | **Planned**, not installed |
| Dropped | Bio_ClinicalBERT: it cannot find entities without being trained first | P1 |

**Data:** Synthea facts as truth. Reference ranges and abnormal flags come from our own generator, and the report must say so (P11; F A5).

**Metrics and gates:** F1 for each entity type; at least 100 test examples per type, or a flag (G7); a count printed next to every F1 (CC §6).

**Decisions and why**
- Keep the fact finder independent of layout, so it still works on a new one (P11).
- Negation and family history are handled by rules, not a language model: fast and checkable (P12).
- Add synthetic negations to the stress set, because Synthea text has few (P13). Built: 10 such phrases (F I14).
- Since Step 2.1: EXTRACT works from **plain page text**, not from the per-type readers (your decision, CM).

## 1.3 CODE (brief stage 4)

### 3A: lookup (P15)

| Step | Plan | Status |
|---|---|---|
| Tidy the text | case, punctuation, expand abbreviations, brand to generic | Planned |
| Exact match | against a limited dictionary of the codes that matter | Planned. Vocabulary files downloaded (`<data folder>`), none loaded into the pipeline |
| Narrow candidates | a lab unit or drug strength rules out wrong codes | Planned (Chat 11-24) |
| SapBERT + FAISS | for misses only: find the 5 closest official names by meaning | Planned; not installed. **UNSURE** it runs on this PC: never tested |
| Calibrated decision | turn match scores into "chance of being right"; accept only where precision is at least 98%; otherwise review or unmapped. Fit per vocabulary on training data, save as a versioned file, then freeze | Planned (P11–P12) |
| UCUM units | fixed table; convert only with factors specific to the substance; keep the original value. **UNSURE:** the factors quoted in the plan are unverified | Planned |
| ICD-10-CM | derived from SNOMED with the official NLM map, always marked "derived, unverified" | Planned. UMLS licence **not granted**; you are registering again. Until then: a stopgap built from Athena's links, labelled as a stopgap |
| CPT | not produced; SNOMED covers procedures | Decided (F I11) |
| CVX | vaccine codes | Planned |

### 3B: small language model (optional)

For the middle band of scores only, choosing among candidates or "none" (P12, P15). The plan's own condition: keep it only if it reduces the review work at the same precision. **On this PC the plan says: none** (P6). Your decision (12-08): off by default; a 3B model (I read this as about 3 billion parameters) may be an optional, measured experiment in Phase 5 only, with your OK. Status: planned only.

**Test data**
- Stress set of 152 phrases: 35 conditions, 41 labs, 28 drugs, 10 procedures, 18 units, 10 that must stay unmapped, 10 negation or family phrases (F I14). Built. All its codes exist in Athena (F I14 update); 4 units checked by you (F I40).
- Meaning check sheet (`stress_sets/code_check_sheet.csv`): **AI-drafted, human-reviewed** (your answer 12-08: you went through it row by row and corrected the wrong verdicts). 137 of 138 rows answered: 90 "same", 43 "narrower", 4 "broader", 0 "wrong", 1 blank.
- That sheet checks the **test set's** answers. It is not the brief's 100 hand-verified mappings, which must be mappings **the pipeline produced**; those stay in Phase 5.
- CC §4 also plans about 50 codes per system in varied wording. The stress set covers this only partly.

**Metrics and gates:** accuracy on at least 100 hand-verified mappings (plan 150, spread over vocabularies and methods: G8), coverage per vocabulary, precision of auto-accepted codes, share sent to review (P15). Every code carries a confidence (Brief P3.3).

**Decisions and why:** unmapped is acceptable, silently wrong is not (Brief). SNOMED alone is valid for diagnoses and procedures because the brief says "and/or" (F I1). Do not build the index from Synthea codes only and then claim it generalises; disclose it (P11).

## 1.4 BUILD

### Stage 5: FHIR bundle

| Plan (P13, P15) | Status |
|---|---|
| Resources: Patient, Encounter, Condition, Observation, MedicationStatement (or MedicationRequest), AllergyIntolerance, Procedure, DiagnosticReport, DocumentReference; also Immunization, Practitioner/Organization (P10) | Only Patient (blank) and DocumentReference built |
| Same input gives the same IDs | Tested |
| Validate with the official HL7 validator and `fhir.resources` | Tested with HL7: 6/6 dev bundles, no clinical facts yet (F I47) |
| DocumentReference per document with page range and a link to the page | Built with page numbers; no link |
| A **Provenance** resource pointing from each fact to its source document, with page and character positions | Planned |
| Confidence and mapping method written on codes; "needs review" tag | Planned |
| **Deduplication:** labs by patient, code, time, value, unit; medicines by drug, date, dose; conditions by code and onset; merge and keep every source | Planned |
| **Conflict policy in `POLICY.md`:** birth date and other details: registration form beats discharge summary beats others, then majority, always sent to review. Dose: different dates are separate entries; same date, the most authoritative wins and is flagged. Lab values: never averaged | Planned. The test bundles already contain planted conflicts and name misspellings (F I7) |

### Stage 6: store

| Plan (P16) | Status |
|---|---|
| SQLite (one file, nothing to install). A HAPI server is the "production path" to mention, rejected for the demo because it needs more setup | Tested (skeleton) |
| One table per resource type, plus provenance and review tables | Built differently: one `facts` table and one `resources` table |
| Queries: abnormal labs by date; medicine list with active/stopped; conditions with ICD-10 and source page; all facts from a page; review queue by confidence | **Differs:** the skeleton has the recovery plan's five (see Part 2, C13) |

### Stage 7: provenance and confidence

| Plan (P11–P13) | Status |
|---|---|
| One record per extracted field: where from, exact text, OCR confidence, how found, context, candidate codes, chosen code, confidences, threshold and pipeline version, review status, time | Built: most of it. **Missing:** which FHIR field it became, OCR confidence, candidate codes, threshold version, time |
| Low confidence goes to a review queue, never silently written | Tested on hand-made facts only |
| "Page was poorly read" warning feeds the queue | Built in Stage 2 (F I34); **not connected** to the queue |

**Metrics and gates:** validation pass rate (target 100%), deduplication precision and recall, end-to-end recovery for baseline and system (P16; Brief P3.6).

## 1.5 Coverage contract gates G1–G10 (CC §7)

| Gate | Requirement | State | Source |
|---|---|---|---|
| G1 Family quotas | each main disease family filled | **Partly:** 44 of 46 (lung cancer 5/6, valve 3/4); other four families dropped with reason | F I12, I13 |
| G2 Stay quality | real diagnosis, enough content | Applied when choosing patients | `tools/contract_audit.py` |
| G3 Code validity | correct code systems; 225 mislabelled codes excluded | **Partly:** stress codes checked; exclusion waits for Stage 4 | F A1, I14 |
| G4 Splits | no patient in two rounds | Passed in the audit; **UNSURE** it was re-run on the final 44 | F I9, I13 |
| G5 Truth vs PDF | at least 99.9% of facts on their page | Passed (14 of 58,758 off) | Mem |
| G6 Bundle rules | 30+ pages, 4+ types, conflicts, name variants… | 43 of 44 mixed bundles; one sparse patient excepted | F I15 |
| G7 Entity counts | 100+ test examples per type | **Not run** | |
| G8 Terminology sample | 100+ hand-verified mappings | **Not met** (see 1.3) | |
| G9 Synthetic only | Synthea or labelled generator text; no a public transcription-sample set until the assessors approve | Held for our data. Outside evaluation packets are synthetic too, but not Synthea-only. This is now a portfolio project and the question was not sent, so a public transcription-sample set stays excluded | your answer 12-08 |
| G10 Your review | 10 patient summaries and 12 documents before generation | **UNSURE:** summaries exist; no record of the review | |

---

# Part 2. Where the original plan and the recovery plan disagree

You agreed all fifteen verdicts on 2026-12-08.

| # | Original plan | Recovery plan or later finding | Verdict | Why |
|---|---|---|---|---|
| C1 | Train page-type and boundary models on our own layouts | Same-author training learned shortcuts | **Change** | Nothing else has labels to train on, so keep it, but vary the generator (running header, unknown types) and judge only on outside packets (RP §1; F I45) |
| C2 | Evaluate on Synthea renderings: 3 rounds, hold out a layout | Holding out my own layout is not an outside test | **Change** | Keep as the "own data" column and for entity truth. Claims of generalisation come only from dev and sealed packets |
| C3 | Per-type parsers are the backbone | Type must not decide what can be extracted; you decided EXTRACT reads plain page text | **Change** | Reuse the general parts on any page (rebuilding table rows from word positions, lab row parsing, two-reader voting, tick boxes) |
| C4 | "Rules will beat neural models" | That rested on our text being templated | **Change** | Outside text is not templated. Rules stay first; whether GLiNER is needed is decided by measurement |
| C5 | Dictionary seeded from Synthea names | Closed world looks excellent and does not generalise | **Change** | Build from the Athena vocabularies, limited to useful subsets. Athena content is never committed |
| C6 | Calibrate thresholds on training patients | Thresholds from own data may not hold | **Change** | Fit on training data, then **check** on dev packets; never on sealed. With few examples, report a range, not a single figure |
| C7 | Tesseract on every page | Read the PDF's own text when it has it | **Change**, as one measured step | Fewer reading errors on digital PDFs. The page-type model was trained on OCR text, so measure before and after |
| C8 | No small language model on 8 GB | Small local model for hard boundaries and mappings | **Keep the original** | Memory was 0.7 GB free during Step 2.1; about 3 GB with apps closed (your figure). Off by default; a 3B model may be an optional, measured experiment in Phase 5 only, with your OK. RP Phase 5 mentions "the existing local SLM": **none exists** |
| C9 | medspaCy, Med7, then optional GLiNER | GLiNER already in the Phase 2 stub; Med7 not mentioned | **Change** | medspaCy and patterns first, score them, then try GLiNER. Hold Med7 unless medicine details score badly |
| C10 | 7 page types | Needs an "other" type | **Change** (deferred, not dropped) | Low confidence does not separate unknown pages (F I45); a different approach is due in Step 2.2 |
| C11 | Validate with `fhir.resources` and HL7 | HL7 validator | **Drop** `fhir.resources` validation | The installed version checks R4B, not R4. Done |
| C12 | Provenance table **and** FHIR Provenance resources | Document, page, span and a CSV queue | **Keep the original** | The brief calls provenance non-negotiable; the richer version covers the recovery one |
| C13 | Five queries including ICD-10 with page, full medicine list with stopped ones | Five other queries; the skeleton used these | **Change** | Cover the brief's three examples. Today's medicine query **leaves out stopped medicines**, which the brief asks to show |
| C14 | No a public transcription-sample set without the assessors' approval (G9) | Build packets from a public transcription-sample set and a public synthetic-notes set | **Keep G9** | a public transcription-sample set is not clearly synthetic. The two datasets already used cover Phase 1 |
| C15 | Never delete a real page | Delete near-duplicates above a similarity score | **Keep the original** | F I46 shows the harm. A similarity score may flag a page; deleting needs stronger proof |

## In the original plan or brief, but missing or thin in the recovery plan

These would be lost if the recovery phases replaced the original plan. Part 3 gives each a home.

| Item | Why it matters |
|---|---|
| Fact-level deduplication, conflict policy, `POLICY.md` | Hard requirement (Brief P3.4). RP covers duplicate **pages** only |
| UCUM units and mg/dL ↔ mmol/L conversion | Required by Brief P3.3; RP Phase 2 lists no units |
| Naive **extraction** baseline | Required (Brief P3.6); RP's baseline only measures splitting |
| Gold table, fact-matching code, end-to-end recovery | Without them there is no entity F1 and no headline number |
| Confusion matrix per page type on outside packets | Required (Brief P3.6); `score.py` does not print one |
| Confidence calibration and versioned thresholds | The skeleton's 0.80 thresholds are placeholders |
| ICD-10-CM derivation | RP only looks codes up |
| Stress set, mapping sample, gates G7 and G8 | The brief's 100 hand-verified mappings |
| Time budget, report, video | Deliverables |

---

# Part 3. How the original plan fits Phases 2–5 (and 6)

## Phase 2 order (your decision, 2026-12-08)

| Step | What | Notes |
|---|---|---|
| 2.1 | End-to-end skeleton | Done (14daa1d) |
| 2.2 | "Other" page type | A page labelled "other" is never dropped; it still goes to Stages 3–7. First try (evidence check) **missed its pass mark** and is switched off (FAILURES I48). Revisit in Phase 4, judging per document |
| 2.3 | Read the PDF's own text first, measured | Tried: **one pass-mark line missed** (3 more real pages deleted on my own digital bundles), so it is switched off and OCR reads every page (FAILURES I49). **Owner's decision 2026-12-10:** stays off. Step 2.5 tries the PDF's own text for EXTRACT only (Stage 1 stays on OCR), with its own pass mark; every fact records which text its span refers to (text layer or OCR). After Phase 3 fixes I46, retry the text layer for Stage 1 |
| 2.4 | Gold table, fact-matching code, naive extraction baseline | Includes copying benchmark_a's FHIR truth into the **dev** answer keys only, counting only facts that appear in the packet's pages. You run the same script on the sealed keys yourself later. **Built 2026-12-10 (FAILURES I50):** gold table for own, dev and (by you) sealed; fixed matching rules; naive baseline. Dev recall is always reported as "recall on findable facts" with the unfound share next to it. **The row-test question is answered:** scan tilt breaks the row grouping (I50) |
| 2.5 | EXTRACT: medspaCy sections, word lists, patterns | **Sub-steps (owner-approved 2026-12-11):** 2.5a plumbing (**built, FAILURES I52**), 2.5b lab and vital rows (**built, FAILURES I53**; repaired units and dates taken from earlier pages are marked and go to review) with tilt-tolerant grouping and the UCUM unit table from Athena, **then 2.5g the PDF's own text for EXTRACT (**built, default switched, FAILURES I54**; owner's reorder, 2026-12-11: OCR text misses 185 of 349 dev lab values, so later steps would be measured on garbled text)**, then 2.5c medicines (**built, FAILURES I55**), 2.5d medspaCy trial environment, sections and ConText (**built, FAILURES I56**), 2.5e list and prose facts, 2.5f negated/family/historical marks (plus the 10 context rows of stress_sets/terminology_stress.csv). Each sub-step: no kind below its level before the step, 0 facts rejected on the quote check, Stage 1 output byte-identical; the full pass mark is judged once, after 2.5g. **Also tries the PDF's own text for EXTRACT only**, with its own pass mark; each fact records which text its span refers to (text layer or OCR). medspaCy is a new install: needs your OK. Negated and family mentions are marked here (ConText). GLiNER moves to Phase 5. **Row detection (answered in I50):** scan tilt breaks row grouping, so 2.5 needs tilt-tolerant grouping (estimate each page's tilt, or use the reader's own line numbers), and the unit list comes from the UCUM table (2.6), not a hand list. The gold builder and the naive baseline must not be reused by the extractor |
| 2.6 | CODE 3A: exact and synonym lookup from Athena, UCUM table | Unit conversion sits with the table. I have also put the ICD-10-CM stopgap here (my placement), because 2.7's queries need it |
| 2.7 | BUILD: the 9 resource types, Provenance, queries covering the brief's examples | Mentions marked negated or family are held back from the bundle |
| 2.8 | Stage 7 missing fields, Phase 2 gate, one sealed score | |

Notes for 2.4: whether a fact "appears in the pages" should be judged on the source pages' own text, not on our OCR, or every reading error would quietly leave the answer key. **UNSURE** what benchmark_a's truth covers, and whether the other outside dataset has any.

## Phase 3 STARTS with these two, before any other Phase 3 item (owner, 2026-12-13)

1. **Wrong-patient quarantine.** 53 of the 258 accepted dev facts come from another person's pages (5 of 6 packets).
2. **Fix and measure the negation and family check** (owner, 2026-12-12, below).

ConText marked **0 of 22** own negated conditions as negated (18 read as affirmed) and marked most family facts as negated (12 of 13 on clean text; FAILURES I61, `tools/ood/context_check.py`). This must be fixed and measured before extraction improves in Phase 5. Otherwise "no chest pain" would become chest pain. Today it does no harm only because the extractor finds none of those mentions and every condition fact goes to review.

## Stage by stage

**SEGMENT**
- Phase 2: "other" approach (2.2); read the PDF's own text first (2.3); per-type confusion matrix on dev (with 2.2).
- Phase 3: fix the duplicate bug (I46) under the never-delete rule; ignore repeated header lines when comparing; connect the "poorly read" warning to the queue. Then retry the text layer for Stage 1 (I49, owner's decision 2026-12-10).
- Phase 4: sharpen the second-tier copy flag (FAILURES I111): it catches 77 of 95 fax copies (from 6) but Stage 1 flags 19 real dev pages by mistake (their facts wait in review; nothing is lost).
- Phase 4: "other" again, judged per document (FAILURES I48); boundary rules for strong signals; retrain on varied generator output; straighten tilted pages if real scans need it (scan tilt breaks row grouping, FAILURES I50; 2.5 first handles it inside the row grouping); re-justify the I42 rules one per session; re-run the 3 rounds as the own-data column.

**Content extraction (per-type readers)**
- Phase 2: raw output saved only (done). Move the general table and form parts into EXTRACT.
- Phase 4: bring back the second OCR reader (RapidOCR) for numbers. **The skeleton runs one reader.** On own data, two readers raised "right value on the right test" in lab reports from 94.7% to 99.2% (F I28); it costs about 6 seconds a page.
- Phase 4: faint handwritten pages, if still the weakest.

**EXTRACT**
- Phase 2: gold table and matching code, naive extraction baseline (2.4); then medspaCy sections and word lists, patterns for vitals, labs and doses (2.5). Every fact quotes its source text. Negated and family mentions are marked (2.5) and held back (2.7).
- Phase 3: check the ConText marking on outside packets (negated, past, family).
- Phase 4 (from the P3 pairs and the sealed re-score, FAILURES I128, I129): **wrapped lab and vital names.** A test name that runs onto a second line is read cut ("... [Units/volume] in", no "Serum"), with words from the sentence in front ("On the diastolic blood pressure was", "the systolic blood pressure was") or garbled; the pairs then differ in name and do not merge (18 of the 21 dev pairs under P3, which stays missed at 73.1%).
- Phase 4: **lab dates.** Three kinds of error, measured on dev labs (37 of 145 value-right labs): no date given where the date is a section heading above a diagnostic table (16); a guessed date on email pages that is not printed on the page (13; mark `date_inferred`); another printed date picked (8). On sealed, 42% to 81% of dated value-right labs and vitals fail on date or unit (FAILURES I129).
- Phase 4: **allergies.** 1 of 27 found on sealed (3.7%; dev 23.1%): 22 of the 27 are printed with a SNOMED tag and none of those was found (FAILURES I93). The dev allergy "details" figure is 0% on the new key because the new key now carries a date for every allergy; the pipeline gives one for 2 of 19.
- Phase 4: **conditions and procedures without SNOMED tags.** Recall without a tag is 0.0% (condition, 39 sealed gold facts) and 4.7% (procedure, 171); with a tag 32.1% and 42.1%. Real records rarely print the tags, so these two kinds will do worse elsewhere (FAILURES I128).
- Phase 4 (from blind set 4, FAILURES I138): **British spelling in condition names.** "Iron deficiency anaemia" was read as "Iron deficiency" (the vocabulary lists carry the American spelling), so the status "resolved in 2021" after the unread word was not tied. Add spelling variants (anaemia / anemia, oedema / edema, ...) as a matching step, with counts on dev and own sets.
- Phase 4 (from blind set 4, FAILURES I138/I139; owner 2026-12-22): **one-word condition names (blind miss #5).** `extractor/mentions.py:293` needs a clinical cue or a Problems heading for a one-word condition on a list line with a date or status; "Gastritis (resolved)" and "Hypothyroidism - Status: Active" were not found. Counts of mentions the one-word restriction hides: dev 21 (17 beside a status word; 14 one-word conditions found today), own clean 11, spliced 13, fax 11 (none with a status word), the two blind packets 3 (all with a status word). The negation-from-the-next-line half of the miss was NOT reproduced (0 cases on every set).
- Phase 4 (same source): **condition dates (blind miss #7).** Conditions take a date only from their own line; medicines and labs also take the latest date within 12 lines above (`rows.DATE_REACH`). Undated condition facts: dev 25 of 112 (15 with a date within reach), own clean 223 of 225 (117), spliced 231 of 233 (123), fax 176 of 176 (76), regression chart 35 of 35 (7). K5 conflicts 0 now and 0 with the reach date on the 46 packets; on the blind packets 2 now, 1 with it. Ambiguous day/month page dates (02/11/2025) are not read as dates.
- Phase 4 (FAILURES I140): **names ended by a longer label.** A three-word name followed by an unknown one-word label ("Mary Ann Carter Ward: 5") is not written when every page prints it that way (cannot be told from a two-word name plus a two-word label). A way to tell them apart that needs no word list (a label seen elsewhere on the page, column positions) would restore these names.
- Phase 5: try GLiNER and measure it; entity F1 per type with counts (G7); 2–3 hand-labelled outside packets; Med7 only if needed.

**CODE 3A**
- Phase 2: exact and synonym lookup from Athena; UCUM table and unit conversion; ICD-10-CM stopgap from Athena, labelled; everything uncertain stays unmapped (2.6).
- Phase 5: abbreviations and brand names; SapBERT + FAISS for misses; calibration and threshold file; ICD-10-CM from the official NLM map if the UMLS licence has arrived; stress set run; 100–150 hand-verified pipeline mappings (G8); exclude the 225 mislabelled codes (G3).

**CODE 3B**
- Phase 5 only, optional, off by default, kept only if it cuts review work at the same precision.

**BUILD: Stage 5**
- Phase 2: turn facts into the nine required resource types; Provenance resources; confidence on codes.
- Phase 3: identity check before filing; fact deduplication with a written policy (owner, 2026-12-12: the Step 2.5 merge was removed, FAILURES I60; decide there what counts as the same fact when dates are missing or one page prints a row twice); conflict policy and `POLICY.md`; demographics only from verified documents.
- Phase 5: deduplication precision and recall.

**BUILD: Stage 6**
- Phase 2: queries that cover the brief's examples (including stopped medicines and ICD-10 with source page).
- Phase 3: confirm that no quarantined page's facts are in the store.

**BUILD: Stage 7**
- Phase 2: add the missing record fields (FHIR target, OCR confidence, time).
- Phase 3: quarantine reasons in the queue.
- Phase 5: candidate codes and threshold version; calibrated thresholds replace the placeholders.

**Whole system**
- Phase 5: end-to-end recovery for baseline and system.
- Phase 6: timed rehearsal on a packet someone else built; validator tested without internet; report and video.
- Phase 6 (owner 2026-12-22; FAILURES I143): **a document-level review question for documents with no printed identity** ("does this document belong to this patient?"). The identity check cannot judge a document in which no page prints a name beside a birth date or ID, a birth date or an ID, and so cannot catch a foreign document of that kind (own spliced: 6 of the 13 planted documents, 99 accepted facts). Size, documents with no identity-bearing page, per packet (run 44; documents with no such page / documents in the packet): dev 17 of 69 (4/11, 2/11, 0/14, 4/11, 3/12, 4/10); own clean 150 of 215 (12/17, 12/16, 13/17, 8/13, 12/16, 9/17, 9/17, 13/17, 11/17, 12/17, 13/17, 13/17, 13/17); own spliced 156 of 228 (14/18, 12/18, 9/18, 13/17, 14/18, 13/18, 14/18, 13/18, 11/18, 10/18, 12/17, 8/14, 13/18); fax 201 of 284 (16/22, 9/15, 18/24, 15/20, 18/24, 18/25, 10/20, 17/23, 14/22, 18/23, 13/21, 19/24, 16/21); regression chart 0 of 4. Counted as `identity.json` "unverified" (no page of the document could be checked) the figures are dev 32, own clean 154, spliced 165, fax 205: the extra documents print an identity that could not be compared (spliced packet # and dev packet # have an unresolved reference). Accepted facts in the documents with no identity-bearing page: dev 7 of 137, own clean 2,676 of 3,881, spliced 2,765 of 3,944, fax 1,413 of 1,886.

## Phase gates

| Phase | Must be true to move on |
|---|---|
| 2 | Every dev packet runs; every fact has provenance; validation rate reported; naive extraction baseline scored. Then the sealed set is scored once (RP; CM) |
| 3 | All planted wrong-patient documents quarantined, none of their facts stored; 90%+ of duplicates and blanks flagged (RP); **no real page deleted** (original rule); conflict policy written |
| 4 | Dev boundary F1 better than Phase 1; own-data scores down at most 2 points (RP) |
| 5 | Mapping accuracy and coverage reported; no silently wrong code in the verified sample (RP); G7 and G8 met or flagged |

---

# Answers and open points

**Answered 2026-12-08**

1. Check sheet: AI-drafted, human-reviewed. Not the 100 pipeline mappings.
2. UMLS: not granted; registering again. ICD-10-CM is an Athena-based stopgap until then.
3. Entity truth: copy benchmark_a's FHIR truth into the dev answer keys only (see 2.4).
4. LezDo question: not sent. This is now a portfolio project.
5. Small model: off by default; optional 3B experiment in Phase 5 only.
6. ICD-10-CM stopgap in 2.6; negated mentions marked in 2.5 and held back in 2.7.
7. Step 2.3 stays off. The PDF's own text is tried for EXTRACT only in 2.5 (own pass mark; each fact records its text source); Stage 1 retries it after I46 is fixed in Phase 3 (2026-12-10).

**Still open**

- **G10:** did you review the patient summaries and sample documents?

# Words used

| Word | Meaning |
|---|---|
| Boundary | the page where one document ends and the next begins |
| Precision / recall | of what we reported, how much was right / of what was there, how much we found |
| F1 | one score combining precision and recall |
| ConText | rules that notice "no", "history of", "her father had" |
| Calibration | making "0.9 confident" really mean right about 9 times in 10 |
| SapBERT + FAISS | finds official names that mean the same as a phrase, even if worded differently |
| UCUM | the standard way of writing units |
| Provenance | the trail back to the exact page and words |

## Handoff note (2026-12-11, written before a context compaction)

**Done in Phase 2 so far (all local, never pushed):**
- 2.1-2.4 earlier steps (see FAILURES I43-I51); dev gold checked (I51).
- 2.5a plumbing: text_source on every fact, quote check, rejected_facts.json (I52).
- 2.5b lab and vital rows with tilt-tolerant grouping and the UCUM table from Athena (I53). Repaired units and dates taken from earlier pages are marked (`unit_repaired`, `date_inferred`) and go to review.
- 2.5g the PDF's own text for EXTRACT; OCR is the fallback for pages without a text layer; the default is now the text layer (I54, owner's decision). Stage 1 stays on OCR.
- 2.5c medicines with a strength (name, strength, dose form, route, frequency) with a table-column-gap rule (I55).
- Latest dev figures (found): medication 96.9%, lab 26.1%, vital 25.3%; the other four kinds are still 0.0. Gates held at every step: 0 facts rejected on the quote check, Stage 1 byte-identical, the regression chart unchanged.

**Current sub-step:** 2.5c is built and recorded (commit 1c7c7a2). Stopped for the owner's review.

**Open decisions waiting for the owner:**
1. Drug names without a strength (about half of the own medication gold): build a name list from RxNorm ingredient names in the Athena download (read-only, outside the repo, like the UCUM table; needs the owner's OK), or leave them to 2.5d/2.5e.
2. Own fax medication precision is 62.9% (OCR-garbled names, repeated cells), under the 70% line of the pass mark; recorded as a known shortfall, to be judged once at the end.
3. Open items from I53/I54: the 158 dev lab facts on scanned pages (a second reader, Phase 4); the 78% of own lab facts with an inferred date (consider letting later pages of one document inherit its date when Stage 1's boundary is confident, Phase 3 or 4).
4. The regression chart strings: decision before any push (unchanged).
- Rule from the owner: every pass mark names each kind separately.

**Exact next step:** wait for the owner's prompt for 2.5d (medspaCy trial environment `<data folder>`, about 45 MB, nothing into `.venv`, medspacy 1.3.1 with `--no-deps`, spaCy 3.7.6, numpy 1.26.4; sections and ConText). Then 2.5e (list and prose facts), 2.5f (negated/family/historical marks plus the 10 context rows of `stress_sets/terminology_stress.csv`), and the one-time pass-mark judgement; if missed, report and stop. Ask before creating the second trial environment (spaCy 3.8 with numpy 2). Do not start any of these without the owner's prompt.

**Update (2026-12-11, after 2.5d):** 2.5d is built and recorded (FAILURES I56): medspaCy runs as a subprocess in <data folder> (299 MB), adds sections and ConText marks (marking only), about 2.7 s and 103 MB per packet; every kind unchanged. Next step, only on the owner's prompt: 2.5e (list and prose facts, with the RxNorm name list approved by the owner for 2.5e only, built from Athena read-only outside the repo with a `source:` field). Known issue to handle there: medspaCy's default headings miss many headings, so Fact.section can be wrong (32 of 66 own medication facts sit under "allergies"). Then 2.5f (context marks on prose mentions plus the 10 context rows of the stress CSV) and the one-time pass-mark judgement. Still ask before creating the second trial environment (spaCy 3.8, numpy 2).

**Update (2026-12-12, after 2.5e):** 2.5e is built and recorded (FAILURES I57). All five new kinds (condition, procedure, allergy, immunization, prose medication) missed a precision line on the blind first run and are SWITCHED OFF (`s3_extract.SWITCHES`); the pipeline emits the same facts as after 2.5d. Owner rule (2026-12-12): a recall miss alone keeps a kind on; a precision or wrong-without-warning miss switches it off; a printed SNOMED tag never creates a fact. Open for the owner: whether to allow one reported, not-blind fix round (immunization name boundary; fact-level repeats; heading coverage), or to go on to 2.5f and the one-time judgement as things stand. The final mark cannot currently be met (dev recall lines, and "no kind below the naive baseline"). Do not start 2.5f without the owner's prompt; still ask before creating the second trial environment.

**Update (2026-12-12, after the 2.5e fix round, FAILURES I58):** one fix round (not blind) and two rule changes made after seeing results: a precision miss sends a kind's facts to review instead of switching it off; the naive-baseline line is reported with F1 beside it. Applied once: all five kinds are on; immunization is normal; condition, procedure, allergy and medication facts all go to review. No further adjustments. **Next step, only on the owner's prompt: 2.5f** (negated/family/historical marks plus the 10 context rows of the stress CSV), then the one-time pass-mark judgement. Open for the owner: merge costs recall where dates are missing; own fax figures include duplicate copies (no Stage 1 in extract_cached); labs and vitals miss the 85% own-fax line and are not sent to review.

**Update (2026-12-12, repairs, FAILURES I59):** merge needs a known date; medication is judged as two kinds (both stay in review: owner's decision for the 2.5c rows); the own-fax harness now drops duplicate copies. No kind re-decided. Use the fixed harness at the final judgement after 2.5f. Still broken: dev medication found 95.3 (96.9 before), own clean lab 96.6 (96.7). **Next step, only on the owner's prompt: 2.5f.**

**Update (2026-12-12, Step 2.5 CLOSED, FAILURES I60-I61):** the fact merge is removed (duplicate facts are a Phase 3 item with a written policy). 2.5f measured: ConText marks none of the own negated conditions as negated (18 of 22 read as affirmed on clean text); 10 of 10 on the stress rows. Final judgement: pass mark MISSED (dev recall for all kinds except medication; several precision and baseline lines). Rules applied once: accepted immunization, lab, medication with a strength; review only condition, procedure, allergy, prose medication, vital sign; nothing switched off. No fact is turned into a FHIR resource yet. Extraction quality is Phase 5 (SapBERT, GLiNER); no further 2.5 fixes. **Next step, only on the owner's prompt: 2.6.**

**Update (2026-12-12, 2.6a built, FAILURES I62):** 2.6 design and pass mark approved. The gold keeps every code (new fields only; 1,713 dev facts unchanged) and tools/ood/score_codes.py holds the rules and the pass mark. Stress results go first in every 2.6 report. **Next, only on the owner's OK:** 2.6b (lookup index in <data folder>, SNOMED, vital signs), 2.6c (RxNorm, CVX, allergy), 2.6d (LOINC labs), 2.6e (units, conversion with each factor and source shown to the owner first, ICD-10-CM stopgap), then one judgement.

**Update (2026-12-12, 2.6b built, FAILURES I64):** SNOMED conditions and procedures and vital-sign codes are assigned by exact lookup (index: tools/build_code_index.py). Stress coverage and dev/own condition and vital coverage are below the line; own condition precision 80.7% (lay wording). Misses are reported, not fixed; judgement after 2.6e. **Next, only on the owner's OK:** 2.6c (RxNorm, CVX, allergy).

**Update (2026-12-12, 2.6c built, FAILURES I65):** medicines, immunizations and allergies are coded by exact lookup. Next, only on the owner's OK: 2.6d (LOINC labs).
- **Open safety problem:** a two-drug product is coded as one of its drugs (the reader ends the name at "/"). Fix and measure before Stage 5 writes medicines into FHIR.
- **2.6 judgement:** report the 16 own "wrong" conditions as their own category, "page wording broader than the source diagnosis"; the rule stays.
- **Phase 6 (live demo):** a fresh 40-page run takes 72 s (OCR included); about 20 s only when saved OCR is reused.
- **2.6 judgement:** give the stress procedure line both ways: 25% (missed) as first judged, 33% (met) after the TS107 correction (FAILURES I66).

**Update (2026-12-12, FAILURES I67):** brand names take the ingredient code; a medicine joined to another by "/" goes to review and is not coded.
- **Order set by the owner:** (1) fix the reader so it reads both drugs and strengths and codes the combination product, as its own measured step, **before Step 2.7**; (2) then 2.6d (LOINC labs). Each only on the owner's OK.
- **2.6 judgement:** own medicines less specific than the source go in the same separate category as the conditions; the 5 "High cholesterol" conditions are narrower, not broader.

**Update (2026-12-13, FAILURES I68-I69):** the reader fix is done and passed (two-drug products are one medicine, coded to the combination). **Next, only on the owner's OK: 2.6d (LOINC labs),** then 2.6e and the one judgement.
- **Phase 3 conflict policy, a case to use:** a page prints carvedilol 50 MG where the source record has 25 MG (I69).

**Update (2026-12-13, FAILURES I70-I72):** form_inferred added; 2.6d (LOINC labs) built and MISSED its lines (bare "Hematocrit" takes a specialised code). **Open, owner to decide:** send lab codes found by synonym to review; run the full pipeline for 2.6d when memory is free. Then 2.6e and the one judgement.

**Update (2026-12-13, FAILURES I73):** lab synonym codes go to review; 2.6d checked in full (all gates passed). Own lab coverage stays MISSED. **Next, only on the owner's OK:** 2.6e (units, conversion factors to be approved first, ICD-10 stopgap), then the one judgement of 2.6.
- **Phase 6, demo timing:** a fresh run takes 45-98 s per 40 pages, mostly OCR.

**Update (2026-12-13, FAILURES I74-I75):** 2.6d approved. 2.6e: ICD-10 stopgap built; **waiting on the owner:** OK for the factors in docs/unit_factors_proposed.md (and the target units), and the ICD-10 spot-check. Then the conversion, one full check, and the one judgement.
- **2.6 judgement:** lab stress line counts as met (a suggestion is not an accepted code; say that the first run accepted it, I74).
- **Phase 6, demo timing:** up to 98 s per 40 pages plus about 2 min for the validator.

**Update (2026-12-13, FAILURES I76-I77): Step 2.6 JUDGED: MISSED** (reported, not fixed). Accepted codes: procedure, CVX, allergy, lab (official name), vital, medicine (combination, brand ingredient); everything else only suggests.
- Full checks finished and all met except the 60 s line for the whole pipeline; judgement accepted by the owner (I78). **Next step, only on the owner's prompt: 2.7.**
- **Phase 5, decide before any run (owner, I78):** is coding precision measured against the PRINTED wording or the full source record? The 2.6 rule used the source record, which blocked methods that were 100% right on dev.

**Update (2026-12-13, FAILURES I79): 2.7a BUILT** (two bundles, Provenance); HL7 validator run (I80): **line 1 MISSED** (8,306 errors, mostly undefined extensions) and validator memory over 1.8 GB; other lines met. Fix only on the owner's prompt. Next, only on the owner's prompt: 2.7b queries, then 2.7c (propose its pass mark first).

**Update (2026-12-13, FAILURES I81): 2.7a CLOSED**: repaired, official validator 40 of 40 valid, all its pass-mark lines met. Next, only on the owner's prompt: 2.7b queries, then 2.7c (propose its pass mark first).

**Update (2026-12-14, FAILURES I82): 2.7b BUILT**, pass-mark line 5 met. Next, only on the owner's prompt: 2.7c (propose its pass mark first).
- **Phase 3/5, date issue:** 3 blood-pressure pairs carry a date where the answer key has none (I82).
- **Open, medicine reader:** a volume's unit is read into the name ("ML ..."), 2 of 4 accepted dev medicines (I82).

- **Recorded, not fixed (I83):** "Allergic disorder" as an allergy (an allergy must name a substance; Phase 5); "Well child visit" marked family (negation; Phase 3); "other" documents typed discharge_summary (Stage 1 typing; Phase 4).

**Update (2026-12-14, FAILURES I85): 2.7c reader built (08416dc) and blind-tested.** Open, highest first: a flag between value and unit drops the whole lab row (12 of 17 flagged results on the owner's pages); a wrapped test name is cut ("Hemoglobin A1c" -> "Hemoglobin", accepted); full run, FHIR mapping and own-bundle pass mark still to do.

**Update (2026-12-14, FAILURES I86): the dropped flagged rows and the cut test names are fixed** (b77dd13): no cut name is accepted on dev or own bundles. Still to do in 2.7c: official validator run (memory), flag and range in the FHIR Observation, pass mark A on own bundles (clean and fax). Open, not fixed: insurance benefit rows and medicine lines accepted as lab results (I86).

**Update (2026-12-15, FAILURES I87): blind test 2 of the row fix**: rows 17/18, flags 13/13, limits 15/16 each, no accepted fact wrong. Open: a result with no unit (INR) is not read and not queued; a name over 3 lines is read short (review). Reader frozen.

**Update (2026-12-15, FAILURES I88): the unit-less row fix** (6c648a4): a number with no unit is read for review (official unit-less LOINC tests, a printed range, a flag, a vital name), never accepted. Still silent: a known test name with a bare number alone, an unknown unit without "/" or "%", a range on another line. Next, on the owner's prompt: finish 2.7c (full rerun, flag and range in the FHIR Observation, query check, own-bundle scoring against pass mark A).

**Update (2026-12-15, FAILURES I89): 2.7c BUILT and measured.** Flag and range are in the FHIR Observation (interpretation, referenceRange); full rerun clean. Pass mark A: clean MET on every line; fax MISSED three (flag precision 95.4%, 1 H/L swap, 2.2% accepted facts with a wrong limit). Open: official validator on the new fields (memory), line B (owner labels), the fax misses (reported, not fixed). Phase 3 next, only on the owner prompt.

**Update (2026-12-15, FAILURES I90): 2.7c ACCEPTED by the owner.** Validator on the full rerun: 19 of 20 packets valid; one error (a vital sign without a unit written with its profile, from the unit-less step). Line B skipped. Phase 3 gets two items (a value, range and flag consistency check; marking limits and flags read from scans). Next: Step 2.8, design and pass mark to be approved first.

**Update (2026-12-15, FAILURES I91): Step 2.8 BUILT, code frozen at de5f752.** Stage 7 fields added (fhir target, OCR confidence, threshold version, time); poorly-read line at 80 (weak signal, see I91); a unit-less vital sign is written plain; Phase 2 gate report written (I91). Waiting for the owner: the official validator on the final build (run_2.8_validate.cmd) and the ONE sealed score (run_sealed_score.cmd). No code changes in src/ or tools/ until it has been run. Then Phase 3.

**Update (2026-12-15, FAILURES I93): PHASE 2 COMPLETE.** The sealed score was run once by the owner (Stage 1 identical to Phase 1; extraction well below dev for medication and allergy). Gate report written (I93). Open: the sealed validation count (not read). Next, only on the owner's OK: Phase 3 (safety: wrong-patient quarantine, negation, the duplicate detector that deletes real pages, FAILURES I46). The code freeze of Phase 2 is over, but no change is made because of the sealed score until Phase 4.

**Update (2026-12-16, FAILURES I94): PHASE 2 ACCEPTED; Phase 3 DESIGN written, waiting for the owner's OK** (docs/phase3_design.md: five items in this order, wrong-patient quarantine, negation/context, duplicate detector under the never-delete rule, value/range/flag consistency check, marking scan-read flags and limits; pass marks fixed on 2026-12-16 before any build). New standing rule: a fix made after looking at dev is justified as general and reported as not blind (CLAUDE.md rule 7).
## Update 2026-12-16 (I95): Phase 3 item 1 built (01bab1e); offline figures on saved text (dev 9 of 10 wrong documents quarantined, 0 right pages quarantined; own 13: 0 right pages quarantined; spliced interim 6 of 13). Full rerun waits for free memory; items 2 to 5 not started.
## Update 2026-12-16 (I96): Phase 3 item 1 scored on the real run. A missed (9 of 10 dev documents), B met on own (0.9%) and missed on dev only through packet # (15.5%, 0.0% without it), C met, D missed (6 of 13). Validator not run (memory); owner runs run_3.1_validate.cmd. Change 4 kept. Item 2 not started.
## Update 2026-12-16 (I97): folder reorganisation prepared (paths.json, scripts/); the owner moves the folders; item 2 not started.
## Update 2026-12-16 (I98): folder move checked (tests, paths, medspaCy, one dev packet identical). Validator open (memory): scripts\run_validate.cmd pipeline_runs_31. Item 2 not started.
## Update 2026-12-16 (I99, I100): item 1 validator 33 of 33; two items recorded for later. Item 2 built: pass mark met on the condition-word reading (family 13 of 13, false marks 0); full rerun waits for memory (scripts\run_checks.cmd pipeline_runs_32). Item 3 not started.
## Update 2026-12-16 (I101): item 2 scored on the real run (33 packets). Met on the condition-word reading (owner accepted it). Open: the pipeline extracts none of the 37 gold negated/family mentions; 45 past-history conditions marked current. Blind set 3 negation run waits for memory. Item 3 not started.
## Update 2026-12-16 (I102, I103): item 2 accepted as "marker accuracy on page text"; validator 33 of 33 on run 32. Blind set 3 negation: marker 17 of 21, pipeline extracted 10 of 21. PHASE 5 TO DO: re-measure negation at pipeline level once condition extraction improves. Identity and duplicate keys of blind set 3 are scored after item 3. Item 3 not started.
## Update 2026-12-16 (I104, 6c5e506): four blind-set-3 negation misses fixed, NOT BLIND (family words, NegEx pseudo-negations, past cues). Dev and own 0 wrong marks. Blind set 3: negation used, duplicate part partly seen, identity part unseen. Item 3 next.
## Update 2026-12-16 (I105, I106, d4ffc29): item 3 built. 0 real pages removed; own copies 95 of 95; dev 4 of 6 (MISSED); fax 6 of 95 (old 77). The missed wrong-patient document now has 2 accepted facts (item 1 reader gap). Full run pipeline_runs_33 by the owner. Waiting: owner decisions; items 4 and 5 not started.

## Update 2026-12-16 (I117): Phase 3 gate report written. Items 1 to 5 built; validator 46 of 46. The gate as first written is NOT passed (own spliced quarantine, dev duplicates and blanks, no conflict policy). Waiting for the owner's decision.

## Update 2026-12-17 (I118): conflict policy and fact merging DESIGNED, not built (docs/POLICY.md). Its rule H2 (no winner is chosen) replaces the earlier "Conflict policy in POLICY.md" row. Waiting for the owner's approval.

## Update 2026-12-17 (I119): conflict policy and fact merging APPROVED with conditions (docs/POLICY.md). Not built.
## Update 2026-12-17 (I120): conflict policy and fact merging BUILT and measured (88a3b7d). Met P1, P3, P5, P7, P8, P9; missed P2 (dev wrong merges 19 of 57), P4 (12 of 13), P6 (0 of 4, intake medicine lists not read). Validator (P10) waits for the owner.

## Update 2026-12-21 (I127 to I129): the dev answer key was fixed (gold builder, `docs/gold_builder_design.md`), dev and sealed were re-scored with it as "fixed key, not blind", and four extraction problems were put on the Phase 4 list (EXTRACT section). P3 on dev stays missed (73.1%).

## Update 2026-12-21 (I130): the four remaining Phase 3 items are DESIGNED (docs/phase3_remaining_design.md), not built: identity text and written limit, several-field identity lines, patient details in the Patient resource, condition status. Seven owner decisions wait.

## Update 2026-12-21 (I131): Phase 3 item 4 built. Both bundles now say how far the identity check reached and what it cannot do (tags urn:frs:identity-check and urn:frs:identity-limit, identity.json fields check/summary/limit); the old "identity not checked" text is gone; docs/POLICY.md section 7 states the limit (a wrong-patient document that prints no identity is not caught). Items 3, 1, 2 follow, one per session.

## Update 2026-12-21 (I131): Phase 3 item 4 built and measured on the replay (run 37): 92 of 92 bundles carry the identity-check and identity-limit tags, nothing else moved; validator waits for the owner; option C counts recorded.

## Update 2026-12-21 (I131 addendum, I132): validator on run 37: 0 errors, 46 of 46, no warning about the identity tags. Item 3 step B0 done: the boundary alone reads no more names; the name shape (middle initial, comma form, accents) also blocks; B4 fixed; design amendment waits for the owner. No reader code written.

## Update 2026-12-21 (I133): Phase 3 item 3 built: a name ends at the next label and the name reader takes initials, comma form, accents and particles. B1 67 of 67 right, 0 wrong; B2 0, B3 unchanged, B5 0; names on an ok page: own clean 13 of 13, fax 13 of 13, spliced 12 of 13, dev 5 of 6. Validator waits for the owner (run 38).

## Update 2026-12-21 (I134): Phase 3 item 1 built: Patient name, birth date and gender from ok pages only, never a disputed value; K6 (sex conflict). C1 (**corrected 2026-12-22, I139: not met under the strict check in runs 39 and 40, 1 wrong name on fax; met from run 41**), C3 to C8, C10 met; C2 (birth date coverage) not met on the three own sets because they plant birth-date disagreements (3 of 13 written; 5 of 5 on dev). Validator waits for the owner (run 39).

## Update 2026-12-22 (I134 addendum, I135): item 1 validator clean (run 39: 0 errors, 46 of 46); C2 stays missed (second line recorded). Item 2 session A done: 76 invented cases, status key (197 dev conditions: 134 resolved, 63 active), S5 sheet for the owner. No pipeline change. Next: owner fills S5, then item 2 session B (reader and K5).

## Update 2026-12-22 (I136): Phase 3 item 2 built: condition status (clinicalStatus from a printed status word only), past-mention Conditions in the review bundle, K5. S1-S4, S6-S8, S10 met on the replay (run 40); S5 20 of 20. Validator waits for the owner (run 40). Items 4, 3, 1, 2 done; item 5 next after the validator.

## Update 2026-12-22 (I136 addendum): validator on run 40 clean (0 errors, 46 of 46); items 1 to 4 done. Left: owner's blind set 4 (requirements: docs/blind_set4_requirements.md), full real run, validator, Phase 3 final report.

## Update 2026-12-22 (I137): blind set 4 first run scored (BLIND): identity 20/23, patient 5/6, status 19/23, conflicts 8/10, must_not_be_written 4/4; validator 2 of 2, 0 errors. Nothing fixed or tuned. Misses: "Policy" read into a name, page verdict ok where the key says conflict (design), 3 conditions not found, 1 partial name, historical-marked medicines (no strength conflict), undated conditions (K5 on a changed-over-time pair). Left: owner decides what to do with the misses, the full real run of all sets, the validator, the final report.

## Update 2026-12-22 (I141): Phase 3 final report written (`docs/PHASE3_FINAL_REPORT.md`). Full real run 44 (OCR again): 46 of 46 packets, validator 46 of 46 with 0 errors, identical to the replays in content (order and times differ). **The Phase 3 gate as first written is NOT passed** (two of four lines). No push, no public release yet: the owner decides.

## Update 2026-12-22 (I144): Phase 4, step 0 (NOT blind) and the order of Phase 4
- **Step 0 (built):** a page whose birth date differs from the packet's reference by one day or one digit while a name or ID agrees gets the verdict `conflict` (never quarantined), as the original design says. 0 pages and 0 accepted facts move on any real set (dev, own clean, spliced, regression chart, fax); the blind set 4 page 4 is now a conflict. FAILURES I144.
- **Order of Phase 4 (owner, 2026-12-22):** (1) conditions and procedures, tagged and untagged; (2) dates (condition dates and lab dates); (3) allergies; plus the **running-header fix for blank pages** (dev blanks 3 of 6: the running header is read as page content).
- **Known limits, not Phase 4 work:** fax copies (77 of 95 caught; 18 fail the 95% numbers test on a scan, 17 of them would also fail the text test) and spliced packet # (a planted document that prints an identity, in a packet whose reference is unresolved; 0 accepted facts).

## Update 2026-12-23 (I145, I146): Phase 4 item 1 diagnosis and the name-list design
- **I145 diagnosis (not blind):** dev misses 724 of 1,117 condition and procedure rows (d name not in the list 418, e a rule blocked it 161, f 49, c 44, g 34, b 18); own clean misses 122 of 231 (d 84, e 29, f 9). Dev packets 01 to 05 come from 2 patients.
- **I146 design (not built):** widen the condition and procedure lists by SNOMED concept class (`docs/phase4_item1_name_list_design.md`). Waiting for the owner: A1 or A2 (Observation-domain findings), the pass marks, and the seed of the real random-name test. Next changes of item 1 (not designed): cause e (rules at `mentions.py` lines 285, 293, 231, 280), abbreviations and lay forms (design section 7), visit-type lines read as procedures.

## Update 2026-12-23 (I147): Phase 4 item 1, change 1 built (name lists by SNOMED class, variant A2)
- Built and measured on saved text (run 46 = restage of run 45). Dev rows found 393 -> 647 of 1,117 (57.9%), 0 lost; own clean 109 -> 116; 0 newly accepted facts. Marks set after a simulation on dev: they confirm the build, they do not prove generalisation. The real random-name test waits for the owner's new seed. Validator on run 46: owner runs it.
- **Phase 4 list, added:** (a) visit-type lines (dev wrong procedure facts 69 -> 133: the source prints them as Encounter or Claim items); (b) shorthand on own clean, 44 rows ("c/o CP", "MI", "Hx HTN", "ECG", "CXR"); (c) everyday words on own clean, 14 rows ("high blood pressure", "high cholesterol", "cancer"); (d) allergy facts made from "Allergy to <thing>" names that are now in the condition list (dev +184 emitted, none accepted) goes into item 3 (allergies).

## Update 2026-12-23 (I148): Phase 4 item 1, change 1 closed; allergy side effect assigned to item 3
- Run 46 validated (46 of 46, 0 errors). The random-name test (seed 2007, run once) met every approved mark: new conditions 95.3%, procedures 98.7%, controls not below before, traps 0 of 900, negation or family lines made affirmed 0 of 450. No second seed, no tuning. The name lists are shown not to be hand-made by `tests/test_name_list_source.py` (every name comes from an Athena row of the approved class; no hand-written word list was touched).
- **Allergy side effect (owner, 2026-12-23): it must be settled in the allergy item (item 3), BEFORE the Phase 4 blind test.** What it is: dev allergy facts 17 -> 201 (entries a reviewer sees 16 -> 56, review resources 13 -> 52, different allergies 5 -> 6) because "Allergy to <thing>" names are now in the condition list and the 'allergy phrase' rule turns them into allergy facts, mostly on lines outside an allergy section (encounter reasons); repeats stay apart because of the one-row-per-page line and the dated-against-undated line of the merge rule (`src/policy.py`). None is accepted. The allergy item must decide, with the owner, how these are shown, merged or kept out; the Phase 4 blind test does not start until it is settled and recorded.

## Update 2026-12-23 (I149): Phase 4 item 1, change 2 (cause e) designed; nothing built
- Design: `docs/phase4_item1_change2_design.md` (marks committed first; traps; simulation). Proposal: R1 section-heading qualifiers (ten general record-state words; needs the owner's decision because the words are hand-chosen) and R2 one-word condition entry with a date and a status. Together dev +43 rows (the committed mark of +50 is missed by 7), own clean +34, 0 new wrong facts, 0 trap pages beyond today's. Waiting for the owner: whether to build R1 + R2, and the seed of the random-name test after the build.
- **Idea for the allergy item (not built):** merge mentions of the same allergy regardless of date (the dated against undated line of the merge rule is 13 of the 37 extra allergy entries after change 1; the one-row-per-page line is 23). The allergy side effect of change 1 must still be settled in the allergy item before the Phase 4 blind test.
- **Phase 4 list, added:** cue words in a heading line reach the names under it ("DIAGNOSIS RELATED GROUP CODES:" makes condition facts: 20 of 20 trap pages); a heading such as "Conditions of admission:" opens the Problems block (10 of 20); a brochure list and two lists side by side each make a fact on 1 trap page; about 116 bare tagged procedures in dev table cells stay blocked without the tag as evidence.


## Update 2026-12-24 (I150): Phase 4 item 1, change 2 (cause e) built; waits for the validator and the owner's decisions
- R1 (ten hand-chosen heading words) and R2 (one-word entry with date and status) built with one switch each. Dev rows 647 -> 690 of 1,117 (+43, mark +50 MISSED, not adjusted); own clean 116 -> 150 of 231 (+34, all untagged, from R1). 0 lost, 0 new wrong, traps 32 = 32, strict C1 0. NOT blind. The R1 list was chosen after seeing the headings on our own sets; the own clean gain is not evidence that it generalises.
- **Open for the owner:** (1) 48 immunisation facts newly accepted on own clean through the word "file" ("IMMUNIZATIONS ON FILE"); (2) the validator on `pipeline_runs_47`; (3) the random-name test for the new rules (new seed, written and committed before the seed is given); (4) the blind heading test (`<data folder>`, scorer `tools/ood/score_headings.py`).
- **Next change:** the trap faults "DIAGNOSIS RELATED GROUP CODES:" and "Conditions of admission:".

## Update 2026-12-24 (I151): Phase 4 item 1, change 2: validator clean, "file" gate passed, random-name test met, blind heading test waiting
- Run 47 validated (46 of 46, 0 errors). "file" stays in R1 (newly accepted immunisation facts 100% right by name and date on own clean, spliced and fax). Random-name test seed 2008, once: 11 of 11 marks met. Trap weakness: 20 of 20 invented non-record headings that use the ten words open a block with R1 on (0 of 20 with R1 off); not changed.
- **Open for the owner:** the blind heading file `<data folder>` is not at that path. Frozen code for it: `c242c49`.

## Update 2026-12-24 (I156): free-sentence scorer written (task 6); NOT run on any real file
- `tools/ood/free_text_score.py` (7 tests on invented notes, `tests/test_free_text_score.py`): runs `extractor.mentions.find` (with `blocks.find_blocks`, as Stage 3 does, without the later stages) on the `text` of records `{text, entity [char_start, char_end, text, type], filename}` and reports counts only: recall and precision for problems (found conditions) and procedures (found procedures, compared with gold `treatment`), NEGATED mentions apart from affirmed ones (negated gold found, with the right context; found mentions marked negated that match an affirmed gold, and the other way round), and what unmatched found mentions overlap. Entity types test and drug are used only to say what an unmatched mention overlaps. The words of misses go to a `--private` file outside the repository.
- **ASSUMPTION the owner has not confirmed:** how a gold `negation` entity relates to a problem or treatment. Three modes: `overlap`, `cue` (the negation entity ends before the mention, in the same sentence), `either` (default). The report names the mode used.
- Limits stated: it measures the mention reader alone (not dates, identity or merging); `find` runs on the whole record text as one page; exact spans and any-overlap matches are both reported.
- Not looked for and not read: any real free-text file (`<data folder>` stays closed, rule 3e).

## Update 2026-12-24 (I157 to I169): Phase 4 item 2, rounds 2 to 6. Written late, after the independent review (the entries below were not added when the work was done)

**Switches as they stand (`src/extractor/switches.py`, `DEFAULT_ON`).** All Phase 4 work is NOT blind (dev and own sets).

| Switch | What it does | State | Marks |
|---|---|---|---|
| (none) | SNOMED name list by concept class (item 1, change 1) | on | marks met; set after a simulation on dev |
| R1 `CHANGE2_R1` | ten hand-chosen heading words | on | dev +50 rows MISSED (+43); blind heading test MISSED (58.1% and 61.1% against 80%); kept by the owner |
| R2 `CHANGE2_R2` | one-word condition entry with a date and a status | on | see I150, I151 |
| F2 `CHANGE3_F2` | "conditions of ..." is not a heading | on | met |
| F1b `CHANGE3_F1B` | a heading line ending in a colon holds no mention | on | dev precision clause MISSED by 0.03 points; on by the owner's decision |
| D1 `CHANGE4_D1` | a lab or vital row takes its block's date | **off** | gain mark and MX missed (I163) |
| D1F `CHANGE4_D1F` | the fallback of D1 | **off** | moved accepted facts to review (I162) |
| D3 `CHANGE4_D3` | the date nearest before the name | on | met (8 dev rows) |
| M1 `CHANGE5_M1` | allergy mentions merge whatever date or page | on | met after mark MM3 was withdrawn (I160, I164) |
| N1 `CHANGE5_N1` | "no known allergies" against a listed allergy is a conflict | on | met |
| T1 `CHANGE6_T1` | repeated header lines do not count as text on a blank page | on | MT4 MISSED as worded; first full real run: `pipeline_runs_50` (I178) |

- **Items 2 and 3, other designs:** F3, D2, D4, W1 dropped. The optional language-model problem reader was simulated and missed four marks (I167); nothing built.
- **Round 4 (I165, I166):** validator 46 of 46 on `pipeline_runs_49_m1`; P2 on fax 1.15% (limit 1%, MISSED); free sentences: problems recall 19.3% with the pipeline's reader on 96 practice notes.
- **Round 5 (I168), read-only safety audit of accepted facts:** wrong values on fax from a lost decimal point, a split unit and digit misreads; labs read from sentences, medicine strengths and insurance percentages; lost column headings.
- **Round 6 (I169):** the old accepted precision was true only by construction. Fixed figures: fax 89.25%, own clean 98.68%, dev 95.33%. Checks A to J simulated; no set met every mark; nothing built.
- **Not measured in Phase 4:** the Phase 4 gate of this plan (dev boundary F1 better than Phase 1; own-data scores down at most 2 points). The standard scores were not recorded between 2026-12-16 and 2026-12-24 (`results.csv`).

## Update 2026-12-24 (I170): Phase 4 item 2, round 7

No set of B, G, J2, N, K, L met the marks; none built. Built by the owner's decision: `CHANGE7_SCAN` (on: a lab read from a scanned page is never accepted) and `CHANGE7_J2` (on: second reading, a mark only). E, I and D1 are dropped. Still open: a full real run with OCR (the first with T1 and round 7) and the validator on it (`scripts\run_checks.cmd pipeline_runs_50`, then `scripts\run_validate.cmd pipeline_runs_50`); the accepted-fact marks for own clean, dev and the regression chart are not met. `docs/phase4_round7_results.md`.

## Update 2026-12-25 (I173 to I175): round 7 accepted; B, G, L built; LLM comparison closed

The owner accepted round 7 and, **after seeing the results**, had B, G and L built, one switch each. **Their round 7 marks stay MISSED.** This adds three rows to the switch table above:

| Switch | What it does | State | Marks |
|---|---|---|---|
| B `CHANGE7_B` | a lab whose line holds a number nothing accounts for goes to review | on | MISSED; decided after seeing the results |
| G `CHANGE7_G` | a lab whose specific column heading is not kept goes to review | on | MISSED; decided after seeing the results |
| L `CHANGE7_L` | a lab read from a sentence or a medicine line goes to review | on | MISSED; decided after seeing the results |

`CHANGE7_SCAN` and `CHANGE7_J2` (I170) stay on. Replay of run 49 (NOT blind): dev 102 of 103 accepted labs right; own clean 3,803 of 3,809. **Known limit: only 3 of 12 accepted labs on the regression chart were right before these checks; with them, 3 of 10.** Details: `docs/phase4_round7_results.md`.

The LLM comparison is closed: no LLM step, no rerun (`docs/compare_llm_results.md`).

## Update 2026-12-25 (I178): full run `pipeline_runs_50` checked

46 of 46 packets, 0 stage failures; validator 92 files, 0 errors. Results equal the last replays; every difference has a known cause, and T1 did what it was built for (dev blank pages 6 of 6). Still open: 95 accepted facts from another patient's pages on the spliced set; cause (I179): two printed formats, `04-OCT-1956` birth dates and `H-1234567` record numbers, are not read. `docs/run50_check.md`.

## Known limits (owner, 2026-12-25; run 50)

- **Accepted results with no date: 6,021** in the accepted bundles of the five sets together (the spliced packets repeat own clean pages, so many are counted twice). Whoever uses these results cannot tell when the test was done.
- **Unit codes are not confirmed by the validator.** It gave 35,193 "could not check" warnings because online lookup is off. "0 errors" does not say our unit codes are right.
- **Pages whose identity cannot be read are not checked against the patient:** 95 accepted facts from another patient on spliced (I179). Reading more formats was tried once and is OFF for good: it caught all 13 planted documents and removed the 95, but missed the mark "what is read today keeps its value" through a fault in the tool (I182). **The 95 stay a known limit.** *Exception (I183): the owner allowed one bug-fix rerun after seeing that result; until it passes, the 95 remain.* **The rerun missed a mark of the invented test (I184): off for good, no more reruns.**
- **Same birth date (I184):** in a packet without a running header, a page of another patient with the same birth date can be taken for the patient's own, even when name and number differ. This is in the pipeline today; how often it happens in real packets is not known. The rule "no readable identity always goes to review" is rejected: it would remove the 95 but also 2,646 of 3,842 correct facts on spliced and 2,656 of 3,878 on own clean.

**Sentences and the sealed set (owner, 2026-12-25):**
- **The sentence reader is closed (I181). Facts written in sentences are a known limit:** most are not read.
- **The 50 blind notes stay locked for a future version.** They are not used now.
- **The sealed set must include some notes written in sentences**, so that this limit shows in the comparison.

## Next steps (after the stop date)

**First (owner, 2026-12-25): which patient a page belongs to.** Two things together:
- **Read more identity formats.** Pages whose name, birth date or number cannot be read are not checked: 95 accepted facts from another patient on spliced (I179). The change made for this is off (I182, I184).
- **The same-birth-date weakness (I184).** Without a running header, one shared birth date is enough to join another patient's page to the group. Reading more formats without repairing this lets more such pages through, so the two belong together.

**Phase 4, not finished:**
- The Phase 4 gate of this plan was not measured (dev boundary F1 better than Phase 1; own-data scores down at most 2 points).
- Accepted-lab marks not met on fax, own clean, dev or the regression chart; garbled names on fax remain.
- Scanned ruled tables: OCR loses most cells; erasing the ruled lines first was tried twice and is OFF for good (`docs/phase4_ruled_lines_design.md`; dev labs found 149 -> 310 of 334, not blind). Still open: telling a ruled table from a filled dark bar or a form box; both tries failed on that.
- Conditions and procedures: visit-type lines read as procedures, shorthand and everyday words, the trap headings ("DIAGNOSIS RELATED GROUP CODES:", "Conditions of admission:"), cue words in heading lines.
- Dates: D1 and D1F are off; many facts stay undated.
- The blind heading test missed its mark; free text in running sentences is mostly not read (problems recall 19.3% with the pipeline's reader). The optional scispaCy sentence reader is OFF for good after two rounds (I181).

**Phase 5 (Stage 3/4 quality):** all of it, including re-measuring negation at pipeline level (the optional language-model reader is closed, I181).

**Comparison on a fresh sealed set (owner, 2026-12-25). It happens BEFORE 8 January 2027; it is not one of the next steps. If time is short, the sentence reader round is dropped first.**

**The decision rule (owner, committed before the set is built):**
- Both methods get **the same page text** and **the same scorer**, on **distinct facts**.
- A method is **better** if it finds **at least 10 points more** with precision **at most 5 points lower**, or has precision **at least 10 points higher** while finding **at most 5 points less**.
- Anything else is **"no clear difference"**.

"Distinct facts" is the existing scorer `tools/ood/score_distinct.py`, with the changes of 2026-12-25 below: each fact once, by kind and name (and the number for a lab or vital sign); page, date and unit ignored. "Points" are percentage points over all kinds together.

**How it is run:**
1. **The pipeline is frozen: run 50 is the version for the sealed test (owner, 2026-12-25).** Version fingerprint `3fea5513db81814f`; the tools refuse any other. The LLM side is `tools/compare_llm/run_sealed_llm.py` (the old Stage 3 file of the first comparison, checked by its fingerprint, and the same model), the result is `tools/ood/sealed_compare.py`, and the owner's steps are in `docs/sealed_set_guide.md`.
2. On the fresh set, our pipeline and the same LLM reader (the old Stage 3 prompt and settings) run once each.
3. No change to either after seeing the set or any result.
4. The owner runs the paid command (and builds the set; Claude never opens it).

**Details fixed before the set is built (2026-12-25; they do not change the rule):**
- **All pages with text go to the LLM**, also those our pipeline sets aside as another patient's (in the first comparison they were left out). The key holds only the packet's own patient, so another patient's fact counted as wrong for whichever method lists it. The LLM has no patient check in this comparison. *(Scoring replaced by the owner's change below.)*
- **Every fact a method lists counts**, for ours whatever its review status. The scorer does not look at our "negated" and "family" marks, so a fact we rightly mark as negated counted against our precision. *(Scoring replaced by the owner's change below.)*
- A page whose LLM reply cannot be read gives no facts and is counted. If the run cannot finish under the $1.00 cap, there is no result.
- The PDF and the key are locked when our run starts; the result says if they were changed.

**Change of the scoring, for this comparison only (owner, 2026-12-25). The set had not been built and no sealed result existed. The decision rule above is unchanged.**

*Reason:* the old scoring mixed two other things into the comparison of reading: the LLM has no patient check here, so another patient's pages would count against it; and the scorer ignores a "negated" mark, so a rightly negated fact would count against our pipeline.

1. **Pages of another patient are left out of the deciding score, for both methods.** How many facts each method listed from them, and how many our pipeline accepted, is printed separately. A fact belongs to the page it was read on, also when its words are not found there.
2. **A correctly marked negated fact is neither right nor wrong, for both methods.** "Correctly" means that the answer key lists it as negated (new column `negated`). Marked negated without such a row, it counts as wrong; so does a negated problem listed as current. The LLM has no mark of its own, so a name that itself says "no" ("No fever", "Denies fever", "Fever (denied)", "NKDA") counts as marked; the same test is used for our facts.
3. **The old figures are printed beside the new ones as "not deciding".**

**Second and last change of the scoring (owner, 2026-12-25). Still no sealed set and no sealed result: `sealed.cmd new` had not been run. The decision rule is unchanged.**

*Reason:* a family illness rightly marked as family history is not a reading mistake either, so it is treated like a negated fact.

1. **A fact correctly marked as family history is neither right nor wrong, for both methods.** "Correctly" means that the key lists it as family (new column `family`). Marked so without such a row, it is wrong; so is a family illness listed as the patient's own.
2. **A name counts as marked if it says so itself**, such as "Family history of diabetes", "Mother: diabetes" or "Diabetes (mother)". The same test is used for both methods.
3. **"No family history of ..."** gets `yes` in both columns; then either mark is accepted.
4. **A marked list** such as "Denies fever, chills" or "Mother: diabetes and gout" is not wrong only if every part is in the key.
5. Negated and family rows do not count towards the 150 facts. The old figures stay, "not deciding".

**The scorer is frozen again with this change, and there are no more scoring changes.** The fingerprints of its files are in `docs/sealed_scorer_frozen.json`; a test fails if one changes, and the result says whether it is the frozen one.

## LLM reader (2026-12-30)

Version A is final and built, off by default (`docs/llm_reader_design.md` sections 15 and 16). With it on, LLM facts always go to review; facts our rules accept stay accepted unless the LLM read a different number (section 17). For the second set the 95% mark for accepted facts is decided by the owner's hand check, reported beside the scorer's count. Open: the freeze, then the second set. Date: 5 January 2027.
**2026-12-30, before the freeze:** final full run `pipeline_runs_51` equals run 50 in every fact, status and record, validator 0 errors; the paid one-page test worked (`docs/llm_reader_design.md` section 19). Next: the owner freezes, then runs the second set.
**2026-12-30, second sealed set (blind, run once): S1 MISSED (found 54.3%, mark 75%), S2 to S11 met; S11 on 2 facts only.** The LLM reader stays experimental and off by default. No more pipeline changes or reruns (`docs/sealed_set2_results.md`).

## Last pipeline change before release (owner, 2026-12-30)

RapidOCR as second reader for numbers in tables on scanned pages: the third try at the ruled-table problem, with a different tool, **not blind**, one try only. Design and marks: `docs/phase4_rapid_rows_design.md`. Any missed mark: off for good, and the release goes out without it. All other ideas from the final audit are next steps.

**Result (2026-12-30): R3 and R4 missed, off for good** (`CHANGE9_RAPID`, FAILURES I196). The release is the pipeline of run 51. Reading scanned ruled tables stays a known limit and a next step.

**Release (2026-12-30):** RapidOCR stays in the code as an experimental switch, off by default, like the LLM reader. No more pipeline work. What comes next is in `docs/NEXT_STEPS.md`.
