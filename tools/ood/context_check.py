"""Phase 2 Step 2.5f: how well ConText marks negated, family, historical and uncertain mentions. Measurement only: nothing is changed.

    python tools/ood/context_check.py --clean <packets> <runs> --fax <packets> <runs>

1. The own gold's negated and family facts: every place on the gold page(s) where the name is printed is given to ConText, the same way the
   pipeline does it (extractor/context.py runs the worker in its own environment). This measures the marking alone, whether or not the
   extractor would find the mention. <runs> holds the extract_pages.json the pipeline or extract_cached.py wrote.
2. The 10 context rows of stress_sets/terminology_stress.csv: each row's text is one page; the target is the condition named in it (chosen
   here, in TARGETS). Their expected marks were proposed from memory and have not been verified.
Prints counts, and for the stress rows (our own test strings) each row's result.
"""
import argparse
import collections
import csv
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import score_facts as SF
from extractor import context, context_cues

SPECIAL = ('negated', 'family', 'historical', 'uncertain')
TARGETS = dict(TS143='chest pain', TS144='SOB', TS145='MI', TS146='diabetes', TS147='HTN', TS148='stroke', TS149='MI',
               TS150='breast cancer', TS151='pneumonia', TS152='chest pain')


def marks_of(pages):
    """pages: [dict(page, text, targets=[[start, end, id]])] -> {id: mark}."""
    result, info = context.run_worker(pages)
    if result is None:
        sys.exit('STOPPED: ConText could not be run: ' + info['reason'])
    out = {i: context.context_of(t) for i, t in result['targets'].items()}
    for p in pages:                                   # the pipeline's safety net (extractor/context.py safety_net), on the same targets
        spans = [(s, e) for s, e, _ in p['targets']]
        for s, e, i in p['targets']:
            if out.get(i) == 'affirmed' and context_cues.unlinked_cue(p['text'], s, e, spans):
                out[i] = 'uncertain'
    return out


def places(text, name):
    words = re.findall(r'\S+', name)
    pattern = r'(?<![A-Za-z0-9])' + r'\s+'.join(map(re.escape, words)) + r'(?![A-Za-z0-9])'
    return [(m.start(), m.end()) for m in re.finditer(pattern, text, re.I)]


def concept(printed):
    """The condition words of a printed phrase that carries its own cue ("no X", "denies X", "... with X", "... w/ X" -> X). The cue is what
    marks the mention, so the target handed to the marker must not contain it (Phase 3 step 2a)."""
    return re.split(r'(?i)(?:^|\s)(?:no|not|denies|denied|without|with|w/|had|of)\s+', printed or '')[-1].strip(' .,:;')


def own(label, packets, runs, concepts=False):
    C = collections.Counter()
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        gold = [g for g in SF.gold_of(folder)['facts'] if g.get('context') in SPECIAL]
        text = {p['page']: p['text'] for p in json.load(open(os.path.join(SF.run_folder(folder, runs), 'extract_pages.json'), encoding='utf-8'))}
        request, mine = collections.defaultdict(list), {}
        for n, g in enumerate(gold):
            mine[n] = []
            for page in g['pages']:
                for name in [g['name'], *g.get('alt_names', [])]:
                    found = places(text.get(page, ''), name)
                    if found and concepts and concept(name) != name:
                        found = [(s + text[page][s:e].rindex(concept(name)), e) for s, e in found if concept(name) in text[page][s:e]]
                    if found:
                        for start, end in found:
                            ident = f'{n}:{page}:{start}'
                            request[page].append([start, end, ident])
                            mine[n].append(ident)
                        break
        mark = marks_of([dict(page=p, text=text[p], targets=t) for p, t in sorted(request.items())])
        for n, g in enumerate(gold):
            want, got = g['context'], [mark[i] for i in mine[n] if i in mark]
            C['facts', want] += 1
            C['kind', g['kind']] += 1
            if not got:
                C['name not found on the page', want] += 1
                continue
            C['places', want] += len(got)
            C['places as ' + str(len(got)), want] += 1
            if all(m == want for m in got):
                C['right', want] += 1
            elif all(m != 'affirmed' for m in got):
                C['held back with another mark', want] += 1
            elif all(m == 'affirmed' for m in got):
                C['affirmed', want] += 1
            else:
                C['some places affirmed, some marked', want] += 1
    print(f'##### {label}: kinds of the gold facts: ' + str({k[1]: v for k, v in C.items() if k[0] == 'kind'}))
    for want in SPECIAL:
        if C['facts', want]:
            print(f'  {want}: facts {C["facts", want]} | marked {want} {C["right", want]} | another non-affirmed mark {C["held back with another mark", want]} | '
                  f'affirmed (wrong) {C["affirmed", want]} | mixed {C["some places affirmed, some marked", want]} | name not found {C["name not found on the page", want]} | '
                  f'places per fact ' + str({int(k[0].split()[-1]): v for k, v in sorted(C.items()) if k[0].startswith('places as') and k[1] == want}))


def stress():
    rows = [r for r in csv.DictReader(open(os.path.join(ROOT, 'stress_sets', 'terminology_stress.csv'), encoding='utf-8-sig')) if r['category'] == 'context']
    pages = []
    for n, r in enumerate(rows, 1):
        start = r['input_text'].index(TARGETS[r['id']])
        pages.append(dict(page=n, text=r['input_text'], targets=[[start, start + len(TARGETS[r['id']]), r['id']]]))
    mark = marks_of(pages)
    C = collections.Counter()
    print(f'##### stress rows: {len(rows)} (expected marks unverified)')
    for r in rows:
        got = mark.get(r['id'], 'no target')
        want = [w for w in ('negated', 'historical', 'family', 'uncertain') if w in r['variant_type']] or (['uncertain'] if 'hypothetical' in r['variant_type'] else [])
        result = 'right' if got in want else 'affirmed (wrong)' if got == 'affirmed' else 'another non-affirmed mark'
        C[result] += 1
        print(f'  {r["id"]} {r["input_text"]!r}: expected {r["variant_type"]} | marked {got} | {result}')
    print('  total:', dict(C))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--clean', nargs=2, required=True, metavar=('PACKETS', 'RUNS'))
    ap.add_argument('--fax', nargs=2, required=True, metavar=('PACKETS', 'RUNS'))
    a = ap.parse_args()
    own('own clean', *a.clean)
    own('own fax', *a.fax)
    own('own clean, target = the condition words only', *a.clean, concepts=True)
    own('own fax, target = the condition words only', *a.fax, concepts=True)
    stress()


if __name__ == '__main__':
    main()
