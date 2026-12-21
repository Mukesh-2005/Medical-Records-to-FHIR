"""Stage 2, lab reports: from OCR word boxes to table rows (test name, value, unit, reference range, flag, collection date).
Run:   python tools/stage2_lab.py --set dev        layouts 1 and 2, training patients of round 3  (used while building the parser)
       python tools/stage2_lab.py --set heldout    layout 3, test patients of round 3             (run only after the parser is frozen)
       python tools/stage2_lab.py --set mixed-dev --readers 2     two OCR readers (mixed bundles only); mixed-check = other patients
       python tools/stage2_lab.py --set dev --show 20     also print some mistakes
Which pages are lab reports, and in what order, is taken from the answer key here (so only the extraction is measured).
The answer key's lab values are used ONLY for scoring. No rule in this file names a layout, a hospital or a column position.
This is RAW extraction: the text stays as printed apart from repairing obvious OCR damage inside numbers; test-name matching and
unit/code normalisation belong to later stages."""
import json, os, re, sys, collections, difflib, argparse, datetime
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles'); OCRC = os.path.join(ROOT, 'stage1_out', 'ocr_cache'); OUT = os.path.join(ROOT, 'stage2_out')

# general laboratory units (not taken from our layouts' column positions); used only to decide whether a line without a reference range is a result row
UNITS = ['mg/dl', 'g/dl', 'g/l', 'mg/l', 'ug/dl', 'ug/l', 'ug/ml', 'ng/ml', 'ng/l', 'ng/dl', 'pg/ml', 'pg', 'fl', '%', 'mmol/l', 'umol/l', 'meq/l', 'u/l', 'iu/l', 'miu/l', 'uiu/ml', 'miu/ml',
         'x10^3/ul', 'x10^6/ul', '10*3/ul', '10*6/ul', 'k/ul', 'm/ul', 'cells/ul', '/ul', 'ml/min', 'ml/min/1.73m2', 'mg/g', 'mm/hr', 'mmhg', 'mm[hg]', 'sec', 's', 'ph', '[ph]', 'ratio', '{ratio}',
         '{nominal}', '{presence}', '{sg}', 'm[iu]/l', 'g/24h', 'mosm/kg', 'copies/ml']
NUM = r'[0-9OolI|]{1,6}(?:[.\-:,·][0-9OolI|]{1,4})?'
RX_RANGE = re.compile(rf'(?<![\w.])(?P<lo>{NUM})\s?\.?\s?[\-~–—]{{1,2}}\s?(?P<hi>{NUM})\.?(?![\w/])')
RX_BOUND = re.compile(rf'(?<![\w])(?P<op>[<>]=?)\s?(?P<v>{NUM})\.?(?![\w/])')
RX_VALUE = re.compile(r'^[^0-9A-Za-z<>]{0,3}(?P<op>[<>]=?)?(?P<v>\d{1,6}(?:[.\-:,·]\d{1,4})?)[^0-9A-Za-z%]{0,3}$')
MONTHS = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}
RX_COLLECTED = re.compile(r'c[o0][l1I|]{1,2}ect|drawn', re.I)


RX_PHONE = re.compile(r'(?<!\d)\(?[\dSOIl]{3}\)?[\s.\-]{1,2}[\dSOIl]{3}\s?[.\-–]\s?[\dOIl]{4}(?!\d)')      # area code + exchange + number
RX_ZIP = re.compile(r'\b[A-Z]{2}\s?\d{5}\b')                                                                    # US state + ZIP code
WEAK = ('stray character in front of the value', 'low OCR confidence on the value', 'unit not recognised')       # doubts a second reader can lift


def number(s):
    """Repair OCR damage that can only happen inside a number: O->0, l/I->1, and a decimal point read as '-', ':' or ','."""
    s = s.translate(str.maketrans({'O': '0', 'o': '0', 'l': '1', 'I': '1', '|': '1'}))
    return re.sub(r'(?<=\d)[\-:,·](?=\d)', '.', s)


def ukey(u): return re.sub(r'\s', '', u.lower()).strip('.,:;\'"|')


def unit_known(u):
    k = ukey(u)
    if not k: return False
    if k in UNITS: return True
    return len(k) >= 3 and max(difflib.SequenceMatcher(None, k, x).ratio() for x in UNITS if len(x) >= 3) >= 0.75


def flag_of(tokens):
    for t in tokens:
        c = t.strip('.,:;|\'"*()[]_-').lower()
        if re.fullmatch(r'[i1l]?h{1,2}[i1l]?|high', c): return 'H'
        if c in ('l', 'll', 'low', '¥', '£'): return 'L'
    return ''


def date_of(text):
    """First date on the line, as YYYY-MM-DD. Handles 2021-11-11, 11/11/2021 (US order), 11-NOV-2021 and November 11, 2021.
    An impossible date (month 63) is returned as unreadable, never passed on."""
    def made(y, mo, d):
        try: return datetime.date(int(y), int(mo), int(d)).isoformat()
        except ValueError: return None
    m = re.search(r'(?<!\d)(20\d\d|19\d\d)-(\d\d)-(\d\d)', text)
    if m: return made(m[1], m[2], m[3])
    m = re.search(r'(?<!\d)(\d\d)/(\d\d)/((?:19|20)\d\d)', text)
    if m: return made(m[3], m[1], m[2])
    m = re.search(r'(?<!\d)(\d{1,2})[\- ]([A-Za-z]{3})[\- ]((?:19|20)\d\d)', text)
    if m and m[2].lower() in MONTHS: return made(m[3], MONTHS[m[2].lower()], m[1])
    m = re.search(r'(?<![A-Za-z])(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*([0-9Il|i]{1,2})\s*[,.]\s*((?:19|20)\d\d)', text, re.I)      # March 1, 1998
    if m and re.search(r'\d', m[2]): return made(m[3], MONTHS[m[1].lower()], m[2].translate(str.maketrans('Il|i', '1111')))      # a day with no digit at all is not guessed
    return None


def far(v, lo, hi):
    """Is the value implausibly far from a sensible reference range?"""
    if v is None or (lo is None and hi is None) or (lo is not None and hi is not None and lo >= hi): return False
    return (hi is not None and v > 4 * hi) or (lo is not None and v < lo / 4)


def computed_flag(v, lo, hi):
    if v is None or (lo is None and hi is None) or (lo is not None and hi is not None and lo >= hi): return ''
    return 'H' if hi is not None and v > hi else 'L' if lo is not None and v < lo else ''


def value_doubts(v, lo, hi, read):
    out = ['value far outside the reference range'] if far(v, lo, hi) else []
    sane = v is not None and (lo is not None or hi is not None) and (lo is None or hi is None or lo < hi)
    if read and sane and read != computed_flag(v, lo, hi): out.append('printed flag disagrees with value and range')
    return out


def parse_row(row, in_table=False):
    """One visual row -> a result dict, or None when the row is not a result."""
    toks = []                                        # (text, cell index, confidence)
    for ci, cell in enumerate(row):
        for w in cell:
            if re.search(r'[0-9A-Za-z%<>¥£\-~–]', w['text']): toks.append((w['text'], ci, w['conf']))
    if len(toks) < 2: return None
    line = ''; spans = []
    for t, _, _ in toks:
        if line: line += ' '
        spans.append((len(line), len(line) + len(t))); line += t
    if RX_PHONE.search(line) or RX_ZIP.search(line): return None      # an address or contact line, not a result
    numeric = [i for i, t in enumerate(toks) if RX_VALUE.match(t[0])]
    # the reference range is the LAST range-like text that still leaves a number in front of it (that number is the result)
    rng = None
    for rx in (RX_RANGE, RX_BOUND):
        for m in rx.finditer(line):
            if any(spans[i][1] <= m.start() for i in numeric) and (rng is None or m.start() > rng.start()): rng = m
        if rng: break
    left = [i for i in range(len(toks)) if rng is None or spans[i][1] <= rng.start()]
    right = [i for i in range(len(toks)) if rng is not None and spans[i][0] >= rng.end()]
    vi = None
    for i in reversed(left):
        if i in numeric and any(len(re.findall('[A-Za-z]', toks[j][0])) >= 1 for j in left if j < i): vi = i; break
    if vi is None: return None
    k = left.index(vi)
    if k and left[k - 1] in numeric and re.fullmatch(r'\d', toks[vi][0]) and re.search(r'\d[.\-:,]\d', toks[left[k - 1]][0]): vi = left[k - 1]      # a one-letter unit ('s') read as a digit
    after = [i for i in left if i > vi]
    unit, rest = '', after
    if after:
        flaggy = flag_of([toks[after[0]][0]])
        if not (flaggy and len(after) == 1 and rng is None): unit = toks[after[0]][0].strip('.,:;|\'"'); rest = after[1:]
    if rng is not None and rng.re is RX_RANGE:
        lo_, hi_ = number(rng['lo']), number(rng['hi'])
        if re.fullmatch(r'\d+(\.\d+)?', lo_) and re.fullmatch(r'\d+(\.\d+)?', hi_) and float(lo_) > float(hi_) and not unit_known(unit): return None      # e.g. a phone number
    odd_unit = rng is None and not unit_known(unit)
    # inside a results table a line may lose its unit to the OCR: keep it only if the value has a decimal point and stands in its own cell, and mark it
    if odd_unit and not (in_table and re.search(r'\d[.\-:,]\d', toks[vi][0]) and toks[vi][1] != toks[0][1] and len(rest) == 0): return None
    if len(rest) > 2 and rng is None: return None
    if unit and not re.search(r'[A-Za-z%\[{/]', unit): unit = ''
    # name: the first cell with letters, plus further cells in front of the value only when they were read confidently
    cells = collections.OrderedDict()
    for i in range(vi): cells.setdefault(toks[i][1], []).append(toks[i])
    name = []
    for c in cells.values():
        text = ' '.join(t[0] for t in c)
        if not name:
            if re.search('[A-Za-z]', text): name.append(text)
        elif len(re.sub(r'\W', '', text)) >= 3 and sum(t[2] for t in c) / len(c) >= 70: name.append(text)
    name = ' '.join(name).strip(' .,:;|\'"*_-~')
    if len(re.sub('[^A-Za-z]', '', name)) < 2 or name.endswith(':') or RX_COLLECTED.search(name): return None
    m = RX_VALUE.match(toks[vi][0]); value = number(m['v'])
    if re.match(r'0\d', value): return None                           # results are never printed with a leading zero; codes are
    lo = hi = None; ref_raw = ''
    if rng:
        ref_raw = rng.group(0).strip()
        if rng.re is RX_RANGE: lo, hi = number(rng['lo']), number(rng['hi'])
        elif rng['op'].startswith('<'): hi = number(rng['v'])
        else: lo = number(rng['v'])
    f = lambda s: None if s is None else float(s) if re.fullmatch(r'\d+(\.\d+)?', s) else None
    where = [toks[i][0] for i in (right if rng else rest)]
    read = flag_of(where); lo, hi = f(lo), f(hi); v = f(value)
    computed = computed_flag(v, lo, hi)
    flag, source = (read, 'read') if read else (computed, 'computed: unreadable mark') if where and computed else ('', 'none')
    doubts = []                                      # reasons to send this row to a human; nothing is silently "corrected"
    if re.search(r'(?<![\w.])\d+\.\d+(?![\w.])', name): doubts.append('a number inside the test name: columns may be misread')
    if any('/' in w_ and unit_known(w_) for w_ in name.split()): doubts.append('a unit inside the test name: the value may be missing')
    if re.match(r'[^0-9<>]', toks[vi][0]): doubts.append('stray character in front of the value')
    if toks[vi][2] < 40: doubts.append('low OCR confidence on the value')
    if odd_unit: doubts.append('unit not recognised')
    doubts += value_doubts(v, lo, hi, read)
    return dict(name=name, value=value, value_raw=toks[vi][0], value_conf=toks[vi][2], op=m['op'] or '', unit=unit, ref_low=lo, ref_high=hi, ref_raw=ref_raw, flag=flag, flag_source=source, doubts=doubts)


HEAD_WORDS = ('test', 'result', 'unit', 'units', 'range', 'reference', 'normal', 'flag', 'abn', 'value')


def is_column_header(text):
    """A table's column-title line, for example 'Test Result Units Reference Range' (general laboratory wording)."""
    return sum(bool(difflib.get_close_matches(w, HEAD_WORDS, 1, 0.8)) for w in re.findall('[a-z]+', text.lower())) >= 2


def page_items(words, slope):
    """Everything useful one reader saw on a page, each with its height on the straightened page: date lines, panel headings, result rows."""
    items = []; in_table = False; title = ''                    # on each page, only lines below a column-title line count as "inside a table"
    for row in L.rows_of(words, slope=slope):
        text = L.row_text(row, ' '); v = float(np.mean([w['cy'] - slope * w['cx'] for w in L.row_words(row)]))
        if RX_COLLECTED.search(text): items.append(dict(kind='date', v=v, date=date_of(text))); title = ''; continue
        r = parse_row(row, in_table)
        if r: items.append(dict(kind='row', v=v, row=r)); title = ''; continue
        if is_column_header(text):
            in_table = True
            if title: items.append(dict(kind='panel', v=v, title=title)); title = ''
        elif len(row) == 1 and not re.search(r'\d', text) and 3 <= len(text.strip(' .:|')) <= 40 and 'cont' not in text.lower(): title = text.strip(' .:|')
    return items


def line_numbers(words, slope, v, tol):
    """All numbers the reader saw anywhere on the line at height v (used to confirm a value even when that reader's line did not parse)."""
    t = ' '.join(w['text'] for w in words if abs(w['cy'] - slope * w['cx'] - v) < tol)
    return [number(x) for x in re.findall(r'\d+(?:[.\-:,·]\d+)?', t)] + re.findall(r'\d+\.\d+|\d+', t)


def combine(t, r, confirmed):
    """One result row from two readers. t = main reader's row, r = second reader's row (either may be missing)."""
    if t is None: return dict(r, readers='second only', range_doubts=[])
    slid = lambda x: any(d.startswith(('a number inside', 'a unit inside')) for d in x['doubts'])      # the columns slid in this reader's line
    if r is not None and slid(t) != slid(r):
        good = t if slid(r) else r
        return dict(good, readers='disagree', range_doubts=[], name_second=(r if good is t else t)['name'],
                    doubts=good['doubts'] + ['only one of the two readers read the columns of this line cleanly'] if good is r else good['doubts'])
    out = dict(t, range_doubts=[], name_second=r['name'] if r else None); doubts = list(t['doubts'])
    if r is None:
        out['readers'] = 'both' if confirmed else 'main only'
        doubts = [d for d in doubts if d not in WEAK] if confirmed else doubts + ['second reader did not confirm the value']
        return dict(out, doubts=doubts)
    tr, rr = (t['ref_low'], t['ref_high']), (r['ref_low'], r['ref_high'])
    if tr != rr:
        if tr == (None, None): out.update(ref_low=rr[0], ref_high=rr[1], ref_raw=r['ref_raw'])
        elif rr != (None, None):
            ok = lambda p: not (p[0] is not None and p[1] is not None and p[0] >= p[1]) and not far(float(r['value']), *p)
            if ok(rr) or not ok(tr): out.update(ref_low=rr[0], ref_high=rr[1], ref_raw=r['ref_raw'])
            out['range_doubts'] = [f'the two readers disagree on the reference range ({t["ref_raw"]} / {r["ref_raw"]})']
    lo, hi = out['ref_low'], out['ref_high']
    if same_number(t['value'], r['value']) or confirmed: doubts = [d for d in doubts if d not in WEAK]; out['readers'] = 'both'
    else:
        use_main = far(float(r['value']), lo, hi) and not far(float(t['value']), lo, hi)
        if not use_main: out.update(value=r['value'], value_raw=r['value_raw'])
        doubts = [d for d in doubts if d not in WEAK] + [f'the two readers disagree on the value ({t["value"]} / {r["value"]})']; out['readers'] = 'disagree'
    if not unit_known(out['unit']) and unit_known(r['unit']): out['unit'] = r['unit']; doubts = [d for d in doubts if d != 'unit not recognised']
    read = t['flag'] if t['flag_source'] == 'read' else r['flag'] if r['flag_source'] == 'read' else ''
    v = float(out['value'])
    if read: out.update(flag=read, flag_source='read')
    else:
        marked = t['flag_source'] != 'none' or r['flag_source'] != 'none'; c = computed_flag(v, lo, hi)
        out.update(flag=c if marked else '', flag_source='computed: unreadable mark' if marked and c else 'none')
    doubts = [d for d in doubts if d not in ('value far outside the reference range', 'printed flag disagrees with value and range')] + value_doubts(v, lo, hi, read)
    return dict(out, doubts=doubts)


def page_stream(page, second):
    """The page's items in reading order, from one reader or merged from two (matched by height on the page)."""
    words = L.words_of(page); slope = L.skew_slope(words); main = page_items(words, slope)
    if second is None:
        for it in main:
            if it['kind'] == 'row': it['row'] = dict(it['row'], readers='main only', range_doubts=[])
        return main
    other_words = L.words_of_second(second, page['width'] / second['width']); other = page_items(other_words, slope)
    h = max(float(np.median([w['h'] for w in words])) if words else 30.0, 8.0); tol = 0.7 * h
    pairs = sorted((abs(a['v'] - b['v']), i, j) for i, a in enumerate(main) for j, b in enumerate(other) if a['kind'] == b['kind'] and abs(a['v'] - b['v']) < (tol if a['kind'] == 'row' else 1.6 * h))
    mate = {}; used = set()
    for _, i, j in pairs:
        if i not in mate and j not in used: mate[i] = j; used.add(j)
    out = []
    for i, a in enumerate(main):
        b = other[mate[i]] if i in mate else None
        if a['kind'] == 'row':
            ok = any(same_number(a['row']['value'], n) for n in line_numbers(other_words, slope, a['v'], tol))
            out.append(dict(a, row=combine(a['row'], b and b['row'], ok)))
        elif a['kind'] == 'date':
            d1, d2 = a['date'], b['date'] if b else None
            out.append(dict(a, date=d2 or d1, doubt=f'the two readers disagree on the date ({d1} / {d2})' if d1 and d2 and d1 != d2 else None))
        else: out.append(a)
    for j, b in enumerate(other):
        if j in used: continue
        if b['kind'] == 'row':
            if any(a['kind'] == 'row' and abs(a['v'] - b['v']) < tol for a in main): continue
            out.append(dict(b, row=combine(None, b['row'], False)))
        elif b['kind'] == 'date' or not any(a['kind'] == 'panel' and abs(a['v'] - b['v']) < 1.6 * h for a in main): out.append(b)
    return sorted(out, key=lambda x: x['v'])


def out_of_order(dates):
    """Dates of one report should run in one direction. Returns the positions that cannot be trusted: those not part of every longest
    run in order. Nothing is changed; the rows under such a date are only marked."""
    def odd(seq):
        n = len(seq); f = [1] * n; b = [1] * n
        for i in range(n):
            for j in range(i):
                if seq[j] <= seq[i]: f[i] = max(f[i], f[j] + 1)
        for i in range(n - 1, -1, -1):
            for j in range(i + 1, n):
                if seq[i] <= seq[j]: b[i] = max(b[i], b[j] + 1)
        top = max(f, default=0); on = [f[i] + b[i] - 1 == top for i in range(n)]; level = collections.defaultdict(set)
        for i in range(n):
            if on[i]: level[f[i]].add(seq[i])
        return top, {i for i in range(n) if not (on[i] and len(level[f[i]]) == 1)}
    up = odd(dates); down = odd([tuple(-ord(c) for c in d) for d in dates])
    return down[1] if down[0] > up[0] else up[1]


def parse_document(pages, second=None):
    """pages = OCR page records of ONE lab report, in order; second = {page number: second reader's page}, or None.
    The collection date carries over to following pages until a new one appears."""
    out = []; head = None; panels = []; heads = []                 # head = position of the current date line in `heads`
    for p in pages:
        section = ''
        for it in page_stream(p, second.get(p['page']) if second else None):
            if it['kind'] == 'date':
                if it['date']: heads.append(dict(date=it['date'], doubt=it.get('doubt'))); head = len(heads) - 1
                else: head = None                                  # an unreadable date must not silently inherit the previous one
                panels = []
            elif it['kind'] == 'panel':
                section = it['title']
                # the same panel heading a second time under one date: a new collection began and its date line was not read
                if any(difflib.SequenceMatcher(None, key(section), x).ratio() >= 0.85 for x in panels): head = None; panels = []
                panels.append(key(section))
            else: out.append(dict(it['row'], page=p['page'], head=head, section=section))
    bad = out_of_order([h['date'] for h in heads]) if heads else set()
    for r in out:
        h = r.pop('head'); r['collected'] = heads[h]['date'] if h is not None else None; r['date_doubts'] = []
        if h is not None:
            if heads[h]['doubt']: r['date_doubts'].append(heads[h]['doubt'])
            if h in bad: r['date_doubts'].append('collection date out of order with the other dates in this report')
        review = r['doubts'] or r['date_doubts'] or r['range_doubts']
        r['confidence'] = 'review' if review else 'high' if r['readers'] == 'both' else 'medium'
    return out


# ---------------------------------------------------------------- scoring
def key(s): return re.sub(r'[^a-z0-9]', '', s.lower())


def same_number(a, b):
    if a is None or b is None or a == '' or b == '': return (a in (None, '')) and (b in (None, ''))
    try: return abs(float(a) - float(b)) < 1e-9
    except ValueError: return False


def match(truth, got):
    """One-to-one pairing of truth rows and extracted rows on the same page, by test name (value only breaks ties between equal names)."""
    cand = []
    for i, t in enumerate(truth):
        for j, g in enumerate(got):
            s = difflib.SequenceMatcher(None, key(t['printed_name']), key(g['name'])).ratio(); v = same_number(t['value_printed'], g['value'])
            if s >= 0.8 or (s >= 0.6 and v): cand.append((s + 0.5 * v + 0.1 * (t['collected'] == g['collected']), i, j))
    used_t, used_g, pairs = set(), set(), []
    for _, i, j in sorted(cand, reverse=True):
        if i not in used_t and j not in used_g: used_t.add(i); used_g.add(j); pairs.append((i, j))
    return pairs


def printed_range(t):
    """The reference range exactly as printed on the page (the answer key's ref_low/ref_high can be in the pre-conversion unit)."""
    s = str(t['ref_printed'] or ''); n = re.findall(r'\d+(?:\.\d+)?', s)
    if not n: return None, None
    if '<' in s: return None, n[0]
    if '>' in s: return n[0], None
    return (n[0], n[1]) if len(n) > 1 else (None, None)


def score_page(truth, got, C, wrong):
    pairs = match(truth, got); C.update(truth=len(truth), extracted=len(got), found=len(pairs))
    m = {i for i, _ in pairs}
    for i, t in enumerate(truth):
        if i not in m: wrong.append(('row missed', t['printed_name'], t['value_printed']))
    mg = {j for _, j in pairs}
    for j, g in enumerate(got):
        if j not in mg: C['extra'] += 1; C['extra_silent'] += g['confidence'] != 'review'; wrong.append(('extra row', g['name'], g['value']))
    for i, j in pairs:
        t, g = truth[i], got[j]
        v = same_number(t['value_printed'], g['value']); u = difflib.SequenceMatcher(None, ukey(t['printed_unit'] or ''), ukey(g['unit'])).ratio() >= 0.75 or t['printed_unit'] in ('', '{nominal}')
        lo_, hi_ = printed_range(t); r = same_number(lo_, g['ref_low']) and same_number(hi_, g['ref_high'])
        f = (t['flag'] or '') == g['flag']; d = t['collected'] == g['collected']
        C.update(value=v, unit=u, ref=r, flag=f, date=d, date_wrong=bool(g['collected']) and not d, date_unknown=not g['collected'], all=v and u and r and f and d,
                 doubted=bool(g['doubts']), wrong_doubted=not v and bool(g['doubts']), right_doubted=v and bool(g['doubts']), flag_computed=g['flag_source'].startswith('computed'), flag_computed_right=g['flag_source'].startswith('computed') and f)
        C.update({'tier_' + g['confidence']: 1, 'tierbad_' + g['confidence']: not v, 'silent_value': not v and not g['doubts'], 'silent_date': bool(g['collected']) and not d and not g['date_doubts']})
        if not v: wrong.append(('WRONG VALUE', t['printed_name'], f'{t["value_printed"]} read as {g["value_raw"]!r}'))
        if not r: wrong.append(('range', t['printed_name'], f'{t["ref_printed"]!r} read as {g["ref_raw"]!r}'))
        if not f: wrong.append(('flag', t['printed_name'], f'{t["flag"]!r} read as {g["flag"]!r}'))


def documents(split):
    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8')); R = M['rounds']['3']
    if split == 'mixed-dev': names = [(n, 'mixed') for r in ('1', '2') for n in M['rounds'][r]['test_mixed']]       # layouts 1 and 2 only (see below)
    elif split == 'mixed-check': names = [(n, 'mixed') for n in R['test_mixed']]                                     # other patients, all layouts
    else: names = [(n, 'pure') for n in R['train_pure' if split == 'dev' else 'test_pure']]
    if split == 'heldout': assert all(n.endswith('_' + R['test_layout']) for n, _ in names)
    for name, kind in names:
        T = json.load(open(os.path.join(B, kind, name + '.truth.json'), encoding='utf-8')); O = {p['page']: p for p in json.load(open(os.path.join(OCRC, name + '.ocr.json'), encoding='utf-8'))['pages']}
        docs = collections.defaultdict(list)
        for p in T['pages']:
            if p['role'] == 'content' and p['doc_type'] == 'lab_report': docs[p['doc_id']].append((p['source_page'], p['bundle_page'], p['layout']))
        for d, pp in docs.items():
            pp.sort()
            if split == 'mixed-dev' and pp[0][2] == 'L3': continue
            yield name, d, pp[0][2], [O[b] for _, b, _ in pp], [f for f in T['facts'] if f['type'] == 'lab_result' and f['doc_id'] == d]


def second_reader(name):
    f = os.path.join(ROOT, 'stage1_out', 'rapid_cache', name + '.rapid.json')
    return {p['page']: p for p in json.load(open(f, encoding='utf-8'))['pages']}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    assert a.readers == 1 or a.set.startswith('mixed'), 'the second reader has only been run on the mixed bundles'
    C = collections.defaultdict(collections.Counter); wrong = []; out = []; cache = {}
    for name, d, layout, pages, facts in documents(a.set):
        if a.readers == 2 and name not in cache: cache = {name: second_reader(name)}
        got = parse_document(pages, cache.get(name)); out.append(dict(bundle=name, doc_id=d, rows=got))
        for p in pages:
            w = []
            for k in ('all layouts', 'layout ' + layout):
                score_page([f for f in facts if f['bundle_page'] == p['page']], [g for g in got if g['page'] == p['page']], C[k], w if k == 'all layouts' else [])
            wrong += [(name, p['page']) + x for x in w]
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(OUT, exist_ok=True); json.dump(out, open(os.path.join(OUT, f'lab_{tag}_rows.json'), 'w', encoding='utf-8'))
    rep = {k: dict(v) for k, v in C.items()}; json.dump(rep, open(os.path.join(OUT, f'lab_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    print(f'{a.set}, {a.readers} reader(s): {len(out)} lab reports')
    print(f'{"":14s}{"true rows":>10s}{"found":>8s}{"VALUE on right test":>21s}{"unit":>7s}{"range":>7s}{"flag":>7s}{"date":>7s}{"whole row":>11s}{"wrong value":>13s}{"extra rows":>12s}')
    for k, c in sorted(C.items()):
        n = c['truth']; pc = lambda x: f'{100 * c[x] / n:.1f}%'
        print(f'{k:14s}{n:10d}{pc("found"):>8s}{pc("value"):>21s}{pc("unit"):>7s}{pc("ref"):>7s}{pc("flag"):>7s}{pc("date"):>7s}{pc("all"):>11s}{c["found"] - c["value"]:>13d}{c["extra"]:>12d}')
    c = C['all layouts']
    print(f'SILENT errors (wrong and not marked): values {c["silent_value"]} | dates {c["silent_date"]} | extra rows {c["extra_silent"]}')
    print(f'dates: wrong {c["date_wrong"]}, left unknown {c["date_unknown"]} | flags computed because unreadable: {c["flag_computed"]} ({c["flag_computed_right"]} right)')
    for t in ('high', 'medium', 'review'):
        n = c['tier_' + t]
        if n: print(f'  rows marked {t:7s}: {n:6d} ({100 * n / c["found"]:.1f}% of found rows) | value wrong in {c["tierbad_" + t]} ({100 * c["tierbad_" + t] / n:.2f}%)')
    if a.show:
        print('\nmistakes by kind:', dict(collections.Counter(w[2] for w in wrong)))
        seen = collections.Counter()
        for w in wrong:
            if seen[w[2]] < a.show: seen[w[2]] += 1; print(' ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
