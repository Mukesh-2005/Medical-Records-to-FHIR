"""Phase 4, round 6, step 1: the FIXED accepted-fact scorer (measuring only; nothing under src/ changes).

The old scorer (`score_policy.match`, used by `blind_spot_p4.py blind`) judged a fact only if a key row had the same page, a name the fact printed AND the same number. A fact with a
differing value, unit or name therefore fell into "cannot judge" and the accepted precision was 100% of what remained: true only by construction.

Here every accepted lab gets ONE class, first cause wins, in the order fixed in `docs/phase4_round6_marks.md` section 2:
    FOREIGN        a fact on a planted page of another patient (spliced)
    NOT_A_RESULT   the number is not a measured result (a medicine strength, an insurance percentage, header text or a name with a colon)
    SENTENCE       a real measure read from a running sentence (not a result row)
    VALUE          the number differs from the truth
    UNIT           the unit differs from the truth
    NAME           the name differs (value and unit right), or the row's specific column heading is lost
    DATE           the fact carries a date that differs from the truth's date (an undated fact is never wrong on date)
    RIGHT          name, value, unit and date agree (RIGHT_PRINTED: a printed row that no key row and no clean twin can judge, right as printed)
Truth, in order: the clean PDF's own row (fax); the key row on the same page (name tokens, number); the printed page by structure.

    python tools/ood/judge_p4.py restate     judge every accepted lab of run 49, write rows to --out, print the restated figures (counts)
"""
import argparse
import collections
import difflib
import json
import os
import re
import sys
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import blind_spot_p4 as BS
import fact_rules as R
import model_reader_sim as S
import score_policy as SP
from extractor import blocks as B
from extractor import lab_checks
from extractor import mentions
from extractor.rows import find_dates
from extractor.units import Units

OUT = 'data/runs/p4_round6'
BAD = ('FOREIGN', 'NOT_A_RESULT', 'SENTENCE', 'VALUE', 'UNIT', 'NAME', 'DATE')
number = BS.number


def day(x):
    return str(x)[:10] if x else None


def numbers_of(value):
    return [number(v) for v in str(value).split('/') if number(v) is not None]


def unit_differs(a, b):
    """Both units present and unlike after the usual normalisation."""
    return bool(a) and bool(b) and R.unit_key(a) != R.unit_key(b)


def key_class(f, rows):
    """-> (class, key row) or None when no key row speaks about this fact. `rows` = the key rows of the fact's page.
    Same name tokens + same number: RIGHT / UNIT / DATE. Same name tokens, no row with this number: VALUE. No name match but exactly one row with the same number and unit and a similar name: NAME."""
    kinds = SP.ROW_KINDS[f['kind']] + (SP.GOLD_KIND[f['kind']],)
    v = f['value']
    words = R.name_tokens(v.get('name') or f['source_text'], SP.GOLD_KIND[f['kind']])
    x = number(v.get('value'))
    named, others = [], []
    for r in rows:
        if r['type'] not in kinds:
            continue
        names = [R.name_tokens(n, SP.GOLD_KIND[f['kind']]) for n in r['names']]
        if words and any(words <= n or (n and n <= words) for n in names):
            named.append(r)
        else:
            others.append(r)
    if named:
        hit = [r for r in named if x in numbers_of(r['value'])]
        if not hit:
            return 'VALUE', named[0]
        best = max(hit, key=lambda r: 2 * (day(r['date']) == day(f.get('date'))) + (not unit_differs(r['unit'], v.get('unit'))))
        if unit_differs(best['unit'], v.get('unit')):
            return 'UNIT', best
        if f.get('date') and best['date'] and day(best['date']) != day(f.get('date')):
            return 'DATE', best
        return 'RIGHT', best
    same = [r for r in others if x in numbers_of(r['value']) and not unit_differs(r['unit'], v.get('unit')) and r['unit']]
    if len(same) == 1:
        name = BS.squash(v.get('name'))
        if any(difflib.SequenceMatcher(None, name, BS.squash(n)).ratio() >= 0.6 for n in same[0]['names']):
            return 'NAME', same[0]
    return None


def clean_class(f, clean_rows, key_row=None):
    """-> (class, detail) for a fax fact against the rows read from the clean PDF of its page; the truth date is the clean row's date, else the key row's."""
    cls, extra = BS.judge_against_clean(f, clean_rows)
    if cls == 'agrees with the clean page':
        v = f['value']
        x, name, unit = number(v.get('value')), BS.squash(v.get('name')), R.unit_key(v.get('unit'))
        twins = [r for r in clean_rows if number(r['value']) == x and R.unit_key(r['unit']) == unit and difflib.SequenceMatcher(None, name, BS.squash(r['name'])).ratio() >= 0.999]
        dates = {day(r.get('date')) for r in twins} - {None}
        if not dates and key_row is not None and key_row.get('date'):
            dates = {day(key_row['date'])}
        if f.get('date') and dates and day(f['date']) not in dates:
            return 'DATE', 'clean page date ' + '/'.join(sorted(dates))
        return 'RIGHT', ''
    return {'name garbled (value and unit right)': 'NAME', 'unit differs from the clean page': 'UNIT', 'value differs from the clean page': 'VALUE',
            'no counterpart on the clean page': 'NOT_A_RESULT'}[cls], extra


def structure_class(doc_type, in_sentence, medicine, name_colon, lost_heading, name_label=None):
    """A printed row that neither the key nor a clean twin can judge."""
    if doc_type == 'insurance' or medicine or name_colon or str(name_label or '').lower().startswith('address'):
        return 'NOT_A_RESULT'
    if in_sentence:
        return 'SENTENCE'
    if lost_heading:
        return 'NAME'
    return 'RIGHT_PRINTED'


def report_date_used(f, text):
    """The owner's ruling: a report, printed or signed date used while the page also prints an exam or collection date is the wrong date type."""
    if not f.get('date'):
        return False
    lines = text.split('\n')
    offset, line_no = 0, None
    for i, l in enumerate(lines):
        if offset <= f['span_start'] <= offset + len(l):
            line_no = i
            break
        offset += len(l) + 1
    if line_no is None:
        return False
    for i in range(line_no, -1, -1):
        for d, a, b in reversed(find_dates(lines[i])):
            if str(d)[:10] == str(f['date'])[:10]:
                before = lines[i][:a]
                if BS.COLLECTION.search(before) or not BS.REPORT.search(before):
                    return False
                return bool(re.search(BS.COLLECTION.pattern + r'[^\n]{0,30}?\d{1,2}/\d{1,2}/\d{2,4}', text, re.I))
    return False


def lost_heading(f, page):
    return lab_checks.lost_heading(page['text'], page.get('breaks', ()), f['span_start'], f['span_end'], f['value'])


def signals(f, page, doc_type):
    """The held-by flags of the candidate checks that need only the fact and its page (A to G, I); J is added from a second reading."""
    v = f['value']
    held = {}
    x, lo, hi = number(v.get('value')), number(v.get('ref_low')), number(v.get('ref_high'))
    if x is not None and (lo is not None or hi is not None) and not v.get('flag'):
        far = (hi is not None and x > 5 * hi) or (lo is not None and lo > 0 and x < lo / 5)
        shift = any((lo is None or lo <= x * k) and (hi is None or x * k <= hi) for k in (Decimal('0.1'), Decimal('10'), Decimal('0.01'), Decimal('100'))) and ((hi is not None and x > hi) or (lo is not None and x < lo))
        held['A'] = bool(far or shift)
    else:
        held['A'] = False
    held['B'] = bool(BS.leftover_numbers(f))
    tail = page['text'][f['span_end']:].split('\n', 1)[0]
    held['C'] = (not v.get('ref_printed')) and bool(re.search(r'(?<![\d/])[0-9OolI]+[.,]?[0-9Oo]*\s*[-\u2013]\s*[0-9OolI]+[.,]?[0-9Oo]*(?![\d/])', tail)) and not find_dates(tail)
    held['D'] = ':' in (v.get('name') or '')
    held['E'] = f.get('code') is None and doc_type != 'lab_report'
    held['F'] = report_date_used(f, page['text'])
    held['G'] = lost_heading(f, page)
    held['I'] = f.get('mapping_method') != 'official_name'
    held['I2'] = f.get('mapping_method') != 'official_name' and not f.get('code_candidates')
    return held


def judge_set(kind, units, names):
    out = []
    for p in BS.packets(kind):
        rows_of_key, foreign = BS.key_of(kind, p)
        doc_type = {d['doc_id']: d['type'] for d in BS.J(os.path.join(p['folder'], 'documents.json'))}
        accepted = [f for f in p['facts'] if f['status'] == 'accepted' and f['kind'] == 'lab']
        clean = {}
        if kind == 'fax':
            pdf = str(p['run']['source']).replace('.fax.pdf', '.clean.pdf')
            clean = BS.clean_rows(pdf, sorted({f['page'] for f in accepted}), units)
        sentences = {n: S.running_sentences(pg['text'], pg.get('breaks', ())) for n, pg in p['pages'].items()}
        for f in accepted:
            page = p['pages'][f['page']]
            dt = doc_type.get(f['doc_id'])
            kc = key_class(f, rows_of_key.get(f['page'], [])) if rows_of_key is not None else None
            judged_by_old = rows_of_key is not None and SP.match(f, rows_of_key) is not None
            detail = ''
            if f['page'] in foreign:
                cls, how = 'FOREIGN', 'planted page'
            elif kind == 'fax':
                cls, detail = clean_class(f, clean.get(f['page'], []), kc[1] if kc else None)
                how = 'clean page'
            elif kc is not None:
                cls, how = kc[0], 'key'
            else:
                span = (f['span_start'], f['span_end'])
                in_sentence = any(a <= span[0] and span[1] <= b for a, b in sentences.get(f['page'], []))
                words = B.words_of(f['value'].get('name') or '')
                medicine = bool(names.which(' '.join(words)) & {'ingredient', 'substance'}) or (
                    dt != 'lab_report' and '/' in (f['value'].get('unit') or '') and any(names.which(w) & {'ingredient', 'substance'} for w in [*words, *(' '.join(words[i:i + 2]) for i in range(len(words)))]))
                cls = structure_class(dt, in_sentence, medicine, ':' in (f['value'].get('name') or ''), lost_heading(f, page), f['value'].get('name'))
                how = 'structure'
            if cls in ('RIGHT', 'RIGHT_PRINTED') and report_date_used(f, page['text']):
                cls, detail = 'DATE', 'report date used while an exam or collection date is printed'
            held = signals(f, page, dt)
            if cls in ('RIGHT', 'RIGHT_PRINTED') and held['G']:
                cls, detail = 'NAME', 'a specific column heading is not kept in the name'
            out.append(dict(kind=kind, packet=os.path.basename(p['folder']), page=f['page'], fact_id=f['fact_id'], name=f['value'].get('name'), value=f['value'].get('value'),
                            unit=f['value'].get('unit'), date=f.get('date'), cls=cls, how=how, old_judged=judged_by_old, doc_type=dt, text_source=f.get('text_source'),
                            undated=not f.get('date'), held=held, detail=detail))
    return out


def summarise(kind, rows):
    n = len(rows)
    C = collections.Counter(r['cls'] for r in rows)
    right = C['RIGHT'] + C['RIGHT_PRINTED']
    wrong_value = C['VALUE'] + C['NOT_A_RESULT']
    old = sum(r['old_judged'] for r in rows)
    print(f'== {kind}: accepted labs {n}; old scorer judged {old} ({100 * old / max(n, 1):.1f}%), "cannot judge" {n - old}')
    print('   classes:', dict(sorted(C.items(), key=lambda kv: -kv[1])))
    print(f'   RIGHT (name, value, unit, date) {right} = {100 * right / max(n, 1):.2f}%; wrong values (VALUE + NOT_A_RESULT) {wrong_value} = {100 * wrong_value / max(n, 1):.2f}%; undated {sum(r["undated"] for r in rows)}')
    print('   how judged:', dict(collections.Counter(r['how'] for r in rows)))


def restate(out):
    os.makedirs(out, exist_ok=True)
    units, names = Units(), mentions.Names()
    for kind in BS.KINDS:
        rows = judge_set(kind, units, names)
        json.dump(rows, open(os.path.join(out, f'judged_{kind}.json'), 'w', encoding='utf-8'))
        summarise(kind, rows)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['restate'])
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()
    restate(a.out)
