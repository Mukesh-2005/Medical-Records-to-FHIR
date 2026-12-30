# Why the lab rows of dev `packet #` are missed (2026-12-25, read only, no fix)

The key holds 65 lab rows: 63 on pages 21 to 23 and 2 on page 29, all scanned pages. We find 4 (run 49), the old LLM prompt 10 (same saved page text).

## Our 61 missed rows

| Cause | Rows |
|---|---|
| Page reading: the number is not in the OCR text at all | 55 |
| Page reading: name and number read, the unit cell lost or garbled; the row reader gives no row without a unit | 5 |
| Page reading: one character of the name misread, so the fact does not match the key's name | 1 |
| Table layout alone | 0 |
| Name matching alone | 0 |
| Fault in the answer key | 0 |

**The key is not at fault:** the four pages were looked at, they are clear to the eye, and all 65 values are printed on their page. (The key gives no date for 6 rows on page 23 whose date is printed in the section header on page 22; this does not change these counts.)

## Why the page reading fails: the table's ruled lines

A trial on pages 21 to 23, outside the pipeline, with the pipeline's own settings (150 dpi grey, enlarged 2×, Tesseract `--psm 4`):

| | Key values present in the OCR text (of 63) |
|---|---|
| As now | 8 (the same as the pipeline's saved text) |
| Ruled lines erased from the image first | 61 |

So the reader fails on the table's borders, not on print quality. **The 61 is values present in the text, not rows extracted:** names that wrap to two lines, and the row reader itself, were not tried on the new text. Nothing under `src/` or `tools/` was changed.

## The LLM's 10

The same damaged text. Its 10 are the same 4 rows we find, plus 4 rows whose unit was lost (it accepts a row without a unit) and 2 matched on the name alone, with "NOT PROVIDED" written as the value. So 8 of its 10 have the right value.

## Next step (not built; see the scope freeze)

Erase ruled lines before OCR, as a switched step. It was found on a dev packet, so any figure on dev after it is **not blind** (rule 7), and it needs a check on pages without ruled tables that nothing is lost.
