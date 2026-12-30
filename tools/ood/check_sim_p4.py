"""Phase 4, round 6, step 2 and 3 (SIMULATION on the judged rows of `judge_p4.py`; nothing under src/ changes).

    python tools/ood/check_sim_p4.py alone             every candidate alone: right facts lost, wrong facts stopped by class, what still gets through, the three marks
    python tools/ood/check_sim_p4.py search            every combination: the smallest set that meets every mark, else the closest

The marks are the owner's, fixed in docs/phase4_round6_marks.md: right >= 98% fax, 99% own clean and dev; wrong values <= 0.3% fax, 0 own clean and dev; right facts moved to review <= 30% fax, 10% own clean and dev.
A check only moves an accepted fact to review. J (second reading) is read from `reread_<option>_<set>.json` (fact_id -> agrees)."""
import argparse
import collections
import itertools
import json
import os
import sys

OUT = 'data/runs/p4_round6'
SETS = ('dev', 'own_clean', 'spliced', 'fax', 'whit')
MARKED = ('fax', 'own_clean', 'dev')
MARKS = {'fax': dict(right=98.0, wrong=0.3, lost=30.0), 'own_clean': dict(right=99.0, wrong=0.0, lost=10.0), 'dev': dict(right=99.0, wrong=0.0, lost=10.0)}
RIGHT = ('RIGHT', 'RIGHT_PRINTED')
WRONG_VALUE = ('VALUE', 'NOT_A_RESULT')
CHECKS = ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'I', 'J')


def load(option):
    data = {}
    for k in SETS:
        rows = json.load(open(os.path.join(OUT, f'judged_{k}.json'), encoding='utf-8'))
        again = {}
        if option and os.path.exists(os.path.join(OUT, f'reread_{option}_{k}.json')):
            again = json.load(open(os.path.join(OUT, f'reread_{option}_{k}.json'), encoding='utf-8'))
        for r in rows:
            r['held']['J'] = bool(again) and again.get(str(r['fact_id']), {}).get('agree') is False
        data[k] = rows
    return data


def evaluate(rows, chosen):
    """-> dict of counts for one set under the chosen checks."""
    kept = [r for r in rows if not any(r['held'].get(c) for c in chosen)]
    right_all = sum(r['cls'] in RIGHT for r in rows)
    right_kept = sum(r['cls'] in RIGHT for r in kept)
    wrong_value = sum(r['cls'] in WRONG_VALUE for r in kept)
    n = len(kept)
    stopped = collections.Counter(r['cls'] for r in rows if any(r['held'].get(c) for c in chosen) and r['cls'] not in RIGHT)
    return dict(accepted=len(rows), kept=n, right_all=right_all, right_kept=right_kept, lost=right_all - right_kept, stopped=stopped,
                through=collections.Counter(r['cls'] for r in kept if r['cls'] not in RIGHT),
                pct_right=100 * right_kept / max(n, 1), pct_wrong=100 * wrong_value / max(n, 1), pct_lost=100 * (right_all - right_kept) / max(right_all, 1), wrong_value=wrong_value)


def verdict(kind, e):
    m = MARKS[kind]
    return dict(right=e['pct_right'] >= m['right'], wrong=(e['pct_wrong'] <= m['wrong'] + 1e-9), lost=e['pct_lost'] <= m['lost'])


def shortfall(data, chosen):
    """Sum over the nine marks of how far each is missed, in points (0 when met); and how many are missed."""
    miss, total = 0, 0.0
    for k in MARKED:
        e = evaluate(data[k], chosen)
        m = MARKS[k]
        for name, got, limit, up in (('right', e['pct_right'], m['right'], True), ('wrong', e['pct_wrong'], m['wrong'], False), ('lost', e['pct_lost'], m['lost'], False)):
            gap = (limit - got) if up else (got - limit)
            if gap > 1e-9:
                miss += 1
                total += gap
    return miss, total


def show(kind, label, e):
    v = verdict(kind, e) if kind in MARKED else {}
    marks = ' '.join(f'{n}:{"MET" if ok else "MISSED"}' for n, ok in v.items())
    print(f'   {kind:9s} {label:14s} kept {e["kept"]:5d}/{e["accepted"]:5d}  right {e["pct_right"]:6.2f}%  wrong values {e["pct_wrong"]:5.2f}% ({e["wrong_value"]})  right lost {e["lost"]:4d} ({e["pct_lost"]:5.2f}%)  {marks}')
    if e['stopped'] or e['through']:
        print(f'             stopped {dict(e["stopped"])}   still through {dict(e["through"])}')


def alone(option):
    data = load(option)
    print('NOW (no check)')
    for k in SETS:
        show(k, 'none', evaluate(data[k], ()))
    for c in CHECKS:
        if c == 'J' and not option:
            continue
        print(f'-- check {c} alone' + (f' (J option {option})' if c == 'J' else ''))
        for k in SETS:
            show(k, c, evaluate(data[k], (c,)))


def search(option, allowed):
    data = load(option)
    pool = [c for c in allowed if c != 'J' or option]
    best, closest = None, None
    for size in range(0, len(pool) + 1):
        for chosen in itertools.combinations(pool, size):
            miss, total = shortfall(data, chosen)
            if miss == 0:
                lost = sum(evaluate(data[k], chosen)['lost'] for k in MARKED)
                if best is None or (size, lost) < (best[0], best[1]):
                    best = (size, lost, chosen)
            if closest is None or (miss, total, size) < (closest[0], closest[1], closest[2]):
                closest = (miss, total, size, chosen)
        if best is not None and best[0] == size:
            break
    if best:
        print('SMALLEST SET THAT MEETS EVERY MARK:', ''.join(best[2]) or '(none needed)', 'right facts lost on the three marked sets:', best[1])
        chosen = best[2]
    else:
        print('NO SET MEETS EVERY MARK. Closest:', ''.join(closest[3]) or '(none)', f'marks missed {closest[0]} of 9, total shortfall {closest[1]:.2f} points')
        chosen = closest[3]
    for k in SETS:
        show(k, ''.join(chosen) or 'none', evaluate(data[k], chosen))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['alone', 'search'])
    ap.add_argument('--j', default='', help='the second-reading option whose reread files to use')
    ap.add_argument('--allowed', default='ABCDEFGIJ')
    a = ap.parse_args()
    {'alone': lambda: alone(a.j), 'search': lambda: search(a.j, a.allowed)}[a.command]()
