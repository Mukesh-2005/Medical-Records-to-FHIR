# Old project's LLM extraction against the current pipeline: result (run by the owner, 2026-12-25)

Rule: `docs/compare_llm_rule.md` with amendment 1, both committed before any API call. **The LLM lost both tests. No LLM step is built. No rerun.**

## What this result does and does not show (owner)

`packet #` is a dev packet our rules were tuned on, and scispaCy was chosen on the same 96 practice notes. **So this does NOT show that our method is better than the LLM on new documents. It only shows that the LLM did not earn a switch.**

Only the OLD project's prompt was tested (model `claude-sonnet-5`, settings unchanged), on one packet that is not blind and on 20 practice notes, one run each. Another prompt or model was not tried.

**Never compare our newer dev scores with the LLM scores below (owner).** The LLM read the page text saved by run 49. A later change to how pages are read gives our pipeline different text, so the two would not be measuring the same thing. Only our run 49 row belongs beside these LLM figures.

## Test A: `packet #`, distinct facts (deciding)

| | Found (of 168) | Recall | Precision |
|---|---|---|---|
| Ours (run 49) | 75 | 44.6% | 75 of 99 = 75.8% |
| LLM | 71 | 42.3% | 71 of 123 = 57.7% |
| Needed | | at least 59.6% | at least 70.8% |

Lost on both. **The distinct facts found were nearly equal (75 and 71 of 168); precision was not.**

Old per-date score (decides nothing): ours 66.9% recall, 74.3% precision; LLM 29.4% and 66.8%.

**The LLM was better at conditions** (per date: 93.5% found against 73.9%; precision 87.8% against 73.9%). It also found more lab results (10 of 65 against 4). It was far behind on procedures (13.0% against 84.6%): the old prompt asks only for surgical or invasive procedures and has no immunisation category, while procedures are 208 and immunisations 30 of the key's 432 rows.

Of the LLM's facts, those printed word for word on their page only (decides nothing): 33.3% distinct recall, 60.9% precision.

## Test B: problems in the sentences of 20 practice notes (527 affirmed problems)

| | Affirmed problems found | Precision of its own added facts |
|---|---|---|
| Rules today | 63 = 12.0% | 88.6% (all rule facts) |
| scispaCy step | 302 = 57.3% | 295 of 349 = 84.5% |
| LLM step | 218 = 41.4% | 157 of 163 = 96.3% |
| Needed for the LLM | at least 67.3% | at least 85% |

Lost on recall; the precision mark was met. **23 listed conditions are printed nowhere in their note and were dropped by the quote check; counted as wrong, the LLM's own precision would be 84.4%, under the mark.** Negated problems left as affirmed after the context check: LLM 0 of 2 listed, scispaCy 1 of 56.

## Money

$0.42 in all: notes $0.20 (20 notes, 21 requests; per note 2,066 tokens in, 604 out, $0.0102), packet $0.22 (29 pages; per page 1,799 tokens in, 403 out, $0.0076). Per note and per page figures are in `tokens.csv` beside the scores, outside the repository.

**Correction (2026-12-30, FAILURES I192):** the LLM's vaccines were left out of the packet scoring by a fault in our runner. On distinct facts it finds 74 of 168 (44.0%) with 58.7% precision, not 71 (42.3%) with 57.7%. The verdict does not change.
