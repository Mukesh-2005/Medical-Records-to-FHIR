"""Phase 2 Step 2.5: run Stage 3 alone on packets whose OCR is already kept (the own bundles), without Stage 1.

    python tools/ood/extract_cached.py --packets <folder> --ocr <kept OCR folder> --out <folder outside the repo> [--keep-duplicates]

Writes <out>/<fingerprint>/facts.json, extract_pages.json and run.json per packet, the same files src/run.py writes, so that
`score_facts.py --facts <out>` reads them. Stage 1 is run only to find the pages the real pipeline would drop as duplicate copies (I59); the
pages kept count as pages of one document. --keep-duplicates reads every page, as the harness did before I59. Prints counts only.
"""
import argparse
import glob
import hashlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(2, os.path.join(ROOT, 'tools'))
import s3_extract
import score_facts as SF
from records import write_json


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--ocr', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--text', default='layer', choices=['ocr', 'layer'], help="'layer': the PDF's own text where a page has one (Step 2.5g)")
    ap.add_argument('--keep-duplicates', action='store_true', help='read every page (the harness before I59)')
    a = ap.parse_args()
    if os.path.abspath(a.out).lower().startswith(ROOT.lower()):
        sys.exit('STOPPED: write the output outside the repository')
    if not a.keep_duplicates:
        import pipeline as PL
        import s1_segment
        model = PL.load_model('all')                        # before the temporary folder moves: the model unpacks into a file it keeps open
        scratch = os.path.join(os.path.abspath(a.out), '_tmp')
        os.makedirs(scratch, exist_ok=True)
        os.environ.update(TMP=scratch, TEMP=scratch, TMPDIR=scratch)
        tempfile.tempdir = None
    dropped = 0
    total = rejected = 0
    sources = {}
    for n, folder in enumerate(sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json'))), 1):
        key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
        ocr = SF.find_ocr(folder, key, a.ocr, n)
        packet_id = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        for p in ocr:
            p.setdefault('source', 'ocr')
        fates = {p['page']: ('D000', 'in document') for p in ocr}
        if not a.keep_duplicates:
            _, stage1 = s1_segment.segment(os.path.join(folder, 'packet.pdf'), ocr, model)
            for page, (doc_id, fate) in stage1.items():
                if fate.startswith('dropped'):
                    fates[page] = (None, fate)
                    dropped += 1
        pages = s3_extract.read_for_extract(os.path.join(folder, 'packet.pdf'), ocr, fates, a.text)
        facts = s3_extract.run(packet_id, pages, [])
        facts, bad = s3_extract.check_quotes(packet_id, facts, pages)
        facts, info = s3_extract.mark_context(facts, pages)
        for p in pages:
            sources[p['text_source']] = sources.get(p['text_source'], 0) + 1
        total += len(facts)
        rejected += len(bad)
        out = os.path.join(a.out, packet_id)
        os.makedirs(out, exist_ok=True)
        write_json(os.path.join(out, 'facts.json'), [vars(f) for f in facts])
        write_json(os.path.join(out, 'extract_pages.json'), pages)
        write_json(os.path.join(out, 'run.json'), dict(packet_id=packet_id, facts=len(facts), facts_rejected=len(bad), context=info,
                                                       name_lists=s3_extract.load_names() is not None, kinds_on=sorted(s3_extract.kinds_on()),
                                                       unclassified_mentions=sum(p.get('unclassified_mentions', 0) for p in pages)))
    print(f'{total} facts, {rejected} rejected on the quote check; pages dropped as duplicates: {dropped}; page text sources: {sources}')


if __name__ == '__main__':
    main()
