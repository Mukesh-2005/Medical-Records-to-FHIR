"""The data passed between stages. A Fact carries its provenance from the moment it is created."""
import dataclasses
import json
import os
from dataclasses import dataclass, field

KINDS = ('demographic', 'encounter', 'condition', 'medication', 'allergy', 'procedure', 'lab', 'vital', 'immunisation', 'provider', 'date')
CONTEXTS = ('affirmed', 'negated', 'family', 'historical', 'uncertain')


@dataclass
class Fact:
    fact_id: str
    kind: str
    # where it came from
    packet_id: str
    doc_id: str
    page: int                       # page of the packet PDF, counted from 1
    span_start: int                 # page_text[span_start:span_end] == source_text
    span_end: int
    source_text: str
    # what it says
    value: dict                     # lab/vital: name, value, unit | medication: name, strength, route, frequency | others: name
    date: str = None
    context: str = 'affirmed'
    section: str = None             # the heading category the mention sits under (medspaCy's default headings), when known
    marks: list = field(default_factory=list)   # 'unit_repaired', 'date_inferred' ... send the fact to review (s7_review.MARK_REASONS); 'read_from_scan' only shows
    text_source: str = 'ocr'        # which text the span refers to: 'ocr' or 'text_layer' (the page's record in extract_pages.json)
    # how it was found and coded
    extraction_method: str = ''
    extraction_confidence: float = 0.0
    code_system: str = None
    code: str = None
    mapping_method: str = 'unmapped'
    mapping_confidence: float = 0.0
    code_name: str = None           # the official name of the assigned code
    code_version: str = None        # the vocabulary release the code was looked up in
    code_candidates: list = field(default_factory=list)   # several codes fit: none is assigned, they are kept for review
    # a condition's ICD-10-CM code, beside its SNOMED code. A derived one is a suggestion: never accepted on its own
    icd10: str = None
    icd10_name: str = None
    icd10_method: str = None        # 'derived, unverified' (from the SNOMED code through Athena), or how the printed name matched
    icd10_confidence: float = 0.0
    icd10_version: str = None
    # set by the review stage; nothing is accepted until it has passed
    status: str = 'review'
    review_reasons: list = field(default_factory=list)
    # Stage 7 record fields (Step 2.8): which FHIR element the fact became, how well its page was read, which rules judged it, and when
    fhir_target: str = None         # 'bundle.json: Observation.valueQuantity (resource <id>)', or 'not written: <reason>'
    ocr_confidence: float = None    # mean OCR confidence (0-100) of the page, when the fact quotes OCR text; None when it quotes the PDF's own text
    threshold_version: str = None   # fingerprint of the thresholds and accepted-code list that decided the status (s7_review.THRESHOLD_VERSION)
    processed_at: str = None        # UTC time of the review check; the one field that differs between two runs of the same input
    # docs/POLICY.md: links only, nothing is removed
    merge_id: str = None            # the fact_id whose record this mention is part of (that fact carries its own id here); None: on its own
    conflicts: list = field(default_factory=list)   # ids of the conflicts this mention is a side of (conflicts.csv)


FACT_COLUMNS = [f.name for f in dataclasses.fields(Fact)]


COPY_FATE = 'kept, suspected copy of page '          # Phase 3 item 3: the page stays; its facts wait for a person


def is_read(fate):
    """Is the page one that facts are read from: in a document, whether or not it looks like a copy of another page?"""
    return fate == 'in document' or fate.startswith(COPY_FATE)


def write_json(path, obj):
    """Written beside the target and then renamed, so that a run stopped halfway never leaves a half-written file under this name."""
    with open(path + '.part', 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o))
    os.replace(path + '.part', path)


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def inside(path, folder):
    """True when `path` is `folder` or lies under it, however it is spelled (relative, other case, junction, subst drive, share)."""
    full = os.path.realpath(path)
    root = os.path.realpath(folder)
    a, b = os.path.normcase(full), os.path.normcase(root).rstrip('\\/')
    if a == b or a.startswith(b + os.sep):
        return True
    if not os.path.isdir(root):
        return False
    while True:
        try:
            if os.path.samefile(full, root):
                return True
        except OSError:                 # does not exist yet: look at its parent
            pass
        parent = os.path.dirname(full)
        if parent == full:
            return False
        full = parent
