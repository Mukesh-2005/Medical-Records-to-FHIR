"""I143 (read-only, seen sets only): WHY a planted blank page or a planted copy was not flagged. COUNTS and signal values only; no page text is printed. Nothing is changed.

    python tools/ood/copy_miss_causes.py dev <packets folder> <run folder of dev>
    python tools/ood/copy_miss_causes.py fax <own_clean packets folder> <run folder of fax>     (the fax PDFs are bundles/mixed/<bundle>.fax.pdf; the run folder holds the OCR kept by the full run)

It re-runs Stage 1 (`tools/pipeline.stage1`) on the kept OCR exactly as tools/ood/score_copies.py does, then, for every planted page that was not caught:
  blank page:  the signals of `stage1_pages.detect_blank` (picture says blank? text says blank? the two disagree?) and the reason it is not blank;
  copy:        the signals of `tools/duplicates.find` in the order it tests them (same page type, same numbers, text similarity, identity) for the pair (copy, original),
               and whether the second tier (`pipeline.second_tier`) flagged either page. The first signal that fails is the cause.
A pair counts as caught the way tools/ood/score.py counts it: the copy or its original is flagged."""
import collections
import difflib
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'src')]
import score as SC
import text_layer as TL
import duplicates as DUP


def fp_of(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def pages_of(pdf, cached, work):
    import shutil
    os.makedirs(work, exist_ok=True)
    shutil.copyfile(cached, os.path.join(work, 'ocr_pages.json'))
    return TL.read_pages(pdf, work)


def number_difference(ta, tb):
    """The numbers that do not match between two pages: (slips, only_one_side). A slip is an unmatched number with an unmatched partner on the other page that differs by at most
    one inserted, dropped or changed character (an OCR digit slip); the rest have no partner (a number printed or read on one page only: a cut or noisy line, a stamp)."""
    x, y = collections.Counter(DUP.NUMBER.findall(ta)), collections.Counter(DUP.NUMBER.findall(tb))
    ra, rb = list((x - y).elements()), list((y - x).elements())

    def close(u, v):
        if u == v:
            return True
        if abs(len(u) - len(v)) > 1:
            return False
        if len(u) == len(v):
            return sum(c != d for c, d in zip(u, v)) <= 1
        short, long = sorted((u, v), key=len)
        return any(long[:i] + long[i + 1:] == short for i in range(len(long)))
    slips = 0
    for u in list(ra):
        m = next((v for v in rb if close(u, v)), None)
        if m is not None:
            rb.remove(m)
            ra.remove(u)
            slips += 1
    return slips, len(ra) + len(rb)


def pair_signals(a, b, text, words):
    """The tests of duplicates.find in its own order, for the pair (a, b) of records. -> (first failing test or 'all pass', details)."""
    p, q = a['page'], b['page']
    if a['ptype'] != b['ptype']:
        return 'page types differ', f"{a['ptype']} / {b['ptype']}"
    scanned = not (a.get('from_layer') and b.get('from_layer'))
    x, y = collections.Counter(DUP.NUMBER.findall(text[p])), collections.Counter(DUP.NUMBER.findall(text[q]))
    most = max(sum(x.values()), sum(y.values()))
    share = (sum((x & y).values()) / most) if most else 1.0
    if not DUP.same_numbers(text[p], text[q], scanned):
        slips, alone = number_difference(text[p], text[q])
        na, nb = sum(x.values()), sum(y.values())
        spread = 'the two pages carry very different numbers of numbers (a part of one page lost or unreadable)' if min(na, nb) < 0.8 * max(na, nb) \
            else 'the two pages carry about the same number of numbers but many differ (a noisy scan)'
        ratio = difflib.SequenceMatcher(None, words[p], words[q], autojunk=False).ratio() if min(len(words[p]), len(words[q])) >= DUP.MIN_TEXT else 0.0
        later = 'text similarity %.3f (%s), identities %s' % (ratio, 'passes' if ratio >= DUP.SIMILARITY else 'would also fail', 'differ' if DUP.different_patients(text[p], text[q]) else 'do not differ')
        return 'numbers differ: ' + spread, f'{slips} digit slips, {alone} numbers on one page only; {later}; {share:.2f} of the numbers equal ({"scan: needs 0.95" if scanned else "text layer: needs all"}); {sum(x.values())} / {sum(y.values())} numbers'
    wa, wb = words[p], words[q]
    if min(len(wa), len(wb)) < DUP.MIN_TEXT:
        return 'too little text to compare', f'{min(len(wa), len(wb))} characters (needs {DUP.MIN_TEXT})'
    if not DUP.similar(wa, wb):
        m = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
        return 'text similarity under 0.95', f'ratio {m.ratio():.3f}, lengths {len(wa)} / {len(wb)}'
    if DUP.different_patients(text[p], text[q]):
        return 'identities differ', ''
    return 'all pass', ''


def main(kind, packets, runs):
    import importlib
    with SC.silence():
        import pipeline as PL
        model = PL.load_model('all')
    blanks, copies = collections.Counter(), collections.Counter()
    detail = []
    total = collections.Counter()
    folders = sorted(d for d in glob.glob(os.path.join(packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        for n, folder in enumerate(folders):
            key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
            truth = SC.truth_of(key)
            if kind == 'fax':
                pdf = os.path.join(ROOT, 'bundles', 'mixed', key['source_bundle'] + '.fax.pdf')
            else:
                pdf = os.path.join(folder, 'packet.pdf')
            cached = os.path.join(runs, fp_of(pdf), 'ocr_pages.json')
            if not os.path.isfile(cached):
                sys.exit('no kept OCR for ' + os.path.basename(folder))
            with SC.silence():
                pages = pages_of(pdf, cached, os.path.join(temp, str(n)))
                recs = PL.records_for(pdf, pages)
                res = PL.stage1(recs, model)
            by = {r['page']: r for r in recs}
            import identity
            chrome = identity.chrome_lines([r['text'] for r in recs])               # lines printed on at least 80% of the pages (running header and footer)
            flagged = set(res.get('suspected_copies', {})) | set(res['duplicates_dropped'])
            live = [r for r in recs if not r['is_blank']]
            text = DUP.masked({r['page']: r['text'] for r in live})
            words = {p: DUP._words(t) for p, t in text.items()}
            name = os.path.basename(folder)
            # ---- blanks
            for pg in sorted(truth['blank']):
                total['blank pages planted'] += 1
                r = by[pg]
                if pg in res['blank']:
                    total['blank pages caught'] += 1
                    continue
                left = identity.strip_chrome(r['text'], chrome).strip()
                if r['blank_by_image'] and r.get('blank_by_text') is False and len(left) < 10:
                    cause = 'the picture says blank; the only text is the running header or footer (chrome) that every page prints'
                elif r['blank_by_image'] and r.get('blank_by_text') is False:
                    cause = 'the picture says blank, the text does not (text longer than 9 characters and OCR confidence not under the noise line)'
                elif not r['blank_by_image']:
                    cause = 'the picture is not blank enough (inked-block ratio over the line)' + ('' if r.get('blank_by_text') is not True else '; the text says blank')
                else:
                    cause = 'other'
                blanks[cause] += 1
                detail.append(f"{name} page {pg}: blank NOT caught | inked_block_ratio {r['inked_block_ratio']:.4f} | blank_by_image {r['blank_by_image']} | blank_by_text {r.get('blank_by_text')} "
                              f"| ocr_mean_conf {r.get('ocr_mean_conf')} | words {r['n_words']} | flagged as a copy {pg in flagged} | characters left after removing chrome: {len(left)} | chrome lines in the packet: {len(chrome)}")
            # ---- copies
            for c, o in sorted(truth['copy_of'].items()):
                total['copy pages planted'] += 1
                if c in flagged or o in flagged:
                    total['copy pages caught'] += 1
                    continue
                if by[c]['is_blank'] or by[o]['is_blank']:
                    cause, info = 'one of the two pages was taken for blank', f"copy blank {by[c]['is_blank']}, original blank {by[o]['is_blank']}"
                else:
                    cause, info = pair_signals(by[c], by[o], text, words)
                copies[cause] += 1
                detail.append(f'{name} copy {c} of {o}: NOT caught | first failing test: {cause} | {info}')
    print(f'set {kind}: {len(folders)} packets')
    print(f"blank pages: planted {total['blank pages planted']}, caught {total['blank pages caught']}")
    for k, v in blanks.most_common():
        print(f'   missed ({v}): {k}')
    print(f"copies: planted {total['copy pages planted']}, caught {total['copy pages caught']}")
    for k, v in copies.most_common():
        print(f'   missed ({v}): first failing test = {k}')
    print('--- one line per missed page (signals only)')
    for d in detail:
        print(d)


if __name__ == '__main__':
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    main(*sys.argv[1:4])
