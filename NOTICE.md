# Third-party material

This repository holds code, documents and tests only. It does not contain any dataset, any patient record, or any terminology file.

- **Synthea** (https://github.com/synthetichealth/synthea), Apache-2.0: the synthetic patient generator whose records the document generators in `tools/docgen` and
  `tools/render_*.py` turn into PDFs. Synthea itself is not included.
- **Terminologies** (SNOMED CT, LOINC, RxNorm, CVX, UCUM and the like) are licensed by their owners. **No vocabulary tables are included.** SNOMED CT concept names
  appear only as they are used in Synthea data (for example in sample content and test examples), never as a table or extract of the terminology. The code builds its own
  lookup index from a vocabulary download that you obtain yourself (for example from OHDSI Athena, under your own licence); `tools/build_code_index.py` and
  `tools/build_name_lists.py` read it from the folder named in `paths.json`. The small word lists in `src/extractor/vocab` were written for this project.
- **Outside document sources**: the evaluation tools under `tools/ood` were used with public synthetic-document sources. They are called `benchmark_a` and
  `source_b` in the code; none of their files are included, and you must obtain them under their own licences if you want to rerun those tools.
- **LOINC**: some LOINC codes and names appear in the document generators and tests. This material contains content from LOINC (http://loinc.org). LOINC is copyright
  (c) 1995-2025 Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at
  http://loinc.org/license.
- **Python packages** are listed in `requirements.txt`; each keeps its own licence.
