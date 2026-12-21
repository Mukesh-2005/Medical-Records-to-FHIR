"""Phase 3 item 2: the page text and Stage 3 facts of the FAX version of the own bundles, from kept fax OCR, so that context_check.py can
measure the marks on fax text without reading a page again. Writes <out>/<packet fingerprint>/extract_pages.json and facts.json. Counts only.

    python tools/ood/context_runs.py --packets <own_clean> --ocr <folder of <bundle>/ocr_pages.json> --out <folder outside the repo>
The fax PDF of a packet is bundles/mixed/<source_bundle>.fax.pdf (same pages as the packet).

    python tools/ood/context_runs.py --rerun <run folder> --out <folder>
re-marks a finished run from its saved page text (Stage 3, the quote check, the context marks; no OCR, no page read again): writes the same
two files per packet, so that the false-mark and coverage counts can be taken before and after a change of the marking rules."""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]
import s1_segment
import s3_extract
from records import write_json


def rerun(run, out):
    done = 0
    for folder in sorted(glob.glob(os.path.join(run, '*', ''))):
        if not os.path.isfile(os.path.join(folder, 'extract_pages.json')):
            continue
        fp = os.path.basename(os.path.normpath(folder))
        with open(os.path.join(folder, 'extract_pages.json'), encoding='utf-8') as f:
            pages = json.load(f)
        with open(os.path.join(folder, 'documents.json'), encoding='utf-8') as f:
            documents = json.load(f)
        facts, _ = s3_extract.check_quotes(fp, s3_extract.run(fp, pages, documents), pages)
        facts, info = s3_extract.mark_context(facts, pages)
        if not info['available']:
            sys.exit('STOPPED: the marking could not be run: ' + info['reason'])
        os.makedirs(os.path.join(out, fp), exist_ok=True)
        write_json(os.path.join(out, fp, 'extract_pages.json'), pages)
        write_json(os.path.join(out, fp, 'facts.json'), [vars(x) for x in facts])
        write_json(os.path.join(out, fp, 'run.json'), dict(facts_rejected=0))
        done += 1
    print('packets re-marked:', done)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets')
    ap.add_argument('--ocr')
    ap.add_argument('--rerun')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.rerun:
        return rerun(a.rerun, a.out)
    done = 0
    for folder in sorted(glob.glob(os.path.join(a.packets, 'packet_*'))):
        with open(os.path.join(folder, 'answer_key.json'), encoding='utf-8') as f:
            bundle = json.load(f)['source_bundle']
        with open(os.path.join(folder, 'packet.pdf'), 'rb') as f:
            fp = hashlib.sha256(f.read()).hexdigest()[:12]
        work = os.path.join(a.out, 'ocr', bundle)
        os.makedirs(work, exist_ok=True)
        cached = os.path.join(a.ocr, bundle, 'ocr_pages.json')
        if not os.path.isfile(cached):
            sys.exit('STOPPED: kept fax OCR is missing for a packet')
        shutil.copyfile(cached, os.path.join(work, 'ocr_pages.json'))
        pdf = os.path.join(ROOT, 'bundles', 'mixed', bundle + '.fax.pdf')
        ocr = s1_segment.read_pages(pdf, work)
        pages = s3_extract.read_for_extract(pdf, ocr, {p['page']: ('D1', 'in document') for p in ocr})
        facts, _ = s3_extract.check_quotes(fp, s3_extract.run(fp, pages, []), pages)
        out = os.path.join(a.out, fp)
        os.makedirs(out, exist_ok=True)
        write_json(os.path.join(out, 'extract_pages.json'), pages)
        write_json(os.path.join(out, 'facts.json'), [vars(x) for x in facts])
        done += 1
    print('packets written:', done)


if __name__ == '__main__':
    main()
