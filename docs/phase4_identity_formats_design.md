# Reading more patient identity formats: DESIGN ONLY (2026-12-25)

**Nothing here is built or simulated. It waits for the owner's approval.** It would be one change behind one switch (`CHANGE9_IDF`, off until every mark is met).

**NOT blind.** The need was found by looking at the seven missed spliced documents (`docs/run50_check.md`, I179). **After this change the spliced score is not blind and must never be reported as expected performance.** Own clean and fax come from the same generators, so they are not blind either. Only a set the owner builds afterwards can show whether it generalises.

## 1. The problem, and what is not proposed

The identity reader misses common ways of printing a birth date or record number. A name counts only beside one of those, so the name is dropped too and the page is not checked. On spliced, 95 facts from another patient are accepted this way.

**Rejected by the owner (2026-12-25): "a document with no identity we can read always goes to review".** Its cost on run 50:

| Set | Wrong-patient facts removed | Correct accepted facts lost |
|---|---|---|
| Spliced | 95 of 95 | 2,646 of 3,842 (68.9%) |
| Own clean | none there | 2,656 of 3,878 (68.5%) |
| Fax | none there | 0 of 53 |
| Dev | none there | 1 of 130 |

## 2. The changes

**Ground rule: only add.** Each new pattern is tried only where today's patterns find nothing after the label. What is read today stays read, with the same value.

### B: birth dates, only next to a birth label
| Read today | Added |
|---|---|
| `1956-10-04` | `1956/10/04`, `1956.10.04` |
| `04/10/1956`, `04-10-1956`, `04.10.1956` | the same with spaces around the separators |
| `Oct 4, 1956`, `4 Oct 1956` | any of `-` `/` `.` `,` or nothing between the parts: `04-OCT-1956`, `Oct-04-1956`, `04OCT1956`, `4.Oct.1956` |
| | eight digits `19561004`, only when they form a real date in year-month-day order |
| | two-digit years, `04/10/56`, `04-OCT-56`: **may agree, never disagree** |

- **Signal:** a birth label followed closely by a value that is a real calendar date.
- **Another hospital:** the label and the calendar do the work. The separator is a print setting of each system, so all of them are accepted, not a list of seen ones.
- **Two-digit years** do not say the century, so they cannot prove a different patient.
- An all-number date that can be read two ways keeps today's day/month rule (K1).

### N: record numbers, only next to a record-number label
- **Labels added:** `#`, `no.`, `num` and `number` after "chart", "patient", "record", "medical record" and "MR"; "med rec no"; "hospital number"; "unit number"; "patient identifier".
- **Not labels, on purpose:** account, visit, encounter, order, accession, specimen, claim, policy, member. These change with each visit or belong to a payer, so two of them differing says nothing about the patient.
- **Values added:** up to four letters, then digits, with `-`, `/`, `.` or a space between (`H-1234567`, `AB 123456`); digit groups with one repeated separator (`12-34-56`, `123 456 789`); one filler word before the value ("ID", "No", "#").
- **Not a value:** anything that is a date, has fewer than 5 digits in all, or is followed by more of the same token.
- Compared without separators, so `H-1234567` equals `H1234567`.
- **Signal:** a label that means "this patient's number here", with a value holding at least five digits. **Another hospital:** every hospital numbers its patients; only prefix and grouping differ.

### S: a different number counts against a page only if it has the same shape
- **Rule:** a newly read number **disagrees** with the packet's only if both have the same letters in front and the same count of digits. Otherwise it says nothing. If it differs by a single character, the page goes to **review**, not quarantine.
- **Signal:** one hospital's numbers share one shape. A different shape usually means a different hospital, not a different patient. One differing character may be a scan error.
- **Another hospital:** without this rule, a real patient with papers from two hospitals would be held back. That is the main risk of this change.
- **Limit:** two hospitals whose numbers share a shape would still disagree. If the name or birth date agrees, the page then goes to review, not quarantine.

### P: a name printed directly before a record number
- **Rule:** a line that **starts** with a name followed at once by a record-number label with a readable value gives that name. Today this works only before a birth label.
- **Signal:** a name joined to a second identifier on one line, as in a page footer. **Another hospital:** footers commonly repeat name and number so that loose pages can be traced.
- **Guard:** the existing name tests stay (no title such as "Dr", no label word, at least two name words).

### W: honest wording in the bundles
The limit sentence says such pages "print no patient identity". That is often untrue (I179). It would say that no identity **could be read**. Text only; no fact changes.

## 3. Marks (fixed here, before any code or simulation)

Compared with run 50. Exact counts decide.

| Mark | Today | Pass |
|---|---|---|
| **X** wrong-patient facts accepted, spliced | 95 | **at most 1** |
| **C** planted wrong documents quarantined, spliced | 6 of 13 | at least 11 of 13 |
| **Y** wrong-patient pages caught, dev | 22 of 22 | 22 of 22 |
| **Q** right-patient documents quarantined, wholly or partly | own clean 0, spliced 0, dev 0, fax 6, regression chart 1 | **not one more on any set** |
| **V** right-patient documents in conflict (held for review) | own clean 10, spliced 9, fax 10, dev 0 | at most 2 more on own clean and on spliced, 3 more on fax, 0 on dev |
| **L** correct accepted facts lost | own clean 3,878, spliced 3,842, fax 53, dev 130, regression chart 3 | at most 0.5% on own clean (19) and spliced (19); **0** on fax, dev and the chart |
| **R** packets whose own patient cannot be told | spliced 1, dev 1, others 0 | not one more |
| **D** wrong name, birth date or sex written for the patient | measured with the switch off | not one more |
| **A** identities read today | | all still read, same values |
| **T** invented test (section 4) | not measured | see there |
| **O** switch off | | output identical to today |

**Any mark missed: the switch stays off and I report. No word, pattern or number is adjusted afterwards.**

**Shown, not marks:** the effect of B, N, S and P each alone; how many documents recorded as "no identity" become checked (own clean 150, fax 201, dev 15 today); packet #, which this change does not aim at, because its own patient could not be settled.

## 4. The invented test

A program makes pages from a seed. **It is committed before I ask the owner for the seed, and it is run once.** All names and numbers are invented.

- **Birth dates:** every separator, order and year form of B, with several labels, including forms read today.
- **Record numbers:** random prefixes of 0 to 4 letters, 5 to 12 digits, random grouping, all labels of N.
- **Layouts:** label and value on one line; two fields on one line; a caption row with values below; a footer with name and number; scan noise on one page in five.
- **Traps:** order, visit, account, policy, claim and phone numbers; report, exam and admission dates; a relative's birth date; a doctor's name before a number; a date after a record-number label; numbers with under 5 digits.
- **Pairs of pages:** the same patient in two formats; the same patient at two hospitals with numbers of different shapes; two patients.

| Test mark | Pass |
|---|---|
| Birth dates and numbers read correctly, pages without noise | at least 95% |
| Read, but with a wrong value | at most 1% |
| Trap values taken as the patient's identity | 0 |
| Same-patient pairs quarantined | 0 |
| Two-patient pairs that come out as "agrees" | 0 |

The test follows this design's own list of formats, so passing it shows the code does what is written here. It does not show that the list covers real hospitals.

## 5. Order of work, if approved

1. Invented unit cases, then the simulation tool: committed before any run.
2. One simulation on the saved text of run 50 (no OCR). All marks except T and O.
3. If met: build behind the switch, commit the invented test, ask for a seed, run it once.
4. If all are met: switch on, run the regression, add the `results.csv` rows. A full run is the owner's.

**Scope:** `docs/stage_plan.md` froze new work on 2026-12-25. Approving this would be a second exception, so it must be finished before 8 January 2027 and must not delay the sealed-set comparison.

## 6. What to expect

- Six of the seven missed documents print a format covered here, so X and C look reachable. That is reasoning, not a measurement.
- **Q, V and L are the real risk.** More pages will be compared, so more genuine pages can disagree, above all on fax where a digit is easily misread.

## 7. Approval, added cases, and details fixed before any run (2026-12-25)

**Approved by the owner for ONE simulation, as the second exception to the scope freeze. If any mark is missed: off for good, no second round, and the 95 wrong-patient facts become a known limit.**

**Cases added by the owner to the invented test:**
- a day/month order that can be read two ways is a conflict only if neither reading matches;
- visit, exam and print dates are never read as birth dates;
- doctor and staff names are never read as the patient's name;
- account, claim, visit and phone numbers are never read as record numbers.
- Mark for these: **no right-patient page is held back.**

**How they meet today's rules (choices made while writing the tool, before any result on our sets):**
- **Day and month.** The owner's new rule is applied to dates only the new reader reads. A date today's reader already reads (`04/10/1956`) keeps rule K1: it is held for review when its document does not show the order. Applying the new rule there would change K1, which was built to catch swapped birth dates, and would break "only add".
- **"Held back" is counted against today's reader.** A right-patient page that today's reader already holds back is shown on its own line and is not counted against this change. There are two known kinds: K1 as above, and two record numbers that today's reader already reads and that differ.
- **Mark A has one exception.** Today's reader can take a visit or print date for a birth date when the birth date is empty or in a form it cannot read, can take a claim's record number for the patient's, and can read a staff name. The owner's cases forbid that, so such values are dropped. Every value that goes is counted and explained.

**Other details:**
- A two-digit-year date is not enough by itself to count a page as printing an identity; it helps only beside a name or a number.
- If the new reading would leave a packet's own patient undecided while today's reading settles it, today's choice is kept.
- The parts of a date must be separated the same way, spacing included. A misread character next to a date stops it being read.
- Ten digits grouped 3-3-4 are a phone number, never a record number.

**The test marks are section 4's, plus the owner's.** The tool and the test were tried on throwaway seeds (`build-check-1` to `build-check-11`) while they were written, and faults found there were fixed. The owner's seed is new to them.

Tools: `tools/ood/identity_formats_p4.py` (simulation), `tools/ood/identity_formats_test.py` (invented test), `tests/test_identity_formats.py` (cases). **When this was committed the new reader had not been run on any of the five sets.** Order: seed test and simulation, each once, then the marks.

**Owner's answer (2026-12-25), before the run.** The three choices are agreed, with these conditions:
- the total number of right-patient pages held back is reported as well, in the test and on the five sets;
- every reading that is dropped is listed, with whether it was right or wrong;
- **new mark Z: every wrong-patient document (and page) caught today must still be caught, on spliced and on dev.**

Seed for the invented test: 2009, run once.

## 8. Result (2026-12-25): mark A MISSED. OFF for good, nothing built, no second round

One invented test (seed 2009) and one simulation on the saved text of run 50, both with the code of `6b2458b`. NOT blind.

| Mark | Pass | Result | |
|---|---|---|---|
| X wrong-patient facts accepted, spliced | at most 1 | 95 -> **0** | met |
| C planted documents quarantined | at least 11 of 13 | 6 -> **13 of 13** | met |
| Y dev wrong pages caught | 22 of 22 | 22 of 22 | met |
| Z caught today, still caught (spliced, dev) | all | all | met |
| Q right-patient documents quarantined | not one more | own clean, spliced, dev 0; fax 6 -> 2; chart 1 | met |
| V right-patient documents in conflict | +2, +2, +3, 0 | own clean 10 -> 10, spliced 9 -> 10, fax 10 -> 13, dev 0 | met (fax exactly at the limit) |
| L correct accepted facts lost | at most 19, 19, 0, 0, 0 | 0 on every set (spliced gains 6) | met |
| R patient cannot be told | not one more | spliced 1 -> 0, others the same | met |
| D wrong name, birth date or sex written | not one more | 0 -> 0 on dev, own clean, spliced, fax | met |
| **A everything read today is still read, with the same value** | all, except what the owner's cases forbid | **654 record numbers come back with another value** | **MISSED** |
| T invented test | section 4 and the owner's | every mark met (below) | met |
| O switch off | same output | not reached, nothing built | - |

**Right-patient held back in all (quarantined or in conflict), today -> new:** documents: dev 0 -> 0, own clean 10 -> 10, spliced 9 -> 10, fax 16 -> 15, chart 1 -> 1. Pages: dev 0 -> 0, own clean 27 -> 27, spliced 25 -> 27, fax 37 -> 34, chart 2 -> 2.

### Why A is missed
**A fault in the tool, not in the idea.** Where a page prints "MRN MRN12345678" (invented number), today's reader gives `mrn12345678`. The new reader took the "MRN" that begins the number for a second label and gave `12345678`.

**Dropped readings: 654, all record numbers of this one form** (own clean 244, spliced 244, fax 166; dev and the chart none). **All 654 were right today**: each is printed on its page exactly as today's reader gives it. The new reader gives the same digits without the letters. No birth date and no name was dropped, so the owner's exception (visit dates, staff names, claim numbers) explains none of them. The full list (set, packet, page) is outside the repository: `identity_formats_sim.log` in the runs folder.

The other marks were measured **with** this fault. Whether they would hold without it is not known. The invented test did not find it because it never prints a number that begins with its own label; that is a gap in the test.

### Invented test, seed 2009
Without noise: birth dates 720 of 720, numbers 720 of 720, no wrong value. Traps: 0 taken in all nine families (300 each). Right-patient pages held back by the change: 0. Held back in all: 302 of 2,100; 300 of them are the form `04/10/1956` with no order shown (rule K1), the other 2 are held back by today's reader too. Another patient's pages that come out ok: 0 of 300. Pages with noise (shown, not a mark): birth dates 158 of 180, numbers 164 of 180, 4 numbers with a wrong value.

### What stays
The 95 accepted facts from another patient on spliced are a **known limit**. The pipeline is unchanged.

## 9. One bug-fix rerun: an EXCEPTION the owner approved AFTER seeing the results (2026-12-25)

Section 8 and I182 said "off for good, no second round". **The owner then allowed one rerun, knowing the first results.** It is a bug fix, not a new design. Section 8 and I182 stay as written, and both runs are reported. The rerun is even less blind than the first run.

**What changed in the reader, and nothing else:** a label that is part of its own number is no longer taken as a second label (`MRN12345678`, `MRN-1234567`, `MRN 1234567`, and the same for the other labels). Where today's reader reads such a number, its value stays.

**No mark, word list or other rule changed.**

**What changed in the invented test:** numbers that carry a label inside them were added, for the right patient, for another patient, and to compare each reading with today's reader. Their pass line is mark A applied to the test: no value read today changes or is lost. Run against the first run's code, this addition finds the fault.

**Rules for the rerun:** a new seed from the owner; the invented test once and the five-set simulation once; **every** mark must pass again. If any is missed for any reason, it is off for good and there are no more reruns. If all pass, it is built behind one switch and replayed on all five sets.

The corrected reader was tried only on invented lines and throwaway seeds. When this was committed it had not been run on any of the five sets.

## 10. Result of the bug-fix rerun (2026-12-25): one mark of the invented test MISSED. OFF for good, nothing built, no more reruns

Code `a3c3c82`, seed 2010, invented test once and simulation once. NOT blind; an exception approved after seeing the first results.

| Mark | Pass | First run (seed 2009) | Rerun (seed 2010) |
|---|---|---|---|
| X wrong-patient facts accepted, spliced (today 95) | at most 1 | 0, met | 0, met |
| C planted documents quarantined (today 6) | at least 11 of 13 | 13, met | 13, met |
| Y dev wrong pages caught | 22 of 22 | 22, met | 22, met |
| Z caught today, still caught | all | met | met |
| Q right-patient documents quarantined | not one more | fax 6 -> 2, others the same, met | fax 6 -> 3, others the same, met |
| V right-patient documents in conflict: own clean, spliced, fax, dev | +2, +2, +3, 0 | 0, +1, +3, 0, met | 0, +1, +1, 0, met |
| L correct accepted facts lost | 19, 19, 0, 0, 0 | 0 everywhere, met | 0 everywhere, met |
| R patient cannot be told | not one more | spliced 1 -> 0, met | spliced 1 -> 0, met |
| D wrong patient details written | not one more | 0, met | 0, met |
| A what is read today keeps its value | all | **654 changed, MISSED** | 0 changed, 0 dropped, met |
| T dates and numbers read, no noise | at least 95% | 720 and 720 of 720, met | 720 and 720 of 720, met |
| T wrong value | at most 1% | 0, met | 0, met |
| T a label inside the number | 0 changed or lost | not in the test | 0 of 625, met |
| T trap values taken | 0 | 0, met | 0, met |
| T right-patient pages held back by the change | 0 | 0, met | 0, met |
| **T another patient's pages that come out "ok"** | 0 | 0 of 300, met | **1 of 600, MISSED** |
| O switch off | same output | not reached | not reached |

Right-patient held back in all, today -> rerun: documents dev 0 -> 0, own clean 10 -> 10, spliced 9 -> 10, fax 16 -> 14, chart 1 -> 1; pages dev 0 -> 0, own clean 27 -> 27, spliced 25 -> 27, fax 37 -> 33, chart 2 -> 2; invented test 302 of 2,400 (all held back by today's reader too).

### Why the mark is missed
The program happened to give two invented patients **the same birth date**, with different names and numbers, in a packet without a running header. The other patient's page came out "ok".
- When a packet has no running header, its own patient is taken from the largest group of pages that agree on **one** identifier. The other patient's page joins that group through the birth date, so its own name and number become part of the packet's identity, and it then agrees with itself.
- **This is an existing weakness, not one the change made.** Checked on invented lines: when the page is in a form today's reader reads, today's pipeline also says "ok". The change makes it matter more, because more pages can be read: here today's reader said "none" and the new one says "ok".
- The case came up in the family added for the rerun. The older "another patient" family leaves such pairs out; the new family did not. That is a gap in how the test was written. It showed something real, so the miss stands.

### What stays
- **Known limit:** 95 accepted facts from another patient on spliced.
- **Known limit, new:** in a packet without a running header, a page of another patient **with the same birth date** can be taken for the patient's own. How often this happens in real packets has not been measured.
