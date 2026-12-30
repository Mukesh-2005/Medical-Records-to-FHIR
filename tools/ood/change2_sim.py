"""Phase 4 item 1, change 2 (cause e, DESIGN ONLY): simulate candidate rule changes of mentions.find on SAVED page text. Nothing in src/ is changed.

    python tools/ood/change2_sim.py --private <file outside the repo> [--seed 20261224] [--variants base,one_word,neighbour,run,...]

A variant is the source text of src/extractor/mentions.py with a few lines replaced (see VARIANTS), compiled as a separate module and run on the pages of run 46 of dev
(fixed key) and own clean, exactly as the diagnosis tool replays `find`. Each variant is scored like the build marks (tools/ood/build_marks_p4.py): rows found, rows gained and
lost against `base` (the real find), tagged and untagged apart, different names, facts emitted and used, new wrong facts without repeats, new affirmed condition facts no gold row
uses, visit-type lines; then the trap pages of tools/ood/change2_traps.py (M3). Counts only; names go to --private."""
import argparse
import collections
import glob
import hashlib
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import fact_rules as R
import match_facts as MF
import miss_causes_p4 as M
import score_facts as SF
import change2_traps as T
import records
from extractor import blocks as B
from extractor import mentions as REAL

SRC = open(os.path.join(ROOT, 'src', 'extractor', 'mentions.py'), encoding='utf-8').read()
BLOCKS_SRC = open(os.path.join(ROOT, 'src', 'extractor', 'blocks.py'), encoding='utf-8').read()
BLOCKS_FALLBACK = '''

def _fallback(words, flags):
    """Simulation only: a heading that is not a standard section name but holds a section word of the problem or procedure sections takes that section.
    'any': the phrase may stand anywhere in the heading; 'edge': it must be the first or the last words of the heading."""
    mode = flags.get('heading')
    if not mode:
        return None
    for name, phrases in VOCAB['categories']:
        if name not in ('problems', 'procedures'):
            continue
        for phrase in phrases:
            pw = phrase.split()
            n = len(pw)
            for i in range(len(words) - n + 1):
                if words[i:i + n] == pw and (mode == 'any' or i == 0 or i + n == len(words)):
                    return name
    return None
'''


QUAL_WORDS = ['performed', 'documented', 'recorded', 'listed', 'done', 'completed', 'confirmed', 'final', 'principal', 'file']     # general record-state words; chosen AFTER seeing which headings the sets print (disclosed)


def make_blocks(flags):
    if not flags.get('heading') and not flags.get('qualifiers'):
        return None
    old = "                return name\n    return None\n"
    assert BLOCKS_SRC.count(old) == 1
    src = BLOCKS_SRC.replace(old, "                return name\n    return _fallback(words, FLAGS)\n")
    if flags.get('qualifiers'):
        q = "QUALIFIERS = set(VOCAB['qualifiers'])"
        assert src.count(q) == 1
        src = src.replace(q, q + " | set(FLAGS['qualifiers'])")
    mod = types.ModuleType('blocks_variant')
    mod.__file__ = os.path.join(ROOT, 'src', 'extractor', 'blocks.py')
    mod.__package__ = 'extractor'
    mod.FLAGS = flags
    exec(compile(src + BLOCKS_FALLBACK, mod.__file__, 'exec'), mod.__dict__)
    return mod

HELPERS = '''

def _bare_lines(text, names, breaks):
    """Lines (their start offsets) whose cell is only a vocabulary name of the condition or procedure list (two words or more) plus bullet, date, status: a bare list item."""
    out, offset = set(), 0
    for line in text.split('\\n'):
        for a, b in _cells(line, offset, breaks):
            cell = text[a:b]
            if LABEL.match(B.BULLET.sub('', cell.lstrip(' |'))):
                continue
            for c in candidates(text, a, b, names):
                if not (c['lists'] & {'condition', 'procedure'}) or ' ' not in c['key'] or c['key'] in NOT_A_NAME or B.category(c['key']):
                    continue
                if not _rest_of(text[a:c['start']]) and len(_rest_of(text[c['end']:b])) <= TAIL_WORDS:
                    out.add(offset)
        offset += len(line) + 1
    return out


def _line_starts(text):
    out, offset = [], 0
    for line in text.split('\\n'):
        out.append((offset, line))
        offset += len(line) + 1
    return out


def _context(text, names, blocks, breaks, taken, flags):
    """{'near': {kind: line offsets within NEAR lines of a list entry the old rules found}, 'run': line offsets in a run of RUN or more lines that are bare items or old entries}."""
    ctx = dict(near={'condition': set(), 'procedure': set()}, run=set())
    lines = _line_starts(text)
    index = {o: i for i, (o, _) in enumerate(lines)}
    base, _, _ = _real_find(text, names, blocks, breaks, taken)
    entry_lines = {'condition': set(), 'procedure': set()}
    for s in base:
        if s['kind'] in entry_lines and s['evidence'] in ('heading', 'line with date', 'line with date or status'):
            o = text.rfind('\\n', 0, s['start']) + 1
            entry_lines[s['kind']].add(o)
    if flags.get('neighbour'):
        k = flags['neighbour']
        for kind, offs in entry_lines.items():
            for o in offs:
                i = index[o]
                seen = 0
                for j in range(i - 1, -1, -1):                           # up to k non-blank lines above and below
                    if lines[j][1].strip():
                        ctx['near'][kind].add(lines[j][0])
                        seen += 1
                        if seen == k:
                            break
                seen = 0
                for j in range(i + 1, len(lines)):
                    if lines[j][1].strip():
                        ctx['near'][kind].add(lines[j][0])
                        seen += 1
                        if seen == k:
                            break
    if flags.get('run'):
        bare = _bare_lines(text, names, breaks)
        listish = bare | entry_lines['condition'] | entry_lines['procedure']
        i = 0
        while i < len(lines):
            if lines[i][0] in listish:
                j = i
                while j + 1 < len(lines) and lines[j + 1][0] in listish:
                    j += 1
                if j - i + 1 >= flags['run']:
                    ctx['run'].update(lines[x][0] for x in range(i, j + 1))
                i = j + 1
            else:
                i += 1
    return ctx


def _bare_ok(ctx, kind, offset, flags):
    return (bool(flags.get('neighbour')) and offset in ctx['near'][kind]) or (bool(flags.get('run')) and offset in ctx['run'])
'''

PATCH = [
    ("    bounds = sentence_bounds(text)\n",
     "    bounds = sentence_bounds(text)\n    ctx = _context(text, names, blocks, breaks, taken, FLAGS) if (FLAGS.get('neighbour') or FLAGS.get('run')) else None\n"),
    ("                        elif item and dated:\n                            kind, evidence, confidence = 'procedure', 'line with date', WEAK\n",
     "                        elif item and dated:\n                            kind, evidence, confidence = 'procedure', 'line with date', WEAK\n"
     "                        elif ctx is not None and item and _bare_ok(ctx, 'procedure', offset, FLAGS):\n                            kind, evidence, confidence = 'procedure', 'bare list item', WEAK\n"),
    ("                        elif item and not single and (dated or status):\n                            kind, evidence, confidence = 'condition', 'line with date or status', WEAK\n",
     "                        elif item and not single and (dated or status):\n                            kind, evidence, confidence = 'condition', 'line with date or status', WEAK\n"
     "                        elif FLAGS.get('one_word') and item and single and dated and status and len(key) >= FLAGS['one_word']:\n                            kind, evidence, confidence = 'condition', 'one-word entry with date and status', WEAK\n"
     "                        elif ctx is not None and item and not single and _bare_ok(ctx, 'condition', offset, FLAGS):\n                            kind, evidence, confidence = 'condition', 'bare list item', WEAK\n"),
]

VARIANTS = {
    'base': {},
    'one_word': dict(one_word=5),
    'neighbour': dict(neighbour=2),
    'run': dict(run=3),
    'neighbour+run': dict(neighbour=2, run=3),
    'one_word+neighbour': dict(one_word=5, neighbour=2),
    'one_word+run': dict(one_word=5, run=3),
    'all': dict(one_word=5, neighbour=2, run=3),
    'heading_edge': dict(heading='edge'),
    'heading_any': dict(heading='any'),
    'heading_edge+one_word': dict(heading='edge', one_word=5),
    'qualifiers': dict(qualifiers=QUAL_WORDS),
    'qualifiers+one_word': dict(qualifiers=QUAL_WORDS, one_word=5),
}


def make_find(flags):
    if not flags:
        return REAL.find
    src = SRC
    for old, new in PATCH:
        assert src.count(old) == 1, old[:60]
        src = src.replace(old, new)
    mod = types.ModuleType('mentions_variant')
    mod.__file__ = os.path.join(ROOT, 'src', 'extractor', 'mentions.py')
    mod.__package__ = 'extractor'
    mod.FLAGS = flags
    mod._real_find = REAL.find
    exec(compile(src + HELPERS, mod.__file__, 'exec'), mod.__dict__)
    return mod.find


def packet_pages(folder, runs, gold_name):
    key = M.J(os.path.join(folder, 'answer_key.json'))
    gold = M.J(os.path.join(folder, gold_name))
    fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
    run = os.path.join(runs, fp)
    facts = M.J(os.path.join(run, 'facts.json')) + M.J(os.path.join(run, 'quarantine.json')).get('facts', [])
    pages = M.J(os.path.join(run, 'extract_pages.json'))
    ident = M.J(os.path.join(run, 'identity.json'))
    verdict = {int(k): v for k, v in ident.get('verdict', {}).items()}
    taken = collections.defaultdict(list)
    for f in facts:
        if not str(f.get('extraction_method', '')).startswith('mention:'):
            taken[f['page']].append((f['span_start'], f['span_end'], f['kind']))
    return dict(key=key, gold=gold, run=run, pages=pages, verdict=verdict, taken=taken, tagged=SF.tagged_on_page(gold['facts'], run), source=M.source_names(key))


def ext_of(P, find, names, blocks_mod=None):
    key = P['key']
    duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
    wrong = set(key.get('wrong_patient_pages', []))
    ext = []
    for p in P['pages']:
        if p['doc_id'] is None or not records.is_read(p['fate']) or P['verdict'].get(p['page']) == 'quarantined':
            continue
        blocks = blocks_mod.find_blocks(p['text'], names.is_item) if blocks_mod else p['blocks']
        specs, _, _ = find(p['text'], names, blocks, p.get('breaks', ()), taken=P['taken'][p['page']])
        for s in specs:
            if s['kind'] not in M.KINDS:
                continue
            page = duplicate_of.get(p['page'], p['page'])
            if page in wrong:
                continue
            ext.append(dict(kind=s['kind'], name=p['text'][s['start']:s['end']] if False else s['name'], value=None, unit=None, date=s['date'], page=page, raw_page=p['page'],
                            context=s['context'], prose=True, start=s['start'], end=s['end'], marks=s['marks'], evidence=s['evidence'], tagged=s['tagged']))
    return ext


def score(P, ext):
    gold = P['gold']
    credit, partner, used, _ = M.credits(gold['facts'], ext)
    return dict(credit=credit, partner=partner, used=used)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--private', required=True)
    ap.add_argument('--seed', type=int, default=20261224)
    ap.add_argument('--variants', default=','.join(VARIANTS))
    ap.add_argument('--per-family', type=int, default=20)
    a = ap.parse_args()
    if os.path.commonpath([os.path.abspath(a.private), ROOT]) == ROOT:
        sys.exit('STOPPED: the private file must lie outside the repository')
    names = REAL.Names()
    sets = [('dev', 'data/eval/dev_ood/packets', 'data/runs/pipeline_runs_46/dev', 'gold_facts_v2.json'),
            ('own clean', 'data/data/own_packets/own_clean', 'data/runs/pipeline_runs_46/own_clean', 'gold_facts.json')]
    chosen = [v for v in a.variants.split(',') if v]
    finds = {v: make_find(VARIANTS[v]) for v in chosen}
    blocks_of = {v: make_blocks(VARIANTS[v]) for v in chosen}
    loaded = []
    exclude = set()
    for label, pk, runs, gd in sets:
        for folder in sorted(glob.glob(os.path.join(pk, '*'))):
            if os.path.isfile(os.path.join(folder, 'answer_key.json')):
                P = packet_pages(folder, runs, gd)
                loaded.append((label, P))
                for f in P['gold']['facts']:
                    for n in [f['name'], *f.get('alt_names', [])]:
                        exclude.add(R.name_key(n, f['kind']))
    traps = T.trap_pages(names, exclude, a.seed, a.per_family)
    base_credit = {}
    results = {}
    priv = []
    for v in chosen:
        C = collections.Counter()
        gained_names = collections.defaultdict(set)
        names_found = collections.defaultdict(set)
        for label, P in loaded:
            ext = ext_of(P, finds[v], names, blocks_of[v])
            S = score(P, ext)
            gold = {g['id']: g for g in P['gold']['facts'] if g['kind'] in M.KINDS and g.get('context') not in MF.SPECIAL}
            key = (label, id(P))
            if v == 'base':
                base_credit[key] = (S['credit'], ext, S['used'])
            bc, bext, bused = base_credit[key]
            C[label, 'rows'] += len(gold)
            C[label, 'found'] += len(S['credit'])
            C[label, 'emitted'] += len(ext)
            C[label, 'used'] += len(S['used'])
            C[label, 'lost'] += len(set(bc) - set(S['credit']))
            for gid in set(S['credit']) - set(bc):
                g = gold[gid]
                tag = 'tagged' if gid in P['tagged'] else 'untagged'
                C[label, 'gained', tag] += 1
                C[label, 'gained', g['kind']] += 1
                gained_names[label].add((g['kind'], R.name_key(g['name'], g['kind'])))
                e = ext[S['partner'][gid]]
                C[label, 'gained by', e['evidence']] += 1
                priv.append(f"{v}\t{label}\tgained\t{g['kind']}\t{tag}\t{e['evidence']}\t{R.name_key(g['name'], g['kind'])}")
            found_names = {(g['kind'], R.name_key(g['name'], g['kind'])) for gid, g in gold.items() if gid in S['credit']}
            names_found[label] |= found_names
            Pw = dict(gold=P['gold'], key=P['key'], source=P['source'])
            for tag_ext, (xs, used) in (('now', (ext, S['used'])), ('base', (bext, bused))):
                for i, e in enumerate(xs):
                    if i in used:
                        continue
                    why = M.classify_wrong(e, Pw)
                    rep = why.startswith('repeat of a gold fact')
                    C[label, 'wrong not repeat', tag_ext] += not rep
                    if e['kind'] == 'condition' and why.startswith('not in the key at all') and e['context'] == 'affirmed':
                        C[label, 'affirmed condition not in key', tag_ext] += 1
                    if e['kind'] == 'procedure' and 'Claim/Encounter/ExplanationOfBenefit' in why:
                        C[label, 'visit-type lines', tag_ext] += 1
                    if tag_ext == 'now' and e['evidence'] in ('bare list item', 'one-word entry with date and status', 'heading'):
                        C[label, 'wrong by new evidence', e['evidence']] += 1
                        C[label, 'wrong by new evidence', 'repeat' if rep else 'not repeat'] += 1
        T_ = collections.Counter()
        for family, text, existing in traps:
            specs, _, _ = finds[v](text, names, (blocks_of[v] or B).find_blocks(text, names.is_item), (), taken=[])
            n = sum(s['kind'] in M.KINDS and s['context'] == 'affirmed' for s in specs)
            T_[family, 'pages'] += 1
            T_[family, 'facts'] += n
            T_[family, 'pages with a fact'] += n > 0
            if n and v != 'base':
                for s in specs:
                    if s['kind'] in M.KINDS and s['context'] == 'affirmed':
                        priv.append(f"{v}\ttrap\t{family}\t{s['evidence']}\t{text.splitlines()[0][:60]}")
        for label in names_found:
            C[label, 'names found'] = len(names_found[label])
        results[v] = (C, T_, gained_names)
    report(chosen, results, traps)
    with open(a.private, 'w', encoding='utf-8') as f:
        f.write('\n'.join(priv) + '\n')


def report(chosen, results, traps):
    print('=== simulation of rule changes on saved text of run 46 (NOT blind; src unchanged); counts only')
    base = results['base'][0]
    for label in ('dev', 'own clean'):
        print(f'\n-- {label}: rows {base[label, "rows"]}; base: found {base[label, "found"]}, names {base[label, "names found"]}, emitted {base[label, "emitted"]}, used {base[label, "used"]}')
        print(f'{"variant":22s}{"gained":>7s}{"tagged":>7s}{"untag":>6s}{"cond":>5s}{"proc":>5s}{"lost":>5s}{"names":>6s}{"emit":>6s}{"used":>6s}{"prec%":>7s}{"newWrong":>9s}{"per row":>8s}{"aff.cond":>9s}{"visit":>6s}')
        for v in chosen:
            C = results[v][0]
            g = C[label, 'found'] - base[label, 'found']
            nw = C[label, 'wrong not repeat', 'now'] - base[label, 'wrong not repeat', 'now']
            prec = 100 * C[label, 'used'] / max(1, C[label, 'emitted'])
            print(f'{v:22s}{g:7d}{C[label, "gained", "tagged"]:7d}{C[label, "gained", "untagged"]:6d}{C[label, "gained", "condition"]:5d}{C[label, "gained", "procedure"]:5d}{C[label, "lost"]:5d}'
                  f'{C[label, "names found"] - base[label, "names found"]:6d}{C[label, "emitted"] - base[label, "emitted"]:6d}{C[label, "used"] - base[label, "used"]:6d}{prec:7.1f}{nw:9d}{(nw / g if g else 0):8.2f}'
                  f'{C[label, "affirmed condition not in key", "now"] - base[label, "affirmed condition not in key", "now"]:9d}{C[label, "visit-type lines", "now"] - base[label, "visit-type lines", "now"]:6d}')
        print('   gains by the evidence of the winning fact:')
        for v in chosen:
            if v == 'base':
                continue
            C = results[v][0]
            ev = {k[2]: n for k, n in C.items() if k[0] == label and k[1] == 'gained by' and k[2] in ('bare list item', 'one-word entry with date and status')}
            wr = {k[2]: n for k, n in C.items() if k[0] == label and k[1] == 'wrong by new evidence' and k[2] in ('bare list item', 'one-word entry with date and status', 'repeat', 'not repeat')}
            print(f'      {v:22s} rows gained through the new evidence {ev}; wrong facts through it {wr}')
    print('\n-- trap pages (M3): pages with a condition or procedure fact (affirmed), by family; existing = today already makes facts there')
    fams = list(dict.fromkeys(f for f, _, _ in traps))
    print(f'{"family":28s}{"pages":>6s}' + ''.join(f'{v[:14]:>16s}' for v in chosen))
    for fam in fams:
        n = results['base'][1][fam, 'pages']
        print(f'{fam:28s}{n:6d}' + ''.join(f'{results[v][1][fam, "pages with a fact"]:16d}' for v in chosen))
    print(f'{"TOTAL (not existing)":28s}' + ' ' * 6 + ''.join(f'{sum(results[v][1][f, "pages with a fact"] for f in fams if not any(e for ff, _, e in traps if ff == f)):16d}' for v in chosen))


if __name__ == '__main__':
    main()
