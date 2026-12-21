# Medical-Records-to-FHIR

A research prototype that reads one messy, multi-document hospital PDF (typed pages, scans, fax-style pages, mixed document types, pages of other patients)
and produces a validated **FHIR R4** bundle plus a queryable **SQLite** store. Every fact keeps its **source page and quoted text, a confidence, and a
review status**; anything the pipeline is unsure about goes to a **review queue** instead of being accepted.

> **Not a medical device and not meant for any clinical decision.** This is a portfolio and learning project. The measured results come from **synthetic** records (rendered from
> [Synthea](https://github.com/synthetichealth/synthea) patients and from public synthetic-document sources), plus one externally supplied document used only as a
> regression check and never as a score. No patient data of any kind is included in this repository.

## What is in the repository

- `src/` the pipeline: page reading and splitting, extraction, context (negation, family, past history), coding, identity check, review triage, conflict policy and
  merging, FHIR output, SQLite store (`src/queries.sql` holds the stored queries). `docs/POLICY.md` is the written conflict and merge policy.
- `tests/` the automated tests (`pytest`). `tools/` the page generators, stage runners and the evaluation and scoring tools (`tools/ood`). `scripts/` Windows launchers.
- `docs/` design notes and the stage plan. `FAILURES.md` is the running record of what went wrong and what is still weak; `results.csv` is the table of measured results.
- **No data is included**: no documents, answer keys, terminology files or run folders. Folder locations are set in `paths.json` (placeholders).

The code was developed in a private history. The short code hashes in `results.csv` and `FAILURES.md` (for example `de5f752`) point into that history and
do not exist in this repository's history; they are kept so each number can be tied to a build. Some entries of those two files were left out or redacted
before publication (patient and packet names, folder paths); the entries that carry the numbers below were kept.

## Results (measured, with their limits)

Terms: **found** = the share of answer-key facts the pipeline also produced (the fact's name is right; values, units and dates are scored separately as
"value" and "details"). **Precision** = the share of produced facts that match an answer-key fact; it is a lower bound, because the key is incomplete.
The **sealed set** is 6 packets assembled from public synthetic sources and kept unread while the extractor was built; it was scored once,
on a frozen build (the "Phase 2 build", code `de5f752`).

- **Sealed, original answer key, Phase 2 build: 53.0% found, 73.6% precision (1,346 of 1,828 produced facts).** These are the figures as first recorded.
  Source: `FAILURES.md` entry I93 (line starting "Sealed, all kinds"); `results.csv` line 96.
- **Sealed, fixed answer key, same saved outputs, Phase 2 build: 54.8% found, 75.9% precision (1,388 of 1,828).** This is **not a blind result**: the answer-key
  builder was rewritten after the sealed score, its rules were made while looking at development pages, and it was hand-checked on development pages only
  (40 of 40 rows right, 20 of 20 printed entries found; entry I126). The sealed set has been seen since, so it can no longer serve as a blind test. The
  pipeline did not change between the two scores; only the key did. Source: `FAILURES.md` entry I128; `results.csv` line 133.
- **Keyword baseline** (a simple keyword reader, no layout or context rules), **development set only**: 4.4% found and precision 75 of 1,439 (5.2%) on the
  original key; 4.6% found and 87 of 1,439 (6.0%) on the fixed key. It was never scored on the sealed set (the sealed baseline in the records is a
  page-splitting baseline, a different thing). Source: `FAILURES.md` entries I51 and I127; `results.csv` line 132.
- **Validator, 0 errors, by build** (official HL7 FHIR validator; warnings remain in every run):
  - Phase 2 final build (`de5f752`): **20 of 20 packets valid, 0 errors** (development, own and regression packets; entry I92); the 6 sealed bundles **6 of 6 valid,
    0 errors** (the project owner read the validator log; entry I94).
  - Phase 3 conflict-policy build (replay run 35, code `88a3b7d`; the full real run on `3e0293e` matched it): **46 of 46 packets valid, 0 errors in 92 bundle
    files**; the only issue text is a "no narrative" warning on 80 DetectedIssue resources (entry I121; `results.csv` line 122).
  - Later builds (the date rule, `16f1959`, and everything after it) were **not re-validated** (entry I123). Treat the "0 errors" claim as covering the two builds above only.

## Known limits (read these before using any number above)

Each limit is measured on the sealed set with the fixed key unless it says "dev" (development set). All figures are "not blind" now.

- **Conditions and procedures printed without a SNOMED semantic tag are almost never found: 0.0% (39 key facts) and 4.7% (171 key facts) on sealed.**
  Printed with the tag (for example "(finding)", "(procedure)") the same kinds reach 32.1% (249) and 42.1% (724). Real records rarely print these tags,
  so a real-world rate would look more like the untagged figures. Dev shows the same: 0.0% of 21 and 5.1% of 99. Source: `FAILURES.md` entry I128; `docs/stage_plan.md` (Phase 4 list).
- **Allergies: 1 of 27 found on sealed (3.7%).** Source: entries I93 and I128.
- **Lab and vital dates are often wrong or missing.** Of the labs whose value was read right and that the fixed key dates, 61% to 81% have a wrong or missing date or unit
  (sealed); for vitals it is 42% to 48%. The counts alone cannot say why for vitals, and the "details" figures on sealed fell from 75.3% to 44.8% (labs) and from 54.1% to 40.5%
  (vitals) only because the old key rarely asked about dates. On dev, labs: about 28% (37 of about 133) of value-right labs have a wrong date: no date at all, a date that is not printed on
  the page, or another printed date picked. Source: entries I128 and I129; `docs/stage_plan.md` (Phase 4 list).
- **Wrapped names.** A lab or vital name broken over two lines is read as two different names, so the same result is not recognised as one fact. This is the cause of 18 of the 21 development
  pairs that should have merged but did not; merge recall on dev is 57 of 78 = 73.1% against the 80% line (not met). Source: entry I128; `results.csv` line 132.
- **Sealed condition and procedure recall may be slightly optimistic.** 119 printed entries (99 conditions, 20 procedures) have no row in the fixed sealed key because the date
  read for them matches no source record; those facts are missing from the denominators (up to 119 of 2,531 rows). Source: entry I129.
- **A wrong-patient document that prints no identity cannot be caught.** On the 13 spliced own packets, 6 of the 13 planted foreign documents were caught; the rest print no readable identity on any
  page, and 99 accepted facts stay on those planted pages (94 of them from one lab report). Source: entries I96 and I117 (the Phase 3 gate table; "KNOWN OPEN RISK" in I96). Before the identity check existed, 0 of 22 wrong-patient pages on
  dev were caught (entry I45).
- **The Phase 3 gate was not passed** and stays recorded that way (entry I117): the wrong-patient line (own spliced packets) and the duplicate and blank-page line were missed as first written.
  The conflict policy that was still missing then was built afterwards (entries I118 to I121): seven of its ten marks are met and three missed (P2, P4, P6), and on the fixed
  dev key the merge-recall mark P3 is missed too (entry I128). The gate itself was not re-run.
- **None of the sealed or blind sets is blind any more, and development figures are not expected performance.** Every threshold and rule was tuned with development pages in view.

## Running it

Python 3.11. `pip install -r requirements.txt`, then `python -m pytest tests -q` from the repository folder. Most tests are self-contained; a few skip when the
data folders named in `paths.json` do not exist. The forbidden-names test skips by design (its hash list is empty in this release).

The evaluation tools that rebuild the outside sources expect them under the folder names `benchmark_a` and `source_b` and read two text patterns from the
environment instead of storing them: `OOD_NOTICE_LINES` and `OOD_HEADER_MARKER` (see `tools/ood/assemble_packets.py` and `tools/ood/gold_build.py`). The sealed seed
is never stored anywhere; `tools/ood` reads it from `OOD_SEED` when it is needed. Two files differ from the private history for that reason (`tools/ood/gold_build.py`,
`tools/ood/gold_build_v1.py`, plus the notice patterns in `assemble_packets.py`); `gold_build_v1.py` was frozen byte for byte there, and `FROZEN_SHA` in
`tools/ood/sealed_rescore.py` is the hash of the file as published here.

## Licence

MIT, see `LICENSE`. Third-party material and the terminology licences are described in `NOTICE.md`.
