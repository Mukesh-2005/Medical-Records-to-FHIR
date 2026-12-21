"""Phase 3 item 3: Stage 1's copies and boundaries, scored like score.py ("text layer first") from the page text a finished run kept, so that
no page is read again. COUNTS ONLY.

    python tools/ood/score_copies.py --packets <folder of packet_*> --runs <run folder with <packet id>/ocr_pages.json>
    python tools/ood/score_copies.py --packets <own_clean> --fax <folder of <bundle>/ocr_pages.json>      # the fax version of the own bundles
    ... --pipeline <another pipeline.py>                                                                  # score an earlier version the same way
"""
import argparse
import collections
import glob
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'src')]
import score as SC
import text_layer as TL


def pages_of(pdf, cached, work):
    os.makedirs(work, exist_ok=True)
    shutil.copyfile(cached, os.path.join(work, 'ocr_pages.json'))
    return TL.read_pages(pdf, work)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--runs')
    ap.add_argument('--fax')
    ap.add_argument('--pipeline')
    a = ap.parse_args()
    with SC.silence():
        if a.pipeline:
            spec = importlib.util.spec_from_file_location('pipeline', a.pipeline)
            PL = importlib.util.module_from_spec(spec)
            sys.modules['pipeline'] = PL
            spec.loader.exec_module(PL)
        else:
            import pipeline as PL
        model = PL.load_model('all')
    C, flags = collections.Counter(), collections.Counter()
    folders = sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    with tempfile.TemporaryDirectory() as temp:
        for n, folder in enumerate(folders):
            with open(os.path.join(folder, 'answer_key.json'), encoding='utf-8') as f:
                key = json.load(f)
            truth = SC.truth_of(key)
            pdf = os.path.join(folder, 'packet.pdf')
            if a.fax:
                pdf = os.path.join(ROOT, 'bundles', 'mixed', key['source_bundle'] + '.fax.pdf')
                cached = os.path.join(a.fax, key['source_bundle'], 'ocr_pages.json')
            else:
                with open(pdf, 'rb') as f:
                    cached = os.path.join(a.runs, hashlib.sha256(f.read()).hexdigest()[:12], 'ocr_pages.json')
                only = glob.glob(os.path.join(a.runs, '*', 'ocr_pages.json'))
                if not os.path.isfile(cached) and len(folders) == len(only) == 1:
                    cached = only[0]
            with SC.silence():
                pages = pages_of(pdf, cached, os.path.join(temp, str(n)))
                res = PL.stage1(PL.records_for(pdf, pages), model)
            copies = res.get('suspected_copies', {})
            pred = dict(docs=[(d['pages'], d['type']) for d in res['documents']], blank=set(res['blank']), removed=set(res['duplicates_dropped']),
                        copies=copies, aside=set(res.get('quarantined_pages', [])))
            SC.score_packet(truth, pred, C)
            flags['pages flagged or removed'] += len(copies) + len(res['duplicates_dropped'])
            flags['pages in no document and not blank'] += len(set(range(1, truth['pages'] + 1)) - {p for d in res['documents'] for p in d['pages']} - set(res['blank']))
    print(f'packets {C["packets"]} | pages {C["pages"]} | code {SC.code_version()}')
    wanted = ('real pages removed by mistake', 'duplicate pages caught', 'real pages flagged as a copy (kept)', 'blank pages caught', 'documents exactly right',
              'document F1', 'boundary precision', 'boundary recall', 'documents reported', 'page type, all pages')
    table = dict(SC.rows(C))
    for name in wanted:
        print(f'  {name:36s}{table[name]}')
    for name, v in flags.items():
        print(f'  {name:36s}{v}')


if __name__ == '__main__':
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    main()
