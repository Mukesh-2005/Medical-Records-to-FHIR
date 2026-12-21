"""Phase 2 Step 2.4: match extracted facts against gold facts for one packet, by the fixed rules in fact_rules.py.

An extracted fact is a dict: kind, name, value, unit, date, page, context ('affirmed' unless the extractor marks it negated/family).

Credit levels (a gold fact is matched at most once and an extracted fact is used at most once, so repeating a fact earns nothing):
  found          same kind, exact name (printed or alternative name), and the extracted page is one of the gold fact's pages.
  value right    found, and (lab results and vital signs only) the printed number is equal.
  details right  value right, and the unit is equal (if the gold has one) and the date is equal (if the gold has one).
Matching runs strictest first (details, then value, then found), so a fact is given the best credit it can earn.
Gold facts marked negated or family are kept out of recall: an extracted match that is NOT marked the same way counts as "wrong
without warning". Counted on the side, never as matches: "close but wrong" (number within 1%), "partial name only".
Extracted pages: a duplicate copy counts as its original page; pages of wrong-patient documents are set aside and counted.
"""
import collections

import re

import fact_rules as R

SPECIAL = ('negated', 'family')


def _key(name, kind):
    """R.name_key, except that a two-drug medicine name is every drug in it, not only the one before its first strength."""
    if kind != 'medication':
        return R.name_key(name, kind)
    return ' '.join(R.name_key(part, kind) for part in re.split(r'\s+[/+]\s+', name or ''))


def _names(g):
    return {_key(n, g['kind']) for n in [g['name'], *g.get('alt_names', [])] if n}


def _same(g, e, names):
    return e['kind'] == g['kind'] and e['page'] in g['pages'] and _key(e['name'], g['kind']) in names


def _value_eq(g, e):
    a, b = R.number(g.get('value')), R.number(e.get('value'))
    return a is not None and a == b


def _details_eq(g, e):
    return (not g.get('unit') or R.unit_key(g['unit']) == R.unit_key(e.get('unit'))) and (not g.get('date') or g['date'] == e.get('date'))


def _name_in(a, b, kind):
    """Every word of the extracted name is in the gold name (or the two names are equal), so it is the same thing printed."""
    ta, tb = R.name_tokens(a, kind), R.name_tokens(b, kind)
    return bool(ta) and ta <= tb


def cross_kind(gold, ext):
    """Step 2.5e, counted on the side (no effect on any match): a medicine filed as an allergy, and an allergy filed as a current medicine."""
    C = collections.Counter()
    for e in ext:
        here = lambda kind: any(g['kind'] == kind and e['page'] in g['pages'] and any(_name_in(e['name'], n, kind) for n in [g['name'], *g.get('alt_names', [])])
                                for g in gold)
        if e['kind'] == 'allergy' and here('medication') and not here('allergy'):
            C['cross', 'medicine filed as an allergy'] += 1
        if e['kind'] == 'medication' and e.get('context', 'affirmed') == 'affirmed' and here('allergy') and not here('medication'):
            C['cross', 'allergy filed as an affirmed medication'] += 1
    return C


def match(gold, extracted, duplicate_of=None, wrong_pages=(), tagged=()):
    """`tagged`: ids of the gold facts whose name is printed with a SNOMED tag on their page (recall is also counted split by it)."""
    duplicate_of = duplicate_of or {}
    C = collections.Counter()
    ext = []
    for e in extracted:
        page = duplicate_of.get(e['page'], e['page'])
        if page in wrong_pages:
            C['extracted on wrong-patient pages'] += 1
            continue
        ext.append(dict(e, page=page))
        C['extracted', e['kind']] += 1
    main = [g for g in gold if g.get('context') not in SPECIAL]
    special = [g for g in gold if g.get('context') in SPECIAL]
    names = {g['id']: _names(g) for g in gold}
    used, credit, partner = set(), {}, {}
    tests = (('details', lambda g, e: (not g['kind'] in R.NUMERIC or _value_eq(g, e)) and _details_eq(g, e)),
             ('value', lambda g, e: g['kind'] in R.NUMERIC and _value_eq(g, e)),
             ('found', lambda g, e: True))
    for level, test in tests:
        for g in main:
            if g['id'] in credit:
                continue
            for i, e in enumerate(ext):
                if i not in used and _same(g, e, names[g['id']]) and test(g, e):
                    used.add(i)
                    credit[g['id']] = level
                    partner[g['id']] = e
                    break
    for g in main:
        C['gold', g['kind']] += 1
        level = credit.get(g['id'])
        split = 'with tag' if g['id'] in tagged else 'without tag'
        C['gold ' + split, g['kind']] += 1
        C['found ' + split, g['kind']] += bool(level)
        C['found but marked', g['kind']] += bool(level) and partner[g['id']].get('context', 'affirmed') != 'affirmed'
        C['found', g['kind']] += bool(level)
        C['value', g['kind']] += level in ('details', 'value') and g['kind'] in R.NUMERIC
        C['details', g['kind']] += level == 'details'
        if level == 'found' and g['kind'] in R.NUMERIC and R.close_but_not_equal(g.get('value'), partner[g['id']].get('value')):
            C['close but wrong', g['kind']] += 1
        if not level and any(i not in used and e['kind'] == g['kind'] and e['page'] in g['pages']
                             and any(R.partial_name(e['name'], n, g['kind']) for n in [g['name'], *g.get('alt_names', [])]) for i, e in enumerate(ext)):
            C['partial name only', g['kind']] += 1
    for g in special:
        C['gold', 'special', g['context']] += 1
        for i, e in enumerate(ext):
            if i not in used and _same(g, e, names[g['id']]):
                used.add(i)
                if e.get('context', 'affirmed') == 'affirmed':
                    C['special emitted affirmed', g['context']] += 1
                if e.get('context') == g['context']:
                    C['marked correctly', g['context']] += 1
                    C['right', e['kind']] += 1
                    C['right prose', e['kind']] += bool(e.get('prose'))
                else:
                    C['wrong without warning', g['context']] += 1
                break
    for g in main:
        if g['id'] in credit:
            C['right', g['kind']] += 1
            C['right prose', g['kind']] += bool(partner[g['id']].get('prose'))
    for e in ext:
        C['extracted prose', e['kind']] += bool(e.get('prose'))
    C.update(cross_kind(gold, ext))
    return C


KIND_ORDER = R.KINDS


def table(C, unfound):
    """Lines of counts per kind. unfound: Counter of kind -> facts printed on the packet but not confirmed."""
    lines = [f"{'kind':14s}{'gold':>6s}{'found':>8s}{'value':>8s}{'details':>9s}{'unfound':>9s}{'emitted':>9s}{'right':>7s}{'precision':>11s}{'F1':>8s}"]
    recalls = []
    for k in KIND_ORDER:
        n = C['gold', k]
        if not n and not C['extracted', k] and not unfound[k]:
            continue
        pct = lambda a, b: f'{100 * a / b:5.1f}%' if b else '    -'
        share = f"{100 * unfound[k] / (n + unfound[k]):4.0f}%" if n + unfound[k] else '   -'
        value = pct(C['value', k], n) if k in R.NUMERIC else '    -'
        r, p = (C['found', k] / n if n else 0), (C['right', k] / C['extracted', k] if C['extracted', k] else 0)
        f1 = f'{100 * 2 * p * r / (p + r):5.1f}%' if p + r else '  0.0%' if n else '    -'          # found recall with precision
        lines.append(f"{k:14s}{n:6d}{pct(C['found', k], n):>8s}{value:>8s}{pct(C['details', k], n):>9s}{share:>9s}{C['extracted', k]:9d}{C['right', k]:7d}{pct(C['right', k], C['extracted', k]):>11s}{f1:>8s}")
        if n:
            recalls.append(C['found', k] / n)
    gold, found = sum(C['gold', k] for k in KIND_ORDER), sum(C['found', k] for k in KIND_ORDER)
    lines.append(f"{'all kinds':14s}{gold:6d}{(100 * found / gold if gold else 0):7.1f}%")
    if recalls:
        lines.append(f'average of the per-kind "found" recalls: {100 * sum(recalls) / len(recalls):.1f}%  ({len(recalls)} kinds with gold facts)')
    emitted, right = sum(C['extracted', k] for k in KIND_ORDER), sum(C['right', k] for k in KIND_ORDER)
    lines.append(f'precision, all kinds (a lower bound: true facts missing from the gold count against it): {right}/{emitted}' + (f' = {100 * right / emitted:.1f}%' if emitted else ''))
    return lines
