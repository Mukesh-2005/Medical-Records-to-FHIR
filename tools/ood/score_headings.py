"""Phase 4 item 1, change 2: scorer for the owner's blind heading test. COUNTS ONLY.

    python tools/ood/score_headings.py <csv file> [--r1 on|off|both] [--show-misses]

The CSV has two columns, `heading,kind` (a header row; kind = conditions | procedures | neither). Each row is one heading line as printed on a page, with or without its colon. A heading is
scored by what the pipeline would do with it, using the code of extractor/blocks.py as it is built (the same functions that find blocks in a page):
  * it is a heading only if its shape passes `looks_like_heading` (at most 8 words, no digit, a colon at the end or mostly capitals); a line that fails that shape opens nothing;
  * its category is `blocks.category(heading)`; the category `problems` opens a conditions list, `procedures` opens a procedures list; every other category, and no category, opens neither
    (a `family` heading lists conditions marked as family, so it counts as neither here; the table of categories by kind below shows it separately).
Marks (written by the owner's test, not by this tool): per kind, the share of headings that open the right kind; `neither` headings that open a conditions or procedures list (false opens);
conditions headings that open procedures and the other way round (wrong kind).
`--r1` switches rule R1 (the ten record-state words, CHANGE2_R1) for the run: `both` prints off and on side by side, which is the "own gain" of R1 on this file.
Default output is counts only; `--show-misses` also prints the heading text of each wrong row (for the owner, after the owner has said the set is read). Never run on `data/blind\\blind_headings`
by Claude (CLAUDE.md rule 3d): the owner runs it. Tested on invented files only (tests/test_score_headings.py)."""
import argparse
import collections
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from extractor import blocks

KINDS = ('conditions', 'procedures', 'neither')
OPENS = {'problems': 'conditions', 'procedures': 'procedures'}


def predicted(heading):
    """(kind, category) the pipeline gives a heading line."""
    text = heading.strip().rstrip(':').strip()
    if not blocks.looks_like_heading(text + ':'):
        return 'neither', 'not a heading by shape'
    cat = blocks.category(text)
    return OPENS.get(cat, 'neither'), cat or 'no category'


def cause(heading):
    """Why a heading opens what it opens (words only, mirrors blocks.category and blocks.looks_like_heading; no new rule)."""
    text = heading.strip().rstrip(':').strip()
    if not blocks.looks_like_heading(text + ':'):
        words = text.split()
        if len(words) > blocks.MAX_HEADING_WORDS:
            return f'shape: more than {blocks.MAX_HEADING_WORDS} words'
        if any(c.isdigit() for c in text):
            return 'shape: holds a digit'
        if blocks.BULLET.match(heading):
            return 'shape: starts like a bullet'
        return 'shape: no colon and not mostly capitals'
    cat = blocks.category(text)
    if cat:
        return f'category {cat}'
    import re
    words = blocks.words_of(re.sub(r'\([^)]*\)', ' ', text))
    if not words or len(words) > blocks.MAX_HEADING_WORDS:
        return 'no words left after the brackets are taken out'
    joined = ' ' + ' '.join(words) + ' '
    allowed = blocks.QUALIFIERS | blocks.RECORD_STATE if blocks.switches.on('r1') else blocks.QUALIFIERS
    best = None
    for name, phrases in blocks.VOCAB['categories']:
        for phrase in sorted(phrases, key=len, reverse=True):
            if f' {phrase} ' in joined:
                bad = [w for w in joined.replace(f' {phrase} ', ' ', 1).split() if w not in allowed]
                if best is None or len(bad) < len(best[2]):
                    best = (name, phrase, bad)
    if best is None:
        return 'no section word of the vocabulary in it'
    return f'section word "{best[1]}" ({best[0]}) but other words are not qualifiers: ' + ', '.join(best[2])


def read_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or {'heading', 'kind'} - {(n or '').strip().lower() for n in reader.fieldnames}:
            raise SystemExit('the CSV needs the columns heading,kind')
        rows, bad = [], 0
        for r in reader:
            r = {(k or '').strip().lower(): (v or '') for k, v in r.items()}
            kind = r['kind'].strip().lower()
            if not r['heading'].strip() or kind not in KINDS:
                bad += 1
                continue
            rows.append((r['heading'], kind))
    return rows, bad


def score(rows):
    """Counts: per true kind, how many headings the pipeline opens as each kind and by which category."""
    out = dict(n=len(rows), by_kind=collections.Counter(k for _, k in rows), confusion=collections.Counter(), categories=collections.defaultdict(collections.Counter), misses=[], causes=collections.Counter())
    for heading, kind in rows:
        pred, cat = predicted(heading)
        out['confusion'][(kind, pred)] += 1
        out['categories'][kind][cat] += 1
        if pred != kind:
            out['misses'].append((kind, pred, heading))
            out['causes'][(kind, pred, cause(heading))] += 1
    return out


def summary(s):
    c, n = s['confusion'], s['by_kind']
    lines = []
    for kind in ('conditions', 'procedures'):
        right = c[(kind, kind)]
        lines.append(f'  {kind:11s} headings {n[kind]:4d}: open the right kind {right:4d} ({100 * right / n[kind]:.1f}%)' if n[kind] else f'  {kind:11s} headings 0')
    wrong = c[('conditions', 'procedures')] + c[('procedures', 'conditions')]
    false_open = c[('neither', 'conditions')] + c[('neither', 'procedures')]
    lines.append(f'  wrong kind (conditions opened as procedures or the other way): {wrong}')
    lines.append(f'  neither headings {n["neither"]:4d}: false opens (a conditions or procedures list opened) {false_open}' + (f' ({100 * false_open / n["neither"]:.1f}%)' if n['neither'] else ''))
    for kind in KINDS:
        if n[kind]:
            lines.append(f'  by category, {kind}: ' + ', '.join(f'{cat} {k}' for cat, k in sorted(s['categories'][kind].items(), key=lambda x: (-x[1], x[0]))))
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv')
    ap.add_argument('--r1', choices=['on', 'off', 'both'], default='both')
    ap.add_argument('--show-misses', action='store_true')
    a = ap.parse_args()
    rows, bad = read_rows(a.csv)
    print(f'rows {len(rows)} (skipped as not valid: {bad})')
    results = {}
    for setting in (['off', 'on'] if a.r1 == 'both' else [a.r1]):
        os.environ['CHANGE2_R1'] = '1' if setting == 'on' else '0'
        results[setting] = score(rows)
        print(f'R1 {setting}:')
        print('\n'.join(summary(results[setting])))
    if a.r1 == 'both':
        off, on = results['off']['confusion'], results['on']['confusion']
        gained = sum(on[(k, k)] - off[(k, k)] for k in ('conditions', 'procedures'))
        opened = sum(on[('neither', k)] - off[('neither', k)] for k in ('conditions', 'procedures'))
        print(f'R1 own gain: right-kind headings +{gained}; neither headings newly opened +{opened}')
    if a.show_misses:
        for setting, s in results.items():
            for kind, pred, heading in s['misses']:
                print(f'  miss R1 {setting}: true {kind}, opened {pred}: {heading!r}; cause: {cause(heading)}')
            for (kind, pred, why), k in sorted(s['causes'].items(), key=lambda x: (x[0][0], -x[1])):
                print(f'  causes R1 {setting}: true {kind}, opened {pred}, {why}: {k}')


if __name__ == '__main__':
    main()
