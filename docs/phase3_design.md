# Phase 3 design (2026-12-16): safety gates. DESIGN ONLY. Nothing is built until the owner says OK.

Status: the pass marks below are fixed on 2026-12-16, before any code or any measurement for Phase 3. Each item is its own session (CLAUDE.md rule 5), measured, committed, then the next. Measured on dev (`<data folder>`, 6 packets) and the owner's own bundles (same author). Never on the sealed set (it is seen and closed; nothing is changed because of it until Phase 4). Dev is not blind any more: every rule below is justified as general (CLAUDE.md rules 4 and 7) and every dev figure is reported as "not blind". Any pass mark that is missed is reported as missed, not tuned afterwards.

Order: (1) wrong-patient quarantine, (2) negation/context, (3) duplicate detector under the never-delete rule, (4) value/range/flag consistency check, (5) marking flags and limits read from scans. Item 4 needs no parameter and goes before item 5.

## What I looked at in dev to write this (counts only, no names)
- Dev has 10 planted wrong-patient documents (22 pages) in the 5 patient packets: 5 from the source_b source (9 pages) and 5 from a second benchmark_a patient (13 pages). Today 53 of 258 accepted dev facts come from those pages.
- In 3 packets (01, 04, 05) a running header "name - DOB" is printed on EVERY page, including the wrong-patient pages: it names the packet's patient, not the page's. The wrong document shows its own identity in its body (a labelled "Patient name / Date of birth" block). In 2 packets (02, 03) there is no running header. So the page header alone cannot decide; the body identity must be read.
- Own bundles: 695 of 2,064 pages (34%) print a labelled date of birth; the identity is printed mostly on the first page of a document, and the same date appears in several formats.
- The duplicate rule compares whole pages (token overlap, character ratio, number match, thumbnail) and its limits were fitted on my own pages, where running chrome inflates similarity; it deleted 19 real dev pages (look-alike pages of one long document, and in two packets a right-patient page removed as a copy of another patient's page).
- ConText marks 0 of the 22 found own negated conditions as negated and marks 12 of 13 family conditions as "negated"; the cause was never examined (negation word before the name 7, after 1, on the line above 1, none 3).

## 1. Wrong-patient quarantine
Method (two tiers, per the recovery plan):
- Tier 1, read identity per page: name, date of birth, ID number, from labelled fields ("Patient name", "Name", "Date of birth", "DOB", "MRN", "ID") and from banner lines of the form "name - DOB date". Dates are normalised to one form (a day/month pair that can be read both ways counts as a match for either); names are normalised (case, "Last, First" and "First Last", titles and middle names dropped; one OCR slip per word tolerated). Body fields and banner lines only: never free text (a relative named in a history is not the patient).
- Tier 2, compare with the packet's reference identity. Reference = the identity of the running header when one exists (a line repeated on at least 80% of pages names the packet's patient); else the identity printed on most pages (at least 60% of the pages that print one); else none, and the packet is marked "identity unresolved" (no page is quarantined; every fact goes to review).
- Strong identifiers: date of birth, ID number, full name (first and last name both). An identifier AGREES when it matches the reference (name: first and last name both match, one OCR slip per word allowed; date: equal after normalising, a day/month pair that can be read both ways matches either way). It DISAGREES when the page prints it and it does not match. An identifier the page does not print is neither.
- (Owner's rule, 2026-12-16) A page that disagrees with the reference identity on a strong identifier while NO identifier agrees is QUARANTINED (PATIENT_MISMATCH). A page where one identifier agrees and another disagrees goes to review as an IDENTITY CONFLICT. Either way its facts never enter bundle.json or the accepted query results. A predicted document is quarantined when every page of it that prints an identity is quarantined. No identity printed in the document: tag "identity unverified" (nothing moves; this is a stated limit: a wrong page that prints no identity cannot be caught).
- A quarantined page is NEVER deleted: it stays in pages.json and in a quarantine list with its reason. Its facts are kept in a separate quarantine file; they are in no bundle, no query and not in the facts table of the store. The facts of an identity-conflict page are in review (review_bundle.json and the review queue, reason "identity conflict"), never in bundle.json and never in the accepted query rows.
- Pages of a document with no identity of its own inherit the identity of the nearest earlier identity-bearing page of the same predicted document only.
- The Patient resource stays unfilled (identity is checked, not asserted).
Why it holds at another hospital: every clinical document is expected to carry two patient identifiers (a name and a date of birth or an ID). The signal is those labelled fields, not a layout, a vendor, or any name. Failure modes stated: a page with no printed identity; two people with the same name and birth date; a packet in which most pages belong to someone else (reported as unresolved, not guessed).
Pass mark (fixed now):
- A. dev: all 10 planted wrong-patient documents quarantined (at least one page each) AND 0 facts from the 22 wrong pages in bundle.json or in the accepted query rows (today 53 of 258 accepted come from them), and 0 facts of a quarantined page in any bundle, query or the facts table. Pages sent to review as identity conflict are counted and reported separately; they do not count as quarantined. This is the recovery plan's gate (100%).
- B. dev and the 13 own test bundles: 0 right-patient pages quarantined; right-patient accepted facts moved to review by "identity conflict" or "unresolved": at most 5% of accepted facts on each set (counts reported).
- C. never delete: every quarantined page is still in pages.json and listed (pages output equals pages input).
- D. own planted set (same author; I splice a document of one own bundle into another, 13 spliced packets): at least 90% of the planted documents quarantined, 0 false quarantines.
Measured on: dev (answer-key `wrong_patient_pages`, `wrong_patient` documents), own 13 test bundles (false quarantine) and the spliced own packets. The regression chart counts only. Not the sealed set.
Honest risk: if the 22 pages print no readable body identity, A is missed and the miss is reported with the count of such pages.

## 2. Negation and context fix
Method:
- Step 2a (measurement only, no change): find why ConText marks 0 of 22 negated conditions, using the own gold (24 negated, 13 family conditions, clean and fax) and dev sentences; counts by cause.
- Step 2b (one change): a small clause-scoped rule layer written from the general conventions of clinical English (the NegEx/ConText premise; the public trigger families), no phrase from any packet:
  - negation before the mention in the same clause (no, denies, without, negative for, not, free of, absence of, ruled out, no evidence of, no history of) and after it (denied, ruled out, not seen, absent, negative);
  - experiencer: family terms (family history of, mother, father, sibling, brother, sister, maternal, paternal, grandparent, aunt, uncle) only in a relationship structure, so that "well child visit" is not family;
  - historical (history of, previously, resolved, status post); uncertain (possible, suspected, probable, rule out).
  - Scope ends at a contrast word (but, however, although, except), a semicolon, or the end of a printed line that is not a wrapped continuation (a table row is its own clause). Review-of-systems blocks ("negative except ...") are a stated limit.
  - Safety net: a negation or family cue anywhere in the same clause that the rules could not link to the mention marks it "uncertain", so it goes to review and is never accepted as affirmed.
- Marks apply to every kind that reaches a bundle (condition, allergy, procedure, medication, immunisation). Negated, family, historical and uncertain mentions stay out of the accepted bundle (existing behaviour).
Why it holds at another hospital: negation and family-history wording is a small closed set of English clinical phrases used the same way everywhere; scope is the clause, not a layout. The safety net never invents a mark: it only withholds acceptance.
Pass mark (fixed now):
- own gold, clean text: 0 of the found negated or family mentions left as accepted affirmed facts; at least 90% of the found negated marked negated and at least 90% of the 13 family marked family, none of the family marked negated (today 0 / 1 of 13).
- own gold, fax: at most 10% of the found negated or family mentions left affirmed and accepted; at least 70% marked correctly.
- false marks: 0 gold-affirmed facts on dev marked negated, family or historical (today 0), and at most 1% on the own bundles.
- "Well child visit" no longer family.
- Owner blind check (optional, proposed below): at least 80% of a hand-written set marked right, and 0 negated or family sentences accepted as affirmed.
Measured on: own gold (same author, so partly circular: the generator writes the sentences), dev (false marks only: dev gold has no negated or family conditions), the 10 stress rows (unverified expectations), and the owner's blind set if you make one.
Honest risk: the own gold sentences come from my own generator, so a good score there shows little; this is why an owner-written blind set is proposed.

## 3. Duplicate detector under the never-delete rule
Method:
- Never delete. A page that looks like a copy stays in its document, in pages.json and in extraction, with fate "kept, suspected copy of page N". Nothing is removed from the output for any reason of similarity.
- Facts from a suspected copy are extracted but go to review with the reason "suspected copy of page N" (they are not accepted a second time). So a wrong flag costs a review item, never a lost page.
- Compare after masking chrome: lines repeated on at least 80% of pages (hospital banner, running patient header), page numbers and print dates are removed before comparing.
- A copy repeats every value. Flag only when, after masking: same page type; the multiset of numbers and dates is equal (OCR digit slips allowed on scans: at least 95% equal); text similarity at least 0.95; and the two pages do not print different patient identities (item 1). Look-alike pages of one template differ in values, so they are not flagged.
Why it holds at another hospital: a re-faxed or re-scanned page repeats the content including every value; different pages from one template change values and dates; chrome repeats on all pages and says nothing about duplication. No layout or vendor is used.
Pass mark (fixed now):
- real pages removed from the output: 0 on dev (today 19), 0 on the 13 own check bundles, 0 on the regression chart (counts only).
- planted duplicates flagged: 6 of 6 on dev (today 5 of 6; this is the 90% gate with n=6) and at least 90% on the own check bundles.
- 0 facts of a flagged copy accepted (they wait in review).
- reported, not a pass line: real pages flagged by mistake (kept, so harmless), and blank pages caught (3 of 6 on dev today; the masking of chrome should help).
Measured on: dev (`duplicate_pages` and the "real pages removed by mistake" line of tools/ood/score.py), own check bundles (628 pages), the regression chart. Not the sealed set.
Question for the owner: should blank-page catching be a pass line (the recovery plan's gate says at least 90% of duplicates AND blanks flagged)? I propose reporting it only, because blanks are not in your list of five.

## 4. Value / range / flag consistency check
Method (no parameter): for a lab fact with a printed flag and a printed range read from the same row, compare the value with the limits (exact decimal compare):
- contradiction = H or HH with the value inside or below the range; L or LL with the value inside or above; abnormal, critical or "*" with the value inside the range when both limits are read; a lower limit above the upper limit. A value equal to a limit is not a contradiction.
- a contradiction sends the fact to review with the reason "flag disagrees with value and range" (the flag and limits stay on the fact).
- skipped when the row prints more than one range (age or sex bands) or only a text range.
- a value outside the printed range with no flag printed is NOT a contradiction (many reports print no flag); it is counted and reported only, and no flag is invented.
Why it holds at another hospital: a flag is by definition a statement about the value against the printed reference interval, so a disagreement is an error in reading or printing whatever the layout.
Pass mark (fixed now, before any measurement):
- false alarms: at most 1% of accepted facts that carry a flag and both limits (on own clean bundles and on dev; n reported); own clean flag precision stays 100%.
- catch rate: at least 30% of the accepted fax facts with a wrongly read flag or limit are caught, measured on the 13 test bundles (19 such real rows today) and, with a larger n, on the own training fax bundles.
- no accepted fact is changed except by this reason.
Measured on: own 13 test bundles clean and fax (tools/score_own_flags.py), own training bundles (fax) for the catch rate, dev for false alarms.
Honest limit: only contradictions are caught; a wrong digit that stays consistent (a limit 0.1 read as 0.4 with a value in between) is invisible to this check.

## 5. Marking flags and limits read from scans
Method:
- For every flag token and limit number read from OCR text, find the OCR words that form it (word boxes and per-word confidence are kept by the OCR) and store the lowest word confidence as `flag_confidence` and `limit_confidence`.
- Every such fact carries a visible mark "read from scan" in facts.json, the review queue and the FHIR Observation (an extension on interpretation and referenceRange).
- A fact whose flag or limit has a word confidence under a line T goes to review ("flag or limit read with low confidence"). T is set on the own TRAINING fax bundles (the smallest T that sends at least half of the wrongly read flags and limits to review), then checked once on the 13 test bundles and on dev. It is not tuned on those.
- A flag that is a lone punctuation mark (the "*" speck, 24 of the 25 invented flags) needs a higher confidence than a letter flag; the single extra line is set the same way.
Why it holds at another hospital: the per-word confidence is the OCR engine's own estimate for the scan, independent of hospital or layout; a faint or speckled mark scores low whatever page it is on. (The page-level line of Step 2.8 was a weak signal, FAILURES I91, which is why this uses the word level.)
Pass mark (fixed now; pass mark A fax lines, same-author, in-distribution):
- accepted fax facts with a wrongly read flag or limit: at most 0.5% (today 2.2%, 14 of 642).
- flag precision among accepted fax facts: at least 99%; accepted H/L swaps: 0.
- cost: at most 20% of the accepted fax facts that carry a flag or limit moved to review.
- own clean bundles: 0 facts moved. Dev: facts moved reported with right/wrong against the gold.
Measured on: own training fax bundles (to set T), own 13 test bundles fax (the check), dev (cost and correctness of what moves). Not the sealed set.
Honest risk: the page-level line reached only 1.3%; the word level may also miss 0.5%. If so, it is reported as missed.

## Proposed owner-made blind set (optional, your decision)
A small set that you write and I never read until you say "run it", like `blind_labs2`: (a) 3 pages with a different layout from any packet, one of them with a second patient's name and birth date in its body; (b) 20 one-line sentences with negation, family history and historical wording in phrasings you choose; (c) one true copy and one look-alike page. Items 1, 2 and 3 would each be scored on it once, and the result reported as blind.

## Order of work and rules
One item per session; for each: the signal and why it is general (stated before the rule), the build, the run on dev, own bundles and the regression chart, results.csv, FAILURES, commit, stop. Stage 1 retraining and the text-layer retry for Stage 1 stay out of Phase 3 (the text-layer retry comes after item 3, as decided on 2026-12-10).
