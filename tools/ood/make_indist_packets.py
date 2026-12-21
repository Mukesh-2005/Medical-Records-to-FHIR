"""Put the in-distribution check bundles (my own generator, test patients of a round) into the packet format of
score.py, so that both columns of the comparison come from the same scoring code.

    python tools/ood/make_indist_packets.py --out <dir> [--round 3] [--set test_mixed]

--gold-only rewrites only gold_facts.json in packet folders that already exist (packets, PDFs and answer keys stay as they are).
--version clean gives the digital PDFs (pages with their own text), fax (default) the scanned-looking ones.
Score them with the model whose training never saw these patients:  score.py --packets <dir> --model round3
Each packet folder also gets gold_facts.json (the true facts, from the bundle's truth file) for tools/ood/score_facts.py.
"""
import argparse, collections, json, os, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gold_build as GB


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--round', default='3')
    ap.add_argument('--set', default='test_mixed', choices=['test_mixed', 'test_pure'])
    ap.add_argument('--version', default='fax', choices=['fax', 'clean'])
    ap.add_argument('--gold-only', action='store_true', help='rewrite gold_facts.json of existing packets, nothing else')
    a = ap.parse_args()
    rendering = 'scan' if a.version == 'fax' else 'digital'
    bundles = os.path.join(ROOT, 'bundles')
    manifest = json.load(open(os.path.join(bundles, 'manifest.json'), encoding='utf-8'))
    names = manifest['rounds'][a.round][a.set]
    assert not set(names) & set(manifest['rounds'][a.round]['train_pure']), 'a test bundle is in training'
    kind = 'mixed' if a.set == 'test_mixed' else 'pure'
    for n, name in enumerate(names, 1):
        truth = json.load(open(os.path.join(bundles, kind, name + '.truth.json'), encoding='utf-8'))
        pages = []
        documents = collections.OrderedDict()
        for p in truth['pages']:
            number = p['bundle_page']
            if p['role'] == 'content':
                d = documents.setdefault(p['doc_id'], dict(pages=[], type=p['doc_type']))
                d['pages'].append(number)
                pages.append(dict(page=number, role='document', type=p['doc_type'], rendering=rendering))
            elif p['role'] == 'duplicate':
                pages.append(dict(page=number, role='duplicate', type=p['doc_type'], duplicate_of=p['duplicate_of']))
            else:
                pages.append(dict(page=number, role='blank', type='blank'))
        folder = os.path.join(a.out, f'packet_{n:02d}')
        key = dict(packet=f'packet_{n:02d}', identity_scored=False, source_bundle=name, page_count=len(pages), documents=list(documents.values()), pages=pages)
        if a.gold_only:
            old = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
            assert old['source_bundle'] == name, 'the existing packet is another bundle'
        else:
            os.makedirs(folder, exist_ok=True)
            shutil.copyfile(os.path.join(bundles, kind, name + f'.{a.version}.pdf'), os.path.join(folder, 'packet.pdf'))
            json.dump(key, open(os.path.join(folder, 'answer_key.json'), 'w', encoding='utf-8'), indent=1)
        rows, skipped = GB.own_gold(truth)
        for k, r in enumerate(rows, 1):
            r['id'] = f'{key["packet"]}-g{k:05d}'
        json.dump(dict(packet=key['packet'], facts=rows, unfound=[], foreign=[], excluded=dict(skipped)),
                  open(os.path.join(folder, 'gold_facts.json'), 'w', encoding='utf-8'), indent=1)
    print(f'{len(names)} packets written')


if __name__ == '__main__':
    sys.exit(main())
