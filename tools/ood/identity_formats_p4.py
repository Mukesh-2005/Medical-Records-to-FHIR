"""Phase 4, reading more patient identity formats: the SIMULATION of docs/phase4_identity_formats_design.md. Nothing under src/ is changed: install() puts the
new reader into the loaded `identity` module of this process only.

    python tools/ood/identity_formats_p4.py simulate      replay the saved run 50 (no OCR) with today's reader and with the new one, then print the marks. Run ONCE.
    python tools/ood/identity_formats_p4.py marks         print the marks again from the two replayed folders (nothing is computed anew)

How it works: a page's text is rewritten into forms today's reader already reads ("04-OCT-1956" next to a birth label becomes "1956-10-04"), and only where today's reader finds
nothing after the label. Today's reader then reads the rewritten text. Counts only are printed."""
import argparse
import collections
import datetime
import hashlib
import inspect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for folder in (os.path.join(ROOT, 'tools'), HERE, os.path.join(ROOT, 'src')):
    sys.path.insert(0, folder)
import identity as I
import paths

today = dict(read_identity=I.read_identity, compare=I.compare, _cluster=I._cluster, _has=I._has, _needs_a_swap=I._needs_a_swap, analyse=I.analyse)

# ---------------------------------------------------------------- B: birth dates
MONTH = r'(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
GAP = r'[\s\-/.,]*'
YMD = re.compile(r'(?<![\dA-Za-z/.\-])(\d{4})(\s*[\-/.]\s*)(\d{1,2})\2(\d{1,2})(?![\dA-Za-z])')
SPACED = re.compile(r'(?<![\dA-Za-z/.\-])(\d{1,2})(\s*[\-/.]\s*)(\d{1,2})\2(\d{4})(?![\dA-Za-z])')
D_MON_Y = re.compile(rf'(?i)(?<![\dA-Za-z])(\d{{1,2}})(?:st|nd|rd|th)?{GAP}{MONTH}{GAP}(\d{{4}})(?![\dA-Za-z])')
MON_D_Y = re.compile(rf'(?i)(?<![A-Za-z]){MONTH}{GAP}(?:(\d{{2}})|(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/.,]+)(\d{{4}})(?![\dA-Za-z])')
Y_MON_D = re.compile(rf'(?i)(?<!\d)(\d{{4}})[\s\-/.]*{MONTH}[\s\-/.]*(\d{{1,2}})(?![\dA-Za-z])')
LEAD = r'^[\s:.\-]*'
EIGHT = re.compile(LEAD + r'(\d{4})(\d{2})(\d{2})(?![\dA-Za-z])')
SHORT_NUM = re.compile(LEAD + r'(\d{1,2})(\s*[\-/.]\s*)(\d{1,2})\2(\d{2})(?![\dA-Za-z/.\-])')
SHORT_D_MON = re.compile(rf'(?i){LEAD}(\d{{1,2}}){GAP}{MONTH}{GAP}(\d{{2}})(?![\dA-Za-z])')
SHORT_MON_D = re.compile(rf'(?i){LEAD}{MONTH}{GAP}(\d{{1,2}})[\s\-/.,]+(\d{{2}})(?![\dA-Za-z])')
SENTINEL = '1880-01-01'          # stands in the rewritten text for a two-digit-year date, so that a name beside it still counts; taken out again afterwards
# a date that says what it is: never a birth date (owner, 2026-12-25)
EVENT = (r'(?:exam(?:ination)?|visit|seen|print(?:ed)?|report(?:ed)?|collect(?:ed|ion)|received|admit(?:ted)?|admission|discharged?|service|issued?|signed|order(?:ed)?|encounter|appointment'
         r'|procedure|specimen|result(?:ed|s)?|scan(?:ned)?|fax(?:ed)?|sent|dictated|transcribed|updated|effective|expir(?:es|ed|y|ation))')
ANY = r'(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})(?!\d)'
MON_ANY = rf'(?:{MONTH[:-1]})[a-z]*\.?\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+{MONTH[:-1]})[a-z]*\.?,?\s+\d{{4}})'
EVENT_DATE = re.compile(rf'(?i)\b(?:date\s+(?:of\s+)?)?{EVENT}(?:\s+(?:date|on|time|at|of|by))*[\s:#.\-]*(?P<date>{ANY}|{MON_ANY})')
DATE_CAPTION = re.compile(rf'(?i)\b(?:date\s+(?:of\s+)?{EVENT}|{EVENT}\s+date|{EVENT}|date)\b')

# ---------------------------------------------------------------- N: record numbers
LABEL = re.compile(r'(?i)(?<![A-Za-z])(?:mrn(?![A-Za-z0-9])|(?:medical\s+record|med\.?\s+rec(?:ord)?\.?|chart|patient|record|m\.?r\.?)\s*(?:#|(?:no|num|nr|number|id|identifier)\b\.?)'
                   r'|(?:hospital|hosp\.?|unit)\s+(?:no|num|nr|number)\b\.?)')
NOT_THE_RECORD = re.compile(r'(?i)\b(?:claim|account|acct|visit|encounter|order|accession|specimen|policy|billing|insurance|invoice|phone|telephone|tel|fax|group|member|payer|case)\.?\s*$')
FILLER = re.compile(r'(?i)^[\s:.#/\-]*(?:(?:id|no|num|number)\b[\s:.#\-]*)?')
TOKEN = re.compile(r'(?:[A-Za-z]{1,4}[\-/.]?)?\d+(?:([\-/.])\d+(?:\1\d+)*)?(?![\w]|[\-/.]\w)')
GROUPS = re.compile(r'(?:([A-Z]{1,4})\s)?(\d{2,4}(?:\s\d{2,4}){1,3})(?![\w]|[\-/.]\w|\s\d)')
PREFIXED = re.compile(r'([A-Z]{1,4})\s(\d{5,12})(?![\w]|[\-/.]\w)')
NOT_A_PREFIX = {'DOB', 'TEL', 'EXT', 'ACCT', 'PH', 'FAX', 'AGE', 'SEX', 'NO', 'ID', 'POL', 'CLM'}
MRN_ROW = re.compile(r'(?i)\bmrn\s*/\s*(?:dob|date)')

# ---------------------------------------------------------------- P: names of staff are never the patient's (owner, 2026-12-25)
ROLE = {'nurse', 'doctor', 'attending', 'physician', 'provider', 'surgeon', 'therapist', 'technician', 'technologist', 'consultant', 'radiologist', 'pathologist', 'pharmacist', 'clerk',
        'resident', 'practitioner', 'assistant', 'signed', 'reviewed', 'ordered', 'referring', 'author', 'interpreter', 'dr', 'prof'}
CREDENTIAL = {'MD', 'RN', 'NP', 'LPN', 'LVN', 'PHD', 'DDS', 'DMD', 'MBBS', 'FRCP', 'FACC', 'DNP', 'APRN', 'ARNP', 'FNP', 'CNA', 'BSN', 'MSN', 'PHARMD', 'RPH', 'CRNA', 'PA-C', 'CNP'}


class New(str):
    """A record number (normalised) that only the new patterns read. Equal to the same text; compare() looks at the flag."""
    new = True


def _valid(y, mo, d):
    try:
        return datetime.date(y, mo, d).isoformat() if y in I.YEARS else None
    except ValueError:
        return None


def _month(name):
    return I.MONTHS[name.lower()[:3]]


def _full_year(yy):
    """The years a two-digit year can mean for a birth: not in the future."""
    return [y for y in (1900 + yy, 2000 + yy) if y <= datetime.date.today().year]


def _readable(raw):
    """Does today's reader read this printed date as it stands?"""
    return any(p.fullmatch(raw) for p in (I.ISO, I.NUM, I.MON1, I.MON2))


def _dates_to_known_forms(line):
    def put(value, m):
        return m.group(0) if value is None or _readable(m.group(0)) else value

    line = YMD.sub(lambda m: put(_valid(int(m[1]), int(m[3]), int(m[4])), m), line)
    line = Y_MON_D.sub(lambda m: put(_valid(int(m[1]), _month(m[2]), int(m[3])), m), line)
    line = D_MON_Y.sub(lambda m: put(_valid(int(m[3]), _month(m[2]), int(m[1])), m), line)
    line = MON_D_Y.sub(lambda m: put(_valid(int(m[4]), _month(m[1]), int(m[2] or m[3])), m), line)
    return SPACED.sub(lambda m: put(f'{m[1]}/{m[3]}/{m[4]}', m), line)


def _short_year(tail):
    """A two-digit-year date directly after a birth label -> (end, {ISO candidates}) or None."""
    m = SHORT_NUM.match(tail)
    if m:
        pairs, yy = ((int(m[1]), int(m[3])), (int(m[3]), int(m[1]))), int(m[4])
    else:
        m = SHORT_D_MON.match(tail)
        if m:
            pairs, yy = ((_month(m[2]), int(m[1])),), int(m[3])
        else:
            m = SHORT_MON_D.match(tail)
            if not m:
                return None
            pairs, yy = ((_month(m[1]), int(m[2])),), int(m[3])
    found = {_valid(y, mo, d) for y in _full_year(yy) for mo, d in pairs} - {None}
    return (m.end(), found) if found else None


def _blank(line, a, b):
    return line[:a] + ' ' * (b - a) + line[b:]


def _birth_values(line, weak):
    """After each birth label: eight digits and two-digit years, put into a form today's reader reads. Two-digit years are collected in `weak`."""
    out, at = '', 0
    for m in I.BIRTH.finditer(line):
        if m.end() < at:
            continue
        tail = line[m.end():]
        whole, short = EIGHT.match(tail), _short_year(tail)
        if whole and _valid(*map(int, whole.groups())):
            out += line[at:m.end()] + ' ' + _valid(*map(int, whole.groups()))
            at = m.end() + whole.end()
        elif short and not I.RELATIVE.search(line[:m.start()][-60:]):
            weak.append(short[1])
            out += line[at:m.end()] + ' ' + SENTINEL
            at = m.end() + short[0]
    return out + line[at:]


def _one_birth_in_the_row_below(line, following):
    """A caption row that names several dates ("MRN  Exam date  Date of birth"): of the dates below, only the one in the birth caption's place stays."""
    birth = I.BIRTH.search(line)
    if not birth or I.dates_in(line) or not I._label_row(line):
        return following
    others = [m.start() for m in DATE_CAPTION.finditer(I.BIRTH.sub(lambda m: '_' * len(m.group(0)), line))]
    if not others:
        return following
    place = sorted(others + [birth.start()]).index(birth.start())
    dates = [m for m in re.finditer(ANY, following)]
    for k, m in enumerate(dates):
        if len(dates) != len(others) + 1 or k != place:
            following = _blank(following, *m.span())
    return following


def _record_value(rest):
    """The record number that starts `rest` (the text after its label), in the added forms -> (end, letters and digits) or None."""
    start = FILLER.match(rest).end()
    tail = rest[start:]
    if LABEL.match(tail):                                                            # "MRN: MRN-1234567": the label printed inside the number is read on its own, as today
        return None
    m = TOKEN.match(tail)
    if m and sum(c.isdigit() for c in m.group(0)) >= 5:
        raw = m.group(0)
    else:
        m = PREFIXED.match(tail) or GROUPS.match(tail)
        if not m or m.group(1) in NOT_A_PREFIX:
            return None
        raw = m.group(0)
    digits, groups = re.sub(r'\D', '', raw), [len(g) for g in re.findall(r'\d+', raw)]
    joined = re.sub(r'[^A-Za-z0-9]', '', raw)
    if len(digits) < 5 or len(joined) > 16 or groups == [3, 3, 4]:                   # 3-3-4 digits is how a phone number is printed
        return None
    if re.fullmatch(r'\d{1,4}\D\d{1,2}\D\d{1,4}', raw) and (_readable(_dates_to_known_forms(raw)) or _short_year(raw)):
        return None                                                                  # a date, not a number
    return start + m.end(), joined


def _record_numbers(line, new):
    """After each record-number label: the added labels and values, put into the form "MRN <value>". What today's reader reads stays as it is."""
    out, at = '', 0
    for m in LABEL.finditer(line):
        if m.start() < at:
            continue
        if NOT_THE_RECORD.search(line[:m.start()]):                                  # "Claim record no. 12345": not the patient's number, today's reader included
            out += line[at:m.start()] + '_' * (m.end() - m.start())
            at = m.end()
            continue
        known = I.IDLABEL.match(line, m.start())
        rest = line[known.end():] if known else ''
        if known and (I.UUID.search(rest) or I.NUMID.match(re.sub(r'^[\s:.#/\-]+', '', rest)[:30])):
            continue
        value = _record_value(line[m.end():])
        if value:
            out += line[at:m.start()] + 'MRN ' + value[1]
            at = m.end() + value[0]
            new.add(I._norm_id(value[1]))
    return out + line[at:]


def rewrite(text):
    """-> (the text in forms today's reader reads, [two-digit-year readings], {newly read numbers})"""
    weak, new = [], set()
    lines = [_dates_to_known_forms(l) for l in text.split('\n')]
    lines = [EVENT_DATE.sub(lambda m: m.group(0)[:m.start('date') - m.start()] + ' ' * len(m.group('date')), l) for l in lines]
    for i in range(len(lines) - 1):
        lines[i + 1] = _one_birth_in_the_row_below(lines[i], lines[i + 1])
        if MRN_ROW.search(lines[i]) and not I.NUMID.match(lines[i + 1].strip()):
            value = _record_value(lines[i + 1])
            if value:
                lines[i + 1] = value[1] + lines[i + 1][value[0]:]
                new.add(I._norm_id(value[1]))
        if MRN_ROW.search(lines[i]):
            first, slash, second = lines[i + 1].partition(' / ')                      # "MRN / DOB" over "<number> / <date>": the date stands where its caption does
            if slash:
                lines[i + 1] = first + slash + _birth_values('DOB' + ' ' + second, weak)[len('DOB'):].lstrip()
    lines = [_record_numbers(_birth_values(l, weak), new) for l in lines]
    return '\n'.join(lines), weak, new


def _staff(printed):
    """Is this printed name a member of staff's (a role word, a title or a professional credential in it)?"""
    words = re.findall(r"[^\s,]+", printed)
    return any(I._fold(w).strip('.') in ROLE for w in words) or any(w.replace('.', '').upper() in CREDENTIAL and w.upper() == w for w in words[1:]) or bool(re.search(r'\bPh\.?D|PharmD\b', printed))


def _name_before_number(line):
    """P: a line that starts with a name followed at once by a record-number label with a readable value -> (key, printed) or None."""
    m = I.IDLABEL.search(line)
    if not m or not I.NUMID.match(re.sub(r'^[\s:.#/\-]+', '', line[m.end():])[:30]):
        return None
    head = line[:m.start()].strip(' \t,|-\u2013\u2014')
    name, rest = I._leading_name_wide(head)
    key = I.name_key(name) if name and not rest and not I.NOT_THE_PATIENT.match(head) else None
    return (key, ' '.join(name.split())) if key and not _staff(head) else None


def read_identity(text):
    was = today['read_identity'](text)
    rewritten, weak, new = rewrite(text)
    c = today['read_identity'](rewritten)
    c['dobs'] = [s for s in c['dobs'] if s != {SENTINEL}]
    c['weak'] = weak
    c['either'] = [s for s in c['dobs'] if len(s) == 2 and s not in was['dobs']]                    # a newly read date with two readings: either may match
    c['ids'] = [(f, New(v)) if (f, v) in new and (f, v) not in was['ids'] else (f, v) for f, v in c['ids']]
    keep = [k for k, printed in enumerate(c['printed']) if not _staff(printed)]
    c['names'], c['printed'] = [c['names'][k] for k in keep], [c['printed'][k] for k in keep]
    if c['dobs'] or c['ids'] or weak:
        for line in rewritten.split('\n'):
            found = _name_before_number(line.strip())
            if found and found[0] not in c['names']:
                c['names'].append(found[0])
                c['printed'].append(found[1])
    return c


# ---------------------------------------------------------------- comparing
def _shape(value):
    return re.sub(r'\d', '9', value)


def compare(claim, ref):
    agree, disagree = today['compare'](dict(claim, ids=[]), ref)
    for mine, theirs in ((claim.get('weak') or [], [ref['dobs']]), (ref.get('weak') or [], claim['dobs'])):          # a two-digit year may agree, never disagree
        if any(a & b for a in mine for b in theirs):
            agree.add('dob')
            disagree -= {'dob', 'dob~'}
    pairs = [(v, r) for f, v in claim['ids'] for rf, r in ref['ids'] if f == rf]
    if any(v == r for v, r in pairs):
        agree.add('id')
        return agree, disagree
    old = [(v, r) for v, r in pairs if not getattr(v, 'new', False) and not getattr(r, 'new', False)]
    alike = [(v, r) for v, r in pairs if (v, r) not in old and _shape(v) == _shape(r)]
    if old:
        disagree.add('id')
    elif alike:                                     # S: a newly read number counts against a page only when it has the same shape; one character apart is a doubt ('dob~' = review)
        disagree.add('dob~' if any(sum(x != y for x, y in zip(v, r)) == 1 for v, r in alike) else 'id')
    return agree, disagree


def _has(claim):
    """A page whose only identity is a two-digit-year date is not counted: that date can never tell two patients apart."""
    return today['_has'](claim)


def _cluster(claims):
    pages = list(claims)
    parent = {p: p for p in pages}

    def find(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    for i, a in enumerate(pages):
        for b in pages[i + 1:]:
            other = claims[b]
            agree, _ = compare(claims[a], dict(dobs=set().union(*other['dobs']) if other['dobs'] else set(), ids=set(other['ids']), names=other['names'], weak=other.get('weak')))
            if agree:
                parent[find(a)] = find(b)
    groups = collections.defaultdict(list)
    for p in pages:
        groups[find(p)].append(p)
    return sorted(groups.values(), key=len, reverse=True)


def _groups_for_reference(bearing, texts, chrome):
    """The packet's own patient. When the new reading leaves it unresolved but today's reading settles it, today's group is used: reading more must never lose the patient.
    -> (groups, the number of pages the share is taken of)"""
    groups = _cluster(bearing)
    if len(groups[0]) >= I.MAJORITY_SHARE * len(bearing) and len(groups[0]) >= 2:
        return groups, len(bearing)
    before = {pg: today['read_identity'](I.strip_chrome(texts[pg], chrome)) for pg in bearing}
    before = {pg: c for pg, c in before.items() if today['_has'](c)}
    if len(before) >= 2:
        was = today['_cluster'](before)
        if len(was[0]) >= I.MAJORITY_SHARE * len(before) and len(was[0]) >= 2:
            return was, len(before)
    return groups, len(bearing)


def _needs_a_swap(claim, reduced, ref, head_dobs, head_text, order):
    """Owner, 2026-12-25: a NEWLY read date with two readings is a conflict only if neither matches. A date today's reader reads keeps rule K1."""
    if any(s & ref['dobs'] for s in (claim.get('weak') or []) + (claim.get('either') or [])):
        return False
    return today['_needs_a_swap'](claim, reduced, ref, head_dobs, head_text, order)


def _analyse_source():
    source = inspect.getsource(today['analyse'])
    for a, b in (('groups = _cluster(bearing)', 'groups, counted = _groups_for_reference(bearing, texts, chrome)'),
                 ('MAJORITY_SHARE * len(bearing)', 'MAJORITY_SHARE * counted')):
        assert source.count(a) == 1, a
        source = source.replace(a, b)
    return source


def install():
    I.read_identity, I.compare, I._cluster, I._has, I._needs_a_swap = read_identity, compare, _cluster, _has, _needs_a_swap
    I._groups_for_reference = _groups_for_reference
    exec(_analyse_source(), I.__dict__)


def uninstall():
    for name, f in today.items():
        setattr(I, name, f)


# ---------------------------------------------------------------- the simulation on the saved run
SETS = ('dev', 'own_clean', 'spliced', 'fax', 'whit')
RUN, SIM = 'pipeline_runs_50', 'p4_identity_formats_rerun'          # the first run's folder, p4_identity_formats, is kept


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _truth_pages(kind, run):
    import score_policy as SP
    if kind == 'whit':
        return set(), {}
    name = SP.packet_of(run, kind)
    if kind == 'dev':
        return set(load(os.path.join(paths.get('dev_ood'), 'packets', name, 'answer_key.json'))['wrong_patient_pages']), SP.key_rows(kind, name, 'gold_facts_v2.json')[0]
    rows, foreign = SP.key_rows(kind, name)
    return set(foreign), rows


def _measure(kind, folder):
    """Counts of one set in one replayed folder, and the ids of the correct accepted facts."""
    import check_sim_p7 as S7
    import name_modes as NM
    import score_policy as SP
    labels = {(r['packet'], r['fact_id']): r['cls'] for r in load(paths.get('runs', 'p4_round7', f'judged7_{kind}.json'))}
    C, right, caught = collections.Counter(), set(), set()
    for packet in sorted(os.listdir(os.path.join(folder, kind))):
        run = os.path.join(folder, kind, packet)
        who, (foreign, key) = load(os.path.join(run, 'identity.json')), _truth_pages(kind, run)
        C['patient not told'] += who['reference'] in ('unresolved', 'none')
        docs = collections.defaultdict(list)
        for r in NM.rows_of(run):
            docs[r['doc_id']].append(r['page'])
        for d, pages in docs.items():
            verdict, wrong = who['documents'].get(d), set(pages) <= foreign
            if wrong:
                C['wrong documents'] += 1
                C['wrong documents quarantined'] += verdict == 'quarantined'
                if verdict == 'quarantined':
                    caught.add((packet, 'document', tuple(sorted(pages))))
            elif not set(pages) & foreign:
                C['right documents'] += 1
                C['right documents quarantined'] += verdict in ('quarantined', 'partly quarantined')
                C['right documents in conflict'] += verdict == 'conflict'
                C['right documents unverified'] += verdict == 'unverified'
        C['wrong pages'] += len(foreign)
        C['wrong pages quarantined'] += sum(who['verdict'].get(str(p)) == 'quarantined' for p in foreign)
        caught |= {(packet, 'page', p) for p in foreign if who['verdict'].get(str(p)) == 'quarantined'}
        C['right pages held back'] += sum(v in ('conflict', 'quarantined') and int(p) not in foreign for p, v in who['verdict'].items())
        for f in load(os.path.join(run, 'facts.json')):
            if f['status'] != 'accepted':
                continue
            C['accepted'] += 1
            if f['page'] in foreign:
                C['accepted wrong patient'] += 1
                continue
            if f['kind'] == 'lab':
                ok = labels.get((packet, f['fact_id'])) in S7.RIGHT
            else:
                m = SP.match(f, key) if key else None
                ok = bool(m and (not m['date'] or m['date'] == f['date'] or not f['date']))
            if ok:
                right.add((packet, f['fact_id']))
    return C, right, caught


def _still_read(kind, folder):
    """Mark A: identities today's reader reads that the new one does not give back, by cause."""
    import name_modes as NM
    C = collections.Counter()
    for packet in sorted(os.listdir(os.path.join(folder, kind))):
        for r in NM.rows_of(os.path.join(folder, kind, packet)):
            a, b = today['read_identity'](r['text']), read_identity(r['text'])
            C['birth dates today'] += len(a['dobs'])
            C['birth dates gone'] += sum(s not in b['dobs'] for s in a['dobs'])
            C['numbers today'] += len(a['ids'])
            C['numbers gone'] += sum(v not in b['ids'] for v in a['ids'])
            C['names today'] += len(a['names'])
            C['names gone'] += sum(n not in b['names'] for n in a['names'])
    return C


def dropped():
    """Every reading of today's reader that the new one drops: set, packet, page and kind on screen; whether it was right is judged against the source record of the packet's patient
    (a page of another patient, a record number and the regression chart have no such record: 'judge by hand'). The printed lines go to a file beside the run, outside the repository."""
    import name_modes as NM
    import score_patient
    base, private = paths.get('runs', SIM), []
    for kind in SETS:
        truth = score_patient.SETS[kind][1]()
        for packet in sorted(os.listdir(os.path.join(base, 'off', kind))):
            run, t = os.path.join(base, 'off', kind, packet), truth.get(packet)
            foreign = _truth_pages(kind, run)[0]
            for r in NM.rows_of(run):
                a, b = today['read_identity'](r['text']), read_identity(r['text'])
                gone = [('birth date', s) for s in a['dobs'] if s not in b['dobs']] + [('number', v[1]) for v in a['ids'] if v not in b['ids']] + [('name', n) for n in a['names'] if n not in b['names']]
                for what, value in gone:
                    known = t and r['page'] not in foreign and what != 'number'
                    ok = None if not known else t['birth_date'] in value if what == 'birth date' else I.names_agree(value, I.name_key(' '.join([t['given'][0], t['family']])))
                    print(f"   dropped: {kind} {packet} page {r['page']} {what}: {'judge by hand' if ok is None else 'was right' if ok else 'was wrong'}")
                    private.append(dict(set=kind, packet=packet, page=r['page'], what=what, value=str(value), right=ok, text=r['text']))
    with open(os.path.join(base, 'dropped_private.json'), 'w', encoding='utf-8') as f:
        json.dump(private, f, indent=1)
    print(f'   dropped readings in all: {len(private)}')


def marks():
    import contextlib
    import io
    import score_patient
    base = paths.get('runs', SIM)
    off, on = os.path.join(base, 'off'), os.path.join(base, 'on')
    total = {}
    for kind in SETS:
        (a, right_a, caught_a), (b, right_b, caught_b) = _measure(kind, off), _measure(kind, on)
        total[kind] = (a, b, right_a, right_b, caught_a - caught_b)
        print(f'\n== {kind}: today -> new')
        for k in sorted(set(a) | set(b)):
            print(f'   {k}: {a[k]} -> {b[k]}')
        print(f'   correct accepted facts: {len(right_a)} -> {len(right_b)}; lost {len(right_a - right_b)}, gained {len(right_b - right_a)}')
        print('   A (still read):', dict(_still_read(kind, off)))
    for label, folder, put in (('today', off, uninstall), ('new', on, install)):      # D: the patient's written details, scored by the existing tool, each folder with its own reader
        put()
        for kind in SETS[:4]:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                score_patient.main(kind, os.path.join(folder, kind))
            print(f'D  {label} {kind}: ' + '; '.join(l for l in out.getvalue().split('\n') if 'WRONG' in l or 'strict' in l))
    uninstall()
    dropped()
    allowed_conflict = dict(own_clean=2, spliced=2, fax=3, dev=0, whit=0)
    allowed_lost = dict(own_clean=19, spliced=19, fax=0, dev=0, whit=0)
    say = lambda name, ok, text: print(f'{name}: {"MET" if ok else "MISSED"}  {text}')
    print()
    s = total['spliced'][1]
    say('X', s['accepted wrong patient'] <= 1, f"wrong-patient facts accepted, spliced: {total['spliced'][0]['accepted wrong patient']} -> {s['accepted wrong patient']} (at most 1)")
    say('C', s['wrong documents quarantined'] >= 11, f"planted documents quarantined: {s['wrong documents quarantined']} of {s['wrong documents']} (at least 11)")
    d = total['dev'][1]
    say('Y', d['wrong pages quarantined'] == d['wrong pages'], f"dev wrong pages: {d['wrong pages quarantined']} of {d['wrong pages']}")
    say('Z', not total['spliced'][4] and not total['dev'][4], f"wrong-patient documents and pages caught today and no longer caught: spliced {len(total['spliced'][4])}, dev {len(total['dev'][4])} (0)")
    print('   right-patient documents held back in all (quarantined or in conflict), today -> new:',
          {kind: tuple(t['right documents quarantined'] + t['right documents in conflict'] for t in total[kind][:2]) for kind in SETS})
    print('   right-patient pages held back in all, today -> new:', {kind: tuple(t['right pages held back'] for t in total[kind][:2]) for kind in SETS})
    for name, k, allowed in (('Q', 'right documents quarantined', {}), ('V', 'right documents in conflict', allowed_conflict), ('R', 'patient not told', {})):
        more = {kind: total[kind][1][k] - total[kind][0][k] for kind in SETS}
        say(name, all(v <= allowed.get(kind, 0) for kind, v in more.items()), f'{k}, more than today: {more}')
    lost = {kind: len(total[kind][2] - total[kind][3]) for kind in SETS}
    say('L', all(v <= allowed_lost[kind] for kind, v in lost.items()), f'correct accepted facts lost: {lost}')
    print('A and D: read from the lines above (A: nothing gone except dates the owner\'s rule forbids; D: not one more wrong)')


def simulate():
    import replay_post
    old, base = paths.get('runs', RUN), paths.get('runs', SIM)
    if os.path.exists(base):
        sys.exit('REFUSED: the simulation was already run (one simulation only)')
    code = replay_post.R.code_version()
    for label, put in (('off', uninstall), ('on', install)):
        put()
        for kind in SETS:
            for packet in sorted(os.listdir(os.path.join(old, kind))):
                if os.path.exists(os.path.join(old, kind, packet, 'run.json')):
                    replay_post.replay(os.path.join(old, kind, packet), os.path.join(base, label, kind, packet), code)
            print(f'replayed {label} {kind}', flush=True)
    uninstall()
    marks()


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['simulate', 'marks'])
    {'simulate': simulate, 'marks': marks}[ap.parse_args().command]()
