"""Stage 2: the plain text of every page, plus the raw output of the seven existing type-specific readers.

A document typed "other" has no reader; its page text goes on to the later stages like any other.

Stage 3 must work from the PAGE TEXT (pages.json), not from the type-specific readers. Their output is only saved (content.json);
nothing downstream reads it.
"""
import pipeline as PL


def run(pdf, ocr, documents, fates):
    page_type = {p: t for d in documents for p, t in zip(d['pages'], d['page_types'])}
    pages = [dict(page=p['page'], doc_id=fates[p['page']][0], fate=fates[p['page']][1], page_type=page_type.get(p['page']), text=p['text'],
                  text_source=p['source'], mean_ocr_confidence=p['mean_conf'] if p['source'] == 'ocr' else None, ocr_error=p['error']) for p in ocr]
    docs = {d['doc_id']: dict(pages=d['pages'], type=d['type'], doubts=[]) for d in documents if d['type'] != 'other'}
    PL.extract(list(docs.values()), {p['page']: p for p in ocr}, None, pdf)   # one OCR reader; a reader that fails is recorded per document
    content = [dict(doc_id=i, reader=x['type'], content=x.get('content'), error=x.get('error')) for i, x in docs.items()]
    return pages, content
