"""Assemble the rendered documents into ONE messy multi-document bundle + a page-level ground-truth file.

Produces (in rendered\\bundles\\):
  bundle_<n>_clean.pdf   same pages, vector, text layer intact   (develop Stage 1 on this first)
  bundle_<n>_fax.pdf     every page rasterised and degraded like a fax, NO text layer (needs OCR)
  bundle_<n>.truth.json  per page: source, type, doc_id, role, boundary, duplicate_of ... + merged facts with bundle page numbers
  bundle_<n>_contact.png thumbnail sheet of all pages, labelled from the truth file

Rules written down (they are the grading policy for Stage 1):
  * Each fax cover sheet is its own 1-page document of type cover_sheet.
  * Blank pages and duplicate pages are FLAGGED pages: doc_id = null. Documents are the runs of non-flagged pages.
  * A boundary = the first page of each document (the first page of the bundle counts as one).
  * A duplicate keeps the type of the page it copies, and records duplicate_of (the bundle page of the original).

Usage: python assemble_bundle.py [seed]
"""
import os
import json, os, sys, glob, random, io, collections
import numpy as np
import pymupdf
from PIL import Image, ImageFilter, ImageDraw, ImageFont

R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'rendered')
OUTD = os.path.join(R, 'bundles')
DPI = 150


def load_truth(pdf_name):
    return json.load(open(os.path.join(R, pdf_name[:-4] + '.truth.json'), encoding='utf-8'))


def find(prefix):
    return [os.path.basename(p) for p in sorted(glob.glob(os.path.join(R, prefix + '*.pdf')))]


def build_groups():
    """Each group = a fax cover followed by the document(s) it announces."""
    def one(cover_prefix, doc_pdfs):
        cover = find(cover_prefix)[0]
        docs = [load_truth(d) for d in doc_pdfs]
        return [load_truth(cover)] + docs
    return {
        'lab': one('fax_cover_lab', find('lab_report_')),
        'discharge': one('fax_cover_discharge', find('discharge_summary_')),
        'radiology': one('fax_cover_radiology', find('radiology_xray_') + find('radiology_echo_')),   # one cover, two reports
        'intake': one('fax_cover_intake', find('intake_form_')),
        'insurance': one('fax_cover_insurance', find('insurance_')),
    }


def make_plan(seed):
    rng = random.Random(seed)
    groups = build_groups()
    order = list(groups)
    rng.shuffle(order)
    pages = []     # dicts: src(pdf), src_page, type, subtype?, role, doc_key, extra
    docno = 0

    def add(src_truth, src_page, role='content', doc_key=None, dup_of_key=None, **kw):
        pages.append(dict(src=src_truth['pdf'], src_page=src_page, doc_type=src_truth['document_type'], role=role, doc_key=doc_key,
                          dup_of_key=dup_of_key, src_truth=src_truth, **kw))

    for g in order:
        for t in groups[g]:
            docno += 1
            key = f'{g}:{t["pdf"]}'
            for p in range(1, t['total_pages'] + 1):
                add(t, p, doc_key=key)
                # --- planted mess, positioned relative to specific pages ---
                if g == 'discharge' and t['document_type'] == 'discharge_summary' and p == 1:
                    pages.append(dict(role='blank', blank_kind='back_of_page', inside=key))                                   # blank INSIDE a document
                if g == 'lab' and t['document_type'] == 'lab_report' and p == t['total_pages']:
                    add(t, 1, role='duplicate', dup_of_key=(key, 1), adjacent=True)                                            # lab p1 re-sent right after
                if g == 'insurance' and t['document_type'] == 'cover_sheet':
                    add(t, 1, role='duplicate', dup_of_key=(key, 1), adjacent=True)                                            # cover sheet re-transmitted
        if g == order[1]:
            pages.append(dict(role='blank', blank_kind='between_docs'))
    pages.insert(0, dict(role='blank', blank_kind='scanner_leader'))                                                           # junk page first
    # far-away re-sends
    ds = groups['discharge'][1]; ik = groups['intake'][1]
    add(ds, 1, role='duplicate', dup_of_key=(f'discharge:{ds["pdf"]}', 1), adjacent=False)
    pages.insert(3, dict(role='duplicate', src=ik['pdf'], src_page=1, doc_type=ik['document_type'], src_truth=ik, doc_key=None,
                         dup_of_key=(f'intake:{ik["pdf"]}', 1), adjacent=False))                                               # may land BEFORE its original
    pages.append(dict(role='blank', blank_kind='trailing'))
    return pages, order


def degrade(img, rng):
    """img: PIL 'L' image -> fax-like. Returns (img, params)."""
    ang = rng.uniform(-1.3, 1.3)
    img = img.rotate(ang, resample=Image.BICUBIC, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 0.85)))
    a = np.asarray(img).astype(np.float32)
    fade = rng.uniform(0.78, 0.95)
    a = 255 - (255 - a) * fade
    a += np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(5, 11), a.shape)
    h, w = a.shape
    for _ in range(rng.randint(0, 3)):                                   # scan-line streaks
        y = rng.randrange(h); a[y:y + rng.randint(1, 2), :] *= rng.uniform(0.82, 0.92)
    gx = rng.choice([0, w - 1]); gut = np.exp(-np.abs(np.arange(w) - gx) / (w * 0.035))   # gutter shadow
    a *= (1 - 0.18 * gut[None, :])
    for _ in range(rng.randint(30, 140)):                                # speckles
        x, y = rng.randrange(w), rng.randrange(h); r = rng.randint(0, 1)
        a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] -= rng.uniform(70, 160)
    binar = rng.random() < 0.35
    if binar: a = np.where(a < 175, 0, 255)                              # harsh fax threshold on ~1/3 of pages
    a = np.clip(a, 0, 255).astype(np.uint8)
    return Image.fromarray(a, 'L'), dict(rotation_deg=round(ang, 2), blur=True, fade=round(fade, 2), binarised=binar)


def page_image(doc, i):
    pm = doc[i].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return Image.frombytes('L', (pm.width, pm.height), pm.samples)


def blank_clean_page(out, kind):
    pg = out.new_page(width=612, height=792)
    if kind == 'scanner_leader':
        pg.insert_text((72, 60), 'This page intentionally left blank', fontsize=9, color=(0.4, 0.4, 0.4))
    return pg


def main(seed=1):
    os.makedirs(OUTD, exist_ok=True)
    pages, order = make_plan(seed)
    n = len(pages)
    srcdocs = {}
    clean = pymupdf.open()
    for p in pages:
        if p['role'] == 'blank':
            blank_clean_page(clean, p['blank_kind'])
        else:
            d = srcdocs.setdefault(p['src'], pymupdf.open(os.path.join(R, p['src'])))
            clean.insert_pdf(d, from_page=p['src_page'] - 1, to_page=p['src_page'] - 1)
    tag = f'{seed:03d}'
    clean_path = os.path.join(OUTD, f'bundle_{tag}_clean.pdf'); clean.save(clean_path)

    # ---- fax version: rasterise + degrade every page (a duplicate gets its OWN independent noise) ----
    rng = random.Random(seed * 7919)
    fax = pymupdf.open(); degr = []
    for i in range(n):
        img, par = degrade(page_image(clean, i), rng)
        degr.append(par)
        buf = io.BytesIO(); img.save(buf, 'JPEG', quality=62)
        pg = fax.new_page(width=612, height=792); pg.insert_image(pg.rect, stream=buf.getvalue())
    fax_path = os.path.join(OUTD, f'bundle_{tag}_fax.pdf'); fax.save(fax_path, deflate=True)

    # ---- truth ----
    key_to_bundle_page, doc_ids, last_type_page = {}, {}, {}
    for i, p in enumerate(pages, 1):
        if p['role'] == 'content': key_to_bundle_page[(p['doc_key'], p['src_page'])] = i
    docs, rows, prev_doc = [], [], None
    for i, p in enumerate(pages, 1):
        row = dict(bundle_page=i, role=p['role'])
        if p['role'] == 'blank':
            row.update(doc_type='blank', doc_id=None, is_boundary=False, blank_kind=p['blank_kind'], duplicate_of=None, source_pdf=None, source_page=None)
        else:
            dtype = p['doc_type']
            row.update(doc_type=dtype, source_pdf=p['src'], source_page=p['src_page'])
            if p['role'] == 'duplicate':
                row.update(doc_id=None, is_boundary=False, duplicate_of=key_to_bundle_page[p['dup_of_key']], adjacent_to_original=p['adjacent'])
            else:
                if p['doc_key'] not in doc_ids:
                    doc_ids[p['doc_key']] = f'doc{len(doc_ids) + 1:02d}'
                    docs.append(dict(doc_id=doc_ids[p['doc_key']], doc_type=dtype, source_pdf=p['src'], pages=[], declared_total_pages=p['src_truth']['total_pages']))
                    row['is_boundary'] = True
                else:
                    row['is_boundary'] = False
                row.update(doc_id=doc_ids[p['doc_key']], duplicate_of=None)
                docs[-1 if docs[-1]['doc_id'] == doc_ids[p['doc_key']] else [d['doc_id'] for d in docs].index(doc_ids[p['doc_key']])]['pages'].append(i)
        row['degradation'] = degr[i - 1]
        rows.append(row)
    # blank pages sitting inside a document (between two pages of the same doc)
    for i, r in enumerate(rows):
        if r['role'] == 'blank' and 0 < i < n - 1 and rows[i - 1]['doc_id'] and rows[i - 1]['doc_id'] == rows[i + 1]['doc_id']:
            r['sits_inside_doc'] = rows[i - 1]['doc_id']
    # merged facts (non-duplicate content pages only), re-numbered to bundle pages
    facts = []
    for i, p in enumerate(pages, 1):
        if p['role'] != 'content': continue
        for f in p['src_truth'].get('facts', []):
            if f.get('page') == p['src_page']:
                facts.append({**f, 'bundle_page': i, 'doc_id': doc_ids[p['doc_key']], 'source_pdf': p['src']})
    truth = dict(bundle=f'bundle_{tag}', seed=seed, total_pages=n, clean_pdf=os.path.basename(clean_path), fax_pdf=os.path.basename(fax_path),
                 group_order=order, counts=dict(collections.Counter(r['role'] for r in rows)),
                 policy=['cover sheet = its own 1-page document', 'blank/duplicate = flagged pages, doc_id null, excluded from documents',
                         'boundary = first page of each document', 'duplicate keeps the type of the page it copies'],
                 documents=docs, pages=rows, facts=facts, patient_fhir_ids=sorted({p['src_truth']['patient']['fhir_id'] for p in pages if p['role'] == 'content' and 'patient' in p['src_truth']}))
    tp = os.path.join(OUTD, f'bundle_{tag}.truth.json'); json.dump(truth, open(tp, 'w', encoding='utf-8'), indent=1)

    # ---- contact sheet ----
    cw, chh, cols = 190, 246, 6
    rowsn = (n + cols - 1) // cols
    sheet = Image.new('RGB', (cols * (cw + 8) + 8, rowsn * (chh + 34) + 8), (245, 245, 240))
    dr = ImageDraw.Draw(sheet)
    try: fnt = ImageFont.truetype('arial.ttf', 11)
    except Exception: fnt = ImageFont.load_default()
    colmap = dict(lab_report='#2a9d8f', discharge_summary='#1b3a2f', radiology_report='#555555', intake_form='#16307a', insurance='#0b6e6e', cover_sheet='#b5651d', blank='#999999')
    for i, r in enumerate(rows):
        im = page_image(fax, i).convert('RGB').resize((cw, chh))
        x, y = 8 + (i % cols) * (cw + 8), 8 + (i // cols) * (chh + 34)
        sheet.paste(im, (x, y))
        col = colmap.get(r['doc_type'], '#000')
        dr.rectangle([x - 1, y - 1, x + cw, y + chh], outline=col, width=3 if r['is_boundary'] else 1)
        lab = f"p{r['bundle_page']} {r['doc_type']}" + (f" DUP of p{r['duplicate_of']}" if r['duplicate_of'] else '') + (' [START]' if r['is_boundary'] else '')
        dr.text((x, y + chh + 3), lab[:34], fill=col, font=fnt)
        dr.text((x, y + chh + 16), (r['doc_id'] or r.get('blank_kind') or 'flagged'), fill=(90, 90, 90), font=fnt)
    cp = os.path.join(OUTD, f'bundle_{tag}_contact.png'); sheet.save(cp)
    return truth, clean_path, fax_path, tp, cp


if __name__ == '__main__':
    t, c, f, tp, cp = main(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    print('pages', t['total_pages'], t['counts'], '| documents', len(t['documents']), '| boundaries', sum(r['is_boundary'] for r in t['pages']), '| facts', len(t['facts']))
    for r in t['pages']:
        print(f"  p{r['bundle_page']:2} {r['doc_type']:17} {r['role']:9} doc={str(r['doc_id']):6} start={str(r['is_boundary'])[0]} dup_of={r['duplicate_of']} {r.get('blank_kind') or ''}")
