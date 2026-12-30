"""Phase 4 item 1, change 1 (cause d): DESIGN MEASUREMENTS for widening the name list by SNOMED's own concept class. Measuring only, no pipeline change.

    python tools/ood/name_list_design.py --private <file outside the repo> [--seed N] [--sample N]

What it counts (counts only; names go to the private file):
  1. the Athena concept classes against the OMOP domains (which concepts the domain keeps out of the lists);
  2. the widened lists: condition = SNOMED class Disorder or Clinical Finding (domains Race and Gender left out), procedure = class Procedure, any domain.
     "Social or administrative" = a descendant of SNOMED's own top-level concepts "Social context finding" or "Administrative statuses" (by CONCEPT_ANCESTOR),
     chosen from the SNOMED hierarchy before any dev name was looked at;
  3. on dev (fixed key) and own clean: of the rows missed for cause d, how many the widened list covers (rows and different names), and what happens when the
     extractor's own `mentions.find` is run on the saved pages with the widened list: rows newly found, new facts that no gold row uses (new wrong facts), split
     by clinical / social-or-administrative, by kind, by the rule that made them, by one-word names, by context; and whether any old fact disappears;
  4. a dry run of the random-name test (fixed seed, invented lines, SNOMED names that are not in dev or own keys) and of trap lines.
The widened lists are cached outside the repository (never committed, like the Athena lists).
"""
import argparse
import collections
import csv
import glob
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'src'))
import fact_rules as R
import miss_causes_p4 as M
import paths
import s4_code
from extractor import blocks as B
from extractor import mentions
import records

csv.field_size_limit(1 << 24)
CACHE = 'data/runs/p4_item1/widened_lists.json'
COND_CLASSES = {'Disorder', 'Clinical Finding'}
LEFT_OUT_DOMAINS = {'Race', 'Gender'}
SOCIAL_TOPS = ('Social context finding', 'Administrative statuses')
KINDS = M.KINDS


def norm(name):
    return ' '.join(re.findall(r'[a-z0-9]+', str(name).lower()))


def strip_norm(name):
    return ' '.join(re.findall(r'[a-z0-9]+', s4_code.SNOMED_TAG.sub('', str(name)).lower()))


# ---------------------------------------------------------------- 1 and 2: the lists
def build():
    root = paths.get('athena')
    info, table = {}, collections.Counter()
    with open(os.path.join(root, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['vocabulary_id'] == 'SNOMED' and not r['invalid_reason']:
                info[r['concept_id']] = (r['concept_name'], r['concept_class_id'], r['domain_id'])
                table[r['concept_class_id'], r['domain_id']] += 1
    cond_ids = {i for i, (n, c, d) in info.items() if c in COND_CLASSES and d not in LEFT_OUT_DOMAINS}
    proc_ids = {i for i, (n, c, d) in info.items() if c == 'Procedure'}
    current_cond = {i for i, (n, c, d) in info.items() if d == 'Condition'}
    current_proc = {i for i, (n, c, d) in info.items() if d == 'Procedure'}
    tops = {i for i, (n, c, d) in info.items() if n in SOCIAL_TOPS and c == 'Clinical Finding'}
    social_ids = set(tops)
    with open(os.path.join(root, 'CONCEPT_ANCESTOR.csv'), encoding='utf-8', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        next(rd)
        for a, d, mn, mx in rd:
            if a in tops:
                social_ids.add(d)
    out = dict(table={f'{c}|{d}': n for (c, d), n in table.items()}, tops=sorted(tops))
    for kind, ids, current in (('condition', cond_ids, current_cond), ('procedure', proc_ids, current_proc)):
        out[kind] = dict(official=sorted({norm(info[i][0]) for i in ids} - {''}),
                         new_official=sorted({norm(info[i][0]) for i in ids - current} - {norm(info[i][0]) for i in current} - {''}),
                         social=sorted({norm(info[i][0]) for i in ids & social_ids} - {''}))
    syn = collections.defaultdict(set)
    want = {i: k for k, ids in (('condition', cond_ids), ('procedure', proc_ids)) for i in ids}
    syn_social = set()
    with open(os.path.join(root, 'CONCEPT_SYNONYM.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['language_concept_id'] == '4180186' and r['concept_id'] in want:
                n = strip_norm(r['concept_synonym_name'])
                if n:
                    syn[want[r['concept_id']]].add(n)
                    if r['concept_id'] in social_ids:
                        syn_social.add(n)
    for kind in KINDS:
        out[kind]['synonyms'] = sorted(syn[kind] - set(out[kind]['official']))
    out['syn_social'] = sorted(syn_social)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, 'w', encoding='utf-8'))
    return out


def load():
    return json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else build()


def make_names(base_lists, W, synonyms):
    lists = {k: set(v) for k, v in base_lists.items()}
    for kind in KINDS:
        lists[kind] |= set(W[kind]['official'])
        if synonyms:
            lists[kind] |= set(W[kind]['synonyms'])
    return mentions.Names(lists=lists)


# ---------------------------------------------------------------- 3: coverage and simulation
def read_pages(P):
    for n, p in P['pages'].items():
        if p['doc_id'] is None or not records.is_read(p['fate']):
            continue
        if P['verdict'].get(n) == 'quarantined' or n in set(P['key'].get('wrong_patient_pages', [])):
            continue
        yield n, p


def simulate(P, names_w, social):
    """New specs from the widened list, matched with the gold again. -> dict of counts and lists of new facts (kind, name, page, context, method)."""
    new, lost, replaced = [], 0, 0
    for n, p in read_pages(P):
        specs, _, _ = mentions.find(p['text'], names_w, p['blocks'], p.get('breaks', ()), taken=P['taken_of'].get(n, []))
        old = P['mention_old'].get(n, set())
        got = {(r['start'], r['end'], r['kind']) for r in specs}
        lost += len(old - got)
        replaced += sum(1 for (a, b, k) in old - got if any(r['start'] < b and a < r['end'] for r in specs))
        for r in specs:
            if (r['start'], r['end'], r['kind']) not in old and r['kind'] in KINDS:
                page = P['duplicate_of'].get(n, n)
                new.append(dict(kind=r['kind'], name=r['name'], page=page, raw_page=n, context=r['context'], method='mention: ' + r['evidence'] + (', printed tag' if r['tagged'] else ''),
                                start=r['start'], end=r['end'], date=r['date'], value=None, unit=None, prose=True, marks=r['marks'], status=None))
    ext2 = P['ext'] + new
    credit2, partner2, used2, special2 = M.credits(P['gold']['facts'], ext2)
    gained = [g for g in P['gold']['facts'] if g['id'] in credit2 and g['id'] not in P['credit']]
    base = len(P['ext'])
    new_used = [i - base for i in used2 if i >= base]
    wrong = [new[i] for i in range(len(new)) if (base + i) not in used2]
    return dict(new=new, lost=lost, replaced=replaced, gained=gained, wrong=wrong, new_used=new_used, lost_credit=[g for g in P['gold']['facts'] if g['id'] in P['credit'] and g['id'] not in credit2])


def run_set(label, packets, runs, gold_name, names0, W, base_lists, ix, social_names, out_priv):
    folders = sorted(d for d in glob.glob(os.path.join(packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    res = {}
    names_a, names_b = make_names(base_lists, W, False), make_names(base_lists, W, True)
    cov = collections.Counter()
    covnames = collections.defaultdict(set)
    total_rows, missed_d = 0, []
    before, all_names = set(), set()
    rows_before = used_before = emitted_before = 0
    sim = {'A': collections.defaultdict(list), 'B': collections.defaultdict(list)}
    simstat = {'A': collections.Counter(), 'B': collections.Counter()}
    off = {'A': set(W['condition']['official']) | set(W['procedure']['official']), 'B': None}
    for n, folder in enumerate(folders, 1):
        P = M.packet_rows(folder, runs, gold_name, names0, n, ix)
        gold = [g for g in P['gold']['facts'] if g['kind'] in KINDS and g.get('context') not in M.MF.SPECIAL]
        total_rows += len(gold)
        rows_before += sum(1 for g in gold if g['id'] in P['credit'])
        used_before += len(P['used'])
        emitted_before += len(P['ext'])
        for g in gold:
            nm0 = (g['kind'], M.R.name_key(g['name'], g['kind']))
            all_names.add(nm0)
            if g['id'] in P['credit']:
                before.add(nm0)
        for g in P['missed']:
            c, detail, rule = M.classify_row(g, P, names0, ix)
            if c != 'd':
                continue
            pf = rule[1]
            nm = M.R.name_key(g['name'], g['kind'])
            sets = {'official': set(W[g['kind']]['official']), 'synonym': set(W[g['kind']]['synonyms'])}
            how = 'official' if pf in sets['official'] else 'synonym' if pf in sets['synonym'] else 'none'
            soc = pf in set(W[g['kind']]['social']) or pf in set(W['syn_social'])
            missed_d.append((g['kind'], nm, pf, how, soc))
        for tag, names_w in (('A', names_a), ('B', names_b)):
            r = simulate(P, names_w, social_names)
            st = simstat[tag]
            st['lost old mention specs'] += r['lost']
            st['of those replaced by a longer or different name at the same place'] += r['replaced']
            st['gold rows newly found'] += len(r['gained'])
            st['gold rows no longer found'] += len(r['lost_credit'])
            for g in r['gained']:
                sim[tag]['gained'].append((g['kind'], M.R.name_key(g['name'], g['kind']), M.R.name_key(g['name'], g['kind']) in social_names))
                sim[tag]['gained_printed'].append((g['kind'], M.R.name_key(g['name'], g['kind'])))
            st['new facts'] += len(r['new'])
            st['new facts used by a gold row'] += len(r['new_used'])
            for x in r['wrong']:
                k = M.R.name_key(x['name'], x['kind'])
                rel = M.classify_wrong(dict(x, page=x['page']), P)
                sim[tag]['wrong'].append(dict(kind=x['kind'], name=k, social=k in social_names, context=x['context'], method=x['method'].replace(', printed tag', ''),
                                              one_word=' ' not in k, rel=rel, tagged='printed tag' in x['method'], packet=n))
        print(f'  {label}: simulated {n} of {len(folders)}', flush=True)
    return dict(total_rows=total_rows, missed_d=missed_d, sim=sim, simstat=simstat, before=before, all_names=all_names, rows_before=rows_before, used_before=used_before, emitted_before=emitted_before)


def groups_of(names_by_kind, W):
    """{kind: Counter(top-level group -> different names)} from CONCEPT.csv and CONCEPT_ANCESTOR.csv (condition: children of Clinical finding and Disease; procedure: children of Procedure)."""
    root = paths.get('athena')
    want = {k: set(v) for k, v in names_by_kind.items()}
    ids = collections.defaultdict(lambda: collections.defaultdict(set))   # kind -> name -> ids
    info, root_id, cd = {}, {}, {}
    with open(os.path.join(root, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['vocabulary_id'] != 'SNOMED' or r['invalid_reason']:
                continue
            info[r['concept_id']] = r['concept_name']
            cd[r['concept_id']] = (r['concept_class_id'], r['domain_id'])
            n = norm(r['concept_name'])
            for kind in want:
                if n in want[kind] and r['concept_class_id'] in (COND_CLASSES if kind == 'condition' else {'Procedure'}):
                    ids[kind][n].add(r['concept_id'])
            if r['concept_name'] in ('Clinical finding', 'Procedure') and r['concept_class_id'] in ('Clinical Finding', 'Procedure'):
                root_id[r['concept_name']] = r['concept_id']
    tops = {'condition': root_id['Clinical finding'], 'procedure': root_id['Procedure']}
    need = {i for k in ids for v in ids[k].values() for i in v}
    kids = {'condition': set(), 'procedure': set()}
    path = collections.defaultdict(set)
    with open(os.path.join(root, 'CONCEPT_ANCESTOR.csv'), encoding='utf-8', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        next(rd)
        for a, d, mn, mx in rd:
            if mn == '1' and a == tops['condition']:
                kids['condition'].add(d)
            elif mn == '1' and a == tops['procedure']:
                kids['procedure'].add(d)
    allkids = kids['condition'] | kids['procedure']
    with open(os.path.join(root, 'CONCEPT_ANCESTOR.csv'), encoding='utf-8', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        next(rd)
        for a, d, mn, mx in rd:
            if d in need and a in allkids:
                path[d].add(a)
    out = {}
    for kind in want:
        c = collections.Counter()
        for n, idset in ids[kind].items():
            g = {info[a] for i in idset for a in path.get(i, ())} or {'(a Disorder concept: under Disease, not a finding group)' if kind == 'condition' else '(no top group)'}
            for x in g:
                c[x] += 1
        out[kind] = c
        cc = collections.Counter()
        for n, idset in ids[kind].items():
            for x in {cd[i] for i in idset}:
                cc[x[0] + ' / ' + x[1]] += 1
        out[kind + ' class/domain'] = cc
        out[kind + ' by name'] = {n: {cd[i] for i in idset} for n, idset in ids[kind].items()}
    return out


def bucket(kind, cdset):
    """Where a new name sits in SNOMED, by structure only: class and OMOP domain (a name with several concepts takes the most clinical)."""
    if kind == 'condition':
        if any(c == 'Disorder' for c, d in cdset):
            return 'Disorder (any domain)'
        if any(d in ('Condition', 'Measurement') for c, d in cdset):
            return 'Clinical Finding, domain Condition or Measurement'
        return 'Clinical Finding, domain Observation'
    if any(d == 'Procedure' for c, d in cdset):
        return 'Procedure, domain Procedure'
    return 'Procedure, domain ' + sorted({d for c, d in cdset})[0] if cdset else 'Procedure, unknown'


def reference_social():
    root = paths.get('athena')
    ids, cd = {}, {}
    with open(os.path.join(root, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['vocabulary_id'] != 'SNOMED' or r['invalid_reason']:
                continue
            cd[r['concept_id']] = (r['concept_name'], r['concept_class_id'], r['domain_id'])
    test = {i for i, (n, c, d) in cd.items() if c == 'Clinical Finding' and re.search(r'\b(employment|employed|education|educational|occupation|occupational|school)\b', n.lower())}
    top = next(i for i, (n, c, d) in cd.items() if n == 'Clinical finding' and c == 'Clinical Finding')
    kids, groups = set(), collections.Counter()
    with open(os.path.join(root, 'CONCEPT_ANCESTOR.csv'), encoding='utf-8', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        next(rd)
        rows = [(a, d) for a, d, mn, mx in rd if mn == '1' and a == top]
    kids = {d for a, d in rows}
    seen = collections.defaultdict(set)
    with open(os.path.join(root, 'CONCEPT_ANCESTOR.csv'), encoding='utf-8', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        next(rd)
        for a, d, mn, mx in rd:
            if d in test and a in kids:
                seen[d].add(cd[a][0])
    for d, g in seen.items():
        for x in g:
            groups[x] += 1
    return dict(n=len(test), domain=dict(collections.Counter(cd[i][2] for i in test)), groups=dict(groups.most_common(5)))


def report_set(label, R_):
    print(f'\n=== {label} ===')
    md = R_['missed_d']
    print(f'rows missed for cause d: {len(md)} (different names {len({(k, n) for k, n, *_ in md})}) of {R_["total_rows"]} rows')
    for kind in KINDS:
        rows = [m for m in md if m[0] == kind]
        names = {m[1] for m in rows}
        for how in ('official', 'synonym', 'none'):
            sel = [m for m in rows if m[3] == how]
            soc = [m for m in sel if m[4]]
            print(f'  {kind:10s} printed form is a SNOMED {how:8s} name of the widened list: rows {len(sel):4d} names {len({m[1] for m in sel}):3d}'
                  f'   (of which social or administrative: rows {len(soc)} names {len({m[1] for m in soc})})')
    for tag, label2 in (('A', 'A: official SNOMED names of the class'), ('B', 'B: A plus the English SNOMED synonyms of those concepts')):
        st, s = R_['simstat'][tag], R_['sim'][tag]
        print(f'  -- simulation {label2} (extractor `find` on the saved pages)')
        print(f"     gold rows newly found {st['gold rows newly found']} (clinical {sum(1 for g in s['gained'] if not g[2])}, social or administrative {sum(1 for g in s['gained'] if g[2])}; "
              f"different names {len({(g[0], g[1]) for g in s['gained']})}); gold rows no longer found {st['gold rows no longer found']}; old mention facts that disappear {st['lost old mention specs']} (replaced at the same place: {st['of those replaced by a longer or different name at the same place']})")
        after = R_['before'] | {(k, n) for k, n in s['gained_printed']}
        w = s['wrong']
        nonrep = [x for x in w if not x['rel'].startswith('repeat')]
        cur_rows = sum(1 for _ in [0])
        print(f"     rows found: before {R_['rows_before']} of {R_['total_rows']}, after {R_['rows_before'] + st['gold rows newly found']} ({100 * (R_['rows_before'] + st['gold rows newly found']) / R_['total_rows']:.1f}%); "
              f"different names with a row found: before {len(R_['before'])}, after {len(after)} of {len(R_['all_names'])}")
        print(f"     new wrong facts leaving out repeats of an already credited row: {len(nonrep)} (per newly found row {len(nonrep) / max(1, st['gold rows newly found']):.2f}); "
              f"precision used/emitted before {R_['used_before']}/{R_['emitted_before']} = {100 * R_['used_before'] / R_['emitted_before']:.1f}%, after {R_['used_before'] + st['new facts used by a gold row']}/{R_['emitted_before'] + st['new facts']} = {100 * (R_['used_before'] + st['new facts used by a gold row']) / (R_['emitted_before'] + st['new facts']):.1f}%")
        print(f"     new facts {st['new facts']}: used by a gold row {st['new facts used by a gold row']}, NEW WRONG FACTS (no gold row uses them) {len(w)}, different names {len({(x['kind'], x['name']) for x in w})}")
        for kind in KINDS:
            wk = [x for x in w if x['kind'] == kind]
            clin = [x for x in wk if not x['social']]
            soc = [x for x in wk if x['social']]
            print(f"     {kind:10s} new wrong {len(wk):4d}: clinical {len(clin):4d} (affirmed {sum(1 for x in clin if x['context'] == 'affirmed')}, marked negated or family {sum(1 for x in clin if x['context'] != 'affirmed')}, "
                  f"one-word names {sum(x['one_word'] for x in clin)}); social or administrative {len(soc):4d} (affirmed {sum(1 for x in soc if x['context'] == 'affirmed')})")
        det = collections.Counter(x['rel'] for x in w)
        print('     by relation to the key:')
        for k, v in det.most_common():
            print(f'        {v:4d}  {k}')
        det = collections.Counter((x['method'], x['context']) for x in w)
        print('     by rule and context:', {f'{a} / {b}': n for (a, b), n in det.most_common(8)})
    for tag in ('A',):
        s = R_['sim'][tag]
        gw = groups_of({'condition': {n for k, n in s['gained_printed'] if k == 'condition'} | {x['name'] for x in s['wrong'] if x['kind'] == 'condition'},
                        'procedure': {n for k, n in s['gained_printed'] if k == 'procedure'} | {x['name'] for x in s['wrong'] if x['kind'] == 'procedure'}}, None)
        for kind in KINDS:
            print(f"     SNOMED top-level groups of the new names (gained or wrong), {kind}, different names per group: " + str(dict(gw[kind].most_common(8))))
            print(f"     the same names by SNOMED class / OMOP domain ({kind}; a name counts once per class and domain it has): " + str(dict(gw[kind + ' class/domain'].most_common())))
            bn = gw[kind + ' by name']
            gain = collections.Counter(bucket(kind, bn.get(n, set())) for k, n in s['gained_printed'] if k == kind)
            gainn = collections.defaultdict(set)
            for k, n in s['gained_printed']:
                if k == kind:
                    gainn[bucket(kind, bn.get(n, set()))].add(n)
            wr = collections.Counter(bucket(kind, bn.get(x['name'], set())) for x in s['wrong'] if x['kind'] == kind)
            wrn = collections.defaultdict(set)
            wra = collections.Counter()
            for x in s['wrong']:
                if x['kind'] == kind:
                    b = bucket(kind, bn.get(x['name'], set()))
                    wrn[b].add(x['name'])
                    wra[b] += x['context'] == 'affirmed'
            for b in sorted(set(gain) | set(wr)):
                print(f"        {kind:10s} {b:50s} gold rows newly found {gain[b]:4d} (names {len(gainn[b]):3d}); new wrong facts {wr[b]:4d} (affirmed {wra[b]:4d}, names {len(wrn[b]):3d})")


# ---------------------------------------------------------------- 4: random-name dry run
CUE_LINES = ['Diagnosis: {n}', 'The patient has {n}.', 'Assessment: {n}, stable.', 'History of present illness: {n} noted today.']
PROC_LINES = ['Procedure: {n}', 'The patient underwent {n}.', '{d} {n} COMPLETED', 'Plan: {n} scheduled for next week.']
LIST_LINES = ['PROBLEM LIST\n{n}\n', 'PROBLEM LIST\n{d} {n} Active\n']
TRAPS = ['The {w} of the building was painted last week.', 'Please call the {w} office before noon.', 'Invoice {d}: {w} service fee 40.00.', 'Meeting notes: the {w} budget was reviewed.',
         'Parking is free for visitors at the {w} entrance.', 'Reminder: the {w} form is due on {d}.']
NEG_LINES = ['No {n}.', 'Patient denies {n}.', 'Mother had {n}.']


def random_test(seed, size, W, names0, names_a, names_b, exclude, private):
    rnd = random.Random(seed)
    pool = {}
    for kind in KINDS:
        social = set(W[kind]['social'])
        cur = set(names0.lists[kind])
        cand = sorted(n for n in W[kind]['official'] if n not in exclude and n not in social and n not in cur and 3 <= len(n) <= 60 and len(n.split()) <= 8)
        rnd.shuffle(cand)
        pool[kind] = cand[:size]                                  # NEW names only: not in the current list, so the test measures the widening
        old = sorted(n for n in cur if n not in exclude and 3 <= len(n) <= 60 and len(n.split()) <= 8)
        rnd.shuffle(old)
        pool[kind + ' control'] = old[:size // 3]                 # names already in the list: must not get worse
    soc = sorted(n for n in set(W['condition']['social']) if n not in exclude and n not in set(names0.lists['condition']))
    rnd.shuffle(soc)
    pool['social'] = soc[:max(20, size // 10)]
    one_word = sorted(n for n in W['condition']['official'] if ' ' not in n and len(n) >= 4 and n not in exclude and n not in set(names0.lists['condition']))
    rnd.shuffle(one_word)
    pool['one_word'] = one_word[:size // 2]
    if private:
        with open(private, 'a', encoding='utf-8') as f:
            f.write(f'\nRANDOM SAMPLE (seed {seed}, size {size}); never commit\n')
            for k, v in pool.items():
                for n in v:
                    f.write(f'{k}\t{n}\n')

    def facts_in(names, text):
        b = B.find_blocks(text, names.is_item)
        specs, _, _ = mentions.find(text, names, b, (), taken=[])
        return specs

    out = {}
    for label, names in (('current list', names0), ('A widened', names_a), ('B widened with synonyms', names_b)):
        c = collections.Counter()
        for kind in ('condition', 'procedure', 'condition control', 'procedure control', 'social', 'one_word'):
            for n in pool[kind]:
                k = 'procedure' if kind.startswith('procedure') else 'condition'
                forms = (CUE_LINES if k == 'condition' else PROC_LINES) + LIST_LINES
                hit = {'cue': False, 'list': False}
                for tpl in forms:
                    text = tpl.format(n=n.capitalize(), d='2021-03-04') + '\n'
                    specs = facts_in(names, text)
                    ok = any(s['kind'] == k and M.R.name_key(s['name'], k) == n and s['context'] == 'affirmed' for s in specs)
                    typ = 'list' if tpl in LIST_LINES else 'cue'
                    hit[typ] |= ok
                    c[kind, 'lines'] += 1
                    c[kind, 'lines found'] += ok
                c[kind, 'names'] += 1
                c[kind, 'names found in any line'] += hit['cue'] or hit['list']
                c[kind, 'names found in a cue line'] += hit['cue']
        # traps: ordinary sentences with a name used as an ordinary word, and denied or family lines
        words = pool['one_word'][:size // 2]
        t = collections.Counter()
        for w in words:
            for tpl in TRAPS:
                specs = facts_in(names, tpl.format(w=w, d='2021-03-04') + '\n')
                t['trap lines'] += 1
                t['trap lines with a condition or procedure fact'] += any(s['kind'] in KINDS for s in specs)
        for n in pool['condition'][:size // 2]:
            for tpl in NEG_LINES:
                specs = facts_in(names, tpl.format(n=n.capitalize()) + '\n')
                t['negation or family lines'] += 1
                t['marked negated or family'] += any(s['kind'] == 'condition' and s['context'] in ('negated', 'family') for s in specs)
                t['made an AFFIRMED condition'] += any(s['kind'] == 'condition' and s['context'] == 'affirmed' for s in specs)
        out[label] = (c, t)
    return pool, out


def report_random(pool, out, size):
    print(f"\n=== dry run of the random-name test (names not in dev or own keys; sizes: condition {len(pool['condition'])}, procedure {len(pool['procedure'])}, social or administrative {len(pool['social'])}, one-word {len(pool['one_word'])}) ===")
    for label, (c, t) in out.items():
        print(f'-- {label}')
        for kind in ('condition', 'procedure', 'condition control', 'procedure control', 'social', 'one_word'):
            n = c[kind, 'names']
            print(f"   {kind:10s} names {n:4d}: found in any line {c[kind, 'names found in any line']:4d} ({100 * c[kind, 'names found in any line'] / max(1, n):5.1f}%), "
                  f"in a cue line {c[kind, 'names found in a cue line']:4d} ({100 * c[kind, 'names found in a cue line'] / max(1, n):5.1f}%); lines found {c[kind, 'lines found']} of {c[kind, 'lines']}")
        print(f"   trap lines with a fact: {t['trap lines with a condition or procedure fact']} of {t['trap lines']}; negation or family lines: marked {t['marked negated or family']} of {t['negation or family lines']}, made an AFFIRMED fact {t['made an AFFIRMED condition']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--private', required=True)
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--sample', type=int, default=300)
    ap.add_argument('--rebuild', action='store_true')
    a = ap.parse_args()
    if os.path.commonpath([os.path.abspath(a.private), ROOT]) == ROOT:
        sys.exit('STOPPED: the private file must lie outside the repository')
    if a.rebuild and os.path.exists(CACHE):
        os.remove(CACHE)
    W = load()
    print('-- 1. SNOMED concept class against OMOP domain (valid concepts): what the domain keeps out of the lists')
    t = {tuple(k.split('|')): v for k, v in W['table'].items()}
    for cl in ('Disorder', 'Clinical Finding', 'Procedure', 'Context-dependent', 'Event', 'Morph Abnormality', 'Observable Entity', 'Social Context'):
        by = {d: v for (c, d), v in t.items() if c == cl}
        print(f'   {cl:20s} {sum(by.values()):6d} ' + str(dict(sorted(by.items(), key=lambda x: -x[1]))))
    ref = reference_social()
    print('\n-- reference set for "social findings" built from the owner\'s examples (SNOMED Clinical Finding concepts whose name holds employment, education, occupation, school, employed): '
          f"{ref['n']} concepts; by OMOP domain {ref['domain']}; by top-level group {ref['groups']}")
    base_path = os.path.join(paths.get('athena_tables'), 'clinical_names.json')
    base = json.load(open(base_path, encoding='utf-8'))['lists']
    print('\n-- 2. the lists (different normalised names)')
    for kind in KINDS:
        cur = set(base[kind])
        print(f"   {kind}: current list {len(cur)}; class-selected official names {len(W[kind]['official'])} of which not in the current list {len(set(W[kind]['official']) - cur)}; "
              f"social or administrative among them {len(set(W[kind]['social']))}; English synonyms {len(W[kind]['synonyms'])} more")
    names0 = mentions.Names()
    ix = s4_code.Index()
    social_names = set(W['condition']['social']) | set(W['procedure']['social'])
    exclude = set()
    runs = 'data/runs/pipeline_runs_44'
    sets = [('dev (fixed key)', 'data/eval/dev_ood/packets', runs + '/dev', 'gold_facts_v2.json'),
            ('own clean', 'data/data/own_packets/own_clean', runs + '/own_clean', 'gold_facts.json')]
    for label, pk, rn, gd in sets:
        r = run_set(label, pk, rn, gd, names0, W, base, ix, social_names, a.private)
        report_set(label, r)
        for folder in glob.glob(os.path.join(pk, '*')):
            g = os.path.join(folder, gd)
            if os.path.exists(g):
                for f in json.load(open(g, encoding='utf-8'))['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(R.name_key(n, f['kind']))
    names_a, names_b = make_names(base, W, False), make_names(base, W, True)
    pool, out = random_test(a.seed, a.sample, W, names0, names_a, names_b, exclude, a.private)
    report_random(pool, out, a.sample)


if __name__ == '__main__':
    main()
