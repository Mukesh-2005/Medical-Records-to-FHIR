"""Free comparisons from SAVED replies (docs/llm_reader_design.md section 13). No API is ever called. NOT BLIND. Numbers only.

    python tools/ood/llm_versions.py accepted --set <folder>                 # how many facts our rules accepted, and how many are right
    python tools/ood/llm_versions.py wrong --set <folder>                    # the accepted facts that are not right, on the owner's own screen only
    python tools/ood/llm_versions.py agree --set <folder> --old <old project>  # the "agreement" exception (section 15); --dev as below
    python tools/ood/llm_versions.py ab --set <folder> --old <old project>   # version A against version B on a finished sealed set
    python tools/ood/llm_versions.py ab --dev --old <old project> [--names]  # the same on dev packet_02 (--names: dev only)

A: the LLM's facts that pass the placement ladder, our rules' vaccines, and our rules' accepted facts. B: A plus every other fact of our rules."""
import argparse
import collections
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools', 'compare_llm'), os.path.join(ROOT, 'src')]
import fact_rules as R
import paths
import run_old_stage3 as C
import run_sealed_llm as L
import score_distinct as SD
import score_facts as SF
import sealed_compare as S
import sealed_key as K

DEV_RUN = 'pipeline_runs_50'
# The runner of the comparisons (frozen) calls a vaccine 'immunization', a kind the frozen scorer does not know: it left those facts out without a word
# (FAILURES I192). Here they are counted.
LLM_KIND = {**SF.FACT_KIND, 'immunization': 'immunization'}
STATE = re.compile(r'^(?:completed|done|pending|ordered|scheduled|see\s.*|n/?a|not\s+(?:provided|done|available|performed)|\d+\s+linked\b.*)(?!\w)', re.I)
STATUS = re.compile(r'\s*\((?:resolved|active|inactive|recurrent|completed|current|past|disorder|finding|situation|procedure|substance)\)\s*$', re.I)
CASES = {1: 'name and number on one line: kept', 2: 'all words on the page, not together: kept, marked', 3: 'a word or the number is not on the page: dropped',
         4: 'an order state, not a result: dropped'}


def norm(text):
    return re.sub(r'[^a-z0-9.]+', ' ', str(text).lower()).strip()


def has_number(value, text):
    return re.search(r'(?<![\d.])' + re.escape(norm(value)) + r'(?!\.?\d)', text) is not None


def place(fact, text):
    """The placement ladder of section 3: 1 to 4 (CASES) for one LLM fact and the text of the page it was read from."""
    name, _ = K.own_marks(fact['name'], fact['kind'])
    name = STATUS.sub('', name)
    value = fact.get('value') if fact['kind'] in R.NUMERIC else None
    if value is not None and STATE.match(f'{value} {fact.get("unit") or ""}'.strip()):
        return 4
    words = norm(name)
    if not words:
        return 3
    for line in text.split('\n'):
        line = norm(line)
        if f' {words} ' in f' {line} ' and (value is None or has_number(value, line)):
            return 1
    page = norm(text)
    there = {w.strip('.') for w in page.split()}
    pressure = 'blood pressure' in words and re.search(r'\bbp\b|\bblood pressure\b', page)
    return 2 if (pressure or all(w.strip('.') in there for w in words.split())) and (value is None or has_number(value, page)) else 3


class NoApi:
    """Stands where the API would be: a reply that was not saved stops the comparison; nothing is ever sent."""

    def __init__(self):
        self.messages = self

    def create(self, **_):
        raise K.Stop('a reply was not saved, so this comparison cannot be made for free')


class Saved(L.OneModel):
    def create(self, model, max_tokens, messages):
        if not os.path.exists(os.path.join(self.folder, C.key_of(messages[0]['content'], max_tokens, model) + '.json')):
            raise Missing()
        return super().create(model=model, max_tokens=max_tokens, messages=messages)

    def note(self, record, paid):
        pass


class Missing(BaseException):
    """Not an Exception, so the old code cannot swallow it."""


def read_replies(old, names, replies, send):
    """-> (LLM facts in the scorer's shape, pages whose reply cannot be read)"""
    if not os.path.isdir(replies):
        raise K.Stop('no saved replies were found')
    old.client = Saved(replies, NoApi(), cap=0)
    facts, failed = [], set()
    for number, kind, raw in send:
        try:
            entities, _, bad = old.extract_entities(raw, kind)
            found = C.facts_of(old, number, raw, entities, names)
        except Missing:
            raise K.Stop('a reply was not saved, so this comparison cannot be made for free') from None
        except Exception:
            found, bad = [], 1
        if bad:
            failed.add(number)
        facts += [dict(kind=LLM_KIND[f['kind']], name=f['value']['name'], value=f['value']['value'], unit=f['value']['unit'], page=number, context='affirmed',
                       status='review') for f in found if f['kind'] in LLM_KIND]
    return facts, failed


def disputed(fact, llm):
    """An accepted number for which the LLM, on the same page and for the same name, read other numbers only."""
    if fact['kind'] not in R.NUMERIC or R.number(fact['value']) is None:
        return False
    numbers = {R.number(e['value']) for e in llm if e['page'] == fact['page'] and e['kind'] in R.NUMERIC and R.name_key(e['name'], e['kind']) == R.name_key(fact['name'], fact['kind'])}
    numbers.discard(None)
    return bool(numbers) and R.number(fact['value']) not in numbers


def versions(rules, llm, texts, failed):
    """-> ({'A': facts, 'B': facts}, counts of the ladder, number of accepted facts sent to review)"""
    cases, placed = collections.Counter(), []
    for e in llm:
        case = place(e, texts[e['page']])
        cases[case] += 1
        if case in (1, 2):
            placed.append(e)
    changed = [dict(e, status='review') if e['status'] == 'accepted' and disputed(e, placed) else e for e in rules]
    keep = [now for old, now in zip(rules, changed) if old['status'] == 'accepted' or old['kind'] == 'immunization' or old['page'] in failed]
    return dict(A=placed + keep, B=placed + changed), cases, sum(a['status'] != b['status'] for a, b in zip(rules, changed))


def total(parts, pick):
    out = (0, 0, 0)
    for part in parts:
        out = S.add(out, S.decide(part['gold'], pick(part), part['pages']))
    return out


def row(label, c):
    found, precision = S.shares(c)
    return f'{label:47s}{c[1]:8d}{c[2]:7d}{found:8.1f}%{precision:10.1f}%'


def accepted_lines(parts, pick, label):
    own = lambda p: [e for e in pick(p) if e['status'] == 'accepted']
    _, listed, right = total(parts, own)
    foreign = sum(S.is_foreign(e, p['pages']) for p in parts for e in own(p))
    out = [f'{label}: {listed} distinct accepted facts, {right} right' + (f' = {100 * right / listed:.1f}%' if listed else ''),
           f'   accepted from another patient\'s pages: {foreign}']
    for kind in R.KINDS:
        only = [dict(p, gold=[g for g in p['gold'] if g['kind'] == kind]) for p in parts]
        _, n, ok = total(only, lambda p: [e for e in own(p) if e['kind'] == kind])
        if n:
            out.append(f'   {kind}: {n} accepted, {ok} right')
    other = 0
    for p in parts:
        numbers = collections.defaultdict(set)
        for g in p['gold']:
            for name in [g['name'], *g.get('alt_names', [])]:
                numbers[g['kind'], R.name_key(name, g['kind'])].add(R.number(g.get('value')))
        seen = {SD.key(e['kind'], e['name'], e['value']) for e in own(p) if e['kind'] in R.NUMERIC and not S.is_foreign(e, p['pages'])}
        other += sum((k, n) in numbers and v not in numbers[k, n] for k, n, v in seen)
    out.append(f'   of the ones not right: {other} have a name that is in the key with another number, {listed - right - other} have a name the key does not have (or a mark)')
    return out


def own_accepted(part):
    return [e for e in part['rules'] if e['status'] == 'accepted' and not S.is_foreign(e, part['pages'])]


def not_right(part):
    """[[every accepted mention of one distinct fact]] for the accepted facts that the frozen scorer does not call right."""
    groups = {}
    for e in own_accepted(part):
        groups.setdefault(SD.key(e['kind'], e['name'], e['value']), []).append(e)
    return [g for g in groups.values() if S.decide(part['gold'], g, part['pages'])[1:] == (1, 0)]


def wrong_lines(parts):
    """Names, values and quotes: for the owner's screen only."""
    out, n = [], 0
    for number, p in enumerate(parts, 1):
        for group in not_right(p):
            n += 1
            e = group[0]
            pages = ', '.join(map(str, sorted({x['page'] for x in group})))
            out.append(f'{n}. page {pages}' + (f' of packet {number}' if len(parts) > 1 else '') + f'   [{e["kind"]}]   {e["name"]}' + (f' = {e["value"]} {e.get("unit") or ""}' if e['value'] is not None else ''))
            text = {x['page']: x['text'] for x in SF.J(os.path.join(p['run'], 'extract_pages.json'))}.get(e['page'], '')
            quote = (e.get('source_text') or '').replace('\n', ' / ')
            line = next((x for x in text.split('\n') if quote and quote in x), quote)
            out.append(f'      the page says: {line.strip()[:160]}')
            same = {str(g.get('value')) for g in p['gold'] if g['kind'] == e['kind'] and e['kind'] in R.NUMERIC
                    and R.name_key(e['name'], e['kind']) in {R.name_key(x, g['kind']) for x in [g['name'], *g.get('alt_names', [])]}}
            out.append('      the key has: ' + (f'the same name with {", ".join(sorted(same))}' if same else 'no fact with this name and number'))
    return [f'{n} accepted facts are not right by the scorer. Compare each with its page in packet.pdf.', ''] + out + [
        '', 'Count only the ones where the PAGE does not say this. A fact that the page does say, but that the key lacks or names differently, is not wrong.', 'Tell Claude the number only.']


def on_own_screen():
    """Is the output a window the owner looks at, and not a file or a Claude session?"""
    return sys.stdout.isatty() and not any(os.environ.get(k) for k in ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT'))


FAMILY = lambda kind: 'number' if kind in R.NUMERIC else kind


def agrees(fact, placed):
    """Did the LLM read the same fact and the same number on the same page? (section 15)"""
    if fact['context'] != 'affirmed':
        return False
    name, number = R.name_key(fact['name'], fact['kind']), R.number(fact['value'])
    if fact['kind'] in R.NUMERIC and number is None:
        return False
    return any(e['page'] == fact['page'] and FAMILY(e['kind']) == FAMILY(fact['kind']) and R.name_key(e['name'], e['kind']) == name
               and (fact['kind'] not in R.NUMERIC or R.number(e['value']) == number) for e in placed)


def agree_lines(parts):
    out = ['NOT BLIND. From saved replies; nothing was paid.', 'A rule fact is accepted only if the LLM read the same fact and number on the same page (section 15).', '']
    for label, pool in (('NARROW, this one decides: it must also pass every check of today', lambda p: [e for e in p['rules'] if e['status'] == 'accepted']),
                        ('WIDE, for information: any rule fact, whatever sent it to review', lambda p: p['rules'])):
        def pick(p):
            return [dict(e, status='accepted') for e in pool(p) if agrees(e, p['placed'])]
        _, listed, right = total(parts, pick)
        out += [label] + ['   ' + line for line in accepted_lines(parts, pick, 'would be accepted')]
        out.append('   at least 95% right: ' + ('NOT SHOWN, there is no fact to count' if not listed else 'yes' if 100 * right >= 95 * listed else 'NO'))
        out.append('')
    return out


def dev_part():
    folder = paths.get('dev_ood', 'packets', 'packet_02')
    with open(os.path.join(folder, 'packet.pdf'), 'rb') as f:
        fingerprint = hashlib.sha256(f.read()).hexdigest()[:12]
    gold = [dict(g, context=g.get('context', 'affirmed'), marks=[g['context']] if g.get('context') in ('negated', 'family') else [])
            for g in SF.J(os.path.join(folder, 'gold_facts_v2.json'))['facts']]
    runs = paths.get('runs', DEV_RUN, 'dev')
    return [dict(gold=gold, pages={}, rules=S.listed(folder, runs), run=os.path.join(runs, fingerprint))], paths.get('runs', 'compare_llm', 'replies')


def set_parts(set_folder, out):
    packets, ours = K.read_set(set_folder), os.path.join(out, 'ours')
    if any(wrong for *_, wrong in packets):
        raise K.Stop('the answer key has format mistakes')
    if K.is_locked_as_now(set_folder, out) is False:
        raise K.Stop('the PDF or the answer key was changed after the run')
    return [dict(gold=facts, pages=pages, rules=S.listed(folder, ours), run=SF.run_folder(folder, ours)) for folder, facts, pages, _ in packets], os.path.join(out, 'replies')


def fill(parts, replies, old_folder):
    try:
        old = L.load_old(old_folder)
    except L.Stop as e:
        raise K.Stop(str(e)) from None
    if not os.path.exists(L.mentions.DEFAULT_LISTS):
        raise K.Stop('the name lists were not found')
    names = L.mentions.Names()
    cases, moved, failed_pages = collections.Counter(), 0, 0
    for p in parts:
        load = lambda name: SF.J(os.path.join(p['run'], name))
        held = {x['page'] for x in load('quarantine.json')['pages']}
        pages = load('extract_pages.json')
        p['llm'], failed = read_replies(old, names, replies, C.pages_to_send(pages, held, load('documents.json')))
        both, c, n = versions(p['rules'], p['llm'], {x['page']: x['text'] for x in pages}, failed)
        p.update(both, placed=both['A'][:c[1] + c[2]])
        cases.update(c)
        moved, failed_pages = moved + n, failed_pages + len(failed)
    return cases, moved, failed_pages


def ab_lines(parts, cases, moved, failed_pages):
    score = {name: total(parts, lambda p: p[name]) for name in ('rules', 'llm', 'A', 'B')}
    lines = ['NOT BLIND. From saved replies; nothing was paid.', f'facts in the key: {score["rules"][0]}; pages whose LLM reply could not be read: {failed_pages} (there the rules\' facts are used)', '',
             'LLM facts on the page (rows):'] + [f'   {cases[k]:5d}  {text}' for k, text in CASES.items()]
    lines += ['', f'{"distinct facts":47s}{"listed":>8s}{"right":>7s}{"found":>9s}{"precision":>11s}']
    lines += [row(label, score[name]) for name, label in (('rules', 'rules only'), ('llm', 'LLM only, its vaccines counted'), ('A', 'A: LLM, rule vaccines, accepted rule facts'), ('B', 'B: every fact of either reader'))]
    vaccines = [dict(p, gold=[g for g in p['gold'] if g['kind'] == 'immunization']) for p in parts]
    old = total(parts, lambda p: [e for e in p['llm'] if e['kind'] != 'immunization'])
    lines.insert(-2, row('LLM only, as scored before (vaccines left out)', old))
    for name, label in (('rules', 'rules'), ('llm', 'LLM')):
        n, listed, right = total(vaccines, lambda p: [e for e in p[name] if e['kind'] == 'immunization'])
        lines.append(f'vaccines, {label}: {right} right of {n} in the key, {listed} listed')
    a, b = S.shares(score['A']), S.shares(score['B'])
    gain, loss = round(b[0] - a[0], 9), round(a[1] - b[1], 9)
    lines += ['', f'B against A: found {gain:+.1f} points, precision {-loss:+.1f} points',
              f'   finds at least 10 points more: {"yes" if gain >= 10 else "NO"} (decided on packet_02)', f'   loses at most 5 points of precision: {"yes" if loss <= 5 else "NO"} (must be yes on both sets)', '']
    lines += accepted_lines(parts, lambda p: p['rules'], 'accepted by the rules today')
    lines += accepted_lines(parts, lambda p: p['A'], f'accepted when the LLM is on ({moved} sent to review: the LLM read another number)')
    return lines


def lost_and_gained(part):
    """Dev only: the names of the right facts that A has and the rules do not, and the other way round."""
    alias = {}
    for g in part['gold']:
        if g['context'] == 'affirmed':
            for n in [g['name'], *g.get('alt_names', [])]:
                alias[SD.key(g['kind'], n, g.get('value'))] = SD.key(g['kind'], g['name'], g.get('value'))
    right = lambda facts: {alias[k] for k in (SD.key(e['kind'], e['name'], e['value']) for e in facts if e['context'] == 'affirmed') if k in alias}
    return right(part['rules']) - right(part['A']), right(part['A']) - right(part['rules'])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['accepted', 'wrong', 'agree', 'ab'])
    ap.add_argument('--set')
    ap.add_argument('--out')
    ap.add_argument('--dev', action='store_true')
    ap.add_argument('--names', action='store_true')
    ap.add_argument('--old')
    a = ap.parse_args()
    if bool(a.set) == a.dev or a.names and not a.dev:
        raise K.Stop('give --set or --dev; --names is for the dev packet only')
    if a.step == 'wrong' and not on_own_screen():
        raise K.Stop('this step shows names from the set, so it runs only in your own window: not into a file, and not inside Claude')
    parts, replies = dev_part() if a.dev else set_parts(a.set, K.results_folder(a.set, a.out))
    if a.step == 'accepted':
        print('NOT BLIND. ' + '\n'.join(accepted_lines(parts, lambda p: p['rules'], 'accepted by the rules')))
        print('   compared by kind, name and number; unit and date are not compared. The line of the owner: at least 95%.')
        return
    if a.step == 'wrong':
        print('\n'.join(wrong_lines(parts)))
        return
    if not a.old:
        raise K.Stop('give --old, the folder of the old project')
    counts = fill(parts, replies, a.old)
    print('\n'.join(agree_lines(parts) if a.step == 'agree' else ab_lines(parts, *counts)))
    if a.names:
        for title, keys in zip(('RIGHT FACTS THE RULES HAVE AND A LOSES', 'RIGHT FACTS A HAS AND THE RULES DO NOT'), lost_and_gained(parts[0])):
            print(f'\n{title}: {len(keys)} {dict(collections.Counter(k[0] for k in keys))}')
            for k in sorted(keys, key=str):
                print('   ', k[0], '|', k[1], '|', k[2] if k[2] is not None else '')


if __name__ == '__main__':
    try:
        main()
    except (K.Stop, SF.Stop) as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
