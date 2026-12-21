"""Phase 3 item 1: score the wrong-patient quarantine from finished run folders. COUNTS ONLY (no text of any page).
  score_identity.py dev      <packets folder with answer_key.json> <run folder>
  score_identity.py own      <packets folder>                       <run folder>     (right-patient packets: nothing may be quarantined)
  score_identity.py spliced  <folder with planted.json>             <run folder>
Pass marks (docs/phase3_design.md, item 1): A dev: every planted document quarantined (>=1 page), 0 facts of wrong pages in facts/bundle/queries;
B dev and own: 0 right pages quarantined, accepted facts moved to review by identity conflict/unresolved <= 5%; C every quarantined page is still
in pages.json; D spliced: >= 90% of planted documents quarantined and 0 false quarantines."""
import collections
import hashlib
import json
import os
import sqlite3
import sys


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _identity_reason(text):
    """A review reason written by the identity check (the only reason a fact would be accepted without it)."""
    return 'could not be told from its pages' in text or 'whose page it is' in text


def main(kind, packets, runs):
    T = collections.Counter()
    T2 = collections.Counter()                      # the same without packets whose own patient could not be told
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        d = os.path.join(packets, name)
        fp = hashlib.sha256(open(os.path.join(d, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        if not os.path.isfile(os.path.join(run, 'run.json')):
            print(name, 'NOT RUN')
            T['not_run'] += 1
            continue
        q = load(os.path.join(run, 'quarantine.json'))
        who = load(os.path.join(run, 'identity.json'))
        pages = load(os.path.join(run, 'pages.json'))
        facts = load(os.path.join(run, 'facts.json'))
        quar = {p['page'] for p in q['pages']}
        in_pages = {p['page'] for p in pages}
        c = collections.Counter(packets=1, pages=len(pages), quarantined_pages=len(quar), quarantined_pages_missing_from_pages_json=len(quar - in_pages),
                                quarantined_pages_not_marked=sum(p['page'] in quar and not p['fate'].startswith('quarantined') for p in pages),
                                conflict_pages=sum(v == 'conflict' for v in who['verdict'].values()),
                                accepted=sum(f['status'] == 'accepted' for f in facts),
                                held_facts=len(q['facts']),
                                moved_by_identity=sum(f['status'] != 'accepted' and f['review_reasons'] and all(_identity_reason(r) for r in f['review_reasons']) for f in facts),
                                unresolved=who['reference'] == 'unresolved')
        # a held fact must be in no facts file, no store table, and no bundle
        held = {f['fact_id'] for f in q['facts']}
        c['held_in_facts_json'] = sum(f['fact_id'] in held for f in facts)
        db = sqlite3.connect(os.path.join(run, 'record.db'))
        c['held_in_store'] = sum(db.execute('SELECT COUNT(*) FROM facts WHERE fact_id=?', (h,)).fetchone()[0] for h in held)
        db.close()
        bundle = open(os.path.join(run, 'bundle.json'), encoding='utf-8').read() + open(os.path.join(run, 'review_bundle.json'), encoding='utf-8').read()
        c['held_in_bundles'] = sum(h in bundle for h in held)
        if kind == 'dev':
            key = load(os.path.join(d, 'answer_key.json'))
            wrong = set(key.get('wrong_patient_pages', []))
            wdocs = [x for x in key['documents'] if x.get('wrong_patient')]
            c['planted_docs'] = len(wdocs)
            c['planted_docs_quarantined'] = sum(any(p in quar for p in x['pages']) for x in wdocs)
            c['wrong_pages'] = len(wrong)
            c['wrong_pages_quarantined'] = len(wrong & quar)
            c['right_pages_quarantined'] = len(quar - wrong)
            c['accepted_facts_on_wrong_pages'] = sum(f['status'] == 'accepted' and f['page'] in wrong for f in facts)
        elif kind == 'spliced':
            pl = load(os.path.join(d, 'planted.json'))
            planted = set(pl['planted_pages'])
            c['planted_docs'] = 1
            c['planted_docs_quarantined'] = int(bool(planted & quar))
            c['planted_pages'] = len(planted)
            c['planted_pages_quarantined'] = len(planted & quar)
            c['planted_pages_in_a_document'] = sum(bool(p['page'] in planted and p.get('doc_id')) for p in pages)
            c['false_quarantines'] = len(quar - planted)
            c['accepted_facts_on_planted_pages'] = sum(f['status'] == 'accepted' and f['page'] in planted for f in facts)
        else:
            c['right_pages_quarantined'] = len(quar)
        T.update(c)
        if not c['unresolved']:
            T2.update(c)
        print(name, who['reference'], dict(c))
    print('TOTAL', dict(T))
    for label, t in (('all packets', T), ('without packets whose patient could not be told', T2)):
        den = t['accepted'] + t['moved_by_identity']
        print('accepted facts that only the identity check moved to review, %s: %d of %d (%.1f%%); packets %d' % (label, t['moved_by_identity'], den, 100.0 * t['moved_by_identity'] / (den or 1), t['packets']))


if __name__ == '__main__':
    main(*sys.argv[1:4])
