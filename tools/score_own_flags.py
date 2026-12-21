"""Step 2.7c pass mark A scoring (tools/score_own_flags.py): the owner's 13 test bundles (round 3 test_mixed = the sources of own_clean), clean text layer or fax OCR.
Reader and Stages 3, 4, 7 on the bundle's own pages (Stage 1 skipped); matched to the truth by bundle page, printed value and name start.
    python tools/score_own_flags.py clean|fax [first last] [train]   prints counts; writes details to $SCORE_WORK/own_<version>_<first>_<last>.json
"train" takes the round-3 training bundles instead. Phase 3 item 4: the CHECK lines count what the flag/value/range check catches among the facts that
would be accepted without it, and what it raises when everything was read right (a false alarm).
Phase 3 item 5: the SCAN lines are its pass lines (accepted facts with a wrongly read flag or limit, flag precision, H/L swaps, share moved);
$SCORE_WORK/scan_<version>_<set>.json keeps one record per fact (confidences and right/wrong) for setting the line on the training bundles.
The truth's own limits are in the conventional unit while a page may print the SI range: limits are scored against the PRINTED range text."""
import collections, json, os, sys, tempfile
sys.path[:0] = ['src', 'tools']
import pymupdf, s1_segment, s3_extract as S3, s4_code as S4, s7_review as S7
SP = os.environ.get('SCORE_WORK', os.path.join(tempfile.gettempdir(), 'score_own_flags'))        # OCR text of the fax pages and the detail files
os.makedirs(SP, exist_ok=True)
DUMP = []                   # item 5: one record per lab fact with a truth row
LOG = []                    # per lab fact read: (bundle, page, page OCR confidence, status, how it matched, wrong: flag or limit wrongly read, or no truth row)
M = json.load(open('bundles/manifest.json', encoding='utf-8'))['rounds']['3']
TRAIN = 'train' in sys.argv
BUNDLES, FOLDER = (M['train_pure'], 'bundles/pure') if TRAIN else (M['test_mixed'], 'bundles/mixed')


def squash(s):
    return (s or '').replace(' ', '')


import re
def expected(g):
    """(low, high) as the PAGE prints them: the truth's ref_low/ref_high are in the conventional unit, a page may print the SI range."""
    t = (g['ref_printed'] or '').strip()
    m = re.fullmatch(r'([<>]=?|[≤≥])\s*(\d+(?:\.\d+)?)', t)
    if m:
        return (float(m[2]), None) if m[1][0] in '>≥' else (None, float(m[2]))
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)', t)
    return (float(m[1]), float(m[2])) if m else (None, None)


def num(v):
    return None if v in (None, '') else float(v)


def run_bundle(name, version):
    pdf = f'{FOLDER}/{name}.{version}.pdf'
    if version == 'clean':
        with pymupdf.open(pdf) as d:
            fake = [dict(page=i + 1, words=[], text='', source='ocr') for i in range(len(d))]
        recs = S3.read_for_extract(pdf, fake, {p['page']: ('D1', 'in document') for p in fake}, text='layer')
        conf = {}
    else:
        work = f'{SP}/own_fax/{name}'
        os.makedirs(work, exist_ok=True)
        ocr = s1_segment.read_pages(pdf, work)
        recs = S3.read_for_extract(pdf, ocr, {o['page']: ('D1', 'in document') for o in ocr})
        conf = {o['page']: o['mean_conf'] for o in ocr if o['source'] == 'ocr'}
    facts, rejected = S3.check_quotes('p', S3.run('p', recs, []), recs)
    S4.run(facts)
    S7.triage('p', facts, recs, recs)
    return [f for f in facts if f.kind == 'lab'], len(rejected), conf


def scan_record(name, f, got, want, main):
    would = not [r for r in f.review_reasons if r != S7.SCAN_DOUBT]                # accepted without item 5
    DUMP.append(dict(bundle=name, main=main, would=would, accepted=f.status == 'accepted',
                     wrong_flag=got['flag'] is not None and got['flag'] != want['flag'],
                     wrong_limit=any(got[k] is not None and got[k] != want[k] for k in ('low', 'high')),
                     flag=got['flag'], want_flag=want['flag'], low=got['low'], high=got['high'], lone=not any(c.isalnum() for c in f.value.get('flag_printed') or 'x'),
                     flag_conf=f.value.get('flag_confidence'), limit_conf=f.value.get('limit_confidence')))


def scan_lines(rows):
    """Item 5's pass lines over the records given."""
    before, after = [r for r in rows if r['would']], [r for r in rows if r['accepted']]
    wrong = lambda rs: sum(r['wrong_flag'] or r['wrong_limit'] for r in rs)
    has = [r for r in before if r['flag'] or r['low'] is not None or r['high'] is not None]
    flags = [r for r in after if r['flag']]
    moved = sum(not r['accepted'] for r in has)
    share = lambda a, b: f'{a}/{b} ({100 * a / b:.1f}%)' if b else f'{a}/0'
    return {'accepted with a wrongly read flag or limit, without item 5': share(wrong(before), len(before)),
            'accepted with a wrongly read flag or limit': share(wrong(after), len(after)),
            'flag precision among accepted': share(sum(r['flag'] == r['want_flag'] for r in flags), len(flags)),
            'accepted H/L swaps': sum({r['flag'], r['want_flag']} == {'H', 'L'} for r in flags),
            'facts with a flag or limit moved to review': share(moved, len(has))}


def check_tally(C, f, got=None, want=None):
    """Item 4, for one lab fact. got/want None: no truth row of that name and value."""
    fired = S7.FLAG_DISAGREES in f.review_reasons
    before = not [r for r in f.review_reasons if r not in (S7.FLAG_DISAGREES, S7.SCAN_DOUBT)]          # would be accepted without items 4 and 5
    if not before:
        C['CHECK fired on a fact already in review'] += fired
        return
    C['CHECK accepted before'] += 1
    C['CHECK accepted before, with a flag and both limits'] += all(f.value.get(k) for k in ('flag', 'ref_low', 'ref_high'))
    C['CHECK moved to review'] += fired
    if got is None:
        C['CHECK moved: no truth row of that name and value (value misread, or not in the truth)'] += fired
        return
    wrong = any(got[k] is not None and got[k] != want[k] for k in ('flag', 'low', 'high'))
    lost = any(got[k] is None and want[k] is not None for k in ('flag', 'low', 'high'))
    C['CHECK accepted before with a wrongly read flag or limit'] += wrong
    C['CHECK ... of them caught'] += wrong and fired
    C['CHECK moved: all read right (FALSE ALARM)'] += fired and not wrong and not lost
    C['CHECK moved: a printed flag or limit was lost'] += fired and not wrong and lost


def score(name, version, C, misses):
    t = json.load(open(f'{FOLDER}/{name}.truth.json', encoding='utf-8'))
    facts, rejected, conf = run_bundle(name, version)
    C['rejected quotes'] += rejected
    used = set()
    for g in (x for x in t['facts'] if x['type'] == 'lab_result'):
        C['truth rows'] += 1
        lo, hi_ = expected(g)
        w = dict(flag=g['flag'] or None, low=lo, high=hi_, text=squash(g['ref_printed']) or None)
        C['printed flags'] += w['flag'] is not None
        C['printed low'] += w['low'] is not None; C['printed high'] += w['high'] is not None; C['printed text'] += w['text'] is not None
        i = next((i for i, f in enumerate(facts) if i not in used and f.page == g['bundle_page'] and f.value['value'] == str(g['value_printed'])
                  and f.value['name'][:4].lower() == g['printed_name'][:4].lower()), None)
        if i is None:
            continue
        used.add(i); f = facts[i]; v = f.value
        C['rows read'] += 1
        got = dict(flag=v.get('flag'), low=num(v.get('ref_low')), high=num(v.get('ref_high')), text=squash(v.get('ref_printed')) or None)
        wrong = []
        for k in ('flag', 'low', 'high', 'text'):
            C[k, 'on rows read: printed'] += w[k] is not None
            C[k, 'found'] += w[k] is not None and w[k] == got[k]
            C[k, 'read'] += got[k] is not None
            C[k, 'right'] += got[k] is not None and got[k] == w[k]
            if got[k] != w[k]:
                wrong.append(k)
                misses[k].append((name, version, g['printed_name'], w[k], got[k], v.get('flag_printed'), f.status))
        if w['flag'] in ('H', 'L') and got['flag'] in ('H', 'L') and w['flag'] != got['flag']:
            C['H/L swaps'] += 1
        if w['flag'] is None and got['flag'] is not None:
            C['flags invented'] += 1
        C['accepted'] += f.status == 'accepted'
        check_tally(C, f, got, w)
        scan_record(name, f, got, w, True)
        LOG.append((name, f.page, conf.get(f.page), f.status, 'matched', any(got[k] is not None and got[k] != w[k] for k in ('flag', 'low', 'high'))))
        if f.status == 'accepted':
            C['accepted with a wrong flag/limit'] += any(k in wrong for k in ('flag', 'low', 'high'))
            C['accepted with a WRONGLY READ flag or limit'] += any(got[k] is not None and got[k] != w[k] for k in ('flag', 'low', 'high'))
            C['accepted with a printed flag or limit missed'] += any(got[k] is None and w[k] is not None for k in ('flag', 'low', 'high'))
            C['accepted with a wrong ref text'] += 'text' in wrong
    rest = [f for i, f in enumerate(facts) if i not in used]
    C['read but not in truth'] += len(rest)
    # second pass: the same row printed on another page of the bundle (a repeated or duplicated page): the truth row of the same name and value
    truth_rows = [x for x in t['facts'] if x['type'] == 'lab_result']
    for f in rest:
        v = f.value
        got = dict(flag=v.get('flag'), low=num(v.get('ref_low')), high=num(v.get('ref_high')), text=squash(v.get('ref_printed')) or None)
        cands = [x for x in truth_rows if str(x['value_printed']) == v['value'] and x['printed_name'][:4].lower() == v['name'][:4].lower()]
        def agree(x):                                   # the same name and value can occur in several layouts: take the truth row it agrees with best
            lo, hi_ = expected(x)
            return sum(got[k] == w2 for k, w2 in (('flag', x['flag'] or None), ('low', lo), ('high', hi_)))
        g = max(cands, key=agree) if cands else None
        if g is None:
            LOG.append((name, f.page, conf.get(f.page), f.status, 'no truth row', True))
            check_tally(C, f)
            C['rows with no truth row of that name and value'] += 1
            C['... of them with a flag or limit read'] += any(got[k] is not None for k in ('flag', 'low', 'high'))
            C['... accepted, with a flag or limit read'] += f.status == 'accepted' and any(got[k] is not None for k in ('flag', 'low', 'high'))
            if any(got[k] is not None for k in ('flag', 'low', 'high')):
                misses['no truth row, flag or limit read'].append((name, version, v['name'][:30], v['value'], v.get('flag'), v.get('ref_printed'), f.status, f.source_text[-50:], f.page))
            continue
        lo, hi_ = expected(g)
        w = dict(flag=g['flag'] or None, low=lo, high=hi_, text=squash(g['ref_printed']) or None)
        C['repeated rows (same name and value elsewhere)'] += 1
        check_tally(C, f, got, w)
        scan_record(name, f, got, w, False)
        LOG.append((name, f.page, conf.get(f.page), f.status, 'repeat', any(got[k] is not None and got[k] != w[k] for k in ('flag', 'low', 'high'))))
        if any(got[k] is not None and got[k] != w[k] for k in ('flag', 'low', 'high')):
            misses['repeat wrongly read'].append((name, version, v['name'][:30], v['value'], w, got, f.status, f.source_text[-50:], f.page))
        for k in ('flag', 'low', 'high', 'text'):
            C[k, 'repeat: printed'] += w[k] is not None; C[k, 'repeat: found'] += w[k] is not None and w[k] == got[k]
            C[k, 'repeat: read'] += got[k] is not None; C[k, 'repeat: right'] += got[k] is not None and got[k] == w[k]
        if f.status == 'accepted':
            C['repeat: accepted'] += 1
            C['repeat: accepted with a WRONGLY READ flag or limit'] += any(got[k] is not None and got[k] != w[k] for k in ('flag', 'low', 'high'))
    unread = [g for g in t['facts'] if g['type'] == 'lab_result' and not any(f.page == g['bundle_page'] and f.value['value'] == str(g['value_printed']) for f in facts)]
    C['truth rows not read'] += len(unread)
    C['truth rows not read, with a printed flag'] += sum(bool(g['flag']) for g in unread)
    for g in unread:
        misses['not read'].append((name, version, g['printed_name'], g['value_printed'], g['printed_unit'], g['flag'], g['ref_printed']))


def main():
    version = sys.argv[1]
    lo, hi = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 and sys.argv[2].isdigit() else (1, len(BUNDLES))
    C, misses = collections.Counter(), collections.defaultdict(list)
    for n, name in enumerate(BUNDLES, 1):
        if lo <= n <= hi:
            score(name, version, C, misses)
            print(n, name, 'done', flush=True)
    out = f'{SP}/own_{version}_{lo}_{hi}.json'
    json.dump(dict(counts={str(k): v for k, v in C.items()}, misses={k: v[:400] for k, v in misses.items()}, log=LOG), open(out, 'w'))
    print(json.dumps({str(k): v for k, v in sorted(C.items(), key=str)}))
    json.dump(DUMP, open(f"{SP}/scan_{version}_{'train' if TRAIN else 'test'}.json", 'w'))
    print('SCAN first copy of a row (as the 2.7c figures):', json.dumps(scan_lines([r for r in DUMP if r['main']])))
    print('SCAN with repeated rows:', json.dumps(scan_lines(DUMP)))


if __name__ == '__main__':
    main()
