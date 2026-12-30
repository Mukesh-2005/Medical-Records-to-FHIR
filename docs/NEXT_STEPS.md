# Next steps

Nothing here is built or promised. The order is the order we would work in. Any change needs new blind packets: both sealed sets are used up, and one of them is now the public sample.

| | What | What we know today | What is needed |
|---|---|---|---|
| 1 | **Whose page is it?** (the identity change) | 95 accepted facts of another patient got through in the practice packets, because birth dates like `04-OCT-1956` and numbers like `H-1234567` are not read. A change that reads more formats brought the 95 down to 0 there, but it failed one of its own marks: 1 of 600 invented pages of another patient passed, because both patients had the same birth date. It is off | Read more formats **together with** a repair for equal birth dates. One without the other lets more pages through |
| 2 | **RapidOCR on faxed tables** | It raised labs found on dev from 149 to 309 of 334, but got only 28 of 60 values right on faxed drawn tables, and 81.2% over all styles where 90% was needed. It is off | Find out why rows whose number was read are still not taken (21 of 41 missed rows), keep blood pressure halves of two readers apart, and put the spaces back into names |
| 3 | **Visits and doctors** | Not read at all. The bundle holds an empty placeholder visit | Readers for visit dates, visit type and doctor names; then real Encounter and Practitioner resources |
| 4 | **Abbreviations** | 0 of 14 common ones found (HTN, MI, COPD and others); misspellings 0 of 3 | A checked list of abbreviations, used only where the meaning is clear: "MI" can mean more than one thing |

**Also important: wrong dates on accepted facts.** When one sentence gives two vaccines with two dates, the wrong date can be taken, and the vaccine is still accepted (seen on the public sample). Until this is repaired, check every date.

Smaller open points: pages held back for another patient are not shown in the review list; LOINC codes for short test names such as "Glucose"; an "other" page type; dates of results; facts in running sentences. The full list with a guess of the work is in `docs/final_audit.md`.
