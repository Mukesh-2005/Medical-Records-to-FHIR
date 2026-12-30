"""Phase 4, dates (DESIGN ONLY): simulate the four date fixes D1 to D4 of docs/phase4_item2_dates_design.md on SAVED page text. Nothing in src/ is changed. COUNTS ONLY.

    python tools/ood/date_sim_p4.py <dev|own_clean> <run folder of that set>

For every gold row that the pipeline found (paired like date_causes_p4.py), the date the rule would give is computed from the saved page text and compared with the key:
  TARGET    rows of the layout the fix is for (their first cause in date_causes_p4);   FIXED  date not right today, right with the rule;
  HARM      right today, not right with the rule;   NEW WRONG  no date today, a wrong date with the rule;   GIVEN WHERE NONE  the key has no date and the rule gives one.
The marks are in the design, section 3, and were committed before this tool was run (00c0d7d)."""
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import date_causes_p4 as D
import date_scope
from extractor import rows

NUMERIC = re.compile(r'\b(\d{1,2})([/.-])(\d{1,2})\2(\d{4})\b')


def line_at(text, offset):
    lines = text.split('\n')
    start = 0
    for k, line in enumerate(lines):
        if start <= offset <= start + len(line):
            return lines, k, start
        start += len(line) + 1
    return lines, len(lines) - 1, start


def block_date(lines, n, reach=None, finder=None):
    """The nearest date above line n, going up through the block only: stop at an empty line or a section heading; `reach`: at most that many lines up."""
    finder = finder or (lambda line: [d for d, _, _ in rows.find_dates(line)])
    k = n - 1
    while k >= 0 and (reach is None or n - k <= reach):
        if not lines[k].strip() or date_scope._section_heading(lines[k]):
            return None
        found = finder(lines[k])
        if found:
            return found[-1]
        k -= 1
    return None


def d1(e, text, **_):
    """Labs and vitals: no date on the line and none within 12 lines (today), or a carried one: the block's date, however far up."""
    if e['kind'] not in ('lab_result', 'vital_sign') or (e['date'] and 'date_inferred' not in e['marks']):
        return e['date']
    lines, n, _ = line_at(text, e['span_start'])
    return block_date(lines, n) or e['date']


TIME = re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)')
ANY_DATE_TOKEN = re.compile(r'(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}(?!\d)')
OWN_NUMBER = re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?![\w])')


def own_number(line):
    """D1v2: does the line hold a number of its own besides its dates (in any form), times and ids?"""
    rest = line
    for a, b in sorted([(a, b) for _, a, b in rows.find_dates(line)] + [m.span() for m in ANY_DATE_TOKEN.finditer(line)] + [m.span() for m in TIME.finditer(line)], reverse=True):
        rest = rest[:a] + ' ' * (b - a) + rest[b:]
    return bool(OWN_NUMBER.search(rest))


def block_date_v2(lines, n):
    """D1v2: walk up the block; the first line that prints a date in any form decides: a measurement line or a date the reader skips gives none, else its last readable date."""
    k = n - 1
    while k >= 0:
        if not lines[k].strip() or date_scope._section_heading(lines[k]):
            return None
        readable = [d for d, _, _ in rows.find_dates(lines[k])]
        if readable or ANY_DATE_TOKEN.search(lines[k]):
            if own_number(lines[k]) or not readable:
                return None
            return readable[-1]
        k -= 1
    return None


def d1v2(e, text, **_):
    """Labs and vitals: as D1, with the walk of block_date_v2."""
    if e['kind'] not in ('lab_result', 'vital_sign') or (e['date'] and 'date_inferred' not in e['marks']):
        return e['date']
    lines, n, _ = line_at(text, e['span_start'])
    return block_date_v2(lines, n) or e['date']


def d2(e, text, **_):
    """Conditions and allergies: no date on the line: the nearest date above within 12 lines and inside the block."""
    if e['kind'] not in ('condition', 'allergy') or e['date']:
        return e['date']
    lines, n, _ = line_at(text, e['span_start'])
    return block_date(lines, n, reach=rows.DATE_REACH) or e['date']


def d3(e, text, **_):
    """Conditions and allergies: several dates on the line: the date nearest before the name, else the first."""
    if e['kind'] not in ('condition', 'allergy') or not e['date']:
        return e['date']
    lines, n, start = line_at(text, e['span_start'])
    dates = rows.find_dates(lines[n])
    if len(dates) < 2:
        return e['date']
    before = [iso for iso, a, b in dates if start + b <= e['span_start']]
    return before[-1] if before else dates[0][0]


def doc_order(texts, sep):
    """'month-first', 'day-first' or None: what the unambiguous numeric dates (same separator) of the document show."""
    seen = set()
    for t in texts:
        for m in NUMERIC.finditer(t):
            if m[2] == sep:
                a, b = int(m[1]), int(m[3])
                if a > 12 >= b >= 1:
                    seen.add('day-first')
                elif b > 12 >= a >= 1:
                    seen.add('month-first')
    return seen.pop() if len(seen) == 1 else None


def ambiguous_dates(line, texts, stats):
    """The ambiguous numeric dates of a line, read with the document's order (never guessed)."""
    out = []
    for m in NUMERIC.finditer(line):
        a, b = int(m[1]), int(m[3])
        if not (1 <= a <= 12 and 1 <= b <= 12) or a == b or rows.BIRTH.search(line[max(0, m.start() - 30):m.start()]):
            continue
        order = doc_order(texts, m[2])
        stats['ambiguous dates met'] += 1
        if order is None:
            stats['ambiguous dates left unread (no order shown)'] += 1
            continue
        mo, day = (a, b) if order == 'month-first' else (b, a)
        out.append(f'{int(m[4]):04d}-{mo:02d}-{day:02d}')
    return out


def d4(e, text, doc_texts=(), stats=None, **_):
    """The READER only: ambiguous numeric dates are read with the document's order. Labs: own line, else the nearest date within 12 lines above (as today), with the wider reader.
    Conditions: the own line only (as today). A date already given (not carried) is kept. (First coded with D2's reach for conditions: a mistake found at once, the output was discarded.)"""
    if e['kind'] not in ('lab_result', 'condition') or (e['date'] and 'date_inferred' not in e['marks']):
        return e['date']
    finder = lambda line: [d for d, _, _ in rows.find_dates(line)] + ambiguous_dates(line, doc_texts, stats)
    lines, n, _ = line_at(text, e['span_start'])
    own = finder(lines[n])
    if own:
        return own[-1]
    if e['kind'] == 'condition':
        return e['date']
    for k in range(n - 1, max(-1, n - rows.DATE_REACH - 1), -1):
        found = finder(lines[k])
        if found:
            return found[-1]
    return e['date']


def d14(e, text, doc_texts=(), stats=None, **_):
    """REPORTED, not marked: D4's reader inside D1's block rule (labs only): today's rule with the wider reader, then the block's date at any distance."""
    if e['kind'] != 'lab_result':
        return e['date']
    if e['date'] and 'date_inferred' not in e['marks']:
        return e['date']
    got = d4(e, text, doc_texts=doc_texts, stats=stats)
    if got != e['date']:
        return got
    finder = lambda line: [d for d, _, _ in rows.find_dates(line)] + ambiguous_dates(line, doc_texts, stats)
    lines, n, _ = line_at(text, e['span_start'])
    return block_date(lines, n, finder=finder) or e['date']


FIXES = {'D1': (d1, ('above, nearest, beyond reach',), ('lab_result', 'vital_sign')), 'D1v2': (d1v2, ('above, nearest, beyond reach',), ('lab_result', 'vital_sign')), 'D2': (d2, ('above, nearest, within reach',), ('condition', 'allergy')),
         'D3': (d3, ('own line',), ('condition', 'allergy')), 'D4': (d4, ('not readable: ambiguous day/month numeric form',), ('lab_result', 'condition')),
         'D1+D4': (d14, ('not readable: ambiguous day/month numeric form', 'above, nearest, beyond reach'), ('lab_result',))}


def main(kind, runs):
    C = collections.Counter()
    for r in D.iter_pairs(kind, runs, with_no_date=True):
        g, e, pages = r['g'], r['e'], r['pages']
        text = pages.get(e['raw_page'], '')
        texts = [pages.get(p, '') for p in r['doc_pages']]
        for name, (rule, locations, kinds) in FIXES.items():
            if g['kind'] not in kinds:
                continue
            new = rule(e, text, doc_texts=texts, stats=C)
            if not g.get('date'):
                C[name, g['kind'], 'GIVEN WHERE NONE'] += bool(new) and not e['date']
                continue
            was, now = e['date'] == g['date'], new == g['date']
            target = False
            if not was:
                status, cause = D.first_cause(g['date'], e['date'], e, pages, r['doc_pages'])
                target = any(cause == loc or cause.endswith('right date: ' + loc) for loc in locations)
                if name == 'D3':
                    target = cause == 'given: own line; right date: own line'
            C[name, g['kind'], 'rows now right'] += was
            C[name, g['kind'], 'TARGET'] += target
            C[name, g['kind'], 'FIXED (target)'] += target and now
            C[name, g['kind'], 'FIXED (not target)'] += (not was) and (not target) and now
            C[name, g['kind'], 'HARM'] += was and not now
            C[name, g['kind'], 'NEW WRONG'] += (not e['date']) and bool(new) and not now
    print(f'=== date fixes simulated on {kind}: saved page text of the run given (NOT blind; src unchanged); counts only')
    for name in FIXES:
        for k in FIXES[name][2]:
            if C[name, k, 'rows now right'] or C[name, k, 'TARGET'] or C[name, k, 'GIVEN WHERE NONE']:
                print(f'{name} {k:11s}: rows now right {C[name, k, "rows now right"]:5d}; TARGET {C[name, k, "TARGET"]:4d}, FIXED (target) {C[name, k, "FIXED (target)"]:4d}, FIXED (other rows) {C[name, k, "FIXED (not target)"]:3d}, '
                      f'HARM {C[name, k, "HARM"]:3d}, NEW WRONG {C[name, k, "NEW WRONG"]:3d}, GIVEN WHERE NONE {C[name, k, "GIVEN WHERE NONE"]:3d}')
    print(f'D4: ambiguous dates met {C["ambiguous dates met"]}; left unread because the document shows no order {C["ambiguous dates left unread (no order shown)"]}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
