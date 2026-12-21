"""Stage 1: split the packet into documents. Reuses the existing code and model in tools/ unchanged (including bug FAILURES I46).

The "other" check (tools/type_gate.py) is SWITCHED OFF (FAILURES I48): every page keeps the type Stage 1 suggests.
When on, it changes types only, never which pages are in which document or which pages are dropped.

Also records what happened to every page, so that a page that was set aside or dropped never just disappears.
"""
import pipeline as PL
import text_layer as TL
import type_gate as TG
from records import COPY_FATE


def read_pages(pdf, work):
    return TL.read_pages(pdf, work)                  # the page's own text for digital pages, else Tesseract (cached in work/ocr_pages.json)


def segment(pdf, ocr, model):
    records = PL.records_for(pdf, ocr)
    result = PL.stage1(records, model)
    if TG.ENABLED:
        labels = TG.label_pages(result['documents'], records, ocr, PL._counter)
    else:
        labels = {p: d['type'] for d in result['documents'] for p in d['pages']}
    documents = []
    for n, d in enumerate(result['documents'], 1):
        kind = TG.document_type(d['type'], d['pages'], labels)
        unsupported = [p for p in d['pages'] if labels[p] != d['type']]
        doubts = d['doubts'] + ([f"page(s) {unsupported} show no sign of {d['type']}: labelled other"] if unsupported else [])
        documents.append(dict(doc_id=f'D{n:03d}', pages=d['pages'], type=kind, page_types=[labels[p] for p in d['pages']],
                              suggested_type=d['type'], type_confidence=d['type_confidence'],        # confidence of the suggestion
                              boundary_confidence=round(float(d['boundary_confidence']), 3), doubts=doubts))
    return documents, page_fates(len(ocr), documents, result)


def page_fates(page_count, documents, result):
    """{page: (doc_id or None, what happened)} for every page of the packet."""
    fates = {}
    for d in documents:
        for p in d['pages']:
            fates[p] = (d['doc_id'], 'in document')
    for copy, original in result.get('suspected_copies', {}).items():          # never deleted: in its document, marked
        if copy in fates:
            looser = ' (looser match)' if copy in result.get('second_tier', []) else ''
            fates[copy] = (fates[copy][0], f'{COPY_FATE}{original}{looser}')
    for p in range(1, page_count + 1):
        if p in fates:
            continue
        if p in result['blank']:
            fates[p] = (None, 'set aside: blank')
        else:
            fates[p] = (None, 'UNACCOUNTED')
    return fates
