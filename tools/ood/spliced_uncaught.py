"""I143 (read-only, seen sets only): for each own SPLICED packet, which planted foreign pages print a patient identity, what the identity check made of them, and why the ones that
print an identity were not quarantined. COUNTS and page numbers only (the own packets hold invented patients; no value is printed).

    python tools/ood/spliced_uncaught.py <own_spliced packets folder (planted.json)> <run folder of spliced>

Per packet: the planted pages; of them the pages that print a name beside a birth date or ID, a birth date, or an ID (what `identity.read_identity` reads, after the chrome is taken
out as the pipeline does); the verdict of each planted page and of its document; how the packet's reference was found (running header, majority, unresolved) and, for the majority rule,
the size of the biggest group of identity-bearing pages against the 60% line (`identity.MAJORITY_SHARE`)."""
import collections
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'src'), HERE]
import identity
import name_modes as NM


def main(packets, runs):
    totals = collections.Counter()
    rows = []
    for folder in sorted(glob.glob(os.path.join(packets, 'packet_*'))):
        planted = json.load(open(os.path.join(folder, 'planted.json'), encoding='utf-8'))
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        pages = NM.rows_of(run)
        texts = {r['page']: r['text'] for r in pages}
        doc_of = {r['page']: r['doc_id'] for r in pages}
        res = identity.analyse(pages)
        chrome = identity.chrome_lines(list(texts.values()))
        claims = {pg: identity.read_identity(identity.strip_chrome(t, chrome)) for pg, t in texts.items()}
        bearing = {pg: c for pg, c in claims.items() if identity._has(c)}
        groups = identity._cluster(bearing) if len(bearing) >= 2 else [list(bearing)]
        mine = [p for p in planted['planted_pages'] if p in texts]
        doc_ids = {doc_of[p] for p in mine}
        prints = [p for p in mine if p in bearing]
        name = os.path.basename(folder)
        totals['packets'] += 1
        totals['planted pages'] += len(mine)
        totals['planted pages that print an identity'] += len(prints)
        quarantined = [p for p in mine if res['verdict'][p] == 'quarantined']
        totals['planted pages quarantined'] += len(quarantined)
        doc_verdicts = sorted({res['documents'][d] for d in doc_ids})
        doc_quarantined = bool(doc_ids) and all(res['documents'][d] == 'quarantined' for d in doc_ids)
        totals['planted documents quarantined'] += doc_quarantined
        if not prints:
            totals['planted documents that print no identity on any page'] += 1
        elif not doc_quarantined:
            totals['planted documents that print an identity and are NOT quarantined'] += 1
        rows.append((name, mine, prints, {p: res['verdict'][p] for p in mine}, doc_verdicts, res['reference'], len(bearing), [len(g) for g in groups[:4]]))
    for r in rows:
        name, mine, prints, verdicts, docv, ref, nb, gs = r
        print(f'{name}: planted pages {mine}; print an identity {prints or "none"}; page verdicts {verdicts}; document verdicts {docv}; reference {ref}; '
              f'identity-bearing pages {nb}; biggest groups {gs}')
    print()
    for k, v in totals.items():
        print(f'{k}: {v}')
    print(f'majority line: the biggest group must hold at least {identity.MAJORITY_SHARE:.0%} of the identity-bearing pages and at least 2 pages')


if __name__ == '__main__':
    main(*sys.argv[1:3])
