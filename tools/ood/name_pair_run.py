"""I140: run tools/ood/name_pair_cases.py through the real identity check and print, per case, what Patient.name would be. COUNTS and the made-up names only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import identity
import name_pair_cases as C


def written(bodies):
    rows = [dict(page=i + 1, doc_id='D1', text=b) for i, b in enumerate(bodies)]
    res = identity.analyse(rows)
    name = res['details']['name']
    return name['text'] if name else None


def main():
    wrong = missed = 0
    for cid, bodies, allowed, kind in C.CASES:
        got = written(bodies)
        ok = got in allowed
        wrong += (not ok) and got is not None
        missed += (not ok) and got is None
        print(f"{'RIGHT' if ok else 'WRONG' if got is not None else 'MISSED'}  {cid:46s} wrote {got!r}")
    print(f'cases {len(C.CASES)}: wrong name written {wrong}, real name not written {missed}')


if __name__ == '__main__':
    main()
