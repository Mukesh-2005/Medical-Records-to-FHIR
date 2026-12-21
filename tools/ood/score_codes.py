"""Phase 2 Step 2.6a: score the codes of Stage 4 (src/s4_code.py). Measurement only; the rules and the pass mark below were fixed
before any lookup existed.

    python tools/ood/score_codes.py --stress --dev <dev packets> --own <own clean packets> [--dev-runs <dir>] [--own-runs <dir>]
    add --oracle (the gold codes fed back: every accepted code must come out right) or --oracle --garble (none may)

Two views:
  LOOKUP on the gold (judged): each gold fact's printed string is made into the fact the extractor would make of it and given to
    s4_code.run, so the coding is measured apart from the extraction.
  CODES ON EXTRACTED FACTS (reported only): the codes in the pipeline's facts.json, on the facts that match a gold fact.
The stress set (the only set with varied wording) is printed first.

What s4_code gives a fact: code_system (Athena vocabulary id), code, mapping_method, mapping_confidence; optionally code_status
('suggestion' = not accepted), code_candidates (several codes fit), icd10 (the derived second code). Units: value['unit_ucum'].

Outcomes of an accepted code: right; right (same concept: Athena 'Maps to' leads directly from one code to the other); wrong; no gold code (the gold has no
code of that vocabulary for the fact, so it cannot be checked). A narrower or broader code is wrong.
Coverage = facts given an accepted code / gold facts. Precision = right / (right + wrong).
A wrong code is also described, without changing the rule (owner, 2026-12-12): by Athena's hierarchy, "page wording broader than the source"
(the assigned concept is above the gold one), "narrower than the source", "one drug of a two-drug product", or "other".
"""
import argparse
import collections
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(2, os.path.join(ROOT, 'tools'))
import fact_rules as R
import match_facts as MF
import paths
import s4_code
import s7_review
import score_facts as SF
from extractor import medicines
from extractor.units import Units
from records import Fact

ATHENA = os.environ.get('ATHENA_DIR', paths.get('athena'))
BUCKET = dict(condition='SNOMED condition', procedure='SNOMED procedure', medication='RxNorm', immunization='CVX', allergy='allergy',
              lab_result='LOINC lab', vital_sign='LOINC vital')
FACT_KIND = dict(condition='condition', procedure='procedure', medication='medication', allergy='allergy', immunization='immunisation',
                 lab_result='lab', vital_sign='vital')
SYSTEMS = {'SNOMED condition': ('SNOMED', 'ICD10CM'), 'SNOMED procedure': ('SNOMED',), 'RxNorm': ('RxNorm',), 'CVX': ('CVX',),
           'allergy': ('SNOMED', 'RxNorm'), 'LOINC lab': ('LOINC',), 'LOINC vital': ('LOINC',)}
ORDER = ('SNOMED condition', 'SNOMED procedure', 'RxNorm', 'CVX', 'allergy', 'LOINC lab', 'LOINC vital', 'UCUM')
# Pass mark (owner-approved 2026-12-12): coverage, share of facts given an accepted code. None = no coverage line.
PASS = {'SNOMED condition': (60, 60, 30), 'SNOMED procedure': (50, 50, 30), 'RxNorm': (70, 70, 50), 'CVX': (60, 60, None), 'allergy': (60, 60, None),
        'LOINC lab': (50, 50, None), 'LOINC vital': (90, 90, None), 'UCUM': (95, 95, None)}
PRECISION_LINE, SMALL = 98.0, 50          # precision of accepted codes at least 98% where there are SMALL or more checkable ones, else no wrong one
STRESS_UNITS_LINE = 14                     # of the checked unit rows (16 when fixed; 17 since the bpm correction, I63)
STRESS_BUCKET = dict(condition='SNOMED condition', procedure='SNOMED procedure', medication='RxNorm', lab='LOINC lab', unit='UCUM')
RIGHT = ('right', 'right (same concept)')


def system_name(label):
    return 'ICD10CM' if str(label).replace('-', '').upper() == 'ICD10CM' else label


class Athena:
    """Looked up only when needed: whether two codes are one concept, and whether an assigned code exists and is live."""

    def __init__(self):
        self.ids, self.live, self.maps = {}, set(), collections.defaultdict(set)
        self.names, self.above, self.asked = {}, set(), set()

    def rows(self, name):
        with open(os.path.join(ATHENA, name), encoding='utf-8') as f:
            head = f.readline().rstrip('\n').split('\t')
            for line in f:
                yield dict(zip(head, line.rstrip('\n').split('\t')))

    def load(self, pairs):
        want = {p for p in pairs if p not in self.ids}
        if not want:
            return
        for p in want:
            self.ids[p] = set()
        for r in self.rows('CONCEPT.csv'):
            p = (r['vocabulary_id'], r['concept_code'])
            if p in want:
                self.ids[p].add(r['concept_id'])
                self.names[p] = r.get('concept_name', '')
                if not r['invalid_reason']:
                    self.live.add(p)
        mine = {i for p in want for i in self.ids[p]}
        if mine:
            for r in self.rows('CONCEPT_RELATIONSHIP.csv'):
                if r['concept_id_1'] in mine and r['relationship_id'] == 'Maps to' and not r['invalid_reason']:
                    self.maps[r['concept_id_1']].add(r['concept_id_2'])

    def same(self, one, other):
        """One code is, or maps directly to, the other. Two codes that only share a target (two narrow ICD-10 codes under one SNOMED
        concept) are not the same."""
        a, b = self.ids.get(one, set()), self.ids.get(other, set())
        return bool(a & b or b & {t for i in a for t in self.maps.get(i, ())} or a & {t for i in b for t in self.maps.get(i, ())})


DIRECTIONS = ('page wording broader than the source', 'narrower than the source', 'one drug of a two-drug product', 'other')


def _family(athena, pair):
    ids = athena.ids.get(pair, set())
    return ids | {t for i in ids for t in athena.maps.get(i, ())}


def directions(wrong, athena):
    """For [(assigned (system, code), gold [[system, code], ...])] -> how each differs, in the order given. Reads the hierarchy once."""
    athena.load({a for a, _ in wrong} | {(s, c) for _, gold in wrong for s, c in gold})
    pairs = {(a, b) for assigned, gold in wrong for a in _family(athena, assigned) for s, c in gold for b in _family(athena, (s, c)) if a != b}
    pairs |= {(b, a) for a, b in pairs}
    new = pairs - athena.asked
    if new:
        athena.asked |= new
        for r in athena.rows('CONCEPT_ANCESTOR.csv'):
            link = (r['ancestor_concept_id'], r['descendant_concept_id'])
            if link in new:
                athena.above.add(link)
    out = []
    for assigned, gold in wrong:
        above = _family(athena, assigned)
        below = {i for s, c in gold for i in _family(athena, (s, c))}
        if (any(' / ' in athena.names.get((s, c), '') for s, c in gold) and ' / ' not in athena.names.get(assigned, '')
                and assigned[0] == 'RxNorm'):
            out.append('one drug of a two-drug product')            # checked first: a single drug also sits above its combinations
        elif any((a, b) in athena.above for a in above for b in below):
            out.append('page wording broader than the source')
        elif any((b, a) in athena.above for a in above for b in below):
            out.append('narrower than the source')
        else:
            out.append('other')
    return out


def print_directions(wrong, athena):
    """`wrong` = [(bucket, assigned, gold)]."""
    if not wrong:
        return
    tally = collections.Counter((bucket, how) for (bucket, _, _), how in zip(wrong, directions([(a, g) for _, a, g in wrong], athena)))
    print('  what kind of wrong (all still count as wrong):')
    for bucket in ORDER:
        parts = [f'{how} {tally[bucket, how]}' for how in DIRECTIONS if tally[bucket, how]]
        if parts:
            print(f"    {bucket}: {'; '.join(parts)}")


def make_fact(n, kind, printed, unit, units):
    """The fact as the extractor would hand it to Stage 4."""
    value = dict(name=printed)
    if kind == 'medication':
        rows = medicines.rows_on_line(printed)
        if len(rows) == 1:
            r = rows[0]
            value = dict(name=r['name'], strength=r['strength'], strength_value=r['strength_value'], strength_unit=r['strength_unit'],
                         dose_form=r['dose_form'], route=r['route'], frequency=r['frequency'],
                         **{k: r[k] for k in ('components', 'brand', 'separator') if k in r})
    if kind in ('lab', 'vital') and unit:
        code, how = units.normalize(str(unit))
        value.update(unit=unit, unit_ucum=code, unit_repaired=how == 'repaired')
    return Fact(fact_id=str(n), kind=kind, packet_id='gold', doc_id='D', page=1, span_start=0, span_end=len(printed), source_text=printed, value=value)


def gold_items(packets, units):
    """One item per gold fact: what the coder gets and what is right."""
    items = []
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        for g in SF.gold_of(folder)['facts']:
            printed = g.get('printed') or g['name']
            expected_unit = g.get('unit_code') or (g.get('unit') if g.get('unit') in units.codes else None)
            items.append(dict(bucket=BUCKET[g['kind']], kind=FACT_KIND[g['kind']], printed=printed, unit=g.get('unit'), unit_expected=expected_unit,
                              codes=[[system_name(s), c] for s, c in g.get('codes') or []], name_key=R.name_key(printed, g['kind'])))
    return items


def status_of(f):
    return 'suggestion' if s7_review.suggestion_only(f.kind, f.mapping_method) else 'accepted'


def pairs_for(system, code, bucket, gold):
    """The codes Athena must be asked about to judge one assigned code (empty when the plain comparison settles it)."""
    if system not in SYSTEMS[bucket] or not gold or code in {c for _, c in gold}:
        return []
    return [(s, c) for s, c in gold] + [(v, c) for _, c in gold for v in SYSTEMS[bucket]] + [(system, code)]      # the second list: a mislabelled source code (RxNorm under SNOMED)


def verdict(f, bucket, gold, athena):
    if f.code_system not in SYSTEMS[bucket]:
        return 'wrong'
    if not gold:
        return 'no gold code'
    if f.code in {c for _, c in gold}:
        return 'right'
    pairs = pairs_for(f.code_system, f.code, bucket, gold)
    athena.load(pairs)
    pairs = pairs[:-1]
    if any(athena.same((f.code_system, f.code), p) for p in pairs):
        return 'right (same concept)'
    if all(not athena.ids.get((f.code_system, c)) and s != f.code_system for s, c in gold):
        return 'no gold code'                                       # e.g. the gold has only an ICD-10 code and a SNOMED code was given
    return 'wrong'


def run_coder(facts, golds, oracle, garble):
    if not oracle:
        return s4_code.run(facts)
    for f, (system, code) in zip(facts, golds):
        if code:
            f.code_system, f.code, f.mapping_method = system, code + ('9' if garble else ''), 'oracle'
    return facts


def lookup_view(items, athena, oracle=False, garble=False):
    facts = [make_fact(n, i['kind'], i['printed'], i['unit'], UNITS) for n, i in enumerate(items)]
    golds = []
    for i in items:
        match = next(((s, c) for s, c in i['codes'] if s in SYSTEMS[i['bucket']]), (None, None))
        golds.append(match)
    facts = run_coder(facts, golds, oracle, garble)
    athena.load({p for i, f in zip(items, facts) if f.code for p in pairs_for(f.code_system, f.code, i['bucket'], i['codes'])})
    tally = collections.defaultdict(collections.Counter)
    seen, wrong = set(), []
    for i, f in zip(items, facts):
        outcomes = []
        if f.code:
            outcomes.append((i['bucket'], 'accepted' if status_of(f) == 'accepted' else 'suggestion', verdict(f, i['bucket'], i['codes'], athena)))
            if outcomes[-1][2] == 'wrong' and not oracle:
                wrong.append((i['bucket'], (f.code_system, f.code), i['codes']))
        else:
            outcomes.append((i['bucket'], 'none', 'ambiguous' if getattr(f, 'code_candidates', None) else 'unmapped'))
        if i['kind'] in ('lab', 'vital') and i['unit']:
            got = f.value.get('unit_ucum')
            if oracle:
                got = None if not i['unit_expected'] else i['unit_expected'] + ('9' if garble else '')
            if got:
                how = 'suggestion' if f.value.get('unit_repaired') else 'accepted'
                outcomes.append(('UCUM', how, 'no gold code' if not i['unit_expected'] else 'right' if got == i['unit_expected'] else 'wrong'))
            else:
                outcomes.append(('UCUM', 'none', 'unmapped'))
        for bucket, how, what in outcomes:
            key = (bucket, i['name_key'] if bucket != 'UCUM' else '', i['unit'] if bucket in ('UCUM', 'LOINC lab', 'LOINC vital') else None)
            first = key not in seen
            seen.add(key)
            for level in ('facts', 'names') if first else ('facts',):
                tally[bucket][level, 'total'] += 1
                tally[bucket][level, how, what] += 1
        if i['codes'] and any(s == 'ICD10CM' for s, _ in i['codes']):
            tally['ICD10CM']['gold facts'] += 1
            second = getattr(f, 'icd10', None)
            if second:
                tally['ICD10CM']['derived, right' if second in {c for s, c in i['codes'] if s == 'ICD10CM'} else 'derived, not the gold code'] += 1
            if f.code_system == 'ICD10CM':
                tally['ICD10CM']['exact name, right' if f.code in {c for _, c in i['codes']} else 'exact name, wrong'] += 1
    return tally, facts, wrong


def figures(c, level):
    total = c[level, 'total']
    acc = {k[2]: v for k, v in c.items() if k[0] == level and len(k) == 3 and k[1] == 'accepted'}
    accepted = sum(acc.values())
    right, wrong = sum(acc.get(k, 0) for k in RIGHT), acc.get('wrong', 0)
    return dict(total=total, accepted=accepted, right=right, same=acc.get('right (same concept)', 0), wrong=wrong, nogold=acc.get('no gold code', 0),
                suggestion=sum(v for k, v in c.items() if k[0] == level and len(k) == 3 and k[1] == 'suggestion'),
                ambiguous=c[level, 'none', 'ambiguous'], unmapped=c[level, 'none', 'unmapped'],
                coverage=100 * accepted / total if total else 0.0, precision=100 * right / (right + wrong) if right + wrong else None)


def precision_met(f):
    if f['right'] + f['wrong'] >= SMALL:
        return f['precision'] >= PRECISION_LINE
    return f['wrong'] == 0


def print_tally(label, tally, column):
    print(f'\n##### {label}: LOOKUP ON THE GOLD')
    print(f"{'vocabulary':18s}{'facts':>7s}{'accepted':>9s}{'coverage':>9s}{'right':>7s}{'wrong':>6s}{'uncheck':>8s}{'precision':>10s}{'suggest':>8s}{'ambig':>6s}{'unmapped':>9s} | per distinct name: n, coverage, precision | line")
    for bucket in ORDER:
        if bucket not in tally:
            continue
        f, d = figures(tally[bucket], 'facts'), figures(tally[bucket], 'names')
        pct = lambda x: '-' if x is None else f'{x:.1f}%'
        line = PASS[bucket][column]
        mark = '' if line is None else f"coverage {line}: {'met' if f['coverage'] >= line else 'MISSED'}; "
        mark += f"precision: {'met' if precision_met(f) else 'MISSED'}" + (' (no code yet)' if not f['accepted'] else '')
        print(f"{bucket:18s}{f['total']:7d}{f['accepted']:9d}{pct(f['coverage']):>9s}{f['right']:7d}{f['wrong']:6d}{f['nogold']:8d}{pct(f['precision']):>10s}{f['suggestion']:8d}"
              f"{f['ambiguous']:6d}{f['unmapped']:9d} | {d['total']}, {pct(d['coverage'])}, {pct(d['precision'])} | {mark}")
    if 'ICD10CM' in tally:
        print('ICD-10-CM (no accuracy line; never auto-accepted):', dict(tally['ICD10CM']))


# ------------------------------------------------------------------ the stress set

def stress_rows():
    rows = list(csv.DictReader(open(os.path.join(ROOT, 'stress_sets', 'terminology_stress.csv'), encoding='utf-8-sig')))
    sheet = {r['id']: r for r in csv.DictReader(open(os.path.join(ROOT, 'stress_sets', 'code_check_sheet.csv'), encoding='utf-8-sig'))}
    out = []
    for r in rows:
        if r['category'] == 'context':
            continue
        answer = (sheet.get(r['id'], {}).get('YOUR ANSWER: Y / broader / narrower / wrong') or '').strip().lower()
        if r['category'] == 'must_be_unmapped':
            group = 'must stay unmapped'
        elif r['id'] not in sheet and r['category'] == 'unit':
            group = 'checked'                                       # the four units the owner checked separately (FAILURES I40)
        else:
            group = 'checked' if answer.startswith('y') else 'not exact (narrower or broader)' if answer.startswith(('narrower', 'broader')) else 'not judged'
        out.append(dict(r, group=group))
    return out


def stress_view(athena, oracle=False, garble=False):
    rows = stress_rows()
    cats = ('condition', 'procedure', 'medication', 'lab', 'unit', 'must_be_unmapped')
    tally, wrong = collections.defaultdict(collections.Counter), []
    for r in rows:
        cat, text = r['category'], r['input_text']
        if cat == 'unit':
            code, how = UNITS.normalize(text)
            if oracle:
                code, how = r['expected_code'] + ('9' if garble else ''), 'table'
            what = 'unmapped' if not code else ('suggestion, ' if how == 'repaired' else '') + ('right' if code == r['expected_code'] else 'other code')
            assigned = code
        else:
            kinds = ['condition', 'procedure', 'medication', 'allergy', 'immunisation', 'lab'] if cat == 'must_be_unmapped' else [FACT_KIND.get(cat, cat)]
            facts = [make_fact(n, k, text, None, UNITS) for n, k in enumerate(kinds)]
            golds = [(dict(condition='SNOMED', procedure='SNOMED', medication='RxNorm', lab='LOINC').get(cat), r['expected_code'] if cat != 'must_be_unmapped' else None)] * len(facts)
            facts = run_coder(facts, golds, oracle, garble)
            coded = [f for f in facts if f.code]
            accepted = [f for f in coded if status_of(f) == 'accepted']
            assigned = ', '.join(f'{f.code_system} {f.code}' for f in accepted or coded)
            if not coded:
                what = 'unmapped'
            else:
                good = any(f.code == r['expected_code'] for f in accepted or coded)
                what = ('' if accepted else 'suggestion, ') + ('right' if good else 'other code')
        tally[cat][r['group'], 'total'] += 1
        tally[cat][r['group'], what] += 1
        bad = (what == 'other code') or (what == 'right' and r['group'] not in ('checked', 'not judged'))      # an unjudged row is neither
        if bad:
            wrong.append((r['id'], cat, text, r['group'], assigned))
    print('##### STRESS SET (the only set with varied wording; expected codes checked by the owner where marked "checked")')
    print(f"{'category':18s}{'group':34s}{'rows':>5s}{'expected code':>14s}{'other code':>11s}{'suggested':>10s}{'unmapped':>9s} | line")
    for cat in cats:
        for group in ('checked', 'not exact (narrower or broader)', 'not judged', 'must stay unmapped'):
            c = tally[cat]
            n = c[group, 'total']
            if not n:
                continue
            right, other = c[group, 'right'], c[group, 'other code']
            suggested = c[group, 'suggestion, right'] + c[group, 'suggestion, other code']
            mark = ''
            if group == 'checked' and cat == 'unit':
                mark = f"{STRESS_UNITS_LINE} of {n} right: {'met' if right >= STRESS_UNITS_LINE else 'MISSED'}; no wrong: {'met' if not other else 'MISSED'}"
            elif group == 'checked':
                line = PASS[STRESS_BUCKET[cat]][2]
                mark = ('' if line is None else f"coverage {line}: {'met' if 100 * right / n >= line else 'MISSED'} ({100 * right / n:.0f}%); ") + f"no wrong: {'met' if not other else 'MISSED'}"
            elif group != 'not judged':
                mark = f"no accepted code: {'met' if not right + other else 'MISSED'}"
            print(f"{cat:18s}{group:34s}{n:5d}{right:14d}{other:11d}{suggested:10d}{c[group, 'unmapped']:9d} | {mark}")
    print(f'wrong accepted codes on stress rows: {len(wrong)}')
    for row in wrong[:60]:
        print('   ', *row, sep=' | ')
    return tally


# ------------------------------------------------------------------ codes on extracted facts

def extracted_view(label, packets, runs, athena):
    C, wrong = collections.Counter(), []
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        key = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
        dup = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
        facts = json.load(open(os.path.join(SF.run_folder(folder, runs), 'facts.json'), encoding='utf-8'))
        ext = [dict(kind=SF.FACT_KIND.get(f['kind']), name=f['value'].get('name') or f['source_text'], page=dup.get(f['page'], f['page']), raw=f) for f in facts]
        used = set()
        athena.load({p for g in SF.gold_of(folder)['facts'] for e in ext if e['raw'].get('code') and MF._same(g, e, MF._names(g))
                     for p in pairs_for(e['raw'].get('code_system'), e['raw']['code'], BUCKET[g['kind']], [[system_name(s), c] for s, c in g.get('codes') or []])})
        for g in SF.gold_of(folder)['facts']:
            names = MF._names(g)
            for n, e in enumerate(ext):
                if n not in used and MF._same(g, e, names):
                    used.add(n)
                    raw = e['raw']
                    C['matched'] += 1
                    if raw.get('code') and not s7_review.suggestion_only(raw['kind'], raw.get('mapping_method')):
                        holder = Fact(fact_id='x', kind=raw['kind'], packet_id='x', doc_id='D', page=1, span_start=0, span_end=1, source_text='x', value={},
                                      code_system=raw.get('code_system'), code=raw['code'])
                        codes = [[system_name(s), c] for s, c in g.get('codes') or []]
                        outcome = verdict(holder, BUCKET[g['kind']], codes, athena)
                        C['matched, ' + outcome] += 1
                        if outcome == 'wrong':
                            wrong.append((BUCKET[g['kind']], (holder.code_system, holder.code), codes))
                    break
        C['facts'] += len(ext)
        C['unmatched facts with an accepted code (cannot be checked)'] += sum(bool(e['raw'].get('code')) and n not in used for n, e in enumerate(ext))
    print(f'##### {label}: CODES ON EXTRACTED FACTS (reported only):', dict(C))
    print_directions(wrong, athena)


def main():
    global UNITS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--stress', action='store_true')
    ap.add_argument('--dev')
    ap.add_argument('--own')
    ap.add_argument('--dev-runs')
    ap.add_argument('--own-runs')
    ap.add_argument('--oracle', action='store_true')
    ap.add_argument('--garble', action='store_true')
    ap.add_argument('--gold', default=SF.GOLD, help='dev key file in the packet folders (default: the recorded key)')
    a = ap.parse_args()
    SF.set_gold(a.gold)
    UNITS = Units()
    athena = Athena()
    if a.stress:
        stress_view(athena, a.oracle, a.garble)
    assigned = set()
    for label, packets, runs, column in (('dev gold', a.dev, a.dev_runs, 0), ('own gold', a.own, a.own_runs, 1)):
        if not packets:
            continue
        tally, facts, wrong = lookup_view(gold_items(packets, UNITS), athena, a.oracle, a.garble)
        print_tally(label, tally, column)
        print_directions(wrong, athena)
        assigned |= {(f.code_system, f.code) for f in facts if f.code}
        if runs:
            extracted_view(label, packets, runs, athena)
    if assigned and not a.oracle:
        athena.load(assigned)
        print(f'\ngate, every code exists and is live in Athena: {sum(p not in athena.live for p in assigned)} of {len(assigned)} distinct codes do not')


UNITS = None
if __name__ == '__main__':
    main()
