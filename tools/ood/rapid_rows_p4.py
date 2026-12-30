"""The marks R1 to R3 of docs/phase4_rapid_rows_design.md: the same code with CHANGE9_RAPID off and on, from the saved Stage 1 OCR of run 51. COUNTS ONLY on screen.

    python tools/ood/rapid_rows_p4.py same [N]           N saved fax pages read again by RapidOCR: are they equal to the saved readings? (time and memory shown)
    python tools/ood/rapid_rows_p4.py read dev           RapidOCR over the scanned pages of a set; safe to stop and start again
    python tools/ood/rapid_rows_p4.py run <set> [...]    every packet of the set, switch off and on (dev, own_clean, spliced, fax, whit)
    python tools/ood/rapid_rows_p4.py compare [set ...]  the marks

J2 is off in both: it is a mark only. The fax readings are the saved ones of stage1_out/rapid_cache (same engine and settings)."""
import argparse
import collections
import glob
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]
import match_facts as MF
import paths
import score_facts as SF
import score_policy as SP
from extractor import rapid_rows, rapid_worker
from ruled_lines_p4 import J, gold_for

OLD, NEW = paths.get('runs', 'pipeline_runs_51'), paths.get('runs', 'p4_rapid')
CACHE = os.path.join(ROOT, 'stage1_out', 'rapid_cache')
SETS = ('dev', 'own_clean', 'spliced', 'fax', 'whit')
squash = lambda name: ''.join(name.split())


def saved(kind):
    return [(os.path.basename(d), d, J(os.path.join(d, 'run.json'))['source']) for d in sorted(glob.glob(os.path.join(OLD, kind, '*'))) if os.path.isfile(os.path.join(d, 'run.json'))]


def cached(pdf):
    """The saved readings of a fax packet, in the worker's form."""
    path = os.path.join(CACHE, os.path.basename(pdf)[:-len('.fax.pdf')] + '.rapid.json')
    old = J(path)
    if old['settings'] != rapid_worker.SETTINGS or any(p['error'] for p in old['pages']):
        raise SystemExit('the saved readings were made with other settings')
    return dict(settings=old['settings'], pages=[{k: p[k] for k in ('page', 'lines', 'seconds')} for p in old['pages']])


def same(n):
    pid, folder, pdf = saved('fax')[0]
    old = {p['page']: p['lines'] for p in cached(pdf)['pages']}
    numbers = [p for p in rapid_rows.wanted(J(os.path.join(folder, 'extract_pages.json')))][:n]
    out = os.path.join(NEW, 'same')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    started = time.time()
    new, why = rapid_rows.read(pdf, out, numbers)
    print(f'{len(new)} of {len(numbers)} pages read in {time.time() - started:.0f} s; stopped: {why}')
    print(f'equal to the saved readings: {sum(new[k] == old[k] for k in new)}; same texts: {sum([l["text"] for l in new[k]] == [l["text"] for l in old[k]] for k in new)}')


def read(kinds):
    for kind in kinds:
        for n, (pid, folder, pdf) in enumerate(saved(kind), 1):
            out = os.path.join(NEW, 'on', kind, pid)
            os.makedirs(out, exist_ok=True)
            numbers = rapid_rows.wanted(J(os.path.join(folder, 'extract_pages.json')))
            started = time.time()
            new, why = rapid_rows.read(pdf, out, numbers) if numbers else ({}, None)
            print(f'{kind} packet {n}: {len(new)} of {len(numbers)} pages, {time.time() - started:.0f} s{f", STOPPED: {why}" if why else ""}', flush=True)
            if why:
                raise SystemExit(1)


def one(job):
    kind, n, (pid, folder, pdf), mode = job
    out = os.path.join(NEW, mode, kind)
    os.makedirs(os.path.join(out, pid), exist_ok=True)
    shutil.copyfile(os.path.join(folder, 'ocr_pages.json'), os.path.join(out, pid, 'ocr_pages.json'))
    if kind == 'fax' and mode == 'on':
        with open(os.path.join(out, pid, rapid_rows.SAVED), 'w', encoding='utf-8') as f:
            json.dump(cached(pdf), f)
    env = dict(os.environ, CHANGE9_RAPID='1' if mode == 'on' else '0', CHANGE7_J2='0')
    done = subprocess.run([sys.executable, os.path.join(ROOT, 'src', 'run.py'), pdf, '--out', out, '--no-validate'], env=env, capture_output=True, text=True)
    path = os.path.join(out, pid, 'run.json')
    record = J(path) if os.path.exists(path) else dict(failures=['no run.json'])
    return f'{kind} packet {n} {mode}: exit {done.returncode}, stage failures {len(record["failures"])}, {record.get("seconds")}s, {record.get("table_rows") or ""}'


def run(kinds):
    for kind in kinds:
        jobs = [(kind, n, packet, mode) for n, packet in enumerate(saved(kind), 1) for mode in ('off', 'on')]
        for job in jobs:
            print(one(job), flush=True)


def as_scored(f, spaces):
    v = f['value']
    return dict(kind=SF.FACT_KIND.get(f['kind']), name=v.get('name') or f['source_text'], value=v.get('value'), page=f['page'], spaces=spaces)


def named(g, e):
    """The fact's name is one of the key's names. Without spaces unless e['spaces']."""
    names, name = MF._names(g), MF._key(e['name'], g['kind'])
    return name in names if e['spaces'] else squash(name) in set(map(squash, names))


def judge(facts, gold, duplicate_of, spaces=False):
    """Each Tesseract row, then each added row, takes a key lab or vital of its page with the same kind, name and number that no earlier row took.
    -> {'normal': Counter, 'added': Counter}: 'good', or what is wrong. 'normal' counts labs only (mark R2: today's lab rows)."""
    key = [g for g in gold if g['kind'] in ('lab_result', 'vital_sign') and g.get('context') not in MF.SPECIAL]
    taken, out = set(), dict(normal=collections.Counter(), added=collections.Counter())
    for f in sorted((f for f in facts if f['kind'] in ('lab', 'vital')), key=lambda f: f['text_source'] == rapid_rows.SOURCE):
        e, true_page = as_scored(f, spaces), duplicate_of.get(f['page'], f['page'])
        here = [g for g in key if true_page in g['pages']]
        right = [g for g in here if g['kind'] == e['kind'] and named(g, e) and MF._value_eq(g, e)]
        free = [g for g in right if (f['page'], g['id']) not in taken]
        if free:
            taken.add((f['page'], free[0]['id']))
            said = 'good'
        elif right:
            said = 'a second time'
        elif any(named(g, e) and MF._value_eq(g, e) for g in here):
            said = 'lab and vital mixed up'
        elif any(named(g, e) for g in here):
            said = 'wrong value'
        elif any(MF._value_eq(g, e) for g in here):
            said = 'name not in the key, number is'
        else:
            said = 'neither name nor number in the key'
        if f['text_source'] == rapid_rows.SOURCE:
            out['added'][said] += 1
        elif f['kind'] == 'lab':
            out['normal'][said] += 1
    return out


def plain(f, without=()):
    return json.dumps({k: v for k, v in f.items() if k != 'processed_at' and k not in without}, sort_keys=True)


def differences(off, on):
    """Tesseract's facts that are not the same with the switch on. The one difference allowed: a lab or vital that waited before gets the conflict of `two readings`."""
    on = [f for f in on if f['text_source'] != rapid_rows.SOURCE]
    if len(off) != len(on):
        return abs(len(off) - len(on)) + 1
    marked = ('conflicts', 'review_reasons')
    bad = 0
    for a, b in zip(off, on):
        if plain(a) != plain(b):
            allowed = a['kind'] in ('lab', 'vital') and a['status'] == b['status'] == 'review' and len(b['conflicts']) > len(a['conflicts']) and plain(a, marked) == plain(b, marked)
            bad += not allowed
    return bad


def compare(kinds):
    for kind in kinds:
        C, rows, strict = collections.Counter(), dict(normal=collections.Counter(), added=collections.Counter()), dict(normal=collections.Counter(), added=collections.Counter())
        print(f'== {kind}')
        for pid, _, _ in saved(kind):
            a, b = (os.path.join(NEW, m, kind, pid) for m in ('off', 'on'))
            C['packets'] += 1
            for m, d in (('off', a), ('on', b)):
                C[f'stage failures, switch {m}'] += len(J(os.path.join(d, 'run.json'))['failures'])
            for name in ('pages.json', 'documents.json', 'extract_pages.json', 'identity.json'):
                C[f'packets where {name} differs'] += J(os.path.join(a, name)) != J(os.path.join(b, name))
            off, on = J(os.path.join(a, 'facts.json')), J(os.path.join(b, 'facts.json'))
            held = [J(os.path.join(d, 'quarantine.json'))['facts'] for d in (a, b)]
            C['facts compared'] += len(off) + len(held[0])
            C['facts that differ'] += differences(off, on) + differences(*held)
            new = [f for f in on if f['text_source'] == rapid_rows.SOURCE]
            C['accepted facts'] += sum(f['status'] == 'accepted' for f in off)
            C['added rows'] += len(new)
            C['added rows on a page of another patient (held)'] += sum(f['text_source'] == rapid_rows.SOURCE for f in held[1])
            C['added rows accepted'] += sum(f['status'] == 'accepted' for f in new)
            C['added rows with a conflict'] += sum(bool(f['conflicts']) for f in new)
            if kind == 'whit':
                continue
            gold, duplicate_of, _ = gold_for(kind, a)
            for spaces, into in ((False, rows), (True, strict)):
                for part, counts in judge(on, gold['facts'], duplicate_of, spaces).items():
                    into[part].update(counts)
            for g_kind, f_kind in (('lab_result', 'lab'), ('vital_sign', 'vital')):
                key = [g for g in gold['facts'] if g['kind'] == g_kind and g.get('context') not in MF.SPECIAL]
                found = []
                for facts in (off, on):
                    ext = [dict(as_scored(f, False), page=duplicate_of.get(f['page'], f['page'])) for f in facts if f['kind'] == f_kind]
                    found.append(sum(any(e['page'] in g['pages'] and named(g, e) for e in ext) for g in key))
                C[f'{g_kind} in the key'] += len(key)
                C[f'{g_kind} found, off'] += found[0]
                C[f'{g_kind} found, on'] += found[1]
                if kind == 'dev':
                    print(f'   {SP.packet_of(a, kind)}: {g_kind} found {found[0]} -> {found[1]} of {len(key)}')
        for k, v in C.items():
            print(f'   {k}: {v}')
        for what, table in (('names without spaces (the mark)', rows), ('names with spaces (not deciding)', strict)):
            for part, counts in table.items():
                n = sum(counts.values())
                if n:
                    print(f'   {what}: {part} rows {n}, not good {n - counts["good"]} ({100 * (n - counts["good"]) / n:.2f}%): {dict(counts)}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['same', 'read', 'run', 'compare'])
    ap.add_argument('sets', nargs='*')
    a = ap.parse_args()
    if a.command == 'same':
        return same(int((a.sets or ['3'])[0]))
    dict(read=read, run=run, compare=compare)[a.command](a.sets or SETS)


if __name__ == '__main__':
    main()
