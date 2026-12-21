"""Phase 3 item 1, pass mark D: spliced own packets (same author as the own bundles, labelled 'same-author').
Packet i gets ONE whole document from packet j = (i mod N) + 1 inserted at a document boundary. The document and the place are chosen by a fixed
seeded rule BEFORE anyone looks at whether the document prints an identity. Output: <out>\\packet_NN\\packet.pdf and planted.json (the inserted
pages in the new numbering, and the document's type). Usage: build_spliced.py <own_clean folder> <out folder>"""
import json
import os
import random
import sys

import pymupdf


def build(src, out):
    names = sorted(n for n in os.listdir(src) if n.startswith('packet_'))
    keys = {n: json.load(open(os.path.join(src, n, 'answer_key.json'), encoding='utf-8')) for n in names}
    for k, name in enumerate(names):
        donor = names[(k + 1) % len(names)]
        rng = random.Random('splice-' + name)
        own_docs = sorted(keys[name]['documents'], key=lambda d: min(d['pages']))
        pool = [d for d in keys[donor]['documents'] if 1 <= len(d['pages']) <= 4 and d['type'] not in ('blank', 'cover_sheet')]
        doc = rng.choice(pool)
        at = rng.choice([min(d['pages']) for d in own_docs[1:]] + [max(own_docs[-1]['pages']) + 1])      # a page number the new document goes in front of
        a = pymupdf.open(os.path.join(src, name, 'packet.pdf'))
        b = pymupdf.open(os.path.join(src, donor, 'packet.pdf'))
        new = pymupdf.open()
        new.insert_pdf(a, from_page=0, to_page=at - 2)
        first = new.page_count + 1
        for pg in sorted(doc['pages']):
            new.insert_pdf(b, from_page=pg - 1, to_page=pg - 1)
        new.insert_pdf(a, from_page=at - 1, to_page=a.page_count - 1)
        folder = os.path.join(out, name)
        os.makedirs(folder, exist_ok=True)
        new.save(os.path.join(folder, 'packet.pdf'))
        json.dump(dict(packet=name, donor=donor, planted_pages=list(range(first, first + len(doc['pages']))), planted_type=doc['type'],
                       page_count=new.page_count, label='same-author'), open(os.path.join(folder, 'planted.json'), 'w'), indent=1)
        print(name, 'gets', len(doc['pages']), 'page(s) of', donor, 'at page', first, '->', new.page_count, 'pages')


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
