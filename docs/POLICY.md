# Conflict policy and fact merging (Phase 3)

Status: **approved by the owner 2026-12-17, with conditions and three corrections** (marked "owner" below), then **built** (`src/policy.py`). The pass marks in section 6 were fixed before building; their results are in FAILURES I120 and I121. The date rule below was added 2026-12-19 (FAILURES I122, I123).
Counts quoted here come from run 34, the own-bundle answer keys and dev. All have been looked at: **not blind**.

## Words used

| Word | Meaning |
|---|---|
| Mention | One fact read from one place on one page (one record in `facts.json`) |
| Same test / drug / condition | The same accepted standard code if both mentions have one; else the same printed name, ignoring capitals, punctuation and spacing. A suggested code does not count. **A medicine is compared by its RxNorm ingredient codes** (owner): a brand gives its ingredients, a salt its ingredient, a two-drug product must match on both. Only when a name gives no code is the printed name compared. Never the medicine's own code, which includes the strength |
| Read date | A date printed for that fact that also **belongs to it** (below, "Which dates count"). A date taken from an earlier page (`date_inferred`) is not a read date, nor is one that fails the table test (`date_unheaded`) |

Nothing fuzzy is used: two names that only look alike are not the same name.

## Rules that come first

| # | Rule | Signal | Why it holds at another hospital |
|---|---|---|---|
| R1 | Nothing is ever deleted. Every mention stays in `facts.json` and the store with its page and quote. Merging and conflicts only add links between mentions | none (a guarantee) | Does not depend on the packet |
| R2 | A packet whose patient could not be told gets **no merging**: two people's facts could be joined | the identity check's "unresolved" result | Based on whether most pages agree on a birth date, ID or name, not on any layout |
| R3 | A mention with an identity mark (identity conflict or unresolved) is never merged. Quarantined pages take no part at all | identity verdict of the page | Same as R2 |

## 1. What counts as a conflict

Same patient, same kind of fact, about the same thing, but a value that cannot both be right **or** that a person must confirm is a change over time.

| # | Conflict | Exact condition | Signal | Why it holds at another hospital |
|---|---|---|---|---|
| K1 | Birth date | Two different printed birth dates on pages not quarantined, **even when name or ID agree**. A match that works only by swapping day and month is a conflict and goes to review, never "ok" (owner) | dates next to a birth label; for the day/month order, the other numeric dates of the same document, then of the packet | A person has one birth date everywhere; birth labels are general; see below |
| K2 | Medicine strength | Same drug, both mentions affirmed, two different strengths (any dates, any documents) | drug name, strength number and unit | Strength is printed as number and unit everywhere. A real dose change is also flagged: a reviewer can tell, code cannot |
| K3 | Measurement | Same test or vital sign, the same **read** date, different number (after conversion to one unit) or opposite printed flags, in **two different documents** | name, read date, number, unit, flag, document split | Two documents reporting one test on one day should agree. Serial readings inside one flowsheet are not flagged |
| K4 | Present and absent | Same condition, allergy, medicine, procedure or immunisation: affirmed on one page, negated on another | the context mark | Negation words are general English. The detector is imperfect, so this may raise false conflicts; they cost review time only |
| K6 | Sex | Two different sex values printed on pages not quarantined (owner approval 2026-12-21). Sex is **never an identity key**: it can not quarantine a page, put one in conflict, or move a fact; the conflict only opens a row and a DetectedIssue and blocks `Patient.gender` | a label "Sex", "Gender" or "Sex at birth" followed by a value from a closed list (male, female, other, unknown, M, F, X, U); also "Age/Sex: 43Y / M", "Sex / Age: Female / 42 yrs" and a caption row ending in "Sex" | The label and the closed list are how registration banners, face sheets and lab headers print sex everywhere; the label list is English (stated limit). Half of all people share a sex, so it can not tell two patients apart, only flag a typing or merging slip |
| K5 | Condition status | The same condition with two different **printed** statuses on pages not quarantined, affirmed, on the **same read date** or with **no date on either**, on different pages (owner approval 2026-12-22). On different known dates it is a change over time (active in 2020, resolved in 2024) and no conflict | the status the page prints, by page | A status is a word the page prints for the mention (section 9); one that is missing contradicts nothing. Both sides stay, no status is chosen, the records are not merged; numbered after K6 so no other conflict id moves |

**Day and month (owner).** A numeric date such as 07/10 can be read two ways. Before this policy either reading could match.

1. The order is read from the **same document only** (owner): a numeric date with one part above 12 shows which part is the day. Nothing is borrowed from other documents of the packet.
2. The birth date is read in that order. If it matches the packet's only in the **other** order, it is a conflict.
3. If that document shows no order, or both, it is a conflict (owner).

The page's identity verdict becomes "conflict", so its facts wait in review, with the pages of its document that follow it. A swap alone never quarantines a page: it is a possible reading, not a clear disagreement.

*Signal:* the digits of the document's own dates; a part above 12 can only be a day. *Why it holds at another hospital:* it is arithmetic, no country or layout is assumed, and one record system normally prints one order.

*Known cost:* a document that prints no date with a part above 12 gives no order, so a correct page can be flagged. On own clean, run 34 replayed, one correct page group is flagged (5 accepted facts).

Not a conflict: a different spelling of the name when birth date or ID agree; the same test on different dates; family, historical or uncertain mentions; one side simply not printing a value (no strength, no flag); the same result in two units that agree once converted.

**What this cannot catch** (stated so it is not mistaken for safety):
- Brand and generic names, or two synonyms, with no accepted code.
- Measurements with no read date. On own clean only **1,162 of 6,478** lab mentions have one.
- A value the extractor does not read. **Known gap (owner): medicine lists on intake forms are not read.** The 4 planted dose conflicts in the 13 own test bundles sit in those lists: the words are on the page, but 0 of 4 of the planted strengths are extracted. They count as misses (mark P6). Reading those lists is a separate extraction change.

## 2. What happens to a conflict

| # | Rule | Signal | Why it holds at another hospital |
|---|---|---|---|
| H1 | Both sides are kept, each with its pages and quotes (R1) | none | Guarantee |
| H2 | **No winner is chosen**: not by document type, not by date, not by page order, not by how many pages say it | none | Document type is a prediction that is weak on unseen layouts; a count of pages counts copies twice |
| H3 | Every mention on **every** side goes to review, including one that was accepted before, with the reason "conflicts with another record" | the conflict itself | Guarantee |
| H4 | The conflict is one row of `conflicts.csv`, beside the review queue, listing each value, its dates, documents and pages | fact fields | General |
| H5 | For a birth date: `Patient.birthDate` is not written while the conflict is open. A date one day or one digit off, on a page whose name or ID agrees, raises the conflict entry **and the page gets the verdict `conflict` (review, never quarantined): its clinical facts go to review, as the design's owner rule of 2026-12-16 says ("one identifier agrees and another disagrees goes to review as an IDENTITY CONFLICT"). Changed 2026-12-22, Phase 4 step 0 (FAILURES I144; owner). The original H5 text, approved 2026-12-17, said the page's facts do not move ("A one-digit slip is a doubt about the date, not about whose page it is"); the code had followed that text.** A day/month swap moves them too (K1) | K1 | One identifier agrees and another does not: a person checks whose page it is |
| H6 | For sex (K6): `Patient.gender` is not written while the conflict is open. Each side is named by its pages, never by its value, in the DetectedIssue and in `conflicts.csv`. No fact moves | K6 | A disputed value is never written, in any form |

H2 replaces the earlier plan line in `docs/stage_plan.md` ("registration form beats discharge summary ... the most authoritative wins").

K1 changes today's behaviour in two ways. A day/month swap currently passes as "ok": 2 of the 9 planted birth-date conflicts on own clean do (the rule above catches both, checked on run 34). And a date one day or one digit off currently passes without any entry when the name or ID agrees (no planted case does).

## 3. When two mentions are the same fact (merging)

All conditions must hold. Conflicts are looked for first; equal mentions on one side of a conflict are merged, the two sides never.

| # | Condition | Signal | Why it holds at another hospital |
|---|---|---|---|
| M1 | Same kind, same test / drug / condition, same context | name or accepted code; context mark | General |
| M2 | **Different pages.** Two rows on one page stay two facts | page number | A page that lists something twice has made two entries |
| M3 | Same value. Lab and vital: number, comparator and unit exactly. Medicine: strength, form, route and frequency all equal (a missing one equals only a missing one). No two different printed flags or reference ranges | the printed values | Exact equality needs no threshold |
| M4 | **Events** (lab, vital, procedure, immunisation): both have a read date and it is equal. Otherwise never merged | read date | An undated event cannot be told from a repeat of the test |
| M5 | **States** (condition, allergy, medicine): both have the same read date, or **neither has any date** and the conditions below hold. One dated and one undated: never merged | date; context | A problem, allergy or listed medicine stays true across documents |
| M6 | R2 and R3 | identity | See above |

**Which dates count (owner, 2026-12-19).** A date counts for merging only if (a) it is on the fact's own line, or (b) it heads the same table or block as the fact: walking up from the fact to the nearest line that prints a date, no empty line, no standard section heading and no other date lies between. No line count. A fact whose date fails both keeps its date and gets the mark `date_unheaded` (facts table only); for merging it counts as **undated**, so labs, vitals, procedures and immunisations are never merged on it, and conditions, medicines and allergies only under the undated rules below. **Guard (owner):** a failing date still never merges with a mention that prints a *different* date.

*Signal:* printed layout only: an empty line, another date, a heading that is a standard section name (the fixed list in `extractor/vocab/sections.json`: family, social, allergies, immunizations, medications, procedures, problems, results). *Why it holds at another hospital:* a date printed above a table or block applies to its rows until the layout changes, and the same is true on any printed form; the section list is fixed and English. A heading that is not on the list (a column header, a panel title such as "chemistry panel") does not break the block, because by layout alone it cannot be told from a section heading (FAILURES I122: 911 of 980 judged own clean dates read through such a line are right). *Cost, stated:* an unusual heading in another language or style will not break the block, so a date can reach a little too far; the guard and the review of every merged record limit it. Dev scoring: 17 of the 19 wrong dev pairs have a date this rule accepts (on the fact's line or heading its table), so this rule cannot lower the dev P2 figure.

**Never merge on an inferred date (owner).** An inferred date never makes two mentions match, and a mention that carries one is not treated as undated either: it stays on its own. This matters: on own clean only 1,162 of 6,478 lab mentions have a read date, and 30 of 95 medicine mentions carry an inferred one.

**Owner's decision (2026-12-17): undated states may be merged, only when all of these hold.** This loosens the earlier rule "no date is never merged" (FAILURES I59) for conditions, medicines and allergies only.

| | Condition | Signal | Why it holds at another hospital |
|---|---|---|---|
| a | Neither mention has a date | date field | Absence of a date is the same everywhere |
| b | Same status: both current or both past history. Both are affirmed statements about the patient: not negated, not about a family member, not uncertain | the context mark (a past-history heading already makes a mention "historical") and the "stopped" mark | General English cues and headings |
| c | Medicines: same strength **and** form. If either lacks a strength, no merge. A missing form matches only a missing form | strength and dose form as printed | Printed as number, unit and a form word everywhere |
| d | The merged record carries a visible mark, `merged_undated` (facts table, and a tag on the FHIR resource: "joined without a date: two episodes may be one record"). The mark alone sends nothing to review | the merge itself | Guarantee |

**Risk, accepted by the owner:** two separate episodes, both undated, may become one record. Both pages stay listed, and both mentions stay in `facts.json`.

How much it does (run 34, before building): own clean 72 groups (58 condition, 12 medicine, 2 allergy), 78 duplicate records fewer; dev 1 group (allergy).

As built: own clean **84** merged records (68 condition, 14 medicine, 2 allergy), 90 duplicates fewer; dev 1. The count above missed two things: it took a condition listed twice on a page as one record (M2 keeps the two rows apart: 10 more records), and it could not read the strength of two-drug products (2 more).

Not used in this version: the "suspected copy of page" flag, although it could join undated rows on copied pages. Its looser half also flags pages that are not copies (19 on dev).

**The merged record**

| # | Rule | Signal | Why it holds at another hospital |
|---|---|---|---|
| N1 | One record per group, listing **every** member's fact id and **every** source page with its quote | the group | Guarantee |
| N2 | The record is accepted if at least one member is accepted on its own and no member is in a conflict. Otherwise the whole group waits in review | each member's status | A page read with doubt does not spoil the same value read cleanly elsewhere |
| N3 | The record's fields come from an accepted member. Members keep their own status in the facts table | status | General |

N2 means an accepted record can list a source mention that was in review by itself. The Phase 2 gate check "no accepted bundle fact is un-accepted in `facts.json`" becomes "every accepted record has at least one accepted member, and all members agree on name, value, unit and date".

## 4. How it appears in the output

| What | FHIR R4 | Standard or ours |
|---|---|---|
| Merged record | One resource. `identifier` holds every member's fact id. Its Provenance has one `entity` per member: the page's DocumentReference with the source-span extension | Standard elements, plus the extension already in use |
| Conflict | One **DetectedIssue** in `review_bundle.json`: `status` preliminary; `code.text` saying what differs; `implicated` = the resources on each side; `evidence.detail` = the page DocumentReferences; `detail` = the values and pages in words; a Provenance like every resource | Standard resource, no new extension |
| Records in a conflict | In `review_bundle.json` only, marked unconfirmed, tagged "needs review: conflicts with another record" | Existing tags |
| The negated side of K4 | No clinical resource (negated mentions never become one). Its page is in `evidence.detail` and its words in `detail` | Existing rule |
| Birth-date conflict | DetectedIssue with `implicated` = the Patient; no `birthDate` written | Standard |
| Merged without a date | `meta.tag` `merged-undated` on the resource | Existing tag style |
| Accepted bundle | No DetectedIssue. A bundle tag counts the conflicts waiting | Existing tag style |

Store: the facts table has `merge_id` and `conflicts` columns; the four clinical queries count a merged record once and list all its pages in a `pages` column. Order of work: after the review stage, before the FHIR stage.

## 5. What the conflict rule would move (counted before building)

Accepted mentions of run 34 that would go to review. Counted with a throwaway script that is not part of the pipeline. **Not blind.**

| Set | Accepted now | Birth-date swap | Two strengths | Measurement | Present and absent | Would move |
|---|---|---|---|---|---|---|
| dev | 137 | 0 | 0 | 0 | 0 | **0** (0.0%) |
| own clean | 3,924 | 15 | 0 | 28 | 0 | **43** (1.1%) |
| own spliced | 3,987 | 15 | 0 | 28 | 0 | **43** (1.1%) |
| own fax | 1,899 | 6 | 0 | 7 | 0 | **13** (0.7%) |

- "Two strengths" moves nothing because no medicine mention on a conflicting side is accepted today (own clean: 5 drugs, 13 mentions).
- Measurement pairs whose units could not be compared, so not flagged: 2 on own clean, 2 on spliced, 10 on fax.
- All sets are under the 2% line of P8.

## 6. Pass marks (fixed before building)

Measured on **own clean, own fax, own spliced and dev only**. Never sealed or blind. The regression chart is a regression check, counts only. Every figure will be reported as not blind.

"The key calls them one record": on own bundles, the answer key's record id; on dev, gold facts that agree on name, value, unit and date.

| # | Mark | Line |
|---|---|---|
| P1 | Nothing lost: every mention is in exactly one resource's identifiers, or has a written reason for being in none; every member's page is in that resource's Provenance; `facts.json` keeps the same number of facts; share of key facts found per kind does not change; every undated merge meets M5 and carries `merged_undated` | 100%, all sets |
| P2 | Wrong merges: merged pairs whose key rows differ in name, value, unit or date | at most 1% of merged pairs, each set |
| P3 | Merge recall: of pairs the key calls one record, both extracted with the right value and allowed by M2, M4, M5, M6 | at least 80% merged, on own clean and dev |
| P4 | Conflict rules on the key's own values fed in as facts (tests the rules, not the reading) | 13 of 13 planted (4 dose, 9 birth date); 0 from a name variant alone |
| P5 | Real run, birth dates | 9 of 9 planted on own clean |
| P6 | Real run, doses: planted dose conflicts flagged, out of all 4. A value that is not read counts as a miss (owner) | 4 of 4 (today 0 of 4 are read, so this is MISSED until intake-form medicine lists are read) |
| P7 | No silent pick: records in `bundle.json` that are part of a conflict; a written birth date while its conflict is open; conflicts without a DetectedIssue listing all sides | 0, 0, 0 |
| P8 | Review load: accepted mentions moved to review by conflicts alone | at most 2% on each set |
| P9 | A packet whose patient could not be told | 0 merges |
| P10 | Official HL7 validator, all bundles | 0 errors |

Reported without a line: merge recall over all extracted pairs (most lab mentions have no read date, so it will be low); merged pairs the key counts as two records although the print is identical (89 of 2,712 repeated lab groups on own clean contain two records); conflicts found by type, with how many the key supports.

## 7. What identity cannot catch (Phase 3 item 4; owner decision D1 = A, 2026-12-21)

The identity check (`src/identity.py`) compares what a page prints about its patient (a birth date, an ID number, a full name beside one of them) with the packet's
own patient (a running header repeated on most pages, else the identity printed on most of the pages that print one). It quarantines a page that disagrees
and agrees on nothing, and sends a page that only partly agrees to review. **It cannot say anything about a page that prints no identity.** Such a page
(verdict `none`) is neither confirmed nor refuted: its facts are accepted or held for review by the other rules alone, whoever the patient is.

What that means in numbers (saved run 36; not blind):
- On own spliced, 13 foreign documents were planted. 7 print an identity on some page; 6 of those 7 were caught and the 7th went to review. **The other 6
  print no readable identity on any page, so nothing could tell them, and 99 accepted facts remain on those planted pages (94 of them from one 4-page lab
  report)** (FAILURES I96, I117). A wrong-patient document that prints no identity is not caught.
- The size of what is unchecked is large: facts on pages with no identity verdict are dev 813 of 1,072, own clean 3,209 of 7,112, own spliced 3,397 of 7,247, own fax 2,674 of 5,481,
  regression chart 29 of 100 (FAILURES I130). Most are continuation pages, lab tables and forms of documents whose other pages do print an identity, so the real
  exposure is smaller than these shares; the count of facts in documents with no identity-bearing page at all is the lower, stricter figure (owner decision C, open).

What the output says (both bundles of every packet, `identity.json`, and the query banner):
- tag `urn:frs:identity-check`: the reference used (`running-header`, `majority`, `unresolved`, `none-found`, or `not-run` if the stage failed) and the counts
  of pages (agree, conflict, quarantined, no identity) and documents (verified, unverified, conflict, partly or wholly quarantined);
- tag `urn:frs:identity-limit`, always present: the sentence above, with this packet's counts of pages and documents that print no identity.

Rules decided but not yet built (owner approval 2026-12-21, D6): **K5** (a condition's status stated differently on pages of the same or unknown date is a
conflict, both kept; on documents of different known dates it is a change over time) and **K6** (two different sex values on pages that are not quarantined is a
conflict; sex never quarantines a page and is never an identity key). Each is written into section 1 when its session builds it
(`docs/phase3_remaining_design.md`).

## 8. The Patient's details (Phase 3 item 1; owner decisions D2, D3, D6, 2026-12-21)

`Patient.name`, `Patient.birthDate` and `Patient.gender` are written (both bundles, the same Patient; its Provenance lists the page of every source) only when
- the packet's own patient could be told (reference running header or majority; never `unresolved` or `none`), and
- the value is printed on at least one page whose identity verdict is **ok** (never conflict, quarantined or none), and
- nothing disputes it: **name** every name printed on an ok or conflict page agrees with the chosen one (`names_agree`); the fullest printed form is used, as printed, but only a form whose every word is also printed (the same word, or its initial) on another ok page whose name agrees (I138): a word no other page prints may be a label or a neighbouring field run on to the name, so with only one page printing the name, nothing is written; **and (I140) a form of three or more words that was ended by a colon label the reader could not tell for sure (the word before the colon is not a number word and not a label the identity reader knows: MRN, DOB, ID, age, sex, gender) is confirmed only by pages that did not print it that way: pages with one header layout would otherwise confirm each other's label word ("Ann Lee Policy" from "Ann Lee  Policy Holder: Self"); when every page prints it that way, no name is written. The cost: a real three-word name followed by an unknown one-word label ("Mary Ann Carter Ward: 5") has the same shape as a two-word name followed by a two-word label and is not written when every page prints it so;**
  **birth date** no K1 conflict is open (H5; a day/month order the document does not show never made a page ok); **gender** no K6 conflict is open (H6).
`family` and `given` are written only when the print shows the split ("LAST, FIRST"); a name is never split by guessing its order. "Gender" is read as administrative
gender; gender identity and pronouns are not read. A disputed value is never written, in the Patient, a note or an extension. A name dispute has no DetectedIssue of
its own (its pages are already in conflict and their facts in review); it is listed in `identity.json` (`patient.disputes`, fields and pages, no value).
Limits: **a name ends only at a number label ("Policy No:", "Claim Number:") whatever word comes before it, and at a one-word label before a colon ("Ward:", "Bed:"); a TWO-word label whose last word is not a number word ("Policy Holder:", "Ward Name:", "Primary Care:", "Blood Group:") leaves its first word on the name (I139). The safety net is the corroboration rule above: with two or more pages printing the name the extra word is dropped, with one page nothing is written.** Labels are English; a value printed only on an identity-less page, or only in a running header, is not read; a packet whose pages never print a name beside a
second identifier gets no name; own and benchmark data plant birth-date disagreements (a date one day off on an insurance page, a day/month swap), so many packets
have an open K1 conflict and no birth date by design (docs/phase3_remaining_design.md, "Item 1 BUILT").



## 9. A condition's status (Phase 3 item 2; owner decisions D4, D5, 2026-12-21; the four wording choices approved 2026-12-22)

`Condition.clinicalStatus` is written (review bundle, where the condition sits) only for a status the page **prints for that mention**: a status word on the same printed line right after the mention (after an optional kind in brackets, an optional "Status:" label and, when a table caption above says "status", one date), or "resolved/cured/healed X" directly before it. Words (English, a closed list): Active, Current, Ongoing = active; Inactive; Resolved, Cured, Healed = resolved; Remission, In remission; Recurrence, Recurrent = recurrence; Relapse. Not statuses: a history heading, "since <year>" (it fills `onsetDateTime` as a partial date), "Chronic", "not/partially resolved", "unresolved", "resolved?", "to be resolved", a word not on the list ("Controlled", "Stable", an OCR slip like "Resolvecl"), an adjective before the name ("Active peptic ulcer"), a label on the next line, a lower-case word right after the status word ("Current medication"). A status word belongs to the nearest mention before it on the line. Negated, family and uncertain mentions never get one. The context mark, date, code and merging (except K5) are not changed; `verificationStatus` stays unconfirmed (nothing becomes accepted because of a status); `entered-in-error` and `refuted` are never written.
**A history section ends at a standard clinical heading (I139).** medspaCy's sectionizer opens a history (or family) section at a heading such as "History:" and, because it recognises headings only with their colon, let it run to the end of the page when the next heading was printed without one ("DISCHARGE MEDICATIONS"), so that every medicine below was marked historical and never compared (K2 needs affirmed mentions). A line that holds nothing but a standard heading now ends such a section, with or without the colon (`extractor/context_worker.py`). The headings are medspaCy's own default section list, read from the library at run time (the history and family headings themselves left out), plus HL7 C-CDA R2.1 section titles; none comes from a test page. Only a whole line counts. **Limit (owner, 2026-12-22): a line that says only "Plan" does not end a section (it is in neither source); it is recorded as a limit and not added.** Signal that holds at another hospital: a printed line that is nothing but a standard heading is the start of a new part of the document.

A **history-of** mention (context historical) is written to the **review bundle only** as a Condition with the tag `urn:frs:condition-note | past-mention` and no clinicalStatus unless the page printed one; it is never in the accepted bundle. Cost, stated as a limit: a hospital that prints no status gets none; a status printed in a column the line reader cannot tie to its row (a wrapped row, the line above) is not read; other languages are not read.