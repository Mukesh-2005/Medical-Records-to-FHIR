"""Page-level warning: "this page was poorly read". A page the OCR could not read must not pass through looking merely empty.
Run:   python tools/stage2_readquality.py --set dev|mixed-dev|mixed-check|heldout

The rule uses only what the OCR readers say about themselves, never the answer key:
  two readers  warn when the second reader's own average confidence for the page is below 0.90
  one reader   weaker screen: warn when fewer than 70% of the words were read with confidence; it misses many bad pages, so handwritten pages need the second reader
The thresholds were chosen on layouts 1 and 2. The answer key is used ONLY in main(), to measure how often the warning is right."""
import json, os, re, sys, collections, difflib, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage2_lab as G

SECOND_FLOOR = 0.90        # second reader's mean line score
WORD_SURE = 70             # first reader: a word at or above this confidence counts as read
ONE_READER_FLOOR = 0.70    # first reader: share of such words


def sure_share(page):
    words = [w for w in page['words'] if re.search('[A-Za-z0-9]', w[5])]
    return sum(w[4] >= WORD_SURE for w in words) / len(words) if words else 0.0


def page_warning(page, second=None):
    """page = first reader's page record; second = the second reader's record of the same page, or None. Returns None, or why a person should read the page."""
    if second is not None:
        s = second['mean_score']
        if s < SECOND_FLOOR: return dict(page=page['page'], level='poorly read', readers=2, score=s, why=f'the second reader scored this page {s:.2f} (warning below {SECOND_FLOOR:.2f}): text is probably missing or wrong')
        return None
    share = sure_share(page)
    if share < ONE_READER_FLOOR: return dict(page=page['page'], level='possibly poorly read', readers=1, score=round(share, 2), why=f'only {share:.0%} of the words were read with confidence: run the second reader or read the page')
    return None


def warnings_for(pages, second=None):
    return [w for p in pages for w in [page_warning(p, second.get(p['page']) if second else None)] if w]


# ---------------------------------------------------------------- measurement (uses the answer key)
squash = lambda s: re.sub('[^a-z0-9]', '', s.lower())


def found(w, text):
    if w in text: return True
    if len(w) < 5: return False
    sm = difflib.SequenceMatcher(None, text, w, autojunk=False); m = sm.find_longest_match(0, len(text), 0, len(w))
    if m.size < 3: return False
    s = max(m.a - m.b, 0)
    return difflib.SequenceMatcher(None, text[s:s + len(w)], w, autojunk=False).ratio() >= 0.85


def second_pages_of(name, kind):
    path = os.path.join(G.ROOT, 'stage1_out', 'rapid_cache' if kind == 'mixed' else 'rapid_pages', name + '.rapid.json')
    return {p['page']: p for p in json.load(open(path, encoding='utf-8'))['pages']} if os.path.exists(path) else {}


def pages_of(split):
    """(bundle, page entry of the key, first reader record, second reader record or None, printed values on that page)."""
    M = json.load(open(os.path.join(G.B, 'manifest.json'), encoding='utf-8')); R = M['rounds']['3']
    if split == 'mixed-dev': names = [n for r in ('1', '2') for n in M['rounds'][r]['test_mixed']]
    elif split == 'mixed-check': names = R['test_mixed']
    else: names = R['train_pure' if split == 'dev' else 'test_pure']
    kind = 'mixed' if split.startswith('mixed') else 'pure'
    for name in names:
        T = json.load(open(os.path.join(G.B, kind, name + '.truth.json'), encoding='utf-8')); O = {p['page']: p for p in json.load(open(os.path.join(G.OCRC, name + '.ocr.json'), encoding='utf-8'))['pages']}
        Q = second_pages_of(name, kind); values = collections.defaultdict(list)
        for f in T['facts']:
            w = squash(str(f.get('printed', '')))
            if len(w) >= 3: values[f.get('bundle_page')].append(w)
        for p in T['pages']:
            b = p['bundle_page']
            if p['role'] != 'content' or len(values[b]) < 4 or (split == 'mixed-dev' and p['layout'] == 'L3'): continue
            yield name, p, O[b], Q.get(b), values[b]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout', 'mixed-dev', 'mixed-check'], required=True); a = ap.parse_args()
    C = {1: collections.Counter(), 2: collections.Counter()}; types = collections.defaultdict(collections.Counter); queue = []
    for name, p, first, second, values in pages_of(a.set):
        texts = [squash(first['text'])] + ([squash(second['text'])] if second else [])
        for n in (1, 2):
            if n == 2 and not second: continue
            share = sum(any(found(w, t) for t in texts[:n]) for w in values) / len(values)
            how = 'badly' if share < 0.5 else 'partly' if share < 0.8 else 'well'
            warn = page_warning(first, second if n == 2 else None)
            C[n][how] += 1; C[n][how + ' warned'] += bool(warn)
            if n == (2 if second else 1):
                types[p['doc_type']].update(pages=1, warned=bool(warn), badly=how == 'badly', caught=how == 'badly' and bool(warn))
                if warn: queue.append(dict(bundle=name, doc_type=p['doc_type'], layout=p['layout'], found_share=round(share, 2), **warn))
    os.makedirs(G.OUT, exist_ok=True); json.dump(queue, open(os.path.join(G.OUT, f'page_warnings_{a.set}.json'), 'w', encoding='utf-8'), indent=1)
    print(f'{a.set}: how well each page was read = share of the answer key\'s values that can be found on it (badly < 50%, partly 50-80%)')
    for n in (1, 2):
        c = C[n]
        if not sum(c[k] for k in ('badly', 'partly', 'well')): continue
        print(f'  {n} reader(s): ' + ' | '.join(f'{k} read pages warned {c[k + " warned"]}/{c[k]}' for k in ('badly', 'partly', 'well')))
    print('  by document type (with the second reader where it has been run):')
    for t in sorted(types): c = types[t]; print(f'    {t:20s} pages {c["pages"]:4d}  warned {c["warned"]:3d}  badly read {c["badly"]:3d}, of them warned {c["caught"]:3d}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
