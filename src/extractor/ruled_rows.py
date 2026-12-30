"""Lab rows added from a second reading of a ruled page with its table lines erased (switch CHANGE8_ROWS; docs/phase4_ruled_lines_design.md, second try).

The normal page text stays the only text for every kind. This reading can only ADD lab rows that stand inside a ruled grid; an added row is never
accepted. A row the normal reading already holds is not added twice; where the two readings give different numbers both wait and are a conflict.
Signal: straight lines joined into a grid (extractor/ruled.py) and the place of a value on the page; no words or layouts of any hospital."""
import copy
import statistics

import identity
import policy
import s3_extract
import s4_code
import s7_review
from extractor import lines, ruled, wrap
from records import is_read

SOURCE = s7_review.ERASED_SOURCE
EDGE = 5                                  # pixels: a value may stand this far outside the box round a grid


def second_pages(pdf, extract_pages, ocr, reread=None):
    """Call BEFORE Stage 3 finds facts (it takes the word positions out of the page records).
    -> (page records of every document that has a ruled page, those pages holding the second reading; {page: dict(words, boxes)}; pages that failed)."""
    reread = reread or ruled.reread
    words_of = {p['page']: p.get('words') for p in ocr}
    grids, changed, failed = {}, {}, []
    for p in extract_pages:
        if p['text_source'] != 'ocr' or p['doc_id'] is None or not is_read(p['fate']) or not words_of.get(p['page']):
            continue
        words, error, boxes = reread(pdf, p['page'])
        if error:
            failed.append(p['page'])
        elif words:
            body, skew, breaks = lines.page_text_and_breaks(words)
            printed, _ = lines.text_lines(words, skew)
            changed[p['page']] = dict(p, text=body, breaks=breaks, skew=round(skew, 3), text_source=SOURCE, word_conf=lines.word_confidences(printed),
                                      geometry=dict(words=wrap.geometry(printed, skew), tall=statistics.median(w[3] for w in words), rules=[]))
            grids[p['page']] = dict(words=words, boxes=boxes)
    docs = {changed[n]['doc_id'] for n in changed}
    pages = [changed.get(p['page']) or copy.deepcopy(p) for p in extract_pages if p['doc_id'] in docs]
    return pages, grids, failed


def value_box(fact, words):
    """[left, top, right, bottom] of the word that holds the fact's value, in pixels of the page picture; None when it cannot be told."""
    printed, _ = lines.text_lines(words)
    flat = [w for line in printed for w in line]
    inside = [w for (start, end, _), w in zip(lines.word_confidences(printed), flat) if start < fact.span_end and end > fact.span_start]
    number = str(fact.value.get('value') or '')
    hit = next((w for w in inside if number and w[5].strip('|<>=*[]()') == number), None) or next((w for w in inside if number and number in w[5]), None)
    return None if hit is None else [hit[0], hit[1], hit[0] + hit[2], hit[1] + hit[3]]


def same_row(a, b):
    return abs((a[1] + a[3]) - (b[1] + b[3])) / 2 <= ((a[3] - a[1]) + (b[3] - b[1])) / 4


def overlap(a, b):
    return same_row(a, b) and a[0] < b[2] and b[0] < a[2]


def inside_grid(box, boxes):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return any(x0 - EDGE <= x <= x1 + EDGE and y0 - EDGE <= y <= y1 + EDGE for x0, y0, x1, y1 in boxes)


def _reading(f):
    return policy._number(f.value.get('value')), f.value.get('comparator') or ''


def pick(found, grids, normal, ocr):
    """found: the facts of the second reading; normal: every fact of the normal reading. -> (rows to add, [(normal-reading lab, added row)] that disagree)."""
    words_of = {p['page']: p.get('words') or [] for p in ocr}
    there = {}
    for g in normal:
        if g.kind in ('lab', 'vital') and g.text_source == 'ocr':
            box = value_box(g, words_of.get(g.page, []))
            if box:
                there.setdefault(g.page, []).append((g, box))
    new, pairs = [], []
    for f in found:
        if f.kind != 'lab' or f.page not in grids:
            continue
        box = value_box(f, grids[f.page]['words'])
        if box is None or not inside_grid(box, grids[f.page]['boxes']):
            continue
        same = [g for g, b in there.get(f.page, []) if same_row(box, b) and (overlap(box, b) or policy.name_key(g.value.get('name')) == policy.name_key(f.value.get('name')))]
        if any(_reading(g) == _reading(f) or g.kind == 'vital' for g in same):
            continue
        f.value['box'] = box
        f.extraction_method = 'table lines erased: ' + f.extraction_method
        f.fact_id = f'{f.packet_id}-R{len(new) + 1:04d}'
        new.append(f)
        pairs += [(g, f) for g in same]
    return new, pairs


def add(packet_id, second, normal, ocr, pages, extract_pages, documents, processed_at=None):
    """second: what second_pages returned; normal: every fact of the normal reading, held ones too. The added rows go through the same quote check,
    codes, other-patient rule and review check as any fact. -> dict(facts, held, pairs, pages: the second reading's page records)."""
    records, grids, _ = second
    read = [p for p in records if p['text_source'] == SOURCE]
    if not grids:
        return dict(facts=[], held=[], pairs=[], pages=[])
    found = s3_extract.run(packet_id, records, documents)
    new, pairs = pick(found, grids, normal, ocr)
    new, _ = s3_extract.check_quotes(packet_id, new, records)
    new = s4_code.run(new)
    new, held = identity.apply(packet_id, new, pages, extract_pages, documents)[:2]
    s7_review.triage(packet_id, new, pages, records, processed_at)
    return dict(facts=new, held=held, pairs=[(g, f) for g, f in pairs if f in new], pages=read)
