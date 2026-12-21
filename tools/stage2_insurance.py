"""Stage 2, insurance pages: member card, eligibility block, benefit table, admission approval letter, pre-approval table.
Run:   python tools/stage2_insurance.py --set dev                       layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_insurance.py --set mixed-dev --readers 2     two OCR readers
       python tools/stage2_insurance.py --set heldout / mixed-check     run only after the code is frozen
Method: field names are general insurance wording, found either as "name: value" on a line or as a name with its value written underneath
(as on a card). Table rows are recognised by what their cells look like (amounts, "required"), not by their position. A detail printed in
several places is voted on. Which pages form a document comes from the answer key (so only extraction is measured); its facts are used
ONLY for scoring."""
import json, os, re, sys, collections, difflib, argparse, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_lab as G
import stage2_nursing as N
import stage2_patient as P
import stage2_intake as I
import stage2_readquality as Q

# ---------------------------------------------------------------- general insurance wording
WORDS = (('member_id', (r'(?:member|subscriber)\s*i\s?[d0]\b', r'member\s*(?:number|no\.|#)', r'policy\s*(?:no\.?|number|#)', r'identification\s*(?:no\.?|number)')),
         ('group_number', (r'group\s*(?:no\.?|number|#|@|«|i[d0]\b)', r'\bgroup(?=\s*[:;])')),
         ('name', (r'(?:subscriber|insured|member|patient)\s*name', r'\b(?:subscriber|insured|member|patient)(?=\s*[:;])')),
         ('birth_date', (r'date\s*of\s*birth', r'birth\s*date', r'\bd\.?o\.?b\b\.?')),
         ('coverage_effective', (r'effective(?:\s*date)?(?=\s*[:;])', r'coverage\s*begins?')),
         ('coverage_status', (r'(?:[cg]overage|eligibility)\s*status',)),
         ('plan_name', (r'plan\s*name', r'\bplan(?=\s*[:;])')),
         ('authorization_number', (r'auth(?:orization)?\.?\s*(?:#|@|«|no\.?|number)', r'(?:reference|certification)\s*(?:#|no\.?|number)', r'\bauthorization(?=\s*[:;])')),
         ('authorization_status', (r'(?:authorization|decision|request)\s*status', r'\bstatus(?=\s*[:;])', r'determination(?=\s*[:;])')),
         ('facility', (r'\bfacility(?=\s*[:;])', r'(?:admitting\s*)?\b(?:hospital|provider)(?=\s*[:;])')),
         ('admission_date', (r'adm(?:it|ission)\s*date', r'date\s*of\s*admission')),
         ('discharge_date', (r'discharge\s*date', r'date\s*of\s*discharge')),
         ('days_authorized', (r'days\s*(?:authorized|approved)', r'(?:authorized|approved)\s*days', r'number\s*of\s*days')),
         ('notice_date', (r'date\s*of\s*(?:notice|letter|decision)', r'(?:notice|letter|decision)\s*date')),
         (None, (r'plan\s*type', r'relationship', r'verified\s*on', r'level\s*of\s*care', r'\bpage\s*\d')))
shadow = lambda t: t.lower().replace('l', 'i').replace('1', 'i')          # the readers confuse l, 1 and i: match field names with all three folded into one
LABELS = [(f, re.compile(p.replace('l', 'i'))) for f, ps in WORDS for p in ps]
CARD = (('name', r'(?:member|subscriber|insured)(?:\s*name)?'), ('member_id', r'(?:member|subscriber)\s*i[d0]\W*'), ('group_number', r'group\s*(?:no\.?|number|#|@|«|\W)*'),
        ('plan_name', r'plan(?:\s*name)?'), ('coverage_effective', r'effective(?:\s*date)?'))
CARD = [(f, re.compile(p.replace('l', 'i'))) for f, p in CARD]
DATES = ('birth_date', 'coverage_effective', 'admission_date', 'discharge_date', 'notice_date')
IDS = ('member_id', 'group_number', 'authorization_number')
STATUS = dict(coverage_status=('ACTIVE', 'INACTIVE', 'TERMINATED', 'PENDING'), authorization_status=('APPROVED', 'DENIED', 'PENDING', 'PARTIALLY APPROVED'))
FIELDS = ('name', 'birth_date', 'member_id', 'group_number', 'plan_name', 'coverage_status', 'coverage_effective', 'notice_date', 'authorization_number', 'authorization_status',
          'facility', 'admission_date', 'discharge_date', 'days_authorized')
RX_PLAN = re.compile(r'(?i)\(\s?(?:ppo|hmo|epo|pos)\s?\)')
RX_AMOUNT = re.compile(r'(?i)\$\s?\d[\d,]*|(?<![\w$,])\d{2,4}(?=\s*copay)|(?<![\d,])\d{1,3}\s?%|not\s*covered|no\s*charge|covered\s*in\s*full')
RX_RULE = re.compile(r'(?i)\bnot\s*required|\brequired|\bnotify\s*within\s*\d+\s*(?:hours?|days?)|\bnotification\s*only|\brecommended')
RX_AFTER_LIST = re.compile(r'(?i)^\W*(?:questions|sincerely|if you|please|level of|utilization|member|confidential)')


def clean_text(s):
    s = re.sub(r'^[^A-Za-z0-9$(]+', '', s.split(' | ')[0] if s.strip().find(' | ') > 3 else s.replace(' | ', ' '))
    return re.sub(r'[^A-Za-z0-9)%.]+$', '', s).strip(' .') or None


MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December')


def month_word(m):
    c = difflib.get_close_matches(m[0].capitalize(), MONTHS, 1, 0.7); return c[0] if c else m[0]


def words_mended(s):
    """A final small L is often read as '!', '}' or ']'."""
    return re.sub(r'(?<=[a-z]{3})[!}\]](?![A-Za-z0-9])', 'l', s) if s else s


def date_value(s):
    t = re.sub(r',\s*\.', ', ', s[:34].replace('|', ' '))
    t = re.sub(r'[A-Za-z]{3,9}(?=\.?\s*\d)', month_word, t)
    t = re.sub(r'(?<![A-Za-z])[iIl](?![A-Za-z])', '1', t)
    t = re.sub(r'(?<=\d)\s*[/{\\“”"]\s*(?=\d)', '/', t)
    return I.as_date(t)


def value_of(field, seg):
    seg = seg.strip(' :;|.-_=')
    if not seg: return None
    if field == 'name': return P.person(seg)
    if field in DATES: return date_value(seg)
    if field in IDS:
        m = re.match(r'[^A-Z0-9]*((?:[A-Z]{2,4} (?=\d{5}))?[A-Z0-9][A-Z0-9\-]{3,24})', seg.upper().replace('$', 'S'))          # some numbers are printed "ABC 12345678" 
        return m[1].strip('-') if m and any(c.isdigit() for c in m[1]) else None
    if field in STATUS:
        m = re.match(r'\W*([A-Za-z]+)(?:\s([A-Za-z]+))?', seg)
        for w in ([m[1] + (m[2] or ''), m[1]] if m else []):
            c = difflib.get_close_matches(w.upper(), STATUS[field], 1, 0.75)
            if c and len(w) >= 4: return c[0]
        return None
    if field == 'days_authorized':
        m = re.match(r'\W*(\d{1,3})(?![\d/])', seg); return m[1] if m else None
    t = words_mended(clean_text(seg))
    return t if t and len(re.sub('[^A-Za-z]', '', t)) >= 4 else None


def label_hits(text):
    s = shadow(text)
    hits = sorted(((m.start(), -(m.end() - m.start()), m.end(), f or '') for f, rx in LABELS for m in rx.finditer(s)), key=lambda h: h[:2])
    out = []
    for a, _, b, f in hits:
        if out and a < out[-1][1]: continue
        out.append((a, b, f or None))
    return out


def row_conf(row): w = L.row_words(row); return sum(x['conf'] for x in w) / len(w)


def cells_of(rows):
    out = []
    for row in rows:
        for c in row: out.append(dict(x=c[0]['x'], x1=c[-1]['x'] + c[-1]['w'], y=sum(w['cy'] for w in c) / len(c), h=max(w['h'] for w in c), text=' '.join(w['text'] for w in c), conf=sum(w['conf'] for w in c) / len(c)))
    return out


def field_readings(rows, who, page):
    out = []
    add = lambda f, v, conf, how: v and out.append(dict(field=f, v=v, conf=conf, who=who, page=page, how=how))
    for row in rows:
        text = L.row_text(row, ' | '); hits = label_hits(text)
        for k, (a, b, f) in enumerate(hits):
            if f is None: continue
            add(f, value_of(f, text[b:hits[k + 1][0] if k + 1 < len(hits) else len(text)]), row_conf(row), 'line')
        if hits and hits[0][2] == 'member_id' and hits[0][0] > 4:                        # the line repeated on every page: the name stands in front without a field name
            v = P.person(text[:hits[0][0]])
            if v and 2 <= len(v.split()) <= 5 and not P.RX_NOT_A_PERSON.search(v): add('name', v, row_conf(row), 'repeated line')
        if RX_PLAN.search(text) and not any(f == 'plan_name' for _, _, f in hits):
            for c in row:
                t = ' '.join(w['text'] for w in c)
                if RX_PLAN.search(t) and len(t) < 60: add('plan_name', clean_text(t), sum(w['conf'] for w in c) / len(c), 'shape')
    cells = cells_of(rows)
    for lab in cells:                                                                    # a field name standing alone, its value underneath
        bare = shadow(lab['text']).strip(' :;.|_-')
        f = next((f for f, rx in CARD if rx.fullmatch(bare)), None)
        if f is None: continue
        under = sorted((c for c in cells if 0.6 * lab['h'] < c['y'] - lab['y'] < 3.2 * lab['h'] and abs(c['x'] - lab['x']) < 3 * lab['h']), key=lambda c: c['y'])
        if under and not label_hits(under[0]['text']): add(f, value_of(f, under[0]['text']), under[0]['conf'], 'under')
    return out


# ---------------------------------------------------------------- table rows and the diagnosis list
def tidy(s):
    t = [w for w in s.replace(' | ', ' ').split() if re.search(r'[A-Za-z0-9$%]', w)]
    while len(t) > 1 and len(re.sub(r'[^A-Za-z0-9]', '', t[-1])) < 2 and not re.search(r'\d', t[-1]): t.pop()
    while len(t) > 1 and len(re.sub(r'[^A-Za-z0-9]', '', t[0])) < 2 and not re.search(r'\d|^A$', t[0]): t.pop(0)
    t = re.sub(r'(?i)(copay|ctible|overed)\s+\S$', r'\1', ' '.join(t))                      # a speck after the last word of an amount
    return words_mended(re.sub(r'^[^A-Za-z0-9$(]+|[^A-Za-z0-9)%!}\]]+$', '', t))


def mend_amounts(text):
    """In an amount or a count, letters that look like digits become digits ("$5oo", "$S0 copay")."""
    t = re.sub(r'\$[\dSoOl,]*[\dSoOl](?![A-Za-z])', lambda m: '$' + m[0][1:].translate(str.maketrans('SoOl', '5001')), text)
    t = re.sub(r'(?<![A-Za-z0-9])S(?=\d{1,3}\s?copay)', '$', t)
    t = re.sub(r'(\$\d{1,3})[;.:](?=\d{3}(?!\d))', r'\1,', t)                                  # the thousands comma
    return re.sub(r'(?<=\d)[oO]+', lambda m: '0' * len(m[0]), t)


def benefit_rows(rows):
    found = []
    for row in rows:
        raw = L.row_text(row, ' | '); text = mend_amounts(raw); m = list(RX_AMOUNT.finditer(text))
        if not m or RX_RULE.search(text) or len(text) > 130: continue
        name = tidy(text[:m[0].start()])
        if len(re.sub('[^A-Za-z]', '', name)) < 5: continue
        second = m[1].start() if len(m) > 1 else None
        found.append(dict(name=name, a=tidy(text[m[0].start():second]), b=tidy(text[second:]) if second else None, conf=row_conf(row), n=len(m), fixed=raw != text))
    two = sum(r['n'] >= 2 for r in found)
    return [r for r in found if r['n'] >= 2 or two >= 3]


def rule_rows(rows):
    found = []
    for row in rows:
        raw = L.row_text(row, ' | '); text = mend_amounts(raw); m = RX_RULE.search(text)
        if not m or len(text) > 120: continue
        name = tidy(text[:m.start()])
        if len(re.sub('[^A-Za-z]', '', name)) < 6: continue
        found.append(dict(name=name, a=m[0], b=tidy(text[m.end():]) or '', conf=row_conf(row), n=2, fixed=raw != text))
    return found if len(found) >= 3 else []


def icd(text):
    """An ICD-10 code starts with a letter and goes on in digits: look-alikes are put right. Returns the line, and whether the code is doubtful."""
    text = re.sub(r'^\$(?=\d)', 'S', text)
    m = re.match(r'([A-Z0-9])([0-9oO][0-9A-Z])\.([0-9oOX]{1,4})\s?(X{0,3}[A-Z](?![a-z]))?\s*(.*)', text)
    if not m: return text, ('the first letter of the code is missing' if re.match(r'\d\d\.\d', text) else None)
    zero = str.maketrans('oO', '00')
    first = m[1].translate(str.maketrans('105827', 'IOSBZT')); code = f'{first}{m[2].translate(zero)}.{m[3].translate(zero)}{m[4] or ""}'
    return f'{code} {m[5]}'.strip(), ('the first letter of the code was repaired' if first != m[1] else None)


def diagnosis_rows(rows):
    out = []; inside = False
    for row in rows:
        text = L.row_text(row, ' | '); s = shadow(text)
        if re.search(r'diagnos[ie]s', s) and len(text) < 45 and not re.search(r'\d\d\.\d', text): inside = True; continue
        coded = re.match(r'\W{0,3}[A-Z0-9$]\d\d\.\d', text)
        if inside and (RX_AFTER_LIST.search(text) or len(text) > 85 or label_hits(text)): inside = False
        if inside or coded:
            t = tidy(re.sub(r'^[^A-Za-z0-9$]+', '', text))
            if len(re.sub('[^A-Za-z]', '', t)) < 5 or len(t) > 85: continue
            v, flaw = icd(t)
            out.append(dict(name=v, conf=row_conf(row), flaw=flaw, headed=inside))
    return out


def join_rows(one, two, has_second, page, keys=('name',)):
    """Rows of both readers, paired by their first column; a value both readers give is trusted, anything else is marked."""
    like = lambda x, y: difflib.SequenceMatcher(None, N.norm(x['name']), N.norm(y['name']), autojunk=False).ratio()
    pairs = dict(N.align(two, one, lambda x, y: like(x, y) if like(x, y) >= 0.55 else 0.0)) if has_second else {}
    used = set(pairs.values()); out = []
    lead = [(two[i], one[pairs[i]] if i in pairs else None) for i in range(len(two))] if has_second else [(r, None) for r in one]
    if has_second: lead += [(r, None) for j, r in enumerate(one) if j not in used]
    for r, o in lead:
        item = dict(page=page); doubts = []
        for k in keys:
            v = r.get(k)
            if o is not None:
                w = o.get(k)
                if v is None: v = w
                elif w is not None and N.norm(v) == N.norm(w): v = max((v, w), key=lambda t: t.count(' '))
                elif w is not None:
                    if k == 'name': v = I.spaced(v, w)
                    doubts.append('the two readers disagree'); v = I.spaced(v, w) if k != 'name' else v
            if k == 'name' and o is not None:                                      # take the reading that kept the code's letter: whole, then repaired, then missing
                rank = lambda x: 0 if not x.get('flaw') else 1 if 'repaired' in x['flaw'] else 2
                if rank(r) != rank(o): v = min((r, o), key=rank)[k]
            item[k] = v
            if v is None: doubts.append('a column was not read')
        if has_second and o is None: doubts.append('found by one reader only')
        if not has_second and r['conf'] < Q.WORD_SURE: doubts.append('low OCR confidence')
        both = [x for x in (r, o) if x is not None]
        if all(x.get('fixed') for x in both): doubts.append('repaired from look-alike letters')
        if all(x.get('flaw') for x in both): doubts.append(min((x['flaw'] for x in both), key=lambda f: 'missing' in f))
        if 'headed' in r and not (r['headed'] or (o and o['headed'])): doubts.append('not under a diagnosis heading')
        if any(re.search(r'\$[\d,]*[A-Za-z]|(?<![\w$,])\d{2,4}\s*copay', str(item.get(k) or '')) for k in keys[1:]): doubts.append('an amount does not look right')
        item['doubts'] = list(dict.fromkeys(doubts))
        item['confidence'] = 'review' if item['doubts'] else 'high' if o is not None else 'medium'
        out.append(item)
    return out


# ---------------------------------------------------------------- voting
def decide(field, readings, has_second):
    if not readings: return dict(value=None, doubts=['not found'], confidence='review', page=None)
    if field == 'name' or field in IDS:
        g = P.vote('patient_name' if field == 'name' else 'mrn', [(r['v'], r['how'] == 'line') for r in readings])
        value, doubts, confidence = g['value'], list(g['doubts']), g['confidence']
        if doubts == ['read only once'] and not has_second and readings[0]['conf'] >= 90 and field == 'name': doubts, confidence = [], 'medium'
    else:
        key = lambda v: N.norm(v)
        count = collections.Counter(key(r['v']) for r in readings)
        best = max(count, key=lambda k: (count[k], sum(r['conf'] for r in readings if key(r['v']) == k)))
        win = [r for r in readings if key(r['v']) == best]
        value = max((r['v'] for r in win), key=lambda v: (v.count(' '), [r['v'] for r in win].count(v)))
        doubts = []
        if len(count) > 1 and count[best] * 3 < len(readings) * 2: doubts.append('readings disagree')
        if len(win) == 1:
            if has_second: doubts.append('found by one reader only')
            elif win[0]['conf'] < Q.WORD_SURE: doubts.append('low OCR confidence')
        confidence = 'review' if doubts else 'high' if len({r['who'] for r in win}) == 2 or len(win) > 1 else 'medium'
    pages = [r['page'] for r in readings if N.norm(r['v']) == N.norm(value)] or [readings[0]['page']]
    return dict(value=value, doubts=doubts, confidence=confidence, page=pages[0], readings=len(readings))


def parse_document(pages, second=None):
    readings = []; R = dict(fields={}, benefits=[], rules=[], conditions=[], page_warnings=Q.warnings_for(pages, second))
    for p in pages:
        views = [L.rows_of(L.words_of(p))]
        if second: views.append(L.rows_of(L.words_of_second(second[p['page']], p['width'] / second[p['page']]['width'])))
        for who, rows in enumerate(views): readings += field_readings(rows, who, p['page'])
        for key, find, keys in (('benefits', benefit_rows, ('name', 'a', 'b')), ('rules', rule_rows, ('name', 'a', 'b')), ('conditions', diagnosis_rows, ('name',))):
            got = [find(rows) for rows in views]
            R[key] += join_rows(got[0], got[1] if second else [], bool(second), p['page'], keys)
    for f in FIELDS: R['fields'][f] = decide(f, [r for r in readings if r['field'] == f], bool(second))
    check(R['fields'])
    poor = {w['page'] for w in R['page_warnings']}
    for g in list(R['fields'].values()) + R['benefits'] + R['rules'] + R['conditions']:
        if g.get('page') in poor and 'the page was poorly read' not in g['doubts']: g['doubts'] = g['doubts'] + ['the page was poorly read']; g['confidence'] = 'review'
    return R


def check(F):
    """Dates and day counts that cannot belong together are marked, whichever of them was misread."""
    def doubt(f, why): F[f]['doubts'] = F[f]['doubts'] + [why]; F[f]['confidence'] = 'review'
    day = lambda f: datetime.date.fromisoformat(F[f]['value']) if F[f]['value'] else None
    born, adm, dis, note = (day(f) for f in ('birth_date', 'admission_date', 'discharge_date', 'notice_date'))
    if adm and dis:
        n = (dis - adm).days
        if n < 0 or n > 200: doubt('admission_date', 'does not fit the discharge date'); doubt('discharge_date', 'does not fit the admission date')
        elif F['days_authorized']['value'] and abs(int(F['days_authorized']['value']) - n) > 3: doubt('days_authorized', 'does not fit the two dates')
    if note and adm and not -60 <= (note - adm).days <= 400: doubt('notice_date', 'far from the admission date')
    if born and adm and born > adm: doubt('birth_date', 'after the admission date')


# ---------------------------------------------------------------- scoring
def score(R, facts, C, wrong, where):
    F = collections.defaultdict(list)
    for f in facts: F[f['type']].append(f)
    def add(k, ok, marked, detail=None, exact=None):
        C[k].update(n=1, ok=bool(ok), silent=not ok and not marked)
        if exact is not None: C[k].update(exact=bool(exact))
        if not ok: wrong.append((k, where, detail, 'marked' if marked else 'SILENT'))
    for t in ('patient_name', 'subscriber_name') + FIELDS[1:]:
        if not F[t]: continue
        f = F[t][0]; g = R['fields']['name' if t.endswith('_name') and t != 'plan_name' else t]; v = g['value']
        want = f['iso'] if t in DATES else f['value'] if t == 'days_authorized' else f['printed']
        ok = v is not None and N.norm(v) == N.norm(want)
        add(t, ok, g['confidence'] == 'review' or v is None, (str(want), v), None if t in DATES or t.endswith('_name') else v is not None and str(v) == str(want))
    for t, key, cols in (('benefit', 'benefits', ('printed_name', 'in_network', 'out_of_network')), ('coverage_rule', 'rules', ('printed_name', 'rule', 'when')), ('condition', 'conditions', ('printed',))):
        left = list(R[key])
        for f in F[t]:
            sim = lambda g: difflib.SequenceMatcher(None, N.norm(f[cols[0]]), N.norm(g['name'] or ''), autojunk=False).ratio()
            g = max(left, key=sim, default=None)
            if g and sim(g) < 0.6: g = None
            if g: left.remove(g)
            got = [g and g.get(k) for k in ('name', 'a', 'b')[:len(cols)]]
            ok = bool(g) and all(N.norm(x or '') == N.norm(f[c]) for x, c in zip(got, cols))
            marked = g is None or g['confidence'] == 'review'
            add(t, ok, marked, ([f[c] for c in cols], got))
            if t == 'benefit': add('benefit: amounts right', bool(g) and all(re.findall(r'\d+', x or '') == re.findall(r'\d+', f[c]) for x, c in zip(got[1:], cols[1:])), marked, ([f[c] for c in cols], got))
            if t == 'condition' and re.match(r'[A-Z]\d\d\.', f['printed']): add('condition: ICD code right', bool(g) and (g['name'] or '').split()[0] == f['printed'].split()[0], marked, (f['printed'], got))
        C['produced ' + t].update(total=len(R[key]), extra=len(left), extra_silent=sum(g['confidence'] != 'review' for g in left), review=sum(g['confidence'] == 'review' for g in R[key]))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    C = collections.defaultdict(collections.Counter); per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); wrong = []; out = []; cache = {}; n = 0
    for name, d, layout, pages, facts in N.documents(a.set, 'insurance'):
        if a.readers == 2 and name not in cache: cache = {name: N.second_reader(a.set, name)}
        R = parse_document(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=R)); n += 1
        score(R, facts, C, wrong, (name, pages[0]['page'])); score(R, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'insurance_{tag}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'insurance_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); keys = [k for k in C if not k.startswith('produced ')]; pct = lambda ok, t: f'{100 * ok / t:.1f}%' if t else '-'
    print(f'{a.set}, {a.readers} reader(s): {n} insurance documents\n{"what":34s}{"in answer key":>14s}{"correct":>9s}{"exact":>8s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    for k in keys:
        c = C[k]; print(f'{k:34s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{(pct(c["exact"], c["n"]) if "exact" in c else ""):>8s}{c["silent"]:19d}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    main_keys = [k for k in keys if ':' not in k]
    tot = lambda T: pct(sum(T[k]['ok'] for k in main_keys), sum(T[k]['n'] for k in main_keys))
    print(f'{"ALL CHECKS":34s}{sum(C[k]["n"] for k in main_keys):14d}{tot(C):>9s}{"":8s}{sum(C[k]["silent"] for k in main_keys):19d}' + ''.join(f'{tot(per[l]):>8s}' for l in lays))
    for k in C:
        if k.startswith('produced '): c = C[k]; print(f'  {k}: {c["total"]} | to review {c["review"]} | match nothing {c["extra"]} (unmarked {c["extra_silent"]})')
    items = [g for r in out for g in list(r['document']['fields'].values()) + r['document']['benefits'] + r['document']['rules'] + r['document']['conditions']]
    print(f'  items sent to review: {sum(g["confidence"] == "review" for g in items)} of {len(items)}')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
