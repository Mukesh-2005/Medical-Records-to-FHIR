"""Score the current Stage 1, and the naive baseline, on a folder of packets (packet_*/packet.pdf + answer_key.json).

    python tools/ood/score.py --packets <a folder of packets>

Stage 1 is run on both readers from one OCR pass: "OCR only" and "text layer first" (tools/text_layer.py).

Prints summary numbers only: no file name, page text or per-page detail, not even in an error message.
Working files (OCR text) go into a temporary folder beside the packets folder and are deleted at the end.
Naive baseline = the whole PDF is one document, typed with the most common of Stage 1's page guesses.

How the numbers are counted (summed over all packets):
  boundary          a boundary = a page where a new document starts. The first document of a packet is not counted:
                    every method gets it for free.
  document F1       a document is right only if it has exactly the right pages (its type is scored separately).
                    Blank pages and extra copies are not part of any document; a blank page or extra copy that is
                    reported as a document of its own counts against precision.
  duplicates        either copy of a duplicated page may be the flagged one. Phase 3: a flagged page is kept, never removed; "caught" counts flags.
  page type, 7      pages whose true type is one of our seven: share given that type.
  page type, other  pages whose true type is none of our seven: share labelled "other".
  average of both   the mean of those two shares (answering "other" everywhere gives 50%).
  page type, all    every page. "other" pages need the answer "other"; blank and duplicate pages must be
                    recognised as such.
  wrong patient     pages of another person that were set aside (only packets scored for identity).
Columns: OCR only, text layer first (the one the pipeline uses is marked *), the naive baseline on the pipeline's reader.
--other-check adds the switched-off "other" check (tools/type_gate.py, FAILURES I48) on the pipeline's reader.
Also: which pages used the text layer, boundaries lost and gained against OCR only, and on digital pages how much of the
text layer's words and numbers OCR gets (the layer is the reference).
The true-vs-given tables count real document pages only (blank pages and extra copies are not in them).
"""
import argparse, collections, contextlib, glob, json, os, re, subprocess, sys, tempfile, traceback, warnings

warnings.filterwarnings('ignore')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import type_map as TM
import type_gate as TG
import text_layer as TL


class Stop(Exception):
    """An error whose message is safe to print."""


def truth_of(key):
    docs = [(sorted(d['pages']), d['type']) for d in key['documents']]
    return dict(docs=docs, pages=key['page_count'],
                content={p: t for pages, t in docs for p in pages},
                blank={p['page'] for p in key['pages'] if p['role'] == 'blank'},
                copy_of={p['page']: p['duplicate_of'] for p in key['pages'] if p['role'] == 'duplicate'},
                wrong={p['page']: p['wrong_patient'] for p in key['pages'] if p.get('wrong_patient')},
                identity=key.get('identity_scored', False))


def score_packet(truth, pred, C):
    """pred = dict(docs=[(pages, type)], blank=set, removed=set, aside=set, labels={page: type}, optional). Adds counts to C."""
    content, copy_of = truth['content'], truth['copy_of']

    kept = {p for pages, _ in pred['docs'] for p in pages}
    stands_for = {}                                          # a kept copy stands in for an original that was removed
    for copy, original in sorted(copy_of.items()):
        if original not in kept and copy in kept and original not in stands_for.values():
            stands_for[copy] = original
    found = []                                               # (real pages, start page) of every predicted document
    given = {}                                               # page -> predicted type
    for pages, kind in pred['docs']:
        mapped = sorted({stands_for.get(p, p) for p in pages})
        real = [p for p in mapped if p in content]
        found.append((real, real[0] if real else mapped[0]))
        for p in pages:
            given[stands_for.get(p, p)] = pred.get('labels', {}).get(p, kind)

    first = min(content)
    true_starts = {pages[0] for pages, _ in truth['docs']} - {first}
    pred_starts = {start for _, start in found} - {first}
    C['boundary right'] += len(true_starts & pred_starts)
    C['boundary true'] += len(true_starts)
    C['boundary predicted'] += len(pred_starts)

    true_sets = {tuple(pages) for pages, _ in truth['docs']}
    right = len(true_sets & {tuple(real) for real, _ in found if real})
    C['documents right'] += right
    C['documents true'] += len(truth['docs'])
    C['documents predicted'] += len(found)
    C['packets perfect'] += right == len(truth['docs']) == len(found)
    C['packets'] += 1
    C['pages'] += truth['pages']

    for p, kind in content.items():
        ok = given.get(p) == kind
        if kind in TM.OUR_TYPES:
            C['seven true'] += 1
            C['seven right'] += ok
        C['all right'] += ok
        C['other pages'] += kind == 'other'
        C['other right'] += kind == 'other' and ok
        C['table', kind, given.get(p, 'removed')] += 1
        C['real pages removed'] += p not in given
    C['blank true'] += len(truth['blank'])
    C['blank right'] += len(truth['blank'] & pred['blank'])
    flagged = pred.get('copies', {})                         # {flagged page: the page it copies}: kept in the output, never deleted
    set_aside = pred['removed'] | set(flagged)
    caught = sum(c in set_aside or o in set_aside for c, o in copy_of.items())
    group = lambda p: copy_of.get(p, p)                      # a page and its copies are one group
    C['real flagged'] += sum(group(p) != group(o) for p, o in flagged.items())
    C['duplicate true'] += len(copy_of)
    C['duplicate right'] += caught
    C['all right'] += len(truth['blank'] & pred['blank']) + caught
    C['set aside'] += len(pred['aside'])

    if truth['identity']:
        for p, how in truth['wrong'].items():
            C['wrong true'] += 1
            C['wrong caught'] += p in pred['aside']
            C[f'wrong true {how}'] += 1
            C[f'wrong caught {how}'] += p in pred['aside']
        C['wrong false alarms'] += len(pred['aside'] - set(truth['wrong']))
    return true_starts & pred_starts


def predict(PL, M, pdf, pages):
    """Stage 1 on one reader's pages -> (prediction, prediction with the "other" check, naive baseline)."""
    recs = PL.records_for(pdf, pages)
    res = PL.stage1(recs, M)
    ours = dict(docs=[(d['pages'], d['type']) for d in res['documents']], blank=set(res['blank']),
                removed=set(res['duplicates_dropped']), copies=res.get('suspected_copies', {}), aside=set(res.get('quarantined_pages', [])))
    checked = dict(ours, labels=TG.label_pages(res['documents'], recs, pages, PL._counter))
    guesses = collections.Counter(r['ptype'] for r in recs if r['page'] not in ours['blank'])
    common = guesses.most_common(1)[0][0] if guesses else 'other'
    naive = dict(docs=[([r['page'] for r in recs], common)], blank=set(), removed=set(), aside=set())
    return ours, checked, naive


def word_errors(layer_text, ocr_text, C):
    """How much of the text layer's words (2+ letters) and numbers (decimal point kept) OCR found, each as often as printed."""
    for name, rx in (('words', r'[A-Za-z]{2,}'), ('numbers', r'\d+(?:[.,]\d+)*')):
        truth = collections.Counter(re.findall(rx, layer_text.lower()))
        seen = collections.Counter(re.findall(rx, ocr_text.lower()))
        C[name, 'total'] += sum(truth.values())
        C[name, 'missed'] += sum((truth - seen).values())


def share(a, b):
    return f'{100 * a / b:5.1f}%  ({a}/{b})' if b else '    -   (none)'


def rows(C):
    p = C['boundary right'] / C['boundary predicted'] if C['boundary predicted'] else None
    r = C['boundary right'] / C['boundary true'] if C['boundary true'] else 0
    f1 = 2 * C['documents right'] / (C['documents true'] + C['documents predicted'])
    wrong = share(C['wrong caught'], C['wrong true']) if C['wrong true'] else 'no such pages'
    return [('boundary precision', share(C['boundary right'], C['boundary predicted']) if p is not None else '    -   (none predicted)'),
            ('boundary recall', share(C['boundary right'], C['boundary true'])),
            ('document F1', f'{100 * f1:5.1f}%'),
            ('documents exactly right', share(C['documents right'], C['documents true'])),
            ('documents reported', str(C['documents predicted'])),
            ('packets segmented perfectly', f"{C['packets perfect']}/{C['packets']}"),
            ('page type, our 7 types', share(C['seven right'], C['seven true'])),
            ('page type, "other" pages', share(C['other right'], C['other pages'])),
            ('average of 7 and "other"', f"{50 * (C['seven right'] / max(C['seven true'], 1) + C['other right'] / C['other pages']):5.1f}%" if C['other pages'] else '    -   (no "other" pages)'),
            ('page type, all pages', share(C['all right'], C['pages'])),
            ('wrong-patient pages caught', wrong),
            ('  of which: other dataset', f"{C['wrong caught easy_other_dataset']}/{C['wrong true easy_other_dataset']}"),
            ('  of which: same style', f"{C['wrong caught hard_same_style']}/{C['wrong true hard_same_style']}"),
            ('pages set aside for review', str(C['set aside'])),
            ('blank pages caught', f"{C['blank right']}/{C['blank true']}"),
            ('duplicate pages caught', f"{C['duplicate right']}/{C['duplicate true']}"),
            ('real pages flagged as a copy (kept)', str(C['real flagged'])),
            ('real pages removed by mistake', str(C['real pages removed']))]


def table(C):
    """True type (rows) against given type (columns), as page counts."""
    kinds = list(TG.CHECKED_TYPES) + ['other']
    columns = kinds + ['removed']
    short = dict(lab_report='lab', discharge_summary='disch', radiology_report='radio', intake_form='intake', insurance='insur',
                 cover_sheet='cover', nursing_note='nurse', other='other', removed='removed')
    lines = [f"{'true / given':14s}" + ''.join(f'{short[c]:>8s}' for c in columns) + f"{'total':>8s}"]
    for t in kinds:
        counts = [C['table', t, c] for c in columns]
        if sum(counts):
            lines.append(f'{short[t]:14s}' + ''.join(f'{n or ".":>8}' for n in counts) + f'{sum(counts):>8d}')
    return '\n'.join(lines)


def code_version():
    git = lambda *a: subprocess.run(['git', '-C', HERE, *a], capture_output=True, text=True).stdout.strip()
    return git('rev-parse', '--short', 'HEAD') + (' + uncommitted changes' if git('status', '--porcelain', '--', os.path.dirname(HERE)) else '')


@contextlib.contextmanager
def silence():
    """Nothing from the pipeline reaches the screen (a real file object: some modules reconfigure the stream)."""
    with open(os.devnull, 'w', encoding='utf-8') as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
        yield


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--model', nargs='+', default=['all'], help="Stage 1 model(s): 'all' is the one in real use")
    ap.add_argument('--other-check', action='store_true', help='also score the switched-off "other" check')
    ap.add_argument('--work', help='keep the working files (OCR text) here instead of a temporary folder')
    a = ap.parse_args()

    folders = sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if not folders:
        raise Stop('no packets found in that folder')

    with silence():
        import pipeline as PL
        models = {m: PL.load_model(m) for m in a.model}
    used = 'text layer first' if TL.ENABLED else 'OCR only'
    columns = [('OCR only', ('ocr', 0)), ('text layer first', ('layer', 0))]
    if a.other_check:
        columns.append(('"other" check', ('layer' if TL.ENABLED else 'ocr', 1)))
    columns.append(('naive baseline', ('layer' if TL.ENABLED else 'ocr', 2)))
    totals = {m: collections.defaultdict(collections.Counter) for m in a.model}
    reading, errors = collections.Counter(), collections.Counter()
    failures = 0

    keep = a.work and os.path.abspath(a.work)
    with tempfile.TemporaryDirectory(prefix='score_work_', dir=os.path.dirname(os.path.abspath(a.packets))) as temp:
        for n, folder in enumerate(folders, 1):
            key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
            truth = truth_of(key)
            pdf = os.path.join(folder, 'packet.pdf')
            out = os.path.join(keep or temp, str(n))
            os.makedirs(out, exist_ok=True)
            with silence():
                ocr = PL.ocr_pdf(pdf, out)
                if len(ocr) != truth['pages']:
                    raise Stop('a packet and its answer key disagree on the number of pages')
                failures += sum(bool(p['error']) for p in ocr)
                layer = TL.apply(pdf, ocr)
                shown_as = {p['page']: p.get('rendering') or p['role'] for p in key['pages']}
                for o, p in zip(ocr, layer):
                    reading[shown_as[p['page']], 'pages'] += 1
                    if p['source'] == 'text_layer':
                        reading[shown_as[p['page']], 'layer'] += 1
                        if shown_as[p['page']] == 'digital':
                            word_errors(p['text'], o['text'], errors)
                for m, M in models.items():
                    preds = dict(ocr=predict(PL, M, pdf, ocr), layer=predict(PL, M, pdf, layer))
                    right = {}
                    for name, (reader, which) in columns:
                        right[name] = score_packet(truth, preds[reader][which], totals[m][name])
                    totals[m]['change']['lost'] += len(right['OCR only'] - right['text layer first'])
                    totals[m]['change']['gained'] += len(right['text layer first'] - right['OCR only'])
            print(f'  scored {n} of {len(folders)}', flush=True)

    for m in a.model:
        C = totals[m]
        main_run = C[used]
        print(f"\nn = {main_run['packets']} packets, {main_run['pages']} pages, {main_run['documents true']} documents"
              f"\ncode {code_version()} | model stage1_{m}, built {models[m]['built']} | pages OCR failed on: {failures}")
        print(f"\n{'':32s}" + ''.join(f"{name + (' *' if name == used else ''):26s}" for name, _ in columns))
        table_rows = [rows(C[name]) for name, _ in columns]
        for cells in zip(*table_rows):
            print(f'{cells[0][0]:32s}' + ''.join(f'{value:26s}' for _, value in cells))
        print(f"boundaries, text layer first against OCR only: {C['change']['lost']} lost, {C['change']['gained']} gained")
        if main_run['other pages']:
            print(f"for comparison, answering 'other' on every page would score {share(main_run['other pages'], main_run['pages']).strip()} on all pages")
        for name in ('OCR only', 'text layer first'):
            print(f"\n{name.upper()}\n{table(C[name])}")

    kinds = sorted({k for k, _ in reading})
    print('\npages read from the text layer: ' + ', '.join(f"{k} {reading[k, 'layer']} of {reading[k, 'pages']}" for k in kinds))
    if errors['words', 'total']:
        print('on digital pages, OCR missed (text layer as reference): ' + ', '.join(
            f"{name} {share(errors[name, 'missed'], errors[name, 'total']).strip()}" for name in ('words', 'numbers')))


if __name__ == '__main__':
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:      # an ordinary traceback could print a file name
        mine = [f for f in traceback.extract_tb(e.__traceback__) if os.path.dirname(HERE) in os.path.abspath(f.filename)]
        where = f'{os.path.basename(mine[-1].filename)} line {mine[-1].lineno}' if mine else 'a library'
        sys.exit(f'STOPPED: {type(e).__name__} in {where} (message withheld so no file name or page text is printed)')
