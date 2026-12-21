"""Stage 2, discharge summaries: header details, headed sections, list items and tables.
Run:   python tools/stage2_discharge.py --set dev        layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_discharge.py --set heldout    layout 3, test patients of round 3 (run only after the code is frozen)
       python tools/stage2_discharge.py --set mixed-dev / mixed-check [--readers 2]
Which pages form a discharge summary comes from the answer key (so only extraction is measured); its facts are used ONLY for scoring.
This is raw content extraction: items stay as printed. Finding entities inside running text and giving them codes is later work."""
import json, os, re, sys, collections, difflib, argparse, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_sections as S
import stage2_lab as G
import stage2_patient as P


def classify(s):
    """Section category from general discharge-summary wording (s = heading with only its letters)."""
    a = lambda w: S.about(s, w)
    if s in ('pmh', 'pmhx'): return 'history'
    if s in ('psh', 'pshx'): return 'procedures'
    if a('medication') or a('medicine') or a('meds') or a('prescription') or s.startswith('drugs'):
        if a('discharge'): return 'discharge_meds'
        if a('prior') or a('admission') or a('before') or a('preadmission'): return 'prior_meds'
        if a('home') or a('current'): return 'home_meds'          # "home medications" can mean before the stay or to take home: decided by what is under it
        if a('administered') or a('given') or a('inpatient') or a('during'): return 'given_meds'
        return 'meds'
    if a('diagnos'): return 'diagnoses'
    if a('immuni') or a('vaccin'): return 'immunizations'
    if a('allerg'): return 'allergies'
    if a('procedure') or a('operation') or a('interventions'): return 'procedures'
    if a('course') or (a('summary') and 'day' not in s and 'discharge' not in s): return 'course'
    if 'day' in s and a('summary'): return 'days'
    if a('history') or a('comorbid'): return 'history'
    if a('vital'): return 'vitals'
    if a('results') or a('laborator') or s == 'labs' or a('investigations'): return 'results'
    if a('instruction') or a('education'): return 'instructions'
    if a('follow'): return 'followup'
    return None


HEADER_LABELS = [('admission_date', r'(?:date\s*of\s*)?admi(?:ssion|tted)(?:\s*date)?|\bdate\s*in\b'), ('discharge_date', r'(?:date\s*of\s*)?discharge[d]?(?:\s*date)?|\bdate\s*out\b'),
                 ('attending', r'(?:attending|discharging)(?:\s*physician|\s*doctor)?'), ('visit_number', r'(?:visit|encounter|account|case)\s*(?:no\.?|number|#|id)'),
                 (None, r'disposition'), (None, r'length\s*of\s*stay'), (None, r'days\s*in\s*hospital'), (None, r'sex\b'), (None, r'gender'), (None, r'\bmrn\b'), (None, r'patient\s*(?:id|name)?'), (None, r'date\s*of\s*birth|\bdob\b')]
HEADER_LABELS = [(f, re.compile(p, re.I)) for f, p in HEADER_LABELS]
ROUTES = r'\b(PO|IV|IM|SC|SQ|SL|PR|TOP|INH|NEB|oral(?:ly)?|intravenous|subcutaneous|sublingual|topical|inhaled)\b'
RX_FREQ = re.compile(r'((?:once|twice|three times|four times)\s*(?:a\s*)?(?:daily|day|weekly)|daily|nightly|at bedtime|as needed|every\s*\d+\s*hours?|\bBID\b|\bTID\b|\bQID\b|\bQHS\b|\bPRN\b|weekly|monthly)', re.I)


def header_fields(rows):
    out = collections.defaultdict(list)
    for r in rows:
        text = ' | '.join(r['cells'])
        hits = sorted(((m.start(), -(m.end() - m.start()), m.end(), f) for f, rx in HEADER_LABELS for m in rx.finditer(text)), key=lambda h: h[:2])
        clean = []
        for s, _, e, f in hits:
            if not clean or s >= clean[-1][1]: clean.append((s, e, f))
        for k, (s, e, f) in enumerate(clean):
            if f is None: continue
            seg = text[e:clean[k + 1][0] if k + 1 < len(clean) else len(text)]
            if f.endswith('date'): v = G.date_of(seg[:40])
            elif f == 'attending': v = P.person(seg)
            else: v = P.value_of('accession', seg)
            if v: out[f].append(v)
    return {f: v[0] for f, v in out.items()}


def med_header(text):
    """The column titles of a medication table."""
    s = S.squash(text)
    return bool(re.search(r'(?i)\b(medication|drug|medicine|med)\b', text) and re.search(r'(?i)\b(d[o0e]se|strength)\b', text) and (S.about(s, 'frequency') or 'route' in s or 'often' in s or 'schedule' in s))


def hint(text, now):
    """Name a section from its content, for pages where the heading itself could not be read."""
    if med_header(text): return None if now in ('meds', 'home_meds') else 'discharge_meds'
    if re.match(r'(?i)\W*(measurement|vital)\b.*\b(value|result|reading)', text): return 'vitals'
    if re.match(r'(?i)\W*test\b.*\bresult\b.*\b(flag|unit)', text): return 'results'
    if re.match(r'(?i)\W*blood pressure\W+\d{2,3}\s*/\s*\d', text): return 'vitals'
    if re.match(r'(?i)\W*no known (drug )?allerg', text) and now != 'course': return 'allergies'
    if re.match(r'(?i)\W*no new (discharge )?medications', text): return None if now == 'meds' else 'discharge_meds'
    if re.search(r'(?i)\byear[- ]old\b|^\W*medications administered', text): return 'course'
    return None


RX_AMOUNT = re.compile(r'(?<![A-Za-z])([0-9OoSIl|]+(?:[.,][0-9OoSIl|]+)?)(?=\s?(?:mg|mcg|meg|ml|unt)(?![A-Za-z]))', re.I)


def repair_amounts(t):
    """Letters the OCR puts inside a dose ("SO mcg", "o.5 mL", "8I MG", "meg"). Returns (text, was anything changed)."""
    u = RX_AMOUNT.sub(lambda m: m[1].translate(str.maketrans('OoSIl|', '005111')) if re.search(r'[0-9OS]', m[1]) else m[1], t)
    u = re.sub(r'(?<=\d )m[e¢]g(?![A-Za-z])|(?<=\d)m[e¢]g(?![A-Za-z])', 'mcg', u)
    return u, u != t


def item_doubts(rows, name, lost):
    out = []
    if min(r['conf'] for r in rows) < 80 or min(r['low'] for r in rows) < 35: out.append('low OCR confidence')
    if any(id(r) in lost for r in rows): out.append('follows a gap where a heading may be missing')
    if re.search(r'[{}\[\]|~_=<>\\^]|\s[^A-Za-z0-9 (/&+-]\s', name) or len(re.sub('[^A-Za-z]', '', name)) < 3: out.append('unusual characters')
    return out


def trim_note(t, word):
    """Take a closing note such as "(principal)" off a list item, allowing OCR damage. Returns (item, found)."""
    m = re.search(r'\s*[\(\{\[]\s*([A-Za-z]{4,14})\W*$', t)
    if m and difflib.SequenceMatcher(None, m[1].lower(), word).ratio() >= 0.6: return t[:m.start()], True
    return t, False


def take_since(t):
    m = re.search(r'\s*[\(\{\[]\s*s[il1]n\w{1,3}\s*([0-9Il|O]{4})\W*$', t, re.I)
    if not m: return t, None
    return t[:m.start()], m[1].translate(str.maketrans('Il|Oo', '11100'))


def cells_with_x(r):
    out = []; k = 0
    for c in r['cells']:
        n = len(c.split()); x = r['words'][min(k, len(r['words']) - 1)]['x']; k += n
        if re.search(r'[A-Za-z0-9]', c): out.append((c, x))
    return out


def med_table(rows, lost):
    """Discharge medication table: name | dose | route | frequency. A line without route or frequency continues the line above."""
    items = []; note = []
    for r in rows:
        text = ' | '.join(r['cells']).replace('_', ' ')
        if S.about(S.squash(text), 'frequency') or med_header(text) or (re.search(r'(?i)\b(medication|drug|medicine)\b', text) and re.search(r'(?i)\bd[o0e]se\b', text)): continue
        cells = [(c.replace('_', ' ').strip(), x) for c, x in cells_with_x(r)]; route = None; freq = RX_FREQ.search(text)
        for c, _ in cells[1:]:
            m = re.fullmatch(r'\W*' + ROUTES + r'\W*', c, re.I)
            if m: route = m[1]
        if route is None:
            m = re.search(ROUTES.replace('|oral(?:ly)?', '') + r'(?=\W+(?:once|twice|daily|every|as|at|\bBID|\bTID))', text)
            route = m[1] if m else None
        if route or freq:
            rest = []
            for c, x in cells:
                if route and (re.fullmatch(r'\W*' + re.escape(route) + r'\W*', c) or (freq and freq.group(0) in c)): c = re.sub(r'(?<![A-Za-z])' + re.escape(route) + r'(?![A-Za-z])', '', c)
                if freq: c = c.replace(freq.group(0), '')
                if re.search(r'[A-Za-z0-9]', c): rest.append((c.strip(' .,-|\'"'), x))
            dose = ''; dose_x = None
            if len(rest) > 1 and re.match(r'\W*[\dOoSIl]+[\d.,]*\s?(MG|MCG|ML|UNT|%|\d)', rest[-1][0], re.I): dose, dose_x = rest.pop()
            name = ' '.join(c for c, _ in rest)
            if not dose:                                          # the dose column ran into the name: the same amount is then printed twice
                m = re.search(r'^(.*)\s+(\d[\d.,]*)\s?((?:MG|MCG|ML|UNT)\b\W{0,3})$', name)
                if m and m[2] in m[1]: name, dose = m[1], f'{m[2]} {m[3]}'
                m = re.search(r'(?i)^(.*\b(?:tablet|capsule|solution|injection|spray|inhaler|patch|gel|cream|suspension))\s+(\S{1,6}\s?(?:MG|MCG|ML)\W{0,3})$', name) if not dose else None
                if m: name, dose = m[1], m[2]
            items.append(dict(name=name.strip(' .,-|\'"'), dose=dose.strip(' .,-|\'"'), dose_x=dose_x, route=route or '', frequency=freq.group(0) if freq else '', page=r['page'], rows=[r], text=r['text']))
        elif items and not re.match(r'(?i)\W*no\b', r['text']) and (r['text'][:1].islower() or items[-1]['name'].endswith(('/', 'oral', 'MG', 'ML'))):
            g = items[-1]; g['rows'].append(r); g['text'] += ' ' + r['text']
            for c, x in cells:
                if g['dose_x'] and x > g['dose_x'] - 60: g['dose'] += ' ' + c
                else: g['name'] += ' ' + c
        else: note.append(r['text'])
    for g in items:
        g['name'], a = repair_amounts(g['name']); g['dose'], b = repair_amounts(g['dose'])
        g['doubts'] = item_doubts(g['rows'], g['name'], lost) + (['a number was repaired'] if a or b else []) + (['route or frequency not read'] if not (g['route'] and g['frequency']) else [])
        del g['rows'], g['dose_x']
    return items, ' '.join(note)


def vital_rows(rows, lost):
    out = []
    for r in rows:
        t = r['text']; d = G.date_of(t)
        t2 = ' '.join(c for c, _ in cells_with_x(r) if re.search(r'[A-Za-z]{2}|\d', c))
        m = re.match(r'\W*([A-Za-z][A-Za-z .()\-]*?)\s*[:|;]?\s*(\d{2,3}\s*/\s*\d{2,3}|\d{1,4}(?:[.,]\d+)?)(?![\d/])\W{0,2}\s*(.*)$', t2)
        if m and not re.match(r'(?i)measurement|vital|hospital|day\b', m[1]):
            rest = re.split(r'\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2}-[A-Z]{3}-\d{4}', m[3])[0]
            out.append(dict(name=m[1].strip(' .'), value=m[2].replace(' ', '').replace(',', '.'), unit=rest.strip(' |.'), date=d, page=r['page'], text=t, doubts=item_doubts([r], m[1], lost)))
    common = collections.Counter(g['date'] for g in out if g['date']).most_common(1)
    for g in out:
        if not g['date']: g['doubts'].append('date not read')
        elif common and common[0][1] >= 3 and g['date'] != common[0][0]: g['doubts'].append('date differs from the other measurements')
    return out


def result_rows(rows, lost):
    out = []
    for r in rows:
        if G.is_column_header(r['text']) or re.match(r'(?i)\W*test\b.*\bresult\b', r['text']): continue
        words = r['words']; cells = []; k = 0
        for c in r['cells']: n = len(c.split()); cells.append(words[k:k + n]); k += n
        p = G.parse_row([c for c in cells if c], in_table=True); extra = []
        if not p:
            m = re.match(r'\W*([A-Za-z][A-Za-z0-9 ,()\-/]*?[A-Za-z0-9)])\s*[;:|.]*\s+(\d+(?:\.\d+)?)\.?\s+(\S*[/%]\S*)(?:\s|$)', r['text'])
            if not m: continue
            p = dict(name=m[1], value=m[2], unit=m[3], flag=''); extra = ['row read only partly']
        flag = p['flag']; last = r['words'][-1]['text'].strip('.,:;')
        if not flag and len(r['cells']) >= 3 and 0 < len(last) <= 3 and not G.unit_known(last) and not re.search(r'\d', last) and not p['name'].endswith(last): flag = '?'; extra.append('flag not readable')
        out.append(dict(name=p['name'], value=p['value'], unit=p['unit'], flag=flag, page=r['page'], text=r['text'], doubts=item_doubts([r], p['name'], lost) + extra))
    return out


RX_DATE_ITEM = r'\W*((?:\d{1,2}/\d{1,2}/\d{4})|(?:\d{4}-\d\d-\d\d)|(?:\d{1,2}[\- ][A-Za-z]{3}[\- ]\d{4})|(?:[A-Z][a-z]+\.? [0-9Il|i]{1,3}, ?\d{4}))\W*(.*)$'


def dated_items(rows, lost):
    out = []
    for it in S.list_items(rows):
        t = it['text']; m = re.match(RX_DATE_ITEM, t)
        name = (m[2] if m else t).strip(' .'); date = G.date_of(m[1] if m else t)
        name, changed = repair_amounts(name)
        out.append(dict(name=name, date=date, page=it['page'], text=t, doubts=item_doubts(it['rows'], name, lost) + ([] if date else ['date not read']) + (['a number was repaired'] if changed else [])))
    return out


def signer(rows):
    for i, r in enumerate(rows):
        m = re.search(r'((?:Dr|Or)[.,]?\s+[A-Z][A-Za-z .\'\-]+?),?\s*(?:M\.?D\b|\w{0,3}\s*[-–—]\s*\w+ing\s+Physician)', r['text'])
        if not m and i + 1 < len(rows) and re.search(r'(?i)\bsigned\b', rows[i + 1]['text']): m = re.match(r'\W*((?:Dr|Or)[.,]?\s+[A-Z][A-Za-z .\'\-]+)', r['text'])
        if m: return i, P.person(m[1])
    return None, None


def stay_dates(header, sections):
    """Admission and discharge dates are printed several times (header block, day-by-day list, course text): collect every reading and vote."""
    out = {}
    days = [G.date_of(r['text']) for s in sections if s['cat'] == 'days' for r in s['rows'] if re.search(r'(?i)\bday\s*\S', r['text'])]
    course = ' '.join(r['text'] for s in sections if s['cat'] == 'course' for r in s['rows'])
    D = r'([A-Z][a-z]+\.? \d{1,2}, ?\d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d\d-\d\d|\d{1,2}-[A-Za-z]{3}-\d{4})'
    for field, rx, pick in (('admission_date', r'(?i:admitted|presented)[^.]{0,80}?\bon\s+' + D, 0), ('discharge_date', r'(?i:discharged)[^.]{0,60}?\bon\s+' + D, -1)):
        reads = [(header[field], 'header')] if header.get(field) else []
        if days and days[pick]: reads.append((days[pick], 'day list'))
        m = re.search(rx, course)
        if m and G.date_of(m[1]): reads.append((G.date_of(m[1]), 'course text'))
        if not reads: out[field] = dict(value=None, doubts=['not found']); continue
        n = collections.Counter(v for v, _ in reads); best = max(n, key=lambda v: (n[v], any(v == a and how == 'header' for a, how in reads)))
        out[field] = dict(value=best, support=n[best], total=len(reads), doubts=(['the places that print this date disagree'] if len(n) > 1 else []) + (['read only once'] if len(reads) == 1 else []))
    a, b = out['admission_date']['value'], out['discharge_date']['value']
    if a and b and a > b:
        for f in out: out[f]['doubts'].append('admission is after discharge')
    return out


def header_all(pages_rows, sections, header_rows):
    """Header details with the support behind each."""
    first = header_fields(header_rows); out = stay_dates(first, sections)
    visits = [(v, n == 0) for n, rows in enumerate(pages_rows) for r in rows for v in [header_fields([r]).get('visit_number')] if v]
    short = [(m[1].upper(), False) for rows in pages_rows for r in rows[:4] for m in [re.search(r'(?i)\bvisit\s*[:#]\s*([A-Z0-9][A-Z0-9\-]{4,})', r['text'])] if m]
    g = P.vote('accession', visits + short)
    if g['value'] and re.search(r'\d[OSI]|[OSI]\d|-[A-F0-9]*[OSI]', g['value'].split('-', 1)[-1]): g['doubts'] = g['doubts'] + ['contains a letter that is easily a digit']
    out['visit_number'] = g
    att = first.get('attending'); out['attending'] = dict(value=att, doubts=[] if att else ['not found'])
    return out


def check_against_text(D):
    """Details that the document states a second time elsewhere: the attending doctor again under the signature, the sex again in the course text."""
    att = D['header']['attending']; sig = D['signature']
    if sig and not att['value']: D['header']['attending'] = dict(value=sig, doubts=['taken from the signature: the header was not read'])
    elif sig and norm(sig) != norm(att['value']): att['doubts'] = att['doubts'] + ['the signature names a different or differently spelled doctor']
    told = re.findall(r'(?i)year[- ]old\s+(female|male)\b', ' '.join(v for k, v in D['notes'].items() if k.startswith('course')))
    g = D['details']['gender']
    if told:
        if not g['value']: D['details']['gender'] = dict(g, value=told[0].lower(), confidence='medium', doubts=['taken from the course text: the header was not read'])
        elif g['value'] != told[0].lower(): D['details']['gender'] = dict(g, confidence='review', doubts=g['doubts'] + ['the course text says otherwise'])
    return D


def build(pages):
    """One reader's view of a document."""
    header, sections = S.split(pages, classify, hint)
    raw = [S.page_rows(p)[0] for p in pages]
    D = dict(signature=None, sections=[dict(cat=s['cat'], heading=s['heading'], text=' '.join(r['text'] for r in s['rows'])) for s in sections],
             diagnoses=[], history=[], procedures=[], prior_meds=[], discharge_meds=[], vitals=[], results=[], immunizations=[], allergies=[], notes=collections.defaultdict(str))
    D['header'] = header_all(raw, sections, header)
    for s in sections:
        rows = s['rows']; i, who = signer(rows)                   # the signature block closes whatever section it follows
        if i is not None: D['signature'] = who; rows = rows[:i]
        cat = s['cat']; lost = S.after_gap(rows); ambiguous = cat == 'home_meds'
        if ambiguous:
            table = any(med_header(' | '.join(r['cells'])) for r in rows) or sum(bool(RX_FREQ.search(r['text'])) for r in rows) >= 2
            cat = 'discharge_meds' if table else 'prior_meds'
        if cat in ('diagnoses', 'history', 'procedures', 'prior_meds', 'allergies'):
            for it in S.list_items(rows):
                t = it['text']; principal = False; since = None; extra = []
                if cat == 'diagnoses': t, principal = trim_note(t, 'principal')
                if cat == 'history': t, since = take_since(t)
                if cat == 'prior_meds':
                    t, changed = repair_amounts(t); extra = ['a number was repaired'] if changed else []
                if cat == 'allergies' and re.search(r'(?i)\bNKDA\b|no known (drug )?allerg', t): t = 'NKDA'
                t = t.strip(' .,;:'); t = t if t.count('(') <= t.count(')') else t + ')'
                if ambiguous: extra.append('the heading does not say whether these are old or new medicines')
                D[cat].append(dict(name=t, principal=principal, since=since, page=it['page'], text=it['text'], doubts=item_doubts(it['rows'], t, lost) + extra))
        elif cat in ('discharge_meds', 'meds'):
            items, note = med_table(rows, lost); D['discharge_meds'] += items; D['notes']['discharge_meds'] += ' ' + note
            if ambiguous:
                for g in items: g['doubts'].append('the heading does not say whether these are old or new medicines')
        elif cat == 'vitals': D['vitals'] += vital_rows(rows, lost)
        elif cat == 'results': D['results'] += result_rows(rows, lost)
        elif cat == 'immunizations': D['immunizations'] += dated_items(rows, lost)
        D['notes'][cat] += ' ' + ' '.join(r['text'] for r in rows)
    if D['signature'] is None:
        for rows in reversed(raw):
            _, who = signer(rows)
            if who: D['signature'] = who; break
    return D


def second_pages(pages, second):
    """The second OCR reader's pages in the same form as the first reader's."""
    out = []
    for p in pages:
        lines = [dict(ln, text=re.sub(r'^(\d{1,2}\.|[\u00b7\u2022])(?=[A-Za-z])', r'\1 ', ln['text'])) for ln in second[p['page']]['lines']]       # list numbers and bullets glued to the first word
        words = L.words_of_second(dict(second[p['page']], lines=lines), p['width'] / second[p['page']]['width'])
        out.append(dict(page=p['page'], width=p['width'], height=p['height'], words=[[w['x'], w['y'], w['w'], w['h'], w['conf'], w['text']] for w in words], text=' '.join(w['text'] for w in words)))
    return out


KINDS = ('diagnoses', 'history', 'procedures', 'prior_meds', 'allergies', 'discharge_meds', 'immunizations', 'vitals', 'results')
VALUES = dict(discharge_meds=('dose', 'route', 'frequency'), immunizations=('date',), vitals=('value', 'date'), results=('value', 'flag'), history=('since',))


def amounts(name):
    """The numbers inside an item's name, for comparing two readings of it."""
    return re.findall(r'\d+', re.sub(r'(?<=\d)[oO]|[oO](?=\d)', '0', name))


def merge(D, E):
    """Two readers: agreement raises trust; disagreement is marked; the second reader supplies the numbers (it reads decimals better)."""
    for k in KINDS:
        cand = sorted(((difflib.SequenceMatcher(None, norm(g['name']), norm(h['name']), autojunk=False).ratio() + 0.01 * sum(str(g.get(v)) == str(h.get(v)) for v in VALUES.get(k, ()))
                        + (1.0 if g.get('date') and g.get('date') == h.get('date') else 0.0), i, j)                       # a repeated vaccine or measurement is told apart by its date
                       for i, g in enumerate(D[k]) for j, h in enumerate(E[k])), reverse=True)
        ui, uj = set(), set()
        for score_, i, j in cand:
            if score_ < 0.75 or i in ui or j in uj or difflib.SequenceMatcher(None, norm(D[k][i]['name']), norm(E[k][j]['name']), autojunk=False).ratio() < 0.75: continue
            ui.add(i); uj.add(j); g, h = D[k][i], E[k][j]
            clash = [v for v in VALUES.get(k, ()) if norm(g.get(v) or '') != norm(h.get(v) or '')]
            for v in clash:
                if h.get(v) not in (None, '', '?') and not (v in ('date', 'since') and g.get(v)):      # a date the first reader could read is kept (and marked)
                    if g.get(v) in (None, '', '?'): g['doubts'] = [x for x in g['doubts'] if x not in ('date not read', 'flag not readable', 'route or frequency not read')]
                    g[v] = h[v]
            if amounts(g['name']) != amounts(h['name']): clash.append('numbers in the name')
            same_name = norm(g['name']) == norm(h['name'])
            g['readers'] = 'both agree' if same_name and not clash else 'both, differ'
            if g['readers'] == 'both agree': g['doubts'] = [x for x in g['doubts'] if x not in ('low OCR confidence', 'a number was repaired', 'date differs from the other measurements')]
            elif clash: g['doubts'].append('the two readers disagree on ' + ', '.join(clash))
            else: g['other_spelling'] = h['name']
        for i, g in enumerate(D[k]):
            if i not in ui: g['readers'] = 'first only'
        for j, h in enumerate(E[k]):
            if j not in uj: h['readers'] = 'second only'; h['doubts'] = h['doubts'] + ['found by the second reader only']; D[k].append(h)
    for f, g in D['header'].items():
        h = E['header'][f]
        if not g['value'] and h['value']: D['header'][f] = dict(h, doubts=['found by the second reader only'])
        elif g['value'] and h['value']:
            if norm(g['value']) == norm(h['value']): g['doubts'] = [x for x in g['doubts'] if x != 'read only once']
            else: g['doubts'] = g['doubts'] + ['the two readers disagree']
    D['signature'] = D['signature'] or E['signature']
    for k, v in E['notes'].items(): D['notes'][k + ' (second reader)'] = v
    return D


def parse_document(pages, second=None):
    D = build(pages)
    if second: D = merge(D, build(second_pages(pages, second)))
    D['details'] = P.parse_details(pages, second); D = check_against_text(D)
    for k in KINDS:
        for g in D[k]: g['confidence'] = 'review' if g['doubts'] else 'high' if g.get('readers') == 'both agree' else 'medium'
    return D


# ---------------------------------------------------------------- scoring
def norm(s): return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', str(s)).lower())


def digits(s): return re.findall(r'\d+', str(s))


def like(truth, got, strict_numbers):
    """exact = same letters and digits; close = at most small letter errors, and for medicines/vaccines every number identical."""
    a, b = norm(truth), norm(got)
    if a == b: return 'exact'
    if strict_numbers and digits(truth) != digits(got): return None
    return 'close' if difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9 else None


LISTS = [('condition', 'diagnoses', False), ('history_condition', 'history', False), ('procedure', 'procedures', False), ('medication_prior', 'prior_meds', True),
         ('medication', 'discharge_meds', True), ('immunization', 'immunizations', True), ('allergy', 'allergies', False)]


def pair(facts, items, name_of, fact_name, strict, same=lambda f, g: False):
    cand = []
    for i, f in enumerate(facts):
        for j, g in enumerate(items):
            k = like(fact_name(f), name_of(g), strict)
            if k: cand.append(((k == 'exact') + difflib.SequenceMatcher(None, norm(fact_name(f)), norm(name_of(g))).ratio() + 0.5 * same(f, g), i, j, k))
    ut, ug, out = set(), set(), []
    for _, i, j, k in sorted(cand, reverse=True):
        if i not in ut and j not in ug: ut.add(i); ug.add(j); out.append((i, j, k))
    return out


def score(D, facts, C, wrong, where):
    F = collections.defaultdict(list)
    for f in facts: F[f['type']].append(f)
    def add(k, ok, detail=None, marked=None):
        C[k].update(n=1, ok=bool(ok))
        if marked is not None: C[k].update(silent=not ok and not marked)
        if not ok and detail is not None: wrong.append((k, where, detail))
    for t in ('patient_name', 'birth_date', 'gender', 'mrn'):
        for f in F[t][:1]:
            g = D['details'][t]; ok = g['value'] is not None and P.squash(t, g['value']) == P.squash(t, P.truth_value(f))
            add('header: ' + t, ok, (P.truth_value(f), g['value']), g['confidence'] == 'review' or g['value'] is None)
    for t, want in (('admission_date', 'iso'), ('discharge_date', 'iso'), ('attending', 'printed'), ('visit_number', 'printed')):
        for f in F[t][:1]:
            g = D['header'][t]; ok = g['value'] and norm(g['value']) == norm(f[want]); add('header: ' + t, ok, (f[want], g['value']), bool(g['doubts']) or not g['value'])
    for f in F['attending_signature'][:1]: add('signature', D['signature'] and norm(D['signature']) == norm(f['printed']), (f['printed'], D['signature']))
    for t, cat, strict in LISTS:
        items = D[cat]; m = pair(F[t], items, lambda g: g['name'], lambda f: f['printed'], strict, lambda f, g: bool(f.get('date')) and f.get('date') == g.get('date')); hit = {i: (j, k) for i, j, k in m}
        for i, f in enumerate(F[t]):
            add(t + ' (item found)', i in hit, (f['printed'], difflib.get_close_matches(f['printed'], [g['name'] for g in items], 1, 0.3)))
            C[t + ' (item found)'].update(exact=i in hit and hit[i][1] == 'exact')
            if i not in hit: continue
            g = items[hit[i][0]]; mk = g['confidence'] == 'review'
            if t == 'condition': add('condition: principal mark', g['principal'] == bool(f.get('principal')), (f['printed'], g['text']), mk)
            if t == 'history_condition' and f.get('onset'): add('history: since-year', g['since'] == f['onset'][:4], (f['onset'][:4], g['text']), mk)
            if t == 'immunization' and f.get('date'): add('immunization: date', g['date'] == f['date'], (f['date'], g['text']), mk)
            if t == 'medication':
                add('medication: dose', norm(f.get('dose', '')) == norm(g['dose']), (f.get('dose'), g['dose']), mk)
                add('medication: route', norm(f.get('route', '')) == norm(g['route']), (f.get('route'), g['route']), mk)
                add('medication: frequency', norm(f.get('frequency', '')) == norm(g['frequency']), (f.get('frequency'), g['frequency']), mk)
        used = {j for _, j, _ in m}; close = {j for _, j, k in m if k == 'close'}
        C['produced ' + t].update(total=len(items), extra=len(items) - len(m), extra_silent=sum(g['confidence'] != 'review' for j, g in enumerate(items) if j not in used),
                                  spelling_silent=sum(items[j]['confidence'] != 'review' for j in close), review=sum(g['confidence'] == 'review' for g in items))
    for t, cat, key, label, second_label, attr, near in (('vital_sign', 'vitals', 'printed_name', 'vital sign: value on right name', 'vital sign: date', 'date', None),
                                                         ('lab_mention', 'results', 'printed_name', 'lab mention: value on right test', 'lab mention: flag', 'flag', 0.8)):
        left = list(D[cat])
        for f in F[t]:
            c = [g for g in left if (like(f[key], g['name'], False) if near is None else difflib.SequenceMatcher(None, norm(f[key]), norm(g['name'])).ratio() >= near)]
            right = lambda g: G.same_number(f['value_printed'], g['value']) if t == 'lab_mention' else g['value'] == f['value_printed']
            g = next((g for g in c if right(g) and (t == 'lab_mention' or g['date'] == f['date'])), next((g for g in c if right(g)), c[0] if c else None))      # a measurement can be listed for several dates
            if g: left.remove(g)
            add(label, g and right(g), (f[key], f['value_printed'], g and g['value']), g is None or g['confidence'] == 'review')
            if g: add(second_label, (g[attr] or None) == (f[attr] or None), (f[key], f[attr], g['text']), g['confidence'] == 'review')
        C['produced ' + t].update(total=len(D[cat]), extra=len(left), extra_silent=sum(g['confidence'] != 'review' for g in left), review=sum(g['confidence'] == 'review' for g in D[cat]))
    given = ''.join(v for k, v in D['notes'].items() if k.startswith(('course', 'given_meds')))
    for f in F['medication_given']: add('text kept: medication given (in hospital course)', norm(f['printed']) in norm(given), f['printed'])
    for f in F['no_discharge_medications'][:1]:
        kept = ''.join(v for k, v in D['notes'].items() if k.startswith('discharge_meds')); add('text kept: "no new medications"', norm(f['printed']) in norm(kept), kept[:80])


def documents(split):
    kind = 'mixed' if split.startswith('mixed') else 'pure'
    M = json.load(open(os.path.join(G.B, 'manifest.json'), encoding='utf-8')); R = M['rounds']['3']
    if split == 'mixed-dev': names = [n for r in ('1', '2') for n in M['rounds'][r]['test_mixed']]
    elif split == 'mixed-check': names = R['test_mixed']
    else: names = R['train_pure' if split == 'dev' else 'test_pure']
    for name in names:
        T = json.load(open(os.path.join(G.B, kind, name + '.truth.json'), encoding='utf-8')); O = {p['page']: p for p in json.load(open(os.path.join(G.OCRC, name + '.ocr.json'), encoding='utf-8'))['pages']}
        docs = collections.defaultdict(list)
        for p in T['pages']:
            if p['role'] == 'content' and p['doc_type'] == 'discharge_summary': docs[p['doc_id']].append((p['source_page'], p['bundle_page'], p['layout']))
        for d, pp in docs.items():
            pp.sort()
            if split == 'mixed-dev' and pp[0][2] == 'L3': continue
            if split == 'heldout': assert pp[0][2] == R['test_layout']
            yield name, d, pp[0][2], [O[b] for _, b, _ in pp], [f for f in T['facts'] if f.get('doc_id') == d]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    assert a.readers == 1 or a.set.startswith('mixed'), 'the second reader has only been run on the mixed bundles'
    C = collections.defaultdict(collections.Counter); wrong = []; out = []; per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); n = 0; cache = {}
    for name, d, layout, pages, facts in documents(a.set):
        if a.readers == 2 and name not in cache: cache = {name: G.second_reader(name)}
        D = parse_document(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=D)); n += 1
        score(D, facts, C, wrong, (name, pages[0]['page'])); score(D, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'discharge_{tag}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'discharge_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); checks = [k for k in C if not k.startswith('produced ')]
    print(f'{a.set}, {a.readers} reader(s): {n} discharge summaries\n{"what":50s}{"in answer key":>14s}{"correct":>9s}{"exact":>8s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    pct = lambda ok, tot: f'{100 * ok / tot:.1f}%' if tot else '-'
    for k in checks:
        c = C[k]; ex = pct(c['exact'], c['n']) if 'exact' in c else ''
        print(f'{k:50s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{ex:>8s}{(str(c["silent"]) if "silent" in c else ""):>19s}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    all_ = lambda T: pct(sum(T[k]['ok'] for k in checks), sum(T[k]['n'] for k in checks))
    print(f'{"ALL CHECKS":50s}{sum(C[k]["n"] for k in checks):14d}{all_(C):>9s}{"":27s}' + ''.join(f'{all_(per[l]):>8s}' for l in lays))
    print(f'\n{"items the program produced":28s}{"total":>7s}{"to review":>11s}{"match nothing":>15s}{"... and unmarked":>18s}{"small spelling error, unmarked":>32s}')
    tot = collections.Counter()
    for k in C:
        if not k.startswith('produced '): continue
        c = C[k]; tot.update(c); print(f'{k[9:]:28s}{c["total"]:7d}{c["review"]:11d}{c["extra"]:15d}{c["extra_silent"]:18d}{c["spelling_silent"]:32d}')
    print(f'{"ALL":28s}{tot["total"]:7d}{tot["review"]:11d}{tot["extra"]:15d}{tot["extra_silent"]:18d}{tot["spelling_silent"]:32d}')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
