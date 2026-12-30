"""The marks M1 to M5 of docs/phase4_ruled_lines_design.md: the same code with CHANGE8_RULED off and on, from the saved Stage 1 OCR of run 49. COUNTS ONLY on screen.

    python tools/ood/ruled_lines_p4.py find                   the scanned pages with a ruled grid, per set; pictures of them in <runs>/p4_ruled/sheets to look at
    python tools/ood/ruled_lines_p4.py run <set> [...]        every packet of the set, switch off and on (dev, own_clean, fax, spliced, whit)
    python tools/ood/ruled_lines_p4.py compare <set> [...]    what changed

The second reading (J2) is off in both: it is a mark only."""
import argparse
import collections
import glob
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import fact_rules as R
import match_facts as MF
import paths
import score_facts as SF
import score_policy as SP

OLD = paths.get('runs', 'pipeline_runs_49_m1')
NEW = paths.get('runs', 'p4_ruled')
J = lambda p: json.load(open(p, encoding='utf-8'))


def saved(kind):
    """-> [(packet id, saved run folder, pdf)] of run 49."""
    return [(os.path.basename(d), d, J(os.path.join(d, 'run.json'))['source']) for d in sorted(glob.glob(os.path.join(OLD, kind, '*'))) if os.path.isfile(os.path.join(d, 'run.json'))]


def find(kinds):
    import numpy as np
    from extractor import ruled
    from stage1_ocr_all import page_picture
    found = {}
    for kind in kinds:
        C = collections.Counter()
        for pid, folder, pdf in saved(kind):
            for p in J(os.path.join(folder, 'extract_pages.json')):
                C['pages'] += 1
                if p.get('text_source') != 'ocr':
                    continue
                C['scanned'] += 1
                picture = page_picture(pdf, p['page'] - 1)
                if ruled.grid_mask(np.asarray(picture)) is not None:
                    C['with a grid'] += 1
                    found.setdefault(f'{kind}/{pid}', []).append(p['page'])
        print(kind, dict(C), flush=True)
    os.makedirs(NEW, exist_ok=True)
    path = os.path.join(NEW, 'grid_pages.json')
    old = J(path) if os.path.exists(path) else {}
    old.update(found)
    json.dump(old, open(path, 'w', encoding='utf-8'))
    sheets(old)


def sheets(found, across=6, down=4):
    """Contact sheets of the pages where the grid test fires, to look at: a page without a ruled table there misses mark M5."""
    from PIL import Image, ImageDraw
    from stage1_ocr_all import page_picture
    folder = os.path.join(NEW, 'sheets')
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    every = []
    for key, pages in sorted(found.items()):
        kind, pid = key.split('/')
        pdf = J(os.path.join(OLD, kind, pid, 'run.json'))['source']
        every += [(f'{kind} {pid[:4]} p{n}', pdf, n) for n in pages]
    cell = (300, 390)
    for s in range(0, len(every), across * down):
        sheet = Image.new('L', (cell[0] * across, cell[1] * down), 255)
        d = ImageDraw.Draw(sheet)
        for k, (label, pdf, n) in enumerate(every[s:s + across * down]):
            small = page_picture(pdf, n - 1)
            small.thumbnail((cell[0] - 6, cell[1] - 20))
            x, y = (k % across) * cell[0], (k // across) * cell[1]
            sheet.paste(small, (x + 3, y + 17))
            d.text((x + 4, y + 2), label, fill=0)
        sheet.save(os.path.join(folder, f'sheet_{s // (across * down):02d}.png'))
    print(f'{len(every)} pages on {len(glob.glob(os.path.join(folder, "*.png")))} sheets in {folder}')


def run(kinds):
    for kind in kinds:
        for n, (pid, folder, pdf) in enumerate(saved(kind), 1):
            for mode, value in (('off', '0'), ('on', '1')):
                out = os.path.join(NEW, mode, kind)
                os.makedirs(os.path.join(out, pid), exist_ok=True)
                shutil.copyfile(os.path.join(folder, 'ocr_pages.json'), os.path.join(out, pid, 'ocr_pages.json'))
                env = dict(os.environ, CHANGE8_RULED=value, CHANGE7_J2='0')
                done = subprocess.run([sys.executable, os.path.join(ROOT, 'src', 'run.py'), pdf, '--out', out, '--no-validate'], env=env, capture_output=True, text=True)
                failures = len(J(os.path.join(out, pid, 'run.json'))['failures']) if os.path.exists(os.path.join(out, pid, 'run.json')) else -1
                print(f'{kind} packet {n} {mode}: exit {done.returncode}, stage failures {failures}', flush=True)


def gold_for(kind, folder):
    """-> (gold facts, duplicate_of, wrong-patient pages) of the packet behind a run folder."""
    if kind == 'dev':
        home, name = paths.get('dev_ood', 'packets', SP.packet_of(folder, kind)), 'gold_facts_v2.json'
    else:
        home, name = paths.get('own_packets', 'own_spliced' if kind == 'spliced' else 'own_clean', SP.packet_of(folder, kind)), 'gold_facts.json'
    key = J(os.path.join(home, 'answer_key.json'))
    return J(os.path.join(home, name)), {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}, set(key.get('wrong_patient_pages', []))


def identity_of(f):
    v = f['value']
    return (f['page'], f['kind'], R.name_key(str(v.get('name') or f['source_text']), None), str(v.get('value')), str(f.get('date')), f.get('context'))


def compare(kinds):
    grid = J(os.path.join(NEW, 'grid_pages.json'))
    for kind in kinds:
        totals = dict(off=collections.Counter(), on=collections.Counter())
        C = collections.Counter()
        labs = collections.Counter()
        new_accepted = []
        for pid, _, _ in saved(kind):
            a, b = os.path.join(NEW, 'off', kind, pid), os.path.join(NEW, 'on', kind, pid)
            marked = set(grid.get(f'{kind}/{pid}', []))
            text = {m: {p['page']: p['text'] for p in J(os.path.join(d, 'extract_pages.json'))} for m, d in (('off', a), ('on', b))}
            for page in text['off']:
                if page not in marked:
                    C['pages without a grid'] += 1
                    C['of them with different text'] += text['off'][page] != text['on'][page]
                else:
                    C['pages with a grid'] += 1
                    C['of them with different text'] += 0
            for name in ('pages.json', 'documents.json'):
                C[f'packets where {name} differs'] += J(os.path.join(a, name)) != J(os.path.join(b, name))
            facts = {m: J(os.path.join(d, 'facts.json')) for m, d in (('off', a), ('on', b))}
            for m, d in (('off', a), ('on', b)):
                C[f'quarantined pages {m}'] += len(J(os.path.join(d, 'quarantine.json')).get('pages', []))
                C[f'accepted labs from scans {m}'] += sum(f['status'] == 'accepted' and f['kind'] == 'lab' and f['text_source'] == 'ocr' for f in facts[m])
                C[f'accepted {m}'] += sum(f['status'] == 'accepted' for f in facts[m])
            before = collections.Counter(identity_of(f) for f in facts['off'] if f['status'] == 'accepted')
            for f in facts['on']:
                if f['status'] == 'accepted':
                    if before[identity_of(f)]:
                        before[identity_of(f)] -= 1
                    else:
                        new_accepted.append(dict(kind=kind, packet=pid, page=f['page'], fact_kind=f['kind'], value=f['value'], date=f.get('date'), context=f.get('context'),
                                                 text_source=f['text_source'], source_text=f['source_text'], folder=b))
            C['accepted facts gone'] += sum(before.values())
            if kind == 'whit':
                continue
            gold, duplicate_of, wrong = gold_for(kind, a)
            out = {}
            for m, d in (('off', a), ('on', b)):
                extracted, _ = SF.from_facts(d)
                totals[m].update(MF.match(gold['facts'], extracted, duplicate_of, wrong, set()))
                ext = [dict(e, page=duplicate_of.get(e['page'], e['page'])) for e in extracted if e['kind'] == 'lab_result']
                rows = [g for g in gold['facts'] if g['kind'] == 'lab_result' and g.get('context') not in MF.SPECIAL]
                out[m] = {g['id']: any(MF._same(g, e, MF._names(g)) and MF._value_eq(g, e) for e in ext) for g in rows if any(MF._same(g, e, MF._names(g)) for e in ext)}
                labs['key rows ' + m] += len(rows)
                labs['found ' + m] += len(out[m])
            fresh = [g for g in out['on'] if g not in out['off']]
            labs['newly found'] += len(fresh)
            labs['newly found with a wrong value'] += sum(not out['on'][g] for g in fresh)
            labs['found before, lost now'] += sum(g not in out['on'] for g in out['off'])
        print(f'== {kind}: ' + ', '.join(f'{k} {v}' for k, v in C.items()))
        if kind == 'whit':
            continue
        print('   lab rows: ' + ', '.join(f'{k} {v}' for k, v in labs.items()))
        for k in R.KINDS:
            g = totals['off']['gold', k]
            cell = {}
            for m in ('off', 'on'):
                t = totals[m]
                cell[m] = (100 * t['found', k] / g if g else None, 100 * t['right', k] / t['extracted', k] if t['extracted', k] else None, t['found', k], t['right', k], t['extracted', k])
            (f0, p0, n0, r0, e0), (f1, p1, n1, r1, e1) = cell['off'], cell['on']
            delta = lambda x, y: '  n/a' if x is None or y is None else f'{y - x:+5.1f}'
            print(f'   {k:13s} gold {g:5d}  found {n0:5d} -> {n1:5d} ({delta(f0, f1)} points)   precision {r0}/{e0} -> {r1}/{e1} ({delta(p0, p1)} points)')
        json.dump(new_accepted, open(os.path.join(NEW, f'new_accepted_{kind}.json'), 'w', encoding='utf-8'))
        print(f'   accepted facts that are new with the switch on: {len(new_accepted)} (listed in {os.path.join(NEW, f"new_accepted_{kind}.json")})')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['find', 'run', 'compare'])
    ap.add_argument('sets', nargs='*')
    a = ap.parse_args()
    dict(find=find, run=run, compare=compare)[a.command](a.sets or ['dev', 'own_clean', 'fax'])


if __name__ == '__main__':
    main()
