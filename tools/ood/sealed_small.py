"""The format check for a SMALL sealed set (docs/llm_reader_design.md section 13, change 3). Only format mistakes, too few pages or too few
facts block; everything else is a note. sealed_key.py itself is frozen and is used unchanged.

    python tools/ood/sealed_small.py check --set <folder>"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sealed_key as K

BLOCKS = {'pages': 12, 'distinct facts': 60}
NOTES = {'document types': 3, 'scanned pages': 2, 'pages with a ruled table': 1, 'pages with notes in sentences': 1, "pages of another patient's document": 1}


def with_needs(needs, work):
    before = K.NEEDS
    K.NEEDS = {name: needs.get(name, 0) for name in before}
    try:
        return work()
    finally:
        K.NEEDS = before


def check(set_folder, out=None, lock=False):
    ok = with_needs(BLOCKS, lambda: K.check(set_folder, out, lock))
    if ok:
        for line in with_needs(NOTES, lambda: K.shortfalls(K.read_set(set_folder))):
            print('NOTE, not a mistake (do not change the set for it):', line)
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['check'])
    ap.add_argument('--set', required=True)
    a = ap.parse_args()
    return None if check(a.set) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except K.Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
