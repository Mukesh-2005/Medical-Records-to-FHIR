"""Phase 2 Step 2.4: score extracted facts against the gold table (gold_facts.json beside each answer key). Counts only.

    python tools/ood/score_facts.py --packets <folder> --ocr <folder of kept OCR> [--layer]     # the naive baseline
    python tools/ood/score_facts.py --packets <folder> --oracle [--garble]                      # self-test of the gold and the rules
    python tools/ood/score_facts.py --packets <folder> --facts <folder of pipeline runs>        # the extractor's own output (Step 2.5)
    add --gold <file name> to score against another key file in the packet folders (default gold_facts.json, the recorded key)

--ocr: either a pipeline/scorer work folder (per packet <n>/ocr.json, or <fingerprint>/ocr_pages.json) or the own-bundle OCR cache
(<bundle>.ocr.json, found through `source_bundle` in the answer key). OCR is never run here.
--layer adds a second column: the same baseline on the PDF's own text where a page uses it (tools/text_layer.py), OCR elsewhere.
--facts: the folder given to src/run.py as --out; per packet <fingerprint>/facts.json (and run.json) are read. Every emitted fact counts,
whatever its review status; facts of kinds outside the seven (demographic, encounter, provider, date) are counted and left out.
--oracle feeds the gold back in as if it were extracted: every figure must be 100% (and with --garble one digit of every number is
changed: no number may then count as right).

Prints counts only: no page text, no fact names.
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import fact_rules as R
import match_facts as MF


class Stop(Exception):
    """An error whose message is safe to print."""


J = lambda p: json.load(open(p, encoding='utf-8'))
GOLD = 'gold_facts.json'                       # the key file read by gold_of; the scorers' --gold option changes it for one run


def find_ocr(folder, key, ocr_root, n):
    pdf = os.path.join(folder, 'packet.pdf')
    options = []
    if key.get('source_bundle'):
        options.append(os.path.join(ocr_root, key['source_bundle'] + '.ocr.json'))
    fp = hashlib.sha256(open(pdf, 'rb').read()).hexdigest()[:12]
    options += [os.path.join(ocr_root, fp, 'ocr_pages.json'), os.path.join(ocr_root, fp, 'ocr.json'), os.path.join(ocr_root, str(n), 'ocr.json')]
    for path in options:
        if os.path.exists(path):
            pages = J(path)['pages']
            if len(pages) == key['page_count']:
                return pages
    raise Stop('no kept OCR with the right page count was found for one packet')


FACT_KIND = {'condition': 'condition', 'medication': 'medication', 'allergy': 'allergy', 'procedure': 'procedure', 'immunisation': 'immunization',
             'lab': 'lab_result', 'vital': 'vital_sign'}


def run_folder(folder, runs):
    fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
    path = os.path.join(runs, fp)
    if not os.path.exists(os.path.join(path, 'facts.json')):
        raise Stop('no facts.json from the pipeline was found for one packet')
    return path


TAGS = r'(?:disorder|finding|procedure|situation|substance|organism|regime/therapy|morphologic abnormality|event|observable entity|product|medicinal product|medicinal product form)'


def tagged_on_page(gold, path):
    """Ids of the gold facts whose name is printed with a SNOMED semantic tag on one of their pages (read from the text the extractor read)."""
    pages = {p['page']: p['text'].lower() for p in J(os.path.join(path, 'extract_pages.json'))}
    out = set()
    for g in gold:
        for name in [g['name'], *g.get('alt_names', [])]:
            words = R.name_key(name, g['kind']).split()
            if not words:
                continue
            pattern = r'[^a-z0-9]+'.join(re.escape(w) for w in words) + r'\)?\s*\(' + TAGS + r'\)'
            if any(re.search(pattern, pages.get(n, '')) for n in g['pages']):
                out.add(g['id'])
                break
    return out


def from_facts(path):
    """(extracted facts in the scorer's shape, counts) from a pipeline run folder. Fact.value carries name, value, unit (records.py)."""
    facts, seen = [], collections.Counter()
    for f in J(os.path.join(path, 'facts.json')):
        kind = FACT_KIND.get(f['kind'])
        seen['source ' + f.get('text_source', 'ocr')] += 1
        if not kind:
            seen['left out: other kind'] += 1
            continue
        v = f.get('value') or {}
        prose = str(f.get('extraction_method', '')).startswith('mention:')
        facts.append(dict(kind=kind, name=v.get('name') or f['source_text'], value=v.get('value'), unit=v.get('unit'), date=f.get('date'), page=f['page'], context=f.get('context', 'affirmed'), prose=prose))
    run = J(os.path.join(path, 'run.json'))
    seen['rejected on the quote check'] += run.get('facts_rejected', 0)
    return facts, seen


def gold_of(folder):
    path = os.path.join(folder, GOLD)
    if not os.path.exists(path):
        raise Stop(f'a packet has no {GOLD} (build it first)')
    return J(path)


def set_gold(name):
    """Choose the key file for this run. A bare file name inside the packet folders; nothing else."""
    global GOLD
    if os.path.basename(name) != name or not name.endswith('.json'):
        raise Stop('--gold must be a file name such as gold_facts_v2.json')
    GOLD = name


def garble(value):
    s = str(value)
    for i in range(len(s) - 1, -1, -1):
        if s[i].isdigit():
            return s[:i] + str((int(s[i]) + 1) % 10) + s[i + 1:]
    return s


def oracle(gold, garbled):
    out = []
    for g in gold['facts']:
        value = garble(g['value']) if garbled and g.get('value') else g.get('value')
        out.append(dict(kind=g['kind'], name=g['name'], value=value, unit=g.get('unit'), date=g.get('date'), page=g['pages'][0], context=g.get('context', 'affirmed')))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--ocr')
    ap.add_argument('--facts')
    ap.add_argument('--layer', action='store_true')
    ap.add_argument('--oracle', action='store_true')
    ap.add_argument('--garble', action='store_true')
    ap.add_argument('--gold', default=GOLD, help='key file in each packet folder (default: the recorded key)')
    a = ap.parse_args()
    set_gold(a.gold)
    if not a.oracle and not a.ocr and not a.facts:
        raise Stop('give --ocr (kept OCR), --facts (pipeline runs) or --oracle')

    folders = sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if not folders:
        raise Stop('no packets found in that folder')
    columns = ['gold self-test' if a.oracle else 'extractor output (facts.json)' if a.facts else 'baseline on OCR text'] + (['baseline on the PDF own text, digital pages'] if a.layer else [])
    totals = {c: collections.Counter() for c in columns}
    unfound, foreign, excluded, vague, chart, emitted = (collections.Counter() for _ in range(6))
    if a.layer:
        import text_layer as TL
    for n, folder in enumerate(folders, 1):
        key = J(os.path.join(folder, 'answer_key.json'))
        gold = gold_of(folder)
        for u in gold.get('unfound', []):
            unfound[u['kind']] += 1
        for f in gold.get('not_printed', []):
            chart[f['kind']] += 1
        for f in gold.get('foreign', []):
            foreign[f['kind']] += 1
        excluded.update(gold.get('excluded', {}))
        vague.update(gold.get('not_evidenced', {}))
        duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
        wrong = set(key.get('wrong_patient_pages', []))
        tagged = set()
        if a.oracle:
            runs = {columns[0]: oracle(gold, a.garble)}
        elif a.facts:
            extracted, seen = from_facts(run_folder(folder, a.facts))
            emitted.update(seen)
            tagged = tagged_on_page(gold['facts'], run_folder(folder, a.facts))
            runs = {columns[0]: extracted}
        else:
            ocr = find_ocr(folder, key, a.ocr, n)
            import naive_baseline as NB
            runs = {columns[0]: NB.extract([(p['page'], p['text']) for p in ocr])}
            if a.layer:
                import io
                import contextlib
                with contextlib.redirect_stdout(io.StringIO()):
                    pages = TL.apply(os.path.join(folder, 'packet.pdf'), ocr)
                runs[columns[1]] = NB.extract([(p['page'], p['text']) for p in pages])
        for c, extracted in runs.items():
            totals[c].update(MF.match(gold['facts'], extracted, duplicate_of, wrong, tagged))
        print(f'  scored {n} of {len(folders)}', flush=True)

    print(f'\nn = {len(folders)} packets; gold facts: ' + ', '.join(f"{k} {sum(t['gold', k] for t in [totals[columns[0]]])}" for k in R.KINDS))
    for c in columns:
        print(f'\n{c.upper()}   RECALL ON FINDABLE FACTS (the gold holds only facts the script could find; see the unfound share)')
        print('(found = name right; value = number right; details = unit and date right too)')
        print('\n'.join(MF.table(totals[c], unfound)))
        C = totals[c]
        side = {k[0] + ' ' + ' '.join(map(str, k[1:])): v for k, v in sorted(C.items(), key=str) if k[0] in ('close but wrong', 'partial name only', 'marked correctly', 'wrong without warning') or str(k[0]).startswith('extracted on')}
        side.update({f'gold {k[1]} {k[2]}': v for k, v in C.items() if k[0] == 'gold' and k[1] == 'special'})
        print('on the side:', side or 'none')
        if a.facts:
            print('\nrecall split by whether the name is printed with a SNOMED tag (tag mode was informed by dev counts; the tag only adds confidence):')
            print(f"{'kind':14s}{'with tag: gold':>16s}{'found':>8s}{'without: gold':>15s}{'found':>8s}")
            for k in ('condition', 'medication', 'allergy', 'procedure', 'immunization'):
                part = lambda s: (C['gold ' + s, k], f"{100 * C['found ' + s, k] / C['gold ' + s, k]:5.1f}%" if C['gold ' + s, k] else '    -')
                (g1, f1), (g2, f2) = part('with tag'), part('without tag')
                print(f'{k:14s}{g1:16d}{f1:>8s}{g2:15d}{f2:>8s}')
            print('wrong kind:', {k[1]: C[k] for k in [('cross', 'medicine filed as an allergy'), ('cross', 'allergy filed as an affirmed medication')]})
            print('negated or family gold facts emitted as affirmed:', C['special emitted affirmed', 'negated'] + C['special emitted affirmed', 'family'])
            print('medicines with a strength: emitted', C['extracted', 'medication'] - C['extracted prose', 'medication'], 'right', C['right', 'medication'] - C['right prose', 'medication'])
            print('drug names without a strength: emitted', C['extracted prose', 'medication'], 'right', C['right prose', 'medication'],
                  '| found facts that carry a non-affirmed mark:', {k: C['found but marked', k] for k in ('condition', 'medication', 'allergy', 'procedure', 'immunization') if C['found but marked', k]})
    if emitted:
        print('\nfacts read from the pipeline:', dict(emitted))
    if chart:
        print('\nnot printed (value only drawn as a chart point, not findable; neither gold nor unfound), by kind:', dict(chart))
    if unfound:
        print('\nunfound (evidence the packet prints the fact, but the value could not be confirmed), by kind:', dict(unfound))
    if vague:
        print('seen by name only, instance not evidenced (neither gold nor unfound):', dict(vague))
    if foreign:
        print('facts of wrong-patient documents (not scored), by kind:', dict(foreign))
    if excluded:
        print('truth facts left out of the gold (not one of the seven kinds, or unusable), by type:', dict(excluded))


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so no file name or page text is printed)')
