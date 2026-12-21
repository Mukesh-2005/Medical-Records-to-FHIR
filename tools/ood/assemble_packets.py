"""Build test packets from a pool made by split_pool.py.

    python tools/ood/assemble_packets.py --pool <pool> --seed <n> --out <dir> --n <patient packets> [--source_b-only 1]

Patient packets (--n): one main benchmark_a patient, one document per category, at least 30 pages and 4 types,
random order, plus
  * a "hard" wrong-patient document: another benchmark_a patient, same category and style as one in the packet
  * an "easy" wrong-patient document: a source_b document
  * one duplicate page (an exact copy, or the same page from the other rendering) and one blank page
Half the packets get one running header (main patient's name and date of birth) on EVERY page.
source_b-only packets: no header; scored for boundaries and types only.

Each packet folder holds packet.pdf and answer_key.json. The "synthetic data" markings are removed.
Prints counts only: no file name, patient name or content, not even in an error message.
"""
import argparse, collections, datetime, json, os, random, re, sys, traceback, zlib

import cv2
import numpy as np
import pymupdf

PAGE_W, PAGE_H = 612, 792                                               # every packet page is US Letter
BODY = pymupdf.Rect(12, 34, PAGE_W - 12, PAGE_H - 8)                    # same place with or without a header
DPI = 200
REQUIRED = ('diagnostic', 'contact_form')                              # so every packet has pages of our types


class Stop(Exception):
    """An error whose message is safe to print (it holds no file name and no content)."""


STATS = collections.Counter()


# ---------------------------------------------------------------- removing the "synthetic" markings
# The markings are removed from the searchable PDF itself, and the scanned look is then made from that clean page.
# Nothing is ever painted over, so no real letter can be covered.
# Whole disclaimer lines the two datasets print (compared with spaces removed). They are used only here, to delete them.
def _notice_lines():
    """The notice lines the source datasets print are NOT stored in this repository: give them as one regular expression
    (spaces removed; matched case-insensitively) in the environment variable OOD_NOTICE_LINES."""
    pattern = os.environ.get('OOD_NOTICE_LINES')
    if not pattern:
        raise Stop('set OOD_NOTICE_LINES (a regular expression for the dataset notice lines, spaces removed)')
    return re.compile(pattern, re.I)
NOTICE_WORDS = ('synthetic', 'synthea')                                 # in any other sentence only the word itself goes


def remove_watermark_pictures(doc, page):
    """A watermark here is a picture: as large as the page and nearly see-through (never over 25% opaque).
    It is swapped for an empty one, however deeply the page nests it."""
    found = 0
    for xref in range(1, doc.xref_length()):
        if doc.xref_get_key(xref, 'Subtype')[1] != '/Image':
            continue
        kind, mask = doc.xref_get_key(xref, 'SMask')
        if kind != 'xref':
            continue
        width, height = (int(doc.xref_get_key(xref, k)[1]) for k in ('Width', 'Height'))
        if width < 0.9 * page.rect.width or height < 0.9 * page.rect.height:
            continue
        opacity = pymupdf.Pixmap(doc, int(mask.split()[0])).samples
        if max(opacity) > 64:
            continue
        page.delete_image(xref)
        found += 1
    return found


def words_of(page):
    return collections.Counter(w[4] for w in page.get_text('words'))


def remove_notice_text(page):
    """Delete notice text without drawing a box. Returns the number of OTHER words that vanished with it."""
    before = words_of(page)
    boxes = []
    expected = collections.Counter()
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            text = ''.join(s['text'] for s in line['spans'])
            if _notice_lines().search(re.sub(r'\s+', '', text)):
                boxes.append(pymupdf.Rect(line['bbox']))
                expected.update(text.split())
    STATS['notice lines removed'] += len(boxes)
    for word in NOTICE_WORDS:
        for rect in page.search_for(word):
            if not any(rect.intersects(b) for b in boxes):
                boxes.append(rect)
                STATS['single notice words removed'] += 1
    for r in boxes:                                                     # a thin band through the middle of the text,
        thin = pymupdf.Rect(r.x0, r.y0 + 0.35 * r.height, r.x1, r.y1 - 0.35 * r.height)     # so neighbouring lines are safe
        page.add_redact_annot(thin, fill=False)
    if boxes:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    lost = before - words_of(page) - expected
    return sum(n for w, n in lost.items() if not any(k in w.lower() for k in NOTICE_WORDS))


def render(page, dpi=DPI):
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def image_page(img, quality=80):
    """A one-page PDF holding a grey page image."""
    ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    doc = pymupdf.open()
    h, w = img.shape[:2]
    page = doc.new_page(width=w * 72 / DPI, height=h * 72 / DPI)
    page.insert_image(page.rect, stream=jpg.tobytes())
    return doc


# level: tilt in degrees, blur, noise, strength of the uneven-light bands, resolution kept, JPEG quality
SCAN_LEVELS = {'light': (0.3, 0.4, 4, 0.03, 1.00, 80), 'medium': (0.8, 0.6, 7, 0.06, 0.80, 65), 'poor': (1.5, 0.8, 10, 0.09, 0.62, 50)}


def fake_scan(img, level, seed):
    """Make a clean rendered page look scanned or photocopied."""
    tilt, blur, noise, bands, keep, quality = SCAN_LEVELS[level]
    rng = np.random.default_rng(seed)
    h, w = img.shape
    out = 28 + img.astype(np.float32) * (244 - 28) / 255                 # ink is not black, paper is not white
    turn = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-tilt, tilt), 1)
    out = cv2.warpAffine(out, turn, (w, h), borderValue=244)
    light = cv2.resize(rng.normal(0, 1, (1, 9)).astype(np.float32), (w, 1), interpolation=cv2.INTER_CUBIC)
    out *= 1 + bands * np.clip(light, -1.5, 1.5)
    if keep < 1:
        out = cv2.resize(cv2.resize(out, None, fx=keep, fy=keep, interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_LINEAR)
    out = cv2.GaussianBlur(out, (0, 0), blur) + rng.normal(0, noise, (h, w))
    return image_page(np.clip(out, 0, 255).astype(np.uint8), quality)


class Document:
    """One pool document, cleaned. 'digital' = the cleaned PDF page, 'scan' = that page made to look scanned.
    (The datasets' own scanned files are not used: their watermark is burned into the pixels.)"""

    def __init__(self, pool, rec):
        self.rec = rec
        self.digital = pymupdf.open(os.path.join(pool, rec['files']['digital']))
        self.level = random.Random(zlib.crc32(rec['id'].encode())).choice(sorted(SCAN_LEVELS))
        self.cache = {}
        self.watermarks = 0
        self.clean = [self._clean(i) for i in range(self.digital.page_count)]
        if rec['source'] == 'benchmark_a' and not self.watermarks:
            STATS['BENCHMARK_A DOCUMENTS WITH NO WATERMARK PICTURE FOUND'] += 1

    def _clean(self, i):
        one = pymupdf.open()
        one.insert_pdf(self.digital, from_page=i, to_page=i)
        page = one[0]
        if hasattr(page, 'remove_rotation'):
            page.remove_rotation()
        found = remove_watermark_pictures(one, page)
        self.watermarks += found
        STATS['watermark pictures removed'] += found
        STATS['OTHER WORDS LOST BY MASKING'] += remove_notice_text(page)
        if re.search('|'.join(NOTICE_WORDS) + '|' + _notice_lines().pattern + '|fictional', re.sub(r'\s+', '', page.get_text()), re.I):
            STATS['PAGES WHERE THE TEXT LAYER STILL HOLDS A MARKING'] += 1
        return one

    def page(self, i, kind):
        """A one-page PDF of page i, as 'digital' or 'scan'."""
        if kind == 'digital':
            return self.clean[i], kind
        if i not in self.cache:
            self.cache[i] = fake_scan(render(self.clean[i][0]), self.level, zlib.crc32(f"{self.rec['id']}:{i}".encode()))
        return self.cache[i], kind


# ---------------------------------------------------------------- choosing what goes into a packet
def choose_patient_packet(rng, docs, main, easy_queue, min_pages):
    mine = collections.defaultdict(list)
    for d in docs:
        if d['source'] == 'benchmark_a' and d['person'] == main:
            mine[d['category']].append(d)
    order = sorted(mine); rng.shuffle(order)
    order.sort(key=lambda c: c not in REQUIRED)
    easy = easy_queue.pop(0); easy_queue.append(easy)

    chosen = []
    target = min_pages + rng.randint(0, 6)
    spare = 2 + easy['pages']                                           # blank + duplicate + easy intruder
    for cat in order:
        if cat not in REQUIRED and len(chosen) >= 4 and sum(d['pages'] for d in chosen) + spare >= target:
            break
        chosen.append(rng.choice(sorted(mine[cat], key=lambda d: d['id'])))

    others = sorted((d for d in docs if d['source'] == 'benchmark_a' and d['person'] != main and d['pages'] <= 5), key=lambda d: d['id'])
    twins = {(d['category'], d['style']) for d in chosen}
    hard = [d for d in others if (d['category'], d['style']) in twins] or [d for d in others if d['style'] in {c['style'] for c in chosen}]
    if not hard:
        raise Stop('no second patient with a matching style in this pool')
    items = [(d, None) for d in chosen] + [(rng.choice(hard), 'hard_same_style'), (easy, 'easy_other_dataset')]
    rng.shuffle(items)

    pages = sum(d['pages'] for d, _ in items) + 2
    if pages < min_pages or len({d['category'] for d in chosen}) < 4:
        raise Stop('this pool cannot fill a packet of the required size and variety')
    return items


def choose_source_b_packet(rng, docs, min_pages):
    pool = sorted((d for d in docs if d['source'] == 'source_b'), key=lambda d: d['id'])
    rng.shuffle(pool)
    items = []; pages = 2
    for d in pool:
        if pages >= min_pages and len({x['category'] for x, _ in items}) >= 4:
            break
        items.append((d, None)); pages += d['pages']
    if pages < min_pages:
        STATS[f'source_b-only packets under {min_pages} pages (pool too small)'] += 1
    return items


# ---------------------------------------------------------------- writing a packet
def header_line(who, style):
    born = datetime.date.fromisoformat(who['birth_date'])
    g, f = who['given'], who['family']
    return (f"{f.upper()}, {g}    DOB: {born:%m/%d/%Y}",
            f"Patient: {g} {f}  |  Date of Birth: {born:%d %b %Y}",
            f"{g} {f} - DOB {born:%Y-%m-%d}")[style]


def blank_page(rng):
    noise = np.random.default_rng(rng.randrange(2 ** 31))
    img = np.clip(noise.normal(248, 3, (int(11 * DPI), int(8.5 * DPI))), 0, 255).astype(np.uint8)
    for _ in range(rng.randint(20, 60)):                                # a few scanner specks
        cv2.circle(img, (rng.randrange(img.shape[1]), rng.randrange(img.shape[0])), 1, 120, -1)
    return image_page(img)


def write_packet(rng, folder, name, items, load, scan_share, header, identity_scored):
    # 1. the documents, in order, each in one rendering
    sequence = []                                   # entries: dict describing one packet page
    for n, (rec, wrong) in enumerate(items, 1):
        kind = 'scan' if rng.random() < scan_share else 'digital'
        for i in range(rec['pages']):
            sequence.append(dict(role='document', doc=f'D{n:02d}', rec=rec, index=i, kind=kind, start=i == 0, wrong_patient=wrong))

    # 2. one duplicate page, placed at a document boundary AFTER its original
    source = rng.choice([p for p in sequence if p['wrong_patient'] is None])
    boundaries = [k for k, p in enumerate(sequence) if p['start']] + [len(sequence)]
    last = max(k for k, p in enumerate(sequence) if p['doc'] == source['doc'])
    where = rng.choice([b for b in boundaries if b > last])
    other = 'digital' if source['kind'] == 'scan' else 'scan'
    rescan = rng.random() < 0.5
    duplicate = dict(source, role='duplicate', start=False, kind=other if rescan else source['kind'], original=source, how='rescan' if rescan else 'exact')
    sequence.insert(where, duplicate)

    # 3. one blank page at a document boundary
    boundaries = [k for k, p in enumerate(sequence) if p.get('start') or p['role'] == 'duplicate'] + [len(sequence)]
    sequence.insert(rng.choice(boundaries), dict(role='blank'))

    # 4. draw the pages
    out = pymupdf.open()
    corner = rng.choice(('left', 'right'))
    for p in sequence:
        if p['role'] == 'blank':
            one = blank_page(rng)
        else:
            one, p['kind'] = load(p['rec']).page(p['index'], p['kind'])
        page = out.new_page(width=PAGE_W, height=PAGE_H)
        page.show_pdf_page(BODY, one, 0)
        if header:
            width = pymupdf.get_text_length(header, fontname='helv', fontsize=9)
            x = 30 if corner == 'left' else PAGE_W - 30 - width
            page.insert_text((x, 22), header, fontname='helv', fontsize=9)
    out.set_metadata({})

    # 5. the answer key
    number = {id(p): k for k, p in enumerate(sequence, 1)}
    pages = []
    for k, p in enumerate(sequence, 1):
        if p['role'] == 'blank':
            pages.append(dict(page=k, role='blank', type='blank'))
            continue
        entry = dict(page=k, role=p['role'], doc=p['doc'], type=p['rec']['type'], category=p['rec']['category'],
                     source=p['rec']['source'], rendering=p['kind'], start=p['start'], wrong_patient=p['wrong_patient'],
                     pool_doc=p['rec']['id'])
        if p['role'] == 'duplicate':
            entry.update(duplicate_of=number[id(p['original'])], how=p['how'])
        pages.append(entry)
    documents = []
    for e in pages:
        if e['role'] != 'document':
            continue
        if e['start']:
            documents.append(dict(doc=e['doc'], first_page=e['page'], pages=[], type=e['type'], category=e['category'],
                                  source=e['source'], wrong_patient=e['wrong_patient'], pool_doc=e['pool_doc']))
        documents[-1]['pages'].append(e['page'])
    key = dict(packet=name, kind='patient' if identity_scored else 'source_b_only', identity_scored=identity_scored,
               running_header=bool(header), page_count=len(pages),
               document_starts=[d['first_page'] for d in documents],
               wrong_patient_pages=[e['page'] for e in pages if e.get('wrong_patient')],
               duplicate_pages=[e['page'] for e in pages if e['role'] == 'duplicate'],
               blank_pages=[e['page'] for e in pages if e['role'] == 'blank'],
               documents=documents, pages=pages)

    os.makedirs(os.path.join(folder, name), exist_ok=True)
    out.save(os.path.join(folder, name, 'packet.pdf'), garbage=4, deflate=True)
    json.dump(key, open(os.path.join(folder, name, 'answer_key.json'), 'w', encoding='utf-8'), indent=1)
    return key


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pool', required=True)
    ap.add_argument('--seed', type=int, default=None, help='or the environment variable OOD_SEED (so that a secret seed is never on a command line)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--n', type=int, required=True, help='number of patient packets')
    ap.add_argument('--source_b-only', type=int, default=1)
    ap.add_argument('--min-pages', type=int, default=30)
    ap.add_argument('--scan-share', type=float, default=0.5, help='share of documents shown as scans')
    a = ap.parse_args()
    if a.seed is None:
        if not os.environ.get('OOD_SEED', '').lstrip('-').isdigit():
            raise Stop('no seed given (--seed or the environment variable OOD_SEED)')
        a.seed = int(os.environ['OOD_SEED'])
    if os.path.isdir(a.out) and os.listdir(a.out):
        raise Stop('the output folder is not empty; delete it or choose another (nothing is overwritten)')

    pool = json.load(open(os.path.join(a.pool, 'pool.json'), encoding='utf-8'))
    docs = pool['documents']
    rng = random.Random(a.seed)
    loaded = {}

    def load(rec):
        if rec['id'] not in loaded:
            loaded[rec['id']] = Document(a.pool, rec)
        return loaded[rec['id']]

    patients = sorted({d['person'] for d in docs if d['source'] == 'benchmark_a'}); rng.shuffle(patients)
    easy_queue = sorted((d for d in docs if d['source'] == 'source_b'), key=lambda d: d['id']); rng.shuffle(easy_queue)
    if a.n and (len(patients) < 2 or not easy_queue):
        raise Stop('patient packets need two benchmark_a patients and at least one source_b document')

    headered = a.n // 2 + (rng.random() < 0.5 if a.n % 2 else 0)
    with_header = set(rng.sample(range(a.n), headered))
    keys = []
    for k in range(a.n):
        main_patient = patients[k % len(patients)]
        items = choose_patient_packet(rng, docs, main_patient, easy_queue, a.min_pages)
        header = header_line(pool['identities'][main_patient], rng.randrange(3)) if k in with_header else None
        keys.append(write_packet(rng, a.out, f'packet_{k + 1:02d}', items, load, a.scan_share, header, True))
        print(f'  built {k + 1} of {a.n + a.source_b_only}', flush=True)
    for k in range(a.n, a.n + a.source_b_only):
        items = choose_source_b_packet(rng, docs, a.min_pages)
        keys.append(write_packet(rng, a.out, f'packet_{k + 1:02d}', items, load, a.scan_share, None, False))
        print(f'  built {k + 1} of {a.n + a.source_b_only}', flush=True)

    pages = [e for key in keys for e in key['pages']]
    sizes = [key['page_count'] for key in keys]
    print(f"\npackets: {len(keys)} ({a.n} patient, {a.source_b_only} source_b-only) | with running header: {headered}")
    print(f'pages: {len(pages)} in total, {min(sizes)} to {max(sizes)} per packet | distinct pool documents used: {len(loaded)}')
    print(f"documents: {sum(len(k['documents']) for k in keys)} | wrong-patient pages: {sum(len(k['wrong_patient_pages']) for k in keys)}"
          f" | duplicate pages: {sum(len(k['duplicate_pages']) for k in keys)} | blank pages: {sum(len(k['blank_pages']) for k in keys)}")
    by = collections.Counter(e['type'] for e in pages if e['role'] == 'document')
    print('document pages by type: ' + ', '.join(f'{t} {n}' for t, n in by.most_common()))
    print('rendering: ' + ', '.join(f'{r} {n}' for r, n in collections.Counter(e['rendering'] for e in pages if 'rendering' in e).items()))
    print('removal of "synthetic" markings (lines in capitals should all be 0):')
    for name in ('BENCHMARK_A DOCUMENTS WITH NO WATERMARK PICTURE FOUND', 'PAGES WHERE THE TEXT LAYER STILL HOLDS A MARKING', 'OTHER WORDS LOST BY MASKING'):
        STATS[name] += 0
    for name, n in sorted(STATS.items()):
        print(f'  {n:4d}  {name}')


if __name__ == '__main__':
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:      # an ordinary traceback could print a file name
        line = traceback.extract_tb(e.__traceback__)[0].lineno
        sys.exit(f'STOPPED: {type(e).__name__} near line {line} (details withheld so no file name is printed)')
