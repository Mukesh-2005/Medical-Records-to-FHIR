"""Stage 1, steps 0-2:  (0) PDF -> per-page data   (1) blank-page detection   (2) duplicate detection.
Page classification and boundary detection come LATER (not in this file).

Run:  python stage1_pages.py [bundle_tag]        e.g. 001
Writes to <repository>/stage1_out/ :
   pages_clean.json, pages_fax.json   per-page records (what every later step reads)
   pages/clean_pNN.png                100-dpi page images
   step_report.json                   metrics, thresholds, stress tests, errors
Flags only - nothing is ever deleted (blank / duplicate pages stay in the list with a flag).
"""
import os
import json, os, re, sys, hashlib, difflib, collections, itertools
import numpy as np
import pymupdf
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLES = os.path.join(ROOT, 'rendered', 'bundles')
OUT = os.path.join(ROOT, 'stage1_out')
DPI = 150
BLOCK = 16                  # blank detection works on 16x16-pixel blocks
DARK_DROP = 45              # a pixel is "ink" if it is this much darker than the local page background
BLOCK_MIN_INK = 18          # a block counts as "inked" only with >=18 of its 256 pixels dark (a speck has <=9)
BLANK_INKED_BLOCKS = 0.01   # image-blank below this fraction of inked blocks. Measured: blanks <=0.0021, content >=0.099 (a 47x gap), so anything in between works
LEFT_BLANK_PHRASE = re.compile(r'this\s+page.{0,40}?blank', re.I | re.S)   # loose on purpose: OCR garbles it ('imentionalty iet blank')
OCR_NOISE_CONF = 60   # OCR text with mean confidence below this is treated as noise (OCR invents text on noisy blank pages)

# ------------------------------------------------------------------ step 0: PDF -> page data
OCR_FIX = str.maketrans({'l': '1', 'I': '1', '|': '1', 'O': '0', 'o': '0', 'S': '5', 'B': '8'})
MARK1 = re.compile(r'Page\s+([0-9lIO|oSB]{1,3})\s+[o0]f\s+([0-9lIO|oSB]{1,3})', re.I)
MARK2 = re.compile(r'P\.\s*([0-9lIO|]{1,3})\s*/\s*([0-9lIO|]{1,3})')


def parse_markers(text):
    """'Page 2 of 3' / fax 'P.1/3'. Tolerates OCR confusions (l, I, | -> 1; O -> 0): the 'Page l of 4' pitfall."""
    out = []
    for rx, kind in ((MARK1, 'page_x_of_y'), (MARK2, 'fax_strip')):
        for m in rx.finditer(text):
            try:
                x, y = int(m.group(1).translate(OCR_FIX)), int(m.group(2).translate(OCR_FIX))
            except ValueError:
                continue
            if 1 <= x <= y <= 99: out.append(dict(kind=kind, x=x, y=y, raw=m.group(0)))
    return out


def gray_array(page, dpi=DPI):
    pm = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width)


def ink_features(a):
    """Share of 16x16 blocks that hold real ink, measured against the LOCAL page background (so scan-line
    streaks, gutter shadows and a few fax speckles do not count as content)."""
    a = a.astype(np.float32)
    rb = np.percentile(a, 80, axis=1)[:, None]          # per-row background (handles scan-line streaks)
    cb = np.percentile(a, 80, axis=0)[None, :]          # per-column background (handles the gutter shadow)
    bg = np.minimum(rb, cb)
    dark = (bg - a) > DARK_DROP
    h, w = dark.shape; h -= h % BLOCK; w -= w % BLOCK
    blocks = dark[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).sum(axis=(1, 3))
    return dict(inked_block_ratio=float((blocks >= BLOCK_MIN_INK).mean()), dark_pixel_ratio=float(dark.mean()))


def extract_pages(pdf_path, tag, save_images=False):
    doc = pymupdf.open(pdf_path)
    recs = []
    for i, page in enumerate(doc, 1):
        W, H = page.rect.width, page.rect.height
        text = page.get_text()
        blocks = [b for b in page.get_text('blocks') if b[6] == 0]
        sizes = [s['size'] for b in page.get_text('dict')['blocks'] if b.get('type') == 0 for l in b['lines'] for s in l['spans']]
        a = gray_array(page)
        rec = dict(page=i, text_source='text_layer' if len(text.strip()) else 'none', text=text, n_chars=len(text.strip()),
                   n_words=len(text.split()), n_text_blocks=len(blocks), n_images=len(page.get_images()),
                   font_size_mean=round(float(np.mean(sizes)), 2) if sizes else None, font_size_max=max(sizes) if sizes else None,
                   header_text=' '.join(b[4].strip() for b in blocks if b[1] < 0.13 * H),
                   footer_text=' '.join(b[4].strip() for b in blocks if b[3] > 0.90 * H),
                   page_markers=parse_markers(text), **ink_features(a))
        if save_images:
            img = Image.fromarray(a).resize((int(W * 100 / 72), int(H * 100 / 72)))
            p = os.path.join(OUT, 'pages', f'{tag}_p{i:02d}.png'); img.save(p); rec['image_path'] = p
        recs.append(rec); recs[-1]['_gray'] = a
    return recs


# ------------------------------------------------------------------ step 1: blank pages
def packet_chrome(recs):
    """T1 (Phase 4 item 2, CHANGE6_T1): the lines this packet prints on at least 80% of its pages (a running header or footer; needs 5 pages), or none when the switch is off."""
    sys.path.insert(0, os.path.join(ROOT, 'src'))
    from extractor import switches
    if not switches.on('t1'):
        return set()
    import identity
    return identity.chrome_lines([r['text'] for r in recs])


def detect_blank(rec, chrome=()):
    net = LEFT_BLANK_PHRASE.sub('', rec['text']).strip() if rec['text_source'] in ('text_layer', 'ocr') else None
    if net is not None and chrome:                  # T1: the text of the repeated lines is not the page's own text; the image test is untouched
        sys.path.insert(0, os.path.join(ROOT, 'src'))
        import identity
        net = identity.strip_chrome(net, chrome).strip()
    by_image = rec['inked_block_ratio'] < BLANK_INKED_BLOCKS
    by_text = None if net is None else (len(net) < 10 or (rec.get('ocr_mean_conf') is not None and rec['ocr_mean_conf'] < OCR_NOISE_CONF))
    # conservative: never throw content away. Blank only if the image says so AND (no text layer, or the text agrees).
    blank = by_image and (by_text is None or by_text)
    disagree = (by_text is not None) and (by_image != by_text)
    return dict(is_blank=bool(blank), blank_by_image=bool(by_image), blank_by_text=by_text,
                blank_signals_disagree=bool(disagree), blank_confidence=0.5 if disagree else 0.99)


# ------------------------------------------------------------------ step 2: duplicates
def norm_text(t):
    return re.sub(r'[^a-z0-9 ]', '', re.sub(r'\s+', ' ', t.lower())).strip()


def number_tokens(t):
    """Tokens containing digits (dates, phone/fax numbers, IDs, page counts). A true duplicate has the SAME ones."""
    return sorted(w for w in norm_text(t).split() if any(c.isdigit() for c in w))


_DCT = None


def phash(a):
    """64-bit perceptual hash: 32x32 greyscale -> DCT -> top-left 8x8 vs median."""
    global _DCT
    img = Image.fromarray(a).resize((32, 32), Image.LANCZOS)
    x = np.asarray(img, np.float64)
    if _DCT is None:
        n = 32; k = np.arange(n)[:, None]; i = np.arange(n)[None, :]
        _DCT = np.cos(np.pi * (2 * i + 1) * k / (2 * n)); _DCT[0] *= 1 / np.sqrt(2)
    d = (_DCT @ x @ _DCT.T)[:8, :8]
    bits = (d > np.median(d.flatten()[1:])).flatten()
    return int(''.join('1' if b else '0' for b in bits), 2)


def ham(a, b): return bin(a ^ b).count('1')


def small_blurred(a, size=(160, 207)):
    return np.asarray(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)).resize(size, Image.LANCZOS), np.float32)


def ncc(x, y):
    x = x - x.mean(); y = y - y.mean()
    d = np.sqrt((x * x).sum() * (y * y).sum()); return float((x * y).sum() / d) if d else 0.0


def best_ncc(x, y, shift=4):
    best = -1
    for dy in range(-shift, shift + 1, 2):
        for dx in range(-shift, shift + 1, 2):
            ys = slice(max(0, dy), y.shape[0] + min(0, dy)); yd = slice(max(0, -dy), y.shape[0] + min(0, -dy))
            xs = slice(max(0, dx), y.shape[1] + min(0, dx)); xd = slice(max(0, -dx), y.shape[1] + min(0, -dx))
            best = max(best, ncc(x[ys, xs], y[yd, xd]))
    return best


def duplicate_pairs(recs, use_text=True):
    """All candidate pairs among NON-blank pages (blanks are identical to each other and must not be called duplicates)."""
    live = [r for r in recs if not r['is_blank']]
    for r in live:
        if r['page'] not in _cache:
            _cache[r['page']] = dict(ph=phash(r['_gray']), sb=small_blurred(r['_gray']))
    pairs = []
    for p, q in itertools.combinations(live, 2):
        d = dict(a=p['page'], b=q['page'])
        cp, cq = _cache[p['page']], _cache[q['page']]
        d['phash_dist'] = ham(cp['ph'], cq['ph'])
        d['ncc'] = round(best_ncc(cp['sb'], cq['sb']), 4)
        if use_text and p['text_source'] in ('text_layer', 'ocr') and q['text_source'] in ('text_layer', 'ocr'):
            na, nb = norm_text(p['text']), norm_text(q['text'])
            d['text_exact'] = hashlib.md5(na.encode()).hexdigest() == hashlib.md5(nb.encode()).hexdigest()
            d['text_ratio'] = round(difflib.SequenceMatcher(None, na, nb, autojunk=False).ratio(), 4) if len(na) > 30 and len(nb) > 30 else None
            d['numbers_equal'] = number_tokens(p['text']) == number_tokens(q['text'])
        pairs.append(d)
    return pairs


_cache = {}
RULES = {   # each rule = (name, function(pair) -> bool or None when it cannot be applied)
    'A text-exact-hash':                lambda d: d.get('text_exact'),
    'B text-fuzzy>=0.90 (no check)':    lambda d: None if d.get('text_ratio') is None else d['text_ratio'] >= 0.90,
    'C text-fuzzy>=0.90 + same numbers': lambda d: None if d.get('text_ratio') is None else (d['text_ratio'] >= 0.90 and d['numbers_equal']),
    'D pHash<=10 (image only)':         lambda d: d['phash_dist'] <= 10,
    'E pHash<=10 + NCC>=0.97':          lambda d: d['phash_dist'] <= 10 and d['ncc'] >= 0.97,
}


def prf(found, truth):
    tp = len(found & truth); fp = len(found - truth); fn = len(truth - found)
    p = tp / (tp + fp) if tp + fp else 1.0; r = tp / (tp + fn) if tp + fn else 1.0
    return dict(tp=tp, fp=fp, fn=fn, precision=round(p, 3), recall=round(r, 3), f1=round(2 * p * r / (p + r), 3) if p + r else 0.0)


# ------------------------------------------------------------------ stress tests (the pitfalls)
def stress_tests(clean_recs):
    res = {}
    # (1) faint content must not be called blank
    src = next(r for r in clean_recs if r['page'] == 14)['_gray'].astype(np.float32)        # lab report page 1
    rows = []
    for f in (1.0, 0.6, 0.4, 0.25, 0.18, 0.12, 0.08, 0.04):
        faded = np.clip(255 - (255 - src) * f, 0, 255).astype(np.uint8)
        fe = ink_features(faded); rows.append(dict(contrast=f, inked_block_ratio=round(fe['inked_block_ratio'], 4), called_blank=fe['inked_block_ratio'] < BLANK_INKED_BLOCKS))
    res['faint_content_page'] = rows
    # (2) blank page + growing scanner noise must not look like content
    rng = np.random.default_rng(0); rows = []
    for sd in (5, 11, 20, 30, 40, 60):
        a = np.clip(255 + rng.normal(0, sd, (1650, 1275)), 0, 255).astype(np.uint8)
        fe = ink_features(a); rows.append(dict(noise_sd=sd, inked_block_ratio=round(fe['inked_block_ratio'], 4), called_blank=fe['inked_block_ratio'] < BLANK_INKED_BLOCKS))
    res['blank_page_with_noise'] = rows
    # (3) OCR-corrupted page markers
    tests = ['Page l of 4', 'Page I of 4', 'Page | of 4', 'Page 1 of 4', 'Page 2 of 2', 'P.1/3', 'Page lO of 12', 'page 0f 4', 'Page 3 of']
    res['page_marker_parsing'] = {t: parse_markers(t) and [(m['x'], m['y']) for m in parse_markers(t)] for t in tests}
    return res


# ------------------------------------------------------------------ main
def main(tag='001'):
    os.makedirs(os.path.join(OUT, 'pages'), exist_ok=True)
    truth = json.load(open(os.path.join(BUNDLES, f'bundle_{tag}.truth.json'), encoding='utf-8'))
    T = {r['bundle_page']: r for r in truth['pages']}
    report = dict(bundle=tag, total_pages=truth['total_pages'], thresholds=dict(dark_drop=DARK_DROP, block_min_ink=BLOCK_MIN_INK, blank_inked_blocks=BLANK_INKED_BLOCKS))
    truth_blank = {p for p, r in T.items() if r['role'] == 'blank'}
    truth_dups = {tuple(sorted((p, r['duplicate_of']))) for p, r in T.items() if r['role'] == 'duplicate'}
    report['truth'] = dict(blank_pages=sorted(truth_blank), duplicate_pairs=sorted(truth_dups))
    all_recs = {}
    for kind in ('clean', 'fax'):
        recs = extract_pages(os.path.join(BUNDLES, f'bundle_{tag}_{kind}.pdf'), kind, save_images=(kind == 'clean'))
        for r in recs: r.update(detect_blank(r))
        all_recs[kind] = recs
        found = {r['page'] for r in recs if r['is_blank']}
        ratios = sorted((round(r['inked_block_ratio'], 5), r['page'], r['page'] in truth_blank) for r in recs)
        report[f'blank_{kind}'] = dict(**prf(found, truth_blank), detected=sorted(found),
                                       disagreements=[r['page'] for r in recs if r['blank_signals_disagree']],
                                       max_blank_ratio=max(x[0] for x in ratios if x[2]), min_content_ratio=min(x[0] for x in ratios if not x[2]))
    # duplicates: clean uses text + image rules, fax can only use image rules
    for kind in ('clean', 'fax'):
        _cache.clear()
        recs = all_recs[kind]
        pairs = duplicate_pairs(recs, use_text=(kind == 'clean'))
        out = {}
        for name, fn in RULES.items():
            vals = [(d, fn(d)) for d in pairs]
            if all(v is None for _, v in vals): continue
            found = {tuple(sorted((d['a'], d['b']))) for d, v in vals if v}
            out[name] = dict(**prf(found, truth_dups), found=sorted(found))
        report[f'duplicates_{kind}'] = out
        # the cover-sheet trap: how similar are DIFFERENT covers to each other?
        cov = [p for p, r in T.items() if r['doc_type'] == 'cover_sheet' and r['role'] != 'blank']
        report[f'cover_sheet_similarity_{kind}'] = sorted(
            [dict(pair=[d['a'], d['b']], phash=d['phash_dist'], ncc=d['ncc'], text_ratio=d.get('text_ratio'), numbers_equal=d.get('numbers_equal'),
                  truly_duplicate=tuple(sorted((d['a'], d['b']))) in truth_dups)
             for d in pairs if d['a'] in cov and d['b'] in cov], key=lambda x: -(x['ncc']))
        report[f'all_pairs_{kind}'] = pairs
    report['stress_tests'] = stress_tests(all_recs['clean'])
    cleanC = report['duplicates_clean']['C text-fuzzy>=0.90 + same numbers']['found']
    for r in all_recs['clean']:
        r['duplicate_partners'] = sorted({b if a == r['page'] else a for a, b in cleanC if r['page'] in (a, b)})
    for r in all_recs['fax']:
        r['duplicate_partners'] = None          # image-only rules are not reliable enough (see report); needs OCR
    lines = [f"{'pg':>2} {'chars':>5} {'blocks':>6} {'font':>5} {'inked':>7} {'blank':>5} {'dup-partner':>11}  markers / header (first 60 chars)"]
    for r in all_recs['clean']:
        mk = ','.join(f"{m['x']}/{m['y']}" for m in r['page_markers']) or '-'
        lines.append(f"{r['page']:>2} {r['n_chars']:>5} {r['n_text_blocks']:>6} {str(r['font_size_max']):>5} {r['inked_block_ratio']:>7.4f} {str(r['is_blank'])[0]:>5} {str(r['duplicate_partners'] or '-'):>11}  [{mk}] {r['header_text'][:60]!r}")
    open(os.path.join(OUT, 'page_table_clean.txt'), 'w', encoding='utf-8').write(chr(10).join(lines))
    # save page records (drop heavy arrays)
    for kind, recs in all_recs.items():
        for r in recs: r.pop('_gray', None)
        json.dump(recs, open(os.path.join(OUT, f'pages_{kind}.json'), 'w', encoding='utf-8'), indent=1)
    json.dump(report, open(os.path.join(OUT, 'step_report.json'), 'w', encoding='utf-8'), indent=1, default=str)
    return report, all_recs


if __name__ == '__main__':
    rep, recs = main(sys.argv[1] if len(sys.argv) > 1 else '001')
    print(json.dumps({k: v for k, v in rep.items() if not k.startswith('all_pairs')}, indent=1, default=str)[:9000])
