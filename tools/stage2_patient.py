"""Stage 2, lab reports: patient and report details (name, date of birth, sex, record number, accession number, ordering provider).
Run:   python tools/stage2_patient.py --set dev                      layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_patient.py --set mixed-dev --readers 2    two OCR readers (mixed bundles only)
       python tools/stage2_patient.py --set heldout / mixed-check    run only after the code is frozen
Method: every place a detail is printed (the block on page 1, the line repeated at the top and bottom of later pages) is one READING.
All readings of one report, from one or two OCR readers, then vote. Labels are general medical wording, not tied to a layout or position.
Which pages form a lab report comes from the answer key (so only extraction is measured); its values are used ONLY for scoring."""
import json, os, re, sys, collections, difflib, argparse, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_lab as G

FIELDS = ('patient_name', 'birth_date', 'gender', 'mrn', 'accession', 'ordering_provider')
LABELS = [('patient_name', r'patient\s*name'), ('patient_name', r'\bpatient\b(?=\s*[:;])'), ('patient_name', r'(?<![a-z] )\bname\b(?=\s*[:;])'),
          ('birth_date', r'date\s*of\s*birth'), ('birth_date', r'\bd\.?\s?o\.?\s?b\b\.?'), ('birth_date', r'\bdob(?=\d)'), ('birth_date', r'birth\s*date'),
          ('gender', r'\b(?:sex|gender)\s*/\s*age\b'), ('gender', r'\bsex\b'), ('gender', r'\bgender\b'), ('gender', r'\bsex(?=m|f)'),
          ('mrn', r'\bm\.?r\.?n(?![0-9])'), ('mrn', r'medical\s*record\s*(?:no\.?|number|#)?'), ('mrn', r'patient\s*[il1]\s*[d0](?![a-z])\.?'), ('mrn', r'\bchart\s*(?:#|no\.?|number)'), ('mrn', r'\bunit\s*number'),
          ('accession', r'access[il1]on\s*(?:no\.?|number|#)?'), ('accession', r'\blab\s*[il1]d(?![a-z])\.?'), ('accession', r'\border\s*(?:#|no\.?|number)'), ('accession', r'\bspecimen\s*(?:id(?![a-z])|no\.?|#)'),
          ('ordering_provider', r'(?:order|request|referr|attend)ing\s*(?:provider|physician|clinician|doctor)'), ('ordering_provider', r'ordered\s*by'),
          (None, r'\breported\b'), (None, r'\bstatus\b'), (None, r'\bspecimen\b'), (None, r'\bpage\s*\d'), (None, r'\bconfidential'), (None, r'\breceived\b')]
LABELS = [(f, re.compile(p, re.I)) for f, p in LABELS]


RX_NOT_A_PERSON = re.compile(r'(?i)hospital|medical|clinic|health|cent(?:er|re)|nursing|inpatient|\bunit\b|report|department|laborator|diagnostic|imaging|associates|\btel\b|phone|chart\s*notes')


def label_hits(text):
    """All field labels on a line, left to right, longest first where they overlap."""
    hits = sorted(((m.start(), -(m.end() - m.start()), m.end(), f) for f, rx in LABELS for m in rx.finditer(text)), key=lambda h: h[:2])
    out = []
    for s, _, e, f in hits:
        if out and s < out[-1][1]: continue
        if out and out[-1][2] == f and not re.search(r'[A-Za-z0-9]', text[out[-1][1]:s]): continue       # "MRN: MRN123...": the second one is the value
        out.append((s, e, f))
    return out


def person(seg):
    """A person's name at the start of the text after a label (or before the first label of a repeated header line)."""
    s = re.sub(r'^[^A-Za-z]+', '', seg).split('|')[0].strip(' :;_-"‘’“”' + "'")      # stray marks (curly quotes, dots) in front of the name
    s = re.match(r'[A-Za-z][A-Za-z .,\'\-]*', s)
    if not s: return None
    s = s.group().strip(' ,-\''); s = re.sub(r'^[O0]r[.,]', 'Dr.', s); s = re.sub(r'(?<![A-Za-z])l(?=[a-z])', 'I', s); words = s.split()      # OCR: 'Or.' = 'Dr.', a leading small L = capital i
    return s if len(re.sub('[^A-Za-z]', '', s)) >= 5 and len(words) <= 6 else None


def value_of(field, seg):
    if field == 'birth_date': return G.date_of(seg[:30])
    if field == 'gender':
        m = re.match(r'\W*([A-Za-z]+)', seg)
        if not m: return None
        w = m[1].lower()
        if w in ('m', 'f'): return {'m': 'male', 'f': 'female'}[w]
        c = difflib.get_close_matches(w, ['male', 'female'], 1, 0.74); return c[0] if c else None
    if field in ('mrn', 'accession'):
        m = re.match(r'[\s:;.|#_\'"]*((?:[A-Z]{1,3}[ \-]?(?=\d{5})|[A-Z]{2,5}/(?=\d{4}))?[A-Z0-9][A-Z0-9\-]{3,24})', seg.upper().replace('$', 'S'))
        if not m or len(re.findall(r'\d', m[1])) < 3: return None
        return m[1].replace(' ', '').strip('-')
    return person(seg)


def readings_of_page(words):
    out = []
    for row in L.rows_of(words):
        text = L.row_text(row, ' | ')
        if G.RX_COLLECTED.search(text): continue                  # a collection line carries that sample's own number, not the report's
        hits = label_hits(text)
        for k, (s, e, f) in enumerate(hits):
            if f is None: continue
            v = value_of(f, text[e:hits[k + 1][0] if k + 1 < len(hits) else len(text)])
            if v: out.append((f, v, 'label'))
        # repeated header/footer line: "Name  <date of birth or record number label> ..." - the name stands in front without a label
        if hits and hits[0][2] in ('birth_date', 'mrn') and hits[0][0] > 4:
            v = person(text[:hits[0][0]])
            if v and 2 <= len(v.split()) <= 5 and not RX_NOT_A_PERSON.search(v): out.append(('patient_name', v, 'repeated line'))     # a letterhead is not a patient
    return out


CONFUSE = str.maketrans('OQDILSBZG', '000115826')
LOOKALIKE = [set(x) for x in ('0OQD', '1IL', '5S', '8B', '2Z', '6G')]
PRINTED_ONCE = ('gender', 'ordering_provider', 'birth_date')           # often legitimately printed a single time; one clean reading is 'medium', not a fault


def squash(field, v):
    if field in ('mrn', 'accession'): return re.sub(r'[^A-Z0-9]', '', v.upper())
    if field in ('patient_name', 'ordering_provider'): return re.sub(r'[^a-z]', '', unicodedata.normalize('NFKD', v).lower())      # accents folded: the OCR cannot read them
    return v


def vote(field, readings):
    """readings: list of (value, first_page_label). Returns the chosen value, how well it is supported, and reasons for a human to look."""
    if not readings: return dict(value=None, support=0, total=0, doubts=['not found'], confidence='review', other=[])
    unsure = False
    ids = field in ('mrn', 'accession'); names = field in ('patient_name', 'ordering_provider')
    groups = []
    for v, prime in sorted(readings, key=lambda r: -sum(squash(field, x[0]) == squash(field, r[0]) for x in readings)):
        k = squash(field, v); kk = k.translate(CONFUSE) if ids else k
        g = next((g for g in groups if g['k'] == kk or (names and difflib.SequenceMatcher(None, g['k'], kk).ratio() >= 0.85) or (ids and difflib.SequenceMatcher(None, g['k'], kk, autojunk=False).ratio() >= 0.8)), None)
        if g is None: g = dict(k=kk, items=[]); groups.append(g)
        g['items'].append((v, prime))
    groups.sort(key=lambda g: (-len(g['items']), -sum(p for _, p in g['items'])))
    win = groups[0]['items']
    counts = collections.Counter(squash(field, v) for v, _ in win); prime = {squash(field, v) for v, p in win if p}
    best = max(counts, key=lambda k: (counts[k], k in prime))
    if ids:                                                       # character by character vote among readings of the usual length
        lengths = collections.Counter(len(k) for k in counts.elements()); n = max(lengths, key=lambda x: (lengths[x], any(len(p) == x for p in prime)))
        same = [k for k in counts.elements() if len(k) == n]
        best = ''.join(max(collections.Counter(k[i] for k in same).items(), key=lambda c: (c[1], any(len(p) == n and p[i] == c[0] for p in prime)))[0] for i in range(n))
        for i in range(n):                                        # a real split between look-alike characters at one position: say so, do not guess
            at = collections.Counter(k[i] for k in same)
            if at[best[i]] < 0.8 * len(same) and any(len(set(at) & x) > 1 and best[i] in x for x in LOOKALIKE): unsure = True
    shown = [v for v, _ in win if squash(field, v) == best]
    value = max(shown, key=lambda v: (shown.count(v), v.count(' '), v.count('-'))) if shown else best
    if names and shown: value = max(shown, key=lambda v: (v.count(' '), shown.count(v)))
    support = sum(1 for v, _ in readings if squash(field, v) == best)
    doubts = []
    once = len(readings) == 1 and field in PRINTED_ONCE
    if support < 2 and not once: doubts.append('read only once' if len(readings) == 1 else 'no two readings agree')
    elif support >= 2 and support * 2 < len(readings): doubts.append('most readings differ from this value')
    if unsure: doubts.append('readings differ between look-alike characters (such as 0/O, 5/S, 8/B)')
    if len(groups) > 1 and len(groups[1]['items']) >= 2: doubts.append('a different value also appears more than once: possibly another patient or document')
    return dict(value=value, support=support, total=len(readings), doubts=doubts, confidence='review' if doubts else 'medium' if once else 'high', other=[g['items'][0][0] for g in groups[1:]][:3])


def parse_details(pages, second=None):
    """pages = OCR page records of one report in order; second = {page: second reader's page} or None."""
    R = collections.defaultdict(list)
    for n, p in enumerate(pages):
        sources = [L.words_of(p)] + ([L.words_of_second(second[p['page']], p['width'] / second[p['page']]['width'])] if second else [])
        for words in sources:
            for f, v, how in readings_of_page(words): R[f].append((v, n == 0 and how == 'label'))
    return {f: vote(f, R[f]) for f in FIELDS}


def truth_value(f):
    if f['type'] == 'birth_date': return f['iso']
    if f['type'] == 'gender': return f['value']
    return f['printed']


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    assert a.readers == 1 or a.set.startswith('mixed'), 'the second reader has only been run on the mixed bundles'
    C = collections.defaultdict(collections.Counter); wrong = []; out = []; cache = {}; truth_of = {}
    for name, d, layout, pages, _ in G.documents(a.set):
        kind = 'mixed' if a.set.startswith('mixed') else 'pure'
        if name not in truth_of: truth_of = {name: json.load(open(os.path.join(G.B, kind, name + '.truth.json'), encoding='utf-8'))['facts']}
        if a.readers == 2 and name not in cache: cache = {name: G.second_reader(name)}
        got = parse_details(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, layout=layout, details=got))
        for f in FIELDS:
            t = [x for x in truth_of[name] if x.get('doc_id') == d and x['type'] == f]
            if not t: continue
            want = truth_value(t[0]); g = got[f]
            ok = g['value'] is not None and squash(f, g['value']) == squash(f, want)
            for k in (f, 'layout ' + layout + ' | ' + f):
                C[k].update(n=1, ok=ok, missing=g['value'] is None, wrong=g['value'] is not None and not ok, silent=not ok and g['value'] is not None and g['confidence'] != 'review', review=g['confidence'] == 'review', review_ok=ok and g['confidence'] == 'review')
            if not ok: wrong.append((name, layout, f, want, g['value'], g['confidence'], g['support'], g['total']))
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'patient_{tag}_details.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'patient_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    print(f'{a.set}, {a.readers} reader(s): {len(out)} lab reports')
    print(f'{"detail":22s}{"reports":>8s}{"correct":>9s}{"wrong":>7s}{"not found":>11s}{"wrong, no warning":>19s}{"sent to review":>16s}{"(of them correct)":>19s}')
    tot = collections.Counter()
    for f in FIELDS:
        c = C[f]; tot.update(c)
        print(f'{f:22s}{c["n"]:8d}{100 * c["ok"] / c["n"]:8.1f}%{c["wrong"]:7d}{c["missing"]:11d}{c["silent"]:19d}{c["review"]:16d}{c["review_ok"]:19d}')
    print(f'{"ALL":22s}{tot["n"]:8d}{100 * tot["ok"] / tot["n"]:8.1f}%{tot["wrong"]:7d}{tot["missing"]:11d}{tot["silent"]:19d}{tot["review"]:16d}{tot["review_ok"]:19d}')
    lays = sorted({k.split(' | ')[0] for k in C if ' | ' in k})
    for l in lays:
        s = collections.Counter()
        for f in FIELDS: s.update(C.get(f'{l} | {f}', {}))
        print(f'  {l}: {100 * s["ok"] / s["n"]:.1f}% correct of {s["n"]}, wrong without warning {s["silent"]}')
    if a.show:
        seen = collections.Counter(); print('\nmistakes (bundle, layout, detail, truth, read, trust, support, readings):')
        for w in wrong:
            if seen[w[2]] < a.show: seen[w[2]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
