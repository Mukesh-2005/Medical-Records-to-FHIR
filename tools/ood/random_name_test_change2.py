"""Phase 4 item 1, change 2: the random-name test for R1 and R2 (docs/phase4_item1_change2_design.md, section 7). One seed, run once; counts only (the names go to --private).

    python tools/ood/random_name_test_change2.py --seed <seed> --private <file outside the repo> [--sample 300]

Names: names the built lists hold and no dev or own key holds (the social-group names left out), 300 conditions and 300 procedures; one-word condition names of 5 or more letters. Families:
  1. R1 lines (mark: at least 90% of the name lines found as a fact of the right kind, for conditions and for procedures): "<Section> <word>:" over the grid (section word) x (the ten R1 words),
     then three names as items (bullet and plain lines alternate). The same lines with R1 off are printed beside it. The reversed order "<word> <Section>:" is reported, not marked.
  2. R1 limit lines (reported): the same with words that are not in the R1 list ("carried out", "reviewed", "summary of").
  3. R2 lines (marks: at least 90% found as an affirmed condition; with the date, the status or both left out: 0 found): "<date> <name> <status>".
  4. Traps (mark: no more pages with a fact than with both rules off in the same run; a family with 0 pages today stays 0): the change2_traps pages with this seed.
  5. Controls (mark: not below with both rules off): names the lists hold, change 1's cue and list lines; negation or family lines: 0 made an affirmed condition.
Written after the build and AFTER the owner gave the seed (the design said before): nothing in it depends on the seed and no seed result was seen while writing it."""
import argparse
import collections
import glob
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
import fact_rules as R
import name_list_design as D
import change2_traps as TR
from extractor import blocks as B
from extractor import mentions

COND_SECTIONS = ['diagnoses', 'problems', 'conditions', 'diagnosis']
PROC_SECTIONS = ['procedures', 'surgeries', 'operations', 'procedure']
LIMIT_WORDS = ['carried out', 'reviewed', 'summary of']
STATUS = ['active', 'chronic', 'resolved', 'inactive', 'confirmed', 'completed']
DATE = '2021-03-04'


def switches(r1, r2):
    os.environ['CHANGE2_R1'] = '1' if r1 else '0'
    os.environ['CHANGE2_R2'] = '1' if r2 else '0'


def facts_in(names, text):
    specs, _, _ = mentions.find(text, names, B.find_blocks(text, names.is_item), (), taken=[])
    return specs


def found(names, text, kind, key):
    """True when the text makes an affirmed fact of this kind with this name."""
    return any(s['kind'] == kind and s['context'] == 'affirmed' and R.name_key(s['name'], kind) == key for s in facts_in(names, text))


def r1_text(heading, group, index=0):
    """A heading and its names as items, bullet and plain lines alternating."""
    return heading + '\n' + ''.join(('- ' if (index + i) % 2 == 0 else '') + n.capitalize() + '\n' for i, n in enumerate(group))


def r1_family(names, pool, kind, words, reverse=False):
    sections = COND_SECTIONS if kind == 'condition' else PROC_SECTIONS
    grid = [(s, w) for s in sections for w in words]
    C = collections.Counter()
    for g in range(0, len(pool), 3):
        group = pool[g:g + 3]
        s, w = grid[(g // 3) % len(grid)]
        heading = (f'{w.capitalize()} {s}:' if reverse else f'{s.capitalize()} {w}:')
        text = r1_text(heading, group, g // 3)
        for n in group:
            C['names'] += 1
            C['found'] += found(names, text, kind, n)
    return C


def r2_family(names, words):
    C = collections.Counter()
    for i, w in enumerate(words):
        st = STATUS[i % len(STATUS)]
        for label, line in (('full', f'{DATE} {w.capitalize()} {st}'), ('no date', f'{w.capitalize()} {st}'), ('no status', f'{DATE} {w.capitalize()}'), ('neither', w.capitalize())):
            C[label, 'lines'] += 1
            C[label, 'found'] += found(names, line + '\n', 'condition', w)
    return C


def sample(names, W, exclude, seed, size):
    rnd = random.Random(seed)
    pool = {}
    for kind in ('condition', 'procedure'):
        social = set(W[kind]['social'])
        cand = sorted(n for n in names.lists[kind] if n not in exclude and n not in social and 3 <= len(n) <= 60 and len(n.split()) <= 8)
        rnd.shuffle(cand)
        pool[kind] = cand[:size]
        pool[kind + ' control'] = cand[size:size + size // 3]
    one = sorted(n for n in names.lists['condition'] if ' ' not in n and len(n) >= 5 and n not in exclude and n not in set(W['condition']['social']))
    rnd.shuffle(one)
    pool['one_word'] = one[:size // 2]
    return pool


def pct(c, a='found', b='names'):
    return 100 * c[a] / max(1, c[b])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, required=True)
    ap.add_argument('--private', required=True)
    ap.add_argument('--sample', type=int, default=300)
    a = ap.parse_args()
    if os.path.commonpath([os.path.abspath(a.private), D.ROOT]) == D.ROOT:
        sys.exit('STOPPED: the private file must lie outside the repository')
    names = mentions.Names()
    W = D.load()
    exclude = set()
    for pk, gd in (('data/eval/dev_ood/packets', 'gold_facts_v2.json'), ('data/data/own_packets/own_clean', 'gold_facts.json')):
        for folder in glob.glob(os.path.join(pk, '*')):
            g = os.path.join(folder, gd)
            if os.path.exists(g):
                for f in json.load(open(g, encoding='utf-8'))['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(R.name_key(n, f['kind']))
    pool = sample(names, W, exclude, a.seed, a.sample)
    with open(a.private, 'a', encoding='utf-8') as f:
        f.write(f'\nRANDOM SAMPLE of the change 2 test (seed {a.seed}); never commit\n')
        for k, v in pool.items():
            for n in v:
                f.write(f'{k}\t{n}\n')
    print(f'=== random-name test for R1 and R2, seed {a.seed}, run once (names not in dev or own keys); sizes: ' + ', '.join(f'{k} {len(v)}' for k, v in pool.items()))
    ok = []

    def mark(label, good, text):
        ok.append(good)
        print(f'{label}: {text} -> {"MET" if good else "MISSED"}')

    print('\n-- 1. R1 lines: names under "<Section> <word>:" (ten R1 words)')
    res = {}
    for setting, (r1, r2) in (('R1 off', (False, False)), ('R1 on', (True, True))):
        switches(r1, r2)
        for kind in ('condition', 'procedure'):
            res[setting, kind] = r1_family(names, pool[kind], kind, sorted(B.RECORD_STATE))
    switches(True, True)
    rev = {kind: r1_family(names, pool[kind], kind, sorted(B.RECORD_STATE), reverse=True) for kind in ('condition', 'procedure')}
    for kind in ('condition', 'procedure'):
        off, on = res['R1 off', kind], res['R1 on', kind]
        print(f'   {kind}: names {on["names"]}; found with R1 off {off["found"]} ({pct(off):.1f}%), with R1 on {on["found"]} ({pct(on):.1f}%); reversed order "<word> <Section>:" (reported) {rev[kind]["found"]} ({pct(rev[kind]):.1f}%)')
        mark(f'   {kind} name lines found with R1 on (mark: at least 90%)', pct(on) >= 90, f'{pct(on):.1f}%')

    print('\n-- 2. R1 limit lines (reported, not marked): words that are NOT in the R1 list')
    switches(True, True)
    for kind in ('condition', 'procedure'):
        for w in LIMIT_WORDS:
            c = r1_family(names, pool[kind], kind, [w])
            print(f'   {kind}, "<Section> {w}:": found {c["found"]} of {c["names"]} ({pct(c):.1f}%)')

    print('\n-- 3. R2 lines: "<date> <one-word name> <status>"')
    switches(False, False)
    base = r2_family(names, pool['one_word'])
    switches(False, True)
    on = r2_family(names, pool['one_word'])
    switches(True, True)
    for label in ('full', 'no date', 'no status', 'neither'):
        print(f'   {label:9s}: lines {on[label, "lines"]}; found with R2 off {base[label, "found"]}, with R2 on {on[label, "found"]} ({100 * on[label, "found"] / max(1, on[label, "lines"]):.1f}%)')
    mark('   full lines found with R2 on (mark: at least 90%)', 100 * on['full', 'found'] / max(1, on['full', 'lines']) >= 90, f'{100 * on["full", "found"] / max(1, on["full", "lines"]):.1f}%')
    for label in ('no date', 'no status', 'neither'):
        mark(f'   "{label}" lines found with R2 on (mark: 0)', on[label, 'found'] == 0, str(on[label, 'found']))

    print('\n-- 4. Traps (the change2_traps pages with this seed)')
    pages = TR.trap_pages(names, exclude, a.seed)
    counts = {}
    for setting, (r1, r2) in (('both off', (False, False)), ('both on', (True, True))):
        switches(r1, r2)
        c = collections.Counter()
        for family, text, existing in pages:
            if not existing:
                c[family] += any(s['kind'] in ('condition', 'procedure') and s['context'] == 'affirmed' for s in facts_in(names, text))
        counts[setting] = c
    for family in sorted({f for f, _, e in pages if not e}):
        print(f'   {family:48s} both off {counts["both off"][family]:3d}, both on {counts["both on"][family]:3d}')
    off_t, on_t = sum(counts['both off'].values()), sum(counts['both on'].values())
    mark('   trap pages with a fact (mark: both on not above both off)', on_t <= off_t, f'both off {off_t}, both on {on_t}')
    new = [f for f in counts['both on'] if counts['both off'][f] == 0 and counts['both on'][f] > 0]
    mark('   families with 0 pages today that get a page (mark: none)', not new, f'{len(new)} ({", ".join(new)})' if new else '0')

    print('\n-- 5. Controls')
    forms = {'condition': D.CUE_LINES + D.LIST_LINES, 'procedure': D.PROC_LINES + D.LIST_LINES}
    ctl = {}
    for setting, (r1, r2) in (('both off', (False, False)), ('both on', (True, True))):
        switches(r1, r2)
        for kind in ('condition', 'procedure'):
            hit = 0
            for n in pool[kind + ' control']:
                hit += any(found(names, tpl.format(n=n.capitalize(), d=DATE) + '\n', kind, n) for tpl in forms[kind])
            ctl[setting, kind] = hit
        neg = collections.Counter()
        for n in pool['condition'][:a.sample // 2]:
            for tpl in D.NEG_LINES:
                specs = facts_in(names, tpl.format(n=n.capitalize()) + '\n')
                neg['lines'] += 1
                neg['made an affirmed condition'] += any(s['kind'] == 'condition' and s['context'] == 'affirmed' for s in specs)
                neg['made a fact not marked negated or family'] += any(s['kind'] in ('condition', 'procedure') and s['context'] not in ('negated', 'family') for s in specs)
        ctl[setting, 'neg'] = neg
    for kind in ('condition', 'procedure'):
        n = len(pool[kind + ' control'])
        mark(f'   {kind} control names found in any line (mark: both on not below both off)', ctl['both on', kind] >= ctl['both off', kind], f'both off {ctl["both off", kind]} of {n}, both on {ctl["both on", kind]} of {n}')
    for setting in ('both off', 'both on'):
        neg = ctl[setting, 'neg']
        print(f'   negation or family lines ({setting}): {neg["lines"]}; made an affirmed condition {neg["made an affirmed condition"]}')
    mark('   negation or family lines made affirmed with both on (mark: 0)', ctl['both on', 'neg']['made an affirmed condition'] == 0, str(ctl['both on', 'neg']['made an affirmed condition']))
    switches(True, True)
    print(f'\nMarks met: {sum(ok)} of {len(ok)}')


if __name__ == '__main__':
    main()
