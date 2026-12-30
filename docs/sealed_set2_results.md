# Second sealed set: the result (owner's run, 2026-12-30, BLIND, run once)

Frozen version `a1a17af050d52934` (`docs/combined_frozen.json`), scorer of the first set unchanged. 1 packet, 12 pages, 94 distinct facts. Figures as reported by the owner; Claude did not open the set.

| | Facts found | Precision |
|---|---|---|
| Rules only | 40.4% | 66.7% |
| **Combined (this one decides)** | **54.3%** | **81.0%** |
| LLM alone, for information | 54.3% | 78.5% |

| Mark, fixed before the run | Result |
|---|---|
| **S1** combined finds at least 75% | **MISSED: 54.3%** |
| S2 combined precision at least 60% | met: 81.0% |
| S3 to S8, and S10 (cost at most $0.50: $0.07) | met |
| S9 validator errors, 0 | met: 0 |
| S11 at least 95% of the accepted facts right, the hand check decides | met: the owner found 0 really wrong, so 2 of 2. **Far too few to prove much** |

**Decision (owner):** the LLM reader stays **experimental and off by default**. No more pipeline changes, and the set is not run again.

- The combined version finds 13.9 points more than the rules, with 14.3 points more precision.
- It finds no more than the LLM alone (54.3% both).
- The LLM alone found 85.1% on the first sealed set and 54.3% here. Two packets are too few to say what to expect on a third.
- 11 of the 12 pages were sent to the LLM, although the PDF has no blank page. Which page was left out, and why, is not known to Claude: the owner's command `scripts\set2_missed.cmd` shows it.

**Added 2026-12-30, after the test, when the owner made this packet public as the sample of the release.** The figures above stay as recorded. The packet can never be a blind test again. In a run of the released version on it, the accepted facts are one vaccine and normal saline (twice). **The vaccine has a wrong date:** page 2 prints 27 February 2025 for it, the fact says 11 June 2022, the date of the other vaccine in the same sentence. Dates are not scored, so S11 did not see this. "Right" in S11 means the name.

**Added 2026-12-30, from the owner:**
- The documents and the answer key were written with Gemini and checked by the owner, partly with ChatGPT.
- Looked at after the test (decides nothing): the combined version found 46 of 56 facts on the pages that were not scanned, and 5 of 38 on the scanned document (together 51 of 94 = 54.3%). Tesseract read none of the 20 numbers in its two ruled tables.
- The hand check of the accepted facts looked at name and number, not at dates and units. That also holds for the 24 of 24 of the first set.
