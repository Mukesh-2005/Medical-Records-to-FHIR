"""Phase 4, blank pages (DESIGN ONLY): simulate B1 of docs/phase4_item2_blank_pages_design.md on the packet PDFs and the saved text of run 47. Nothing in src/ or tools/stage1_pages.py is changed. COUNTS ONLY.

    python tools/ood/blank_sim_p4.py <dev|own_clean> <run folder of that set>

Every page is rendered at the pipeline's 150 dpi (pymupdf, grey), the inked 16x16 blocks are found by the pipeline's own rule (`stage1_pages.ink_features` is the check), and then:
  today  the page's inked-block ratio under 1% AND (no text, or its text is under 10 characters or OCR confidence under 60);
  B1     the same two tests, with the text of the lines the packet repeats on 80% of its pages removed, and the ink counted outside the blocks inked on 80% of the pages (widened by one block).
  T1     today's image test (the ink ratio of the whole page) with the text of the repeated lines removed from the text test (the marks MT1 to MT5 of section 5 of the design).
The marks are in the design, section 3, and were committed before this tool was run (73a4147)."""
import collections
import glob
import hashlib
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, HERE)
import date_causes_p4 as D
import identity
import stage1_pages as S1

CHROME_SHARE = identity.CHROME_SHARE
MIN_PAGES = identity.MIN_PAGES_FOR_CHROME
BLOCK, MIN_INK, DARK_DROP = S1.BLOCK, S1.BLOCK_MIN_INK, S1.DARK_DROP


def inked_blocks(a):
    """The boolean matrix of inked blocks, by the pipeline's rule (ink_features)."""
    a = a.astype(np.float32)
    bg = np.minimum(np.percentile(a, 80, axis=1)[:, None], np.percentile(a, 80, axis=0)[None, :])
    dark = (bg - a) > DARK_DROP
    h, w = dark.shape
    h -= h % BLOCK
    w -= w % BLOCK
    return dark[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).sum(axis=(1, 3)) >= MIN_INK


def chrome_mask(matrices, share=CHROME_SHARE, grow=1):
    """The blocks inked on at least `share` of the pages, widened by `grow` blocks; all False when the packet has fewer than 5 pages or the pages differ in size."""
    if len(matrices) < MIN_PAGES or len({m.shape for m in matrices}) != 1:
        return np.zeros_like(matrices[0], dtype=bool) if matrices else None
    on = np.stack(matrices).mean(axis=0) >= share
    out = on.copy()
    for dy in range(-grow, grow + 1):
        for dx in range(-grow, grow + 1):
            out |= np.roll(np.roll(on, dy, axis=0), dx, axis=1)
    return out


def ratio_outside(matrix, mask):
    return float((matrix & ~mask).mean()) if matrix.size else 0.0


def verdict(ratio, text, conf):
    """The pipeline's rule: image blank AND (no text, or the text agrees)."""
    net = None if text is None else text.strip()
    by_text = None if net is None else (len(net) < 10 or (conf is not None and conf < S1.OCR_NOISE_CONF))
    return ratio < S1.BLANK_INKED_BLOCKS and (by_text is None or by_text)


def main(kind, runs):
    packets, _ = D.SETS[kind]
    C = collections.Counter()
    blank_max, content_min = [], []
    changed, miss_detail = [], []
    t1_blank_ink, t1_content_ink, t1_content_chars, t1_changed, t1_miss = [], [], [], [], []
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        keyf = os.path.join(folder, 'answer_key.json')
        if not os.path.isfile(keyf):
            continue
        key = D.J(keyf)
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        pages = D.J(os.path.join(run, 'pages.json'))
        text = {int(p['page']): (p['text'] or '') for p in pages}
        conf = {int(p['page']): (float(p['mean_ocr_confidence']) if p.get('mean_ocr_confidence') not in (None, 'None', '') else None) for p in pages}
        fate = {int(p['page']): p['fate'] for p in pages}
        role = {int(p['page']): p.get('role') for p in key.get('pages', [])}
        if kind == 'dev':
            role = {n: ('blank' if n in set(key.get('blank_pages', [])) else 'document') for n in text}
        import pymupdf
        doc = pymupdf.open(os.path.join(folder, 'packet.pdf'))
        mats = []
        for i, page in enumerate(doc, 1):
            a = S1.gray_array(page)
            m = inked_blocks(a)
            C['self-check: pages whose block ratio differs from ink_features'] += abs(float(m.mean()) - S1.ink_features(a)['inked_block_ratio']) > 1e-9
            mats.append(m)
            del a
        chrome_text = identity.chrome_lines([text[n] for n in sorted(text)])
        mask = chrome_mask(mats)
        C['packets'] += 1
        C['packets with a chrome mask (some block inked on 80% of pages)'] += bool(mask is not None and mask.any())
        C['packets with repeated text lines'] += bool(chrome_text)
        for i, m in enumerate(mats, 1):
            n = i
            left = re.compile(r'this\s+page.{0,40}?blank', re.I | re.S).sub('', text[n]).strip()
            today = verdict(float(m.mean()), left, conf[n])
            today_fate = fate[n] == 'set aside: blank'
            C['self-check: pages where my verdict today differs from the run\'s fate'] += today != today_fate
            net = identity.strip_chrome(left, chrome_text).strip()
            r_out = ratio_outside(m, mask)
            new = verdict(r_out, net, conf[n])
            is_blank = role.get(n) == 'blank'
            t1 = verdict(float(m.mean()), net, conf[n])
            real = S1.detect_blank(dict(text=text[n], text_source='text_layer', inked_block_ratio=float(m.mean()), ocr_mean_conf=conf[n]), chrome_text)['is_blank']
            C['self-check: pages where the real detect_blank with T1 differs from my T1 verdict'] += bool(real) != bool(t1)
            C['T1: pages whose verdict differs from today'] += t1 != today
            C['T1: pages blank with T1 and not with B1 (T1 must be a subset of B1)'] += t1 and not new
            if t1 != today:
                t1_changed.append((os.path.basename(folder), n, role.get(n)))
            if is_blank:
                C['key blank pages'] += 1
                C['  blank today'] += today
                C['  blank with B1'] += new
                blank_max.append(r_out)
                C['  blank with T1'] += t1
                t1_blank_ink.append(float(m.mean()))
                if not t1:
                    t1_miss.append((os.path.basename(folder), n))
                if not today and new:
                    C['  blank pages newly found'] += 1
                if not new:
                    miss_detail.append((os.path.basename(folder), n, round(float(m.mean()), 4), round(r_out, 4), len(left), len(net)))
                if not today:
                    C['  today missed: image test says content'] += float(m.mean()) >= S1.BLANK_INKED_BLOCKS
                    C['  today missed: text test says content'] += len(left) >= 10 and not (conf[n] is not None and conf[n] < S1.OCR_NOISE_CONF)
            else:
                C['content pages (document or duplicate)'] += 1
                C['  content pages called blank today'] += today
                C['  content pages called blank with B1'] += new
                content_min.append(r_out)
                C['  content pages called blank with T1'] += t1
                t1_content_ink.append(float(m.mean()))
                t1_content_chars.append(len(net))
                if new != today:
                    changed.append((os.path.basename(folder), n))
            if today and not new:
                C['pages blank today and not with B1'] += 1
    print(f'=== blank pages, B1 simulated on {kind} (packet PDFs rendered at 150 dpi; run saved text; NOT blind; src unchanged); counts only')
    for k in sorted(C):
        print(f'   {C[k]:5d}  {k}')
    if blank_max and content_min:
        hi, lo = max(blank_max), min(content_min)
        print(f'   ink ratio outside the mask: highest on a key blank page {hi:.5f}; lowest on a content page {lo:.5f}; ratio {lo / hi if hi else float("inf"):.1f}x (today: highest blank {max(0.0021, 0):.4f}, lowest content 0.099, 47x per stage1_pages.py)')
    if t1_blank_ink and t1_content_ink:
        hi, lo = max(t1_blank_ink), min(t1_content_ink)
        print(f'   T1 image margin (today\'s whole-page ink ratio): highest on a key blank page {hi:.5f}; lowest on a content page {lo:.5f}; ratio {lo / hi if hi else float("inf"):.1f}x')
        print(f'   T1 text margin: the fewest characters left on a content page after removing the repeated lines {min(t1_content_chars)} (the limit is 10)')
    print(f'   T1: key blank pages not blank with T1 {t1_miss}; pages whose verdict differs from today (packet, page, key role) {t1_changed}')
    print(f'   key blank pages still not blank with B1 (packet, page, ratio today, ratio outside mask, text chars, text chars without repeated lines): {miss_detail}')
    print(f'   pages whose verdict changes on a content page: {changed}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
