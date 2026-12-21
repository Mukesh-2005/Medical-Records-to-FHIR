"""Phase 3 item 1: who does each page belong to? (docs/phase3_design.md, item 1; FAILURES I95)

Signals (general conventions of how a clinical page prints its patient, not a layout or a vendor):
  - a birth date next to a birth label ("Date of birth", "DOB", "Born"), on the same line or in the value row just below a label row;
  - an ID number next to "MRN", "Medical record no.", "Patient ID" (a UUID or a number; compared only with an ID of the same form);
  - a full name next to "Patient name", "Subject", "Holder", in a "Name - DOB date" banner or in a "Name (DOB: date)" phrase;
  - a full name after a plain "Patient:" or "Name:" (colon required; not "Drug Name:", not "... of patient:"), when nothing, an ID, a birth
    label or a number follows it;
  - a value printed BEFORE its label, as captioned form boxes do ("1970-01-31 [2] Birth date"): only when the label has no value after it, the
    whole start of the line is that one name, date or ID, and a short field code stands between them or the label ends the line.
  Free text is never read for a name (a relative named in a history is not the patient), a bare "Name" label is not used.
The packet's reference identity is the running header's identity when a line repeated on at least 80% of the pages names one, else the identity
printed on most pages (at least 60% of the pages that print one). Chrome lines (repeated on at least 80% of the pages) are removed from every
page before its own identity is read: a running header names the packet's patient, not the page's.

Owner's rule (2026-12-16): a page that disagrees with the reference on a strong identifier (birth date, ID, full name) while NO identifier agrees
is QUARANTINED; one identifier agrees and another disagrees: IDENTITY CONFLICT (review). A quarantined page is never deleted.

Day and month (docs/POLICY.md K1; owner 2026-12-17): a numeric date such as 07/10 can be read two ways. Its order is taken from the OTHER
numeric dates of the SAME document only (a part above 12 can only be a day). A birth date that agrees with the packet's only under a reading that
the document does not show, or in a document that shows no order (or both), is an IDENTITY CONFLICT, never 'ok'. Signal: the digits of the
document's own dates; no country or layout is assumed. A swap alone never quarantines a page: it is a possible reading, not a clear disagreement.
"""
import collections
import datetime
import re
import unicodedata

CHROME_SHARE = 0.80          # a line on this share of the pages is chrome
MAJORITY_SHARE = 0.60        # the reference cluster must hold this share of the identity-bearing pages
MIN_PAGES_FOR_CHROME = 5

MONTHS = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}
YEARS = range(1880, datetime.date.today().year + 2)

ISO = re.compile(r'(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)')
NUM = re.compile(r'(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)')
MON1 = re.compile(r'(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?!\d)')
MON2 = re.compile(r'(?i)(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(\d{4})(?!\d)')

BIRTH = re.compile(r'(?i)\b(?:date\s+of\s+birth|birth\s*date|birthday|d\.?\s?o\.?\s?b\b\.?|born)\b')
RELATIVE = re.compile(r'(?i)(mother|father|spouse|wife|husband|son|daughter|parent|guardian|contact|sibling|brother|sister|kin|employer|physician|doctor)\W*(?:\w+\W+){0,3}$')
IDLABEL = re.compile(r'(?i)\b(?:mrn|medical\s+record\s+(?:no|number|#)|record\s+(?:no|number)|patient\s+(?:id|identifier|no)|chart\s+(?:no|number))\b\.?')
UUID = re.compile(r'(?i)\b[0-9a-f]{8}\s?-\s?[0-9a-f]{4}\s?-\s?[0-9a-f]{4}\s?-\s?[0-9a-f]{4}\s?-\s?[0-9a-f]{12}\b')
NUMID = re.compile(r'(?<![\w\-])(?=[A-Za-z]*\d)[A-Za-z0-9]{5,16}(?![\w\-])')
NAMELABEL = re.compile(r'(?i)\b(?:patient(?:\'s)?\s+name|name\s+of\s+patient|member\s+name|resident\s+name|client\s+name|subject|holder)\b')
CAP = r"[A-Z][A-Za-z'\-\.]{1,}"
NAME_TOKENS = re.compile(rf"^((?:{CAP}[ \t]+){{1,3}}{CAP})(?=[ \t]|$|[,;(\[])")
LOOSE_TOKENS = re.compile(rf"^({CAP}(?:[ \t]+{CAP}){{0,5}})")
BANNER = re.compile(rf"^\s*(?P<name>{CAP}(?:[ \t]+{CAP}){{1,3}}|{CAP},[ \t]*{CAP}(?:[ \t]+{CAP}){{0,2}})[ \t]*[-–—]?[ \t]*(?:\(|\b)(?i:DOB|D\.O\.B\.?|date of birth)\b")
PAREN = re.compile(rf"((?:{CAP}[ \t]+){{1,3}}{CAP})[ \t]*\([ \t]*(?i:date of birth|DOB|born)\b")
WEAKLABEL = re.compile(r'(?i)^(?:subject|holder)$')
# The plain form labels "Patient:" and "Name:". The colon stays outside the match, so a value printed before them is never taken. A word in front
# makes it another field: "Drug Name:", "Provider Name:", "Signature of patient:" ("Patient name:" is NAMELABEL's).
PLAINLABEL = re.compile(r'(?i)\b(?:patient|name)(?=\s*:)')
QUALIFIED_NAME = re.compile(r'[A-Za-z\'’)\]]\s*$')
QUALIFIED_PATIENT = re.compile(r'(?i)\b(?:of|to|the|a|an|for|by|with|from)\s*$')
NOT_NAME = {'form', 'consent', 'record', 'summary', 'report', 'services', 'service', 'clinic', 'hospital', 'center', 'centre', 'department', 'health', 'medical',
            'request', 'referral', 'discharge', 'history', 'notes', 'information', 'details', 'response', 'and', 'of', 'the', 'for', 'at', 'to', 'patient', 'name', 'date',
            'dob', 'mrn', 'registry', 'holder', 'subject', 'number', 'no', 'id', 'birth', 'age', 'sex', 'address', 'phone', 'insurance', 'plan', 'visit', 'page', 'sheet',
            'example', 'sample', 'test', 'results', 'result', 'order', 'orders', 'care', 'sources', 'routing', 'contact', 'return', 'clinical', 'context'}
TITLES = {'mr', 'mrs', 'ms', 'miss', 'dr', 'prof', 'jr', 'sr', 'ii', 'iii', 'iv'}


def _fold(s):
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()


def dates_in(text):
    """[(start, ISO date candidates)]: a day/month pair that can be read both ways gives both."""
    found = []
    for m in ISO.finditer(text):
        y, mo, d = map(int, m.groups())
        found.append((m.start(), {(y, mo, d)}))
    for m in NUM.finditer(text):
        a, b, y = map(int, m.groups())
        found.append((m.start(), {(y, mo, d) for mo, d in ((a, b), (b, a))}))
    for m in MON1.finditer(text):
        found.append((m.start(), {(int(m.group(3)), MONTHS[m.group(1).lower()[:3]], int(m.group(2)))}))
    for m in MON2.finditer(text):
        found.append((m.start(), {(int(m.group(3)), MONTHS[m.group(2).lower()[:3]], int(m.group(1)))}))
    out = []
    for start, cands in sorted(found):
        ok = set()
        for y, mo, d in cands:
            try:
                datetime.date(y, mo, d)
            except ValueError:
                continue
            if y in YEARS:
                ok.add(f'{y:04d}-{mo:02d}-{d:02d}')
        if ok:
            out.append((start, ok))
    return out


def day_month_orders(text):
    """{'dmy', 'mdy'}: the orders the numeric dates of `text` show. Only a date with one part above 12 shows one."""
    out = set()
    for m in NUM.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            out.add('dmy')
        if b > 12 >= a:
            out.add('mdy')
    return out


def _readings(candidates, text, order):
    """A date with two readings, read in `order` ('dmy' or 'mdy'), from the digits it was printed with; else as it is."""
    if len(candidates) != 2 or order is None:
        return candidates
    for m in NUM.finditer(text):
        a, b, y = map(int, m.groups())
        both = {f'{y:04d}-{mo:02d}-{d:02d}' for mo, d in ((a, b), (b, a)) if 1 <= mo <= 12}
        if both == candidates:
            mo, d = (a, b) if order == 'mdy' else (b, a)
            return {f'{y:04d}-{mo:02d}-{d:02d}'}
    return candidates


def _norm_id(raw):
    s = re.sub(r'[^0-9a-z]', '', raw.lower())
    return ('uuid' if len(s) == 32 else 'num' if s.isdigit() else 'alnum'), s


def name_key(raw):
    """(first, last, all tokens) from 'First Middle Last' or 'Last, First Middle'; None when it does not look like a person's name."""
    raw = re.sub(r'\[[^\]]*\]', ' ', raw)
    comma = ',' in raw
    toks = [t for t in re.split(r'[\s,]+', raw.strip()) if t]
    toks = [re.sub(r"[^A-Za-z'\-]", '', _fold(t)) for t in toks]
    toks = [t for t in toks if t and t not in TITLES]
    if len(toks) < 2 or any(len(t) < 2 for t in toks[:2]) or any(t in NOT_NAME for t in toks):
        return None
    if comma:
        last, first = toks[0], toks[1]
    else:
        first, last = toks[0], toks[-1]
    return first, last, tuple(toks)


def _close(a, b):
    """The same word, allowing one OCR slip in a word of five or more letters."""
    if a == b:
        return True
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


CAPTION_WORDS = {'patient', 'record', 'number', 'no', 'entries', 'holder', 'id', 'mrn', 'dob', 'date', 'birth', 'of', 'name', 'sex', 'age', 'gender', 'and', 'the', 'subject', 'identifier', 'office', 'use'}


def _aligned_birth(label_line, value_line):
    """A short caption row whose label 'birth' (not 'date of birth', read elsewhere) stands in column k of the row, and the row below holds the
    values in the same order: the date in column k. Columns are separated by '/', '|' or two spaces."""
    if len(label_line.split()) > 8 or not re.search(r'(?i)\bbirth\b', label_line) or BIRTH.search(label_line):
        return None
    labels = [c.strip() for c in re.split(r'\s*[/|]\s*|\s{2,}', label_line) if c.strip()]
    values = [c.strip() for c in re.split(r'\s*[/|]\s*|\s{2,}', value_line) if c.strip()]
    if len(labels) != len(values):
        return None
    k = next((n for n, c in enumerate(labels) if re.search(r'(?i)\bbirth\b', c)), None)
    found = dates_in(values[k]) if k is not None else []
    return found[0][1] if found else None


def _name_after(text, weak, whole_line=False):
    """The person's name that starts `text` (capitalised words up to the first word that is not part of a name), or None.
    weak=True (a label such as "Subject"): the name must be followed by nothing, an ID or birth label, or a number, else it is not read.
    whole_line=True: the name must be the whole line."""
    m = LOOSE_TOKENS.match(text.strip())
    if not m:
        return None
    words, kept = m.group(1).split(), []
    for w in words:
        if _fold(w.strip('.,')) in NOT_NAME:
            break
        kept.append(w)
    rest = text.strip()[len(' '.join(kept)):].strip() if kept else ''
    if whole_line and rest:
        return None
    if weak and rest and not (IDLABEL.match(rest) or BIRTH.match(rest) or re.match(r'\d', rest) or re.match(r'(?i)(mrn|dob)\b', rest)):
        return None
    return name_key(' '.join(kept))


def names_agree(x, y):
    """Both names read as persons: they agree when two name words match (one OCR slip allowed), or the last names match and the first names start alike."""
    (f1, l1, t1), (f2, l2, t2) = x, y
    common = sum(any(_close(a, b) for b in t2) for a in t1)
    if common >= 2:
        return True
    return _close(l1, l2) and (f1[0] == f2[0]) and (len(f1) < 3 or len(f2) < 3 or f1[:3] == f2[:3])


FIELD_CODE = re.compile(r'[\[(]\s*\w{1,5}\s*[\])]\s*$')
WHOLE_NAME = re.compile(rf'(?:{CAP}(?:[ \t]+{CAP}){{1,3}}|{CAP},[ \t]*{CAP}(?:[ \t]+{CAP}){{0,2}})')
NOT_THE_PATIENT = re.compile(r'(?i)^(?:dr|prof)\b')


def _before(line, label):
    """The text that stands before the label when the line is "VALUE [code] label", else None. Without a field code the label must end the line,
    so that "01/02/2020 DOB not recorded" is not read; a label followed by ":" introduces what comes after it."""
    head, tail = line[:label.start()], line[label.end():].strip()
    code = FIELD_CODE.search(head)
    if code:
        head = head[:code.start()]
    elif tail:
        return None
    if tail.startswith(':'):
        return None
    value = head.strip(' \t|•*-–—')
    return value or None


def _date_before(line, label):
    value = _before(line, label)
    if not value or not any(p.fullmatch(value) for p in (ISO, NUM, MON1, MON2)):
        return None
    found = dates_in(value)
    return found[0][1] if found else None


def _id_before(line, label):
    value = _before(line, label)
    return _norm_id(value) if value and (UUID.fullmatch(value) or NUMID.fullmatch(value)) else None


def _name_before(line, label):
    value = _before(line, label)
    if not value or not WHOLE_NAME.fullmatch(value) or NOT_THE_PATIENT.match(value):
        return None
    return name_key(value)


def _plain_labels(line):
    for m in PLAINLABEL.finditer(line):
        qualified = QUALIFIED_NAME if m.group(0).lower() == 'name' else QUALIFIED_PATIENT
        if not qualified.search(line[:m.start()]):
            yield m


def _label_row(line):
    """A line that holds at least two different identity captions ("Record number  Birth date", "Patient  Patient ID  Date of birth", "MRN / DOB")
    and few other words: the values are in the row(s) below."""
    kinds = bool(BIRTH.search(line)) + bool(IDLABEL.search(line)) + bool(NAMELABEL.search(line))
    rest = BIRTH.sub(' ', IDLABEL.sub(' ', NAMELABEL.sub(' ', line)))
    words = [w for w in re.findall(r'[A-Za-z]+', rest) if w.lower() not in CAPTION_WORDS]
    return kinds >= 2 and len(words) <= 4


def read_identity(text):
    """What one page prints about its patient: {'dobs': [ISO date set per claim], 'ids': [(form, value)], 'names': [name key]}.
    A name counts only when a birth date or an ID is printed within six lines after it (or on its line): a person's name is identity only next to a
    second identifier."""
    lines = [l.strip() for l in text.split('\n')]
    dobs, ids, names = [], [], []                      # (line number, value)
    for i, line in enumerate(lines):
        if not line:
            continue
        nxt = ' '.join(lines[i + 1:i + 3])
        for m in BIRTH.finditer(line):
            if RELATIVE.search(line[:m.start()][-60:]):
                continue
            after = [d for d in dates_in(line[m.end():]) if d[0] <= 30]                  # the date follows its label closely
            if after:
                dobs.append((i, after[0][1]))
                continue
            below = dates_in(nxt)
            if below and _label_row(line):                                              # a label row with the values in the row below
                dobs.append((i + 1, below[0][1]))
                continue
            earlier = _date_before(line, m)                                             # the value is printed before its label
            if earlier:
                dobs.append((i, earlier))
        col = _aligned_birth(line, lines[i + 1] if i + 1 < len(lines) else "")
        if col:                                                                        # "Birth / Export" over "1975-08-22 / 2026-08-23": labels line up with the values below
            dobs.append((i + 1, col))
        for m in IDLABEL.finditer(line):
            rest = line[m.end():]
            if m.group(0).lower().startswith('mrn') and re.match(r'\s*/\s*(?:dob|date)', rest, re.I):
                rest = ' '.join(lines[i + 1:i + 3])                                     # "MRN / DOB" label row: the values are below
            joined = rest + ' ' + (lines[i + 1] if rest.rstrip().endswith('-') and i + 1 < len(lines) else '')
            u = UUID.search(joined)
            if u:
                ids.append((i, _norm_id(u.group(0))))
                continue
            n = NUMID.match(re.sub(r'^[\s:.#/\-]+', '', rest)[:30])
            if n:
                ids.append((i, _norm_id(n.group(0))))
                continue
            earlier = _id_before(line, m)
            if earlier:
                ids.append((i, earlier))
        if _label_row(line) and i + 1 < len(lines):
            u = UUID.search(lines[i + 1])
            if u:
                ids.append((i + 1, _norm_id(u.group(0))))
                k = _name_after(lines[i + 1], False)
                if k:
                    names.append((i + 1, k))
        b = BANNER.match(line)
        if b:
            k = name_key(b.group('name'))
            if k:
                names.append((i, k))
        for m in NAMELABEL.finditer(line):
            tail = re.sub(r'^[\s:\-–—]+', '', line[m.end():])
            k = _name_after(tail, bool(WEAKLABEL.match(m.group(0).strip())))
            if k is None:
                k = _name_before(line, m)
            if k is None and i + 1 < len(lines):
                k = _name_after(lines[i + 1], False, whole_line=True)                   # the name is the whole next line
                if k:
                    names.append((i + 1, k))
                    continue
            if k:
                names.append((i, k))
        for m in _plain_labels(line):
            tail = re.sub(r'^[\s:\-–—]+', '', line[m.end():])
            k = _name_after(tail, True)
            if k:
                names.append((i, k))
            elif not tail and i + 1 < len(lines):
                k = _name_after(lines[i + 1], False, whole_line=True)
                if k:
                    names.append((i + 1, k))
        p = PAREN.search(line)
        if p:
            k = name_key(p.group(1))
            if k:
                names.append((i, k))
    other = [n for n, _ in dobs] + [n for n, _ in ids]
    kept = [k for n, k in names if any(n - 1 <= o <= n + 6 for o in other)]
    return dict(dobs=[v for _, v in dobs], ids=[v for _, v in ids], names=kept)


def chrome_lines(page_texts):
    """The normalised lines printed on at least 80% of the pages (running headers and footers, banners)."""
    if len(page_texts) < MIN_PAGES_FOR_CHROME:
        return set()
    count = collections.Counter()
    for text in page_texts:
        count.update({re.sub(r'[^a-z0-9]', '', l.lower()) for l in text.split('\n') if len(l.strip()) >= 6})
    return {k for k, v in count.items() if k and v >= CHROME_SHARE * len(page_texts)}


def strip_chrome(text, chrome):
    return '\n'.join(l for l in text.split('\n') if re.sub(r'[^a-z0-9]', '', l.lower()) not in chrome)


def _has(claim):
    return bool(claim['dobs'] or claim['ids'] or claim['names'])


def _near_date(a, b):
    """Two ISO dates that differ by one day, or in one digit: a typing slip or a time-zone shift, not another person."""
    try:
        if abs((datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days) <= 1:
            return True
    except ValueError:
        pass
    return sum(x != y for x, y in zip(a, b)) <= 1


def compare(claim, ref):
    """(agree, disagree): sets over {'dob', 'id', 'name'}. An identifier agrees when any value on the page matches the reference; it
    disagrees when the page prints it and no value matches. An identifier the page does not print is neither. A birth date that misses the
    reference only by a typing slip or one day is 'dob~' (near): it is not an agreement, and it is not a clear disagreement either."""
    agree, disagree = set(), set()
    if claim['dobs'] and ref['dobs']:
        if any(c & ref['dobs'] for c in claim['dobs']):
            agree.add('dob')
        elif any(_near_date(x, y) for c in claim['dobs'] for x in c for y in ref['dobs']):
            disagree.add('dob~')
        else:
            disagree.add('dob')
    same = [(f, v) for f, v in claim['ids'] if any(f == rf for rf, _ in ref['ids'])]
    if same:
        (agree if any((f, v) in ref['ids'] for f, v in same) else disagree).add('id')
    if claim['names'] and ref['names']:
        (agree if any(names_agree(n, r) for n in claim['names'] for r in ref['names']) else disagree).add('name')
    return agree, disagree


def _cluster(claims):
    """Group the identity-bearing pages: two pages are joined when one identifier of theirs agrees. -> list of lists of pages, biggest first."""
    pages = list(claims)
    parent = {p: p for p in pages}

    def find(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    for i, a in enumerate(pages):
        for b in pages[i + 1:]:
            agree, _ = compare(claims[a], dict(dobs=set().union(*claims[b]['dobs']) if claims[b]['dobs'] else set(), ids=set(claims[b]['ids']), names=claims[b]['names']))
            if agree:
                parent[find(a)] = find(b)
    groups = collections.defaultdict(list)
    for p in pages:
        groups[find(p)].append(p)
    return sorted(groups.values(), key=len, reverse=True)


def _reference(group, claims):
    dob_votes = collections.Counter(d for p in group for c in claims[p]['dobs'] for d in c)
    top = dob_votes.most_common(1)[0][1] if dob_votes else 0
    return dict(dobs={d for d, n in dob_votes.items() if n == top} if top else set(),
                ids={x for p in group for x in claims[p]['ids']},
                names=[n for n, _ in collections.Counter(n for p in group for n in claims[p]['names']).most_common(3)])


def analyse(pages):
    """pages: [{'page', 'doc_id', 'text'}] of the pages that are in documents. Returns a dict:
    verdict {page: 'ok' | 'none' | 'conflict' | 'quarantined'}, reason {page: text}, reference ('running header' | 'majority' | 'unresolved' | 'none'),
    chrome (number of chrome lines removed), bearing (pages that print an identity), documents {doc_id: 'verified' | 'unverified' | 'conflict' | 'quarantined'}."""
    texts = {p['page']: p['text'] for p in pages}
    chrome = chrome_lines(list(texts.values()))
    claims = {pg: read_identity(strip_chrome(t, chrome)) for pg, t in texts.items()}
    bearing = {pg: c for pg, c in claims.items() if _has(c)}
    out = dict(verdict={pg: 'none' for pg in texts}, reason={}, reference='none', chrome=len(chrome), bearing=len(bearing), documents={},
               births={}, swapped=[])
    doc_of = {p['page']: p['doc_id'] for p in pages}
    shown = collections.defaultdict(set)                       # doc_id -> the day/month orders its own dates show
    for pg, t in texts.items():
        shown[doc_of[pg]] |= day_month_orders(t)
    order = {pg: next(iter(shown[doc_of[pg]])) if len(shown[doc_of[pg]]) == 1 else None for pg in texts}
    reduced = {pg: dict(c, dobs=[_readings(s, texts[pg], order[pg]) for s in c['dobs']]) for pg, c in bearing.items()}
    ref, head_text, head_dobs = None, '', []
    if chrome:
        head_text = _chrome_text(texts, chrome)
        head = read_identity(head_text)
        if head['names'] and head['dobs']:                                   # a running header that names a patient and a birth date
            head_dobs = head['dobs']
            ref = dict(dobs=set().union(*head['dobs']), ids=set(head['ids']), names=head['names'][:3])
            out['reference'] = 'running header'
    if ref is None and len(bearing) >= 2:
        groups = _cluster(bearing)
        if len(groups[0]) >= MAJORITY_SHARE * len(bearing) and len(groups[0]) >= 2:
            ref = _reference(groups[0], reduced)
            out['reference'] = 'majority'
        else:
            out['reference'] = 'unresolved'
    if ref is not None:
        for pg, c in bearing.items():
            agree, disagree = compare(c, ref)
            near = disagree == {'dob~'} or (disagree and all(d == 'dob~' for d in disagree))
            if near:
                if not agree:
                    out['verdict'][pg], out['reason'][pg] = 'conflict', 'the birth date differs from the packet\'s by one day or one digit and nothing else agrees'
                else:
                    out['verdict'][pg] = 'ok'
            elif disagree and not agree:
                out['verdict'][pg], out['reason'][pg] = 'quarantined', 'disagrees on ' + ', '.join(sorted(d for d in disagree if d != 'dob~')) + ', agrees on nothing'
            elif disagree:
                out['verdict'][pg], out['reason'][pg] = 'conflict', 'agrees on ' + ', '.join(sorted(agree)) + ' but disagrees on ' + ', '.join(sorted(d for d in disagree if d != 'dob~'))
            elif agree:
                out['verdict'][pg] = 'ok'
            if 'dob' in agree and out['verdict'][pg] != 'quarantined' and _needs_a_swap(c, reduced[pg], ref, head_dobs, head_text, order[pg]):
                out['swapped'].append(pg)
                out['verdict'][pg], out['reason'][pg] = 'conflict', ('the birth date agrees only if day and month are read the other way round, '
                                                                    'or its document does not show which part is the day')
    by_doc = collections.defaultdict(list)
    for p in sorted(pages, key=lambda r: r['page']):
        by_doc[p['doc_id']].append(p['page'])
    for doc, pgs in by_doc.items():
        last = None
        for pg in pgs:     # a page that gives no comparable identity takes the verdict of the nearest EARLIER page of its document that has one (never a later page)
            if out['verdict'][pg] != 'none':
                last = pg
            elif last is not None and out['verdict'][last] in ('quarantined', 'conflict'):
                out['verdict'][pg], out['reason'][pg] = out['verdict'][last], 'gives no comparable identity; follows page %d of its document' % last
        verdicts = {out['verdict'][pg] for pg in pgs}
        out['documents'][doc] = ('quarantined' if verdicts == {'quarantined'} else 'partly quarantined' if 'quarantined' in verdicts
                                 else 'conflict' if 'conflict' in verdicts else 'verified' if 'ok' in verdicts else 'unverified')
    out['births'] = {pg: [sorted(s) for s in c['dobs']] for pg, c in reduced.items() if c['dobs'] and out['verdict'][pg] != 'quarantined'}
    return out


def _needs_a_swap(claim, reduced, ref, head_dobs, head_text, order):
    """The page's birth date agrees with the reference (`claim` does); does that rest on a reading its document does not show?
    False when one date on the page agrees without any choice of reading."""
    target, choice = ref['dobs'], False
    if head_dobs:                                              # a running header's date is read in the order of the page's document too
        target = set().union(*(_readings(s, head_text, order) for s in head_dobs))
        choice = order is None and any(len(s) == 2 for s in head_dobs)
    for printed, read in zip(claim['dobs'], reduced['dobs']):
        if len(printed) == 1 and printed & target and not choice:
            return False
        if len(printed) == 2 and order is not None and read <= target:
            return False
    return True


def _chrome_text(texts, chrome):
    """The chrome lines of the packet (one copy of each), so that the running header can be read as one page's identity."""
    seen, lines = set(), []
    for t in texts.values():
        for l in t.split('\n'):
            k = re.sub(r'[^a-z0-9]', '', l.lower())
            if k in chrome and k not in seen:
                seen.add(k)
                lines.append(l)
    return '\n'.join(lines)


def apply(packet_id, facts, pages, extract_pages, documents):
    """Run the identity check on a packet. Returns (kept facts, quarantined facts, report).
    Facts on a quarantined page leave the packet's facts (they go to quarantine.json and into no bundle, query or store table).
    Facts on a conflict page get the mark 'identity_conflict'; every fact of a packet whose patient could not be told gets 'identity_unresolved'.
    Pages are never removed: a quarantined page keeps its place in pages.json with the fate 'quarantined: patient mismatch'."""
    doc_of = {p['page']: p['doc_id'] for p in pages if p.get('doc_id')}
    rows = [dict(page=p['page'], doc_id=doc_of[p['page']], text=p['text']) for p in extract_pages if p['page'] in doc_of]
    res = analyse(rows)
    kept, held = [], []
    for f in facts:
        v = res['verdict'].get(f.page, 'none')
        if v == 'quarantined':
            held.append(f)
            continue
        if v == 'conflict':
            f.marks = list(f.marks) + ['identity_conflict']
        if res['reference'] == 'unresolved':
            f.marks = list(f.marks) + ['identity_unresolved']
        kept.append(f)
    for p in pages:
        if res['verdict'].get(p['page']) == 'quarantined':
            p['fate'] = 'quarantined: patient mismatch'
    return kept, held, res
