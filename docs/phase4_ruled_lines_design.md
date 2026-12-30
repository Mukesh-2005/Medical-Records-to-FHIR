# Erase ruled table lines before OCR: design and pass marks (2026-12-25)

One exception to the scope freeze (owner). **One round only.** Committed before any code. If any mark is missed, the switch stays off and there is no second round.

## Why

On dev `packet #`, Tesseract loses most cells of ruled tables: 8 of 63 key values reach the OCR text; with the ruled lines erased, 61 did in a trial (`docs/packet02_labs_diagnosis.md`). The idea and the two line lengths below come from that dev page, so **every dev figure here is not blind**.

## What is built (switch `CHANGE8_RULED`, off until every mark is met)

For a page whose facts are read from OCR (a scanned page), in `read_for_extract` only:

1. The same picture the pipeline reads today (150 dpi grey, enlarged ×2) is searched for a ruled grid.
2. No grid: the saved OCR words are used, unchanged.
3. A grid: its lines are set to white and the picture is read again with the same Tesseract settings (`--psm 4`). Stage 3 and everything after it use that reading for this page. The optional second reading of a scanned lab (J2) uses it too.

**Stage 1 is not touched:** `pages.json`, the documents, blank pages and copies are as before. Pages read from the PDF's own text are not touched. Scanned labs stay review only.

## The grid test (fixed now; all lengths in pixels of the enlarged picture, 300 dpi)

| Step | Value |
|---|---|
| Ink | adaptive mean threshold, block 31, offset 10 |
| Horizontal line | a straight run of at least 80 px (6.8 mm); vertical: at least 60 px (5 mm) |
| Dotted, dashed or broken lines | pieces no thicker than 8 px (for vertical lines also no longer than 24 px) are first joined across gaps of up to 16 px. Letters are taller than that and are not joined |
| Grid | lines that touch each other, spanning at least a quarter of the page width, with horizontal lines at 3 or more heights and vertical lines at 2 or more places |
| Erased | only the lines of a grid, 1 px wider on each side. Underlines, a single rule and a plain box are left |

## Signal, and why it holds at another hospital

The signal is the shape of the ink: straight runs longer than any letter, joined into a grid. It reads no words, names or layouts of any packet. Table borders are straight lines whatever the hospital, the language or the lab system.

**Where it will not help:** tables without vertical rules, tables drawn only with shading, strongly tilted or curved scans, and dots or dashes spaced more than 16 px apart. **Risk:** a letter or minus sign touching a line can lose 1 px of its edge.

**Added while building, before any measurement:** dashed grids are not reliably found (where two dashes cross, the piece is thicker than 8 px and is not joined, so short rows stay under the line length); broken vertical lines with pieces of 25 to 59 px are not joined either. The rule is not widened: it would start joining letters.

## Pass marks (owner), and how each is counted

Comparison: the same code with the switch off and on, starting from the saved Stage 1 OCR of run 49. The second reading is switched off for both (it is a mark only).

| | Mark | Counted as |
|---|---|---|
| M1 | dev `packet #` labs found at least 40 of 65 (4 now) | key rows found by name and page (`score_facts.py`) |
| M2 | of the newly found labs at most 5% have a wrong value | newly found = found with the switch on, not with it off; wrong = the matched fact's number differs from the key |
| M3 | no other fact kind loses more than 1 point found or precision, on dev, own clean and fax | each kind except `lab_result`, per set, switch on minus off, percentage points |
| M4 | no new wrong accepted fact; scanned labs stay review only | every fact accepted with the switch on and not with it off: right if the key confirms kind, name, page (and the number), otherwise looked at on the page image. Accepted labs from scanned pages must be 0 |
| M5 | pages without ruled lines give exactly the same text as before | every page where the grid test finds nothing: the Stage 3 text is compared, byte for byte. Every page where it fires is looked at: **one without a ruled table misses the mark** |
| M6 | drawn ruled tables (owner's seed): at least 90% of values read correctly | `tools/ood/ruled_tables_test.py`, over all styles together (thin, thick, dotted, faxed; reported per style too). Correct = the OCR line of the row holds exactly the drawn value as the first number after the name |
| M7 | on the same drawn tables, no more wrong values than without the fix | wrong = the first number after the name differs from the drawn value; a row with no number is missed, not wrong |

The drawn-table test is committed before the owner gives its seed, and nothing in the fix changes after the seed is given.

## Result (2026-12-25): marks missed, the switch stays off

No second round. The fix was not changed after any measurement. **Dev figures are not blind.** Switch off against on, from the saved Stage 1 OCR of run 49, second reading off.

| Mark | Result |
|---|---|
| M1 | **met**: dev `packet #` labs found 4 -> 61 of 65 |
| M2 | **met**: 1 of 57 newly found labs on `packet #` has a wrong value (1.8%); over all dev 2 of 161 (1.2%) |
| M3 | **MISSED**: medicines found 127 -> 125 of 130 on dev (-1.5 points). No other kind lost more than 1 point. Own clean has no page with a grid, so its text cannot change. Fax not run |
| M4 | **MISSED**: one new accepted fact has a wrong name. With the column line gone, the table's type column joined the medicine's name (the fact was in review before). The other 11 new accepted facts are confirmed by the key. Accepted labs from scans: 0 |
| M5 | **MISSED**: the grid test fires on pages with no ruled table (dark heading bars over plain text) and their text changes. At least 9 of the 59 dev pages where it fired have no table; all 5 pages compared had changed text. The 158 dev pages without a grid have identical text |
| M6, M7 | **not run**: no seed given. The test is committed (`1109a3d`) and has never been run with the OCR engine |

| Dev, all packets | Off | On |
|---|---|---|
| Labs found, of 334 | 149 | 310 |
| Vital signs found, of 147 | 58 | 116 |
| Procedures found, of 910 | 559 | 671 |
| Immunisations found, of 143 | 56 | 68 |
| Conditions found, of 207 | 130 | 138 |
| Medicines found, of 130 | 127 | 125 |
| Accepted facts | 133 | 143 |

**Scanned pages where the grid test fires:** dev 59 of 120, fax 307 of 628, own clean 0 of 51, spliced 0 of 51. On the contact sheets most of the fax pages have no ruled table, so the switch would re-read about half of the fax pages for no reason.

---

# Second try, designed after seeing the first result, not blind (2026-12-25)

The owner approved one second try with a different design. **The first result above stands and is not revised.** Everything here was chosen after seeing it, so no dev figure of this try is blind. Committed before any code of this try. **If any mark is missed, the switch stays off for good and the idea is listed as a next step. No third try.**

## What is built (switch `CHANGE8_ROWS`, off until every mark is met)

It replaces the first try's switch and code (which stay in history at `2bde410`).

1. **The normal page text stays the only text for every fact kind.** Stage 1, Stage 3 and their outputs are as before.
2. For a scanned page with a ruled grid (the same grid test as above, unchanged), the page is read a second time with the lines erased. The **same lab row finder** is run over that reading, with the other pages of its document, so a date in a heading carries as usual.
3. A row is added only if it is a **lab** (not a vital sign, medicine or other kind) **and its value stands inside the box round a grid**. A dark heading bar can make a "grid" of its own; only what stands inside it could be added.
4. **The same lab is not added twice.** "Same" = a normal-reading lab or vital on the same row of the page (the middle heights of the two value words within half a word height) whose value word overlaps it or whose name is equal.
   - same value: nothing is added;
   - a normal-reading **lab** with a different value: the row is added, **both go to review**, and a conflict "two readings of one row" is written;
   - a normal-reading **vital** with a different value: nothing is added (vital signs are not touched).
5. An added row has `text_source` `ocr_lines_erased`; its place is the page number, the quote in the second reading's text (kept in `second_reading_pages.json`) and its box in page pixels at 300 dpi (`value.box`). **It is never accepted.** It gets no "second reading agreed" mark. It takes no part in merging or in other conflicts. The other-patient rules apply to it as to any fact.

**Signal, and why it holds at another hospital:** table borders are straight lines that touch and form a grid; only what stands inside a grid can be added. No words, names or layouts of any packet are used.

## Pass marks (owner), and how each is counted

Comparison: the switch off and on, from the saved Stage 1 OCR of run 49, J2 off in both.

| | Mark | Counted as |
|---|---|---|
| T1 | dev `packet #` labs found at least 40 of 65 | key rows found by name and page, normal and added rows together |
| T2 | added rows that have a wrong value or are not a real lab: at most 5% on dev and on own clean; on fax no higher than today's fax lab rows | an added row is good only if it pairs, one to one, with a key lab on that page with the same name and number that no normal-reading lab or vital has taken. **Everything else counts as bad, also a misread name and a doubled row.** "Today's fax lab rows" = the same count over the normal-reading lab rows of fax |
| T3 | page text, all other fact kinds and all accepted facts exactly the same with the switch off and on: dev, own clean, fax, regression chart | `extract_pages.json` identical; every fact that is not a lab identical; every accepted fact identical (every field but the time of the check) |
| T4 | drawn tables: at least 90% of values correct, and no more wrong values than without the fix | each drawn PDF is run through the whole pipeline; per drawn row, the lab and vital facts whose value word is on that row. Correct = at least one, and all equal the drawn value; wrong = any differs; missed = none. "Without" = the normal-reading facts only |
| T5 | pages with dark heading bars and no table add no lab rows | drawn pages in the same test, some of them faxed |

**T4 changed meaning with the design:** the first try counted the OCR text of a row. This try adds lab rows, so the test counts the lab facts the pipeline gives. Because rows are only added, "no more wrong values" means **no added row may be wrong**.

## Result of the second try (2026-12-25): T2 missed, the switch stays off for good

Designed after seeing the first result, **not blind**. Build `2a4aeb6`. No third try.

| Mark | Result |
|---|---|
| T1 | **met**: dev `packet #` labs found 4 -> 61 of 65 (all dev 149 -> 310 of 334) |
| T2 dev | **MISSED**: 10 of 193 added rows are not good (5.18%, at most 5% allowed). 2 have a wrong value (1.33 read as 443, one row on a page that is in two packets). 8 are real labs with the right value and a misread name (7 are "A1c" read as "Aic"), which the committed count calls bad. Counting only wrong values and rows that are not labs it would be 1.04% |
| T2 own clean | **met with nothing to judge**: no page has a grid, so no row was added |
| T2 fax | **MISSED, however it is counted**: 4 rows added, none is a lab (today's fax lab rows: 645 of 4,978 not good, 12.96%). Three are "Specimen collected" date bars, one is an insurance number in a form box |
| T3 | **met**: page text, every other kind (1,452 dev, 753 own clean, 607 fax, 76 chart) and every accepted fact (133, 3,884, 55, 10) identical on all four sets; no added row was accepted |
| T4, T5 | **not run**: no seed was asked for, since T2 decides it. Three of the four fax rows are the case T5 tests for |

**What is left for a later try (a next step, not planned work):** a filled dark bar still counts as a grid, and its white print, cut up by the erasing, can look like a name with a number and a unit. On dev, where the ruled tables are real, the added rows were right in 183 of 193 cases.
