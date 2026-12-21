"""SWITCHED OFF (ENABLED = False): it missed its pass mark, FAILURES I48. Kept so that the scorer can still measure it.

Phase 2 Step 2.2: a page keeps the type Stage 1 suggests only if the page itself shows that type; otherwise it is "other".

Signal: signs of what a document is for (the sections and fields it exists to carry) and its ordinary name. These follow from the
document's job, not from one hospital's template, so they should hold on a packet from a different hospital.

This runs AFTER Stage 1 has split the packet. It never changes which pages are in which document, never drops a page, and can only
turn a suggested type into "other" (never into a different one of the seven).

A page keeps type T when
  - it shows at least two different signs of T, one of them strong (weight 2 or more), or
  - T is lab_report and it has at least three result rows (name, number, then a concentration-style unit or a low-high range), or
  - its page number continues from the page before it in the same document (3 after 2), and that page kept T.

Sign list: the keyword rules of tools/stage1_round.py (written from the document types before any scoring), minus four pieces that
were the wording of my own generator's layouts or a layout title that usually means something else:
  "intake" (elsewhere mostly fluid or food intake), "progress notes" (usually doctors' notes), "(cover)" on its own, "call us".
"""
import re

ENABLED = False          # the pipeline uses Stage 1's suggested type; do not switch on without a new pass mark

CHECKED_TYPES = ('lab_report', 'discharge_summary', 'radiology_report', 'intake_form', 'insurance', 'cover_sheet', 'nursing_note')

SIGNS = {
    'lab_report': [(r'reference range', 2), (r'specimen', 2), (r'laboratory', 2), (r'collected', 1), (r'mg/dl', 1), (r'\bwbc\b', 1),
                   (r'hemoglobin', 1), (r'accession', 1), (r'\bflag\b', 1), (r'\bpanel\b', 1), (r'\bunits?\b', 1)],
    'discharge_summary': [(r'discharge diagnos', 2), (r'hospital course', 2), (r'discharge medications', 2), (r'discharge summary', 2),
                          (r'admission date', 1), (r'discharge date', 1), (r'attending', 1), (r'disposition', 1), (r'length of stay', 1)],
    'radiology_report': [(r'impression', 2), (r'findings', 2), (r'technique', 2), (r'radiolog|imaging', 2), (r'comparison', 1),
                         (r'\bexam\b', 1), (r'x-ray', 1), (r'echocardiogra', 1), (r'\bct\b', 1), (r'\bmri\b', 1)],
    'intake_form': [(r'marital status', 2), (r'medical history|past health', 2), (r'emergency contact', 2), (r'registration|face sheet', 2),
                    (r'patient information', 1), (r'allergies', 1), (r'date of birth|\bdob\b', 1), (r'signature', 1)],
    'insurance': [(r'member id', 2), (r'coverage', 2), (r'authorization|approval', 2), (r'\bpolicy\b', 1), (r'\bclaim\b', 1), (r'group #', 1),
                  (r'deductible', 1), (r'benefits', 1), (r'copay', 1), (r'insurance|health plan', 1)],
    'cover_sheet': [(r'\bfax\b|facsimile', 2), (r'pages \(including cover\)', 3), (r'confidentiality notice', 2), (r'please reply', 2),
                    (r'comments:', 1), (r'\bto:', 1), (r'\bfrom:', 1), (r'\battn', 1), (r'urgent', 1)],
    'nursing_note': [(r'nursing', 2), (r'nurse|\brn\b', 1), (r'shift', 1), (r'c/o', 1), (r'nkda', 1), (r'denies', 2), (r'vitals?', 1),
                     (r'fam hx|\bhx\b', 1), (r'\bgiven\b', 1)],
}
_SIGNS = {t: [(re.compile(p, re.I), w) for p, w in signs] for t, signs in SIGNS.items()}

_NUMBER = r'\d+(?:\.\d+)?'
_UNIT = r'(?:(?<![A-Za-z])(?:[munpµ]?g|[munpµ]?mol|mEq|m?IU|[mu]?U|K|M|cells|mm)\s?/\s?(?:d[lL]|m?[lL]|[uµ][lL]|mm3|h(?:r|pf)?)(?![A-Za-z])|(?<![A-Za-z])fL(?![A-Za-z]))'
_ROW_START = re.compile(r'^\W*[A-Za-z][A-Za-z]+.*?(?<![\w./-])[<>]?' + _NUMBER + r'(?![\w./-])')
_UNIT_RX = re.compile(_UNIT)
_RANGE_RX = re.compile(r'(?<![\d./-])(' + _NUMBER + r')\s*[-–—]\s*(' + _NUMBER + r')(?![\d./-])')


def printed_rows(page):
    """The page's words put back into printed lines by their height on the page (table columns arrive as separate blocks)."""
    words = sorted(page['words'], key=lambda w: w[1] + w[3] / 2)
    if not words:
        return []
    tall = sorted(w[3] for w in words)[len(words) // 2]
    rows, at = [], None
    for w in words:
        middle = w[1] + w[3] / 2
        if at is None or middle - at > 0.6 * tall:
            rows.append([])
            at = middle
        rows[-1].append(w)
    return [' '.join(w[5] for w in sorted(r, key=lambda w: w[0])) for r in rows]


def is_result_row(line):
    start = _ROW_START.search(line)
    if not start:
        return False
    if _UNIT_RX.search(line, start.end() - 1):
        return True
    return any(float(m.group(1)) < float(m.group(2)) for m in _RANGE_RX.finditer(line, start.end()))


def shows(kind, text, lines):
    """Does this page, on its own, show the type?"""
    found = [w for rx, w in _SIGNS.get(kind, []) if rx.search(text)]
    if len(found) >= 2 and max(found) >= 2:
        return True
    return kind == 'lab_report' and sum(map(is_result_row, lines)) >= 3


def label_pages(documents, records, ocr_pages, counter):
    """{page: its type or 'other'} for every page that is in a document.

    documents: Stage 1's documents (pages, type). records: Stage 1's page records. ocr_pages: the OCR pages (word boxes).
    counter: Stage 1's reader of a page's own page number, returning (x, total) or None."""
    record = {r['page']: r for r in records}
    words = {p['page']: p for p in ocr_pages}
    labels = {}
    for d in documents:
        before = None                                   # (page, kept) of the page before, inside this document
        for p in d['pages']:
            kept = shows(d['type'], record[p]['text'], printed_rows(words[p]))
            if not kept and before and before[1]:
                a, b = counter(record[before[0]]), counter(record[p])
                kept = bool(a and b and b[0] == a[0] + 1)
            labels[p] = d['type'] if kept else 'other'
            before = (p, kept)
    return labels


def document_type(suggested, pages, labels):
    """A document keeps the suggested type if at least half of its pages show it."""
    return suggested if 2 * sum(labels[p] == suggested for p in pages) >= len(pages) else 'other'
