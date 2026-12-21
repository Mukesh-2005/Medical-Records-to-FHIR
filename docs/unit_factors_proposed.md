# Unit conversion factors, Step 2.6e: APPROVED and in use since 2026-12-13 (src/extractor/vocab/unit_factors.json)

Direction proposed: into the usual US unit; the printed value and unit always stay. Factor = molar mass / 10 (mg/dL per mmol/L),
molar mass / 10000 (mg/dL per umol/L), molar mass / 10 (ug/dL per umol/L). Molar masses: PubChem (PUG REST, MolecularWeight, read 2026-12-13).
Cross-check: Labcorp, "SI Unit Conversion Table", https://www.labcorp.com/resource/si-unit-conversion-table (it prints the reverse figure).

| # | substance | from | to | multiply by | molar mass g/mol (PubChem) | Labcorp: from "to" back into "from" |
|---|---|---|---|---|---|---|
| 1 | glucose | mmol/L | mg/dL | 18.016 | 180.16 (C6H12O6) | 0.0555 |
| 2 | creatinine | umol/L | mg/dL | 0.011312 | 113.12 (C4H7N3O) | 88.4 |
| 3 | urea nitrogen (from urea) | mmol/L | mg/dL | 2.8014 | 28.014 (2 N per urea) | 0.357 |
| 4 | cholesterol: total, HDL, LDL | mmol/L | mg/dL | 38.67 | 386.7 (C27H46O) | 0.0259 |
| 5 | triglycerides | mmol/L | mg/dL | 88.54 | 885.4 (triolein, a convention) | 0.0113 |
| 6 | calcium | mmol/L | mg/dL | 4.008 | 40.08 | 0.25 |
| 7 | magnesium | mmol/L | mg/dL | 2.4305 | 24.305 | 0.4114 |
| 8 | phosphate, as phosphorus | mmol/L | mg/dL | 3.0974 | 30.974 | 0.323 |
| 9 | uric acid | umol/L | mg/dL | 0.016811 | 168.11 (C5H4N4O3) | 0.059 (for mmol/L) |
| 10 | bilirubin | umol/L | mg/dL | 0.05847 | 584.7 (C33H36N4O6) | 17.1 |
| 11 | iron | umol/L | ug/dL | 5.584 | 55.84 | 0.179 |
| 12 | sodium, potassium, chloride, carbon dioxide | mmol/L | meq/L | 1 (exact: one charge) | - | 1 |
| 13 | hemoglobin, albumin, total protein | g/L | g/dL | 0.1 (exact: metric) | - | 10 (albumin, protein) |

A factor would apply only to a fact with an ACCEPTED LOINC code of that substance in blood, serum or plasma.
