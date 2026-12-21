# Design: fix the dev answer key (the gold builder). No code yet

## Is there a build-time record of what was on each page?
Partly: yes for pages, no for facts.
- Each packet's `answer_key.json` says exactly which pool document and page every packet page is.
- Nothing records which facts are on a page. Source records are per patient; the dataset's manifest only lists files.
- The dataset has the HTML each PDF was printed from. It keeps a date with its entry, but has no page numbers
  (only 21 of 44 dev documents have one box per page), no link to records, and differs by style.
- So not the HTML. Use the pool PDF's own words and positions: exact text, no OCR, page known.

## What changes
- Only how a date is read and how a printed entry finds its record.
- Unchanged: name search, allergy, title, questionnaire and chart rules, and the own-bundle builder.
- Independence: no import from `src/` (a test checks), no pipeline word lists, merge rules or date rules.

## Rules (each uses layout or the source's own data, never a title or vendor string)
**R1. Lines and blocks from word positions.** A block ends where the gap exceeds the spacing inside an entry.
Holds elsewhere: every digital PDF has positions.

**R2 (fault a). A printed name gets at most one date, the first of:**
1. Same line: nearest date left of the name, else right, with no other record name between.
   Why: side-by-side tables put two dated entries on one line.
2. Same block: a date on a line that starts at the same left edge, above or below the name.
   Why: the lines of one entry sit together and line up.
3. Heading: nearest date above, on a line with no record name, passing only entries with no date of their own.
   Why: a date printed once above a table covers its rows.
Two dates that cannot be told apart: "date unclear", counted, never guessed.

**R3 (faults b, c). Match by date, not by record order.**
A printed entry goes to the record with the same name (and value, if measured) AND the same date.
A record may take several printed copies; it never takes an entry showing a different date.
Why elsewhere: it rests on the source's true date, so a birth or print date read as a heading matches nothing.
Test: reversing the record order gives the identical key.

**R4. No date, or no match.**
- Measurement with no printed date: a row with its value (same line or block) and an empty date.
- Other kinds: a row only if the patient has exactly one record of that name (as now).
- Printed date that no record holds: no row; counted and listed.

## Pass marks (fixed now)
1. Your 19 verdicts: both mentions of every pair land on one record. Not independent.
2. 40 random dev key rows (row and page, seed 1224, without the 19 pairs): you check them against the pages,
   without pipeline output; at least 38 right (name, value, unit and date as printed).
   With 40 rows, 38 right only means "probably 83% to 99%".
3. Own keys rebuilt in a temporary folder are identical; blind keys are your files, which the builder never touches.

**Suggested, your call (not added):** mark 2 cannot see a missing row, which was fault (b).
Add 20 printed entries picked from random pages: at least 19 must have a row.

If a mark is missed: the old key stays, nothing is re-scored, I report and stop.

## Re-scoring (only after the marks pass)
- New key goes in `gold_facts_v2.json`; the old file is never overwritten.
- Phase 2 dev: per-kind extraction table (run 28; it reproduces the recorded figures today),
  keyword baseline (same saved OCR), code accuracy and coverage.
- Phase 3 dev: P2 and P3 (run 36), and false negation or history marks.
- Columns: recorded, old key today, new key. Recorded figures and pass or miss verdicts stay.
  New figures are labelled "fixed key, not blind" and appended to `results.csv`.
- Not re-scored: anything that does not use this key, and the Step 2.5 to 2.6 history figures.

## Sealed (you run it, once)
- One command: build the new key beside the old, then score the existing sealed outputs with both.
- No pipeline, validator or seed. The old key should repeat 53.0% found and 73.6% precision.
- Only after the builder passes and is committed. No later builder change earns a second sealed score.
- Counts only, including empty, unclear and unmatched dates, so a layout the rules cannot read shows up.
  The sealed set uses a style the rules were never tried on.

## Limit
The new date rules will resemble the pipeline's, because both follow how pages are printed.
Only your hand check (mark 2) is independent of that.

## Built (2026-12-20)

The owner approved the design with mark 4 added: 20 printed entries from random dev pages (seed fixed and stated), at least 19 with a
key row. The rules are in `tools/ood/gold_layout.py` and `tools/ood/gold_build.py`; the new key is `gold_facts_v2.json` beside the old
file, which is unchanged.

Where the build differs from the design above (all found on dev pages while building, so the key is **not blind**):

- A date in a column **beside** an entry is read (card layouts put the date level with another line of the entry). A date in another
  column is taken only if the source holds it for that name; otherwise the search goes on.
- A date in brackets right after a name is read first. An ISO date broken after a hyphen at a line end is read.
- On the same line, a date to the left may have other names between (one date followed by a list of names in prose).
- A heading date is accepted only if a source record holds it; otherwise the entry is left undated, not dropped.
- A printed number that is the rounded form of several records' values keeps them all; the date then tells which one.
- Allergy records use their recorded date when they have no onset date.
- A record printed once with a date and once without can give a dated and an undated row (none in today's dev key).

Sheets for marks 2 and 4: `tools/ood/key_sheets.py`. Mark 2: CANT_TELL counts as not right. Mark 4: a drawn name that is not an entry
(CANT_TELL, note "not an entry") is replaced by the next spare; any other CANT_TELL counts as no row. Mark 4 draws only from the
pages whose key comes from source records (packet #'s other documents have a separate key that this change does not touch).

## Known limits of the new key (owner, 2026-12-21: recorded, not fixed)

- **Questionnaire answer text.** One Stress condition row on dev (packet # page 36) comes from a questionnaire answer ("stress level: a little
  bit"). The name filter inherited from the old builder (owner's rule of 2026-12-10) drops only numbered yes/no questions and page titles.
- 27 printed names (16 condition, 11 procedure, all on clinical-timeline pages) have no row because the date read matches no source record.
- 39 rows have no date (27 of them on diagnostic-table pages whose section date was not accepted).
- Allergy rows now carry the record's date (the old key had none for any of the 39); extraction "details" for allergies are judged on it.
- Not blind: the rules were tuned on dev pages; nearly every sampled page belongs to a patient or layout I had seen.
