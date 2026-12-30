"""Phase 4 item 2 (dates), DIAGNOSIS ONLY: why is a fact's date missing or wrong? Labs, vitals, conditions and allergies, on the dev set (fixed key) and own clean. COUNTS ONLY.

    python tools/ood/date_causes_p4.py <dev|own_clean> <run folder of that set> [samples per cause: line text of the fact and of the right date; for the dev and own sets only]

Only gold rows that have a date and that the pipeline FOUND are looked at (labs and vitals: the value is right; conditions and allergies: the name is right), paired like match_facts.match. A pair is
`right` (same date), `missing` (the fact has no date) or `wrong` (another date). The FIRST cause of a missing or wrong date is the first line of this list that holds, looking at where the right date is
printed relative to the fact (saved page text of the run, `rows.find_dates`; the reach of 12 lines is `rows.DATE_REACH`):
  own line              the right date is printed on the fact's own line
  above, nearest        the right date is the nearest date printed above the fact (within DATE_REACH lines, or beyond it)
  above, other nearer   the right date is printed above, but another date is printed between it and the fact
  below only            the right date is printed only below the fact on the page
  other page, document  the right date is not on the fact's page but is printed on another page of the same document
  other page, packet    the right date is printed on a page of another document only
  not readable          the right date is not found by the date reader anywhere in the packet (not printed, or printed in a form the reader skips, such as 02/11/2025)
For `wrong` dates the source of the date that was given comes first: inferred (mark date_inferred), own line, above, other. `layouts` = different documents (packet and doc id) and different document
types among the rows of a cause. The names of the facts are not printed."""
import collections
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import fact_rules as R
import match_facts as MF
from extractor import rows

FACT_KIND = {'lab': 'lab_result', 'vital': 'vital_sign', 'condition': 'condition', 'allergy': 'allergy'}
SETS = {'dev': ('data/eval/dev_ood/packets', 'gold_facts_v2.json'), 'own_clean': ('data/data/own_packets/own_clean', 'gold_facts.json')}


def J(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def where_printed(date, text, offset):
    """Where `date` is printed on a page relative to the line holding `offset`: 'own line', 'above, nearest (N lines)', 'above, other nearer', 'below only', or None."""
    lines = text.split('\n')
    start, n = 0, 0
    for k, line in enumerate(lines):
        if start <= offset <= start + len(line):
            n = k
            break
        start += len(line) + 1
    dates = [[iso for iso, _, _ in rows.find_dates(line)] for line in lines]
    if date in dates[n]:
        return 'own line'
    above = [k for k in range(n - 1, -1, -1) if dates[k]]
    if above and date in dates[above[0]]:
        return 'above, nearest, within reach' if n - above[0] <= rows.DATE_REACH else 'above, nearest, beyond reach'
    if any(date in dates[k] for k in above):
        return 'above, other nearer'
    if any(date in dates[k] for k in range(n + 1, len(lines))):
        return 'below only'
    return None


def source_of_given(date, text, offset, marks):
    """Where the date the pipeline gave comes from: inferred (mark), own line, above, other."""
    if 'date_inferred' in marks:
        return 'inferred (mark)'
    where = where_printed(date, text, offset)
    if where == 'own line':
        return 'own line'
    if where and where.startswith('above'):
        return 'above'
    return 'other'


def first_cause(gold_date, given, e, pages, doc_pages, sample=None):
    """-> (status, cause). pages: {page: text}; doc_pages: pages of the fact's document."""
    text = pages.get(e['raw_page'], '')
    where = where_printed(gold_date, text, e['span_start'])
    if where is None:
        in_doc = any(rows.find_dates(pages.get(p, '')) and gold_date in [d for d, _, _ in rows.find_dates(pages.get(p, ''))] for p in doc_pages if p != e['raw_page'])
        anywhere = any(gold_date in [d for d, _, _ in rows.find_dates(t)] for p, t in pages.items() if p != e['raw_page'])
        where = 'other page, document' if in_doc else 'other page, packet' if anywhere else 'not readable: ' + unreadable_form(gold_date, list(pages.values()))
    if sample is not None and where and not where.startswith(('other', 'not readable')):
        lines = text.split('\n')
        starts = [0]
        for line in lines:
            starts.append(starts[-1] + len(line) + 1)
        n = max(i for i, a in enumerate(starts) if a <= e['span_start'] and i < len(lines))
        hit = [i for i, line in enumerate(lines) if gold_date in [d for d, _, _ in rows.find_dates(line)]]
        k = min(hit, key=lambda i: abs(i - n)) if hit else n
        sample.update(fact_line=lines[n].strip()[:90], date_line=lines[k].strip()[:90], lines_apart=k - n, between=[l.strip()[:50] for l in lines[min(n, k) + 1:max(n, k)] if l.strip()][:3])
    if given is None:
        return 'missing', where
    return 'wrong', f'given: {source_of_given(given, text, e["span_start"], e["marks"])}; right date: {where}'


MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december']


def unreadable_form(date, texts):
    """Why the date reader does not find `date` in these page texts: the form it is printed in, or 'not printed anywhere'."""
    import re
    y, m, d = date.split('-')
    mi, di = int(m), int(d)
    blob = '\n'.join(texts)
    if re.search(rf'\b0?{mi}[/.-]0?{di}[/.-]{y}\b', blob) or re.search(rf'\b0?{di}[/.-]0?{mi}[/.-]{y}\b', blob):
        return 'ambiguous day/month numeric form'
    if re.search(rf'\b0?{mi}[/.-]0?{di}[/.-]{y[2:]}\b', blob):
        return 'two-digit year form'
    if re.search(rf'(?i){MONTHS[mi - 1][:3]}[a-z]*\.?,? {y}\b', blob) or re.search(rf'\b{y}-{m}\b(?!-)', blob):
        return 'month and year only'
    return 'not printed anywhere'


def pair(gold, ext, with_no_date=False):
    """Gold rows that carry a date, paired with an extracted fact like match_facts.match; -> [(g, e)] for the pairs whose name (and value, for labs and vitals) is right."""
    names = {g['id']: MF._names(g) for g in gold}
    used, out = set(), []
    for level in ('details', 'value', 'found'):
        for g in gold:
            if any(g is x for x, _ in out) or (not g.get('date') and not with_no_date):
                continue
            numeric = g['kind'] in R.NUMERIC
            if numeric and level == 'found':
                continue
            for i, e in enumerate(ext):
                if i in used or not MF._same(g, e, names[g['id']]):
                    continue
                ok = (MF._value_eq(g, e) and MF._details_eq(g, e)) if level == 'details' and numeric else MF._details_eq(g, e) if level == 'details' else MF._value_eq(g, e) if numeric else True
                if ok:
                    used.add(i)
                    out.append((g, e))
                    break
    return out


def iter_pairs(kind, runs, with_no_date=False):
    """Yields dict(g, e, pages, doc_pages, fp, doc, dtype) for every gold row (a date, or none when with_no_date) paired with a found extracted fact of the four kinds."""
    packets, gold_name = SETS[kind]
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        key, gold = J(os.path.join(folder, 'answer_key.json')), J(os.path.join(folder, gold_name))['facts']
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        extract = J(os.path.join(run, 'extract_pages.json'))
        pages = {p['page']: p['text'] for p in extract}
        doc_of = {p['page']: p['doc_id'] for p in extract}
        docs = {d['doc_id']: d for d in J(os.path.join(run, 'documents.json'))}
        dup = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
        wrong_pages = set(key.get('wrong_patient_pages', []))
        ext = []
        for f in J(os.path.join(run, 'facts.json')):
            k = FACT_KIND.get(f['kind'])
            if not k or f['page'] in wrong_pages:
                continue
            v = f.get('value') or {}
            ext.append(dict(kind=k, name=v.get('name') or f['source_text'], value=v.get('value'), unit=v.get('unit'), date=f.get('date'), page=dup.get(f['page'], f['page']), raw_page=f['page'],
                            span_start=f['span_start'], marks=f.get('marks', []), context=f.get('context', 'affirmed')))
        main_gold = [g for g in gold if g['kind'] in FACT_KIND.values() and g.get('context') not in MF.SPECIAL]
        for g, e in pair(main_gold, ext, with_no_date):
            doc = doc_of.get(e['raw_page'])
            yield dict(g=g, e=e, pages=pages, doc_pages=docs.get(doc, {}).get('pages', []), fp=fp, doc=doc, dtype=docs.get(doc, {}).get('type'))


def main(kind, runs, samples=0):
    C, layouts = collections.Counter(), collections.defaultdict(lambda: (set(), set(), set()))
    shown = collections.defaultdict(list)
    packets_seen = set()
    for r in iter_pairs(kind, runs):
        g, e, pages, fp, doc = r['g'], r['e'], r['pages'], r['fp'], r['doc']
        packets_seen.add(fp)
        C[g['kind'], 'rows with a date, found'] += 1
        if e['date'] == g['date']:
            C[g['kind'], 'date right'] += 1
            continue
        smp = {} if samples else None
        status, cause = first_cause(g['date'], e['date'], e, pages, r['doc_pages'], smp)
        if smp and len(shown[g['kind'], status, cause]) < samples:
            shown[g['kind'], status, cause].append(smp)
        C[g['kind'], status] += 1
        C[g['kind'], status, cause] += 1
        layouts[g['kind'], status, cause][0].add((fp, doc))
        layouts[g['kind'], status, cause][1].add(r['dtype'])
        layouts[g['kind'], status, cause][2].add(fp)
    C['packets'] = len(packets_seen)
    print(f'=== date diagnosis, {kind} (run folder given), counts only; packets {C["packets"]}')
    for k in ('lab_result', 'vital_sign', 'condition', 'allergy'):
        n = C[k, 'rows with a date, found']
        print(f'\n-- {k}: gold rows with a date that the pipeline found {n}; date right {C[k, "date right"]}; missing {C[k, "missing"]}; wrong {C[k, "wrong"]}')
        for (kk, status, cause), v in sorted(((x, y) for x, y in C.items() if len(x) == 3 and x[0] == k), key=lambda t: (t[0][1], -t[1])):
            docs_n, types, pk = layouts[kk, status, cause]
            print(f'   {status:8s} {cause:78s} rows {v:4d}  documents {len(docs_n):3d}  packets {len(pk):2d}  types {sorted(t or "?" for t in types)}')
            for smp in shown[kk, status, cause]:
                print(f'        e.g. fact line {smp["fact_line"]!r}; right date on a line {smp["lines_apart"]:+d} away {smp["date_line"]!r}; lines between {smp["between"]}')


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in SETS:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) == 4 else 0)
