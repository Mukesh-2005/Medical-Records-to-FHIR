"""What the second sealed set missed, in numbers only (docs/sealed_set2_results.md). The OWNER runs it: scripts/set2_missed.cmd. It reads saved results,
writes nothing, runs nothing again and pays nothing. No name, value or word of a page is printed.

    python tools/ood/set2_missed.py --set <folder> [--out <results folder>]

A missed fact is a distinct fact of the key that the deciding score did not find; it is counted on the first page the key gives for it."""
import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fact_rules as R
import score_distinct as SD
import score_facts as SF
import sealed_compare as S
import sealed_key as K
import sealed_set2 as T

J = SF.J
WHERE = ('page not sent to the LLM', 'the number is not in the page text we read', 'the name is not in the page text we read',
         'both are in the text, listed with another number', 'both are in the text, not listed under that name')


def why_not_sent(page, verdict):
    """None if the page was sent; else the reason. The page's own words are never part of it."""
    from extractor.llm_facts import is_read
    letters = sum(c.isalnum() for c in page['text'])
    if page['doc_id'] is None or not is_read(page['fate']):
        known = 'set aside as blank' if page['fate'] == 'set aside: blank' else "held as another patient's" if page['fate'].startswith('quarantined') else 'set aside for another reason'
        return f'{known} ({letters} letters and digits were read on it)'
    if not page['text'].strip():
        return 'no text could be read on it'
    return "held as another patient's" if verdict.get(page['page']) == 'quarantined' else None


def wanted(gold):
    """{distinct fact: (first page, every name)} of the key, as sealed_compare.decide counts them."""
    out = {}
    for g in sorted((g for g in gold if g['context'] == 'affirmed'), key=lambda g: g['pages'][0]):
        out.setdefault(SD.key(g['kind'], g['name'], g.get('value')), (g['pages'][0], [g['name'], *g.get('alt_names', [])]))
    return out


def found(gold, listed, pages):
    """The distinct facts of the key that were found: one call of the frozen scorer for each."""
    out = set()
    for main in wanted(gold):
        one = [g for g in gold if g['context'] == 'affirmed' and SD.key(g['kind'], g['name'], g.get('value')) == main]
        if S.decide(one, listed, pages)[2]:
            out.add(main)
    return out


def where(main, names, page, listed, sent):
    kind, _, number = main
    if page['page'] not in sent:
        return WHERE[0]
    numbers = {R.number(n) for n in re.findall(r'\d+(?:[.,]\d+)*', page['text'])}
    if number is not None and number not in numbers and -number not in numbers:
        return WHERE[1]
    text = f' {R.name_key(page["text"])} '
    keys = {R.name_key(n, kind) for n in names} - {''}
    if not any(all(f' {w} ' in text for w in k.split()) for k in keys):
        return WHERE[2]
    return WHERE[3] if number is not None and any(e['kind'] == kind and R.name_key(e['name'], kind) in keys for e in listed) else WHERE[4]


def table(title, rows, total):
    """rows: {label: [in the key, missed by the rules, by the combined version, by the LLM alone]}"""
    lines = ['', f'{title:42s}{"in the key":>11s}{"rules":>8s}{"combined":>10s}{"LLM alone":>11s}']
    lines += [f'{str(label):42s}{r[0]:11d}{r[1]:8d}{r[2]:10d}{r[3]:11d}' for label, r in rows.items()]
    return lines + [f'{"total":42s}{total[0]:11d}{total[1]:8d}{total[2]:10d}{total[3]:11d}']


def report(set_folder, out=None):
    out = K.results_folder(set_folder, out)
    if not os.path.isfile(os.path.join(out, 'result.txt')):
        raise K.Stop('this set has no result yet: this command is only for a finished set')
    if K.is_locked_as_now(set_folder, out) is not True:
        raise K.Stop('the PDF or the answer key was changed after the run')
    lines = ['MISSED FACTS OF THE SECOND SEALED SET. From saved results: nothing is run again or paid. Numbers only.']
    for n, (folder, gold, pages, _) in enumerate(K.read_set(set_folder), 1):
        path = SF.run_folder(folder, os.path.join(out, 'combined'))
        text = {p['page']: p for p in J(os.path.join(path, 'extract_pages.json'))}
        verdict = {int(k): v for k, v in J(os.path.join(path, 'identity.json'))['verdict'].items()}
        reasons = {p: why_not_sent(text[p], verdict) for p in sorted(text)}
        sent = {p for p, why in reasons.items() if why is None}
        alone, _ = T.llm_alone(path, os.path.join(out, 'combined', 'llm_replies'))
        sides = [S.listed(folder, os.path.join(out, 'ours')), S.listed(folder, os.path.join(out, 'combined')), alone]
        facts = wanted(gold)
        got = [found(gold, side, pages) for side in sides]
        for side, hit in zip(sides, got):
            if S.decide(gold, side, pages)[::2] != (len(facts), len(hit)):
                raise K.Stop('these counts do not add up to the score; tell Claude')
        lines += ['', f'packet {n}: {len(sent)} of {len(text)} pages were sent to the LLM']
        lines += [f'   page {p} was not sent: {why}. In the key it is {"another patient" if pages[p]["patient"] == "other" else "the packet patient"}\'s page, '
                  f'{"scanned" if pages[p]["scanned"] == "yes" else "not scanned"}, with {sum(first == p for first, _ in facts.values())} facts' for p, why in reasons.items() if why]
        by = [collections.OrderedDict(), collections.OrderedDict(), collections.OrderedDict()]
        for p in sorted(pages):
            by[0][f'page {p}' + (' (scanned)' if pages[p]['scanned'] == 'yes' else '') + ('' if p in sent else ' (not sent)')] = [0] * 4
        labels = dict(zip(sorted(pages), by[0]))
        for kind in R.KINDS:
            by[1][kind] = [0] * 4
        by[2].update({'scanned': [0] * 4, 'not scanned': [0] * 4})
        total = [0] * 4
        for main, (page, _) in facts.items():
            add = [1] + [main not in hit for hit in got]
            for row in (by[0][labels[page]], by[1][main[0]], by[2]['scanned' if pages[page]['scanned'] == 'yes' else 'not scanned'], total):
                row[:] = [a + b for a, b in zip(row, add)]
        for title, rows in zip(('MISSED, BY PAGE', 'MISSED, BY KIND', 'MISSED, BY SCANNED OR NOT'), by):
            lines += table(title, rows, total)
        causes = collections.Counter(where(main, names, text[page], sides[1], sent) for main, (page, names) in facts.items() if main not in got[1])
        lines += ['', 'WHERE THE COMBINED VERSION LOST THEM (looked up in the text of that page)'] + [f'{causes[w]:5d}  {w}' for w in WHERE]
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--set', required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    print(report(a.set, a.out))


if __name__ == '__main__':
    try:
        main()
    except (K.Stop, SF.Stop) as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
