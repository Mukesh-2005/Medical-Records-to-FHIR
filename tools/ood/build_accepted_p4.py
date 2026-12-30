"""Phase 4 item 1, change 1: which facts are accepted before and after the name-list build, matched by what the fact IS (kind, page, span), not by its id
(the ids of a restaged run are numbered again, so score_policy's id-based P1 'content changed' and P8 lines are not valid between run 45 and run 46).

    python tools/ood/build_accepted_p4.py <before run folder> <after run folder> [--set dev ...]

Counts only: per set, facts accepted before and after; accepted before and no longer accepted (must be 0); newly accepted (must be 0 for condition and
procedure); accepted conditions and procedures (must be 0: both kinds are below their precision line); facts of every other kind that changed status;
quarantine page lists and identity verdicts that changed; review reasons the new facts carry (the 'observation_finding' mark counted)."""
import argparse
import collections
import glob
import json
import os


def load(p):
    return json.load(open(p, encoding='utf-8'))


def key(f):
    return (f['kind'], f['page'], f['span_start'], f['span_end'])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('before')
    ap.add_argument('after')
    ap.add_argument('--set', nargs='+', default=['dev', 'own_clean', 'spliced', 'fax', 'whit'])
    a = ap.parse_args()
    for kind in a.set:
        C = collections.Counter()
        for path in sorted(glob.glob(os.path.join(a.after, kind, '*', 'run.json'))):
            new = os.path.dirname(path)
            old = os.path.join(a.before, kind, os.path.basename(new))
            fb, fa = load(os.path.join(old, 'facts.json')), load(os.path.join(new, 'facts.json'))
            C['packets'] += 1
            C['facts before'] += len(fb)
            C['facts after'] += len(fa)
            was = {key(f): f for f in fb}
            now = {key(f): f for f in fa}
            acc_was = {k for k, f in was.items() if f['status'] == 'accepted'}
            acc_now = {k for k, f in now.items() if f['status'] == 'accepted'}
            C['accepted before'] += len(acc_was)
            C['accepted after'] += len(acc_now)
            C['accepted before, not accepted after'] += len(acc_was - acc_now)
            C['accepted before, fact gone'] += len(acc_was - set(now))
            for k in acc_now - acc_was:
                C[f'newly accepted {k[0]}'] += 1
            for k in acc_now:
                if k[0] in ('condition', 'procedure'):
                    C['accepted conditions and procedures after'] += 1
            for k in set(was) & set(now):
                if was[k]['status'] != now[k]['status'] and k not in acc_was ^ acc_now:
                    C['other status changes (not accepted)'] += 1
            for k in set(now) - set(was):
                C[f'new fact {k[0]}'] += 1
                if 'observation_finding' in now[k]['marks']:
                    C['new facts marked observation_finding'] += 1
            for k in set(was) - set(now):
                C[f'fact gone {k[0]}'] += 1
            qb, qa = load(os.path.join(old, 'quarantine.json')), load(os.path.join(new, 'quarantine.json'))
            C['quarantined page lists that differ'] += qb['pages'] != qa['pages']
            ib, ia = load(os.path.join(old, 'identity.json')), load(os.path.join(new, 'identity.json'))
            C['identity verdicts that differ'] += ib.get('verdict') != ia.get('verdict')
        print(f'== {kind}: ' + '; '.join(f'{k} {v}' for k, v in sorted(C.items())))


if __name__ == '__main__':
    main()
