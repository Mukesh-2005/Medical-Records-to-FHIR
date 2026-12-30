"""Phase 4, free sentences: GROUP THE MISSES BY FIRST CAUSE (a measuring tool, nothing in src/ changes). COUNTS ONLY in the printed report.

    python tools/ood/free_text_causes.py <records file> [--negation cue|overlap|either] [--private <file outside the repository>]

The records, the gold problems and treatments, the negation modes and the one-to-one matching are those of free_text_score.py. A MISSED gold entity is one that no found mention of its kind matches.
The FIRST cause of each miss, in this order (the definitions are mechanical; nothing is read by eye):
  1 name known, blocked by a rule: the reader's own name lookup (`mentions.candidates`) finds a list name that overlaps the gold span, and the first rule of `mentions.find` that stops it is named:
       - a word the reader never takes as a name (NOT_A_NAME, a heading word);  - a one-word name under 4 letters;  - "no known" before the name;
       - one word and no cue (a one-word name needs a date and a status, R2);  - no cue word, heading or dated list line (conditions);
       - a one-word procedure name (the reader needs two words);  - no procedure cue or procedures heading (procedures);
       - the name is in another list only (a condition name under a procedure gold, or the reverse), or in no list of the gold's kind;  - the name is read as the other kind;
       - the found mention is used by another gold entity (one to one matching).
  2 abbreviation: no list name overlaps the gold span and the gold text is a capital-letter token of 2 to 8 characters (CHF, COPD, s/p style) or holds one;
  3 description no list would hold: no list name overlaps, and the gold has 4 or more words, a digit, a comma or a linking word (of, with, without, due, to, in, on, from, by, for, after, secondary, status, post);
  4 everyday wording: no list name overlaps, the gold has 1 to 3 words and EVERY word is a word that the lists hold somewhere (so the phrase is a rewording or another order of known words);
  5 name not in the list: no list name overlaps and at least one word is a word no list holds;
  6 other: the span is empty or crosses a line end.
Rows and different names (the normalised lower-case text) are counted per cause, affirmed and negated apart. `--private` receives the names per cause, with the words, so it must lie outside the repository."""
import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import free_text_score as FS

LINKING = {'of', 'with', 'without', 'due', 'to', 'in', 'on', 'from', 'by', 'for', 'after', 'secondary', 'status', 'post'}
ABBREVIATION = re.compile(r'(?<![A-Za-z])[A-Z][A-Z0-9/.\-]{1,7}(?![a-z])')
KIND_OF = {'problem': 'condition', 'treatment': 'procedure'}


def norm(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.lower()))


def vocabulary_words(names):
    return {w for lst in names.lists.values() for n in lst for w in n.split()}


def note_candidates(text, names):
    """Every list-name candidate the reader's lookup finds in the note, with what `find` knows about its place: [dict(start, end, key, lists, line info)]."""
    from extractor import blocks as B
    from extractor import mentions as M
    from extractor.rows import find_dates
    blocks = B.find_blocks(text, names.is_item)
    bounds = M.sentence_bounds(text)
    out, offset = [], 0
    for line in text.split('\n'):
        line_end = offset + len(line)
        dated = bool(find_dates(line)) or bool(M.ANY_DATE.search(line))
        for a, b in M._cells(line, offset, ()):
            cell = text[a:b]
            label = M.LABEL.match(B.BULLET.sub('', cell.lstrip(' |')))
            label_end = a + cell.index(':') + 1 if label else None
            label_cat = B.category(label.group()[:-1]) if label else None
            for c in M.candidates(text, a, b, names):
                lo = max(x for x in bounds if x <= c['start'])
                hi = min(x for x in bounds if x >= c['end'])
                before, after = text[lo:c['start']].lower(), text[c['end']:hi].lower()
                in_label = label_end is not None and c['start'] >= label_end
                head = text[(label_end if in_label else a):c['start']]
                item = not M._rest_of(head) and len(M._rest_of(text[c['end']:b])) <= M.TAIL_WORDS
                out.append(dict(c, before=before, after=after, block=B.section_at(blocks, c['start']), where=(label_cat if in_label and label_cat else B.section_at(blocks, c['start'])),
                                listed=item or in_label, item=item, dated=dated, status=bool(M.CUE['status'].search((text[offset:c['start']] + ' ' + text[c['end']:line_end]).lower()))))
        offset = line_end + 1
    return out


def blocked_by(c, gtype):
    """The first rule of mentions.find that stops this candidate from becoming a mention of the gold's kind."""
    from extractor import blocks as B
    from extractor import mentions as M
    key, lists = c['key'], c['lists']
    single = ' ' not in key
    if key in M.NOT_A_NAME or B.category(key):
        return 'a word the reader never takes as a name'
    if single and len(key) < 4:
        return 'a one-word name under 4 letters'
    if 'no known' in c['before']:
        return '"no known" before the name'
    need = KIND_OF[gtype]
    if need not in lists:
        return 'the name is in another list only (not the gold\'s kind)'
    near = ' '.join(c['before'].split()[-M.NEAR_WORDS:])
    reach = M.CUE['use'].split(near)[-1]
    negated = bool(M.CUE['negated'].search(reach)) or bool(M.NEGATED_AFTER.match(c['after']))
    if gtype == 'treatment':
        if single:
            return 'a one-word procedure name (the reader needs two words)'
        after_cue = any(c['after'].lstrip().startswith(w) for w in M.CUES['procedure_after'])
        proc_cue = bool(M.CUE['procedure'].search(c['before'])) or after_cue or negated
        if proc_cue or c['where'] == 'procedures' or 'condition' not in lists:
            return 'the name is read as the other kind or by another gold entity'
        return 'no procedure cue word or procedures heading (the name is also a condition)'
    cue = bool(M.CUE['condition'].search(c['before'])) or bool(M.CUE['family'].search(c['before'])) or negated
    if cue or (c['where'] in ('problems', 'family') and c['listed']) or (c['item'] and not single and (c['dated'] or c['status'])):
        return 'the name is read as the other kind or by another gold entity'
    if single:
        return 'one word and no cue (a one-word name needs a date and a status)'
    return 'no cue word, heading or dated list line'


def cause_of(gold, text, cands, preds, words, gtype):
    """-> (group, detail) the first cause of one missed gold entity."""
    span = text[gold['start']:gold['end']]
    if not span.strip() or '\n' in span:
        return 'other', 'the span is empty or crosses a line end'
    over = [c for c in cands if c['start'] < gold['end'] and gold['start'] < c['end']]
    if over:
        pick = next((c for c in over if KIND_OF[gtype] in c['lists']), over[0])
        return 'name known, blocked by a rule', blocked_by(pick, gtype)
    tokens = re.findall(r'[A-Za-z0-9]+', span)
    if ABBREVIATION.search(span):
        return 'abbreviation', 'a capital-letter token of 2 to 8 characters'
    if len(tokens) >= 4 or any(t.isdigit() or re.search(r'\d', t) for t in tokens) or ',' in span or any(t.lower() in LINKING for t in tokens):
        return 'description no list would hold', 'four or more words, a digit, a comma or a linking word'
    if len(tokens) <= 3 and all(t.lower() in words for t in tokens):
        return 'everyday wording', 'every word is held by some list, the phrase is not'
    return 'name not in the list', 'a word that no list holds'


def causes(records, names, mode='cue'):
    from extractor import mentions
    rows = collections.Counter()
    different = collections.defaultdict(set)
    named = collections.defaultdict(set)
    words = vocabulary_words(names)
    total = collections.Counter()
    for r in records:
        text, ents = r['text'], r['entity']
        bounds = mentions.sentence_bounds(text)
        negs = [e for e in ents if e['type'] == 'negation']
        preds_all = FS.predict(text, names)
        cands = note_candidates(text, names)
        for gtype, pkind, label in FS.PAIRS:
            golds = [dict(e, neg=FS.negated(e, negs, text, bounds, mode)) for e in ents if e['type'] == gtype]
            preds = [p for p in preds_all if p['kind'] == pkind]
            pairs, _ = FS.match(golds, preds)
            for gi, g in enumerate(golds):
                total[label, 'gold'] += 1
                if gi in pairs:
                    continue
                side = 'negated' if g['neg'] else 'affirmed'
                group, detail = cause_of(g, text, cands, preds, words, gtype)
                rows[label, group, detail, side] += 1
                key = norm(text[g['start']:g['end']])
                different[label, group, detail].add(key)
                named[label, group, detail].add(text[g['start']:g['end']].strip())
                total[label, 'missed'] += 1
    return rows, different, named, total


def report(rows, different, total, mode):
    print(f'=== free-sentence misses by first cause, counts only; negation mode "{mode}"')
    for _, _, label in FS.PAIRS:
        print(f'-- {label.upper()}: gold {total[label, "gold"]}, missed {total[label, "missed"]}')
        print('   cause (group: detail)                                                                         rows  (affirmed / negated)   different names')
        groups = sorted({(g, d) for (l, g, d, s) in rows if l == label}, key=lambda gd: -sum(v for (l, g, d, s), v in rows.items() if l == label and (g, d) == gd))
        for g, d in groups:
            a, n = rows[label, g, d, 'affirmed'], rows[label, g, d, 'negated']
            print(f'   {g + ": " + d:92s} {a + n:5d}  ({a} / {n})   {len(different[label, g, d])}')
        by_group = collections.Counter()
        names_by_group = collections.defaultdict(set)
        for (l, g, d, s), v in rows.items():
            if l == label:
                by_group[g] += v
        for (l, g, d), s in different.items():
            if l == label:
                names_by_group[g] |= s
        print('   by group: ' + '; '.join(f'{g} {v} rows, {len(names_by_group[g])} different names' for g, v in by_group.most_common()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('records')
    ap.add_argument('--negation', default='cue', choices=('cue', 'overlap', 'either'))
    ap.add_argument('--private')
    a = ap.parse_args()
    if a.private and FS.inside_repository(a.private):
        sys.exit('the private file must lie outside the repository')
    from extractor import mentions
    names = mentions.Names()
    rows, different, named, total = causes(FS.read_records(a.records), names, a.negation)
    report(rows, different, total, a.negation)
    if a.private:
        with open(a.private, 'w', encoding='utf-8') as f:
            json.dump({f'{l} | {g} | {d}': sorted(v) for (l, g, d), v in named.items()}, f, ensure_ascii=False, indent=1)
        print(f'the names per cause, with their words, are written to the private file')


if __name__ == '__main__':
    main()
