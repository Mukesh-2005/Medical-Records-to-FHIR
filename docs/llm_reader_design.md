# Design: the LLM reads the facts, our pipeline does everything else

Written 2026-12-30. **Approved by the owner on 2026-12-30 with three changes (section 13), committed before anything was built. Where section 13 differs from the text above it, section 13 holds.** Why: the sealed comparison (`docs/sealed_comparison_results.md`). Built and tested by **5 January 2027**, or it becomes a next step.

**What is blind and what is not.** Figures on dev `packet #` and on the first sealed set are **NOT BLIND** and must always say so. The only blind test of the combined version is the second sealed set (section 9).

## 1. Switching it on

- `src/run.py ... --llm` turns the LLM reader on. **A key that happens to be set never turns it on**, so nothing is paid by accident.
- **Without `--llm`, or without a key, the rules read the facts as today.** With `--llm` and no key, the screen and `run.json` say "read by the rules: no key".
- The key is handled as in the sealed tool: typed hidden or from the window, spaces removed, checked with a free call, never printed or saved.
- Page text goes to an outside company. **Invented or synthetic records only**, as the project rule already says.

## 2. The steps

| Step | Who | Change |
|---|---|---|
| Read pages (OCR), split into documents | pipeline | none |
| Whose page is it | pipeline | its verdict is now worked out **before** the LLM is asked |
| Read the facts | **LLM**, plus our rules (section 4) | new |
| Find each fact's place on the page | pipeline | new (section 3) |
| Quote check, negated/family/history marks, codes, condition status | pipeline | none |
| Quarantine, review, conflicts and merging, FHIR, database | pipeline | one new review reason, one new Provenance agent |

- **Not sent:** blank pages and pages already held as another patient's. Pages in doubt are sent, and their facts carry the doubt as today.
- **Same model, prompt and page-by-page sending as both comparisons** (`claude-sonnet-5`), so saved replies fit exactly. The prompt is copied into `src/` as a data file with its fingerprint. It holds none of the 96 forbidden strings. The old project was developed on the regression chart, so a the regression chart figure is a regression check only.
- **Dates:** the prompt gives none. The date comes from our own date rules at the fact's place on the page; with no clear date the fact stays undated.
- **A name that itself says "no" or "family"** ("No fever", "Mother: diabetes") is stored without those words and marked negated or family. The existing context check still runs on every quote.

## 3. A fact whose words are not on its page

The LLM often tidies the wording ("Fever (resolved)"), so a word-for-word test alone would throw away right facts. Every fact goes down this ladder:

| Case | What happens |
|---|---|
| 1. Name and number together on one line | kept; the quote is that place |
| 2. All its words and its number are on the page, but not together | **kept and marked** "words not together on the page"; the quote covers the name |
| 3. A word or the number is not on the page | **dropped** into `rejected_facts.json` with the reason, and counted on the screen |
| 4. A "lab" whose result is an order state ("completed", "pending", "not provided") | **dropped** the same way: no result is printed |

Added words the ladder may ignore: a status in brackets at the end. "BP: 128/82" may be read as systolic and diastolic.

*Signal:* the page's own words. It holds at another hospital because it asks only whether the page prints what the LLM says.

Measured on the saved `packet #` replies (**not blind**; the ladder was designed on them):

| | Rows right | Rows wrong |
|---|---|---|
| Case 1 | 112 | 33 |
| Case 2 | 16 | 9 |
| Case 3 | 2 | 3 |
| Case 4 | 0 | 15 |

Distinct facts: precision 57.7% -> 67.3%, found 42.3% -> 41.7% (one right fact lost). Word-for-word only would have found 33.9%.

## 4. Which of our rules' facts stay

1. **Vaccines: always from our rules.** A medicine or procedure of the LLM that is in our vaccine list becomes a vaccine; if our rules have it too, they are joined, else it waits in review.
2. **Facts our rules accept today stay accepted** (most are labs from pages with real text). Without this, switching the LLM on would empty the accepted record. **This goes one step beyond the request; see section 11, decision 1.**
3. **Every other rule fact is taken out of the record** and kept in `rules_only.json`, with its count in `run.json`. Nothing disappears silently.

Measured on `packet #` (**not blind**):

| | Found | Precision |
|---|---|---|
| Rules today | 44.6% | 75.8% |
| LLM as it was | 42.3% | 57.7% |
| **This design** (LLM after the ladder, vaccines, accepted rule facts) | **44.0%** | **67.9%** |
| This design plus every other rule fact | 55.4% | 61.6% |

The last row finds more, but it adds the rules' weak facts, and on the sealed set only 46.3% of the rules' facts were right. So they stay out.

## 5. How double facts are joined

1. **On one page:** same kind, same name (as the scorer and `policy.py` compare names), same number, or quotes that overlap with the same number -> **one fact**. Our rule fact is the one kept, because it has unit, date and place already; it gets the mark "the LLM found it too".
2. **If the LLM and an accepted rule fact give different numbers for the same quoted line** -> both go to review as a conflict.
3. **On different pages:** the existing merging rules decide (same thing, same value, same date). Nothing new.
4. **Agreement is shown to the reviewer, never used to accept.** On `packet #` all 52 distinct facts that both readers listed were right (**not blind**, one packet), so it is a good sorting order for the review list.

## 6. Review

- **No LLM fact is ever accepted automatically.** This is a rule of its own in the review step, not a side effect of a low confidence figure. An LLM fact joined to an accepted rule fact changes nothing about why that fact was accepted.
- Every LLM fact shows: page, quote, "read by the LLM", model, prompt fingerprint, and any mark from section 3.
- FHIR: these facts are only in the review bundle, with a Provenance agent for the model.

## 7. A reply that cannot be read

1. The page is asked **once more** (a cut-off reply already gets a larger limit, as today).
2. If that fails too, the page is a **FAILED PAGE**: on the screen, in `run.json`, and as a first row in `review_queue.csv` ("page N: the LLM's reply could not be read; read this page by hand"). The run ends with an error code.
3. **It is never shown as an empty page.** The rules' facts of that page go to review, marked "read by the rules: the LLM failed".
4. A page not asked because the cost cap was reached, or because the service was down, is a failed page too.
5. A readable reply without facts is different: "read, no facts found".

## 8. Money, and building for free

- **Cost per page:** $0.0088 on the sealed set, $0.0076 on `packet #`. About $0.12 for 14 pages and $0.28 for 32.
- **Cost cap:** $1.00 per run by default (`--llm-cap`), $0.50 for the second sealed set. The next request is not sent if it could pass the cap.
- The estimate is shown, and the first paid call waits for `yes`.
- **Saved replies** are kept beside the run, outside the repository, and are never paid twice.
- **Building costs $0:** `--llm-saved <folder>` uses saved replies only and never calls the API. Claude tests with the 29 saved `packet #` replies and with invented ones. Claude never makes a paid call.

## 9. The second sealed set (about 14 pages, 60 to 80 facts, a new patient)

**Folder:** `..\fhir_data\sealed\sealed_test\set_2`; results in `set_2_results` beside it. The first set and its results are not touched.

**What works today, so the set can be made now:**

```
scripts\sealed.cmd new   "..\fhir_data\sealed\sealed_test\set_2"
scripts\sealed.cmd join  "..\fhir_data\sealed\sealed_test\set_2"
scripts\sealed.cmd check "..\fhir_data\sealed\sealed_test\set_2"
```

Until the small size is built, `check` ends with NOT READY and lists what is missing for a big set. **"0 format mistakes" is what counts now.**

**What `scripts\sealed.cmd` needs (built with the reader):**
- **A size:** a third word `small`, stored with the lock. Needs then: at least 12 pages, 3 document types, 60 distinct facts, 2 scanned pages, 1 page with a ruled table, 1 page with notes in sentences, 1 page of another patient, **3 vaccines**. The big size is unchanged.
- **`ours`**: the rules only, on the new version. It locks the PDF and the key.
- **`combined`**: the paid step, cap $0.50; estimate, free key check, `yes`, saved replies. It refuses to start without a key.
- **`validate`** for both outputs, and **`score`**, which prints rules only, combined and LLM alone (from the same replies, no extra cost), with the marks beside them.
- The version check accepts the new frozen version. The scoring function of the first test (`decide`) is used unchanged.

**Advice for the set:** at most half of the facts labs and vital signs (they were 78% last time); no document written by Claude; do not describe the patient in any chat that Claude's work is planned in.

**Freeze:** the combined version and the scorer are frozen, with fingerprints in the repository, **before** the set is run. The tools refuse another version. Nothing is changed after the set is seen. It is run once.

**The marks, fixed now:**

| Mark | Must be |
|---|---|
| S1 facts found, combined | at least 75% |
| S2 precision, combined | at least 60% |
| S3 combined against rules only, by the committed rule | "better" |
| S4 vaccines found, combined | not fewer than rules only |
| S5 facts accepted from another patient's pages | 0 |
| S6 LLM facts accepted automatically | 0 |
| S7 facts whose quote is not at its place on the page | 0 |
| S8 pages with an unreadable reply | every one shown as a failed page |
| S9 validator errors, combined output | 0 |
| S10 cost | at most $0.50 |

S1 and S2 are about 10 and 6 points under the LLM's first sealed score, because on 60 to 80 facts one fact is already more than one point. **All met:** the LLM reader is the recommended option. **Any missed:** it stays in the code as "experimental", the miss is reported, and there is no second run. If the run stops at the cap or the service fails, it may be continued from the saved replies; once a score is shown, never again.

## 10. The marks for building (NOT BLIND), checked before the freeze

| Mark | Must be |
|---|---|
| B1 without `--llm`: facts, status, review and FHIR | the same as run 50 on all five sets, except the validator fix below |
| B2 saved `packet #` replies that fit | 29 of 29, no call to the API |
| B3 `packet #`, distinct facts | found at least 43%, precision at least 65% (the simulation gave 44.0% and 67.9%) |
| B4 LLM facts accepted; LLM facts outside quarantine from a held page | 0; 0 |
| B5 facts whose quote is not at its place | 0 |
| B6 rule facts accepted today that are lost without a conflict | 0 |
| B7 invented cases: unreadable, cut off, empty, strange, refused, cap reached, no key, service down | each shown as section 7 says |
| B8 the key or page text on the screen, in `run.json` or in Git | never |
| B9 validator errors on `packet #` combined and on the invented packet | 0 |

**The 4 validator errors of the sealed run come first.** Their cause is unknown and Claude does not open that folder. The first build step is a small command for the owner that prints only the kind of error and the FHIR field, no values. If the cause is in our code, it is fixed for the general case and tested on an invented packet, in a commit of its own.

**Order:** validator errors; saved replies and placement; joining and review; failed pages; sealed tools; all marks; freeze. One commit each, invented cases first. If a build mark is missed, stop and report.

## 11. Decisions for the owner

1. **Facts our rules accept today stay accepted when the LLM is on (section 4, point 2).** Recommended. The other choice, LLM facts and vaccines only, leaves the accepted record almost empty: on dev today 103 of its 133 accepted facts are labs from our rules.
2. **The marks S1 to S10 and B1 to B9**, as written.

## 12. Known limits (as first written)

- The effect of point 2 cannot be measured for free: `packet #` has only accepted vaccines, and no other dev packet has saved replies.
- A page the patient check wrongly lets through is read by the LLM too (I179, I184). Its facts wait in review.
- The LLM can give another answer to the same page on another day. Saved replies make one run repeatable, not the next one.
- On the first sealed set the LLM listed 45 conditions for 11 right ones. The ladder does not remove a printed line that is not a condition of the patient, so conditions will need the most review.

## 13. The owner's three changes (2026-12-30), committed before building

**Change 1: accepted facts.**
- A fact our rules accept stays accepted when the LLM is on, **unless the LLM read a different number** for it; then both go to review.
- **New mark S11 for the second set: at least 95% of the accepted facts are right** (distinct facts, combined version, compared with the key by kind, name and number).
- Before the reader is built, the owner counts the same figure on the first sealed set with a command that prints numbers only. **Under 95% there: stop and ask the owner.**

**Change 2: version A or version B.**
- **A:** the design above. **B:** every fact found by either reader is kept; facts that are not already accepted go to review. The placement rule of section 3 and the joining of section 5 are the same in both.
- Both are compared from saved replies, for free, on `packet #` and by the owner on the first sealed set. **NOT BLIND.**
- **B is chosen only if it finds at least 10 points more than A on `packet #` AND loses at most 5 points of precision against A on both sets. Otherwise A.**

**Change 3: the second set is already made, and its mix is not changed to suit us.**
- The advice in section 9 about the mix no longer applies. If labs and vital signs are more than half of the facts, that is printed beside the score.
- The small size therefore blocks only on format mistakes, fewer than 12 pages or fewer than 60 distinct facts. Everything else that is missing is printed as a note. With no vaccine in the key, S4 is reported as "not tested".

**First step (then stop, so that the owner can run them):** the command for the 4 validator errors, the accepted-facts count, the A/B comparison, and the small size for `scripts\sealed.cmd`.

## 14. First step done: A against B on `packet #` (2026-12-30, from saved replies, NOT BLIND)

Tool: `tools/ood/llm_versions.py` (`scripts\sealed.cmd accepted` and `ab` for a finished sealed set). It reads saved replies only and cannot call the API.

| `packet #`, 168 distinct facts | Listed | Right | Found | Precision |
|---|---|---|---|---|
| Rules only | 99 | 75 | 44.6% | 75.8% |
| LLM only | 123 | 71 | 42.3% | 57.7% |
| **A** | 110 | 75 | 44.6% | 68.2% |
| **B** | 151 | 93 | 55.4% | 61.6% |

**B finds 10.7 points more than A but loses 6.6 points of precision, so it misses the second condition: A is chosen**, whatever the first sealed set shows.

A is a little better than the simulation in section 4 (44.0% and 67.9%): each fact is now compared with the page it was really read from. The build marks B3 stay as written.

**Which facts A loses against the rules:** 18 right facts, of which **17 are procedures** (therapy, dental care, screening, assessments, referral, discharge) and 1 is a BMI value. *Cause:* the old prompt asks only for "surgical or invasive interventions" and forbids therapy, visits, evaluations and referrals, while the key counts them as procedures. The prompt is not changed, because the saved replies fit only this prompt. **A gains 19 right facts the rules miss:** 8 conditions, 4 vital signs, 4 labs, 2 procedures, 1 allergy.

## 15. The first sealed set, and what the owner changed (2026-12-30, NOT BLIND). Written before the new measurement

**Results, run by the owner:**

| | Result |
|---|---|
| Facts accepted by the rules, right | **14 of 24 = 58.3%** (vaccines 3 of 5, labs 11 of 19) |
| Of the 10 others | 1 has another number, 9 have a name the key does not have |
| Version A | found 86.7%, precision 67.6% |
| Version B | found 87.2%, precision 52.6% |

**Version A is final.** 58.3% is far under the owner's 95%, so change 1 of section 13 ("accepted facts stay accepted") is **withdrawn**.

**New rule: when the LLM is on, every fact goes to review**, the rules' facts too. The facts that version A keeps are the same as before; only their status changes. Without the LLM nothing changes.

**One exception is measured, called "agreement":** a rule fact is accepted only if the LLM read the same fact and the same number on the same page. It is used only if **at least 95%** of the facts it accepts are right on `packet #` **and** on the first sealed set. Otherwise nothing is accepted automatically.

How it is counted, fixed now:
- *Same fact:* same page, same kind (a lab and a vital sign count as one kind), same name as the frozen scorer compares names, and the same number where there is one. Only LLM facts that pass the placement ladder count.
- **Narrow (this one decides):** the rule fact must also pass every check that accepts it today. The exception then only takes facts away, and no standing rule is broken.
- **Wide (shown beside it):** any affirmed rule fact, whatever sent it to review. It would accept labs read from scans, which a standing decision forbids: both readers use the same page text, so they share its reading errors. It is never used without a new decision of the owner.
- *Right:* as for the 58.3% (distinct facts; kind, name and number).
- **No fact to count on a set means the 95% is not shown there, so the exception is not used.** Known beforehand: on `packet #` the rules accept only 4 vaccines, so the narrow count there can be at most 4.

## 16. Agreement on `packet #`, and what is built (2026-12-30, NOT BLIND)

**Agreement (section 15):**

| `packet #` | Facts it would accept | Right |
|---|---|---|
| **Narrow (decides)** | **0** | nothing to count: the 95% is **not shown** |
| Wide (for information) | 54 | 54 = 100% |

So by the rule fixed in section 15 the exception is **not used**, and nothing is accepted automatically while the LLM is on. The narrow form cannot be shown on `packet #` at all: the rules accept only 4 vaccines there, and the LLM did not read any of those 4 on the same page under the same name. The wide form is not used without a new decision of the owner, because it would accept labs read from scans.

**Built (the parts that do not depend on the agreement):** `src/extractor/llm_reader.py` (asking, saved replies, cap, failed pages), `src/extractor/llm_facts.py` (placing, joining), `llm_prompt.json`; the review rule in `src/s7_review.py`; FHIR for results in words and the model in Provenance; `src/run.py --llm`, `--llm-saved FOLDER`, `--llm-cap`.

- Off by default. A key that happens to be set turns nothing on.
- A rule fact that the LLM read too (same page, name and number) is kept instead of the LLM's copy, because it has unit, date and place. Rule facts that version A leaves out are in `rules_only.json`.
- A 403 or 503 stops the asking; the remaining pages are failed pages. A second start uses the saved replies.

| Build mark | Result |
|---|---|
| B1 without the LLM as run 50, all five sets | **met**: 21,955 facts and all accepted bundles identical; review bundles hold the same entries (the replay writes them in another order) |
| B2 saved replies that fit | **met**: 29 of 29, nothing sent |
| B3 found at least 43%, precision at least 65% | **met**: 44.6% and 68.8% (109 listed, 75 right) |
| B4 LLM facts accepted; facts from a held page | **met**: 0; 0 |
| B5 quotes not at their place | **met**: 0 of 193 |
| B6 accepted rule facts lost | **met**: 0 of 13 mentions (all now in review, by the new rule) |
| B7 invented cases of failure | **met** in tests; two failed pages also in a full run |
| B8 key or page text on the screen, in `run.json` or Git | **met** in tests |
| B9 validator errors | **met**: 0 on `packet #` combined and on the invented record |

**Not tested:** a real paid call. Claude never makes one; the code was run with invented and saved replies only.

**Left, after the owner's answer on the agreement:** the steps of `scripts\sealed.cmd` for the second set (`combined`, `validate`, `score` with the marks), and the freeze. **Mark S11 needs a new decision:** with nothing accepted automatically there is no accepted fact to count, so it can only be reported as "not tested".

## 17. The owner's hand check and the final rules (2026-12-30, NOT BLIND). Written before the code is changed and before the freeze

**Hand check of the 24 accepted facts of the first sealed set:** the scorer matches 14 (58.3%). The owner looked at the other 10 on their pages: **0 are wrong**; the key has another name or no row for them. So **24 of 24 are right after the owner's hand check: not blind, and a small number of facts.** The official scores do not change.

**Agreement on the first sealed set:** narrow 10 facts, 10 right; wide 65 facts, 64 right (98.5%), with 3 more accepted from another patient's pages. The exception is not used, because the decision below replaces it.

**Decision of the owner, replacing "every fact goes to review" (section 15):**
- **A fact our rules accept stays accepted when the LLM is on, unless the LLM read a different number for it** (same page, same name). Then both go to review as a conflict.
- **An LLM fact always goes to review.** So it is never joined into an accepted record either: the same fact on another page, read by the LLM, stays its own record in review.
- On a failed page the LLM read no other number, so an accepted rule fact stays accepted there. This replaces section 7, point 3 for accepted facts. The page is still shown as a failed page.

**Mark S11 for the second set, final wording:** at least 95% of the accepted facts are right.
1. The scorer's count is reported first.
2. The owner then looks at each accepted fact the scorer did not match, on its page (`scripts\sealed.cmd wrong "<folder>" small`), and says how many are wrong.
3. **The hand check decides.** Right means: the page says this fact, with this number, about the packet's patient. That the key lacks it or names it differently does not make it wrong.
4. Both figures are always reported together. With no accepted fact it is "not tested".

*Limit of this mark:* the person who checks by hand also made the key and knows the result.

**Vaccines, corrected:** first sealed set: our rules 4 right of 4 (8 listed), the LLM 0 right of 4 (1 listed); dev `packet #`: our rules 4 of 5 (5 listed), the LLM 3 of 5 (3 listed). So the LLM does read vaccines, but fewer, and **our vaccine rules still help**: they are the only source of the 4 on the sealed set. Their price is precision (4 of the 8 listed there match the key). Nine facts of two packets, not blind. No design change.

## 18. The steps for the second set, and the rehearsal (2026-12-30)

`tools/ood/sealed_set2.py` and the third word `small` of `scripts\sealed.cmd`: `freeze`, `ours`, `combined`, `validate`, `score`, `wrong` (`docs/sealed_set_guide.md` section 8). The freeze is written to `docs/combined_frozen.json`; every later step refuses another version. The scoring function of the first set is used unchanged. The set is refused after a score was shown.

Rehearsed on an invented 12-page set with the real pipeline and the real validator, and an invented LLM service: the other patient's page was not sent, an unreadable page was shown as failed, and all marks were printed. It found one mistake, now fixed: both runs of a set have the same packet id, so validating them together mixed up their results. They are validated one after the other, and `src/run.py` refuses the mix.

After section 17: on `packet #` 13 of 13 accepted mentions stay accepted, no LLM fact is accepted, and none is in the accepted bundle.

## 19. The last checks before the freeze (2026-12-30)

- **Failed pages, agreed by the owner:** a fact our rules accept stays accepted when the LLM fails on its page. The page is still shown as a failed page.
- **One-page paid test (owner):** 1 page sent, $0.012, 0 failed pages. 8 facts read by the LLM, 5 of them also by our rules; 0 LLM facts accepted; the 1 accepted fact is from our rules. Validator: 0 errors.
- **Final full run `pipeline_runs_51`** (LLM off, code `62b45f8`, version `a1a17af050d52934`), compared with run 50 file by file: 46 of 46 packets finished, 0 stage failures, validator 92 files (two per packet) with 0 errors and 138,556 warnings, the same as run 50.

| Set | Packets | Facts | Accepted | Review | Quarantine facts | Differences from run 50 |
|---|---|---|---|---|---|---|
| dev | 6 | 1,666 | 133 | 1,533 | 145 | none |
| own clean | 13 | 7,231 | 3,884 | 3,347 | 0 | none |
| spliced | 13 | 7,370 | 3,943 | 3,427 | 80 | none |
| regression chart | 1 | 103 | 10 | 93 | 5 | none |
| fax | 13 | 5,585 | 55 | 5,530 | 139 | none |

The only things that differ are the processing time, the code version written in the provenance records, and the seconds each page took to read. The full run and the validator were first stopped by the memory guard (less than 1.5 GB free) and then finished; no packet was affected.
