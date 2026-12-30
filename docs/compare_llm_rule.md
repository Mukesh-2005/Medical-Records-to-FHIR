# Old project's LLM extraction against the current pipeline: decision rule

Committed 2026-12-25, before any script was written and before any API call. Measuring only; nothing under `src/` changes. NOT blind (dev data).

## The rule (owner)

**The LLM wins if its recall over all kinds is at least 15 points higher than ours AND its precision is at most 5 points lower.** One packet (dev `packet #`), one run. No second run whatever the result.

Both figures are the lines "all kinds" and "precision, all kinds" of `tools/ood/score_facts.py`, unchanged, against `gold_facts_v2.json`. Ours is run 49, known when this was written: **recall 66.9% (289 of 432), precision 74.3% (289 of 389)**. So the LLM wins only with **recall at least 81.9% and precision at least 69.3%**.

## What is sent

- Old `stage3_entity_extraction.py`, loaded from its own folder and run as it is: prompt, model `claude-sonnet-5`, `max_tokens` 6,000 then 12,000, chunking, parsing, merging. One change in the client only: no automatic SDK retry, so that no request is paid twice.
- The text our pipeline saved for run 49 (`extract_pages.json`), with the old `--- Page N ---` marker.
- Pages our pipeline quarantined as another patient's (15, 16, 24, 25) and the blank page are not sent. The suspected copy (page 20) is sent, because our pipeline used it.
- **One page is one "document"** (29 pages). The document type in the prompt is the type our pipeline gave that page's document.

**Why one page and not our documents.** The old Stage 3 keeps one copy of an identical string per document. The key counts a fact once per date. With one call per document the LLM could match at most 203 of 432 facts (47.0%), so it could not win whatever it read. With one call per page the most it can match is 368 of 432 (85.2%). Per page gives the LLM the most room; it is still a narrow one (it needs 81.9 of a possible 85.2).

## How a reply becomes facts

- `conditions`, `medications`, `allergies`, `procedures`: the string is the name.
- `labs`: "name: result" split at the first colon, as the old Stage 5 does; value = the leading number, unit = what follows, as written. A blood-pressure pair becomes two facts, as the old Stage 5 does.
- Kinds the old prompt does not have are set by OUR lists, so the LLM is not marked wrong for a category it was never asked for: a lab whose name is a vital-sign name is a vital sign; a medicine or procedure whose name is in our vaccine list is an immunisation.
- Page and date: the old pipeline's own `locate_fact` and `find_document_date`, and its Stage 5 date choice. A fact it cannot locate keeps no page and counts against precision.
- Every fact counts, as ours do whatever their review status. The old Stage 4 and 5 filters are not applied.

## Also reported, and deciding nothing

- Value and details (unit and date) right, per kind.
- How many of the LLM's facts are not printed, word for word, on their page, and the score without them.
- A distinct-fact figure for both sides: each name (with value and unit) counted once in the packet, whatever its page or date. It shows what each side can find, apart from the counting of repeats.

## Limits

One packet and one run of a model whose output changes between runs. The packet holds 208 procedures of 432 facts, so that kind weighs most. Whatever the result, the pipeline's standing rule is no paid API.

---

# Amendment 1 (owner), committed 2026-12-25 before any API call

**No LLM result had been seen:** no request had been sent to the API. The only replies used were invented ones, to test the tools.

**Why:** the first rule left the LLM a ceiling of 85.2% against a bar of 81.9%, because the key counts a repeated name once per date; and `packet #` is mostly tables. Where this amendment differs from the text above, the amendment holds. There are two tests and **two separate decisions**.

## Test A: `packet #` (tables)

**Deciding score: each distinct fact counted once** (`tools/ood/score_distinct.py`: a fact is its kind and name, and for a lab or vital sign its number; page, date and unit are not looked at). Ours is 75 of 168 = **44.6% recall** and 75 of 99 = **75.8% precision**. **The LLM wins with recall at least 59.6% and precision at least 70.8%.** The old per-date score is still reported and decides nothing. One page per call, as above.

## Test B: sentences

- **Notes:** 20 of the 96 practice notes of `free_text_train/train.jsonl`, drawn by `random.Random(20261225).sample(range(96), 20)`. The blind free-text folder is never opened.
- **Same old prompt and settings.** One note is one document; its type is `unknown` (the old prompt differs only for lab and electrodiagnostic reports). Only the reply's `conditions` are used.
- **Gold:** the `problem` entities; affirmed or negated by cue, as in `free_text_score.py`. Matching: overlap, one to one.
- **Three readers on the same 20 notes:** (1) our rules today; (2) the scispaCy reader as designed (`phase4_item3_model_reader_design.md`): rules plus the DISEASE spans of running sentences that overlap no rule fact, from the output saved by the item 3 simulation; (3) the LLM as the same kind of step: rules plus its conditions that overlap no rule fact.
- **A condition of the reply has no place in the note**, so every place where it is printed word for word (case and line breaks apart) is taken, as a built step would do with its quote check. A condition printed nowhere is dropped by that check; how many, and the precision if they counted as wrong, are reported.
- **The LLM wins if (3) finds at least 10 points more of the affirmed problems than (2), and at least 85% of the LLM's own added facts match a gold problem.** Also reported, deciding nothing: each model's facts alone, and negated problems each model lists that the existing context check leaves as affirmed.
- The LLM reads the whole note; scispaCy, as designed, only running sentences.

## What follows

The two results are separate decisions. If the LLM wins on sentences, it becomes an optional step, off by default, for review only; the owner then decides whether to change the `CLAUDE.md` rule against a paid API.

## Money and order

One total stop of $1.50 covers both tests. The notes run first, then the packet. The running cost is printed after every reply, and the tokens and cost of every note and page are recorded outside the repository. One run of each; no second run whatever the result.
