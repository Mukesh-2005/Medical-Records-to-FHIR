# Medical records to FHIR

**A research prototype.** It reads a packet of medical record pages (PDF, also scanned), finds the facts in it and writes them as FHIR R4 bundles. Every fact keeps its page and the exact words it came from.

> **Not a medical product. Do not use it for care decisions.** On documents it had never seen it missed about 6 of 10 facts, and between a third and just over half of the facts it listed did not match the answer key. A person must check its output. Use synthetic records only.

## In short

- **Built:** a 7-stage pipeline from PDF to validated FHIR, with the page and the exact words behind every fact.
- **Works well:** 0 validator errors on 46 practice packets, and no fact from another patient's page was accepted in either blind test.
- **Works badly:** it finds only about 4 of 10 facts on new documents by itself, and 54% with an LLM.
- **Main lesson:** the rules looked good on practice packets and lost clearly to an LLM in a blind test set up to be fair. Both results are published.

## What it does

- Finds the documents inside a packet and sets blank pages aside.
- Reads seven kinds of facts: conditions, medicines, allergies, procedures, vaccines, lab results, vital signs.
- Checks whether a page belongs to the packet's patient, and holds back pages that do not.
- Sorts every fact into **accepted** (passed all checks) or **review** (waits for a person).
- Writes two FHIR bundles: `bundle.json` (accepted) and `review_bundle.json` (waiting), and a small SQLite database.

## What it does not do

- **The accepted file holds no conditions, no procedures and no allergies.** All of them wait for a person. In the last full run it held only labs, vaccines and 4 medicines, besides the patient and the documents.
- **Visits and doctors are not read.** The Encounter in the bundle is an empty placeholder.
- **Abbreviations and misspellings are not understood:** 0 of 14 common abbreviations (such as HTN) and 0 of 3 misspellings were found.
- **No allergy reactions, addresses, phone numbers or record numbers** are written as facts.

Proof: `docs/final_audit.md`, parts A3 to A5.

## How it works

| Stage | What happens |
|---|---|
| 1. Split | **Tesseract OCR runs on every page**, also on pages that have their own text. A trained model finds where each document starts and its type |
| 2. Read | The PDF's own text where there is some, the OCR text otherwise |
| 3. Extract | Written rules find the facts. medspaCy marks negated, family and past facts |
| 4. Code | Names are matched to code lists (SNOMED CT, LOINC, RxNorm, CVX) that you download yourself |
| 5. FHIR | Facts become FHIR resources that point back to page and words |
| 6. Store | One SQLite database for each packet |
| 7. Review | A list for a person: what waits, and why |

Between stages 4 and 5 the patient of each page is checked.

**"Second reading agreed"** is a mark on labs from scanned pages. It means **Tesseract read the same line twice**, not that a second program agreed. It does not check the test name. Scanned labs are never accepted, whatever the mark says.

Two extra readers are in the code, **both experimental and off by default**: a language model (LLM) and RapidOCR. See below.

## Blind tests

Two packets the pipeline had never seen, each run **once**, with the pass rule written down first. The project owner prepared both, says that the records are synthetic, and ran the tests. "Found" is the share of the facts in the answer key that was found. "Precision" is the share of the listed facts that match the key. A fact matches by kind and name, and by the number for labs and vital signs. **Dates and units were not scored.**

### Test 1: our rules against an LLM (1 packet, 32 pages, 195 facts)

| | Found | Precision |
|---|---|---|
| Our rules | 38.5% | 46.3% |
| LLM (`claude-sonnet-5`) | **85.1%** | **65.9%** |

**Our rules lost clearly.**
- They found 42 of 101 labs, 13 of 52 vital signs, 4 of 14 conditions and **0 of 9 procedures**.
- They did better on medicines (11 of 13) and vaccines (4 of 4).
- Our FHIR output had 4 validator errors, all from one blood pressure with a single number. Fixed afterwards.
- One LLM reply could not be read, so that page counted as no facts for the LLM.
- A fault in our test program left the LLM's vaccines out. Counted properly, its precision is 65.6%.
- **The patient's profile was pasted into a planning chat with Claude after the rules were frozen.** Nothing in the code or the scoring was changed after that.

### Test 2: rules and LLM together (1 packet, 12 pages, 94 facts)

| | Found | Precision |
|---|---|---|
| Our rules | 40.4% | 66.7% |
| **Rules and LLM together** | **54.3%** | **81.0%** |
| LLM alone | 54.3% | 78.5% |

- **The main mark was MISSED:** at least 75% found was required.
- The other marks were met, among them 0 validator errors, 0 accepted facts from another patient's pages and 0 LLM facts accepted.
- There were **only 2 different accepted facts**. Their names were right, but **one of them, a vaccine, has the wrong date** (seen after the test; dates were not scored). Two facts prove very little.
- Together they found no more than the LLM alone.
- **Scanned pages were the weak point** (looked at after the test): on the pages that were not scanned the combined version found 46 of 56 facts, on the scanned document 5 of 38. Tesseract read none of the 20 numbers in its two ruled tables.
- The documents and the answer key were written with Gemini and checked by the owner, partly with ChatGPT.

**So the LLM reader stays experimental and off by default.** Two packets are too few to predict a third: the LLM alone found 85.1% on one and 54.3% on the other.

### An older blind check (6 packets, 247 pages, an earlier version)

- 26 of 70 documents were split exactly right (44 of 64 document starts found).
- Medicines: 96.9% found on the practice packets, but **55.2%** on the blind ones. Those rules had been adjusted while looking at the practice packets.

## Results on practice packets (NOT blind)

**The rules were tuned on these packets. Do not expect these figures on new documents.** "Dev" is 6 packets built from outside synthetic documents. "Own clean" is 13 packets in our own layouts, which the page model was trained on. F1 joins found and precision in one number.

| Kind | Dev: ours | Dev: simple baseline | Own clean: ours | Own clean: simple baseline |
|---|---|---|---|---|
| condition | 64.2% | 0.8% | 42.4% | 39.3% |
| medicine | 93.7% | 6.7% | 62.0% | 13.8% |
| allergy | **15.0%** | 1.6% | 46.2% | 6.8% |
| procedure | 66.2% | 2.4% | **44.1%** | **48.8%** |
| vaccine | 55.4% | 6.1% | 95.8% | 28.0% |
| lab | 54.4% | 0.0% | 91.9% | 79.4% |
| vital sign | 52.5% | 43.5% | **65.8%** | **77.2%** |

All kinds together: found 57.4% on dev (baseline 4.6%) and 94.5% on own clean (baseline 71.9%). **On own clean the simple baseline beats us on procedures and vital signs.**

Other weak results:
- **Page type:** right on 33 of 217 dev pages (15.2%). The model knows 7 types and has no "other" answer.
- **Document starts, dev:** 66.7% found, 78.7% precision; 29 of 78 documents split exactly right.
- **LOINC codes:** only 231 of 6,478 own clean labs (3.6%) got one, and 31 of the 3,809 accepted labs.
- **Patient check:** on 1,216 of 1,991 checked pages no identity could be read. On the faxed packets 10 pages of the right patient were held back, with 139 facts.
- **Merging repeated facts:** 1.15% wrong pairs on the faxed packets, over our limit of 1%.

## How far to trust "accepted"

**In the two blind tests, "right" means right by name and number; dates and units were not checked.** That is also true for the 24 of 24. For the practice labs, "right" means name, number, unit and date; a lab without a date is not counted as wrong.

| Measured on | Accepted facts that are right |
|---|---|
| Practice packets, labs only: dev | 102 of 103 |
| Practice packets, labs only: own clean | 3,803 of 3,809 |
| Practice packets, labs only: with another patient's pages mixed in | 3,773 of 3,874 (**95 of the wrong ones belong to another patient**) |
| One other practice chart, labs only | **3 of 10** |
| Blind test 1, all kinds | 14 of 24 by the answer key; 24 of 24 by name and number after the owner looked at the other 10 on their pages (not blind; dates and units not checked) |
| Blind test 2, all kinds | 2 of 2 by name and number after the owner's check (dates and units not checked); **one of the two has a wrong date** |

Few facts are accepted on new documents: 24 in test 1 and 2 in test 2. Almost everything waits for a person.

## The two experimental readers

### LLM reader (off by default, paid)

What it reads is never accepted automatically. Its results are in the blind tests above. In an earlier comparison on one practice packet and 20 practice notes the LLM lost to our methods under the rule set before the test (`docs/compare_llm_results.md`). Those were data our methods had been tuned or chosen on, so that does not show our methods are better.

### RapidOCR for tables on scanned pages (off by default)

Tesseract loses most cells of a scanned table with ruled lines. On one practice packet, 4 of 65 labs were found. We tried RapidOCR as a second reader for lab and vital sign rows. It was our third try at this problem, on practice data, not blind. The marks were fixed before the code was written; **two were missed, so it is off.**

| Mark | Needed | Result | |
|---|---|---|---|
| R1. Labs found on that packet | at least 40 of 65 | 58 of 65 (4 without it) | met |
| R2. Bad added rows, dev | at most 5% | 0 of 242 | met |
| R2. Bad added rows, own clean | at most 5% | no scanned page there, no row added | met, nothing to judge |
| R2. Bad added rows, fax | at most 12.96%, the share without it | 42 of 1,129 (3.72%) | met |
| R3. Everything else unchanged | 0 differences | 1 of 1,811 dev facts changed place in the FHIR file; 0 on the other four sets | **MISSED** |
| R4. Drawn test tables, values right | at least 90% | 195 of 240 (81.2%; 54 without it) | **MISSED** |
| R4. Drawn test tables, wrong values | no more than without it | 4 against 3 | **MISSED** |
| R5. Dark bars that are no table | 0 rows added | 0 rows | met |

- On faxed drawn tables it got only 28 of 60 values right.
- It drops the spaces in test names. The marks compare names without spaces; with spaces counted, 137 of the 242 dev rows would be bad, and most would get no code.
- It uses about 616 MB of memory and 9 seconds a page.

To try it: `set CHANGE9_RAPID=1` before the run command. Its rows always wait for a person. Details: `docs/phase4_rapid_rows_design.md`.

## Known limits

- **It misses many facts on new layouts:** 59.6% to 61.5% missed by the rules in the two blind tests, 45.7% with the LLM in test 2.
- **Another patient's page can get through** when its name, birth date or number cannot be read: 95 accepted facts in the practice packets made for this test. A page of another patient with the same birth date can also be taken for the patient's own.
- **Sentences:** most facts written in running text are missed. The rules found 19.3% of the problems in 96 practice notes.
- **Dates:** 6,021 of 7,742 accepted results in the practice runs have no date. **A date can also be wrong, even on an accepted fact:** when one sentence gives two dates, the wrong one can be taken.
- **"0 validator errors" means the FHIR form is right, not that the facts are right.** Unit codes were not confirmed: the online lookup was off, which gave 35,193 "could not check" warnings.
- **Confidence values** are fixed numbers for each rule, not measured chances.

## What it was tested on

- **Synthetic packets:** pages made from [Synthea](https://github.com/synthetichealth/synthea) patients, outside synthetic documents, and one practice chart supplied from outside. The chart is used only to check that nothing breaks.
- **96 practice notes that are not clearly synthetic.** They are transcription-style notes whose source and terms were not written down in the project. They were used to test reading of sentences, and **20 of them were sent to the LLM** (a paid outside service). None of their text is in this repository. The pipeline should not have been tested this way without knowing the source, so we state it here.
- **Blind test 1:** the documents and the answer key were written with an AI assistant, one document by Claude, and the LLM tested is Claude too. A mistake in a key counts against every method.
- **Blind test 2:** the documents and the answer key were written with Gemini and checked by the owner, partly with ChatGPT.
- **Blind test figures** come from the owner's runs. The packet of test 2 is now in `sample/`; its answer key and the packet of test 1 are not published, so nobody else can check the scores yet.

## How it was built

The code was written with Claude Code. The owner set the goals and pass marks, prepared the blind tests, checked the results by hand and made the decisions.

## Run it

These steps were tested on 30 December 2026 in a new, empty folder with new Python environments, on Windows 11, on the same laptop the project was built on. Another computer or system has not been tried.

### What you get at each step

| You have done | What works on the sample |
|---|---|
| Steps 1 to 3 (free, about 5 minutes) | Page text and OCR, documents and their types, the patient check, a FHIR file with the patient and the documents, the database. **No medical facts** |
| Also step 4 (free account and licences, about 1 GB) | **All facts with their codes.** 97 facts on the sample, 2 of them accepted without step 5 |
| Also step 5 (free) | Negated, family and past facts are marked. 97 facts, 3 accepted |
| Also step 6 (free, needs 3 GB of free memory) | The FHIR files are checked by the official validator |

**Without the code tables no fact is found at all**, also not with `--llm`: the rules need the unit and name lists before they read anything.

### Steps

**1. Install Python 3.11 and [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki)** (tested with 5.4.0). Tesseract must be in `C:\Program Files\Tesseract-OCR`; this place is fixed in the code.

**2. Copy this repository, open a command window in its folder and install the packages** (about 740 MB):

```
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**3. Run the sample.** The output folder must be outside the repository:

```
.venv\Scripts\python.exe src\run.py sample\sample_packet.pdf --out ..\sample_out
```

Without steps 4 and 6 this ends with messages that are **expected**:
- `2 stage failures`, `stage 3 find facts: FileNotFoundError` and `stage 4 assign codes: FileNotFoundError`: the code tables are missing.
- `validation NOT RUN` and `bundles valid: 0 of 1`: the validator is missing. To leave it out, add `--no-validate`.

**4. Build the code tables.** They may not be shared here, so you need your own download:
- Make a free account at [OHDSI Athena](https://athena.ohdsi.org) and accept the licences. Download SNOMED, LOINC, RxNorm, CVX, UCUM and ICD10CM.
- Unpack it into `..\fhir_data\reference\athena`: a new folder `fhir_data` **next to** this repository, never inside it (`CONCEPT.csv` must be directly in `athena`). The tools refuse to write licensed tables into the repository. To use another place, change `paths.json`.
- Run these four commands (about one minute in all):

```
.venv\Scripts\python.exe tools\build_ucum_table.py --athena ..\fhir_data\reference\athena --out ..\fhir_data\reference\athena_tables\ucum_units.json
.venv\Scripts\python.exe tools\build_name_lists.py
.venv\Scripts\python.exe tools\build_unitless_labs.py
.venv\Scripts\python.exe tools\build_code_index.py
```

**5. Install medspaCy in its own environment** (it needs older versions of some packages):

```
py -3.11 -m venv ..\fhir_data\envs\medspacy_trial
..\fhir_data\envs\medspacy_trial\Scripts\python.exe -m pip install medspacy==1.3.1 spacy==3.7.6
```

Without it nothing is marked as negated, and conditions, procedures, allergies and vaccines all wait for a person.

**6. Get the FHIR validator.** You need Java 17 and about 3 GB of free memory. Save [validator_cli.jar](https://github.com/hapifhir/org.hl7.fhir.core/releases/latest) (about 200 MB) in `..\fhir_data\reference\fhir_validator`. **This step was not tested from a new folder:** the laptop had too little free memory that day. The first run should also need the internet, to fetch the FHIR definitions.

### What to look at

Each packet gets its own folder in the output folder:
- `review_queue.csv`: every fact that waits, and why
- `bundle.json` and `review_bundle.json`: the FHIR files, accepted and waiting
- `documents.json`, `identity.json`, `quarantine.json`: the documents found, the patient check, and pages of another patient
- `run.json`: what failed, if anything did
- `record.db`: the SQLite database

### The sample

`sample/sample_packet.pdf` has 12 pages. **Everyone in it is invented.** It was **blind test 2**. It is public now, so **it can never be used as a blind test again**: a later score on it says nothing about new documents.

With all tables and medspaCy, the pipeline:
- sets page 8 aside, a letter about another patient. That is right.
- finds 5 documents. There are 6: the letter on page 8 is joined to the pharmacy record before it.
- lists 97 facts and accepts 3: one vaccine and normal saline twice.
- **gives that accepted vaccine a wrong date.** The page prints 27 February 2025 for the shingles vaccine; the fact says 11 June 2022, the date of the Tdap vaccine in the same sentence.

### With the LLM (experimental, paid)

Steps 1 to 5 must be done first.

```
.venv\Scripts\python.exe src\run.py PACKET.pdf --out <folder> --llm
```

- **The page texts go to an outside company. Use synthetic records only.**
- It asks for the API key (nothing is shown or saved), shows the expected cost and waits for `yes`.
- It cost $0.28 for 32 pages in test 1 and $0.07 for 11 pages in test 2. It stops before $1.00; change that with `--llm-cap`.
- A fact our rules accept stays accepted, unless the LLM read a different number.
- A page the LLM could not read is shown as FAILED PAGE, never as an empty page.

Without `--llm` nothing is sent anywhere. The last full run, 46 packets with 2,148 pages, took 52 minutes on a laptop with 8 GB of memory.

### Tests

```
.venv\Scripts\python.exe -m pytest tests
```

After steps 1 to 3 this gives 914 passed and 84 skipped, each with a reason. With the code tables, medspaCy and the owner's private folders connected, 1,023 passed and 2 were skipped. Skipped does not mean passed.

## Next steps

See `docs/NEXT_STEPS.md`: RapidOCR on faxed tables, telling whose page it is, visits and doctors, abbreviations.

## Where the numbers come from

| Numbers | File |
|---|---|
| Blind test 1 | `docs/sealed_comparison_results.md` |
| Blind test 2 | `docs/sealed_set2_results.md` |
| Older blind check | `FAILURES.md` (lessons 1 and 2), `results.csv` |
| F1, baseline, page types, codes, dates, what was used and what not | `docs/final_audit.md` |
| Accepted labs, warnings, wrong-patient facts | `docs/run50_check.md` (the last full run, 51, gave the same facts) |
| RapidOCR | `docs/phase4_rapid_rows_design.md` |
| The first LLM comparison and the 20 notes | `docs/compare_llm_results.md`, `docs/compare_llm_rule.md` |
| The 96 practice notes, 19.3% | `docs/stage_plan.md`, `docs/phase4_free_text_comparison.md` |
| What went wrong and what we learned | `FAILURES.md` |

The blind tests used a frozen version of the code. After it, only the RapidOCR switch was added; with the switch off, 22,324 of 22,324 practice facts stayed the same.

Short code marks such as `91df1e4`, and entry numbers such as I46 in the documents, point to the private working history. They do not exist in this repository. A few folder names and test names were replaced for publishing.

## Local web app

A small local page lets you upload a PDF, run the pipeline, and look at the results.

One-time setup:
1. Set up the environment as described above (`.venv` and `requirements.txt`).
2. Install the app's extra package: `.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt`
3. Open `start_app.bat` and set the `FHIR_PATHS` line to the path of your own copy of `paths.json`. The licensed reference data must be downloaded separately.

To run: double-click `start_app.bat`, then click "Try the sample" or upload a PDF.

Uploads and outputs are saved in a `ui_data` folder next to the repo, not inside it.

## Licence

**AGPL-3.0** (`LICENSE`), because the pipeline uses PyMuPDF, which is AGPL-3.0 or commercial. Licences of the libraries, models and data are listed in `NOTICE.md`.
