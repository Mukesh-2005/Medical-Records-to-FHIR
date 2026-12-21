"""Phase 2 Step 2.4: the naive extraction baseline the brief asks for. Patterns fixed BEFORE any score (owner-approved design, 2026-12-10).

The whole packet is treated as ONE document: no page types, no splitting, no dictionary, no coding, no negation handling. It reads
each page's plain text line by line with the fixed patterns below. It is a floor to beat, not a candidate for the pipeline.

Step 2.5's extractor must NOT reuse this file's patterns or lists, and the gold builder (tools/ood/gold_build.py) must not either.

Patterns (signal and why they should hold at another hospital: they follow from how records print facts in plain English, not from
one template):
  1. a result line: words, then a number, then a unit shaped like mg/dL, mmol/L, %, mmHg, bpm, kg, cm ... -> a vital sign if the
     words name a common vital (blood pressure, heart rate, pulse, respiratory rate, temperature, weight, height, BMI, oxygen
     saturation, pain score), otherwise a lab result. A blood pressure "120/80" becomes two vital signs.
  2. a medicine line: one to three words followed by a strength (number and mg, mcg, g, mL, units or IU) -> a medication.
  3. a section heading (diagnoses, problems, conditions, history; allergies; procedures; immunizations; medications) -> every item
     after it (rest of the heading line, then the lines up to a blank line or the next heading), split on semicolons, is a fact of
     that kind.
  4. a date on the same line, in one of three printed styles, is attached to the fact.
Every fact is returned as affirmed. Words like "none" or "no known allergies" are not facts.
"""
import datetime
import re

_UNIT = (r'(?:%|mmHg|bpm|/min|/10|kg/m2|kg/m²|[A-Za-zµ]{1,4}(?:\^?\d+)?(?:/[A-Za-zµ0-9^*.{}]{1,8})+|'
         r'kg|cm|lbs?|in|°[CF]|mm|fL|pg|IU|U|mg|mcg|ug|g|mL|ml|L)')
_BARE_STRENGTH = {'mg', 'mcg', 'ug', 'g', 'ml', 'l', 'iu', 'u'}
_RESULT = re.compile(r"^\W*(?P<name>[A-Za-z][A-Za-z ,'()\-]{1,48}?)\s*[:\-]?\s+(?P<v1>[<>]?\d+(?:\.\d+)?)(?:/(?P<v2>\d+(?:\.\d+)?))?\s*(?P<unit>" + _UNIT + r')(?![A-Za-z])')
_MEDICINE = re.compile(r'(?P<name>[A-Za-z][A-Za-z\-]+(?: [A-Za-z\-]+){0,2}) (?P<dose>\d+(?:\.\d+)?)\s?(?P<unit>mg|mcg|g|mL|units?|IU)(?![A-Za-z/])')
_VITAL = re.compile(r'blood pressure|\bbp\b|heart rate|pulse|respiratory rate|respiration|temperature|weight|height|\bbmi\b|body mass|oxygen saturation|spo2|pain score', re.I)
_HEADINGS = (
    ('condition', r'(?:principal |secondary |discharge |admission )?diagnos(?:is|es)|problem list|active problems|problems|conditions?|medical history|past history'),
    ('allergy', r'allerg(?:y|ies)'),
    ('procedure', r'procedures?|operations?|surgical history'),
    ('immunization', r'immunizations?|vaccinations?|vaccines?'),
    ('medication', r'(?:current |discharge |home )?medications?|medicines|prescriptions?'),
)
_HEADING = re.compile(r'^\s*(?P<h>' + '|'.join(f'(?P<{k}>{p})' for k, p in _HEADINGS) + r')\b[^:\n]{0,20}:?\s*(?P<rest>.*)$', re.I)
_OTHER_HEADING = re.compile(r'^\s*[A-Z][A-Za-z /]{2,30}:\s*\S*')
_NOTHING = {'none', 'nil', 'n/a', 'na', 'nkda', 'no known allergies', 'none recorded', 'no known drug allergies', 'none known'}
_DATES = (re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b'), re.compile(r'\b(\d{4})-(\d{2})-(\d{2})\b'),
          re.compile(r'\b([A-Z][a-z]{2}) (\d{1,2}), (\d{4})\b'))


def line_date(line):
    for n, rx in enumerate(_DATES):
        m = rx.search(line)
        if not m:
            continue
        try:
            if n == 0:
                return datetime.date(int(m[3]), int(m[1]), int(m[2])).isoformat()
            if n == 1:
                return datetime.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
            return datetime.datetime.strptime(f'{m[1]} {m[2]}, {m[3]}', '%b %d, %Y').date().isoformat()
        except ValueError:
            continue
    return None


def _fact(kind, name, page, line, value=None, unit=None):
    return dict(kind=kind, name=name.strip(' ,:-'), value=value, unit=unit, date=line_date(line), page=page, context='affirmed')


def _clean_item(item):
    item = re.sub(r'^[\s\-*•\d.)]+', '', item).strip()
    item = re.sub(r'\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{4}-\d{2}-\d{2}\b|\b[A-Z][a-z]{2} \d{1,2}, \d{4}\b', '', item).strip(' ,;:-')
    return item


def extract_page(page, text):
    facts, section = [], None
    for line in text.splitlines():
        if not line.strip():
            section = None
            continue
        m = _HEADING.match(line)
        r = _RESULT.match(line)
        a_result = bool(r) and r.group('unit').lower() not in _BARE_STRENGTH
        if m:
            section = next(k for k, _ in _HEADINGS if m.group(k))
            rest = m.group('rest')
            items = [rest] if rest.strip() else []
        elif section and not a_result and not _OTHER_HEADING.match(line) and len(line) <= 80:
            items = [line]
        else:
            section, items = (None if _OTHER_HEADING.match(line) else section), []
        for chunk in items:
            for item in re.split(r';', chunk):
                item = _clean_item(item)
                if item and item.lower() not in _NOTHING and not re.fullmatch(r'[\d.\s/:-]+', item) and len(item) <= 70:
                    facts.append(_fact(section, item, page, chunk))
        if a_result:
            name, unit = r.group('name'), r.group('unit')
            kind = 'vital_sign' if _VITAL.search(name) else 'lab_result'
            if r.group('v2') and kind == 'vital_sign':
                facts.append(_fact(kind, 'systolic blood pressure', page, line, r.group('v1'), unit))
                facts.append(_fact(kind, 'diastolic blood pressure', page, line, r.group('v2'), unit))
            elif not r.group('v2'):
                facts.append(_fact(kind, name, page, line, r.group('v1'), unit))
        for med in _MEDICINE.finditer(line):
            if section == 'medication' and items:
                break                                                      # already taken as a listed item
            if not a_result:
                facts.append(_fact('medication', f"{med.group('name')} {med.group('dose')} {med.group('unit')}", page, line))
    return facts


def extract(pages):
    """pages: [(page number, text)] -> facts, the whole packet read as one document."""
    return [f for page, text in pages for f in extract_page(page, text)]
