"""The result of the sealed comparison: our pipeline and the LLM on the same page text, with the same scorer (score_distinct.py), and the
committed decision rule beside it. The OWNER runs this on the sealed set; Claude never does. Counts only.

The deciding score (owner, 2026-12-25, before the set was built; docs/stage_plan.md): distinct facts, but
  - what a method read on another patient's page is left out, and counted on its own lines;
  - a fact marked as negated or family that the key lists the same way is neither right nor wrong. Marked so without such a row, it is
    wrong; a negated problem or a family illness listed as the patient's own is wrong.
The old scoring (score_distinct.py unchanged) is shown beside it and decides nothing. The files that make the score are frozen:
docs/sealed_scorer_frozen.json (written once by: python tools/ood/sealed_compare.py --freeze).

    python tools/ood/sealed_compare.py --set <folder> [--out <results folder>]"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools', 'compare_llm'), os.path.join(ROOT, 'src')]
import fact_rules as R
import run_sealed_llm as L
import score_distinct as SD
import score_facts as SF
import sealed_key as K

PLAN = os.path.join('docs', 'stage_plan.md')
FROZEN = os.path.join(ROOT, 'docs', 'sealed_scorer_frozen.json')
SCORER = ('tools/ood/sealed_compare.py', 'tools/ood/sealed_key.py', 'tools/ood/score_distinct.py', 'tools/ood/score_facts.py', 'tools/ood/match_facts.py',
          'tools/ood/fact_rules.py', 'tools/compare_llm/run_sealed_llm.py', 'tools/compare_llm/run_old_stage3.py')


LIST = re.compile(r'\s*(?:[,;/]|\band\b|\bor\b)\s*', re.I)       # "Denies fever, chills": every part must be in the key


def rule_text():
    """The owner's rule, word for word from docs/stage_plan.md, and the commit that holds it."""
    with open(os.path.join(ROOT, PLAN), encoding='utf-8') as f:
        text = f.read()
    rule = text[text.index('**The decision rule (owner'):text.index('"Distinct facts" is the existing scorer')].strip()
    git = lambda *a: subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True).stdout.strip()
    return rule, git('log', '-1', '--format=%h of %cs', '--', PLAN) + (' + UNCOMMITTED CHANGES' if git('status', '--porcelain', '--', PLAN) else '')


def shares(counts):
    """(gold, emitted, right) -> (found %, precision %)"""
    gold, got, right = counts
    return 100 * right / gold if gold else 0.0, 100 * right / got if got else 0.0


def is_better(a, b):
    """The committed rule: is a better than b? Each is (found %, precision %). Rounded only against floating-point noise."""
    found, precision = round(a[0] - b[0], 9), round(a[1] - b[1], 9)
    return found >= 10 and precision >= -5 or precision >= 10 and found >= -5


def verdict(ours, llm):
    return 'OUR PIPELINE IS BETTER' if is_better(ours, llm) else 'THE LLM IS BETTER' if is_better(llm, ours) else 'NO CLEAR DIFFERENCE'


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def frozen_now():
    out = {}
    for name in SCORER:
        with open(os.path.join(ROOT, name), 'rb') as f:
            out[name] = hashlib.sha256(f.read().replace(b'\r\n', b'\n')).hexdigest()
    return out


def is_frozen():
    if not os.path.isfile(FROZEN):
        return False
    with open(FROZEN, encoding='utf-8') as f:
        return json.load(f)['files'] == frozen_now()


def listed(folder, runs):
    """The method's facts in the scorer's shape (score_facts.from_facts), each with the page it was read on and its status."""
    path = SF.run_folder(folder, runs)
    with open(os.path.join(path, 'facts.json'), encoding='utf-8') as f:
        raw = [x for x in json.load(f) if SF.FACT_KIND.get(x['kind'])]
    facts, _ = SF.from_facts(path)
    return [dict(e, page=x.get('read_on', x['page']), status=x.get('status')) for e, x in zip(facts, raw, strict=True)]


def is_foreign(e, pages):
    return pages.get(e['page'], {}).get('patient') == 'other'


def decide(gold, extracted, pages):
    """-> (facts in the key, facts listed, right): the deciding score of one packet."""
    wanted, alias, marked = set(), {}, {}
    for g in gold:
        names = [g['name'], *g.get('alt_names', [])]
        if g['context'] != 'affirmed':
            for n in names:
                marked.setdefault(SD.key(g['kind'], K.own_marks(n, g['kind'])[0], None), []).append(set(g['marks']))
            continue
        main = SD.key(g['kind'], g['name'], g.get('value'))
        wanted.add(main)
        alias.update({SD.key(g['kind'], n, g.get('value')): main for n in names[1:]})
    got = set()
    for e in extracted:
        if is_foreign(e, pages):
            continue
        name, marks = K.own_marks(e['name'], e['kind'])
        marks |= {e['context']} & {'negated', 'family'}
        if marks:
            in_key = lambda n: any(marks <= m for m in marked.get(SD.key(e['kind'], n, None), []))
            if not in_key(name) and not all(in_key(part) for part in LIST.split(name) if part):
                got.add(('marked', *SD.key(e['kind'], name, None)))
        else:
            k = SD.key(e['kind'], e['name'], e.get('value'))
            got.add(alias.get(k, k))
    return len(wanted), len(got), len(wanted & got)


def deciding(packets, runs, kind=None):
    total = (0, 0, 0)
    for folder, facts, pages, _ in packets:
        total = add(total, decide([g for g in facts if kind in (None, g['kind'])], [e for e in listed(folder, runs) if kind in (None, e['kind'])], pages))
    return total


def foreign_counts(packets, runs):
    """(facts listed from other patients' pages, how many of them are accepted)"""
    found = [e for folder, _, pages, _ in packets for e in listed(folder, runs) if is_foreign(e, pages)]
    return len(found), sum(e['status'] == 'accepted' for e in found)


def score(packets, runs, keep=lambda e, pages: True, kind=None):
    """The old scoring: distinct facts of the unchanged scorer. Decides nothing."""
    total = (0, 0, 0)
    for folder, facts, pages, _ in packets:
        extracted = listed(folder, runs)
        total = add(total, SD.distinct([g for g in facts if kind in (None, g['kind'])],
                                       [e for e in extracted if kind in (None, e['kind']) and keep(e, pages)]))
    return total


def text_stamp(packets, runs):
    h = hashlib.sha256()
    for folder, *_ in packets:
        with open(os.path.join(SF.run_folder(folder, runs), 'extract_pages.json'), encoding='utf-8') as f:
            h.update(json.dumps([(p['page'], p['text']) for p in json.load(f)]).encode('utf-8'))
    return h.hexdigest()


def report(set_folder, out=None):
    out = K.results_folder(set_folder, out)
    ours, llm = os.path.join(out, 'ours'), os.path.join(out, 'llm')
    packets = K.read_set(set_folder)
    if any(wrong for *_, wrong in packets):
        raise K.Stop('the answer key has format mistakes: run the check')
    if not os.path.isfile(os.path.join(out, 'llm_done.json')):
        raise K.Stop('the LLM run has not finished')
    with open(os.path.join(out, 'llm_done.json'), encoding='utf-8') as f:
        done = json.load(f)
    try:
        L.saved_pages(set_folder, ours)                          # finished, and with the version of run 50
    except L.Stop as e:
        raise K.Stop(str(e)) from None
    if text_stamp(packets, ours) != text_stamp(packets, llm):
        raise K.Stop('the two methods did not read the same page text')
    sides = (('our pipeline', ours), ('LLM', llm))
    lines = [f'SEALED COMPARISON{" (MOCK REPLIES: NOT A RESULT)" if done["mock"] else ""}: {len(packets)} packets, {sum(len(p) for _, _, p, _ in packets)} pages, same page text: yes',
             'PDF and answer key unchanged since our run was started: ' + {True: 'yes', False: 'NO, THEY WERE CHANGED', None: 'NOT KNOWN (never locked)'}[K.is_locked_as_now(set_folder, out)],
             'scorer as frozen before the set was built: ' + ('yes' if is_frozen() else 'NO, IT WAS CHANGED'),
             f'LLM: {done["model"]}, pages whose reply could not be read {done["failed_pages"]}, cost ${done["cost"]:.2f}', '',
             "DECIDING SCORE (other patients' pages left out; a correctly marked negated or family fact is not wrong)",
             f'{"distinct facts":32s}{"in the key":>11s}{"listed":>8s}{"right":>7s}{"found":>9s}{"precision":>11s}']
    row = lambda label, c: f'{label:32s}{c[0]:11d}{c[1]:8d}{c[2]:7d}{shares(c)[0]:8.1f}%{shares(c)[1]:10.1f}%'
    whole = {name: deciding(packets, runs) for name, runs in sides}
    lines += [row(name, whole[name]) for name, _ in sides]
    rule, commit = rule_text()
    a, b = shares(whole['our pipeline']), shares(whole['LLM'])
    lines += ['', f'THE RULE, from {PLAN} (commit {commit}):', rule, '',
              f'ours minus LLM: found {a[0] - b[0]:+.1f} points, precision {a[1] - b[1]:+.1f} points', f'RESULT BY THE RULE: {verdict(a, b)}', '',
              "FACTS READ ON OTHER PATIENTS' PAGES (not in the deciding score)"]
    (n_ours, accepted), (n_llm, _) = foreign_counts(packets, ours), foreign_counts(packets, llm)
    lines += [f'   our pipeline: {n_ours} listed, {accepted} of them accepted', f'   LLM: {n_llm} listed (it has no accept step)', '', 'NOT DECIDING: the old scoring']
    for label, keep in (('old scoring, everything counted', lambda e, pages: True),
                        ("old, without other patients' pages", lambda e, pages: not is_foreign(e, pages)),
                        ('old, without facts marked negated or family', lambda e, pages: e['context'] not in ('negated', 'family'))):
        lines += ['', label] + [row('   ' + name, score(packets, runs, keep)) for name, runs in sides]
    lines += ['', 'NOT DECIDING: the deciding score by kind']
    for kind in R.KINDS:
        lines += [kind] + [row('   ' + name, deciding(packets, runs, kind)) for name, runs in sides]
    text = '\n'.join(lines)
    with open(os.path.join(out, 'comparison.txt'), 'w', encoding='utf-8') as f:
        f.write(text + '\n')
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--set')
    ap.add_argument('--out')
    ap.add_argument('--freeze', action='store_true', help='write the fingerprints of the scorer once; refused when they exist')
    a = ap.parse_args()
    if a.freeze:
        with open(FROZEN, 'x', encoding='utf-8') as f:
            json.dump(dict(frozen='2026-12-25', files=frozen_now()), f, indent=1)
        return
    if not a.set:
        raise K.Stop('give --set')
    print(report(a.set, a.out))
    print(f'\nSaved as comparison.txt in the results folder of the set.')


if __name__ == '__main__':
    try:
        main()
    except (K.Stop, SF.Stop) as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
