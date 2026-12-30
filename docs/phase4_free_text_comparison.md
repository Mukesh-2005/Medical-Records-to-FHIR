# Phase 4, free sentences: comparison of four candidates on the PRACTICE notes (owner's order of 2026-12-24). NO pipeline change: nothing under src/ is edited; the candidates run only inside measuring tools.
Data: `<data folder>` (96 practice notes, not blind). `<data folder>` is never opened. No note text and no names in Git or in any report; names go only to private files outside the repository.

## 1. SELECTION RULE (committed BEFORE any candidate is installed, built or run)
A candidate is **eligible** when BOTH hold:
1. **Precision on problems of at least 80%**: found problem mentions that match a gold `problem` entity (one to one, OVERLAP match, as `free_text_score.py`), divided by all problem mentions the candidate predicts, over all 96 notes.
2. **It leaves the 8 GB laptop usable**: the peak working set of the process that runs it is **at most 3 GB**, and the machine's free memory never falls under 400 MB during the run (a run that would cross 400 MB stops itself). The peak is reported for every candidate, eligible or not.
**Among the eligible candidates, the winner is the one with the highest recall on AFFIRMED problems** (gold problems that are not negated by a cue, `cue` mode, one to one OVERLAP match). A difference under 0.5 percentage points is a tie, broken by the lower peak memory. If no candidate is eligible, there is no winner and the numbers are reported as they are.
**Candidates.**
- **A (rule change, run in the measuring tool only):** a name that the lists hold, as a condition or a procedure, is accepted in an ordinary sentence without a cue word, with the existing negation, family and history checks of `mentions.find` unchanged (the tool replaces the condition and procedure cue patterns by patterns that always match; the one-word-under-4-letters, `not a name` and "no known" rules and the two-word minimum for procedures stay).
- **B:** Stanza clinical NER (`mimic` package, `ner` processor `i2b2`): `PROBLEM` is a problem, `TREATMENT` a treatment, `TEST` a test.
- **C:** scispaCy `en_ner_bc5cdr_md`: `DISEASE` is a problem. The model has no treatment label; its `CHEMICAL` label is reported as a treatment ONLY as a stated mapping (drugs are one kind of treatment), never as a recall of treatments in general.
- **D:** A plus the better of B and C. "The better of B and C" is the one with the higher affirmed-problem OVERLAP recall that meets the memory limit (precision is not used for this choice). D's predictions are the union of A's and that model's, with predicted mentions that overlap each other counted once (the longer span kept); D is then measured as a candidate with the same two conditions.
**Reported for each candidate (problems affirmed and negated, treatments), with EXACT match (same span) and OVERLAP match (any overlap) apart:** recall, precision; time per note (mean and median, wall clock, model loading apart); peak memory; wrong facts grouped by cause (what the wrong mention overlaps: a gold test, drug, body location, other type, or nothing; for A also the rule evidence); false facts on our own trap pages (`tools/ood/change2_traps.py`, a dry-run seed that is not 2008 and not a sealed or blind seed; counts only). Negation: B and C give no context, so a negated gold counts as found when its span is found (the context is not assessed); A's context is scored as `free_text_score.py` does.
**Licence and offline:** for B and C the licence of the code and of the model is read from the installed package's own metadata and the maker's documentation and recorded with its source; offline running is shown by running after the download with network access blocked (proxy variables pointing at a closed port, and the libraries' offline settings).
**Environment:** a NEW environment `<data folder>` (not the project `.venv`, not `medspacy_trial`). If Windows blocks a file, the work stops and the message is shown.

## 2. Setup, licences, offline (2026-12-24)
| | B Stanza clinical NER | C scispaCy en_ner_bc5cdr_md |
|---|---|---|
| Environment | `<data folder>` (Python 3.11): stanza 1.15.1, torch 2.16.0+cpu | `<data folder>` (Python 3.11, no torch): spaCy 3.7.5, scispacy 0.6.2 (installed without its `nmslib` dependency, which is only for entity linking), model 0.5.4. The same packages were first installed in `ner_compare` (spaCy 3.7.5 downgraded numpy there to 1.26.4). The project `.venv` was not touched. |
| Code licence | Apache License 2.0 (package metadata; the repository LICENSE says "Licensed under the Apache License, Version 2.0") | spaCy: MIT (package metadata); scispaCy: Apache License 2.0 (the LICENSE file inside the installed package) |
| Model licence | **Not stated**: neither the package metadata, `resources.json`, the two Stanza biomed pages nor the paper's pages say a licence or terms for the `mimic` package or the `i2b2` NER model. They say only that the models were trained on the i2b2-2010 data and pretrained on MIMIC-III notes, both of which are released under data use agreements; the pages say nothing about restrictions that follow from them. Unresolved: not for use beyond this practice comparison until checked. | **CC BY-SA 3.0** (the model's own `meta.json` and package metadata, author Allen Institute for Artificial Intelligence; sources BC5CDR, OntoNotes 5, Common Crawl, GENIA 1.0). Share-alike and attribution apply. |
| Runs offline once downloaded | Yes: the models are files in the environment (`stanza_resources`, `download_method=None`) and the runs were started with the proxy variables pointing at a closed port and `HF_HUB_OFFLINE=1`; the model loaded and processed text. | Yes: the model is an installed package; the runs were started with the proxy variables pointing at a closed port. |
| Windows blocks | None. No file was refused by Windows Application Control; every DLL (torch, thinc, blis) loaded. | None. |
Things that did not go as planned, stated plainly: (1) Stanza's first download failed in the Hugging Face "xet" transport (a CDN request error, not a Windows block); `HF_HUB_DISABLE_XET=1` downloaded the models over plain HTTPS. (2) torch 2.16 refuses the legacy-format checkpoints that stanza 1.15.1 loads with `weights_only=True`; the override variable cannot change that call, so `tools/ood/ner_convert_checkpoints.py` re-saved the 8 files (official stanfordnlp files, loaded once the old way, originals kept as `*.legacy`; the new files pass the safe load). (3) I guessed that torch caused C's memory at load; it did not (1,873 MB in the shared environment, 1,712 to 1,729 MB in the spaCy-only one).
## 3. Results on the 96 practice notes (`tools/ood/ner_compare.py score`, cue mode, one to one matching). Counts only; the words of wrong facts are in a private file outside the repository.
Candidate B has NO accuracy numbers: **it could not be run on this laptop.** First attempt (floor 400 MB): the model load alone brought free memory to 372 MB, peak 941.6 MB at note 1, stopped. Second attempt (measurement floor 250 MB): peak 1,236.6 MB, free memory 103 MB at note 1, stopped; I did not go lower. By the selection rule B is **ineligible** (lowest free memory under 400 MB). The machine had about 1.2 to 1.3 GB free at idle (the desktop programs and Claude Code use the rest).
| | A rule change | C scispaCy | D = A + C | B Stanza |
|---|---|---|---|---|
| **Problems, EXACT match: recall affirmed / negated / both** | 29.2% (737/2,524) / 32.2% (495/1,535) / 30.4% | 44.7% (1,129) / 47.3% (726) / 45.7% | 50.7% (1,279) / 53.9% (828) / 51.9% | n/a |
| **Problems, EXACT: precision** | 56.7% (1,232/2,173) | 63.2% (1,855/2,934) | 59.6% (2,107/3,535) | n/a |
| **Problems, OVERLAP: recall affirmed / negated / both** | **45.8%** (1,156) / 41.0% (630) / 44.0% (1,786/4,059) | **68.7%** (1,735) / 61.3% (941) / 65.9% (2,676) | **73.9%** (1,865) / 68.7% (1,054) / 71.9% (2,919) | n/a |
| **Problems, OVERLAP: precision** | **82.2%** (1,786/2,173) | **91.2%** (2,676/2,934) | **82.6%** (2,919/3,535) | n/a |
| Treatments, EXACT: recall affirmed / negated / both | 7.8% (44/563) / 0% (0/21) / 7.5% | 0.4% (2) / 0% / 0.3% | 8.2% (46) / 0% / 7.9% | n/a |
| Treatments, EXACT: precision | 25.6% (44/172) | 0.3% (2/722) | 5.2% (46/891) | n/a |
| Treatments, OVERLAP: recall affirmed / negated / both | 15.3% (86) / 14.3% (3) / 15.2% (89/584) | 3.0% (17) / 4.8% (1) / 3.1% (18) | 18.1% (102) / 19.0% (4) / 18.2% (106) | n/a |
| Treatments, OVERLAP: precision | 51.7% (89/172) | 2.5% (18/722) | 11.9% (106/891) | n/a |
| Negation context among the overlap-found problems | affirmed 1,144/1,156 right; negated 485/630 right | not assessed (no context given; a negated gold counts as found when its span is found) | assessed only for mentions that come from A (affirmed 998/1,008, negated 441/578) | n/a |
| Time per note (mean / median, loading apart) | 0.01 s / 0.01 s (load 0.2 s) | 0.08 s / 0.07 s (load 8.3 s) | 0.09 s / 0.07 s | not measured |
| Peak memory (lowest machine free) | 65.4 MB (1,337 MB) | 1,729.1 MB (432.0 MB; one earlier attempt stopped at 389 MB free, peak 1,712 MB) | 1,794.5 MB (the SUM of the two peaks, an upper bound) | 941.6 MB at note 1 (stopped at 372 MB free); 1,236.6 MB with floor 250 (stopped at 103 MB free) |
| Eligible by the rule | yes (82.2% >= 80%, memory ok) | yes (91.2%, 1,729 MB <= 3,072, free 432 MB >= 400) | yes (82.6%, 1,794.5 MB, free 432 MB) | **no** (free memory under 400 MB; no accuracy run) |
**Winner by the committed rule: D** (affirmed-problem overlap recall 73.9%; C 68.7%; A 45.8%). Treatments are not part of the rule: C's CHEMICAL label is a drug label (3.1% treatment recall with 458 of its 704 wrong treatment facts on gold drugs).
**Wrong facts by cause (overlap match; "overlaps no gold entity" can include a right mention the annotators did not mark, so it is not all error):**
- **A problems:** 297 overlap no gold entity (all with the cue-free evidence), 39 a gold test, 18 a gold treatment, 17 a gold lab value, 9 a gold drug, 6 a gold problem that another mention already matched, 1 a negation. **A treatments:** 61 a gold test, 13 no gold entity, 6 a drug, 2 a problem, 1 a body location.
- **C problems:** 134 no gold entity, 51 a gold treatment, 35 a gold test, 18 a gold drug, 9 a matched gold problem, 8 a body location, 2 a lab value, 1 a temporal. **C treatments:** 458 a gold drug, 119 a gold test, 60 no gold entity, 27 a gold problem, 14 a route, 12 a frequency, 4 a lab value, 4 a dosage, 2 a strength, 2 a negation.
- **D problems:** 418 no gold entity (297 with A's evidence, 121 C's), 70 a gold test, 58 a gold treatment, 23 a matched gold problem, 19 a lab value, 18 a drug, 8 a body location. **D treatments:** 464 a gold drug, 178 a gold test, 73 no gold entity, 29 a gold problem, 14 a route, 12 a frequency, others smaller.
**False facts on our own trap pages** (`change2_traps`, 840 pages, dry-run seed 20261223, not 2008; none of these pages is a record of a patient):
| | A | C | D (union per page) |
|---|---|---|---|
| trap families where no mention is right (720 pages) | 716 pages with a fact, 1,298 facts | 373 pages, 521 facts | 720 pages, 1,322 facts |
| negation or family lines (60 pages; A counts affirmed facts only, C every mention) | 0 pages, 0 facts | 23 pages, 24 mentions | 23 pages, 24 |
| invoice-line family (60 pages; today's rule already makes facts here) | 59 pages, 59 facts | 18 pages, 19 | 60 pages, 61 |
Limits: 96 notes from one source, practice data, one run each; the trap pages are my invention; A is a measuring-tool variant of the reader, not a pipeline change; B has no accuracy numbers.
## 4. D1 hand sheet: the PDF file of each row (`<data folder>`, column `pdf_file`; row numbers are data rows 1 to 23)
| Rows | Set | Packet | PDF |
|---|---|---|---|
| 1 to 4 | own clean + spliced | 507987 / 8015c4 | `<data folder>` and `<data folder>` |
| 5 to 9 | own clean + spliced | 74a786 / 1bc7ba | `<data folder>` and `<data folder>` |
| 10 | fax | 2a2420 | `<data folder>` |
| 11 | fax | 4e6d15 | `<data folder>` |
| 12 to 15 | fax | 8ab2c4 | `<data folder>` |
| 16 to 22 | fax | cdc4f2 | `<data folder>` |
| 23 | fax | cf7cc9 | `<data folder>` |
