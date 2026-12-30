"""Cut one page out of dev packet_02 into a PDF of its own, for a paid test of about 1 cent (scripts/llm_one_page.cmd). Practice data only.

    python tools/ood/one_page.py [--page 2]      # prints the path of the PDF"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
import paths


def main():
    import pymupdf
    ap = argparse.ArgumentParser()
    ap.add_argument('--page', type=int, default=2)
    a = ap.parse_args()
    folder = paths.get('runs', 'llm_one_page')
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f'page_{a.page}.pdf')
    if not os.path.exists(target):                       # the same file keeps its id, so a second start uses the saved reply
        with pymupdf.open(paths.get('dev_ood', 'packets', 'packet_02', 'packet.pdf')) as doc, pymupdf.open() as one:
            one.insert_pdf(doc, from_page=a.page - 1, to_page=a.page - 1)
            one.save(target)
    print(target)


if __name__ == '__main__':
    main()
