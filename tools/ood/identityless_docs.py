"""I143 (read-only): documents of a finished run in which NO page prints a patient identity (a name beside a birth date or ID, a birth date or an ID: what `identity.read_identity`
reads once the chrome is taken out). These are the documents the identity check cannot judge ("does this document belong to this patient?"). COUNTS only.

    python tools/ood/identityless_docs.py <run folder> [<set> ...]        e.g. data/runs/pipeline_runs_44 dev own_clean spliced whit fax

Per packet: documents in the bundles, documents with no identity-bearing page, the pages in them, the accepted facts on them (facts.json status accepted), the accepted facts of the packet.
A packet whose reference is `unresolved` has every page checked as `none`; its documents are counted by what they print, not by the verdict.
Also printed: the documents `identity.json` calls `unverified` (no page of them could be checked against the patient; this is the figure of FAILURES I131, 'Option C') and how many of those do print
an identity on some page (the packet's reference was unresolved, or the identifier printed is of a kind the reference does not hold, so it could neither agree nor disagree)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, 'src'), HERE]
import identity
import name_modes as NM


def main(runs, kinds):
    for kind in kinds:
        base = os.path.join(runs, kind)
        t = dict(packets=0, docs=0, bare=0, pages=0, bare_pages=0, acc=0, acc_bare=0, unv=0, unv_print=0, unv_unres=0)
        per = []
        for fp in sorted(os.listdir(base)):
            run = os.path.join(base, fp)
            if not os.path.isfile(os.path.join(run, 'facts.json')):
                continue
            rows = NM.rows_of(run)
            texts = {r['page']: r['text'] for r in rows}
            doc_of = {r['page']: r['doc_id'] for r in rows}
            chrome = identity.chrome_lines(list(texts.values()))
            bearing = {pg for pg, tx in texts.items() if identity._has(identity.read_identity(identity.strip_chrome(tx, chrome)))}
            docs = sorted(set(doc_of.values()))
            bare = [d for d in docs if not any(doc_of[p] == d for p in bearing)]
            facts = json.load(open(os.path.join(run, 'facts.json'), encoding='utf-8'))
            acc = [f for f in facts if f['status'] == 'accepted']
            acc_bare = sum(f['doc_id'] in bare for f in acc)
            idj = json.load(open(os.path.join(run, 'identity.json'), encoding='utf-8'))
            ref = idj['reference']
            unv = [d for d, v in idj['documents'].items() if v == 'unverified']
            t['unv'] += len(unv)
            t['unv_print'] += sum(d not in bare for d in unv)
            t['unv_unres'] += sum(d not in bare for d in unv) if ref == 'unresolved' else 0
            per.append((len(docs), len(bare), acc_bare, len(acc), ref, len(unv)))
            t['packets'] += 1
            t['docs'] += len(docs); t['bare'] += len(bare)
            t['pages'] += len(texts); t['bare_pages'] += sum(doc_of[p] in bare for p in texts)
            t['acc'] += len(acc); t['acc_bare'] += acc_bare
        print(f"{kind}: unverified documents (identity.json) {t['unv']}, of which print an identity on some page {t['unv_print']} (in unresolved packets {t['unv_unres']})")
        print(f"{kind}: {t['packets']} packets, {t['docs']} documents, {t['bare']} with no identity-bearing page ({t['bare_pages']} of {t['pages']} pages); "
              f"accepted facts in them {t['acc_bare']} of {t['acc']}")
        print('   per packet (documents with no identity / documents; accepted facts in them / accepted): ' +
              '; '.join(f'{b}/{d} ({a}/{ac}{", " + r if r not in ("majority", "running header") else ""}; unverified {u})' for d, b, a, ac, r, u in per))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:] or ['dev', 'own_clean', 'spliced', 'whit', 'fax'])
