# Full run `pipeline_runs_50` (2026-12-25), checked from its files. NOT blind.

Run by the owner on `069879f` with OCR, the second reading and the validator. Checked read-only; nothing was rerun. Compared with run 49 (`pipeline_runs_49_m1`) and the last replays (`p4_bgl_bgl`: dev, own clean, regression chart; `p4_rows/off`: those and fax).

## Did it finish?

- **46 of 46 packets**, 0 stage failures (dev 6, own clean 13, spliced 13, fax 13, regression chart 1).
- **Validator: 92 files** (two bundles per packet), all valid: **0 errors, 138,556 warnings**.
- The memory guard stopped the first packet once (1,039 MB free) and the validator twice (953 MB at the start, then 1,535 MB while running). Each finished when started again; the last start checked all 46 packets.

## Results

| Set | Facts found | Precision, all kinds | Accepted labs right | Other accepted labs |
|---|---|---|---|---|
| Dev (fixed key) | 1,097 of 1,910 (57.4%) | 65.8% | 102 of 103 | 1 wrong date |
| Own clean | 6,016 of 6,368 (94.5%) | 83.2% | 3,803 of 3,809 | 6 not results |
| Regression chart | no fact key | no fact key | 3 of 10 | 5 incomplete names, 1 from a sentence, 1 not a result |
| Fax | no fact key in this layout | - | 0 accepted, by design | - |
| Spliced | no fact key in this layout | - | 3,773 of 3,874 | **95 from another patient's pages**, 6 not results |

Conditions and procedures: dev 689 of 1,117 rows, own clean 150 of 231, as before. "Right" uses the round 7 labels; every accepted lab of run 50 is a fact judged there (same value, date and place). Precision is a lower bound: a true fact missing from the key counts against it.

## Every difference, and its cause

**The page text is identical to run 49 on all 46 packets, and no fact was gained, lost or changed in value.**

| Difference | Cause |
|---|---|
| Dev: 3 pages now blank (`packet #` p12, `packet #` p20, `packet #` p1), 69 documents to 67 | T1 |
| Dev `packet #` p23 now quarantined | T1: with blank p20 gone, p23 joins p22, a wrong-patient page. The key says p23 is another patient's too |
| Dev: document numbers changed on 110 facts | T1: fewer documents |
| `p4_bgl_bgl` against run 50 on dev: the T1 rows above | that replay skips Stage 1; `p4_rows/off` ran Stage 1 and has them |
| Accepted labs moved to review against run 49: dev 4, own clean 45, spliced 49, fax 1,861, chart 2 | the scan rule, B, G and L (none against the last replays) |
| Second-reading mark on 55 dev and 4,978 fax labs, absent in `p4_rows/off` | that replay had the second reading off |
| "Held only by the identity check": dev 25 to 9, own clean 50 to 0, spliced 95 to 45 | the same labs now also have a B, G, L or scan reason; all are still in review |
| FHIR target of 49 more fax facts | they share a merged record with a lab that left the accepted bundle; the merge groups are the same 136 |
| Quarantine files in another order (dev, chart, spliced) | the same facts, listed in another order by the replay |
| Warnings: dev -24, own clean +6, spliced +3, fax -480 | warnings come per resource; moved facts change how many resources the two bundles hold |
| Threshold version, time, memory | new code version; run conditions |

## Fax and spliced against run 49

- **Fax:** accepted labs 1,861 to **0** (1,642 right, 219 not right, all to review). 55 other facts stay accepted. No page of another patient is in this set.
- **Spliced:** accepted labs 3,923 to 3,874; right 96.2% to 97.4%. B, G and L moved 47 not-right labs (4 of them another patient's) and 2 right ones.
- **Wrong-patient pages, spliced: unchanged.** 6 of 13 planted documents and 13 of 25 pages caught, 0 right pages quarantined. **Accepted facts from another patient: 99 to 95. This is still the largest known safety gap**; why they are missed: "Follow-up questions" below (it corrects I143).
- **Wrong-patient pages, dev:** 21 to **22 of 22**, 0 right pages quarantined, 0 facts of those pages accepted.

## What T1 changed (its first full run)

Only dev: blank pages 3 to **6 of 6**, 0 real pages called blank, one more wrong-patient page caught. No fact changed. Own clean, spliced and fax have the same blank pages as before (51, 51, 49), the chart 0. The page 23 catch is a side effect seen on one page; it is not a measured gain.

## Correction

The round 7 record says fax was not replayed with B, G and L. That was true on the day; it was replayed later the same day as the switch-off side of the ruled-lines test (`p4_rows/off`), and run 50 agrees with it. Spliced had not been.

# Follow-up questions (owner, 2026-12-25). Read only, nothing fixed. NOT blind.

## 1. Where the 95 wrong-patient facts come from

| Packet | Planted document | Accepted facts | Why it was missed |
|---|---|---|---|
| 01 | lab report, 4 pages | **94** | birth date printed as `04-OCT-1956` (invented example); number printed as `Chart #: ID 123456789` |
| 04 | nursing note, 1 page | **1** | record number printed as `H-1234567` |
| 02 | radiology report, 2 pages | 0 | both formats: `04-MAR-1956` and `H-1234567` |
| 13 | radiology report, 1 page | 0 | the same |
| 03 | nursing note, 1 page | 0 | `H-1234567` |
| 10 | nursing note, 1 page | 0 | `H-1234567` |
| 09 | discharge summary, 2 pages | 0 | its identity is read, but the packet's own patient could not be settled, so no page was compared; all its facts are in review |

**Documents with no patient name, birth date or record number printed: 0 of 7.** The other patient's name is in the text of all 13 missed pages.

**Correction: I143 said six of these print no identity. That is wrong.** It counted what our reader could read, not what is printed. The reader:
- does not read a birth date written day-MONTH-year with hyphens;
- does not read a record number with a letter and a hyphen, or after "Chart #:";
- finds the name, then drops it, because a name counts only beside a birth date or record number.

Shown on invented lines: with the date written `04 MAR 1956`, the same block is read in full.

**This goes beyond the planted pages.** Of the documents recorded as "no identity": own clean 100 of 150, fax 112 of 201 and dev 14 of 15 have the patient's name in their text. The sentence in our bundles that such pages "print no patient identity" is therefore often untrue; it should say none could be **read**.

## 2. If facts from documents with no identity always went to review

Taken as **what our reader can read today** (the only version the pipeline could apply):

| Set | Wrong-patient facts leaving accepted | Correct accepted facts moved too | Other accepted facts moved |
|---|---|---|---|
| Spliced | **95 of 95** | **2,646 of 3,842 (68.9%)** | 2 of 6 |
| Own clean | none there | **2,656 of 3,878 (68.5%)** | 2 of 6 |
| Fax | none there | 0 of 53 | 0 |
| Dev | none there | 1 of 130 (0 if the running header counts as identity) | 0 |

Taken as **what is really printed**, the rule would move none of the 95: all seven documents print a name.

So the rule works only by holding back about 69% of the correct facts. Reading the two missing formats looks like the better repair: the pages that carry the 95 facts would then have an identity to compare. **That is expected from the rules, not measured.**

## 3. The five most common validator warnings

| Count | Warning | Harmless? |
|---|---|---|
| 49,745 | the resource has no readable text summary (`dom-6`, best practice) | Yes |
| 35,193 | the unit code could not be checked (online lookup is off) | Not an error, but **unchecked**: the validator has not confirmed our unit codes |
| 24,986 | a provenance record has no coded activity | Yes |
| 18,119 | an observation names no performer (best practice) | Mostly: who did the test is missing, not wrong |
| 9,970 | an observation has no date | **Not harmless for clinical use**: 6,021 are in the accepted bundles, which hold undated results |

They make up 138,013 of 138,556. One rare warning matters more than its count: **61 dates in impossible years** (such as 2623; 59 fax, 2 dev). They are misread dates; all are in the review bundles.

## 4. Dev precision, accepted and review apart (fixed key)

| | Facts | Right | Precision |
|---|---|---|---|
| Accepted | 133 | 131 | **98.5%** |
| Review | 1,533 | 966 | **63.0%** |
| All | 1,666 | 1,097 | 65.8% |

Accepted by kind: labs 103 of 103, vaccines 28 of 29, medicines 0 of 1. "Right" here means the name is right; one accepted lab has a wrong date (102 of 103 above). In review, allergies are the weakest (18 of 201), then labs (46 of 111).

**Checked again 2026-12-30** (runs 50 and 51, from their files): all 95 accepted facts on pages of another patient are labs. They stand in the "accepted labs" column rightly.
