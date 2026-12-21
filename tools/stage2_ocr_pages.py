"""Second OCR reader (RapidOCR) on chosen pages only: the pages of one document type in the pure bundles. Offline; safe to stop and rerun.
Run:   python tools/stage2_ocr_pages.py --set dev --type nursing_note [--max-seconds 500]
Which pages have that type comes from the answer key (the same stand-in for Stage 1 that the Stage 2 parsers use).
Writes stage1_out/rapid_pages/<bundle>.rapid.json. Only the scanned (fax) PDF is read."""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rapid_ocr_run as R

OUT = os.path.join(R.ROOT, 'stage1_out', 'rapid_pages')


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--set', choices=['dev', 'heldout'], required=True); ap.add_argument('--type', required=True); ap.add_argument('--max-seconds', type=int, default=0); a = ap.parse_args()
    M = json.load(open(os.path.join(R.B, 'manifest.json'), encoding='utf-8')); names = M['rounds']['3']['train_pure' if a.set == 'dev' else 'test_pure']
    todo = []
    for n in names:
        pages = [p['bundle_page'] for p in json.load(open(os.path.join(R.B, 'pure', n + '.truth.json'), encoding='utf-8'))['pages'] if p['role'] == 'content' and p['doc_type'] == a.type]
        path = os.path.join(OUT, n + '.rapid.json'); have = {p['page'] for p in json.load(open(path, encoding='utf-8'))['pages']} if os.path.exists(path) else set()
        todo += [(n, p) for p in pages if p not in have]
    print(f'{len(todo)} page(s) to read')
    if not todo: return
    os.makedirs(OUT, exist_ok=True)
    try:
        import numpy as np, pymupdf
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
    except Exception as e:
        print(f'COULD NOT START RapidOCR: {type(e).__name__}: {e}'); sys.exit(2)
    old = R.windows_setup(); t0 = time.time(); done = 0
    try:
        for n, p in todo:
            if a.max_seconds and time.time() - t0 > a.max_seconds: break
            path = os.path.join(OUT, n + '.rapid.json'); rec = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else dict(bundle=n, kind='pure', pages=[])
            doc = pymupdf.open(os.path.join(R.B, 'pure', n + '.fax.pdf')); rec['pages'].append(R.read_page(engine, doc, p - 1, pymupdf, np)); doc.close()
            rec['pages'].sort(key=lambda x: x['page']); R.save(path, rec); done += 1
    finally:
        R.windows_restore(old)
    print(f'read {done} page(s) in {time.time() - t0:.0f}s, {len(todo) - done} left')


if __name__ == '__main__':
    main()
