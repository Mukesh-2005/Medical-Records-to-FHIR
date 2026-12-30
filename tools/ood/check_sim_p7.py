"""Phase 4, round 7: simulation of the checks B, G, J2, N, K, L (definitions, truth rules and marks: docs/phase4_round7_marks.md). Measuring only; nothing under src/ changes.

    python tools/ood/check_sim_p7.py words             build the LOINC word list for N beside the other Athena tables (outside the repository)
    python tools/ood/check_sim_p7.py judge --out DIR   judge every accepted lab of run 49 and mark which check would hold it
    python tools/ood/check_sim_p7.py report --out DIR  every check alone, every combination, the chosen or closest set, and the owner's fallback

Counts only on screen."""
import argparse
import collections
import csv
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
import blind_spot_p4 as BS
import judge_p4 as J
import model_reader_sim as S
import paths
from extractor import lab_print, lines, medicines
from extractor.units import Units

LABELS = 'data/runs/p4_round7/labels.json'
LABELS_SHA256 = 'bfa85890801eb1636733af7acbb1cee9759bd326c90906a62fc428ae095d829b'
REREAD = 'data/runs/p4_round6'
SETS = ('dev', 'own_clean', 'spliced', 'fax', 'whit')
MARKED = ('fax', 'own_clean', 'dev', 'whit')
CHOOSE_ON = ('own_clean', 'dev', 'whit')
CLEAN_MARK = dict(right=99.0, wrong=0.0, lost=10.0)
MARKS = {'fax': dict(right=98.0, wrong=0.3, lost=30.0), 'own_clean': CLEAN_MARK, 'dev': CLEAN_MARK, 'whit': CLEAN_MARK}
CHECKS = ('B', 'G', 'J2', 'N', 'K', 'L')
MIN_CONFIDENCE = 73.6                   # the line of s7_review.MIN_SCAN_CONFIDENCE
RIGHT = ('RIGHT', 'RIGHT_PRINTED')
WRONG_VALUE = ('VALUE', 'NOT_A_RESULT')
FROM_LABEL = dict(NOT_A_RESULT='NOT_A_RESULT', SENTENCE='SENTENCE', LOST_HEADING='NAME', NAME_INCOMPLETE='NAME', RIGHT='RIGHT')


def word_list_path():
    return os.path.join(paths.get('athena_tables'), 'loinc_words.json')


def words_of(name):
    """N: runs of letters and digits that hold at least one letter, lower case."""
    return [w for w in re.findall(r'[a-z0-9]+', str(name or '').lower()) if re.search(r'[a-z]', w)]


def unknown_word(name, vocabulary):
    return any(w not in vocabulary for w in words_of(name))


def build_words():
    root = paths.get('athena')
    csv.field_size_limit(1 << 24)
    ids, words = set(), set()
    with open(os.path.join(root, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row['vocabulary_id'] == 'LOINC':
                ids.add(row['concept_id'])
                words.update(words_of(row['concept_name']))
    with open(os.path.join(root, 'CONCEPT_SYNONYM.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row['concept_id'] in ids and row.get('language_concept_id') == '4180186':
                words.update(words_of(row['concept_synonym_name']))
    json.dump(sorted(words), open(word_list_path(), 'w', encoding='utf-8'))
    print(f'LOINC concepts {len(ids)}; different words {len(words)}')


def name_value_unit_end(f):
    """K: the offset in the page text where the unit (or, without one, the value) of the quoted line ends."""
    text, v = f['source_text'], f['value']
    value = str(v.get('value') or '')
    name = str(v.get('name') or '')
    at = text.find(value, text.find(name) + len(name) if name and name in text else 0)
    end = at + len(value) if at >= 0 else len(text)
    unit = str(v.get('unit_printed') or v.get('unit') or '')
    if unit:
        found = text.find(unit, end)
        if found >= 0:
            end = found + len(unit)
    return f['span_start'] + end


def low_confidence(word_conf, f):
    sure = lab_print.confidence(word_conf, f['span_start'], name_value_unit_end(f))
    return sure is not None and sure < MIN_CONFIDENCE


def medicine_line(text, span_start, breaks=()):
    start = text.rfind('\n', 0, span_start) + 1
    end = text.find('\n', span_start)
    line = text[start:len(text) if end < 0 else end]
    return bool(medicines.rows_on_line(line, {b - start for b in breaks if start <= b < start + len(line)}))


def in_sentence(spans, f):
    return any(a <= f['span_start'] and f['span_end'] <= b for a, b in spans)


def truth_class(kind, foreign_page, key_result, clean_result, label):
    """Sections 3 of the marks file: -> class. key_result = judge_p4.key_class(...) or None; clean_result = (class, detail) for fax; label = the hand label or None."""
    if foreign_page:
        return 'FOREIGN'
    if label in ('NOT_A_RESULT', 'SENTENCE'):
        return label
    if kind == 'fax':
        base = clean_result[0]
    elif key_result is not None:
        base = key_result[0]
    elif label is None:
        raise ValueError('a fact that no key row and no hand label judges')
    else:
        return FROM_LABEL[label]
    return FROM_LABEL[label] if label and base == 'RIGHT' else base


def scanned_confidence(folder):
    """{page: [start, end, confidence]} of the scanned pages, rebuilt from the saved OCR words the way Stage 3 builds it; the text must be the same."""
    ocr = {p['page']: p for p in BS.J(os.path.join(folder, 'ocr_pages.json'))['pages']}
    out = {}
    for page in BS.J(os.path.join(folder, 'extract_pages.json')):
        words = ocr.get(page['page'], {}).get('words')
        if page.get('text_source') != 'ocr' or not words:
            continue
        body, skew, _ = lines.page_text_and_breaks(words)
        if body != page['text']:
            raise ValueError('rebuilt page text differs from the saved one')
        out[page['page']] = lines.word_confidences(lines.text_lines(words, skew)[0])
    return out


def judge(out):
    import hashlib
    raw = open(LABELS, 'rb').read()
    if hashlib.sha256(raw).hexdigest() != LABELS_SHA256:
        sys.exit('STOPPED: the label file is not the recorded one')
    labels = json.loads(raw)
    vocabulary = set(json.load(open(word_list_path(), encoding='utf-8')))
    units = Units()
    os.makedirs(out, exist_ok=True)
    for kind in SETS:
        again = {}
        path = os.path.join(REREAD, f'reread_J2_{kind}.json')
        if os.path.exists(path):
            again = BS.J(path)
        rows = []
        for p in BS.packets(kind):
            keyrows, foreign = BS.key_of(kind, p)
            accepted = [f for f in p['facts'] if f['status'] == 'accepted' and f['kind'] == 'lab']
            packet = os.path.basename(p['folder'])
            clean = BS.clean_rows(str(p['run']['source']).replace('.fax.pdf', '.clean.pdf'), sorted({f['page'] for f in accepted}), units) if kind == 'fax' else {}
            sure = scanned_confidence(p['folder']) if any(p['pages'][f['page']].get('text_source') == 'ocr' for f in accepted) else {}
            spans = {n: S.running_sentences(pg['text'], pg.get('breaks', ())) for n, pg in p['pages'].items()}
            for f in accepted:
                page = p['pages'][f['page']]
                scanned = page.get('text_source') == 'ocr'
                kc = J.key_class(f, keyrows.get(f['page'], [])) if keyrows is not None else None
                label = labels.get(f'{kind}|{packet}|{f["fact_id"]}')
                clean_result = J.clean_class(f, clean.get(f['page'], []), kc[1] if kc else None) if kind == 'fax' else None
                cls = truth_class(kind, f['page'] in foreign, kc, clean_result, label)
                if cls == 'RIGHT' and J.report_date_used(f, page['text']):
                    cls = 'DATE'
                key_date = kc[1].get('date') if kc else None
                v = f['value']
                twin_dates = {r.get('date') for r in clean.get(f['page'], []) if BS.number(r['value']) == BS.number(v.get('value')) and BS.squash(r['name']) == BS.squash(v.get('name'))} - {None}
                held = dict(B=bool(BS.leftover_numbers(f)), G=J.lost_heading(f, page), J2=scanned and again.get(str(f['fact_id']), {}).get('agree') is False,
                            N=scanned and unknown_word(v.get('name'), vocabulary), K=scanned and low_confidence(sure.get(f['page'], []), f),
                            L=in_sentence(spans.get(f['page'], []), f) or medicine_line(page['text'], f['span_start'], page.get('breaks', ())))
                rows.append(dict(kind=kind, packet=packet, fact_id=f['fact_id'], cls=cls, scanned=scanned, held=held, dated=bool(f.get('date')),
                                 date_unknown=bool(f.get('date')) and not key_date and not twin_dates, incomplete=label == 'NAME_INCOMPLETE'))
        json.dump(rows, open(os.path.join(out, f'judged7_{kind}.json'), 'w', encoding='utf-8'))
        print(f'{kind}: {len(rows)} accepted labs judged', flush=True)


def held_by(row, chosen, fallback):
    return (fallback and row['scanned']) or any(row['held'][c] for c in chosen)


def evaluate(rows, chosen, fallback=False, incomplete_right=False):
    def right(r, strict=False, dated_only=False):
        ok = r['cls'] in RIGHT or (incomplete_right and r['incomplete'])
        return ok and not (strict and r['date_unknown']) and not (dated_only and (r['date_unknown'] or not r['dated']))
    kept = [r for r in rows if not held_by(r, chosen, fallback)]
    n, right_all, right_kept = len(kept), sum(right(r) for r in rows), sum(right(r) for r in kept)
    wrong = sum(r['cls'] in WRONG_VALUE for r in kept)
    share = lambda x: 100 * x / n if n else None
    return dict(accepted=len(rows), kept=n, right_all=right_all, lost=right_all - right_kept, wrong_value=wrong,
                pct_right=share(right_kept), pct_wrong=share(wrong), pct_lost=100 * (right_all - right_kept) / right_all if right_all else 0.0,
                pct_strict=share(sum(right(r, strict=True) for r in kept)), pct_dated=share(sum(right(r, dated_only=True) for r in kept)),
                undated=sum(not r['dated'] for r in kept), date_unknown=sum(r['date_unknown'] for r in kept),
                stopped=collections.Counter(r['cls'] for r in rows if held_by(r, chosen, fallback) and not right(r)),
                through=collections.Counter(r['cls'] for r in kept if not right(r)))


def verdict(kind, e):
    """With nothing accepted there is no wrong fact and no right share: the right and wrong marks hold empty, and the lost mark still speaks."""
    m = MARKS[kind]
    return dict(right=e['pct_right'] is None or e['pct_right'] >= m['right'] - 1e-9, wrong=e['pct_wrong'] is None or e['pct_wrong'] <= m['wrong'] + 1e-9,
                lost=e['pct_lost'] <= m['lost'] + 1e-9)


def missed(data, chosen, sets, **kw):
    """-> (marks missed, total shortfall in points)."""
    count, total = 0, 0.0
    for k in sets:
        e = evaluate(data[k], chosen, **kw)
        for name, ok in verdict(k, e).items():
            if not ok:
                got, limit = e['pct_' + name], MARKS[k][name]
                count += 1
                total += limit - got if name == 'right' else got - limit
    return count, total


def choose(data, **kw):
    """-> (chosen or None, closest, its missed count and shortfall): the smallest set meeting every mark of CHOOSE_ON; ties by right facts lost, then the higher fax right share."""
    closest = None
    for size in range(len(CHECKS) + 1):
        meeting = []
        for chosen in itertools.combinations(CHECKS, size):
            miss, total = missed(data, chosen, CHOOSE_ON, **kw)
            if not miss:
                fax = evaluate(data['fax'], chosen, **kw)['pct_right'] if data.get('fax') else 0
                meeting.append((sum(evaluate(data[k], chosen, **kw)['lost'] for k in CHOOSE_ON), -(fax or 0), chosen))
            if closest is None or (miss, total, size) < closest[:3]:
                closest = (miss, total, size, chosen)
        if meeting:
            return min(meeting)[2], closest[3], 0, 0.0
    return None, closest[3], closest[0], closest[1]


def show(kind, label, e):
    pct = lambda x: '  n/a ' if x is None else f'{x:6.2f}'
    marks = ' '.join(f'{n}:{"met" if ok else "MISSED"}' for n, ok in verdict(kind, e).items()) if kind in MARKS else '(no mark)'
    print(f'   {kind:9s} {label:9s} kept {e["kept"]:5d}/{e["accepted"]:5d}  right {pct(e["pct_right"])}% (strict {pct(e["pct_strict"])}, dated-and-right {pct(e["pct_dated"])})  '
          f'wrong {pct(e["pct_wrong"])}% ({e["wrong_value"]})  lost {e["lost"]:4d} ({e["pct_lost"]:6.2f}%)  undated {e["undated"]}  date-not-in-source {e["date_unknown"]}  {marks}')
    if e['stopped'] or e['through']:
        print(f'             stopped {dict(e["stopped"])}   still through {dict(e["through"])}')


def report(out):
    data = {k: BS.J(os.path.join(out, f'judged7_{k}.json')) for k in SETS}
    for chosen in [()] + [(c,) for c in CHECKS]:
        name = ''.join(chosen) or 'today'
        print(f'-- {name}')
        for k in SETS:
            show(k, name, evaluate(data[k], chosen))
    for incomplete_right in (False, True):
        tag = 'NAME_INCOMPLETE counted RIGHT (the alternative reading)' if incomplete_right else 'as labelled'
        chosen, closest, miss, total = choose(data, incomplete_right=incomplete_right)
        print(f'\n== search over all sets of B G J2 N K L, {tag}')
        if chosen is None:
            print(f'NO SET MEETS the marks of own clean, dev and the regression chart. Closest: {"+".join(closest) or "(none)"}, {miss} of 9 marks missed, shortfall {total:.2f} points')
        else:
            print(f'SMALLEST SET THAT MEETS them: {"+".join(chosen) or "(none needed)"}')
        use = closest if chosen is None else chosen
        for k in SETS:
            show(k, '+'.join(use) or 'today', evaluate(data[k], use, incomplete_right=incomplete_right))
        for label, base in (('fallback', () if chosen is None else chosen), ('fallback+closest', use)):
            print(f'-- {label}: {"+".join(base) or "no check"} and every scanned lab to review')
            for k in SETS:
                show(k, 'fallback', evaluate(data[k], base, fallback=True, incomplete_right=incomplete_right))
    best_fax = min((missed(data, c, ('fax',)) + (len(c), c) for n in range(len(CHECKS) + 1) for c in itertools.combinations(CHECKS, n)))
    print(f'\nclosest set for the fax marks alone: {"+".join(best_fax[3]) or "(none)"} ({best_fax[0]} of 3 missed)')
    for k in SETS:
        show(k, 'fax-best', evaluate(data[k], best_fax[3]))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['words', 'judge', 'report'])
    ap.add_argument('--out', default='data/runs/p4_round7')
    a = ap.parse_args()
    {'words': build_words, 'judge': lambda: judge(a.out), 'report': lambda: report(a.out)}[a.command]()
