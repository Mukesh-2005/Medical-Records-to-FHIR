"""Phase 4 item 1, change 3 (heading faults, DESIGN ONLY): simulate the three fixes of docs/phase4_item1_change3_heading_faults_design.md on SAVED page text. Nothing in src/ is changed.

    python tools/ood/change3_sim.py [--seed 20261224] [--variants base,r1off,f1,f2_conditions,f2_any,f3_verified,all]

A variant is the source of src/extractor/mentions.py and blocks.py with a few lines replaced (as in change2_sim.py), compiled as separate modules, run on the pages of run 47 of dev (fixed key)
and own clean, and on the trap pages of change2_traps.py and change3_traps.py. Counts only (the trap headings are invented text and are printed). The pass marks are in the design, section 3,
and were committed before this tool was run."""
import argparse
import collections
import contextlib
import glob
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import change2_sim as C2
import change2_traps as T2
import change3_traps as T3
import fact_rules as R
import match_facts as MF
import miss_causes_p4 as M
import records
from extractor import blocks as B
from extractor import mentions as REAL

F1_HELPER = '''

def _cue_text(text, start, before):
    """Simulation only (F1): the words before a name, without the whole lines above its own line that are heading lines by shape."""
    lo = start - len(before)
    ls = text.rfind('\\n', 0, start) + 1
    if ls <= lo:
        return before
    keep = [l for l in text[lo:ls].split('\\n') if not B.looks_like_heading(l)]
    return (' '.join(keep) + ' ' + text[ls:start]).lower()
'''
F1_PATCH = [("                near = ' '.join(before.split()[-NEAR_WORDS:])\n",
             "                near = ' '.join(before.split()[-NEAR_WORDS:])\n                before_cue = _cue_text(text, c['start'], before) if FLAGS.get('heading_cue') else before\n"),
            ("proc_cue = bool(CUE['procedure'].search(before))", "proc_cue = bool(CUE['procedure'].search(before_cue))"),
            ("cue = bool(CUE['condition'].search(before)) or", "cue = bool(CUE['condition'].search(before_cue)) or")]
F1B_PATCH = [("        dates = find_dates(line)\n        dated = bool(dates) or bool(ANY_DATE.search(line))\n",
              "        if FLAGS.get('heading_line') and B.looks_like_heading(line) and line.rstrip().endswith(':'):       # F1b (simulation only): a heading line holds no entry\n"
              "            offset = line_end + 1\n            continue\n        dates = find_dates(line)\n        dated = bool(dates) or bool(ANY_DATE.search(line))\n")]
F2_OLD = "        for phrase in sorted(phrases, key=len, reverse=True):\n"
F2_NEW = F2_OLD + "            if FLAGS.get('of_after') and f' {phrase} of ' in joined and (FLAGS['of_after'] == 'any' or phrase == 'conditions'):\n                continue\n"

VARIANTS = {
    'base': {},
    'r1off': dict(r1=False),
    'f1': dict(heading_cue=True),
    'f1b': dict(heading_line=True),
    'f2_conditions': dict(of_after='conditions'),
    'f2_any': dict(of_after='any'),
    'f3_verified': dict(label='verified'),
    'all': dict(heading_cue=True, of_after='conditions', label='verified'),
    'f1b+f2': dict(heading_line=True, of_after='conditions'),
}


def make_find(flags):
    if not flags.get('heading_cue') and not flags.get('heading_line'):
        return REAL.find
    src = C2.SRC
    for old, new in (F1_PATCH if flags.get('heading_cue') else F1B_PATCH):
        assert src.count(old) == 1, old[:50]
        src = src.replace(old, new)
    mod = types.ModuleType('mentions_variant3')
    mod.__file__ = os.path.join(ROOT, 'src', 'extractor', 'mentions.py')
    mod.__package__ = 'extractor'
    mod.FLAGS = flags
    exec(compile(src + F1_HELPER, mod.__file__, 'exec'), mod.__dict__)
    return mod.find


def make_blocks(flags):
    if not flags.get('of_after'):
        return B
    assert C2.BLOCKS_SRC.count(F2_OLD) == 1
    mod = types.ModuleType('blocks_variant3')
    mod.__file__ = os.path.join(ROOT, 'src', 'extractor', 'blocks.py')
    mod.__package__ = 'extractor'
    mod.FLAGS = flags
    exec(compile(C2.BLOCKS_SRC.replace(F2_OLD, F2_NEW), mod.__file__, 'exec'), mod.__dict__)
    return mod


@contextlib.contextmanager
def r1(on):
    old = os.environ.get('CHANGE2_R1')
    os.environ['CHANGE2_R1'] = '1' if on else '0'
    try:
        yield
    finally:
        if old is None:
            os.environ.pop('CHANGE2_R1', None)
        else:
            os.environ['CHANGE2_R1'] = old


def blocks_of(text, names, bmod, flags, labelled):
    """The page's blocks. R1 is off for the page when the variant says R1 needs a verified document and the page's document is not."""
    on = flags.get('r1', True) and (labelled or not flags.get('label'))
    with r1(on):
        return bmod.find_blocks(text, names.is_item)


def load_packet(folder, runs, gold):
    P = C2.packet_pages(folder, runs, gold)
    ident = M.J(os.path.join(P['run'], 'identity.json'))
    P['docs'] = ident.get('documents', {})
    return P


def ext_of(P, find, names, bmod, flags, tally=None):
    key = P['key']
    duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
    wrong = set(key.get('wrong_patient_pages', []))
    ext = []
    for p in P['pages']:
        if p['doc_id'] is None or not records.is_read(p['fate']) or P['verdict'].get(p['page']) == 'quarantined':
            continue
        verdict = P['docs'].get(p['doc_id'], 'none')
        blocks = blocks_of(p['text'], names, bmod, flags, verdict == 'verified')
        with r1(flags.get('r1', True)):
            specs, _, _ = find(p['text'], names, blocks, p.get('breaks', ()), taken=P['taken'][p['page']])
        for s in specs:
            if tally is not None:
                tally[s['kind']] += 1
            if s['kind'] not in M.KINDS:
                continue
            page = duplicate_of.get(p['page'], p['page'])
            if page in wrong:
                continue
            ext.append(dict(kind=s['kind'], name=s['name'], value=None, unit=None, date=s['date'], page=page, raw_page=p['page'], context=s['context'], prose=True, start=s['start'],
                            end=s['end'], marks=s['marks'], evidence=s['evidence'], tagged=s['tagged'], verdict=verdict))
    return ext


def trap_counts(pages, find, names, bmod, flags):
    """-> Counter {(family, first line): pages with an affirmed condition or procedure fact}, and pages."""
    C = collections.Counter()
    for family, text, existing in pages:
        labelled = text.startswith('Patient:')
        blocks = blocks_of(text, names, bmod, flags, labelled)
        with r1(flags.get('r1', True)):
            specs, _, _ = find(text, names, blocks, (), taken=[])
        n = any(s['kind'] in M.KINDS and s['context'] == 'affirmed' for s in specs)
        first = next((l for l in text.splitlines() if l.strip() and not l.startswith('Patient:')), '')
        C[family, first, 'pages'] += 1
        C[family, first, 'with a fact'] += n
        C[family, 'ALL', 'pages'] += 1
        C[family, 'ALL', 'with a fact'] += n
    return C


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, default=20261224)
    ap.add_argument('--variants', default=','.join(VARIANTS))
    a = ap.parse_args()
    names = REAL.Names()
    sets = [('dev', 'data/eval/dev_ood/packets', 'data/runs/pipeline_runs_47/dev', 'gold_facts_v2.json'),
            ('own clean', 'data/data/own_packets/own_clean', 'data/runs/pipeline_runs_47/own_clean', 'gold_facts.json')]
    loaded, exclude = [], set()
    for label, pk, runs, gd in sets:
        for folder in sorted(glob.glob(os.path.join(pk, '*'))):
            if os.path.isfile(os.path.join(folder, 'answer_key.json')):
                loaded.append((label, load_packet(folder, runs, gd)))
                for f in loaded[-1][1]['gold']['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(R.name_key(n, f['kind']))
    traps = T2.trap_pages(names, exclude, a.seed) + T3.r1_trap_pages(names, exclude, a.seed) + T3.r1_trap_pages(names, exclude, a.seed, labelled=True)
    chosen = [v for v in a.variants.split(',') if v]
    res, base_credit, r1_gain_pages = {}, {}, collections.Counter()
    for v in chosen:
        flags = VARIANTS[v]
        find, bmod = make_find(flags), make_blocks(flags)
        C = collections.Counter()
        credits = {}
        for label, P in loaded:
            tally = collections.Counter()
            ext = ext_of(P, find, names, bmod, flags, tally)
            for k, n in tally.items():
                C[label, 'all facts', k] += n
            credit, partner, used, special_used = M.credits(P['gold']['facts'], ext)
            gold = {g['id']: g for g in P['gold']['facts'] if g['kind'] in M.KINDS and g.get('context') not in MF.SPECIAL}
            credits[label, id(P)] = (credit, partner, ext)
            C[label, 'rows'] += len(gold)
            C[label, 'found'] += len(credit)
            C[label, 'emitted'] += len(ext)
            C[label, 'used'] += len(used)
            C[label, 'negated or family gold made affirmed'] += sum(1 for i in special_used if ext[i]['context'] == 'affirmed')
            if v in ('base', 'r1off'):
                base_credit[v, label, id(P)] = (set(credit), {gid: ext[i]['verdict'] for gid, i in partner.items()})
            if v != 'base' and ('base', label, id(P)) in base_credit:
                b = base_credit['base', label, id(P)][0]
                C[label, 'lost vs base'] += len(b - set(credit))
                C[label, 'gained vs base'] += len(set(credit) - b)
                Pw = dict(gold=P['gold'], key=P['key'], source=P['source'])
                bext = base_credit.get(('base ext', label, id(P)))
                for i, e in enumerate(ext):
                    if i in used:
                        continue
                    why = M.classify_wrong(e, Pw)
                    C[label, 'wrong not repeat'] += not why.startswith('repeat of a gold fact')
            if v == 'base':
                Pw = dict(gold=P['gold'], key=P['key'], source=P['source'])
                for i, e in enumerate(ext):
                    if i not in used:
                        C[label, 'wrong not repeat'] += not M.classify_wrong(e, Pw).startswith('repeat of a gold fact')
        res[v] = (C, trap_counts(traps, find, names, bmod, flags))
    # R1's own gain and where it sits
    print('=== change 3 simulation on saved text of run 47 (NOT blind; src unchanged); counts only')
    if 'base' in res and 'r1off' in res:
        for label in ('dev', 'own clean'):
            gain = 0
            where = collections.Counter()
            for (v, lab, pid), (found_on, verd) in base_credit.items():
                if v == 'base' and lab == label:
                    off = base_credit['r1off', lab, pid][0]
                    for gid in found_on - off:
                        where[verd.get(gid, 'none')] += 1
                        gain += 1
            print(f'R1 own gain on {label}: {gain} rows; document identity verdict of the page that gives each: {dict(where)}')
    b = res['base'][0]
    for label in ('dev', 'own clean'):
        print(f'\n-- {label}: rows {b[label, "rows"]}')
        print(f'{"variant":15s}{"found":>6s}{"lost":>6s}{"gained":>7s}{"emit":>6s}{"used":>6s}{"prec%":>7s}{"newWrong":>9s}{"neg/fam->aff":>13s}')
        for v in chosen:
            C = res[v][0]
            nw = C[label, 'wrong not repeat'] - b[label, 'wrong not repeat']
            print(f'{v:15s}{C[label, "found"]:6d}{C[label, "lost vs base"]:6d}{C[label, "gained vs base"]:7d}{C[label, "emitted"]:6d}{C[label, "used"]:6d}{100 * C[label, "used"] / max(1, C[label, "emitted"]):7.1f}{nw:9d}{C[label, "negated or family gold made affirmed"]:13d}')
    print('\n-- facts of every kind the mention step emits on the saved pages (variant minus base); a kind other than condition or procedure that goes down is a loss outside the rows')
    for label in ('dev', 'own clean'):
        kinds = sorted({k[2] for v in chosen for k in res[v][0] if k[0] == label and k[1] == 'all facts'})
        print(f'{label}: base ' + ', '.join(f'{k} {b[label, "all facts", k]}' for k in kinds))
        for v in chosen:
            if v != 'base':
                print(f'   {v:15s}' + ', '.join(f'{k} {res[v][0][label, "all facts", k] - b[label, "all facts", k]:+d}' for k in kinds))
    if 'r1off' in res and 'f3_verified' in res:
        for label in ('dev', 'own clean'):
            on, off, f3 = (res[v][0][label, 'found'] for v in ('base', 'r1off', 'f3_verified'))
            print(f'R1 gain kept by F3 on {label}: base {on}, R1 off {off}, F3 {f3}: kept {f3 - off} of {on - off}')
    print('\n-- trap pages with an affirmed condition or procedure fact (pages with a fact / pages)')
    keys = sorted({(k[0], k[1]) for v in chosen for k in res[v][1]})
    print(f'{"family / first line":78s}' + ''.join(f'{v[:13]:>14s}' for v in chosen))
    for fam, first in keys:
        if first == 'ALL' or fam.startswith('heading with a section word') or fam.startswith('R1 word'):
            short = ('R1 trap' + (', WITH label' if 'label' in fam else ', no label')) if fam.startswith('R1 word') else fam[:30]
            print(f'{(short + " | " + first)[:78]:78s}' + ''.join(f'{res[v][1][fam, first, "with a fact"]:>9d}/{res[v][1][fam, first, "pages"]:<4d}' for v in chosen))


if __name__ == '__main__':
    main()
