"""Stage 2, nursing notes: split each note into entries (date, time, text, nurse's signature). Notes are in a handwriting-style font.
Run:   python tools/stage2_nursing.py --set dev [--readers 2]      layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_nursing.py --set heldout [--readers 2]  layout 3 (run only after the code is frozen)
       python tools/stage2_nursing.py --set mixed-dev / mixed-check [--readers 2]
With 2 readers the second one (better on handwriting) leads and the first one confirms it and supplies the spaces between words.
Pure bundles need tools/stage2_ocr_pages.py first. Which pages form a note comes from the answer key; its facts are used ONLY for scoring.
This is raw content: the note text stays as printed. Understanding it (diagnoses, "denies", family history) is later work."""
import json, os, re, sys, collections, difflib, argparse, datetime, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_sections as S
import stage2_lab as G
import stage2_patient as P
import stage2_discharge as D
import stage2_readquality as Q

RX_SIGN = re.compile(r'(?<![A-Za-z])([A-Z])[\s.,]{0,3}([A-Za-z][A-Za-z\'\-]{2,})\s*[,.;]\s*(R\.?\s?N|LPN|LVN|CNA|BSN)(?![A-Za-z])\W*$')
RX_DATE = re.compile(r'^\W{0,3}(\d{1,2})\s?/\s?(\d{1,2})\s?/\s?(\d{4}|\d{2})(?!\d)')
RX_TIME = re.compile(r'^\W{0,3}([0-2]?\d)\s?[:;.]\s?([0-5]\d)(?!\d)(?:\s?([AaPp])\.?\s?[Mm](?![A-Za-z])\.?)?')


def read_date(text):
    """A date at the start of a margin: numeric with 2 or 4 digit year (US order), or any long form."""
    m = RX_DATE.match(text) or re.match(r'^\W{0,3}(\d\d)\s?[/1Il|]\s?(\d\d)\s?[/1Il|]\s?((?:19|20)\d\d)(?!\d)', text)       # a "/" is easily read as "1"
    if m:
        y = int(m[3]); y = y if y > 99 else 2000 + y if y <= datetime.date.today().year % 100 + 1 else 1900 + y
        try: return datetime.date(y, int(m[1]), int(m[2])).isoformat(), m.end(), len(m[3]) == 2
        except ValueError: return None, m.end(), False
    m = re.match(r'^\W{0,3}(\d{4}-\d\d-\d\d|\d{1,2}[\- ][A-Za-z]{3}[\- ]\d{4}|[A-Z][a-z]+\.? \d{1,2}, ?\d{4})', text)
    if m: return G.date_of(m[1]), m.end(), False
    return None, 0, False


def read_time(text):
    m = RX_TIME.match(text) or re.match(r'^\W{0,3}([01]\d|2[0-3])([0-5]\d)(?![\d/])()(?=\s|$)', text)
    if not m: return None, 0
    h = int(m[1]); half = (m[3] or '').lower()
    if h > 23 or (half and not 1 <= h <= 12): return None, m.end()
    if half: h = h % 12 + (12 if half == 'p' else 0)
    return f'{h:02d}:{m[2]}', m.end()


def margin_text(t):
    """OCR letters inside a date or time written in the margin."""
    return re.sub(r'(?<=[\d/:])[Oo]|[Oo](?=[\d/:])', '0', t)


RX_ROUGH_DATE = re.compile(r'^(\W{0,3})([0-9OoDqaIl|]{1,2})\s?/\s?([0-9OoDqaIl|]{1,2})\.?\s?/\s?([0-9OoDqaIl|]{4}|[0-9OoDqaIl|]{2})(?![0-9])')
LOOKS = str.maketrans('OoDqaIl|', '00099111')


def mend_date(text):
    """Handwritten digits read as letters inside a date ("q/5/20", "01/09/19a3"). Returns (text, was it changed)."""
    m = RX_ROUGH_DATE.match(text)
    if not m or len(re.findall(r'\d', ''.join(m.groups()[1:]))) < 3 or not re.search(r'[A-Za-z|]', ''.join(m.groups()[1:])): return text, False
    return f'{m[1]}{m[2].translate(LOOKS)}/{m[3].translate(LOOKS)}/{m[4].translate(LOOKS)}' + text[m.end():], True


def mend_numbers(text):
    """Letters inside pairs of numbers such as a blood pressure ("1OO/61"), and "c/0" for "c/o" (complains of)."""
    t = re.sub(r'(?<![A-Za-z])([0-9OoIl]{2,3})/([0-9OoIl]{2,3})(?![A-Za-z0-9])', lambda m: m[0].translate(str.maketrans('OoIl', '0011')) if re.search(r'\d', m[0]) else m[0], text)
    return re.sub(r'(?<![A-Za-z])([cC])/0(?=\s?[A-Z])', r'\1/o', t)


def note_rows(page):
    rows = S.page_rows(page)[0]; out = []
    for r in rows:
        if r['fy'] > 0.925: continue                              # below the usual bottom margin: footer
        if r['fy'] > 0.86 and re.search(r'(?i)confid|synth|\bM\W?R\W?N|pa[gp]e|\d\s*/\s*\d\s*$|testing', r['text']): continue          # footer
        if r['fy'] < 0.22 and re.search(r'(?i)nurs|hospital|medical|center|health|clinic|\btel\b|\(\d{3}\)|\bMRN\b|patient', r['text']) and not RX_DATE.match(margin_text(r['text'])): continue   # letterhead
        out.append(r)
    return out


def entries_of(pages):
    entries = []; cur = None
    def new(page): return dict(date=None, time=None, nurse=None, text=[], page=page, closed=False, short_year=False, mended=False, conf=[], date_seen=False, time_seen=False)
    for p in pages:
        for r in note_rows(p):
            cells = r['cells']; body = ' '.join(cells)
            body_m, mended = mend_date(margin_text(body))
            date, n, short = read_date(body_m); had_date = n > 0
            if had_date: body = body[len(body) - len(body_m[n:]):]                  # only the date was repaired: the note's own letters stay as read
            time, k = read_time(margin_text(body.lstrip(' |.,;:-_\'"'))); had_time = k > 0
            if had_time: body = body.lstrip(' |.,;:-_\'"')[k:]
            if had_time and not had_date:                         # the time can be printed in front of the date
                after = body.lstrip(' |.,;:-_\'"'); later, mended = mend_date(margin_text(after)); date, n, short = read_date(later); had_date = n > 0
                if had_date: body = after[len(after) - len(later[n:]):]
            if not had_date and not had_time and len(cells) > 1 and r['words'][0]['x'] < 0.2 * p['width'] and len(cells[0]) <= 10 and not RX_SIGN.search(cells[0]): body = ' '.join(cells[1:])    # unreadable margin
            body = body.strip(' |_-~"\'‘’“”')
            sign = RX_SIGN.search(body)
            if sign: body = body[:sign.start()].strip(' |_-')
            if len(re.sub('[^A-Za-z0-9]', '', body)) < 2: body = ''
            if not (body or sign or date or time): continue
            if cur is None or cur['closed'] or (had_date and cur['text'] and (cur['date_seen'] or cur['time_seen'])): cur = new(p['page']); entries.append(cur)
            if had_date and not cur['date_seen']: cur.update(date=date, short_year=short, date_seen=True, mended=mended and date is not None)
            if had_time and not cur['time_seen']: cur.update(time=time, time_seen=True)
            if body: cur['text'].append(body); cur['conf'].append(r['conf'])
            if sign: cur['nurse'] = f'{sign[1]}. {sign[2][0].upper()}{sign[2][1:]}, {re.sub(r"[^A-Z]", "", sign[3])}'; cur['closed'] = True
    out = []
    for e in entries:
        if not e['text'] and not e['nurse']: continue
        e['raw'] = ' '.join(e['text']); e['text'] = mend_numbers(e['raw']); e['conf'] = float(sum(e['conf']) / len(e['conf'])) if e['conf'] else 0.0
        del e['closed'], e['date_seen'], e['time_seen']; out.append(e)
    return out


def in_order(values):
    """Positions that belong to a longest non-decreasing run (entries of a note are written in time order)."""
    best = []
    for i, v in enumerate(values):
        if v is None: best.append([]); continue
        prev = max((best[j] for j in range(i) if values[j] is not None and values[j] <= v), key=len, default=[])
        best.append(prev + [i])
    return set(max(best, key=len, default=[]))


def align(a, b, same):
    """Pair two ordered lists without crossing: returns [(i, j)] maximising the total of same(a[i], b[j]) (0 = not the same thing)."""
    n, m = len(a), len(b); T = [[0.0] * (m + 1) for _ in range(n + 1)]; s = [[same(x, y) for y in b] for x in a]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            T[i][j] = max(T[i + 1][j], T[i][j + 1], T[i + 1][j + 1] + s[i][j] if s[i][j] > 0 else 0.0)
    i = j = 0; out = []
    while i < n and j < m:
        if s[i][j] > 0 and abs(T[i][j] - T[i + 1][j + 1] - s[i][j]) < 1e-9: out.append((i, j)); i += 1; j += 1
        elif T[i][j] == T[i + 1][j]: i += 1
        else: j += 1
    return out


def norm(s): return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', str(s)).lower())


def alike(x, y):
    r = difflib.SequenceMatcher(None, norm(x['text']), norm(y['text']), autojunk=False).ratio()
    hit = 0.5 * bool(x['time'] and x['time'] == y['time']) + 0.2 * bool(x['date'] and x['date'] == y['date'])
    return r + hit if r >= 0.45 or hit >= 0.5 else 0.0


def respace(lead, other):
    """The second reader drops spaces; copy them from the first reader wherever the two read the same characters."""
    a = [c for c in lead if c != ' ']; spaces = {i for i, c in enumerate(_positions(lead)) if c}
    b = [c for c in other if c != ' ']; bs = _positions(other)
    for blk in difflib.SequenceMatcher(None, ''.join(a).lower(), ''.join(b).lower(), autojunk=False).get_matching_blocks():
        for k in range(1, blk.size):
            if bs[blk.b + k]: spaces.add(blk.a + k)
    return ''.join((' ' if i in spaces and i else '') + c for i, c in enumerate(a))


def _positions(text):
    """For each non-space character: was there a space before it?"""
    out = []; gap = False
    for c in text:
        if c == ' ': gap = True
        else: out.append(gap); gap = False
    return out


def merge(lead, other):
    pairs = dict(align(lead, other, alike))
    used = set(pairs.values())
    for i, e in enumerate(lead):
        if i not in pairs: e['readers'] = 'second only'; continue
        o = other[pairs[i]]; e['clash'] = []
        for f in ('date', 'time', 'nurse'):
            if not e[f] and o[f]: e[f] = o[f]; e['clash'].append(f + ' read by one reader only')
            elif e[f] and o[f] and norm(e[f]) != norm(o[f]): e['clash'].append('the two readers disagree on ' + f)
        e['confirmed'] = {f for f in ('date', 'time', 'nurse') if e[f] and o[f] and norm(e[f]) == norm(o[f])}
        e['text_agreement'] = round(difflib.SequenceMatcher(None, norm(e['text']), norm(o['text']), autojunk=False).ratio(), 2)
        e['other_text'] = o['text']; e['text'] = respace(e['text'], o['text']); e['readers'] = 'both'
    out = list(lead); back = {j: lead[i] for i, j in pairs.items()}; last = -1
    for j, o in enumerate(other):                                  # an entry only the confirming reader saw goes after the entry that preceded it (never re-sorted by a date that may be misread)
        if j in used: last = next(k for k, e in enumerate(out) if e is back[j])
        elif len(norm(o['text'])) > 15 and (o['time'] or o['nurse']): o['readers'] = 'first only'; last += 1; out.insert(last, o)
    return out


def parse_document(pages, second=None):
    first = entries_of(pages)
    entries = merge(entries_of(D.second_pages(pages, second)), first) if second else first
    stamps = [f'{e["date"]} {e["time"]}' if e['date'] and e['time'] else None for e in entries]; good = in_order(stamps)
    days = sorted(datetime.date.fromisoformat(e['date']) for e in entries if e['date']); middle = days[len(days) // 2] if days else None
    warnings = Q.warnings_for(pages, second); poor = {w['page'] for w in warnings}
    for i, e in enumerate(entries):
        d = []
        for f in ('date', 'time'):
            if not e[f]: d.append(f + ' not read')
        if not e['nurse']: d.append('no signature read')
        if stamps[i] and i not in good: d.append('out of time order with the other entries')
        if e['date'] and len(days) >= 3 and abs((datetime.date.fromisoformat(e['date']) - middle).days) > 30: d.append('date far from the other entries of this note')
        if e.get('mended'): d.append('a digit in the date was repaired')
        for c in e.get('clash', []):
            field = c.split()[-1] if c.startswith('the two') else c.split()[0]
            if c.startswith('the two'): d.append(c)
        if e.get('readers') in ('second only', 'first only') and second: d.append('found by one reader only')
        if 'date' in e.get('confirmed', set()): d = [x for x in d if x != 'a digit in the date was repaired']
        if not second and e['conf'] < 70: d.append('low OCR confidence')
        if e['page'] in poor: d.append('the page was poorly read')
        e['doubts'] = d
        both = {'date', 'time', 'nurse'} <= e.get('confirmed', set())
        e['confidence'] = 'review' if d else 'high' if both else 'medium'
        e['text_check'] = 'readers agree' if e.get('text_agreement', 0) >= 0.97 else 'read once or readers differ'
    return dict(entries=entries, details=P.parse_details(pages, second), page_warnings=warnings)


# ---------------------------------------------------------------- scoring
TEXT_FACTS = ('condition', 'medication', 'procedure', 'negated_finding', 'family_history', 'allergy', 'symptom', 'vital')


def kept(phrase, text):
    """'exact': the phrase is there letter for letter (spaces and punctuation ignored); 'close': with small OCR errors but every number right."""
    a, b = norm(phrase), norm(text)
    if a in b: return 'exact'
    if len(a) < 6: return None
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    start = max(m.b - m.a, 0)
    best = max((difflib.SequenceMatcher(None, a, b[s:s + n], autojunk=False).ratio(), b[s:s + n]) for s in range(max(start - 2, 0), start + 3) for n in (len(a) - 1, len(a), len(a) + 1))
    return 'close' if best[0] >= 0.88 and re.findall(r'\d+', a) == re.findall(r'\d+', best[1]) else None


def score(R, facts, C, wrong, where):
    F = collections.defaultdict(list)
    for f in facts: F[f['type']].append(f)
    truth = [dict(date=d['iso'], time=t['iso'][11:16], nurse=n['printed']) for d, t, n in zip(F['entry_date'], F['entry_time'], F['signature_nurse'])]
    E = R['entries']
    def same(t, e):
        s = 0.5 * (t['time'] == e['time']) + 0.3 * (t['date'] == e['date']) + 0.2 * bool(e['nurse'] and norm(e['nurse']) == norm(t['nurse']))
        return s + 0.05 if s >= 0.2 else 0.0
    pairs = dict(align(truth, E, same))
    for i, t in enumerate(truth):
        C['entry found'].update(n=1, ok=i in pairs)
        e = E[pairs[i]] if i in pairs else None
        for f, label in (('date', 'entry date'), ('time', 'entry time'), ('nurse', 'nurse signature')):
            ok = bool(e and e[f] and norm(e[f]) == norm(t[f]))
            C[label].update(n=1, ok=ok, silent=bool(e and not ok and e[f] and e['confidence'] != 'review'))
            if not ok: wrong.append((label, where, (t[f], e and e[f], e and e['confidence'])))
    whole = ' '.join(e['text'] for e in E)
    for kind in TEXT_FACTS:
        for f in F[kind]:
            k = kept(f['printed'], whole); label = 'text kept: ' + kind.replace('_', ' ')
            C[label].update(n=1, ok=bool(k), exact=k == 'exact')
            if not k: wrong.append((label, where, f['printed']))
    C['produced'].update(total=len(E), extra=len(E) - len(pairs), review=sum(e['confidence'] == 'review' for e in E), extra_silent=sum(e['confidence'] != 'review' for j, e in enumerate(E) if j not in pairs.values()))


def documents(split, kind_of_doc):
    """(bundle, doc id, layout, OCR pages in order, facts) for every document of one type in a set."""
    mixed = split.startswith('mixed')
    M = json.load(open(os.path.join(G.B, 'manifest.json'), encoding='utf-8')); R = M['rounds']['3']
    if split == 'mixed-dev': names = [n for r in ('1', '2') for n in M['rounds'][r]['test_mixed']]
    elif split == 'mixed-check': names = R['test_mixed']
    else: names = R['train_pure' if split == 'dev' else 'test_pure']
    for name in names:
        T = json.load(open(os.path.join(G.B, 'mixed' if mixed else 'pure', name + '.truth.json'), encoding='utf-8')); O = {p['page']: p for p in json.load(open(os.path.join(G.OCRC, name + '.ocr.json'), encoding='utf-8'))['pages']}
        docs = collections.defaultdict(list)
        for p in T['pages']:
            if p['role'] == 'content' and p['doc_type'] == kind_of_doc: docs[p['doc_id']].append((p['source_page'], p['bundle_page'], p['layout']))
        for d, pp in docs.items():
            pp.sort()
            if split == 'mixed-dev' and pp[0][2] == 'L3': continue
            if split == 'heldout': assert pp[0][2] == R['test_layout']
            yield name, d, pp[0][2], [O[b] for _, b, _ in pp], [f for f in T['facts'] if f.get('doc_id') == d]


def second_reader(split, name):
    if split.startswith('mixed'): return G.second_reader(name)
    return {p['page']: p for p in json.load(open(os.path.join(G.ROOT, 'stage1_out', 'rapid_pages', name + '.rapid.json'), encoding='utf-8'))['pages']}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    C = collections.defaultdict(collections.Counter); per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); wrong = []; out = []; cache = {}; n = 0
    for name, d, layout, pages, facts in documents(a.set, 'nursing_note'):
        if a.readers == 2 and name not in cache: cache = {name: second_reader(a.set, name)}
        R = parse_document(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=R)); n += 1
        score(R, facts, C, wrong, (name, pages[0]['page'])); score(R, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'nursing_{tag}.json'), 'w', encoding='utf-8'), indent=1, default=list)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'nursing_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); keys = [k for k in C if k != 'produced']; pct = lambda ok, t: f'{100 * ok / t:.1f}%' if t else '-'
    print(f'{a.set}, {a.readers} reader(s): {n} nursing notes\n{"what":34s}{"in answer key":>14s}{"correct":>9s}{"exact":>8s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    for k in keys:
        c = C[k]; print(f'{k:34s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{(pct(c["exact"], c["n"]) if "exact" in c else ""):>8s}{(str(c["silent"]) if "silent" in c else ""):>19s}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    tot = lambda T, f: pct(sum(T[k]['ok'] for k in keys if f(k)), sum(T[k]['n'] for k in keys if f(k)))
    for label, f in (('ALL entry details', lambda k: not k.startswith('text')), ('ALL phrases kept', lambda k: k.startswith('text'))):
        print(f'{label:34s}{sum(C[k]["n"] for k in keys if f(k)):14d}{tot(C, f):>9s}{"":27s}' + ''.join(f'{tot(per[l], f):>8s}' for l in lays))
    p = C['produced']; print(f'entries produced {p["total"]} | to review {p["review"]} | match no entry in the key {p["extra"]} (unmarked {p["extra_silent"]})')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
