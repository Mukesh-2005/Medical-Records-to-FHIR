"""Phase 3 item 4, owner decision D1 (option C): how many facts sit in documents that have NO identity-bearing page at all? COUNTS ONLY, read-only.

    python tools/ood/identity_less_counts.py --runs <run folder of one set> [--packets <packets folder> --kind dev|spliced]

Per run folder (one packet each: identity.json, pages.json, facts.json). A document is 'unverified' when none of its pages prints an identity the
check could compare (docs/POLICY.md section 7). With --packets, the answer keys name the planted wrong-patient pages (dev: answer_key.json
`wrong_patient_pages`; spliced: planted.json `planted_pages`), so the figures show what option C would hold that is wrong and what it would hold that is right.
Nothing here changes a run folder and no page text is read."""
import argparse
import collections
import hashlib
import json
import os


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def wrong_pages(packets, kind):
    """{run folder name (the packet's fingerprint): set of planted wrong pages}."""
    out = {}
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        d = os.path.join(packets, name)
        fp = hashlib.sha256(open(os.path.join(d, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        out[fp] = set(load(os.path.join(d, 'answer_key.json')).get('wrong_patient_pages', [])) if kind == 'dev' else set(load(os.path.join(d, 'planted.json'))['planted_pages'])
    return out


def count(run, wrong):
    """Counter for one packet's run folder. wrong: set of planted wrong pages, or None."""
    who, pages, facts = load(os.path.join(run, 'identity.json')), load(os.path.join(run, 'pages.json')), load(os.path.join(run, 'facts.json'))
    doc_of = {p['page']: p.get('doc_id') for p in pages}
    verdict = {int(k): v for k, v in who['verdict'].items()}
    docs = who['documents']
    unverified = {d for d, v in docs.items() if v == 'unverified'}
    c = collections.Counter(packets=1, pages=len(verdict), documents=len(docs), documents_unverified=len(unverified),
                            pages_without_identity=sum(v == 'none' for v in verdict.values()),
                            pages_in_unverified_documents=sum(doc_of.get(p) in unverified for p in verdict), facts=len(facts))
    for f in facts:
        acc = f['status'] == 'accepted'
        c['accepted_facts'] += acc
        none_page = verdict.get(f['page']) == 'none'
        in_unv = f['doc_id'] in unverified
        c['facts_on_identity_less_pages'] += none_page
        c['accepted_on_identity_less_pages'] += none_page and acc
        c['facts_in_unverified_documents'] += in_unv
        c['accepted_in_unverified_documents'] += in_unv and acc
        if wrong is not None:
            bad = f['page'] in wrong
            c['accepted_facts_on_wrong_pages'] += bad and acc
            c['accepted_on_wrong_pages_in_unverified_documents'] += bad and acc and in_unv
            c['accepted_right_patient_in_unverified_documents'] += (not bad) and acc and in_unv
    if wrong is not None:
        c['wrong_pages'] = len(wrong)
        c['wrong_pages_in_unverified_documents'] = sum(doc_of.get(p) in unverified for p in wrong)
    return c


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', required=True)
    ap.add_argument('--packets')
    ap.add_argument('--kind', choices=('dev', 'spliced'))
    a = ap.parse_args()
    wrong = wrong_pages(a.packets, a.kind) if a.packets else {}
    total = collections.Counter()
    for name in sorted(os.listdir(a.runs)):
        run = os.path.join(a.runs, name)
        if os.path.isfile(os.path.join(run, 'identity.json')) and os.path.isfile(os.path.join(run, 'facts.json')):
            total += count(run, wrong.get(name) if a.packets else None)
    for key in total:
        print(f'{key}: {total[key]}')


if __name__ == '__main__':
    main()
