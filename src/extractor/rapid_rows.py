"""Lab and vital rows of tables on scanned pages, added from a second OCR reader, RapidOCR (switch CHANGE9_RAPID; docs/phase4_rapid_rows_design.md).

Tesseract's text stays the only page text. This reading can only ADD rows; an added row is never accepted. A row Tesseract gave is not added twice;
where the numbers differ both wait and are a conflict. Names are compared without spaces: RapidOCR drops them.
Signal: the place of printed numbers (a cell of its own, in a column of at least 3); no words or layouts of any hospital."""
import copy
import os
import statistics
import subprocess
import sys

import identity
import policy
import s3_extract
import s4_code
import s7_review
from extractor import lines, rapid_worker, rows, ruled_rows, wrap
from records import is_read, read_json

SOURCE = s7_review.RAPID_SOURCE
SAVED = 'rapid_pages.json'
SCALE = 300 / rapid_worker.DPI            # its pixels -> the pixels of the picture Tesseract reads
MIN_ROWS, MIN_SCORE = 3, 0.80
HEADING = 'Table rows of this page, read by a second OCR reader:'
SECONDS_A_PAGE = 60
VITALS = [n.replace(' ', '') for n in rows.VOCAB['names'] if ' ' in n]        # the row finder knows "heart rate", not "heartrate"


def name_key(name):
    return policy.name_key(name).replace(' ', '')


def wanted(extract_pages):
    return [p['page'] for p in extract_pages if p['text_source'] == 'ocr' and p['doc_id'] is not None and is_read(p['fate'])]


def read(pdf, folder, numbers):
    """-> ({page: its lines}, None or why some pages are missing). Saved readings in the packet's folder are used again."""
    path = os.path.join(folder, SAVED)
    if os.path.exists(path) and read_json(path)['settings'] != rapid_worker.SETTINGS:
        os.remove(path)
    have = lambda: {p['page']: p['lines'] for p in read_json(path)['pages']} if os.path.exists(path) else {}
    missing, why = [n for n in numbers if n not in have()], None
    if missing:
        try:
            done = subprocess.run([sys.executable, '-I', rapid_worker.__file__, pdf, path, ','.join(map(str, missing))], capture_output=True, text=True,
                                  timeout=120 + SECONDS_A_PAGE * len(missing))
            why = (done.stderr.strip().splitlines() or [f'exit {done.returncode}'])[-1] if done.returncode else None
        except subprocess.TimeoutExpired:
            why = 'it took too long'
    found = have()
    return {n: found[n] for n in numbers if n in found}, why


def words_of(cells):
    """Its cells as word boxes in Tesseract's form and pixels, plus the number of the cell and the word's place in it. A word's width is its share of the letters."""
    out = []
    for number, cell in enumerate(cells):
        x0, y0, x1, y1 = (v * SCALE for v in cell['box'])
        at, each = 0, (x1 - x0) / max(len(cell['text']), 1)
        for place, word in enumerate(cell['text'].split()):
            at = cell['text'].index(word, at)
            out.append([round(x0 + at * each), round(y0), max(round(len(word) * each), 1), round(y1 - y0), 100 * cell['score'], word, 1, 1, number, number, place])
            at += len(word)
    return out


def second_pages(extract_pages, readings):
    """Call BEFORE Stage 3 finds facts (it takes the word positions out of the page records).
    -> (page records of every document with such a page, those pages holding this reading; {page: its printed lines of words})."""
    changed, printed_of = {}, {}
    for p in extract_pages:
        words = words_of(readings.get(p['page'], []))
        if not words:
            continue
        printed, _ = lines.text_lines(words, p['skew'])
        tall = statistics.median(w[3] for w in words)
        changed[p['page']] = dict(p, text='\n'.join(' '.join(w[5] for w in line) for line in printed), breaks=lines.column_breaks(printed, tall), text_source=SOURCE,
                                  word_conf=lines.word_confidences(printed), geometry=dict(words=wrap.geometry(printed, p['skew']), tall=tall, rules=[]))
        printed_of[p['page']] = printed
    docs = {p['doc_id'] for p in changed.values()}
    return [changed.get(p['page']) or copy.deepcopy(p) for p in extract_pages if p['doc_id'] in docs], printed_of


def cell_of(fact, printed):
    """The word that holds the fact's number, when it is the first thing in a cell of its own beside the name's cell and both were read with a good score; else None."""
    flat = [w for line in printed for w in line]
    inside = [w for (start, end, _), w in zip(lines.word_confidences(printed), flat) if start < fact.span_end and end > fact.span_start]
    number, name = str(fact.value.get('value') or ''), name_key(fact.value.get('name'))
    named = next((w for w in inside if name_key(w[5]) and name_key(w[5]) in name), None)
    clean = lambda w: w[5].strip('|<>=*[]()')
    hit = next((w for w in inside if number and clean(w) == number), None) or next((w for w in inside if number and number in w[5]), None)
    if named is None or hit is None or hit[10] != 0 or hit[9] == named[9] or min(hit[4], named[4]) < 100 * MIN_SCORE:
        return None
    return hit


def box_of(word):
    return [word[0], word[1], word[0] + word[2], word[1] + word[3]]


def in_a_column(box, boxes):
    """At least MIN_ROWS printed rows (this one counts) have their number at the same left edge, middle or right edge, within one text height."""
    tall = box[3] - box[1]
    for edge in (lambda b: b[0], lambda b: (b[0] + b[2]) / 2, lambda b: b[2]):
        heights = []
        for b in sorted((b for b in boxes if abs(edge(b) - edge(box)) <= tall), key=lambda b: b[1]):
            if not heights or not ruled_rows.same_row(b, heights[-1]):
                heights.append(b)
        if len(heights) >= MIN_ROWS:
            return True
    return False


def pick(found, printed_of, normal, ocr):
    """found: the facts of this reading; normal: every fact of Tesseract's. -> (rows to add, [(Tesseract's fact, added row)] with different numbers)."""
    tesseract = {p['page']: p.get('words') or [] for p in ocr}
    there, table = {}, {}
    for g in normal:
        if g.kind in ('lab', 'vital') and g.text_source == 'ocr':
            box = ruled_rows.value_box(g, tesseract.get(g.page, []))
            if box:
                there.setdefault(g.page, []).append((g, box))
    for f in found:
        if f.kind in ('lab', 'vital') and f.text_source == SOURCE:
            if any(v in name_key(f.value.get('name')) for v in VITALS):
                f.kind = 'vital'
            word = cell_of(f, printed_of[f.page])
            if word:
                table.setdefault(f.page, []).append((f, word))
    new, pairs, seen = [], [], set()
    for page, some in table.items():
        boxes = [box_of(w) for _, w in some]
        for (f, word), box in zip(some, boxes):
            key, reading = name_key(f.value.get('name')), ruled_rows._reading(f)
            if not in_a_column(box, boxes) or (page, key, reading, tuple(box)) in seen:
                continue
            seen.add((page, key, reading, tuple(box)))
            same = [g for g, b in there.get(page, []) if ruled_rows.same_row(box, b) and (ruled_rows.overlap(box, b) or name_key(g.value.get('name')) == key)]
            if any(ruled_rows._reading(g) == reading for g in same):
                continue
            f.value.update(box=box, reader_score=round(word[4] / 100, 4))
            f.extraction_method = 'RapidOCR, table row: ' + f.extraction_method
            f.fact_id = f'{f.packet_id}-Q{len(new) + 1:04d}'
            new.append(f)
            pairs += [(g, f) for g in same]
    return new, pairs


def add(packet_id, second, normal, ocr, pages, extract_pages, documents):
    """second: what second_pages returned; normal: every fact of Tesseract's reading, held ones too. The rows pass the same quote check, codes and
    other-patient rule as any fact; `close` ends their check. -> dict(facts, held, pairs, pages: this reading's page records)."""
    records, printed_of = second
    if not printed_of:
        return dict(facts=[], held=[], pairs=[], pages=[])
    new, pairs = pick(s3_extract.run(packet_id, records, documents), printed_of, normal, ocr)
    new, _ = s3_extract.check_quotes(packet_id, new, records)
    new, held = identity.apply(packet_id, s4_code.run(new), pages, extract_pages, documents)[:2]
    return dict(facts=new, held=held, pairs=[(g, f) for g, f in pairs if any(f is n for n in new)], pages=[p for p in records if p['text_source'] == SOURCE])


def close(packet_id, extra, facts, pages, processed_at=None):
    """The review check of the added rows (never accepted). A pair whose Tesseract fact has left the packet since is no conflict any more."""
    if extra['facts']:
        s7_review.triage(packet_id, extra['facts'], pages, extra['pages'], processed_at)
    extra['pairs'] = [(g, f) for g, f in extra['pairs'] if any(g is n for n in facts)]


def for_llm(extra):
    """{page: the text that goes under the page's own text for the LLM}: the printed row of every added row, once each."""
    text, out = {p['page']: p['text'] for p in extra['pages']}, {}
    for f in extra['facts']:
        whole = text[f.page]
        end = whole.find('\n', f.span_end)
        row = whole[whole.rfind('\n', 0, f.span_start) + 1:len(whole) if end < 0 else end]
        some = out.setdefault(f.page, [])
        if row not in some:
            some.append(row)
    return {page: '\n'.join(['', '', HEADING] + some) for page, some in out.items()}
