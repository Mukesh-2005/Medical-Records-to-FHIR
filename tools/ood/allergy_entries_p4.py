"""Phase 4 item 1, change 1: what a reviewer sees of allergies, before and after the name-list build. READ-ONLY, counts only (no names, no text).

    python tools/ood/allergy_entries_p4.py <before run folder> <after run folder> [--set dev]

Per packet and total: allergy facts (facts.json); entries = records after the merge rule (facts sharing a merge_id count once, an unmerged fact counts once);
AllergyIntolerance resources in the review bundle and in the accepted bundle; different allergies = different normalised names (all contexts, and affirmed only).
Then, for every name that stays in more than one entry, the FIRST rule of src/policy.py (mergeable / same_date / the one-row-per-page line / unusable) that keeps the
entry apart from the first entry of that name, counted per extra entry. A name in the fact list means the printed words normalised by policy.name_key."""
import argparse
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import policy
from records import Fact


def load(p):
    return json.load(open(p, encoding='utf-8'))


def facts_of(folder):
    out = []
    for row in load(os.path.join(folder, 'facts.json')):
        if row['kind'] == 'allergy':
            out.append(Fact(**row))
    return out


def reason(a, b, documents):
    """Why `b` is not in the entry of `a` (same normalised name). The first failing line of policy.run / mergeable, in the order the code checks them."""
    for f in (a, b):
        if not policy._usable(f, documents):
            return 'a member is not usable for merging (its document is not in the bundles, or an untraceable reason)'
        if policy.IDENTITY_MARKS & set(f.marks):
            return 'an identity mark (conflict or unresolved) keeps it out'
    if a.context != b.context:
        return 'different context (%s / %s)' % tuple(sorted((a.context, b.context)))
    if ('stopped' in a.marks) != ('stopped' in b.marks):
        return 'one is stopped'
    if not policy.same_thing(a, b):
        return 'not the same thing by code (different accepted codes)'
    if not policy.same_value(a, b):
        return 'value differs'
    if not policy.same_date(a, b):
        x, y = policy.read_date(a), policy.read_date(b)
        if 'date_inferred' in a.marks or 'date_inferred' in b.marks:
            return 'a date was inferred'
        if x and y:
            return 'two different read dates'
        if x or y:
            return 'one has a read date, the other has none'
        return 'no dates, but the context is not affirmed or historical'
    if a.page == b.page:
        return 'the same page (two rows of one page stay two)'
    return 'mergeable by every test (merged elsewhere, or order of clustering)'


def entry_reason(first, other, documents):
    """Why the entry `other` (all its mentions) is not joined to the entry `first`: policy.run puts a mention in a group only when it is on no page of the group and is
    mergeable with every member, so the first member pair that fails gives the reason."""
    pages = {m.page for m in first}
    if any(n.page in pages for n in other):
        return 'the same page (two rows of one page stay two)'
    for m in first:
        for n in other:
            r = reason(m, n, documents)
            if not r.startswith('mergeable by every test'):
                return r
    return 'mergeable by every test (the order policy.run clusters in)'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('before')
    ap.add_argument('after')
    ap.add_argument('--set', default='dev')
    a = ap.parse_args()
    T = {tag: collections.Counter() for tag in ('before', 'after')}
    why = {tag: collections.Counter() for tag in ('before', 'after')}
    print(f'{"packet":10s}' + ''.join(f'| {tag:^66s}' for tag in ('before', 'after')))
    print(f'{"":10s}' + ''.join('| facts entries names(all/affirmed) review-res accepted-res' for _ in range(2)))
    for path in sorted(glob.glob(os.path.join(a.after, a.set, '*', 'run.json'))):
        name = os.path.basename(os.path.dirname(path))
        line = f'{name[:8]:10s}'
        for tag, root in (('before', a.before), ('after', a.after)):
            folder = os.path.join(root, a.set, name)
            facts = facts_of(folder)
            docs = {d['doc_id'] for d in load(os.path.join(folder, 'documents.json'))}
            entries = {}
            for f in facts:
                entries.setdefault(f.merge_id or f.fact_id, []).append(f)
            names = {policy.name_key(f.value.get('name') or f.source_text) for f in facts}
            aff = {policy.name_key(f.value.get('name') or f.source_text) for f in facts if f.context == 'affirmed'}
            res = {}
            for bundle in ('review_bundle.json', 'bundle.json'):
                p = os.path.join(folder, bundle)
                res[bundle] = sum(e['resource']['resourceType'] == 'AllergyIntolerance' for e in load(p)['entry']) if os.path.exists(p) else 0
            line += f'| {len(facts):5d} {len(entries):7d} {len(names):5d}/{len(aff):<5d}      {res["review_bundle.json"]:5d} {res["bundle.json"]:8d}  '
            T[tag].update(facts=len(facts), entries=len(entries), review=res['review_bundle.json'], accepted=res['bundle.json'])
            T[tag]['names (all contexts, summed per packet)'] += len(names)
            T[tag]['names (affirmed, summed per packet)'] += len(aff)
            by_name = collections.defaultdict(list)
            for key, group in entries.items():
                head = min(group, key=lambda f: (f.page, f.span_start))
                by_name[policy.name_key(head.value.get('name') or head.source_text)].append((head, group))
            for n, found in by_name.items():
                found.sort(key=lambda hg: (hg[0].page, hg[0].span_start))
                first = found[0][1]
                for head, group in found[1:]:
                    why[tag][entry_reason(first, group, docs)] += 1
        print(line)
    print()
    for tag in ('before', 'after'):
        c = T[tag]
        print(f'{tag}: allergy facts {c["facts"]}; entries after merging repeats {c["entries"]}; different allergies, summed over packets (all contexts) {c["names (all contexts, summed per packet)"]}, '
              f'(affirmed) {c["names (affirmed, summed per packet)"]}; AllergyIntolerance in review bundles {c["review"]}, in accepted bundles {c["accepted"]}')
        print(f'  extra entries of a name that already has an entry, by the first rule that keeps them apart ({sum(why[tag].values())}):')
        for k, v in why[tag].most_common():
            print(f'     {v:4d}  {k}')


if __name__ == '__main__':
    main()
