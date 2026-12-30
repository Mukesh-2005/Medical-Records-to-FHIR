"""The second, small sealed set: rules only against the combined version (docs/llm_reader_design.md sections 9, 13 and 17). The OWNER runs this;
Claude never does on a sealed set (it tests on invented sets). Numbers only, except `wrong`, which shows names on the owner's own screen.

    python tools/ood/sealed_set2.py freeze                       # once, before the set is run: fingerprints of the pipeline and the scorer
    python tools/ood/sealed_set2.py ready --set <folder> --step ours|combined|validate
    python tools/ood/sealed_set2.py score --set <folder>
    python tools/ood/sealed_set2.py wrong --set <folder>

The frozen scorer of the first set (sealed_compare.decide) is used unchanged. Once a score is shown, the set is never run again."""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools', 'compare_llm'), os.path.join(ROOT, 'src')]
import fact_rules as R
import llm_versions as V
import score_facts as SF
import sealed_compare as S
import sealed_key as K
import sealed_small as M

FROZEN = os.path.join(ROOT, 'docs', 'combined_frozen.json')
FILES = S.SCORER + ('tools/ood/sealed_set2.py', 'tools/ood/sealed_small.py', 'tools/ood/llm_versions.py', 'scripts/sealed.cmd')
CAP = 0.50
FOUND, PRECISION, ACCEPTED = 75, 60, 95                              # marks S1, S2 and S11
LLM_STAGE = '3 LLM reader'
J = SF.J


def stamps():
    out = {}
    for name in FILES:
        with open(os.path.join(ROOT, name), 'rb') as f:
            out[name] = hashlib.sha256(f.read().replace(b'\r\n', b'\n')).hexdigest()
    return out


def version():
    import run
    return run.fingerprint('all')


def git(*a):
    return subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True)


def freeze():
    if os.path.exists(FROZEN):
        problem = not_frozen()
        if problem:
            raise K.Stop(f'a freeze exists already, and {problem}. Tell Claude; do not run the set')
        print('Already frozen, and nothing has changed since.')
        return
    if git('status', '--porcelain', '--', 'src', 'tools', 'scripts', 'docs').stdout.strip():
        raise K.Stop('there are changes that are not committed: nothing was frozen. Tell Claude')
    if not S.is_frozen():
        raise K.Stop('the scorer of the first set was changed: nothing was frozen. Tell Claude')
    with open(FROZEN, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(dict(commit=git('rev-parse', '--short', 'HEAD').stdout.strip(), pipeline=version(), files=stamps()), f, indent=1)
    git('add', '--', FROZEN)
    done = git('commit', '-q', '-m', 'Freeze: the combined version and the scorer for the second sealed set', '--', FROZEN)
    if done.returncode:
        os.remove(FROZEN)
        git('reset', '-q', '--', FROZEN)
        raise K.Stop('the freeze could not be committed: nothing was frozen. Tell Claude')
    print(f'FROZEN and committed: pipeline version {J(FROZEN)["pipeline"]}. From now on nothing under src, tools or scripts may change.')


def not_frozen():
    """None when the pipeline and the scorer are the frozen ones, else what is wrong."""
    if not os.path.isfile(FROZEN):
        return 'the version is not frozen yet: run the freeze step first'
    kept = J(FROZEN)
    if kept['files'] != stamps():
        return 'the scoring files are not the frozen ones'
    return None if kept['pipeline'] == version() else 'the pipeline is not the frozen version'


def records(packets, runs, wanted):
    """The run record of every packet; stops when one is missing, of another version or has a failed stage. A page the LLM could not read is not such a failure."""
    out = []
    for n, (folder, _, pages, _) in enumerate(packets, 1):
        try:
            path = SF.run_folder(folder, runs)
            r = J(os.path.join(path, 'run.json'))
        except (OSError, SF.Stop):
            raise K.Stop(f'packet {n} has not finished') from None
        if r['fingerprint'] != wanted:
            raise K.Stop(f'packet {n} was not run with the frozen version')
        if [f for f in r['failures'] if f['stage'] != LLM_STAGE] or r['pages'] != len(pages):
            raise K.Stop(f'packet {n} has a failed stage or missing pages')
        out.append((path, r))
    return out


def unread(record):
    """Pages that were never answered (cap, service, lost request): the run is not finished. A reply that came and could not be read is a result."""
    from extractor.llm_reader import UNREADABLE
    return [p for p, why in record['llm']['failed_pages'].items() if why != UNREADABLE and not any(f'HTTP {n}' in why for n in (400, 413, 422))]


def ready(set_folder, step, out=None):
    out = K.results_folder(set_folder, out)
    problem = not_frozen()
    if problem:
        raise K.Stop(problem)
    if step != 'validate' and os.path.isfile(os.path.join(out, 'result.txt')):
        raise K.Stop('this set has been scored. It is never run again')
    if step == 'ours':
        if not M.check(set_folder, out, lock=True):
            raise K.Stop('the set is not ready')
        return
    if K.is_locked_as_now(set_folder, out) is not True:
        raise K.Stop('the PDF or the answer key was changed after the rules were started on them, or the ours step was not run')
    packets, pipeline = K.read_set(set_folder), J(FROZEN)['pipeline']
    records(packets, os.path.join(out, 'ours'), pipeline)
    if step == 'validate':
        finished(packets, out, pipeline)


def finished(packets, out, pipeline):
    got = records(packets, os.path.join(out, 'combined'), pipeline + '-llm')
    missing = sum(len(unread(r)) for _, r in got)
    if missing:
        raise K.Stop(f'{missing} pages were not answered (cost cap, service or a lost request). Start the combined step again: saved replies are not paid twice. Nothing is scored yet')
    return got


def llm_alone(path, replies):
    """What the LLM listed, before placing and joining, in the scorer's shape; and the pages whose reply cannot be read."""
    import s3_extract
    from extractor import llm_facts as F, llm_reader as L, units
    load = lambda name: J(os.path.join(path, name))
    kinds = {d['doc_id']: d.get('type') or 'unknown' for d in load('documents.json')}
    verdict = {int(k): v for k, v in load('identity.json')['verdict'].items()}
    reader, names, table, facts, failed = L.Reader(replies), s3_extract.load_names(), units.Units(), [], set()
    for page in F.sendable(load('extract_pages.json'), verdict):
        said, why = reader.read(page['page'], kinds.get(page['doc_id'], 'unknown'), page['text'])
        if why:
            failed.add(page['page'])
        kept, dropped, _ = F.facts_of('x', page, said, names, table)
        facts += [dict(kind=V.LLM_KIND.get(f.kind) or SF.FACT_KIND[f.kind], name=f.value['name'], value=f.value.get('value'), page=f.page, context=f.context, status='review')
                  for f in kept + [d['fact'] for d in dropped]]
    return facts, failed


def quotes_wrong(path):
    text = {p['page']: p['text'] for p in J(os.path.join(path, 'extract_pages.json'))}
    facts = J(os.path.join(path, 'facts.json')) + J(os.path.join(path, 'quarantine.json'))['facts']
    return sum(text.get(f['page'], '')[f['span_start']:f['span_end']] != f['source_text'] or not f['source_text'] for f in facts)


def shown_as_failed(path, record):
    """Is every unreadable page in run.json also a FAILED PAGE of the review list?"""
    import csv
    with open(os.path.join(path, 'review_queue.csv'), encoding='utf-8', newline='') as f:
        listed = {r['page'] for r in csv.DictReader(f) if r['fact_id'] == 'FAILED PAGE'}
    return set(record['llm']['failed_pages']) <= listed


def by_hand(listed, right):
    """How many of the accepted facts may be wrong at most, so that at least 95% are right."""
    return listed * (100 - ACCEPTED) // 100


def report(set_folder, out=None):
    from extractor.llm_reader import Reader
    out = K.results_folder(set_folder, out)
    problem = not_frozen()
    if problem:
        raise K.Stop(problem)
    if K.is_locked_as_now(set_folder, out) is not True:
        raise K.Stop('the PDF or the answer key was changed after the run')
    packets, pipeline = K.read_set(set_folder), J(FROZEN)['pipeline']
    ours, combined, replies = (os.path.join(out, *x) for x in (('ours',), ('combined',), ('combined', 'llm_replies')))
    before, after = records(packets, ours, pipeline), finished(packets, out, pipeline)
    if S.text_stamp(packets, ours) != S.text_stamp(packets, combined):
        raise K.Stop('the two runs did not read the same page text')
    checks = []
    for path, _ in before + after:
        name = os.path.join(path, 'validation.json')
        checks.append(J(name) if os.path.isfile(name) else {})
        if not checks[-1].get('ran'):
            raise K.Stop('the FHIR validator has not finished: run the validate step first')
    errors = [sum(c['errors'] for c in part) for part in (checks[:len(before)], checks[len(before):])]

    alone, unreadable_shown = [], True
    for (path, record), (_, gold, pages, _) in zip(after, packets):
        facts, failed = llm_alone(path, replies)
        alone.append((gold, facts, pages))
        unreadable_shown &= {str(p) for p in failed} == set(record['llm']['failed_pages']) and shown_as_failed(path, record)
    parts = [dict(gold=gold, pages=pages, rules=S.listed(folder, combined), run=path) for (folder, gold, pages, _), (path, _) in zip(packets, after)]
    a, b = S.deciding(packets, ours), S.deciding(packets, combined)
    c = (0, 0, 0)
    for gold, facts, pages in alone:
        c = S.add(c, S.decide(gold, facts, pages))
    found, precision = S.shares(b)
    vaccines = [S.deciding(packets, runs, 'immunization') for runs in (ours, combined)]
    raw = [f for path, _ in after for f in J(os.path.join(path, 'facts.json'))]
    llm_accepted = sum(f['status'] == 'accepted' and f['extraction_method'].startswith('llm:') for f in raw)
    in_bundle = 0
    for path, _ in after:
        with open(os.path.join(path, 'bundle.json'), encoding='utf-8') as f:
            in_bundle += f.read().count('language model')
    bad = sum(quotes_wrong(path) for path, _ in after)
    cost, foreign = Reader(replies).spent(), S.foreign_counts(packets, combined)
    _, listed, right = V.total(parts, V.own_accepted)
    pages_failed = sum(len(r['llm']['failed_pages']) for _, r in after)

    marks = [('S1', f'facts found by the combined version, at least {FOUND}%', f'{found:.1f}%', found >= FOUND),
             ('S2', f'precision of the combined version, at least {PRECISION}%', f'{precision:.1f}%', precision >= PRECISION),
             ('S3', 'combined against rules only, by the committed rule: better', 'better' if S.is_better(S.shares(b), S.shares(a)) else 'not better', S.is_better(S.shares(b), S.shares(a))),
             ('S4', 'vaccines right, not fewer than rules only', f'{vaccines[1][2]} against {vaccines[0][2]}', None if not vaccines[0][0] else vaccines[1][2] >= vaccines[0][2]),
             ('S5', "facts accepted from another patient's pages, 0", str(foreign[1]), foreign[1] == 0),
             ('S6', 'LLM facts accepted automatically, 0', str(llm_accepted + in_bundle), llm_accepted + in_bundle == 0),
             ('S7', 'quotes that are not at their place, 0', str(bad), bad == 0),
             ('S8', 'every unreadable page is shown as a failed page', f'{pages_failed} unreadable', unreadable_shown),
             ('S9', 'validator errors of the combined version, 0', str(errors[1]), errors[1] == 0),
             ('S10', f'cost, at most ${CAP:.2f}', f'${cost:.2f}', cost <= CAP)]
    row = lambda label, x: f'{label:34s}{x[0]:11d}{x[1]:8d}{x[2]:7d}{S.shares(x)[0]:8.1f}%{S.shares(x)[1]:10.1f}%'
    lines = [f'SECOND SEALED SET: {len(packets)} packets, {sum(len(p) for _, _, p, _ in packets)} pages, frozen version: yes, PDF and key unchanged: yes', '',
             f'{"distinct facts":34s}{"in the key":>11s}{"listed":>8s}{"right":>7s}{"found":>9s}{"precision":>11s}',
             row('rules only', a), row('COMBINED (this one decides)', b), row('LLM alone, for information', c), '']
    big = sum(S.deciding(packets, combined, k)[0] for k in R.NUMERIC)
    if 2 * big > b[0]:
        lines += [f'NOTE: labs and vital signs are {big} of the {b[0]} facts ({100 * big / b[0]:.0f}%), more than half, so they weigh most in this score.', '']
    lines += ['THE MARKS, fixed before the set was run'] + [f'{n:5s}{"NOT TESTED" if ok is None else "met" if ok else "MISSED":12s}{what}: {got}' for n, what, got, ok in marks]
    if listed:
        limit = by_hand(listed, right)
        lines += [f'S11  at least {ACCEPTED}% of the accepted facts are right. THE HAND CHECK DECIDES.',
                  f'        by the scorer: {right} of {listed} = {100 * right / listed:.1f}%',
                  (f'        look at the other {listed - right} on their pages: scripts\\sealed.cmd wrong "<folder>" small' if listed > right else '        none is left to look at: met'),
                  f'        S11 is met if at most {limit} of the {listed} are really wrong. Tell Claude how many are.'] [:4 if listed > right else 3]
    else:
        lines += ['S11  NOT TESTED: no fact was accepted']
    missed = [n for n, _, _, ok in marks if ok is False]
    lines += ['', f'S1 to S10: {"no mark missed" if not missed else "MISSED: " + ", ".join(missed) + ". The LLM reader stays experimental"}', '', 'BY KIND (decides nothing)']
    for kind in R.KINDS:
        lines += [kind, row('   rules only', S.deciding(packets, ours, kind)), row('   combined', S.deciding(packets, combined, kind))]
    lines += ['', f'validator errors, rules only: {errors[0]}. Facts listed from another patient\'s pages: rules only {S.foreign_counts(packets, ours)[0]}, combined {foreign[0]}.']
    text = '\n'.join(lines)
    with open(os.path.join(out, 'result.txt'), 'w', encoding='utf-8') as f:
        f.write(text + '\n')
    return text


def wrong(set_folder, out=None):
    out = K.results_folder(set_folder, out)
    if not V.on_own_screen():
        raise K.Stop('this step shows names from the set, so it runs only in your own window: not into a file, and not inside Claude')
    if not os.path.isfile(os.path.join(out, 'result.txt')):
        raise K.Stop('run the score step first')
    runs = os.path.join(out, 'combined')
    return '\n'.join(V.wrong_lines([dict(gold=gold, pages=pages, rules=S.listed(folder, runs), run=SF.run_folder(folder, runs)) for folder, gold, pages, _ in K.read_set(set_folder)]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=['freeze', 'ready', 'score', 'wrong'])
    ap.add_argument('--set')
    ap.add_argument('--out')
    ap.add_argument('--step', choices=['ours', 'combined', 'validate'])
    a = ap.parse_args()
    if a.what == 'freeze':
        return freeze()
    if not a.set or a.what == 'ready' and not a.step:
        raise K.Stop('give --set (and --step for ready)')
    if a.what == 'ready':
        return ready(a.set, a.step, a.out)
    print(report(a.set, a.out) if a.what == 'score' else wrong(a.set, a.out))


if __name__ == '__main__':
    try:
        main()
    except (K.Stop, SF.Stop) as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
