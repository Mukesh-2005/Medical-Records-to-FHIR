"""The marks T1 to T3 of docs/phase4_ruled_lines_design.md (second try): the same code with CHANGE8_ROWS off and on, from the saved Stage 1 OCR of run 49.
COUNTS ONLY on screen.

    python tools/ood/ruled_rows_p4.py run <set> [...]        every packet of the set, switch off and on (dev, own_clean, fax, whit)
    python tools/ood/ruled_rows_p4.py compare <set> [...]    the marks

J2 is off in both: it is a mark only. (The first try's tool is tools/ood/ruled_lines_p4.py; its switch is only in the code of 2bde410.)"""
import argparse
import collections
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]
import match_facts as MF
import paths
import score_facts as SF
import score_policy as SP
from ruled_lines_p4 import J, gold_for, saved

NEW = paths.get('runs', 'p4_rows')
ERASED = 'ocr_lines_erased'


def run(kinds):
    for kind in kinds:
        for n, (pid, folder, pdf) in enumerate(saved(kind), 1):
            for mode, value in (('off', '0'), ('on', '1')):
                out = os.path.join(NEW, mode, kind)
                os.makedirs(os.path.join(out, pid), exist_ok=True)
                shutil.copyfile(os.path.join(folder, 'ocr_pages.json'), os.path.join(out, pid, 'ocr_pages.json'))
                env = dict(os.environ, CHANGE8_ROWS=value, CHANGE7_J2='0')
                done = subprocess.run([sys.executable, os.path.join(ROOT, 'src', 'run.py'), pdf, '--out', out, '--no-validate'], env=env, capture_output=True, text=True)
                record = J(os.path.join(out, pid, 'run.json')) if os.path.exists(os.path.join(out, pid, 'run.json')) else dict(failures=['no run.json'])
                print(f'{kind} packet {n} {mode}: exit {done.returncode}, stage failures {len(record["failures"])}, {record.get("seconds")}s, {record.get("ruled_rows") or ""}', flush=True)


def as_scored(f):
    v = f['value']
    return dict(kind=SF.FACT_KIND.get(f['kind']), name=v.get('name') or f['source_text'], value=v.get('value'), page=f['page'])


def judge(facts, gold, duplicate_of):
    """Each lab row of the normal reading, then each added row, takes a key lab of its page with the same name and number that no earlier row (lab or
    vital) took. -> {'normal': Counter, 'added': Counter} of 'good' and of what is wrong with the others."""
    key = [g for g in gold if g['kind'] in ('lab_result', 'vital_sign') and g.get('context') not in MF.SPECIAL]
    names = {g['id']: MF._names(g) for g in key}
    taken, out = set(), dict(normal=collections.Counter(), added=collections.Counter())
    for f in sorted((f for f in facts if f['kind'] in ('lab', 'vital')), key=lambda f: f['text_source'] == ERASED):
        e, true_page = as_scored(f), duplicate_of.get(f['page'], f['page'])
        here = [g for g in key if true_page in g['pages']]
        same = [g for g in here if g['kind'] == e['kind'] and MF._key(e['name'], g['kind']) in names[g['id']]]
        right = [g for g in same if MF._value_eq(g, e)]
        free = [g for g in right if (f['page'], g['id']) not in taken]
        if free:
            taken.add((f['page'], free[0]['id']))
            said = 'good'
        elif right:
            said = 'a second time'
        elif same:
            said = 'wrong value'
        elif any(g['kind'] == 'vital_sign' and MF._value_eq(g, e) and MF._key(e['name'], g['kind']) in names[g['id']] for g in here):
            said = 'a vital sign in the key'
        elif any(MF._value_eq(g, e) for g in here):
            said = 'name not in the key, number is'
        else:
            said = 'neither name nor number in the key'
        if f['kind'] == 'lab':
            out['added' if f['text_source'] == ERASED else 'normal'][said] += 1
    return out


def plain(f):
    return json.dumps({k: v for k, v in f.items() if k != 'processed_at'}, sort_keys=True)


def compare(kinds):
    for kind in kinds:
        C, rows = collections.Counter(), dict(normal=collections.Counter(), added=collections.Counter())
        print(f'== {kind}')
        for pid, _, _ in saved(kind):
            a, b = (os.path.join(NEW, m, kind, pid) for m in ('off', 'on'))
            C['packets'] += 1
            for name in ('pages.json', 'documents.json', 'extract_pages.json'):
                C[f'packets where {name} differs'] += J(os.path.join(a, name)) != J(os.path.join(b, name))
            off, on = J(os.path.join(a, 'facts.json')), J(os.path.join(b, 'facts.json'))
            held = [[f for f in J(os.path.join(d, 'quarantine.json'))['facts'] if f['kind'] != 'lab'] for d in (a, b)]
            for what, some in (('other kinds', lambda f: f['kind'] != 'lab'), ('accepted facts', lambda f: f['status'] == 'accepted')):
                C[f'{what} compared'] += sum(map(some, off))
                C[f'packets where {what} differ'] += [plain(f) for f in off if some(f)] != [plain(f) for f in on if some(f)]
            C['packets where set-aside other kinds differ'] += [plain(f) for f in held[0]] != [plain(f) for f in held[1]]
            new = [f for f in on if f['text_source'] == ERASED]
            C['added rows'] += len(new)
            C['added rows accepted'] += sum(f['status'] == 'accepted' for f in new)
            C['added rows with a conflict'] += sum(bool(f['conflicts']) for f in new)
            C['normal labs lost'] += sum(f['kind'] == 'lab' for f in off) - sum(f['kind'] == 'lab' for f in on if f['text_source'] != ERASED)
            if kind == 'whit':
                continue
            gold, duplicate_of, _ = gold_for(kind, a)
            for part, counts in judge(on, gold['facts'], duplicate_of).items():
                rows[part].update(counts)
            key = [g for g in gold['facts'] if g['kind'] == 'lab_result' and g.get('context') not in MF.SPECIAL]
            found = []
            for facts in (off, on):
                ext = [dict(as_scored(f), page=duplicate_of.get(f['page'], f['page'])) for f in facts if f['kind'] == 'lab']
                found.append(sum(any(MF._same(g, e, MF._names(g)) for e in ext) for g in key))
            C['key labs'] += len(key)
            C['key labs found off'] += found[0]
            C['key labs found on'] += found[1]
            if kind == 'dev':
                print(f'   {SP.packet_of(a, kind)}: labs found {found[0]} -> {found[1]} of {len(key)}, added rows {len(new)}')
        for k, v in C.items():
            print(f'   {k}: {v}')
        for part, counts in rows.items():
            n = sum(counts.values())
            if n:
                print(f'   {part} lab rows {n}, not good {n - counts["good"]} ({100 * (n - counts["good"]) / n:.2f}%): {dict(counts)}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['run', 'compare'])
    ap.add_argument('sets', nargs='*')
    a = ap.parse_args()
    dict(run=run, compare=compare)[a.command](a.sets or ['dev', 'own_clean', 'whit', 'fax'])


if __name__ == '__main__':
    main()
