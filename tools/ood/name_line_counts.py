"""Phase 3 item 3, step B0: which name-label lines does the identity reader NOT read, and in what shape? COUNTS ONLY, read-only, no page text is printed.

    python tools/ood/name_line_counts.py <run folder of one set> [--packets <packets folder> --kind dev|spliced] [--simulate]

A "name-label line" is a line with a label the reader looks at ("Patient:", "Name:", "Patient Name:", ... : identity.NAMELABEL and the plain labels).
For each such label occurrence the tool repeats the reader's own steps (identity._name_after, _name_before, next-line name) and sorts the result:
  read                               a name was read and kept (a birth date or an ID is printed within six lines)
  read, no second identifier near    a name was read but dropped: no birth date or ID within six lines (by design)
  not read: <shape>                  why not (shape of what follows the label)
--simulate: ALSO cuts every line of the shapes "second field after the name" at its second label, reads the packet again (identity.analyse on the cut text) and
reports names read on an ok page, per packet, before and after; and, with --packets, right pages that would become quarantined or in conflict and planted pages
still caught. This is a measurement of the boundary change on saved page text, not a reader: nothing in src/ is touched.
The cut rule used for the simulation: the label is the word just before the colon, plus one word before it when that word is "Order", "Lab", "Accession",
"Visit", "Date" ...-like short generic (see CUT_BEFORE); everything from the label on is cut."""
import argparse
import collections
import hashlib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'src'))
import identity as I


# what the first label after the name is about (the last three words before the first colon of the tail)
KINDS = [('accession / order / lab id', r'accession|order|lab\b|specimen|requisition|case'), ('admitted / visit / encounter', r'admit|admission|visit|encounter|episode|discharge'),
         ('sex / gender / age', r'\bsex\b|gender|\bage\b'), ('birth date / MRN / ID', r'\bdob\b|birth|\bmrn\b|record|\bid\b|identifier|chart'),
         ('date / time', r'date|time|collected|reported|printed|received|ordered'), ('provider / location', r'provider|physician|doctor|referr|location|room|ward|unit|facility|clinic|service')]
GENERIC_BEFORE_LABEL = {'order', 'lab', 'accession', 'visit', 'date', 'admission', 'record', 'patient', 'medical', 'case', 'specimen', 'encounter'}
LABEL_SUFFIX = {'no', 'no.', 'number', '#', 'id', 'date', 'time'}


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _kind_of(label_words):
    text = ' '.join(label_words).lower()
    return next((name for name, pat in KINDS if re.search(pat, text)), 'other label')


def split_at_second_label(tail):
    """(name part, label words) when the tail is "NAME LABEL: value" or "NAME | LABEL: value", else None. The label is the capitalised word group of at most three
    words that ends at the first colon: one word, plus a generic word before it when the last word is a suffix ("Order #", "Lab ID", "Accession No.")."""
    bar = re.split(r'\s*[|•]\s*', tail, maxsplit=1)
    head = bar[0] if len(bar) == 2 else tail
    pos = head.find(':')
    if pos < 0:
        return (head.strip(), []) if len(bar) == 2 and head.strip() else None
    words = head[:pos].replace('#', ' # ').split()
    if len(words) < 2:
        return None
    n = 1
    if words[-1].lower() in LABEL_SUFFIX and len(words) >= 3:
        n = 2
    if n == 2 and words[-2].lower() not in GENERIC_BEFORE_LABEL and words[-1] != '#':
        n = 1
    return ' '.join(words[:-n]).strip(), words[-n:]


def shape(tail, line):
    """Why _name_after did not read this tail."""
    t = tail.strip()
    if not t:
        return 'not read: nothing after the label (name on the next line, or none)'
    if not re.match(I.CAP, t):
        return 'not read: what follows is not a capitalised word'
    if '|' in t or '•' in t:
        return 'not read: name then a bar and another field'
    pos = t.find(':')
    if pos >= 0:
        words = t[:pos].split()
        if len(words) >= 2:
            return 'not read: second field after the name, with colon (' + _kind_of(words[-3:]) + ')'
        return 'not read: a single capitalised word then a colon'
    if re.search(r'(?i)\b(?:admitted|admission|accession|order|sex|gender|dob|mrn|age)\b', t):
        return 'not read: a label word after the name, without a colon'
    m = I.LOOSE_TOKENS.match(t)
    rest = t[len(m.group(1)):].strip() if m else t
    if rest and re.match(r'[a-z]', rest):
        return 'not read: lower-case words follow the name'
    if rest:
        return 'not read: other text or a number follows the name'
    return 'not read: other (a stop word starts the name)'


def label_occurrences(line):
    """(match, weak) for every label the reader looks at on this line."""
    for m in I.NAMELABEL.finditer(line):
        yield m, bool(I.WEAKLABEL.match(m.group(0).strip()))
    for m in I._plain_labels(line):
        yield m, True


def page_table(text):
    """Counter of the outcome of every label occurrence on one page."""
    lines = [l.strip() for l in text.split('\n')]
    kept = set(I.read_identity(text)['names'])
    c = collections.Counter()
    for i, line in enumerate(lines):
        if not line:
            continue
        for m, weak in label_occurrences(line):
            tail = re.sub(r'^[\s:\-–—]+', '', line[m.end():])
            k = I._name_after(tail, weak)
            if k is None and not weak:
                k = I._name_before(line, m)
            if k is None and not tail.strip() and i + 1 < len(lines):
                k = I._name_after(lines[i + 1], False, whole_line=True)
            c['label lines (all)'] += 1
            if k is None:
                c[shape(tail, line)] += 1
                got = split_at_second_label(tail)
                if got and got[0]:
                    c['  name part of a second-field line: ' + ' + '.join(sorted(blockers(got[0])))] += 1
            elif k in kept:
                c['read'] += 1
            else:
                c['read, no second identifier near'] += 1
    return c


def canonical(part):
    """A name part written as "First Last": accents folded, "LAST, FIRST" turned round, one-letter initials dropped. Only used to measure how many names the
    reader would still miss after the boundary is fixed (tier 2); the reader itself is not changed here."""
    folded = unicodedata.normalize('NFKD', part).encode('ascii', 'ignore').decode()
    if ',' in folded:
        last, _, first = folded.partition(',')
        folded = first + ' ' + last
    words = [w for w in re.split(r'[\s,]+', folded) if w and not re.fullmatch(r'[A-Za-z]\.?', w)]
    return ' '.join(w if not w.isupper() else w.capitalize() for w in words)


def blockers(part):
    """What stops a name part from being read as a name today (for the table): a set of 'initial', 'accent', 'comma form', or {'other'}/{'reads'}."""
    if I._name_after(part, False, whole_line=True):
        return {'reads'}
    out = set()
    if ',' in part:
        out.add('comma form')
    if any(ord(ch) > 127 for ch in part):
        out.add('accent')
    if re.search(r'(?<![A-Za-z])[A-Za-z]\.?(?![A-Za-z])', part):
        out.add('one-letter initial')
    return out or {'other'}


def cut_page(text, tier=1):
    """The page text with every "NAME LABEL: value" label line cut after the name; the number of lines cut.
    tier 1: the name part must read as it is. tier 2: it may also be written in canonical form (see canonical())."""
    out, cuts = [], 0
    for line in text.split('\n'):
        new = line
        for m, weak in label_occurrences(line):
            tail = re.sub(r'^[\s:\-–—]+', '', line[m.end():])
            if I._name_after(tail, weak) is not None:
                continue
            got = split_at_second_label(tail)
            part = got[0] if got else tail.strip()
            if not part:
                continue
            if I._name_after(part, False, whole_line=True):
                if not got:
                    continue
                new = line[:m.end()] + ' ' + part
            elif tier == 2 and I._name_after(canonical(part), False, whole_line=True):
                new = line[:m.end()] + ' ' + canonical(part)
            else:
                continue
            cuts += 1
            break
        out.append(new)
    return '\n'.join(out), cuts


def packet_texts(run):
    pages, extract = load(os.path.join(run, 'pages.json')), load(os.path.join(run, 'extract_pages.json'))
    doc_of = {p['page']: p['doc_id'] for p in pages if p.get('doc_id')}
    return [dict(page=p['page'], doc_id=doc_of[p['page']], text=p['text']) for p in extract if p['page'] in doc_of]


def wrong_pages(packets, kind):
    out = {}
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        d = os.path.join(packets, name)
        fp = hashlib.sha256(open(os.path.join(d, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        out[fp] = set(load(os.path.join(d, 'answer_key.json')).get('wrong_patient_pages', [])) if kind == 'dev' else set(load(os.path.join(d, 'planted.json'))['planted_pages'])
    return out


def names_on_ok_pages(rows, res):
    """Number of ok pages that print a name the reader keeps, and whether the packet has one."""
    chrome = I.chrome_lines([r['text'] for r in rows])
    n = sum(res['verdict'].get(r['page']) == 'ok' and bool(I.read_identity(I.strip_chrome(r['text'], chrome))['names']) for r in rows)
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs')
    ap.add_argument('--packets')
    ap.add_argument('--kind', choices=('dev', 'spliced'))
    ap.add_argument('--simulate', action='store_true')
    a = ap.parse_args()
    I.BOUNDARY = I.SHAPES = False            # this tool measures the reader as it was BEFORE item 3 (tools/ood/name_modes.py compares the modes)
    wrong = wrong_pages(a.packets, a.kind) if a.packets else {}
    T, S = collections.Counter(), collections.Counter()
    for name in sorted(os.listdir(a.runs)):
        run = os.path.join(a.runs, name)
        if not os.path.isfile(os.path.join(run, 'extract_pages.json')):
            continue
        rows = packet_texts(run)
        res = I.analyse(rows)
        chrome = I.chrome_lines([r['text'] for r in rows])
        T['packets'] += 1
        T['pages'] += len(rows)
        for r in rows:
            T.update(page_table(I.strip_chrome(r['text'], chrome)))
        before = names_on_ok_pages(rows, res)
        T['packets with a name read on an ok page (today)'] += before > 0
        if not a.simulate:
            continue
        for tier in (1, 2):
            cut_rows, total_cuts = [], 0
            for r in rows:
                text, cuts = cut_page(I.strip_chrome(r['text'], chrome), tier)
                cut_rows.append(dict(r, text=text))
                total_cuts += cuts
            res2 = I.analyse(cut_rows)
            after = names_on_ok_pages(cut_rows, res2)
            tag = f'[tier {tier}] '
            S[tag + 'packets'] += 1
            S[tag + 'lines cut at a second label'] += total_cuts
            S[tag + 'packets with a name read on an ok page (after)'] += after > 0
            S[tag + 'pages ok today -> after'] += sum(v == 'ok' for v in res2['verdict'].values()) - sum(v == 'ok' for v in res['verdict'].values())
            flips = collections.Counter((res['verdict'][p], res2['verdict'][p]) for p in res['verdict'] if res['verdict'][p] != res2['verdict'][p])
            for (x, y), n in flips.items():
                S[f'{tag}pages {x} -> {y}'] += n
            if a.packets:
                w = wrong.get(name, set())
                S[tag + 'right pages that become quarantined or conflict'] += sum(p not in w and res['verdict'][p] in ('ok', 'none') and res2['verdict'][p] in ('quarantined', 'conflict') for p in res['verdict'])
                S[tag + 'wrong pages quarantined today'] += sum(p in w and res['verdict'].get(p) == 'quarantined' for p in res['verdict'])
                S[tag + 'wrong pages quarantined after'] += sum(p in w and res2['verdict'].get(p) == 'quarantined' for p in res2['verdict'])
            S[tag + 'reference changed'] += res['reference'] != res2['reference']
    for k in sorted(T, key=lambda k: (not k.startswith(('packets', 'pages', 'label')), k)):
        print(f'{k}: {T[k]}')
    if a.simulate:
        print('--- simulation (boundary change on saved page text; not the reader)')
        for k in sorted(S):
            print(f'{k}: {S[k]}')


if __name__ == '__main__':
    main()
