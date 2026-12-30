"""Phase 4, round 5 (READ-ONLY audit of run 49_m1; nothing under src/ changes; the owner's hand check found wrong accepted values, wrong date types and a lost column heading). COUNTS ONLY on screen.

    python tools/ood/blind_spot_p4.py blind     part 2: every accepted fact the key cannot judge, by kind, audited against the clean page (fax) or by structure; accepted precision restated
    python tools/ood/blind_spot_p4.py dates     part 3: the date label of every accepted fact's date; accepted facts whose date comes from a report, printed or signed date while the page also prints an exam or collection date
    python tools/ood/blind_spot_p4.py columns   part 4: accepted facts whose value column has a specific heading that the name does not keep
    python tools/ood/blind_spot_p4.py sheet     part 3: add `corrected_verdict` to the D1 hand sheet (the owner's `my_verdict` column is kept)

Words of the audited facts go to files under the private folder given with --private (outside the repository); nothing of the evaluation chart is printed except counts."""
import argparse
import collections
import csv
import difflib
import glob
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
from extractor import blocks as B
from extractor import mentions, rows
from extractor.lab_checks import GENERIC_HEADS, heading_of
from extractor.rows import find_dates
from extractor.units import Units
import fact_rules as R
import model_reader_sim as S
import score_policy as SP

RUN = 'data/runs/pipeline_runs_49_m1'
KINDS = ('dev', 'own_clean', 'spliced', 'fax', 'whit')
J = lambda p: json.load(open(p, encoding='utf-8'))

# date labels, generic English forms of a report, a collection or an exam (no word of any one hospital)
COLLECTION = re.compile(r'(?i)\b(?:specimen\s+collect\w*|collect(?:ed|ion)(?:\s+(?:date|time|on))?|exam(?:ination)?\s+date|date\s+of\s+(?:exam(?:ination)?|collection|study|procedure)|study\s+date|procedure\s+date|drawn|date\s+drawn|performed(?:\s+on)?|observed)\b')
REPORT = re.compile(r'(?i)\b(?:report(?:ed)?(?:\s+date)?|date\s+reported|printed|print\s+date|date\s+printed|(?:electronically\s+)?signed|e-?signed|dictated|transcribed|issued|finalized|verified|authenticated)\b')


def packets(kind):
    """-> [dict(folder, key (packet name for the key), facts, pages, run)]"""
    out = []
    for path in sorted(glob.glob(os.path.join(RUN, kind, '*', 'run.json'))):
        folder = os.path.dirname(path)
        out.append(dict(folder=folder, run=J(path), facts=J(os.path.join(folder, 'facts.json')), pages={p['page']: p for p in J(os.path.join(folder, 'extract_pages.json'))}))
    return out


def key_of(kind, p):
    if kind == 'whit':
        return None, set()
    packet = SP.packet_of(p['folder'], kind)
    return SP.key_rows(kind, packet, 'gold_facts_v2.json' if kind == 'dev' else None)


def number(text):
    try:
        return Decimal(str(text).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None


def squash(name):
    return re.sub(r'[^a-z0-9]', '', (name or '').lower())


def clean_rows(pdf, pages, units):
    """The rows the row reader finds on the CLEAN PDF's own text: {page: [row dict]}. Lines are rebuilt from the word boxes (one text line = words with the same height on the page)."""
    import pymupdf
    out = {}
    with pymupdf.open(pdf) as doc:
        for n in pages:
            words = [w for w in doc[n - 1].get_text('words') if w[4].strip()]
            words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
            lines, cur, yc = [], [], None
            for w in words:
                y = (w[1] + w[3]) / 2
                if yc is None or abs(y - yc) <= 0.45 * (w[3] - w[1]):
                    cur.append(w)
                    yc = y if yc is None else yc
                else:
                    lines.append(cur)
                    cur, yc = [w], y
            if cur:
                lines.append(cur)
            text = '\n'.join(' '.join(w[4] for w in sorted(l, key=lambda w: w[0])) for l in lines)
            out[n] = rows.extract_page(text, units)[0]
    return out


def judge_against_clean(f, rows_on_page):
    """-> (class, detail) for a lab fact read from a scan, against the rows read from the clean PDF of the same page."""
    v = f['value']
    x, name, unit = number(v.get('value')), squash(v.get('name')), R.unit_key(v.get('unit'))
    best = None
    for r in rows_on_page:
        ratio = difflib.SequenceMatcher(None, name, squash(r['name'])).ratio()
        if best is None or ratio > best[0]:
            best = (ratio, r)
    same_value = [r for r in rows_on_page if number(r['value']) is not None and number(r['value']) == x]
    for r in same_value:
        ratio = difflib.SequenceMatcher(None, name, squash(r['name'])).ratio()
        if ratio >= 0.999 and R.unit_key(r['unit']) == unit:
            return 'agrees with the clean page', ''
    for r in same_value:
        ratio = difflib.SequenceMatcher(None, name, squash(r['name'])).ratio()
        if ratio >= 0.7:
            if R.unit_key(r['unit']) != unit:
                return 'unit differs from the clean page', f"{v.get('unit')} against {r['unit']}"
            return 'name garbled (value and unit right)', ''
    if best and best[0] >= 0.7:
        return 'value differs from the clean page', f"{v.get('value')} {v.get('unit')} against {best[1]['value']} {best[1]['unit']} ({best[1]['name']})"
    return 'no counterpart on the clean page', ''


def blind(private):
    units, names = Units(), mentions.Names()
    os.makedirs(private, exist_ok=True)
    detail = collections.defaultdict(list)
    summary = {}
    for kind in KINDS:
        C = collections.Counter()
        for p in packets(kind):
            rows_of_key, foreign = key_of(kind, p)
            clean = {}
            if kind == 'fax':
                pdf = str(p['run']['source']).replace('.fax.pdf', '.clean.pdf')
                need = sorted({f['page'] for f in p['facts'] if f['status'] == 'accepted' and f['kind'] == 'lab'})
                clean = clean_rows(pdf, need, units)
            sentences = {n: S.running_sentences(pg['text'], pg.get('breaks', ())) for n, pg in p['pages'].items()}
            doc_type = {d['doc_id']: d['type'] for d in J(os.path.join(p['folder'], 'documents.json'))}
            for f in p['facts']:
                if f['status'] != 'accepted':
                    continue
                C['accepted ' + f['kind']] += 1
                judged = rows_of_key is not None and f['kind'] in SP.ROW_KINDS and SP.match(f, rows_of_key) is not None
                if judged:
                    C['judged ' + f['kind']] += 1
                else:
                    C['cannot judge ' + f['kind']] += 1
                if f['kind'] == 'lab':
                    C['labs from a ' + str(doc_type.get(f['doc_id'])) + ': ' + ('judged' if judged else 'CANNOT JUDGE')] += 1
                if kind == 'fax' and f['kind'] == 'lab':
                    cls, extra = judge_against_clean(f, clean.get(f['page'], []))
                    C['fax vs clean page, all accepted labs: ' + cls] += 1
                    if not judged:
                        C['fax vs clean page, labs the key cannot judge: ' + cls] += 1
                        detail[kind + ': ' + cls].append((os.path.basename(p['folder'])[:6], f['page'], f['value'].get('name'), f['value'].get('value'), f['value'].get('unit'), extra))
                if judged:
                    continue
                span = (f['span_start'], f['span_end'])
                in_sentence = any(a <= span[0] and span[1] <= b for a, b in sentences.get(f['page'], []))
                medicine = bool(names.which(' '.join(B.words_of(f['value'].get('name') or ''))) & {'ingredient', 'substance'})
                if f['kind'] == 'lab':
                    cause = 'read from a running sentence' if in_sentence else 'a medicine strength filed as a lab' if medicine else 'a table row the key does not list'
                    C['unjudged lab by structure: ' + cause] += 1
                    detail[kind + ' structure: ' + cause].append((os.path.basename(p['folder'])[:6], f['page'], f['value'].get('name'), f['value'].get('value'), f['value'].get('unit'), f['source_text'][:80].replace('\n', ' / ')))
                else:
                    detail[kind + ' ' + f['kind']].append((os.path.basename(p['folder'])[:6], f['page'], f['value'].get('name'), f.get('date'), f['source_text'][:80].replace('\n', ' / ')))
            C['run.json outside_range_no_flag (all emitted facts)'] += p['run'].get('outside_range_no_flag', 0)
            C['run.json flag_range_contradictions'] += p['run'].get('flag_range_contradictions', 0)
            C['accepted facts on pages of another patient (spliced key)'] += sum(f['status'] == 'accepted' and f['page'] in foreign for f in p['facts'])
        summary[kind] = C
    json.dump({k: [list(map(str, r)) for r in v] for k, v in detail.items()}, open(os.path.join(private, 'blind_spot_detail.json'), 'w', encoding='utf-8'))
    for kind, C in summary.items():
        acc = sum(v for k, v in C.items() if k.startswith('accepted ') and not k.startswith('accepted facts'))
        judged = sum(v for k, v in C.items() if k.startswith('judged '))
        un = sum(v for k, v in C.items() if k.startswith('cannot judge '))
        print(f'== {kind}: accepted {acc}; the key judges {judged} ({100 * judged / acc:.1f}%), cannot judge {un}')
        for k, v in sorted(C.items()):
            print(f'     {k}: {v}')


def dates(private):
    C_all = {}
    detail = collections.defaultdict(list)
    for kind in KINDS:
        C = collections.Counter()
        for p in packets(kind):
            for f in p['facts']:
                if f['status'] != 'accepted' or f['kind'] not in ('lab', 'vital', 'medication', 'immunisation'):
                    continue
                C['accepted ' + f['kind']] += 1
                C['accepted, with a date'] += bool(f.get('date'))
                if not f.get('date'):
                    continue
                text = p['pages'][f['page']]['text']
                day = str(f['date'])[:10]
                lines = text.split('\n')
                offset, line_no = 0, None
                for i, l in enumerate(lines):
                    if offset <= f['span_start'] <= offset + len(l):
                        line_no = i
                        break
                    offset += len(l) + 1
                label, found_at = None, None
                if line_no is not None:
                    for i in range(line_no, -1, -1):
                        for d, a, b in reversed(find_dates(lines[i])):
                            if str(d)[:10] == day:
                                found_at = (i, lines[i][:a])
                                break
                        if found_at:
                            break
                if not found_at:
                    C['date: its printed place was not found on the page (inferred from another page or reformatted)'] += 1
                    continue
                before = found_at[1]
                if COLLECTION.search(before):
                    cls = 'collection or exam date'
                elif REPORT.search(before):
                    cls = 'report, printed or signed date'
                else:
                    cls = 'other label or no label'
                C['date from: ' + cls] += 1
                page_prints_collection = bool(re.search(COLLECTION.pattern + r'[^\n]{0,30}?\d{1,2}/\d{1,2}/\d{2,4}', text, re.I))
                if cls == 'report, printed or signed date':
                    C['report/printed/signed date, page also prints an exam or collection date'] += page_prints_collection
                    C['report/printed/signed date, page prints no exam or collection date'] += not page_prints_collection
                    if page_prints_collection:
                        C['  of those, by kind: ' + f['kind']] += 1
                        detail[kind].append((os.path.basename(p['folder'])[:6], f['page'], f['kind'], f['value'].get('name'), f['date'], found_at[1][-30:]))
                if cls == 'other label or no label':
                    C['other label: page prints an exam or collection date'] += page_prints_collection
        C_all[kind] = C
    os.makedirs(private, exist_ok=True)
    json.dump({k: [list(map(str, r)) for r in v] for k, v in detail.items()}, open(os.path.join(private, 'dates_detail.json'), 'w', encoding='utf-8'))
    for kind, C in C_all.items():
        print(f'== {kind}')
        for k, v in sorted(C.items()):
            print(f'     {k}: {v}')


def columns(private):
    detail = collections.defaultdict(list)
    for kind in KINDS:
        C = collections.Counter()
        for p in packets(kind):
            for f in p['facts']:
                if f['status'] != 'accepted' or f['kind'] != 'lab':
                    continue
                page = p['pages'][f['page']]
                text, breaks = page['text'], page.get('breaks', ())
                lines = text.split('\n')
                offsets, o = [], 0
                for l in lines:
                    offsets.append(o)
                    o += len(l) + 1
                line_no = max(i for i, off in enumerate(offsets) if off <= f['span_start'])
                cells = [(a, b) for a, b in mentions._cells(lines[line_no], offsets[line_no], breaks)]
                C['accepted labs'] += 1
                if len(cells) < 2:
                    C['not a table row (one cell)'] += 1
                    continue
                value_at = text.find(str(f['value'].get('value')), f['span_start'], f['span_end'] + 1)
                idx = next((i for i, (a, b) in enumerate(cells) if a <= value_at < b), None)
                if idx is None:
                    C['value cell not found'] += 1
                    continue
                head = heading_of(lines, offsets, breaks, line_no, cells, idx)
                if head is None:
                    C['no header line found above the row'] += 1
                    continue
                if isinstance(head, tuple):
                    spec = set(re.findall(r'[a-z]{3,}', ' '.join(head[1]).lower())) - GENERIC_HEADS
                    C['header line has another number of cells than the row: ' + ('only generic words (no lost meaning)' if not spec else 'specific words present, alignment unknown (upper bound)')] += 1
                    continue
                words = set(re.findall(r'[a-z]{3,}', head.lower()))
                specific = words - GENERIC_HEADS
                kept = {w for w in specific if w in squash(f['value'].get('name')) or w in (f['value'].get('unit') or '').lower()}
                if not specific:
                    C['generic heading (result, value, units, ...)'] += 1
                elif specific <= kept:
                    C['specific heading kept in the name or unit'] += 1
                else:
                    C['SPECIFIC HEADING NOT KEPT in the name'] += 1
                    detail[kind].append((os.path.basename(p['folder'])[:6], f['page'], f['value'].get('name'), f['value'].get('value'), f['value'].get('unit'), head))
                    C['  heading: ' + ' '.join(sorted(specific - kept))] += 1
        print(f'== {kind}')
        for k, v in sorted(C.items()):
            print(f'     {k}: {v}')
    os.makedirs(private, exist_ok=True)
    json.dump({k: [list(map(str, r)) for r in v] for k, v in detail.items()}, open(os.path.join(private, 'columns_detail.json'), 'w', encoding='utf-8'))


def leftover_numbers(f):
    """Numbers printed in the fact's own source line that neither the value, the printed range, the flag nor the name accounts for (a number the row reader skipped)."""
    v = f['value']
    text = f['source_text']
    for part in (v.get('name'), v.get('ref_printed'), v.get('unit_printed'), v.get('value')):
        if part:
            text = text.replace(str(part), ' ', 1)
    return re.findall(r'(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?![A-Za-z0-9])', text)


def checks(private):
    """Part 5 (proposals, measured read-only): how each proposed check would act on the accepted labs of every set. `known wrong` = fax: value differs or no counterpart on the clean page; text-layer sets: read from a running sentence,
    a medicine strength, or a lab from an insurance, intake-form or nursing-note document (a lower bound: the key cannot judge the rest)."""
    units, names = Units(), mentions.Names()
    for kind in KINDS:
        C = collections.Counter()
        for p in packets(kind):
            doc_type = {d['doc_id']: d['type'] for d in J(os.path.join(p['folder'], 'documents.json'))}
            clean = {}
            if kind == 'fax':
                pdf = str(p['run']['source']).replace('.fax.pdf', '.clean.pdf')
                clean = clean_rows(pdf, sorted({f['page'] for f in p['facts'] if f['status'] == 'accepted' and f['kind'] == 'lab'}), units)
            sentences = {n: S.running_sentences(pg['text'], pg.get('breaks', ())) for n, pg in p['pages'].items()}
            for f in p['facts']:
                if f['status'] != 'accepted' or f['kind'] != 'lab':
                    continue
                v = f['value']
                C['accepted labs'] += 1
                wrong = False
                if kind == 'fax':
                    cls, _ = judge_against_clean(f, clean.get(f['page'], []))
                    wrong = cls in ('value differs from the clean page', 'no counterpart on the clean page')
                else:
                    in_sentence = any(a <= f['span_start'] and f['span_end'] <= b for a, b in sentences.get(f['page'], []))
                    medicine = bool(names.which(' '.join(B.words_of(v.get('name') or ''))) & {'ingredient', 'substance'})
                    wrong = in_sentence or medicine or doc_type.get(f['doc_id']) in ('insurance', 'intake_form', 'nursing_note')
                C['known wrong'] += wrong
                held = collections.OrderedDict()
                x, lo, hi = number(v.get('value')), number(v.get('ref_low')), number(v.get('ref_high'))
                if x is not None and (lo is not None or hi is not None) and not v.get('flag'):
                    far = (hi is not None and x > 5 * hi) or (lo is not None and lo > 0 and x < lo / 5)
                    shift = any((lo is None or lo <= x * k) and (hi is None or x * k <= hi) for k in (Decimal('0.1'), Decimal('10'), Decimal('0.01'), Decimal('100'))) and ((hi is not None and x > hi) or (lo is not None and x < lo))
                    held['C1 range: no flag, and the value is 5 times beyond a limit or fits the range after a decimal shift'] = far or shift
                held['C2 a number of the row is not accounted for'] = bool(leftover_numbers(f))
                junk = bool(re.search(r':', v.get('name') or ''))
                page_text = p['pages'][f['page']]['text']
                tail = page_text[f['span_end']:].split('\n', 1)[0]
                held['C5 range-like text follows the row but no printed range was read'] = (not v.get('ref_printed')) and bool(re.search(r'(?<![\d/])[0-9OolI]+[.,]?[0-9Oo]*\s*[-\u2013]\s*[0-9OolI]+[.,]?[0-9Oo]*(?![\d/])', tail)) and not find_dates(tail)
                held['C3a name holds a colon'] = junk
                held['C3b no code and the document is not a lab report'] = f.get('code') is None and doc_type.get(f['doc_id']) != 'lab_report'
                held['C3c no code (any document)'] = f.get('code') is None
                for name, h in held.items():
                    if h:
                        C[name + ': held'] += 1
                        C[name + ': held, known wrong'] += wrong
                any_of = [h for n, h in held.items() if not n.startswith('C3c')]
                C['ALL of C1, C2, C3a, C3b, C5: held'] += any(any_of)
                C['ALL of C1, C2, C3a, C3b, C5: held, known wrong'] += any(any_of) and wrong
                any_no_doc = [h for n, h in held.items() if not n.startswith(('C3c', 'C3b'))]
                C['without C3b (C1, C2, C3a, C5): held'] += any(any_no_doc)
                C['without C3b (C1, C2, C3a, C5): held, known wrong'] += any(any_no_doc) and wrong
        print(f'== {kind}: accepted labs {C["accepted labs"]}, known wrong {C["known wrong"]}')
        for k, v in sorted(C.items()):
            if k not in ('accepted labs', 'known wrong'):
                print(f'     {k}: {v}')


def sheet(private):
    """Part 3: add `corrected_verdict` (and `correction_note`) to the D1 hand sheet; `my_verdict` is kept as the owner wrote it. A row is RIGHT when the date it takes is printed after a collection or exam label ("Specimen collected"),
    WRONG when it is printed after a report, printed or signed label while the page also prints an exam or collection date (the note gives both)."""
    path = 'data/runs/p4_round3/d1_hand_check_sheet.csv'
    raw = list(csv.reader(open(path, encoding='utf-8-sig')))
    head = raw[0]
    rows_in = [dict(zip(head, r[:len(head) - 1] + [','.join(r[len(head) - 1:])])) for r in raw[1:]]          # the owner's note may hold commas: the extra cells are joined back into the note
    if 'corrected_verdict' in rows_in[0]:
        sys.exit('the sheet already has a corrected_verdict column')
    backup = path.replace('.csv', '.before_correction.csv')
    if not os.path.exists(backup):
        with open(backup, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=list(rows_in[0].keys()))
            w.writeheader()
            w.writerows(rows_in)
    out, C = [], collections.Counter()
    for r in rows_in:
        kind = 'fax' if r['set'].startswith('fax') else 'own_clean'
        packet = r['packet'].split('/')[0].strip()
        page = int(r['page'].split('/')[0])
        folder = glob.glob(os.path.join(RUN, kind, packet + '*'))[0]
        text = {pg['page']: pg for pg in J(os.path.join(folder, 'extract_pages.json'))}[page]['text']
        used = r['new_date'].replace('d:', '')
        where = r['where_printed']
        exam = [m for m in re.finditer(COLLECTION.pattern + r'[^\n]{0,30}?(\d{1,2}/\d{1,2}/\d{2,4})', text, re.I)]
        exam_days = [str(find_dates(m.group(0))[0][0])[:10] for m in exam if find_dates(m.group(0))]
        if COLLECTION.search(where):
            verdict, note = 'RIGHT', 'the date is printed after a collection label'
        elif REPORT.search(where) and exam_days and any(d != used for d in exam_days):
            verdict, note = 'WRONG', f'the date used ({used}) is a report date; the page also prints an exam or collection date ({", ".join(sorted(set(exam_days)))}), which is the date of the study'
        elif REPORT.search(where):
            verdict, note = 'CANT_TELL', 'the date used is a report date and no exam or collection date was read from the page text'
        else:
            verdict, note = 'CANT_TELL', 'label not recognised'
        C[verdict] += 1
        out.append(dict(r, corrected_verdict=verdict, correction_note=note))
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print(f'{len(out)} rows; corrected verdicts {dict(C)}; owner verdicts {dict(collections.Counter(r["my_verdict"] for r in rows_in))}')
    print('where the 5 RIGHT rows print their date:', collections.Counter(re.search(r"(?i)specimen collected|collected|exam date", r['where_printed']).group(0).lower() for r in out if r['corrected_verdict'] == 'RIGHT'))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['blind', 'dates', 'columns', 'sheet', 'checks'])
    ap.add_argument('--private', default='data/eval/free_text_private')
    a = ap.parse_args()
    {'blind': blind, 'dates': dates, 'columns': columns, 'sheet': sheet, 'checks': checks}[a.command](a.private)
