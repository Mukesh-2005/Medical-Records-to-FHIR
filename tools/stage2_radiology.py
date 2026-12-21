"""Stage 2, radiology reports: header details, headed sections, findings by sub-heading, impression list, measurement and vessel tables, signer.
Run:   python tools/stage2_radiology.py --set dev                      layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_radiology.py --set heldout                  layout 3 (run only after the code is frozen)
       python tools/stage2_radiology.py --set mixed-dev / mixed-check [--readers 2]
Which pages form a report comes from the answer key (so only extraction is measured); its facts are used ONLY for scoring."""
import json, os, re, sys, collections, difflib, argparse, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_sections as S
import stage2_lab as G
import stage2_patient as P
import stage2_discharge as D
import stage2_nursing as N

WORDS = [('vessels', ('vessel',)), ('measurements', ('measurement', 'quantitative')), ('indication', ('indication', 'reasonfor', 'history', 'clinicalinformation', 'clinicaldetails', 'clinicalquestion')),
         ('technique', ('technique', 'procedure', 'protocol', 'method', 'examdetail')), ('comparison', ('comparison', 'prior')), ('findings', ('finding', 'result', 'description', 'observation')),
         ('impression', ('impression', 'conclusion', 'interpretation', 'opinion', 'summary')), ('recommendation', ('recommendation', 'suggestion', 'advice', 'followup', 'nextstep'))]


def classify(s):
    """Section category from general radiology wording (s = heading with only its letters). Exact wording first, then allowing OCR errors."""
    if s == 'report': return 'findings'                       # only on its own: "RADIOLOGY REPORT" is a title
    for test in (lambda w: w in s, lambda w: S.about(s, w)):
        for cat, words in WORDS:
            if any(test(w) for w in words): return cat
    return None


def hint(text, now):
    if re.match(r'(?i)\W*(parameter|measure\w*)\b.*\bvalue\b', text): return 'measurements'
    if re.match(r'(?i)\W*\w*essel\b.*\b(stenosis|flow)\b', text): return 'vessels'
    if now in ('indication', 'technique', 'comparison') and re.match(r'^\W{0,2}[A-Z][a-z]+(?: [a-z]+){0,3}:\s+[A-Z]', text): return 'findings'      # "Organ: sentence" lines are findings
    return None


RX_SIGNER = re.compile(r'(?i)(?:electronically\s*signed\s*by|interpreted\s*by|signed\s*by|reported\s*by|read\s*by|dictated\s*by|radiologist)\s*[:;]?\s*')
RX_SIGNED = re.compile(r'(?i)^\W*(?:electronically\s*)?signed\b')
RX_NAME_MD = re.compile(r'^\W*((?:Dr\.? )?[A-Z][a-z]+(?: [A-Z]\.)? [A-Z][A-Za-z\'\-]+,\s*M\.?D\.?.*)$')
RX_AGE_SEX = re.compile(r'(?<!\d)(\d{1,3})\s?[Yy]\w{0,3}\s?[/|]\s?([MF])(?![A-Za-z])')
RX_ACC = re.compile(r'(?<![A-Za-z])Acc(?:ession)?(?:\s*(?:No\.?|#))?\s*[:.]?\s*([A-Z]{2,4}[-/]?[A-Z0-9]{5,10})(?![A-Za-z0-9])')
RX_EXAM_DATE = re.compile(r'(?i)(?:exam(?:ination)?\s*date|study\s*date|date\s*of\s*(?:exam\w*|study|service)|performed)\s*[:;|]?\s*')
RX_EXAM = re.compile(r'^\W*(?:EXAM(?:INATION)?|STUDY|PROCEDURE|Exam(?:ination)?|Study|Procedure)\s*[:;]\s*(.*)$')


def body_only(pages):
    """The pages without their footer zone and without the patient banner repeated on later pages."""
    out = []
    for n, p in enumerate(pages):
        drop = set()
        for r in S.page_rows(p)[0]:
            if r['fy'] > 0.925 or (n and r['fy'] < 0.14 and re.search(r'(?i)M\W?R\W?N|\bAcc|patient\s*I\s?D|continued', r['text'])): drop |= {(w['x'], w['y']) for w in r['words']}
        out.append(dict(p, words=[w for w in p['words'] if (w[0], w[1]) not in drop]))
    return out


def first_block(rows):
    """A paragraph section ends where an unusually large vertical gap shows that the next heading was probably lost. Returns (block, rest)."""
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        height = sorted(w['h'] for w in a['words'])[len(a['words']) // 2]
        if a['page'] == b['page'] and b['v'] - a['v'] > 2.6 * max(height, 20): return rows[:i], rows[i:]
    return rows, []


def unreadable_before(rows):
    """Ids of rows that come after a line too poor to read: it may have been a heading."""
    out = set(); seen = False
    for r in rows:
        if r['conf'] < 40 and len(re.sub('[^A-Za-z]', '', r['text'])) >= 3: seen = True
        elif seen: out.add(id(r))
    return out


def doubts_of(rows, lost, junk):
    d = []
    if rows and (sum(r['conf'] for r in rows) / len(rows) < 80): d.append('low OCR confidence')
    if any(id(r) in lost for r in rows): d.append('follows a gap where a heading may be missing')
    if any(id(r) in junk for r in rows): d.append('an unreadable line (perhaps a heading) comes before this')
    if any(w['conf'] < 50 and len(re.sub('[^A-Za-z]', '', w['text'])) >= 4 for r in rows for w in r['words']): d.append('a word was read with low confidence')
    return d


def readable(rows): return [r for r in rows if r['conf'] >= 40]


def paragraph(rows, lost, junk):
    rows, rest = first_block(readable(rows))
    d = doubts_of(rows, lost, junk) if rows else ['not found']
    if rest: d.append('more text follows after a gap: a heading may be missing')
    text = ' '.join(r['text'] for r in rows)
    if rows:
        for w in rows[0]['words']:                              # specks read as short words before the first real one
            if w['conf'] >= 50 or len(re.sub('[^A-Za-z]', '', w['text'])) > 2 or not text.startswith(w['text']): break
            text = text[len(w['text']):].lstrip(' |.,;:')
        m = re.match(r'^([A-Z]{6,})\W+(?=[A-Z])', text)
        if m and classify(S.squash(m[1])) in ('indication', 'technique', 'comparison', 'recommendation'): text = text[m.end():]       # the heading ran into the text
    return dict(value=text or None, doubts=d), rest


def impression_items(rows, lost, junk):
    rows = readable(rows); number = lambda r: r['numbered'] or re.match(r'^\W{0,2}\d[.,)]', r['text'])
    numbered = any(number(r) for r in rows); items = []; loose = []; closed = False
    for r in rows:
        t = re.sub(r'^\W{0,2}\d[.,)]\W*', '', r['text'])
        if numbered:
            starts = bool(number(r))
            if not starts and items and not closed and (t[:1].islower() or not items[-1]['name'].rstrip().endswith('.') or r['tx'] > items[-1]['rows'][0]['tx'] + 15): items[-1]['name'] += ' ' + t; items[-1]['rows'].append(r)
            elif starts: items.append(dict(name=t, rows=[r])); closed = False
            else: loose.append(r); closed = True                  # not part of the numbered list: probably the next section with its heading lost
        elif items and (t[:1].islower() or not items[-1]['name'].rstrip().endswith('.')): items[-1]['name'] += ' ' + t; items[-1]['rows'].append(r)
        else: items.append(dict(name=t, rows=[r]))
    out = [dict(name=i['name'].strip(' \'"‘’|'), doubts=doubts_of(i['rows'], lost, junk)) for i in items]
    return out, loose


def finding_items(rows, lost, junk):
    items = []
    for r in readable(rows):
        m = re.match(r'^\W{0,2}([A-Z][A-Za-z ,&/\-]{2,45}?)\s?[:;]\s+(.*)$', r['text'])
        if m and len(m[1].split()) <= 6: items.append(dict(section=m[1].strip(), text=m[2], rows=[r]))
        elif items: items[-1]['text'] += ' ' + r['text']; items[-1]['rows'].append(r)
        else: items.append(dict(section='', text=r['text'], rows=[r]))
    return [dict(name=i['section'], text=i['text'], doubts=doubts_of(i['rows'], lost, junk)) for i in items]


def measurement_rows(rows, lost, junk):
    out = []
    for r in rows:
        if re.match(r'(?i)\W*(parameter|measure\w*)\b', r['text']): continue
        cells = [c.strip(' .;:|\'"') for c in r['cells']]; cells = [c for c in cells if re.search(r'[A-Za-z0-9%]', c)]
        t = re.sub(r'(?<=\d)[:\-·](?=\d)', '.', ' '.join(cells))
        m = re.match(r'^(.*?[A-Za-z)])\W+?(\d{1,4}(?:[.,]\d+)?)(?![\d])\s*(.{0,10})$', t)
        if not m: continue
        unit = m[3].strip(' .;:,|()\'"')
        known = re.search(r'(mmHg|mm ?H[gq]|cm2|cm/s|m/s|crn|cm|em|mm|ms|mL|ml|%)$', unit)
        if known: unit = {'em': 'cm', 'crn': 'cm', 'mmHq': 'mmHg', 'mm Hg': 'mmHg'}.get(known[1], known[1])
        out.append(dict(name=m[1].strip(' .;:'), value=m[2].replace(',', '.'), unit=unit, doubts=doubts_of([r], lost, junk) + ([] if known else ['unit not read'])
                        + (['a value in cm without a decimal point: check'] if unit == 'cm' and not re.search(r'[.,]', m[2]) else [])))
    return out


def vessel_rows(rows, lost, junk):
    out = []
    for r in rows:
        t = ' | '.join(r['cells'])
        if re.search(r'(?i)\bdescription\b|\bstenosis\b\W*\bflow\b', t): continue
        t = re.sub(r'(?<![A-Za-z])[Oo](?=\s?%)', '0', t)
        st = re.search(r'(\d{1,3})\s?%', t); fl = re.search(r'(?i)T[I1l]M[I1l]?\W{0,2}([0-3Il])(?![A-Za-z0-9])', t)
        if not (st or fl): continue
        head = t[:st.start() if st else fl.start()]
        cells = [c.strip(' .;:\'"') for c in head.split('|')]; cells = [c for c in cells if len(re.sub('[^A-Za-z]', '', c)) >= 2]
        if not cells: continue
        out.append(dict(name=cells[0], description=' '.join(cells[1:]), stenosis=f'{st[1]}%' if st else '', flow=f'TIMI {fl[1].translate(str.maketrans("Il", "11"))}' if fl else '',
                        doubts=doubts_of([r], lost, junk) + ([] if st and fl and len(cells) > 1 else ['row read only partly'])))
    return out


def vote_simple(readings):
    """Most frequent reading (compared on letters and digits)."""
    if not readings: return dict(value=None, doubts=['not found'])
    keys = collections.Counter(N.norm(v) for v in readings); best, n = keys.most_common(1)[0]
    shown = collections.Counter(v for v in readings if N.norm(v) == best).most_common(1)[0][0]
    d = [] if n >= 2 or len(readings) == 1 else ['no two readings agree']
    return dict(value=shown, support=n, total=len(readings), doubts=d)


def header_of(pages_rows, head):
    """Examination name, date, age and sex, accession number. Repeated page headers and footers are extra readings."""
    exam = []; dates = []; ages = []; sexes = []; accs = []; shaky = []; timed = []
    for i, r in enumerate(head):
        t = ' | '.join(r['cells'])
        m = RX_EXAM_DATE.search(t)
        if m:
            seg = t[m.end():m.end() + 40]; day = G.date_of(seg); clock = re.search(r'(?<!\d)([0-2]?\d):([0-5]\d)(?!\d)', seg)
            if day: dates.append(day + (f' {int(clock[1]):02d}:{clock[2]}' if clock else ''))
            if day and clock: timed.append(day)
        m = RX_EXAM.match(' '.join(r['cells']))
        if m and not RX_EXAM_DATE.search(t):
            name = re.sub(r'\s*\b(?:CLINICAL|REASON|INDICATION)\b.*$', '', re.sub(r'^[^A-Z]+', '', m[1])).strip(' .|')
            for other in (head[i - 1] if i else None, head[i + 1] if i + 1 < len(head) else None):     # a long title runs over two lines
                if other is None: continue
                o = other['text']; letters = re.sub('[^A-Za-z]', '', o)
                if len(letters) >= 6 and letters.upper() == letters and ':' not in o and len(other['cells']) == 1 and (name.count('(') > name.count(')') or o.count('(') > o.count(')')):
                    name = f'{o} {name}' if other is head[i - 1] else f'{name} {o}'
            if len(re.sub('[^A-Za-z]', '', name)) >= 6:
                exam.append(name)
                if r['low'] < 55 or name.count('(') != name.count(')'): shaky.append('part of the title was read with low confidence')
    for n, rows in enumerate(pages_rows):
        for r in rows:
            t = ' | '.join(r['cells'])
            for m in RX_AGE_SEX.finditer(t): ages.append(f'{m[1]}Y'); sexes.append('male' if m[2] == 'M' else 'female')
            for m in RX_ACC.finditer(t): accs.append(m[1])
            m = re.search(r'(?i)age\s*/\s*(?:sex|gender)\W+\S{1,6}\s*\|?\s*[/|]\s*\|?\s*([MF])(?![A-Za-z])', t)
            if m: sexes.append('male' if m[1].upper() == 'M' else 'female')
        if n:
            for r in rows[:3]:
                if re.search(r'(?i)\bacc', r['text']):
                    exam += [c.strip(' .') for c in r['cells'] if len(c) > 10 and re.sub('[^A-Za-z]', '', c).upper() == re.sub('[^A-Za-z]', '', c) and not re.search(r'\d|MRN|,\s*[A-Z]+$', c)]
    if not exam:
        titles = [r['text'] for r in head if len(r['cells']) == 1 and len(re.sub('[^A-Za-z]', '', r['text'])) >= 15 and re.sub('[^A-Za-z]', '', r['text']).isupper() and ':' not in r['text']
                  and not re.search(r'(?i)report|hospital|medical|center|clinic|health', r['text'])]
        if titles: exam = [titles[0]]; shaky = ['its label was not read']
    out = dict(exam=vote_simple(exam), exam_date=vote_simple(dates), age=vote_simple(ages))
    if exam: out['exam']['doubts'] = out['exam']['doubts'] + shaky[:1]
    if dates and not timed: out['exam_date']['doubts'] = out['exam_date']['doubts'] + ['time not read']
    return out, sexes, accs


RX_LABELLED = re.compile(r'^\W{0,2}[A-Z][A-Za-z ,&/\-]{2,45}?\s?[:;]\s+[A-Z]')
RX_NUMBERED = re.compile(r'^\W{0,2}\d[.,)]\s')


def unknown_heading(r, usual):
    """A heading whose wording is not known: a short line in capitals, alone, set no smaller than the body text and read clearly."""
    letters = re.sub('[^A-Za-z]', '', r['text'])
    return (not r['bullet'] and not r['numbered'] and len(letters) >= 5 and letters.isupper() and len(r['cells']) == 1 and len(r['text'].split()) <= 4
            and not re.search(r'[\d:,.()]', r['text']) and r['conf'] >= 75 and sorted(w['h'] for w in r['words'])[len(r['words']) // 2] >= usual)


def split_unknown(sections):
    """Cut sections at headings with unfamiliar wording, then name each new section from its shape and place in the report."""
    heights = sorted(w['h'] for s in sections for r in s['rows'] for w in r['words']); usual = heights[len(heights) // 2] if heights else 0
    out = []
    for s in sections:
        cur = dict(s, rows=[]); out.append(cur)
        for r in s['rows']:
            if unknown_heading(r, usual) and not hint(' | '.join(r['cells']), cur['cat']): cur = dict(cat='other', heading=r['text'], rows=[], row=r); out.append(cur)
            else: cur['rows'].append(r)
    seen = set()
    for i, s in enumerate(out):
        if s['cat'] == 'other' and s['rows']:
            first = s['rows'][0]['text']; before = out[i - 1]['cat'] if i else None
            if RX_LABELLED.match(first) and 'findings' not in seen: s.update(cat='findings', guessed=True)
            elif (s['rows'][0]['numbered'] or RX_NUMBERED.match(first)) and 'findings' in seen and 'impression' not in seen: s.update(cat='impression', guessed=True)
            elif before == 'impression' and 'recommendation' not in seen: s.update(cat='recommendation', guessed=True)
        seen.add(s['cat'])
    return out


def build(pages):
    head, sections = S.split(body_only(pages), classify, hint, mend_headings=True)
    while sections and sections[0]['cat'] == 'other': first = sections.pop(0); head += [first['row']] + first['rows']      # a title printed inside the header block
    sections = split_unknown(sections)
    raw = [S.page_rows(p)[0] for p in pages]
    R = dict(sections=[dict(cat=s['cat'], heading=s['heading'], text=' '.join(r['text'] for r in s['rows'])) for s in sections],
             indication=None, technique=None, comparison=None, recommendation=None, findings=[], impressions=[], measurements=[], vessels=[], unplaced=[], radiologist=dict(value=None, doubts=['not found']))
    for s in sections:
        rows = []
        for i, r in enumerate(s['rows']):
            m = RX_SIGNER.search(r['text'])
            who = r['text'][m.end():] if m else (RX_NAME_MD.match(r['text'])[1] if RX_NAME_MD.match(r['text']) else None)
            if who is not None:
                who = who.strip(' .:;|\'"')
                if len(re.sub('[^A-Za-z]', '', who)) >= 5: R['radiologist'] = dict(value=who, doubts=doubts_of([r], set(), set()))
                break                                             # the signature closes the report
            if RX_SIGNED.match(r['text']): break
            rows.append(r)
        cat = s['cat']; lost = S.after_gap(rows); junk = unreadable_before(rows)
        if cat in ('indication', 'technique', 'comparison', 'recommendation'):
            R[cat], rest = paragraph(rows, lost, junk)
            if rest: R['unplaced'].append(dict(after=cat, text=' '.join(r['text'] for r in rest)))
            if s.get('guessed'): R[cat]['doubts'] = R[cat]['doubts'] + ['unfamiliar heading: section recognised by its shape']
        elif cat == 'findings': R['findings'] += finding_items(rows, lost, junk)
        elif cat == 'impression':
            items, loose = impression_items(rows, lost, junk); R['impressions'] += items
            if loose: R['unplaced'].append(dict(after='impression', text=' '.join(r['text'] for r in loose)))
            if s.get('guessed'):
                for g in items: g['doubts'].append('unfamiliar heading: section recognised by its shape')
        elif cat == 'measurements': R['measurements'] += measurement_rows(rows, lost, junk)
        elif cat == 'vessels': R['vessels'] += vessel_rows(rows, lost, junk)
        elif cat == 'other' and rows: R['unplaced'].append(dict(after=s['heading'], text=' '.join(r['text'] for r in rows)))
    if R['radiologist']['value'] is None:
        for rows in reversed(raw):
            for r in rows:
                m = RX_SIGNER.search(r['text'])
                if m and len(re.sub('[^A-Za-z]', '', r['text'][m.end():])) >= 5: R['radiologist'] = dict(value=r['text'][m.end():].strip(' .:;|'), doubts=['found outside the report body']); break
            if R['radiologist']['value']: break
    for cat in ('indication', 'technique', 'comparison', 'recommendation'):
        if R[cat] is None: R[cat] = dict(value=None, doubts=['not found'])
    after = [u['text'] for u in R['unplaced'] if u['after'] == 'impression']
    if R['recommendation']['value'] is None and after: R['recommendation'] = dict(value=after[0], doubts=['its heading was not read: taken from the text after the impression list'])
    R['header'], R['_sexes'], R['_accs'] = header_of(raw, head)
    return R


LISTS = (('impressions', ()), ('findings', ()), ('measurements', ('value', 'unit')), ('vessels', ('description', 'stenosis', 'flow')))
SINGLE = ('indication', 'technique', 'comparison', 'recommendation', 'radiologist')


def merge(A, B):
    """Two readers: agreement raises trust, disagreement is marked, the second reader's numbers are preferred (it reads decimals better)."""
    for k, values in LISTS:
        key = (lambda g: g['name'] + ' ' + g.get('text', ''))
        cand = sorted(((difflib.SequenceMatcher(None, N.norm(key(g)), N.norm(key(h)), autojunk=False).ratio(), i, j) for i, g in enumerate(A[k]) for j, h in enumerate(B[k])), reverse=True)
        ui, uj = set(), set()
        for s, i, j in cand:
            if s < 0.75 or i in ui or j in uj: continue
            ui.add(i); uj.add(j); g, h = A[k][i], B[k][j]
            clash = [v for v in values if N.norm(g[v]) != N.norm(h[v])]
            for v in clash:
                if v != 'description' and h[v]: g[v] = h[v]
            same = N.norm(key(g)) == N.norm(key(h))
            if D.amounts(key(g)) != D.amounts(key(h)): clash.append('numbers in the text')
            g['readers'] = 'both agree' if same and not clash else 'both, differ'
            if g['readers'] == 'both agree': g['doubts'] = [x for x in g['doubts'] if x not in ('low OCR confidence', 'unit not read')]
            elif clash: g['doubts'].append('the two readers disagree on ' + ', '.join(clash))
        for i, g in enumerate(A[k]):
            if i not in ui: g['readers'] = 'first only'
        have = N.norm(' '.join(key(g) for g in A[k]))
        for j, h in enumerate(B[k]):
            if j in uj: continue
            new = N.norm(key(h))
            if k in ('findings', 'impressions') and len(new) > 60:        # the second reader sometimes returns the whole section run together: not a new item
                blocks = difflib.SequenceMatcher(None, have, new, autojunk=False).get_matching_blocks()
                if sum(b.size for b in blocks if b.size >= 6) >= 0.8 * len(new): continue
            h['readers'] = 'second only'; h['doubts'].append('found by the second reader only'); A[k].append(h)
    pairs = [(A, B, k) for k in SINGLE] + [(A['header'], B['header'], k) for k in A['header']]
    for a, b, k in pairs:
        g, h = a[k], b[k]
        if not g['value'] and h['value']: a[k] = dict(h, doubts=['found by the second reader only'])
        elif g['value'] and h['value']:
            if N.norm(g['value']) == N.norm(h['value']): g['doubts'] = []; g['readers'] = 'both agree'
            elif D.amounts(g['value']) != D.amounts(h['value']): g['doubts'] = g['doubts'] + ['the two readers disagree on numbers']; g['other'] = h['value']
            else: g['other'] = h['value']
    A['_sexes'] += B['_sexes']; A['_accs'] += B['_accs']
    return A


def parse_document(pages, second=None):
    R = build(pages)
    if second: R = merge(R, build(D.second_pages(pages, second)))
    details = P.parse_details(pages, second)
    if R['_sexes'] and not details['gender']['value']:
        v = vote_simple(R['_sexes']); details['gender'] = dict(value=v['value'], confidence='review' if v['doubts'] else 'medium', doubts=v['doubts'], support=v.get('support', 0), total=v.get('total', 0))
    readings = [(a, False) for a in R['_accs']]
    for p in pages:
        sources = [L.words_of(p)] + ([L.words_of_second(second[p['page']], p['width'] / second[p['page']]['width'])] if second else [])
        for words in sources: readings += [(v, False) for f, v, _ in P.readings_of_page(words) if f == 'accession']
    if readings: details['accession'] = P.vote('accession', readings)
    age, born, seen_on = R['header']['age'], details['birth_date']['value'], R['header']['exam_date']['value']
    if age['value'] and born and seen_on:
        try:
            years = int(seen_on[:4]) - int(str(born)[:4]) - (seen_on[5:10] < str(born)[5:10])
            if abs(years - int(age['value'].rstrip('Y'))) > 1: age['doubts'] = age['doubts'] + [f'does not fit the birth date and examination date ({years})']; age['confidence'] = 'review'
        except ValueError: pass
    a = details['accession']
    if a['value'] and re.search(r'[OI]|\dS|S\d', re.split('[-/]', a['value'], 1)[-1]): details['accession'] = dict(a, doubts=a['doubts'] + ['contains a letter that is easily a digit'], confidence='review')
    R['details'] = details; del R['_sexes'], R['_accs']
    for k, _ in LISTS:
        for g in R[k]: g['confidence'] = 'review' if g['doubts'] else 'high' if g.get('readers') == 'both agree' else 'medium'
    for g in [R[k] for k in SINGLE] + list(R['header'].values()): g['confidence'] = 'review' if g['doubts'] else 'high' if g.get('readers') == 'both agree' or g.get('support', 0) >= 2 else 'medium'
    return R


# ---------------------------------------------------------------- scoring
def score(R, facts, C, wrong, where):
    F = collections.defaultdict(list)
    for f in facts: F[f['type']].append(f)
    def add(k, ok, marked, detail=None, exact=None):
        C[k].update(n=1, ok=bool(ok), silent=not ok and not marked)
        if exact is not None: C[k].update(exact=bool(exact))
        if not ok: wrong.append((k, where, detail))
    for t in ('patient_name', 'birth_date', 'gender', 'mrn', 'accession', 'ordering_provider'):
        for f in F[t][:1]:
            g = R['details'][t]; ok = g['value'] is not None and P.squash(t, g['value']) == P.squash(t, P.truth_value(f))
            add('header: ' + t.replace('_', ' '), ok, g['confidence'] == 'review' or g['value'] is None, (P.truth_value(f), g['value']))
    for t, key, want in (('age', 'age', lambda f: f['printed']), ('exam_date', 'exam_date', lambda f: f['iso'][:16].replace('T', ' ')), ('imaging_exam', 'exam', lambda f: f['printed'])):
        for f in F[t][:1]:
            g = R['header'][key]; ok = g['value'] and N.norm(g['value']) == N.norm(want(f)); add('header: ' + t.replace('_', ' '), ok, g['confidence'] == 'review' or not g['value'], (want(f), g['value']))
    for t, key in (('indication', 'indication'), ('recommendation', 'recommendation'), ('radiologist', 'radiologist')):
        for f in F[t][:1]:
            g = R[key]; r = difflib.SequenceMatcher(None, N.norm(f['printed']), N.norm(g['value'] or ''), autojunk=False).ratio()
            ok = g['value'] and (N.norm(g['value']) == N.norm(f['printed']) or (t != 'radiologist' and r >= 0.95 and D.digits(g['value']) == D.digits(f['printed'])))
            add(t, ok, g['confidence'] == 'review' or not g['value'], (f['printed'], g['value']), g['value'] and N.norm(g['value']) == N.norm(f['printed']))
    items = R['impressions']; m = D.pair(F['impression'], items, lambda g: g['name'], lambda f: f['printed'], True); hit = {i: (j, k) for i, j, k in m}
    for i, f in enumerate(F['impression']): add('impression item', i in hit, True if i not in hit else items[hit[i][0]]['confidence'] == 'review', (f['printed'], difflib.get_close_matches(f['printed'], [g['name'] for g in items], 1, 0.3)), i in hit and hit[i][1] == 'exact')
    used = {j for _, j, _ in m}
    C['produced impression'].update(total=len(items), extra=len(items) - len(m), extra_silent=sum(g['confidence'] != 'review' for j, g in enumerate(items) if j not in used), review=sum(g['confidence'] == 'review' for g in items))
    everything = ' '.join(g['name'] + ' ' + g['text'] for g in R['findings'])
    for f in F['finding']:
        mine = [g for g in R['findings'] if difflib.SequenceMatcher(None, N.norm(g['name']), N.norm(f['section'])).ratio() >= 0.8]
        k = max((N.kept(f['printed'], g['text']) or '' for g in mine), default='', key=lambda x: ('', 'close', 'exact').index(x))
        add('finding sentence under its sub-heading', k, True if not mine else any(g['confidence'] == 'review' for g in mine), (f['section'], f['printed'][:60]), k == 'exact')
        add('finding sentence kept anywhere', N.kept(f['printed'], everything), True, (f['printed'][:60],))
    left = list(R['measurements'])
    for f in F['measurement']:
        g = max(left, key=lambda g: difflib.SequenceMatcher(None, N.norm(f['printed_name']), N.norm(g['name'])).ratio(), default=None)
        if g and difflib.SequenceMatcher(None, N.norm(f['printed_name']), N.norm(g['name'])).ratio() < 0.8: g = None
        if g: left.remove(g)
        add('measurement: value on right name', g and G.same_number(f['value_printed'], g['value']), g is None or g['confidence'] == 'review', (f['printed_name'], f['value_printed'], g and g['value']))
        if g: add('measurement: unit', N.norm(g['unit']) == N.norm(f['printed_unit']) and g['unit'].replace(' ', '') == f['printed_unit'].replace(' ', ''), g['confidence'] == 'review', (f['printed_unit'], g['unit']))
    C['produced measurement'].update(total=len(R['measurements']), extra=len(left), extra_silent=sum(g['confidence'] != 'review' for g in left), review=sum(g['confidence'] == 'review' for g in R['measurements']))
    left = list(R['vessels'])
    for f in F['vessel_finding']:
        g = max(left, key=lambda g: difflib.SequenceMatcher(None, N.norm(f['printed_name']), N.norm(g['name'])).ratio(), default=None)
        if g and difflib.SequenceMatcher(None, N.norm(f['printed_name']), N.norm(g['name'])).ratio() < 0.75: g = None
        if g: left.remove(g)
        mk = g is None or g['confidence'] == 'review'
        add('vessel: row found', g, mk, f['printed_name'])
        if g:
            for v in ('description', 'stenosis', 'flow'): add('vessel: ' + v, N.norm(g[v]) == N.norm(f[v]), mk, (f['printed_name'], f[v], g[v]))
    C['produced vessel'].update(total=len(R['vessels']), extra=len(left), extra_silent=sum(g['confidence'] != 'review' for g in left), review=sum(g['confidence'] == 'review' for g in R['vessels']))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    C = collections.defaultdict(collections.Counter); per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); wrong = []; out = []; cache = {}; n = 0
    for name, d, layout, pages, facts in N.documents(a.set, 'radiology_report'):
        if a.readers == 2 and name not in cache: cache = {name: N.second_reader(a.set, name)}
        R = parse_document(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=R)); n += 1
        score(R, facts, C, wrong, (name, pages[0]['page'])); score(R, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'radiology_{tag}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'radiology_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); keys = [k for k in C if not k.startswith('produced ')]; pct = lambda ok, t: f'{100 * ok / t:.1f}%' if t else '-'
    print(f'{a.set}, {a.readers} reader(s): {n} radiology reports\n{"what":42s}{"in answer key":>14s}{"correct":>9s}{"exact":>8s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    for k in keys:
        c = C[k]; print(f'{k:42s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{(pct(c["exact"], c["n"]) if "exact" in c else ""):>8s}{("" if k.endswith("anywhere") else str(c["silent"])):>19s}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    tot = lambda T: pct(sum(T[k]['ok'] for k in keys if not k.endswith('anywhere')), sum(T[k]['n'] for k in keys if not k.endswith('anywhere')))
    print(f'{"ALL CHECKS":42s}{sum(C[k]["n"] for k in keys if not k.endswith("anywhere")):14d}{tot(C):>9s}{"":8s}{sum(C[k]["silent"] for k in keys if not k.endswith("anywhere")):19d}' + ''.join(f'{tot(per[l]):>8s}' for l in lays))
    for k in C:
        if k.startswith('produced '): c = C[k]; print(f'  {k}: {c["total"]} rows | to review {c["review"]} | match nothing {c["extra"]} (unmarked {c["extra_silent"]})')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
