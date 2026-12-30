# The sealed comparison: our pipeline against the LLM (run once by the owner, recorded 2026-12-30)

**RESULT BY THE COMMITTED RULE: THE LLM IS BETTER.** This test is not run again.

Rule and scorer: `docs/stage_plan.md`, frozen at `f84adba` before the set was built. The run confirmed: same page text for both, PDF and key unchanged since our run started, scorer as frozen. Our side: the pipeline version of run 50. LLM: `claude-sonnet-5` with the old project's prompt. Claude never opened the set; the figures are the output the owner pasted.

1 packet, 32 pages, 195 distinct facts in the key.

| Deciding score | Listed | Right | Found | Precision |
|---|---|---|---|---|
| Our pipeline | 162 | 75 | 38.5% | 46.3% |
| LLM | 252 | 166 | **85.1%** | **65.9%** |

Ours minus LLM: found -46.7 points, precision -19.6 points.

**Another patient's pages (not in the score):** ours listed 10 facts and accepted 0; the LLM listed 16 (it has no accept step). **Cost:** $0.28, $0.0088 a page. **Unreadable LLM replies:** 1 page. **FHIR validator on our output:** 4 errors (cause not known yet; run 50 had 0).

## By kind (decides nothing)

| Kind | In the key | Ours: right / listed | LLM: right / listed |
|---|---|---|---|
| lab | 101 | 42 / 94 | 99 / 128 |
| vital sign | 52 | 13 / 24 | 40 / 51 |
| condition | 14 | 4 / 16 | 11 / 45 |
| medication | 13 | 11 / 17 | 11 / 17 |
| procedure | 9 | 0 / 2 | 3 / 8 |
| immunization | 4 | **4** / 8 | 0 / 0 |
| allergy | 2 | 1 / 1 | 2 / 3 |

**Labs and vital signs are 153 of the 195 facts, so they decide the result.** On the other 42 facts together: ours 20 right of 44 listed (found 47.6%, precision 45.5%), LLM 27 right of 73 (found 64.3%, precision 37.0%).

## The old scoring (decides nothing)

| | Ours: found, precision | LLM: found, precision |
|---|---|---|
| Everything counted | 39.0%, 43.7% | 85.1%, 63.6% |
| Without other patients' pages | 39.0%, 45.0% | 85.1%, 65.9% |
| Without facts marked negated or family | 39.0%, 48.7% | 85.1%, 63.6% |

## What it says about our pipeline

- **It does not hold up on new layouts.** Distinct-fact precision was 75.8% on dev `packet #` and is 46.3% here; labs found 41.6%, vital signs 25.0%, no procedure.
- **The patient check and the accept step held:** no fact from the other patient's pages was accepted.
- **Correction (2026-12-30, FAILURES I192): vaccines.** A fault in our runner had left the LLM's vaccines out of the scoring, so "0 of 4, none listed" was not measured. Counted properly: **the LLM listed 1 vaccine and has 0 of the 4 right; our rules have 4 of 4, with 8 listed.** With it the LLM's precision is 65.6% instead of 65.9%; found stays 85.1%, and the result by the rule does not change. The tables above are as first recorded.

## Limits

- **One packet, one run.** The size of the difference could be different on another packet.
- **The documents and the answer key were written by an assistant.** Mistakes in the key count against both methods.
- **One document was written by Claude**, and the LLM tested is Claude, so it may find that style easier.
- **One LLM reply could not be read.** That page counts as no facts for the LLM.
- **The patient profile was seen in a planning chat after the freeze.** Nothing in the code or the scorer was changed after it.
- **The packet is mostly labs and vital signs** (78% of the facts).
- On dev `packet #` the LLM had not won (I172 and after). Why the two packets differ this much has not been studied.

## Accepted facts, checked by hand (owner, 2026-12-30, NOT BLIND)

24 distinct facts were accepted automatically. The scorer matches 14 of them (58.3%). The owner checked the other 10 on their pages: none is wrong. So **24 of 24 are right after the hand check; a small number of facts**. The scores above do not change.

**Added 2026-12-30:** "right" in this hand check means name and number. Dates and units were not checked.
