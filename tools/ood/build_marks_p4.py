"""Phase 4 item 1, change 1 (A2): the recall and wrong-fact marks of the name-list build, row by row, from two run folders of the same packets.

    python tools/ood/build_marks_p4.py --packets <folder of packets with a key> --gold gold_facts_v2.json --before <run folder> --after <run folder> [--label dev]

Counts only. Uses the diagnosis tool's own matching (miss_causes_p4.credits, the three passes of match_facts.match) and its wrong-fact grouping. Prints, before and after:
rows found, rows lost and gained, different names with a row found, facts emitted and used (precision), wrong facts without the repeats, new affirmed condition
facts no gold row uses, the A2 additions (facts marked observation_finding: right rows, wrong facts by context), and the visit-type lines (procedures the
source record prints only as Encounter, Claim or ExplanationOfBenefit). Not blind: dev and own sets."""
import argparse
import collections
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import fact_rules as R
import match_facts as MF
import miss_causes_p4 as M

KINDS = M.KINDS
REPEAT = 'repeat of a gold fact'
VISIT = 'Claim/Encounter/ExplanationOfBenefit'


def load(folder, run_root, gold_name):
    key = M.J(os.path.join(folder, 'answer_key.json'))
    gold = M.J(os.path.join(folder, gold_name))
    fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
    run = os.path.join(run_root, fp)
    facts = M.J(os.path.join(run, 'facts.json'))
    duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
    wrong_pages = set(key.get('wrong_patient_pages', []))
    key['pagesrc'] = {p['page']: p.get('source') for p in key['pages']}
    ext = []
    for f in facts:
        kind = M.FACT_KIND.get(f['kind'])
        if kind not in KINDS:
            continue
        page = duplicate_of.get(f['page'], f['page'])
        if page in wrong_pages:
            continue
        v = f.get('value') or {}
        ext.append(dict(kind=kind, name=v.get('name') or f['source_text'], value=v.get('value'), unit=v.get('unit'), date=f.get('date'), page=page,
                        context=f.get('context', 'affirmed'), prose=str(f.get('extraction_method', '')).startswith('mention:'), marks=f.get('marks', [])))
    credit, partner, used, special_used = M.credits(gold['facts'], ext)
    P = dict(gold=gold, key=key, source=M.source_names(key))
    return dict(gold=gold, ext=ext, credit=credit, partner=partner, used=used, P=P)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--gold', required=True)
    ap.add_argument('--before', required=True)
    ap.add_argument('--after', required=True)
    ap.add_argument('--label', default='')
    a = ap.parse_args()
    tot = collections.Counter()
    names_found = {'before': set(), 'after': set()}
    names_all = set()
    for folder in sorted(glob.glob(os.path.join(a.packets, '*'))):
        if not os.path.exists(os.path.join(folder, 'packet.pdf')):
            continue
        B, A = load(folder, a.before, a.gold), load(folder, a.after, a.gold)
        gold = {g['id']: g for g in A['gold']['facts'] if g['kind'] in KINDS and g.get('context') not in MF.SPECIAL}
        for gid, g in gold.items():
            k = (g['kind'], R.name_key(g['name'], g['kind']))
            names_all.add(k)
            if gid in B['credit']:
                names_found['before'].add(k)
            if gid in A['credit']:
                names_found['after'].add(k)
            tot[f'rows {g["kind"]}'] += 1
            tot[f'found before {g["kind"]}'] += gid in B['credit']
            tot[f'found after {g["kind"]}'] += gid in A['credit']
            tot['lost'] += gid in B['credit'] and gid not in A['credit']
            tot['gained'] += gid in A['credit'] and gid not in B['credit']
            if gid in A['credit'] and gid not in B['credit']:
                e = A['ext'][A['partner'][gid]]
                tot[f'gained by a fact marked observation_finding'] += 'observation_finding' in e['marks']
                tot[f'gained kind {g["kind"]}'] += 1
                if 'observation_finding' in e['marks']:
                    names_found.setdefault('a2', set()).add((g['kind'], R.name_key(g['name'], g['kind'])))
        for tag, S in (('before', B), ('after', A)):
            for kind in KINDS:
                emitted = [i for i, e in enumerate(S['ext']) if e['kind'] == kind]
                tot[f'emitted {tag} {kind}'] += len(emitted)
                tot[f'used {tag} {kind}'] += sum(i in S['used'] for i in emitted)
            for i, e in enumerate(S['ext']):
                if i in S['used']:
                    continue
                why = M.classify_wrong(e, S['P'])
                rep = why.startswith(REPEAT)
                tot[f'wrong {tag} {e["kind"]}'] += 1
                tot[f'wrong not repeat {tag}'] += not rep
                if VISIT in why and e['kind'] == 'procedure':
                    tot[f'visit-type lines {tag}'] += 1
                if e['kind'] == 'condition' and why.startswith('not in the key at all') and e['context'] == 'affirmed':
                    tot[f'wrong affirmed condition not in key {tag}'] += 1
                if tag == 'after' and 'observation_finding' in e['marks']:
                    tot['A2 wrong'] += 1
                    tot[f'A2 wrong {e["context"]}'] += 1
                    tot[f'A2 wrong repeat'] += rep
            if tag == 'after':
                for i, e in enumerate(S['ext']):
                    if 'observation_finding' in e['marks']:
                        tot['A2 facts'] += 1
                        tot['A2 used'] += i in S['used']
    c = tot
    rows = c['rows condition'] + c['rows procedure']
    fb = c['found before condition'] + c['found before procedure']
    fa = c['found after condition'] + c['found after procedure']
    print(f'=== build marks, {a.label} (NOT blind; before = {os.path.basename(a.before)}, after = {os.path.basename(a.after)})')
    print(f'rows {rows} (conditions {c["rows condition"]}, procedures {c["rows procedure"]})')
    print(f'rows found: before {fb} ({100 * fb / rows:.1f}%), after {fa} ({100 * fa / rows:.1f}%); lost {c["lost"]}, gained {c["gained"]} (conditions {c["gained kind condition"]}, procedures {c["gained kind procedure"]})')
    print(f'  conditions found {c["found before condition"]} -> {c["found after condition"]}; procedures {c["found before procedure"]} -> {c["found after procedure"]}')
    print(f'different names with a row found: before {len(names_found["before"])}, after {len(names_found["after"])} of {len(names_all)}')
    for tag in ('before', 'after'):
        em = c[f'emitted {tag} condition'] + c[f'emitted {tag} procedure']
        us = c[f'used {tag} condition'] + c[f'used {tag} procedure']
        print(f'precision {tag}: emitted {em} (conditions {c[f"emitted {tag} condition"]}, procedures {c[f"emitted {tag} procedure"]}), used {us} = {100 * us / em:.1f}%')
    new_wrong = c['wrong not repeat after'] - c['wrong not repeat before']
    print(f'wrong facts without repeats: before {c["wrong not repeat before"]}, after {c["wrong not repeat after"]}: new {new_wrong}; per newly found row {new_wrong / max(1, c["gained"]):.2f} (mark: at most 0.44)')
    print(f'new affirmed condition facts no gold row uses (not in the key): before {c["wrong affirmed condition not in key before"]}, after {c["wrong affirmed condition not in key after"]}: new {c["wrong affirmed condition not in key after"] - c["wrong affirmed condition not in key before"]} (mark: at most 10)')
    print(f'A2 (facts marked observation_finding): {c["A2 facts"]} facts; used by a gold row {c["A2 used"]} (rows gained through the mark {c["gained by a fact marked observation_finding"]}, different names {len(names_found.get("a2", set()))}); wrong {c["A2 wrong"]} (negated {c["A2 wrong negated"]}, family {c["A2 wrong family"]}, affirmed {c["A2 wrong affirmed"]}, historical {c["A2 wrong historical"]}; repeats {c["A2 wrong repeat"]})')
    print(f'visit-type lines (procedures the source prints only as Encounter/Claim/ExplanationOfBenefit): before {c["visit-type lines before"]}, after {c["visit-type lines after"]}')


if __name__ == '__main__':
    main()
