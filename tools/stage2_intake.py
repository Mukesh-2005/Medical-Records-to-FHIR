"""Stage 2, intake (registration) forms: labelled fields filled in by hand, tick boxes, and a short medication list.
Run:   python tools/stage2_intake.py --set dev --readers 2            layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_intake.py --set mixed-dev / mixed-check / heldout
Method: tick boxes are found in the picture of the page; field names are general registration wording; a field's value is whatever is written
under its name, up to the next field. Two OCR readers: agreement raises trust, disagreement is marked.
Which pages form a document comes from the answer key (so only extraction is measured); its facts are used ONLY for scoring."""
import json, os, re, sys, collections, difflib, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_lab as G
import stage2_nursing as N
import stage2_readquality as Q
import stage2_boxes as B

# ---------------------------------------------------------------- general registration wording
FIELD_WORDS = (('emergency_phone', ('emergencycontactphone', 'emergencyphone')), ('emergency_contact', ('emergencycontact',)),
               ('form_date', ('dateofregistration', 'registrationdate', 'dateofvisit', 'todaysdate', 'visitdate')),
               ('family_name', ('lastname', 'surname', 'familyname')), ('given_name', ('firstname', 'givenname')), ('middle_initial', ('mi', 'middleinitial', 'middlename')),
               ('birth_date', ('dob', 'dateofbirth', 'birthdate')), ('gender', ('sex', 'gender')), ('address_line', ('streetaddress', 'homeaddress', 'mailingaddress', 'address')),
               ('phone', ('homephone', 'phone', 'telephone', 'phonenumber', 'primaryphone')), ('city', ('city', 'town', 'citytown')), ('state', ('state',)), ('postal_code', ('zip', 'zipcode', 'postalcode')),
               ('ssn_last4', ('ssn', 'socialsecurity')), ('marital_status', ('maritalstatus',)), ('language', ('preferredlanguage', 'language', 'primarylanguage')),
               ('race', ('race',)), ('ethnicity', ('ethnicity',)), ('insurance_plan', ('primaryinsuranceplan', 'insuranceplan', 'primaryinsurance', 'insurancecompany', 'insurancecarrier')),
               ('member_id', ('memberid', 'subscriberid', 'policynumber', 'idnumber')), ('group_number', ('group', 'groupnumber', 'groupno')),
               ('chief_complaint', ('chiefcomplaint', 'reasonfortodaysvisit')), ('pharmacy', ('preferredpharmacy', 'pharmacyphone', 'pharmacyname')),
               ('signature', ('patientsignature', 'signatureofpatient', 'signature')))
NOT_VALUES = ('emergency_phone', 'gender', 'marital_status', 'pharmacy')
MARITAL = ('Single', 'Married', 'Divorced', 'Widowed', 'Separated', 'Partnered')
HEADINGS = (('history', ('medicalhistory', 'healthhistory', 'pasthealthproblems', 'healthproblems', 'medicalconditions', 'pastmedical')),
            ('reason', ('reasonforvisit', 'chiefcomplaint', 'whyareyouhere')), ('medications', ('currentmedications', 'medicinesyoutake', 'medications', 'medicines')), ('allergies', ('allergies', 'allergy')),
            ('end', ('pharmacy', 'consent', 'icertify', 'patientsignature', 'assignmentofbenefits', 'privacynotice', 'emergencycontact', 'insurance', 'socialhistory', 'familyhistory')))

squash = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())
letters = lambda s: re.sub(r'[^a-z]', '', s.lower())


def label_of(text):
    """Which field name a printed line is, or None. Short names must match completely; long ones may carry an explanation after them."""
    s = letters(text)
    if not s or len(text) > 60: return None
    best = None
    for field, words in FIELD_WORDS:
        for w in words:
            if len(w) <= 5: ok = s == w or (field in ('group_number',) and s == w) or (w == 'ssn' and s.startswith('ssn'))
            else: ok = difflib.SequenceMatcher(None, s[:len(w)], w, autojunk=False).ratio() >= 0.82 and len(s) <= len(w) + 24
            if ok and (best is None or len(w) > best[1]): best = (field, len(w))
        if best and field == best[0] and field.startswith('emergency'): break
    return best[0] if best else None


def segments(page, second):
    """Pieces of text with their position (pixels at 200 dpi), one list per reader. First = Tesseract, second = the other reader."""
    k = B.DPI / 300 if page['width'] > 2000 else 1.0
    one = []
    for row in L.rows_of(L.words_of(page)):
        for cell in row:
            ws = cell if isinstance(cell, list) else [cell]
            one.append(dict(x0=min(w['x'] for w in ws) * k, x1=max(w['x'] + w['w'] for w in ws) * k, y0=min(w['y'] for w in ws) * k, y1=max(w['y'] + w['h'] for w in ws) * k,
                            text=' '.join(w['text'] for w in ws), conf=sum(w['conf'] for w in ws) / len(ws), words=[(w['x'] * k, (w['x'] + w['w']) * k, w['text']) for w in ws]))
    two = []
    if second:
        r = (page['width'] * k) / second['width']
        two = [dict(x0=l['box'][0] * r, y0=l['box'][1] * r, x1=l['box'][2] * r, y1=l['box'][3] * r, text=l['text'], conf=100 * l['score']) for l in second['lines']]
    for s in one + two: s['cx'] = (s['x0'] + s['x1']) / 2; s['cy'] = (s['y0'] + s['y1']) / 2; s['page'] = page['page']
    return one, two


def find_labels(one, two):
    found = []
    for segs in (two, one):
        for s in segs:
            f = label_of(s['text'])
            if f and not any(o['field'] == f and abs(o['cy'] - s['cy']) < 25 and abs(o['x0'] - s['x0']) < 60 for o in found): found.append(dict(s, field=f))
    return found


def region_text(segs, lab, labels, width):
    """What one reader found in the space belonging to a field name: below it, up to the next field name to the right and below."""
    right = min([o['x0'] for o in labels if o is not lab and abs(o['cy'] - lab['cy']) < 22 and o['x0'] > lab['x0'] + 25], default=width * 0.95)
    below = min([o['y0'] for o in labels if o['cy'] > lab['cy'] + 40 and o['x0'] < right - 10 and o['x1'] > lab['x0']], default=lab['y0'] + 400)
    low = min(below - 2, lab['y0'] + 92)
    names = {(round(o['x0']), round(o['cy'])) for o in labels}
    inside = [s for s in segs if lab['y0'] + 17 < s['cy'] < low and lab['x0'] - 25 <= s['x0'] < right - 12 and not label_of(s['text']) and re.search(r'[A-Za-z0-9]', s['text'])]
    run = []
    for s in sorted((s for s in inside if s['y1'] - s['y0'] > 12), key=lambda s: s['x0']):
        if run and s['x0'] - max(r['x1'] for r in run) > 90: break
        run.append(s)
    return run


def spaced(second, first):
    """The second reader's characters with the first reader's spaces; where that is impossible, split before capitals."""
    if second and first and difflib.SequenceMatcher(None, squash(second), squash(first), autojunk=False).ratio() >= 0.6: second = N.respace(second, first)
    if second and ' ' not in second and len(second) > 9: second = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', second)
    return second


def combine(a, b, clean=lambda s: s.strip(' |_.,;:\'"-~') or None, two=True):
    """a = first reader's segments, b = second reader's. Returns value, trust and the reasons to check it."""
    ta, tb = ' '.join(s['text'] for s in a), ' '.join(s['text'] for s in b)
    va, vb = clean(ta) if ta else None, clean(tb) if tb else None
    doubts = []
    if not two:
        value = va
        if va: doubts.append('handwriting read by one reader only')           # one reader is wrong too often on handwriting to be trusted alone
    elif vb and va and squash(va) == squash(vb): value = max((va, vb), key=lambda v: v.count(' '))
    elif vb:
        value = spaced(vb, va) if va else spaced(vb, None)
        if va: doubts.append('the two readers disagree')
        elif sum(s['conf'] for s in b) / len(b) < 90: doubts.append('found by one reader only, with low confidence')
    else:
        value = va
        if va: doubts.append('found by the first reader only')
    if value is None: doubts.append('not read')
    agree = two and va and vb and squash(va) == squash(vb)
    return dict(value=value, first=va, second=vb, doubts=doubts, confidence='review' if doubts else 'high' if agree else 'medium')


def as_date(text, not_after=None):
    d = G.date_of(text)
    if d: return d
    m = re.search(r'(?<!\d)(\d{1,2})\s?[/\-.]\s?(\d{1,2})\s?[/\-.]\s?(\d{4}|\d{2})(?!\d)', text.replace('O', '0').replace('o', '0'))
    if not m: return None
    y = int(m[3])
    if y < 100: y += 2000 if y <= (not_after or 2026) % 100 else 1900
    d = f'{y:04d}-{int(m[1]):02d}-{int(m[2]):02d}'
    return d if G.date_of(d) else None


def handwriting(s):
    """Undo confusions the readers make on hand-style writing: '+' for t, letters o for zeros after a digit, 'mG' for MG."""
    if not s: return s
    s = re.sub(r'(?<=[A-Za-z])\+|\+(?=[a-z])', 't', s)
    s = re.sub(r'(?<=\d)[oO]+(?=\s*[mM]|\b)', lambda m: '0' * len(m[0]), s)
    return re.sub(r'(?<![A-Za-z])[mM]\s?G\b|(?<=\d)\s?[mM]G\b', ' MG', s).replace('  ', ' ').strip()


def repair_dose(s):
    """In the amount just before the unit, letters that hand-style writing confuses with digits become digits ("Soo MG" -> "500 MG")."""
    def fix(m):
        t = m[1]
        if not re.search(r'\d|^[Ssq][oO0]', t): return m[0]
        return t.translate(str.maketrans('oOSsqlI', '0055911')) + ' MG'
    return re.sub(r'(?<![A-Za-z])([0-9oOSsqlI]{1,4})\s?[mM]\s?[gG](?![A-Za-z])', fix, re.sub(r'(?<=[a-z]{4})(?=(?:[Ss][oO0]{1,2}|q\d)\s?[mM])', ' ', s))


def digits_of(text): return re.sub(r'\D', '', text.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1'))


def cleaner(field, year=None):
    def plain(s):
        t = s.strip(' |_.,;:\'"-~')
        if re.search(r'[a-z]', t): t = re.sub(r'^(?:[A-Z.\-]{10,}\s+)+', '', t)          # a tiny printed field name, misread, in front of the writing
        return handwriting(t) or None
    if field == 'medication': return lambda s: repair_dose(handwriting(s.strip(' |_.,;:\'"-~'))) or None
    if field in ('birth_date', 'form_date'): return lambda s: as_date(s, year)
    if field == 'phone':
        def phone(s):
            d = digits_of(s); return f'{d[:3]}-{d[3:6]}-{d[6:]}' if len(d) == 10 else plain(s)
        return phone
    if field == 'ssn_last4':
        def ssn(s):
            m = re.search(r'(\d{4})\D*$', s.replace('O', '0')); return 'XXX-XX-' + m[1] if m else None
        return ssn
    if field == 'postal_code':
        def zipc(s):
            d = digits_of(s)
            return d[:5] if len(d) >= 5 else plain(s)
        return zipc
    if field == 'state':
        def state(s):
            t = re.sub('[^A-Za-z]', '', s); return t.upper() if len(t) == 2 else plain(s)
        return state
    if field == 'middle_initial':
        def mi(s):
            t = re.sub('[^A-Za-z]', '', s); return t.upper()[:2] or None
        return mi
    if field in ('member_id', 'group_number'): return lambda s: re.sub(r'\s+', '', s.strip(' |_.,;:\'"~')).upper() or None
    return plain


def box_label(box, one, two, boxes):
    """The printed words right of a tick box, as each reader saw them. The box itself is often read as a character, so only words starting after it count."""
    mid = box['y'] + box['h'] / 2; right = box['x'] + box['w']
    stop = min([o['x'] for o in boxes if o is not box and o['page'] == box['page'] and abs(o['y'] - box['y']) < box['h'] and o['x'] > right], default=10 ** 6)
    level = lambda s: s['page'] == box['page'] and abs(s['cy'] - mid) < box['h'] * 0.8
    words = sorted(w for s in one if level(s) for w in s['words'] if right + 2 <= w[0] < stop - 4)
    run = []; end = right
    for x0, x1, t in words:
        if x0 - end > (60 if not run else 30): break
        run.append(t); end = x1
    first = re.sub(r'^[^A-Za-z]+', '', ' '.join(run)).strip(' |_.,;:\'"')
    near = sorted((s for s in two if level(s) and s['x1'] > right + 6 and box['x'] - 20 <= s['x0'] < min(right + 60, stop - 5)), key=lambda s: s['x0'])
    t = near[0]['text'] if near else ''
    if near and near[0]['x0'] < right - 5: t = re.sub(r'^.{0,2}?(?=[A-Z][a-z])', '', re.sub(r'^[^A-Za-z]+', '', t))
    return [first, re.sub(r'^[^A-Za-z]+', '', t).strip(' |_.,;:\'"')]


def heading_in(text):
    s = letters(text)
    if difflib.SequenceMatcher(None, s[:8], 'icertify', autojunk=False).ratio() >= 0.8 and len(s) > 25: return 'end'      # the sentence above the signature
    if not s or s.startswith('continued') or len(text) > 60: return None
    for cat, words in HEADINGS:
        for w in words:
            if (w in s and len(s) <= len(w) + 22) or (len(w) >= 9 and difflib.SequenceMatcher(None, s[-len(w):], w, autojunk=False).ratio() >= 0.85): return cat
    return None


# ---------------------------------------------------------------- fallback when a field name is unreadable
RACES = ('White', 'Black or African American', 'Asian', 'American Indian or Alaska Native', 'Native Hawaiian or Other Pacific Islander')
ETHNICITIES = ('Not Hispanic or Latino', 'Hispanic or Latino')
LANGUAGES = ('English', 'Spanish', 'Portuguese', 'Chinese', 'French', 'Vietnamese', 'Arabic', 'Russian')
STATES = set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())


def nearest(text, vocabulary, floor):
    s = letters(handwriting(text))
    if len(s) < 4: return None
    best = max(vocabulary, key=lambda v: difflib.SequenceMatcher(None, s, letters(v), autojunk=False).ratio())
    return best if difflib.SequenceMatcher(None, s, letters(best), autojunk=False).ratio() >= floor else None


def shapes():
    return dict(
        phone=lambda t: (lambda m: f'{m[1]}-{m[2]}-{m[3]}' if m else None)(re.search(r'(?<!\d)(555|[2-9]\d\d)\s?-\s?(\d{3})\s?-\s?(\d{4})(?!\d)', t)) if not re.search(r'(?i)tel|fax|\(', t) else None,
        ssn_last4=lambda t: (lambda m: 'XXX-XX-' + m[1] if m else None)(re.search(r'(?i)[xk]{2,3}\s?-\s?[xk]{2}\s?-\s?(\d{4})(?!\d)', t)),
        race=lambda t: nearest(t, RACES, 0.75), ethnicity=lambda t: nearest(t, ETHNICITIES, 0.75), language=lambda t: nearest(t, LANGUAGES, 0.75),
        address_line=lambda t: handwriting(t) if re.match(r'^\d{1,5}\s?[A-Z][a-z]+\s?[A-Z]?[a-z]*', t.strip()) and not re.search(r'(?i)@|555|\b[A-Z]{2}\s?\d{5}', t) and len(t) < 40 else None,
        insurance_plan=lambda t: handwriting(t) if re.search(r'(?i)\((?:ppo|hmo|epo|pos)\)|medicare|medicaid', t) else None)


def by_shape(R, one, two, heads, has_second):
    body = lambda s: s['n'] == 0 and 0.11 * s['height'] < s['cy'] < 0.9 * s['height'] and s['y1'] - s['y0'] > 18
    taken = [squash(str(g['value'])) for g in R['fields'].values() if g['value']]
    def put(field, a, b, clean, why):
        g = combine(a, b, clean, two=has_second)
        if not g['value']: return
        g['doubts'] = [d for d in g['doubts'] if d != 'not read'] + [why]; g['confidence'] = 'review'; g['page'] = (a or b)[0]['page']; R['fields'][field] = g
    why = 'the field name was unreadable: found by the shape of the value'
    for field, shape in shapes().items():
        if R['fields'][field]['value']: continue
        hit = [next((s for s in sorted(filter(body, segs), key=lambda s: s['cy']) if shape(s['text']) and squash(shape(s['text'])) not in taken), None) for segs in (one, two)]
        a, b = ([h] if h else [] for h in hit)
        if a and b and abs(a[0]['cy'] - b[0]['cy']) > 40: a = []
        put(field, a, b, lambda t, f=shape: f(t), why)
    # dates written on page 1: the registration date is the latest, the birth date the earliest
    found = [(as_date(s['text']), s) for segs in (two, one) for s in segs if body(s) and as_date(s['text'])]
    if found:
        days = sorted(found, key=lambda f: f[0])
        for field, (d, s) in (('birth_date', days[0]), ('form_date', days[-1])):
            if not R['fields'][field]['value'] and (len({x for x, _ in found}) > 1 or field == 'form_date'): put(field, [], [s], lambda t: as_date(t), why)
    # state and postal code stand together in the address block
    for segs, who in ((two, 1), (one, 0)):
        for s in sorted(filter(body, segs), key=lambda s: s['cy']):
            if s['text'].strip(' .,|') in STATES and not R['fields']['state']['value']: put('state', [s] if who == 0 else [], [s] if who == 1 else [], lambda t: t.strip(' .,|'), why)
            if re.fullmatch(r'\W*\d{5}\W*', s['text']) and not R['fields']['postal_code']['value']: put('postal_code', [s] if who == 0 else [], [s] if who == 1 else [], lambda t: re.sub(r'\D', '', t), why)
    def beside(anchor_value, picks, left):
        for who, segs in ((1, two), (0, one)):
            a = next((s for s in filter(body, segs) if anchor_value and squash(anchor_value)[:8] in squash(handwriting(s['text']))), None)
            if a is None: continue
            row = sorted((s for s in segs if body(s) and abs(s['cy'] - a['cy']) < 28 and (s['x1'] < a['x0'] - 40 if left else s['x0'] > a['x1'] + 40)), key=lambda s: s['x0'])
            for field, i, test in picks:
                if not R['fields'][field]['value'] and len(row) > i and test(row[i]['text']): put(field, [row[i]] if who == 0 else [], [row[i]] if who == 1 else [], cleaner(field), 'the field name was unreadable: found by its place beside another value')
    st = R['fields']['state']
    if st['value'] and not R['fields']['city']['value']:
        for who, segs in ((1, two), (0, one)):
            a = next((s for s in sorted(filter(body, segs), key=lambda s: s['cy']) if s['text'].strip(' .,|') == st['value']), None)
            if a is None: continue
            row = [s for s in segs if body(s) and abs(s['cy'] - a['cy']) < 28 and s['x1'] < a['x0'] - 40 and len(letters(s['text'])) >= 3]
            if row: put('city', [row[0]] if who == 0 else [], [row[0]] if who == 1 else [], cleaner('city'), 'the field name was unreadable: found by its place beside the state'); break
    beside(R['fields']['insurance_plan']['value'], (('member_id', 0, lambda t: sum(c.isdigit() for c in t) >= 4), ('group_number', 1, lambda t: sum(c.isalnum() for c in t) >= 4)), False)
    # the reason for the visit is written under its section heading, which is printed large
    if not R['fields']['chief_complaint']['value']:
        h = next((h for h in heads if h['cat'] == 'reason'), None)
        if h:
            under = lambda segs: sorted((s for s in segs if s['n'] == h['n'] and h['y1'] + 18 < s['cy'] < h['y1'] + 105 and s['y1'] - s['y0'] > 22), key=lambda s: s['x0'])
            put('chief_complaint', under(one), under(two), cleaner('chief_complaint'), 'taken from under the section heading')


def parse_document(pages, second=None, pdf=None):
    one, two, labels, boxes, heads = [], [], [], [], []
    for n, p in enumerate(pages):
        a, b = segments(p, second.get(p['page']) if second else None); one += a; two += b
        width = p['width'] * (B.DPI / 300 if p['width'] > 2000 else 1.0); height = p['height'] * (B.DPI / 300 if p['width'] > 2000 else 1.0)
        for s in a + b: s['n'] = n; s['width'] = width; s['height'] = height
        labels += [dict(l, n=n) for l in find_labels(a, b)]
        if pdf: boxes += [dict(o, page=p['page'], n=n) for o in B.find_boxes(B.page_image(pdf, p['page']))]
    boxes = B.same_size(boxes)
    for segs in (one, two):
        for s in segs:
            c = heading_in(s['text'])
            if c and not any(h['n'] == s['n'] and abs(h['cy'] - s['cy']) < 15 for h in heads) and not any(abs(o['y'] + o['h'] / 2 - s['cy']) < o['h'] and 0 < s['x0'] - o['x'] < 80 and o['page'] == s['page'] for o in boxes):
                heads.append(dict(cat=c, n=s['n'], cy=s['cy'], y1=s['y1'], text=s['text']))
    heads.sort(key=lambda h: (h['n'], h['cy']))
    R = dict(fields={}, conditions=[], medications=[], allergies=[], other_ticks=[], page_warnings=Q.warnings_for(pages, second))
    poor = {w['page'] for w in R['page_warnings']}

    # ---- written fields
    year = None
    order = [f for f, _ in FIELD_WORDS if f not in NOT_VALUES and f != 'signature']
    order.sort(key=lambda f: f != 'form_date')
    for field in order:
        lab = next((l for l in sorted(labels, key=lambda l: (l['n'], l['cy'])) if l['field'] == field), None)
        if lab is None: R['fields'][field] = dict(value=None, doubts=['field name not found'], confidence='review', page=None); continue
        here = [l for l in labels if l['n'] == lab['n']]
        a = region_text([s for s in one if s['n'] == lab['n']], lab, here, lab['width']); b = region_text([s for s in two if s['n'] == lab['n']], lab, here, lab['width'])
        g = combine(a, b, cleaner(field, year), two=bool(second)); g['page'] = lab['page']
        if field == 'form_date' and g['value']: year = int(g['value'][:4])
        if field == 'emergency_contact' and not any(len(letters(v or '')) >= 4 for v in (g.get('first'), g.get('second'))): g = dict(value=None, doubts=['left blank'], confidence='medium', page=lab['page'])
        R['fields'][field] = g
    by_shape(R, one, two, heads, bool(second))
    street = R['fields']['address_line']
    if street['value'] and re.match(r'[GSBl]\d', street['value']):
        street['value'] = street['value'][0].translate(str.maketrans('GSBl', '6581')) + street['value'][1:]
        street['doubts'] = street['doubts'] + ['the house number was repaired from a look-alike letter']; street['confidence'] = 'review'
    code = R['fields']['postal_code']
    if code['value'] == '00000': code['doubts'] = code['doubts'] + ['00000 is not a real postal code']; code['confidence'] = 'review'
    born, form = R['fields']['birth_date'], R['fields']['form_date']
    if born['value'] and form['value'] and born['value'] > form['value']: born['doubts'].append('after the registration date'); born['confidence'] = 'review'

    # ---- signature and its date: written above the line, the printed name of the line below it
    lab = next((l for l in labels if l['field'] == 'signature'), None)
    if lab:
        pick = lambda segs: sorted((s for s in segs if s['n'] == lab['n'] and lab['y0'] - 85 < s['cy'] < lab['y0'] - 8 and s['x0'] < lab['x0'] + 600 and s['y1'] - s['y0'] > 22 and not heading_in(s['text'])), key=lambda s: s['x0'])
        R['fields']['signature'] = dict(combine(pick(one), pick(two), two=bool(second)), page=lab['page'])
    else: R['fields']['signature'] = dict(value=None, doubts=['signature line not found'], confidence='review', page=None)
    if not R['fields']['signature']['value']:                  # otherwise: the handwriting just under the sentence the patient signs
        h = next((h for h in reversed(heads) if re.search(r'(?i)certify', h['text'])), None)
        if h:
            under = lambda segs: sorted((s for s in segs if s['n'] == h['n'] and h['y1'] + 8 < s['cy'] < h['y1'] + 120 and s['x0'] < 0.5 * s['width'] and s['y1'] - s['y0'] > 28), key=lambda s: s['x0'])
            g = combine(under(one), under(two), cleaner('signature'), two=bool(second))
            if g['value']: g['doubts'].append('taken from under the sentence the patient signs'); g['confidence'] = 'review'; g['page'] = (under(one) or under(two))[0]['page']; R['fields']['signature'] = g

    sig = R['fields']['signature']['value']
    m = re.match(r'^([A-Z][a-z\'\-]+)\s+(?:([A-Z])\.\s*)?([A-Z][A-Za-z\'\-]+)$', (sig or '').strip())
    if m:
        for field, v in (('given_name', m[1]), ('middle_initial', m[2]), ('family_name', m[3])):
            if v and not R['fields'][field]['value']: R['fields'][field] = dict(value=v, doubts=['taken from the signature'], confidence='review', page=R['fields']['signature']['page'])

    # ---- tick boxes
    for o in boxes:
        a, b = box_label(o, one, two, boxes); o['labels'] = (a, b)
        words = [w for w in (a, b) if w]
        o['marital'] = next((m for w in words for m in MARITAL if difflib.SequenceMatcher(None, letters(w), m.lower()).ratio() >= 0.75), None)
        o['none_allergy'] = any('knownallerg' in letters(w) or difflib.SequenceMatcher(None, letters(w)[:16], 'noknownallergies').ratio() >= 0.75 for w in words)
        o['yes_list'] = any(letters(w).startswith('yes') for w in words)
    sex = next((l for l in labels if l['field'] == 'gender'), None)
    sex_boxes = sorted((o for o in boxes if sex and o['n'] == sex['n'] and -10 < o['y'] - sex['y0'] < 100 and -40 < o['x'] - sex['x0'] < 220), key=lambda o: o['x'])[:2]
    if not sex_boxes:
        top = [o for o in boxes if o['n'] == 0 and not o['marital'] and o['y'] < 0.45 * 2200]
        pairs = [(a, b) for a in top for b in top if abs(a['y'] - b['y']) < 18 and 30 < b['x'] - a['x'] < 120]
        if len(pairs) == 1: sex_boxes = list(pairs[0]); sex = dict(page=pairs[0][0]['page'], unread=True)
    def sex_letter(o):
        for w in o['labels']:
            m = re.match(r'(?i)(male|female|m|f)(?![a-z])', w)
            if m: return m[1][0].upper()
    ticked = [o for o in sex_boxes if o['ticked']]
    if len(ticked) == 1:
        c = sex_letter(ticked[0]); d = []
        if c is None and len(sex_boxes) == 2:
            other = sex_letter(next(o for o in sex_boxes if o is not ticked[0]))
            c = {'M': 'F', 'F': 'M'}.get(other) or ('M' if ticked[0] is sex_boxes[0] else 'F'); d = ['the letter beside the box was not read']
        if not ticked[0]['sure']: d.append('the tick is faint')
        if sex.get('unread'): d.append('the word SEX was not read: two boxes side by side taken as the sex boxes')
        R['fields']['gender'] = dict(value={'M': 'male', 'F': 'female'}.get(c), doubts=d, confidence='review' if d or not c else 'high', page=sex['page'])
    else: R['fields']['gender'] = dict(value=None, doubts=['two sex boxes ticked' if ticked else 'no ticked sex box found'], confidence='review', page=sex['page'] if sex else None)
    ms = [o for o in boxes if o['marital']]; ticked = [o for o in ms if o['ticked']]
    if len(ticked) == 1: R['fields']['marital_status'] = dict(value=ticked[0]['marital'], doubts=[] if ticked[0]['sure'] else ['the tick is faint'], confidence='high' if ticked[0]['sure'] else 'review', page=ticked[0]['page'])
    else: R['fields']['marital_status'] = dict(value=None, doubts=['two marital boxes ticked' if ticked else 'no ticked marital box with a readable name'], confidence='review', page=None)
    used = {id(o) for o in sex_boxes + ms}

    def section_of(n, y):
        before = [h for h in heads if (h['n'], h['cy']) < (n, y)]
        return before[-1]['cat'] if before else None
    for o in boxes:
        if id(o) in used: continue
        a, b = o['labels']; name = a if a and len(letters(a)) >= len(letters(b)) - 2 else spaced(b, a)
        if o['none_allergy']:
            if o['ticked']: R['allergies'].append(dict(value='No known allergies', doubts=[], confidence='high', page=o['page']))
            continue
        if o['yes_list']:
            row = lambda segs: sorted((s for s in segs if s['page'] == o['page'] and abs(s['cy'] - (o['y'] + o['h'] / 2)) < 30 and s['x0'] > o['x'] + 60), key=lambda s: s['x0'])
            g = combine(row(one), row(two), lambda s: re.sub(r'(?i)^.*?list\s*[:;]?', '', s).strip(' |_.,;:') or None, two=bool(second))
            if g['value']:
                for item in g['value'].split(','):
                    if len(letters(item)) >= 3: R['allergies'].append(dict(value=item.strip(), doubts=g['doubts'], confidence=g['confidence'], page=o['page']))
            elif o['ticked']: R['allergies'].append(dict(value=None, doubts=['"yes" is ticked but the list was not read'], confidence='review', page=o['page']))
            continue
        if not o['ticked']: continue
        where = section_of(o['n'], o['y'])
        d = []
        if not o['sure']: d.append('the tick is faint')
        if len(letters(name)) < 3: d.append('the name beside the box was not read')
        if where != 'history': d.append('not clearly inside the medical history section')
        if second and a and b and N.norm(a) != N.norm(b): d.append('the two readers disagree on the name')
        item = dict(value=name or None, doubts=d, confidence='review' if d else 'high', page=o['page'])
        (R['conditions'] if where in ('history', None) else R['other_ticks']).append(item)

    # ---- medication list: the written lines under the medicines heading
    for i, h in enumerate(heads):
        if h['cat'] != 'medications': continue
        after = next((g for g in heads[i + 1:] if g['cat'] != 'medications'), None)
        inside = lambda s: s['n'] == h['n'] and s['cy'] > h['y1'] + 4 and (after is None or (s['n'], s['cy']) < (after['n'], after['cy'] - 12)) and s['cy'] < h['y1'] + 215 and s['y1'] - s['y0'] > 18 and len(letters(s['text'])) >= 4 and s['cy'] < s['height'] * 0.92
        rows = []
        for who, segs in ((0, one), (1, two)):
            for s in filter(inside, segs):
                r = next((r for r in rows if abs(r['cy'] - s['cy']) < 22), None)
                if r is None: r = dict(cy=s['cy'], page=s['page'], by=([], [])); rows.append(r)
                r['by'][who].append(s)
        for r in sorted(rows, key=lambda r: r['cy']):
            a, b = (sorted(x, key=lambda s: s['x0']) for x in r['by'])
            g = combine(a, b, cleaner('medication'), two=bool(second)); g['page'] = r['page']
            if g['value'] and re.match(r'(?i)\W*(i certify|continued)', g['value']): break
            if g.get('first') and g.get('second') and N.norm(g['first']) != N.norm(g['second']) and re.findall(r'\d+', g['first']) != re.findall(r'\d+', g['second']):
                g['doubts'].append('the readers disagree on the dose')
            if g['value'] and any(v and re.findall(r'\d+', v) != re.findall(r'\d+', raw) for v, raw in ((g.get('first'), ' '.join(s['text'] for s in a)), (g.get('second'), ' '.join(s['text'] for s in b)))):
                g['doubts'].append('the dose was repaired from look-alike letters')
            if g['value']:
                g['confidence'] = 'review' if g['doubts'] else g['confidence']
                R['medications'].append(g)
        break
    for group in (R['conditions'], R['medications'], R['allergies']) + (list(R['fields'].values()),):
        for g in group:
            if g.get('page') in poor and 'the page was poorly read' not in g['doubts']: g['doubts'] = g['doubts'] + ['the page was poorly read']; g['confidence'] = 'review'
    return R


# ---------------------------------------------------------------- scoring
SIMPLE = ('form_date', 'family_name', 'given_name', 'middle_initial', 'birth_date', 'gender', 'address_line', 'city', 'state', 'postal_code', 'phone', 'ssn_last4', 'marital_status',
          'language', 'race', 'ethnicity', 'insurance_plan', 'member_id', 'group_number', 'chief_complaint', 'signature')


def score(R, facts, C, wrong, where):
    F = collections.defaultdict(list)
    for f in facts: F[f['type']].append(f)
    def add(k, ok, marked, detail=None, exact=None):
        C[k].update(n=1, ok=bool(ok), silent=not ok and not marked)
        if exact is not None: C[k].update(exact=bool(exact))
        if not ok: wrong.append((k, where, detail, 'marked' if marked else 'SILENT'))
    for t in SIMPLE:
        for f in F[t][:1]:
            want = f['iso'] if t in ('birth_date', 'form_date') else f['value'] if t == 'gender' else f['printed']
            g = R['fields'][t]; v = g['value']
            ok = v is not None and squash(str(v)) == squash(str(want))
            add(t, ok, g['confidence'] == 'review' or v is None, (want, v), None if t in ('birth_date', 'form_date', 'gender') else v is not None and str(v) == str(want))
    g = R['fields']['emergency_contact']; add('emergency contact left empty', g['value'] is None, g['confidence'] == 'review', g['value'])
    for t, key in (('condition', 'conditions'), ('medication', 'medications'), ('allergy', 'allergies')):
        left = list(R[key])
        for f in F[t]:
            sim = lambda g: difflib.SequenceMatcher(None, squash(f['printed']), squash(g['value'] or ''), autojunk=False).ratio()
            g = max(left, key=sim, default=None)
            if g and sim(g) < 0.6: g = None
            if g: left.remove(g)
            ok = g and squash(g['value']) == squash(f['printed'])
            add(t, ok, g is None or g['confidence'] == 'review', (f['printed'], g and g['value']), g and g['value'] == f['printed'])
            if t == 'medication':
                add('medication: dose digits right', g and re.findall(r'\d+', g['value']) == re.findall(r'\d+', f['printed']), g is None or g['confidence'] == 'review', (f['printed'], g and g['value']))
        C['produced ' + t].update(total=len(R[key]), extra=len(left), extra_silent=sum(g['confidence'] != 'review' for g in left), review=sum(g['confidence'] == 'review' for g in R[key]))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    C = collections.defaultdict(collections.Counter); per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); wrong = []; out = []; cache = {}; n = 0; kind = 'mixed' if a.set.startswith('mixed') else 'pure'
    for name, d, layout, pages, facts in N.documents(a.set, 'intake_form'):
        if a.readers == 2 and name not in cache: cache = {name: N.second_reader(a.set, name)}
        R = parse_document(pages, cache.get(name), os.path.join(G.B, kind, name + '.fax.pdf')); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=R)); n += 1
        score(R, facts, C, wrong, (name, pages[0]['page'])); score(R, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'intake_{tag}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'intake_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); keys = [k for k in C if not k.startswith('produced ')]; pct = lambda ok, t: f'{100 * ok / t:.1f}%' if t else '-'
    print(f'{a.set}, {a.readers} reader(s): {n} intake forms\n{"what":34s}{"in answer key":>14s}{"correct":>9s}{"exact":>8s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    for k in keys:
        c = C[k]; print(f'{k:34s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{(pct(c["exact"], c["n"]) if "exact" in c else ""):>8s}{c["silent"]:19d}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    tot = lambda T: pct(sum(T[k]['ok'] for k in keys), sum(T[k]['n'] for k in keys))
    print(f'{"ALL CHECKS":34s}{sum(C[k]["n"] for k in keys):14d}{tot(C):>9s}{"":8s}{sum(C[k]["silent"] for k in keys):19d}' + ''.join(f'{tot(per[l]):>8s}' for l in lays))
    for k in C:
        if k.startswith('produced '): c = C[k]; print(f'  {k}: {c["total"]} | to review {c["review"]} | match nothing {c["extra"]} (unmarked {c["extra_silent"]})')
    rev = sum(g['confidence'] == 'review' for r in out for g in list(r['document']['fields'].values()))
    print(f'  fields sent to review: {rev} of {sum(len(r["document"]["fields"]) for r in out)}')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
