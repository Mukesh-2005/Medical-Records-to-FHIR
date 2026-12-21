"""Stage 2, fax cover sheets: who sent the fax to whom, when, about what and about whom, how many pages, and which priority box is ticked.
Run:   python tools/stage2_cover.py --set dev                       layouts 1 and 2, training patients of round 3 (used while building)
       python tools/stage2_cover.py --set mixed-dev --readers 2     two OCR readers
       python tools/stage2_cover.py --set heldout / mixed-check     run only after the code is frozen
Method: general fax wording (DATE, PAGES, TO, FROM, RE, FAX, PHONE); the line the sending fax machine stamps at the top and the letterhead
are further readings of the same details, and all readings vote. The priority box is read from the picture of the page. Which pages are
cover sheets comes from the answer key (so only extraction is measured); its facts are used ONLY for scoring."""
import json, os, re, sys, collections, difflib, argparse
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_layout as L
import stage2_lab as G
import stage2_nursing as N
import stage2_patient as P
import stage2_intake as I
import stage2_boxes as B
import stage2_insurance as X
import stage2_readquality as Q

LEFT = (('date', r'^\W{0,4}date\s*[:;]'), ('to', r'^\W{0,4}to\s*[:;]'), ('attn', r'^\W{0,4}(?:at\w{0,3}n|attention)\s*[:;]'), ('from', r'^\W{0,4}from\s*[:;]'),
        ('re', r'^\W{0,4}(?:re|subject)\s*[:;]'), ('comments', r'^\W{0,4}(?:comments|message|remarks)\b'))
RIGHT = (('pages', r'pages?\b[^:;]{0,22}[:;]'), ('fax', r'fax\s*(?:no\.?|number|#)?\s*[:;]'), ('phone', r'(?<!tele)phone\s*(?:no\.?|number|#)?\s*[:;]'))
LABELS = [(k, re.compile(p, re.I)) for k, p in LEFT + RIGHT]
PRIORITIES = ('URGENT', 'FOR REVIEW', 'PLEASE COMMENT', 'PLEASE REPLY')
MON = ('JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC')
FIELDS = ('sender_org', 'sender_department', 'sender_fax', 'sender_phone', 'sent_date', 'pages_declared', 'recipient_org', 'recipient_fax', 'subject', 'name')
RX_PHONE = re.compile(r'(?:\(\s?\d{3}\s?\)|(?<!\d)1\s?-\s?\d{3}\s?-|(?<![\d\-])\d{3}\s?[\-.])\s?\d{3}\s?[\-.]?\s?\d{4}(?!\d)')


def phone_of(seg):
    """A complete telephone number if there is one, else a short number standing at the start."""
    s = seg.replace('{', '(').replace('}', ')')
    m = RX_PHONE.findall(s)
    if m: return re.sub(r'\)\s*', ') ', re.sub(r'\s*-\s*', '-', m[-1])).strip()
    m = re.match(r'\W{0,3}(\d{3,4})(?![\d\-])', s); return m[1] if m else None


def fax_of(seg):
    v = phone_of(seg)
    return v if v and len(re.sub(r'\D', '', v)) >= 10 else None


def org(s):
    t = X.words_mended(X.clean_text(s or ''))
    return t if t and len(re.sub('[^A-Za-z]', '', t)) >= 4 else None


def split_sender(s):
    p = re.split(r'\s+[-–—]\s*|\s*[-–—]\s+|(?<=[a-z.])[-–—](?=[A-Z])', s, maxsplit=1)
    return org(p[0]), org(p[1]) if len(p) > 1 else None


def split_subject(s):
    """"Laboratory results - DOE, JANE": what the fax is about, and the patient if one is named after a dash."""
    p = re.split(r'\s+[-–—·]\s*|\s*[-–—·]\s+|(?<=[a-z])[-–—·](?=[A-Z])|·', s)
    if len(p) > 1:
        who = P.person(re.sub(r'(?<=[a-z])(?=[A-Z])|(?<=,)(?=\S)', ' ', p[-1]))
        if who and (2 <= len(who.split()) <= 5 or ',' in who) and not P.RX_NOT_A_PERSON.search(who): return org(' - '.join(p[:-1])), who
    return org(s), None


def stamp_date(text):
    m = re.search(r'\b(' + '|'.join(MON) + r')\.?\s*(\d{1,2})\s*,?\s*((?:19|20)\d\d)\b', text.upper())
    return G.date_of(f'{m[2]}-{m[1]}-{m[3]}') if m else None


def row_data(row):
    words = sorted(L.row_words(row), key=lambda w: w['x']); text = ''; at = []
    for w in words:
        if text: text += ' '
        at.append((len(text), len(text) + len(w['text']), w)); text += w['text']
    hits = sorted((m.start(), m.end(), k) for k, rx in LABELS for m in rx.finditer(text))
    keep = []
    for h in hits:
        if not keep or h[0] >= keep[-1][1]: keep.append(h)
    conf = sum(w['conf'] for w in words) / len(words)
    return dict(words=words, text=text, at=at, hits=keep, conf=conf, y=sum(w['cy'] for w in words) / len(words), h=sorted(w['h'] for w in words)[len(words) // 2])


def x_of(r, pos):
    return next((w['x'] + (pos - a) / max(b - a, 1) * w['w'] for a, b, w in r['at'] if b > pos), r['words'][-1]['x'] + r['words'][-1]['w'])


def readings_of(rows, height, who, page):
    out = []; rows = [row_data(r) for r in rows]
    def add(field, v, conf, how):
        if v: out.append(dict(field=field, v=v, conf=conf, who=who, page=page, how=how))
    # the stamp of the sending machine, along the very top
    stamp = ' '.join(r['text'] for r in rows if r['y'] < 0.045 * height)
    if re.search(r'(?i)from|to\s*:', stamp):
        add('sent_date', stamp_date(stamp), 60, 'stamp')
        m = re.search(r'(?i)\bp\.?\s?\d{1,2}\s?/\s?(\d{1,3})\s*\W*$', stamp); add('pages_declared', m and m[1], 60, 'stamp')
        parts = re.split(r'(?i)\bto\s*[:;]', stamp)
        if len(parts) == 2:
            add('sender_fax', fax_of(parts[0]), 60, 'stamp'); add('recipient_fax', fax_of(parts[1]), 60, 'stamp')
    block = None; open_value = {}; first_label = None
    for i, r in enumerate(rows):
        if r['y'] < 0.045 * height: continue
        left = next((k for s, e, k in r['hits'] if k in dict(LEFT)), None)
        if left and first_label is None: first_label = i
        if left:
            block = dict(kind=left, y=r['y'], conf=r['conf'], text='', x=None, right=None, rows=1); open_value[left] = block
        elif block and not r['hits'] and r['y'] - block['y'] < 2.6 * r['h'] and block['kind'] in ('from', 're') and block['rows'] == 1 and not re.search(r'(?i)urgent|review|confidential', r['text']):
            more = [w['text'] for w in r['words'] if block['x'] - 3 * r['h'] <= w['x'] < (block['right'] or 1e9) - r['h']]
            if more and re.search(r'[A-Za-z]{3}', ' '.join(more)): block['text'] += ' ' + ' '.join(more)
            block['rows'] = 2
            continue
        else: block = None
        for k, (s, e, kind) in enumerate(r['hits']):
            end = r['hits'][k + 1][0] if k + 1 < len(r['hits']) else len(r['text'])
            seg = r['text'][e:end].strip()
            if kind == 'date': add('sent_date', X.date_value(seg), r['conf'], 'form')
            elif kind == 'pages':
                m = re.match(r'\W*(\d{1,3})(?!\d)', seg); add('pages_declared', m and m[1], r['conf'], 'form')
            elif kind in ('to', 'from', 're'):
                block['text'] = seg; block['x'] = x_of(r, e); block['right'] = x_of(r, r['hits'][k + 1][0]) if k + 1 < len(r['hits']) else None
            elif kind == 'fax' and block: add({'to': 'recipient_fax', 'from': 'sender_fax'}.get(block['kind']), fax_of(seg), r['conf'], 'form') if block['kind'] in ('to', 'from') else None
            elif kind == 'phone' and block and block['kind'] in ('from', 're'): add('sender_phone', phone_of(seg), r['conf'], 'form')
    if 'to' in open_value: add('recipient_org', org(open_value['to']['text']), open_value['to']['conf'], 'form')
    if 'from' in open_value:
        a, b = split_sender(open_value['from']['text']); add('sender_org', a, open_value['from']['conf'], 'form'); add('sender_department', b, open_value['from']['conf'], 'form')
    if 're' in open_value:
        a, b = split_subject(open_value['re']['text']); add('subject', a, open_value['re']['conf'], 'form'); add('name', b, open_value['re']['conf'], 'form')
    # the letterhead above the form: name of the organisation, then the department, then telephone and fax numbers
    head = [r for r in rows[:first_label] if r['y'] >= 0.045 * height] if first_label else []
    t = next((j for j, r in enumerate(head) if re.search(r'(?i)\btel\b|^\W*tel', r['text']) and re.search(r'(?i)fax', r['text'])), None)
    if t is not None:
        r = head[t]; before, after = re.split(r'(?i)\btel\b\.?|^\W*tel\.?', r['text'], maxsplit=1)
        parts = re.split(r'(?i)\bfax\b', after, maxsplit=1)
        add('sender_phone', phone_of(parts[0]), r['conf'], 'letterhead')
        if len(parts) > 1: add('sender_fax', fax_of(parts[1]), r['conf'], 'letterhead')
        dept = org(before)
        j = t - 1
        if not dept and j >= 0: dept = org(head[j]['text']); conf = head[j]['conf']; j -= 1
        else: conf = r['conf']
        add('sender_department', dept, conf, 'letterhead')
        if j >= 0: add('sender_org', org(head[j]['text']), head[j]['conf'], 'letterhead')
    return out


def decide(field, readings, has_second):
    """Printed forms of one name differ (capitals in the letterhead): vote ignoring case, and show a spelling that is not all capitals."""
    g = X.decide(field, readings, has_second)
    if field in ('sender_org', 'sender_department') and g['value']:
        same = [r['v'] for r in readings if N.norm(r['v']) == N.norm(g['value']) and not r['v'].isupper()]
        if same: g['value'] = max(same, key=lambda v: (v.count(' '), same.count(v)))
    if field == 'sender_phone' and g['value'] and len(re.sub(r'\D', '', g['value'])) < 7: g['doubts'] = g['doubts'] + ['not a complete telephone number']; g['confidence'] = 'review'
    return g


def beside_names(one, two, boxes, grey):
    """A tick that spills over its outline hides the box from the finder. Look for ink to the left of each priority name that has no box found."""
    side = sorted(o['w'] for o in boxes)[len(boxes) // 2] if boxes else 35; level = sorted(o['y'] for o in boxes)[len(boxes) // 2] + side / 2 if boxes else None
    at = {}
    words = [(x0, s['cy'], I.letters(t + (s['words'][i + 1][2] if i + 1 < len(s['words']) else ''))) for s in one for i, (x0, _, t) in enumerate(s['words'])]
    words += [(s['x0'], s['cy'], I.letters(s['text'])) for s in two if s['text'][:1].isalpha()]
    for v in PRIORITIES:
        want = I.letters(v)
        for x, y, t in words:
            if difflib.SequenceMatcher(None, t[:len(want)], want, autojunk=False).ratio() >= 0.8 and (level is None or abs(y - level) < 1.5 * side): at.setdefault(v, (x, y))
    out = []
    for v, (x, y) in at.items():
        if any(0 < x - o['x'] < 3 * side and abs(o['y'] + o['h'] / 2 - y) < side for o in boxes): continue
        window = grey[max(int(y - 0.8 * side), 0):int(y + 0.8 * side), max(int(x - 2.0 * side), 0):max(int(x - 0.15 * side), 1)]
        if window.size and float((window < 0.7 * float(np.median(grey))).mean()) > 0.14: out.append(v)
    return out


def priority_of(pages, second, pdf):
    ticked = []; count = 0; spilled = []
    for p in pages:
        one, two = I.segments(p, second.get(p['page']) if second else None)
        grey = B.page_image(pdf, p['page']); boxes = [dict(o, page=p['page']) for o in B.find_boxes(grey)]
        spilled += [(v, p['page']) for v in beside_names(one, two, boxes, grey)]
        for s in one + two: s['page'] = p['page']
        count += len(boxes)
        for o in boxes:
            if not o['ticked']: continue
            best = max(((difflib.SequenceMatcher(None, I.letters(w)[:len(I.letters(v))], I.letters(v), autojunk=False).ratio(), v) for w in I.box_label(o, one, two, boxes) if w for v in PRIORITIES), default=(0, None))
            ticked.append((best[1] if best[0] >= 0.7 else None, o))
    if len(ticked) == 1 and ticked[0][0]:
        o = ticked[0][1]; d = [] if o['sure'] else ['the tick is faint']
        return dict(value=ticked[0][0], doubts=d, confidence='review' if d else 'high', page=o['page'])
    if not ticked and len(spilled) == 1: return dict(value=spilled[0][0], doubts=['no clear box: found by the ink beside the name'], confidence='review', page=spilled[0][1])
    why = 'more than one box ticked' if len(ticked) > 1 else 'the name beside the ticked box was not read' if ticked else 'no ticked box found' if count else 'no tick boxes found'
    return dict(value=None, doubts=[why], confidence='review', page=pages[0]['page'])


def parse_document(pages, second=None, pdf=None):
    readings = []
    for p in pages:
        views = [(L.rows_of(L.words_of(p)), p['height'])]
        if second: s = second[p['page']]; k = p['width'] / s['width']; views.append((L.rows_of(L.words_of_second(s, k)), s['height'] * k))
        for who, (rows, height) in enumerate(views): readings += readings_of(rows, height, who, p['page'])
    form = {f: {N.norm(r['v']) for r in readings if r['field'] == f and r['how'] == 'form'} for f in ('sender_org', 'sender_department')}
    other = dict(sender_org='sender_department', sender_department='sender_org')                                  # a letterhead line taken for the wrong one of the two
    readings = [r for r in readings if not (r['how'] == 'letterhead' and r['field'] in other and N.norm(r['v']) in form[other[r['field']]])]
    R = dict(fields={f: decide(f, [r for r in readings if r['field'] == f], bool(second)) for f in FIELDS}, page_warnings=Q.warnings_for(pages, second))
    if not any(r['field'] == 'name' for r in readings): R['fields']['name'] = dict(value=None, doubts=['no patient named'], confidence='medium', page=None)
    R['fields']['priority'] = priority_of(pages, second, pdf) if pdf else dict(value=None, doubts=['page picture not given'], confidence='review', page=None)
    poor = {w['page'] for w in R['page_warnings']}
    for g in R['fields'].values():
        if g.get('page') in poor and 'the page was poorly read' not in g['doubts']: g['doubts'] = g['doubts'] + ['the page was poorly read']; g['confidence'] = 'review'
    return R


# ---------------------------------------------------------------- scoring
TYPES = ('sender_org', 'sender_department', 'sender_fax', 'sender_phone', 'sent_date', 'pages_declared', 'recipient_org', 'recipient_fax', 'subject', 'patient_name_on_cover', 'priority')


def score(R, facts, C, wrong, where):
    F = {f['type']: f for f in facts}
    def add(k, ok, marked, detail=None):
        C[k].update(n=1, ok=bool(ok), silent=not ok and not marked)
        if not ok: wrong.append((k, where, detail, 'marked' if marked else 'SILENT'))
    for t in TYPES:
        g = R['fields']['name' if t == 'patient_name_on_cover' else t]; v = g['value']
        if t not in F:
            if t == 'patient_name_on_cover': add('no patient named: none invented', v is None, g['confidence'] == 'review', v)
            continue
        f = F[t]; want = f['iso'] if t == 'sent_date' else f['printed']
        if t in ('sender_phone', 'sender_fax', 'recipient_fax'): want = phone_of(want) or want
        ok = v is not None and N.norm(v) == N.norm(want)
        add(t, ok, g['confidence'] == 'review' or v is None, (want, v))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], default='dev'); ap.add_argument('--readers', type=int, choices=[1, 2], default=1); ap.add_argument('--show', type=int, default=0); a = ap.parse_args()
    C = collections.defaultdict(collections.Counter); per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); wrong = []; out = []; cache = {}; n = 0; kind = 'mixed' if a.set.startswith('mixed') else 'pure'
    for name, d, layout, pages, facts in N.documents(a.set, 'cover_sheet'):
        if a.readers == 2 and name not in cache: cache = {name: N.second_reader(a.set, name)}
        R = parse_document(pages, cache.get(name), os.path.join(G.B, kind, name + '.fax.pdf')); out.append(dict(bundle=name, doc_id=d, layout=layout, pages=[p['page'] for p in pages], document=R)); n += 1
        score(R, facts, C, wrong, (name, pages[0]['page'])); score(R, facts, per[layout], [], None)
    tag = a.set + ('_2readers' if a.readers == 2 else '')
    os.makedirs(G.OUT, exist_ok=True); json.dump(out, open(os.path.join(G.OUT, f'cover_{tag}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump({k: dict(v) for k, v in C.items()}, open(os.path.join(G.OUT, f'cover_{tag}_score.json'), 'w', encoding='utf-8'), indent=1)
    lays = sorted(per); keys = list(C); pct = lambda ok, t: f'{100 * ok / t:.1f}%' if t else '-'
    print(f'{a.set}, {a.readers} reader(s): {n} fax cover sheets\n{"what":34s}{"in answer key":>14s}{"correct":>9s}{"wrong, no warning":>19s}' + ''.join(f'{l:>8s}' for l in lays))
    for k in keys:
        c = C[k]; print(f'{k:34s}{c["n"]:14d}{pct(c["ok"], c["n"]):>9s}{c["silent"]:19d}' + ''.join(f'{pct(per[l][k]["ok"], per[l][k]["n"]):>8s}' for l in lays))
    main_keys = [k for k in keys if ':' not in k]
    tot = lambda T: pct(sum(T[k]['ok'] for k in main_keys), sum(T[k]['n'] for k in main_keys))
    print(f'{"ALL CHECKS":34s}{sum(C[k]["n"] for k in main_keys):14d}{tot(C):>9s}{sum(C[k]["silent"] for k in main_keys):19d}' + ''.join(f'{tot(per[l]):>8s}' for l in lays))
    items = [g for r in out for g in r['document']['fields'].values()]
    print(f'  fields sent to review: {sum(g["confidence"] == "review" for g in items)} of {len(items)}')
    if a.show:
        seen = collections.Counter(); print('\nmistake counts:', dict(collections.Counter(w[0] for w in wrong)))
        for w in wrong:
            if seen[w[0]] < a.show: seen[w[0]] += 1; print('  ', w)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
