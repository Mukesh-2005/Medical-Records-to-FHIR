# What went wrong, and what we learned

The ten most useful lessons of this project, with their numbers. The working log behind them has 196 entries and is private; the entry numbers are given in brackets.

## 1. A test you wrote yourself flatters you (I44, I45)

Our first pages, models and readers were all made by the same author. On our own pages every document start was found (100%) and document F1 was 97.3%. On outside synthetic packets the same model found 56.9% of the starts, and document F1 fell to **26.8%**.

**Lesson:** test on documents somebody else made, as early as possible.

## 2. Fixing while you look at the practice set makes only the practice set better (I93, I94)

Medicines: 96.9% found on the practice packets, **55.2%** on six blind packets. This reader had been adjusted while looking at the practice packets. Kinds built from general rules held up: labs went from 41.8% to 79.5%, vaccines from 42.5% to 76.8%. The same blind check split 26 of 70 documents exactly right and found 44 of 64 document starts.

**Lesson:** a practice score of something you tuned says little about a new hospital. Say "not blind" beside it.

## 3. Our rules lost to a language model on a new packet (I185 to I188)

Rules: 38.5% found, 46.3% precision. LLM: 85.1% and 65.9%. On a practice packet the LLM had lost before.

**Lesson:** compare on new documents, with the rule for winning written down first, and accept the answer.

## 4. One good blind result is not enough (I194)

The same LLM found 85.1% on the first blind packet and **54.3%** on the second. Rules and LLM together missed the 75% we had asked for.

**Lesson:** two packets are too few to promise anything about a third.

## 5. Never delete a page because it looks like a copy (I46)

The duplicate check removed 19 real pages in six practice packets. In two of them a page of the right patient was removed and the look-alike page of **another patient** was kept.

**Lesson:** mark suspected copies and keep them. In the last full run no page was dropped.

## 6. "Not found" is not the same as "not there" (I143, I179)

95 accepted facts belonged to another patient. We first wrote that those pages print no patient identity. That was wrong: all seven documents print a name. Our reader did not know the date and number formats.

**Lesson:** a log should say "could not be read", never "is not there", until somebody has looked at the page.

## 7. A valid FHIR file can hold wrong or empty facts (I47, I178)

The official validator gives 0 errors. The same files hold 6,021 accepted results without a date, and the first valid files held no clinical fact at all. Unit codes were never confirmed, because the online lookup was off.

**Lesson:** the validator checks the form, not the content.

## 8. A low score can be the answer key's fault, so look at the page (I126, I193)

In blind test 1 only 14 of 24 accepted facts matched the key. The owner looked at the other 10 on their pages: all were right. The key had another name or no row for them.

**Lesson:** check the misses by hand, and still report the first number beside the second.

## 9. The measuring tools have bugs too (I71, I192)

One scorer counted half of a two-drug medicine as found. Another program left the LLM's vaccines out of two comparisons, so "the LLM found no vaccine" had never been measured. The winner did not change, but the statement was wrong and had to be corrected everywhere.

**Lesson:** test the scorer with invented examples of every kind, on every side.

## 10. Write the pass marks first, and switch off what misses them (I175 to I177, I195, I196)

Tesseract loses scanned tables with ruled lines: 4 of 65 labs on one packet. Three repairs were tried. The last, RapidOCR, raised that to 58 of 65 but missed two of its marks (81.2% right on drawn tables, 90% needed). It is off, and so are the other two. It is tempting to keep something that helps on the page in front of you.

**Lesson:** marks fixed before the first run are the only ones you can trust. Three checks were kept although they missed their marks; that was a decision after seeing the results, and `docs/final_audit.md` says so.
