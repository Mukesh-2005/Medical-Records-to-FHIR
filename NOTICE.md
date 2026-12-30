# Licences and third-party material

The code of this repository is **AGPL-3.0-only** (`LICENSE`). The first public version (21 December 2026) was published under the MIT licence; copies taken then keep that licence for our own files. This list was made from the licence details inside the installed packages. It is not legal advice.

No dataset, real patient record, code table or validator is included here. The repository does hold our own trained page model and one invented sample packet, both described below.

## Libraries the pipeline uses

| Library | Version | Licence |
|---|---|---|
| **PyMuPDF** | 2.1 | **AGPL-3.0, or a commercial licence from Artifex**. This is why our code is AGPL-3.0 |
| NumPy | 2.4.6 | BSD-3-Clause (parts: 0BSD, MIT, Zlib, CC0) |
| scikit-learn | 1.9.1 | BSD-3-Clause |
| sklearn-crfsuite, python-crfsuite | 0.5.0, 0.9.12 | MIT |
| opencv-python | 5.1.0.95 | Apache-2.0 |
| Pillow | 13.0.0 | MIT-CMU |
| psutil | 7.2.2 | BSD-3-Clause |
| anthropic (only with `--llm`) | 1.1.0 | MIT |
| rapidocr-onnxruntime (only with `CHANGE9_RAPID`) | 1.4.4 | Apache-2.0 |
| onnxruntime | 1.32.0 | MIT |
| medspaCy, PyRuSH (second environment) | 1.3.1, 1.0.13 | MIT |
| spaCy (second environment) | 3.7.6 | MIT |

For making test pages, charts and tests: ReportLab 5.1.0 (BSD), Matplotlib 3.11.2 (Matplotlib licence, PSF style), pytest 9.2.0 (MIT). Each library brings others with it; those we saw are MIT, BSD, Apache-2.0, PSF, MPL-2.0 (tqdm) or similar. `pip` shows the full list.

## Programs and models

| What | Licence | Here? |
|---|---|---|
| Tesseract OCR 5.4.0 and its English data | Apache-2.0 | no, install it yourself |
| PP-OCR models inside the rapidocr package | Apache-2.0 (PaddleOCR) | no, they come with the package |
| HL7 FHIR validator | Apache-2.0 | no, get it from HL7 |
| scispaCy with its `bc5cdr` model, and Stanza | Apache-2.0 (code); a model may have further terms from its training data | no, only used in a comparison |
| `claude-sonnet-5` | paid service, Anthropic's terms | no, called only with `--llm` |
| **Our page model `models/stage1_all.pkl`** | AGPL-3.0-only, like our code | **yes** |

**What our page model was trained on.** Only synthetic pages: 132 bundles, made from 44 Synthea patients in 3 layouts of our own. No practice note, blind page or real record was used. It finds the page type and where a document starts.

- **It contains invented patient names.** Its word list (32,140 entries) was learned from the printed pages, so it holds names, record numbers and dates of the synthetic Synthea patients. None of them is a real person.
- Its medicine, lab and condition words also come from those pages. It was not built from a code list.
- **A `.pkl` file can run code when it is opened.** Open it only if you trust this repository. SHA-256: `bfedcd6eb80fa92589eb54b36a3da181a6a3fefb6d36ba66cea6d5a7a2c80f3d`. It needs scikit-learn 1.9.1, the version in `requirements.txt`.

**The sample** (`sample/sample_packet.pdf`): 12 pages, written with Gemini and checked by the project owner, partly with ChatGPT. Everyone in it is invented. It was blind test 2 and is public now, so it can never be a blind test again.

## Data and code lists

- **Synthea** (Apache-2.0): the synthetic patients behind our own pages. Not included.
- **SNOMED CT, LOINC, RxNorm, CVX, UCUM**: licensed by their owners. **No table is included.** Single names and codes appear in examples and tests. The code builds its index from a download you make yourself, under your own licence, for example from OHDSI Athena.
- **LOINC**: this material contains content from LOINC (http://loinc.org). LOINC is copyright (c) 1995-2025 Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license.
- **Two outside sets of synthetic documents** were used for testing. They are called `benchmark_a` and `source_b` in the code. None of their files are included.
- **96 practice notes** were used for testing. Their source and terms were not written down. None of their text is included.
- **The LLM prompt** (`src/extractor/llm_prompt.json`) comes from an earlier project of the same owner, published under the MIT licence.
- The word lists in `src/extractor/vocab` were written for this project.
