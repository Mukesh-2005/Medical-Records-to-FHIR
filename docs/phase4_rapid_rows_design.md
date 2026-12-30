# RapidOCR as second reader for numbers in tables on scanned pages: design and marks (2026-12-30)

**The third try at the ruled-table problem, with a different tool. Not blind:** it was designed after the results of the first two tries (`docs/phase4_ruled_lines_design.md`, I176, I177), whose misses stand. **There is no fourth try.** If any mark is missed, the switch stays off for good and the release goes out without it. The owner approved this as the last pipeline change before release; the other ideas are next steps.

This file is committed before any code of this try.

**The two blind tests belong to the frozen version without this change** (`docs/combined_frozen.json`). They are not run again and say nothing about it.

## 1. Does RapidOCR run here? (checked first)

- It starts: rapidocr-onnxruntime 1.4.4, 1.2 s, 100 MB. **Windows blocked nothing.** An older note in `tools/ood/second_reading_p4.py` says it is blocked; that is no longer so.
- Time: 6.1 s a page on average, 10.9 s at most, over the 628 saved fax pages (`stage1_out/rapid_cache`, read on 2026-12-03, the same PC).
- Memory for a whole page: **not measured yet**. With 478 MB free, the trial was stopped by its own watchdog at 373 MB, before the first page was done. It must be measured before the build is judged.

## 2. What is built (switch `CHANGE9_RAPID`, off until every mark is met)

1. **Tesseract's text stays the only page text.** Stage 1, Stage 3 and every fact they give stay as they are.
2. Each page that is read by OCR, stands in a document and is not set aside is read a second time by RapidOCR: 200 dpi, colour, the engine's default settings (those of the saved readings). Pages with their own text are never read by it.
3. It runs in a process of its own, which ends before the next step, so its memory is given back. Under 300 MB of free memory it stops itself. Pages it could not read are reported as a stage failure, never passed over in silence.
4. The **same row finder** as today reads those lines, with the page tilt Tesseract measured. Only **lab and vital rows** are taken.
5. **Only table rows.** RapidOCR gives a box per cell. A row counts only if
   - its number is the first thing in its own box, and that box is not the one its name begins in; and
   - at least 3 such rows of the page have their number boxes in one column (left edge, middle or right edge within one text height); and
   - RapidOCR's own score is at least 0.80 for the box of the number and for the box of the name.
6. **A row already found is not added twice.** Already found = a Tesseract lab or vital whose number stands on the same printed row and overlaps it, or has the same name. The same number: nothing is added. Another number: the row is added, both wait in review, and the conflict "two readings of one row" shows both numbers.
7. **Names are compared without spaces**, because RapidOCR drops them. The name is kept as it was read. A name without its spaces mostly gets no code.
8. **Added rows are never accepted.** They carry `text_source` `ocr_rapid`, the page number, the quote in RapidOCR's own text (kept in `second_reading_pages.json`), the box of the number in pixels at 300 dpi, and RapidOCR's score. The other-patient rules apply to them. They take no part in merging or in any other conflict.

**Signal, and why it holds at another hospital:** the place of printed numbers. Results tables put each number in a cell of its own, one under another, whatever the hospital, the lab system or the kind of table line. No words, names or layouts of any packet are used.

**Added while building, before any measurement:** a vital sign's name of more than one word ("heart rate") is also known without its spaces, or it would be filed as a lab.

**Where it will not help:** tables with fewer than 3 results, results written in sentences, handwriting, and names RapidOCR misreads.

## 3. With `--llm`

- The page text sent to the LLM gets the added rows of that page at its end, one printed row per line, under the line "Table rows of this page, read by a second OCR reader:". The prompt, model and settings do not change. A page without added rows is sent exactly as today.
- An LLM fact with the same page, name (without spaces) and number as an added row is that row: one fact is kept, the added row, marked `llm_agreed`. Every added row stays in review, whether the LLM lists it or not.
- An LLM fact is still kept only if its words are on the page or it is one of the added rows.
- Saved replies fit only pages whose text did not change. For a page with added rows a new reply must be paid for; without one it is shown as a failed page.
- Tested with invented replies only. **No paid call is made, so how well the LLM uses these rows is not measured.**

## 4. Marks (fixed now) and how each is counted

Comparison: the same code with the switch off and on, from the saved Stage 1 OCR of run 51, J2 off in both (it is a mark only).

| | Mark | Counted as |
|---|---|---|
| R1 | dev `packet #` labs found: at least 40 of 65 | key rows found by name and page, Tesseract's and added rows together |
| R2 | bad added rows: at most 5% on dev and on own clean; on fax, no higher than today's fax lab rows | an added row is good only if it takes, one to one, a key lab or vital of its page with the same kind, name and number that no Tesseract row has taken. **Everything else is bad:** a wrong or misread name, a wrong number, no real result, a row given twice. "Today" = the same count over Tesseract's lab rows |
| R3 | everything else exactly the same, on all five sets | `pages.json`, `documents.json`, `extract_pages.json` identical; every Tesseract fact and every held fact identical in every field but the time of the check; no added row accepted. The one difference allowed, because the design asks for it: a Tesseract lab or vital on the other side of "two readings" gets that conflict, and was already waiting |
| R4 | drawn tables: at least 90% of values right, and no more wrong values than without it | as T4 of the second try: thin, thick, dotted and faxed lines, 240 values, the whole pipeline, the owner's seed |
| R5 | drawn pages with dark heading bars and no table: no row added | as T5 of the second try, same seed |

In R1, R2 and "today's" fax figure names are compared without spaces, for both readers alike (owner). The figures with spaces counted are shown beside them, not deciding.

**Known before any run:** own clean, spliced and the regression chart have no page that is read by OCR. No row can be added there, so R2 on own clean can only be "met with nothing to judge". The evidence is dev (114 pages), fax (579 pages) and the drawn pages.

The fax pages use the saved RapidOCR readings, after a few pages have been read again and found equal. Dev is read new.

**Order:** this file; the code with invented tests; the measuring tools; all committed. Then the owner's seed. Nothing in the code changes after the seed or after any measurement.

## 5. Result (2026-12-30): R3 and R4 MISSED. OFF FOR GOOD, no fourth try

Not blind. Code `59ae815`, unchanged after the owner's seed (2015) and after every measurement. Each mark was run once.

| Mark | Result |
|---|---|
| R1 | **met**: dev `packet #` labs found 4 -> 58 of 65 (all dev 149 -> 309 of 334; vital signs 58 -> 115 of 147) |
| R2 dev | **met**: 0 of 242 added rows are bad |
| R2 own clean | **met with nothing to judge**: no page is read by OCR |
| R2 fax | **met**: 42 of 1,129 added rows are bad (3.72%); today's fax lab rows 645 of 4,978 (12.96%). Labs found 4,189 -> 4,952 of 5,782 |
| R3 | **MISSED**: 1 of 1,811 dev facts is not the same. Own clean 0 of 7,231, spliced 0 of 7,450, fax 0 of 5,724, regression chart 0 of 108. Page text, documents and accepted facts are the same everywhere; no added row was accepted |
| R4 | **MISSED**: 195 of 240 drawn values right (81.2%, at least 90% needed; 54 without it), and 4 wrong values against 3 |
| R5 | **met**: 0 rows added on 10 pages with dark bars |

**The R3 difference:** Tesseract read one half of a blood pressure, RapidOCR added the other half, and the FHIR step joined them into one Observation in the review bundle. The Tesseract fact kept its value, unit, date and status; its recorded place in the bundle (`fhir_target`) changed.

**R4 per style, right of 60 (without -> with):** thin 51 -> 58, thick 0 -> 54, dotted 3 -> 55, **faxed 0 -> 28**. Of the 41 rows still missed, RapidOCR had read 21 numbers exactly, but the row was not taken (row finder, name, unit or column rule; not traced further); 14 number cells were read as something else; 6 got no box. The new wrong value is a RapidOCR misreading on a faxed page.

**With names compared with their spaces (not deciding):** 137 of the 242 dev rows and 131 of the 1,129 fax rows would count as bad, because RapidOCR drops spaces. Those names would mostly get no code.

**Cost here:** about 616 MB of memory and 9 seconds a page. Four pages read again were exactly equal to the saved readings.

**With the switch off the pipeline gives what run 51 gave:** 22,324 of 22,324 facts are equal on the five sets (J2 marks left aside, which were off in this comparison). The release goes out without this reader.
