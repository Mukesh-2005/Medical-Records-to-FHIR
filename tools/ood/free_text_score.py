"""Phase 4, free sentences: a MEASURING tool. It runs the pipeline's own mention reader (`extractor.mentions.find` with `blocks.find_blocks`, as Stage 3 does, without the later stages) on the
`text` of annotated records and compares what it finds with the annotation. Nothing in src/ is changed. COUNTS ONLY.

    python tools/ood/free_text_score.py <records file> [--negation cue|overlap|either] [--private <file outside the repository>]

Records: a JSON list, or one JSON object per line, each with `text`, `entity` and `filename`. An entity is {char_start, char_end, text, type} (or [char_start, char_end, text, type]); offsets are
half-open into `text`. Types read: problem, treatment, test, drug, negation (any other type is counted and ignored).
Compared: gold `problem` with found conditions; gold `treatment` with found procedures. A found mention matches a gold entity of its type one to one, exact span first, then any overlap.
Reported for problems and for procedures, with NEGATED mentions apart from affirmed ones:
  recall (affirmed gold found; negated gold found), whether the found mention carries the right context (negated or not), precision (found mentions that match a gold of their type),
  found mentions marked negated that match an affirmed gold, found mentions marked affirmed that match a negated gold, and what the unmatched found mentions overlap (a gold of another type, or nothing).
A gold problem or treatment is NEGATED when a gold `negation` entity relates to it (the owner chose CUE mode, 2026-12-24; `--negation` can still choose another):
  cue (default)  a negation entity ends before it starts, in the same sentence, with no stop word between them. One cue covers a list ("denies fever, chills or cough"): it reaches every later
                 problem of the sentence, and stops at "but", "however", "although", "though", "except", "yet", "whereas", "while", "aside" or "apart";
  overlap  a negation entity overlaps it;   either  either of the two.
TEST entities are reported APART (vitals and labs are among them; they are no procedure): per gold `test` entity, whether the mention reader found a procedure mention or a condition mention on it,
whether the row reader found a lab or vital row on it (only when the unit table is built), or none of these. A procedure mention on a test entity is "unmatched predicted, overlaps a gold of type test".
`--private` receives the missed and unmatched mentions WITH their words (and filename), so that it must lie outside the repository; the printed report holds counts only.
Offsets are checked: entities whose `text` differs from text[char_start:char_end] are counted and still used."""
import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))

STOP_WORDS = ('but', 'however', 'although', 'though', 'except', 'yet', 'whereas', 'while', 'aside', 'apart')
STOP = re.compile(r'(?i)\b(?:' + '|'.join(STOP_WORDS) + r')\b')
PAIRS = (('problem', 'condition', 'problems'), ('treatment', 'procedure', 'procedures'))
OTHER_TYPES = ('test', 'drug', 'treatment', 'problem')


def inside_repository(path):
    """True when `path` lies inside the repository (a path on another drive is outside it)."""
    try:
        return os.path.commonpath([os.path.abspath(path), ROOT]) == ROOT
    except ValueError:
        return False


def read_records(path):
    raw = open(path, encoding='utf-8').read().strip()
    if raw.startswith('['):
        data = json.loads(raw)
    else:
        data = [json.loads(line) for line in raw.splitlines() if line.strip()]
    out = []
    for r in data:
        ents = []
        for e in r.get('entity') or []:
            if isinstance(e, dict):
                ents.append(dict(start=int(e['char_start']), end=int(e['char_end']), text=e.get('text', ''), type=str(e.get('type', '')).lower()))
            else:
                ents.append(dict(start=int(e[0]), end=int(e[1]), text=e[2], type=str(e[3]).lower()))
        out.append(dict(text=r['text'], entity=ents, filename=r.get('filename', '')))
    return out


def overlap(a, b):
    return a['start'] < b['end'] and b['start'] < a['end']


def sentence_start(text, offset, bounds):
    return max(x for x in bounds if x <= offset)


def negated(ent, negations, text, bounds, mode):
    """Is this gold entity negated by a gold negation entity (see the module text)?"""
    for n in negations:
        by_overlap = overlap(n, ent)
        by_cue = n['end'] <= ent['start'] and sentence_start(text, ent['start'], bounds) <= n['start'] and not STOP.search(text[n['end']:ent['start']])
        if (mode == 'overlap' and by_overlap) or (mode == 'cue' and by_cue) or (mode == 'either' and (by_overlap or by_cue)):
            return True
    return False


def predict(text, names):
    from extractor import blocks as B
    from extractor import mentions
    specs, _, _ = mentions.find(text, names, B.find_blocks(text, names.is_item))
    return [dict(start=s['start'], end=s['end'], kind=s['kind'], context=s['context'], name=s['name']) for s in specs]


def match(golds, preds):
    """One to one, exact span first, then any overlap. -> {gold index: pred index}, set of exact pairs (gold index)."""
    pairs, exact, used = {}, set(), set()
    for stage in ('exact', 'overlap'):
        for gi, g in enumerate(golds):
            if gi in pairs:
                continue
            for pi, p in enumerate(preds):
                if pi in used:
                    continue
                if (stage == 'exact' and (g['start'], g['end']) == (p['start'], p['end'])) or (stage == 'overlap' and overlap(g, p)):
                    pairs[gi] = pi
                    used.add(pi)
                    if stage == 'exact':
                        exact.add(gi)
                    break
    return pairs, exact


def row_spans(text):
    """The lab and vital rows the row reader finds in a free text: [dict(start, end)]; [] when the unit table is not built."""
    from extractor import rows
    from extractor.units import DEFAULT_TABLE, Units
    if not os.path.exists(DEFAULT_TABLE):
        return None
    return [dict(start=r['start'], end=r['end']) for r in rows.extract_page(text, Units())[0]]


def score(records, names, mode='cue', private=None):
    from extractor import mentions
    C = collections.Counter()
    for r_n, r in enumerate(records):
        text, ents = r['text'], r['entity']
        C['records'] += 1
        C['entities'] += len(ents)
        for e in ents:
            C['type ' + e['type']] += 1
            C['entities whose text differs from text[start:end]'] += text[e['start']:e['end']] != e['text']
        bounds = mentions.sentence_bounds(text)
        negs = [e for e in ents if e['type'] == 'negation']
        preds_all = predict(text, names)
        tests = [e for e in ents if e['type'] == 'test']
        spans = row_spans(text) if tests else []
        for t in tests:
            C['test', 'gold'] += 1
            as_procedure = any(p['kind'] == 'procedure' and overlap(t, p) for p in preds_all)
            as_condition = any(p['kind'] == 'condition' and overlap(t, p) for p in preds_all)
            as_row = bool(spans) and any(overlap(t, r) for r in spans)
            C['test', 'found as a procedure mention'] += as_procedure
            C['test', 'found as a condition mention'] += as_condition
            C['test', 'found as a lab or vital row'] += as_row
            C['test', 'found by none of them'] += not (as_procedure or as_condition or as_row)
            C['test', 'row reader not available (unit table not built)'] += spans is None
        for gtype, pkind, label in PAIRS:
            golds = [dict(e, neg=negated(e, negs, text, bounds, mode)) for e in ents if e['type'] == gtype]
            preds = [p for p in preds_all if p['kind'] == pkind]
            pairs, exact = match(golds, preds)
            C[label, 'predicted'] += len(preds)
            for gi, g in enumerate(golds):
                side = 'negated' if g['neg'] else 'affirmed'
                C[label, 'gold', side] += 1
                if gi in pairs:
                    p = preds[pairs[gi]]
                    C[label, 'found', side] += 1
                    C[label, 'found exact span', side] += gi in exact
                    C[label, 'found with the right context', side] += (p['context'] == 'negated') == g['neg']
                elif private is not None:
                    private.append((label, 'MISSED', side, r['filename'], r_n, text[g['start']:g['end']]))
            matched = set(pairs.values())
            for pi, p in enumerate(preds):
                if pi in matched:
                    g = golds[[gi for gi, x in pairs.items() if x == pi][0]]
                    C[label, 'predicted matching a gold of its type'] += 1
                    C[label, 'predicted negated, gold affirmed'] += p['context'] == 'negated' and not g['neg']
                    C[label, 'predicted not negated, gold negated'] += p['context'] != 'negated' and g['neg']
                else:
                    others = {t for t in OTHER_TYPES if t != gtype and any(e['type'] == t and overlap(e, p) for e in ents)}
                    C[label, 'unmatched predicted'] += 1
                    C[label, 'unmatched predicted, overlaps a gold of type ' + (sorted(others)[0] if others else 'NONE')] += 1
                    if private is not None:
                        private.append((label, 'UNMATCHED', p['context'], r['filename'], r_n, text[p['start']:p['end']]))
    return C


def pct(a, b):
    return f'{100 * a / b:.1f}%' if b else 'n/a'


def report(C, mode):
    print(f'=== free-sentence scorer, counts only; negation mode "{mode}"' + (' (chosen by the owner)' if mode == 'cue' else ' (an ASSUMPTION about how a negation entity relates to a problem or treatment)'))
    print(f'records {C["records"]}; entities {C["entities"]}; by type ' + ', '.join(f'{k[5:]} {v}' for k, v in sorted(C.items(), key=lambda kv: str(kv[0])) if isinstance(k, str) and k.startswith('type ')))
    print(f'entities whose text differs from text[char_start:char_end]: {C["entities whose text differs from text[start:end]"]}')
    for _, _, label in PAIRS:
        print(f'-- {label.upper()}')
        for side in ('affirmed', 'negated'):
            g, f = C[label, 'gold', side], C[label, 'found', side]
            print(f'   {side:8s} gold {g:5d}: found {f:5d} ({pct(f, g)}), exact span {C[label, "found exact span", side]:5d}, with the right context {C[label, "found with the right context", side]:5d} ({pct(C[label, "found with the right context", side], g)})')
        g, f = C[label, 'gold', 'affirmed'] + C[label, 'gold', 'negated'], C[label, 'found', 'affirmed'] + C[label, 'found', 'negated']
        p, m = C[label, 'predicted'], C[label, 'predicted matching a gold of its type']
        print(f'   both     gold {g:5d}: found {f:5d} ({pct(f, g)});  predicted {p:5d}: matching a gold of its type {m:5d} (precision {pct(m, p)})')
        print(f'   predicted negated while the gold is affirmed {C[label, "predicted negated, gold affirmed"]}; predicted not negated while the gold is negated {C[label, "predicted not negated, gold negated"]}')
        for k in sorted(k for k in C if isinstance(k, tuple) and k[0] == label and str(k[1]).startswith('unmatched predicted, overlaps')):
            print(f'   {C[k]:5d}  {k[1]}')
    report_tests(C)


def report_tests(C):
    g = C['test', 'gold']
    print('-- TEST (reported apart: vitals and labs are among them; no procedure score uses them)')
    print(f'   gold {g:5d}: found as a procedure mention {C["test", "found as a procedure mention"]}, as a condition mention {C["test", "found as a condition mention"]}, '
          f'as a lab or vital row {C["test", "found as a lab or vital row"]}; found by none of them {C["test", "found by none of them"]} ({pct(C["test", "found by none of them"], g)})'
          + (f'; row reader not available for {C["test", "row reader not available (unit table not built)"]}' if C['test', 'row reader not available (unit table not built)'] else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('records')
    ap.add_argument('--negation', default='cue', choices=('cue', 'overlap', 'either'))
    ap.add_argument('--private')
    a = ap.parse_args()
    out = None
    if a.private:
        if inside_repository(a.private):
            sys.exit('STOPPED: the private file must lie outside the repository')
        out = []
    from extractor import mentions
    C = score(read_records(a.records), mentions.Names(), a.negation, out)
    report(C, a.negation)
    if out is not None:
        with open(a.private, 'w', encoding='utf-8') as f:
            for row in out:
                f.write('\t'.join(map(str, row)) + '\n')
        print(f'{len(out)} missed or unmatched mentions, with their words, written to the private file')


if __name__ == '__main__':
    main()
