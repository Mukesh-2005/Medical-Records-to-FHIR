"""Phase 2 gate: the ONE sealed score (Step 2.8). The OWNER runs this; Claude never does and never opens the sealed folder.

    python tools/ood/sealed_score.py [--packets <sealed_test>\\packets] [--pool <sealed_test>\\pool] [--raw <external_raw>]
                                     [--out <sealed_test>\\runs_28]   (the folders are named in paths.json) [--source_b-only 1]

What it does, in order (every output stays under the sealed_test folder; counts only, no page text, no names):
  0. refuses to run if the code in src/ or tools/ has uncommitted changes (the code hash is the one that was frozen) or free memory is low;
  1. ASKS you to type the sealed seed (hidden while typing). The seed is kept only in this program's memory and in the environment of the
     programs it starts (OOD_SEED); it is never written to a file, printed, logged or put on a command line;
  2. tools/ood/link_pool.py   (adds pool_doc to the sealed answer keys; stops without changing anything if a rebuilt key differs);
  3. tools/ood/add_gold.py    (writes gold_facts.json next to each answer key);
  4. src/run.py on every packet, one at a time, through tools/guarded_run.py (stops below 1.5 GB free; run again to go on);
  5. src/run.py --validate-only on the output folder (the official validator; needs about 3 GB free);
  6. tools/ood/score.py       (Stage 1: boundaries, page types, wrong patient, duplicates; the same scorer as the Phase 1 sealed score);
  7. tools/ood/score_facts.py (extraction against the gold table, from the pipeline's own output).
Everything printed is also written to <out>\\sealed_score_2.8.txt. No pass or fail line is set for it (owner, 2026-12-15): it is reported
beside the Phase 1 sealed numbers and the dev numbers.
"""
import argparse
import getpass
import glob
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'src'))
import paths

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SEALED = paths.get('sealed_test')
MIN_FREE_MB = 1536


class Stop(Exception):
    """An error whose message is safe to print (it never holds the seed or any page text)."""


def under_sealed(path):
    return os.path.abspath(path).lower().rstrip('\\') == SEALED or os.path.abspath(path).lower().startswith(SEALED + '\\')


class Tee:
    def __init__(self, path):
        self.file = open(path, 'a', encoding='utf-8')

    def say(self, text=''):
        print(text, flush=True)
        self.file.write(text + '\n')
        self.file.flush()


def run(tee, label, args, env):
    """One program, its output shown and kept. Returns its exit code."""
    tee.say(f'--- {label}')
    p = subprocess.Popen([sys.executable, *args], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    for line in p.stdout:
        tee.say(line.rstrip())
    return p.wait()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', default=SEALED + '\\packets')
    ap.add_argument('--pool', default=SEALED + '\\pool')
    ap.add_argument('--raw', default=paths.get('external_raw'))
    ap.add_argument('--out', default=SEALED + '\\runs_28')
    ap.add_argument('--source_b-only', type=int, default=1)
    a = ap.parse_args()
    for name in ('packets', 'pool', 'out'):
        if not under_sealed(getattr(a, name)):
            raise Stop(f'--{name} must be under the sealed_test folder named in paths.json')
    os.makedirs(a.out, exist_ok=True)
    tmp = os.path.join(a.out, 'tmp')
    os.makedirs(tmp, exist_ok=True)
    tee = Tee(os.path.join(a.out, 'sealed_score_2.8.txt'))

    git = lambda *x: subprocess.run(['git', '-C', ROOT, *x], capture_output=True, text=True).stdout.strip()
    dirty = git('status', '--porcelain', '--', 'src', 'tools')
    if dirty:
        raise Stop('src/ or tools/ has uncommitted changes; the frozen code hash is not what would run')
    code = git('log', '-1', '--format=%h', '--', 'src', 'tools')                  # the last commit that touched the code that runs
    tee.say(f'code {code} (the Phase 2 freeze); sealed packets: {len(glob.glob(os.path.join(a.packets, "packet_*", "packet.pdf")))}')
    if not glob.glob(os.path.join(a.packets, 'packet_*', 'answer_key.json')):
        raise Stop('no sealed packets with an answer key were found in --packets')

    seed = getpass.getpass('Type the sealed seed (nothing shows while you type; it is never saved or printed): ').strip()
    if not seed.lstrip('-').isdigit():
        raise Stop('the seed must be a whole number')
    env = dict(os.environ, OOD_SEED=seed, TEMP=tmp, TMP=tmp, TMPDIR=tmp, PYTHONIOENCODING='utf-8')
    del seed
    clean = {k: v for k, v in env.items() if k != 'OOD_SEED'}                 # every program but the pool builder runs without the seed

    packets = sorted(glob.glob(os.path.join(a.packets, 'packet_*')))
    n_patient = len(packets) - a.source_b_only
    steps = [('link_pool', [os.path.join('tools', 'ood', 'link_pool.py'), '--packets', a.packets, '--pool', a.pool, '--n', str(n_patient),
                            '--source_b-only', str(a.source_b_only)], env),
             ('add_gold', [os.path.join('tools', 'ood', 'add_gold.py'), '--packets', a.packets, '--pool', a.pool, '--raw', a.raw], clean)]
    for label, args, e in steps:
        if run(tee, label, args, e):
            raise Stop(f'{label} stopped; nothing further was run (the message above says why)')
    guarded = [os.path.join('tools', 'guarded_run.py'), '--report', os.path.join(a.out, 'report.json'), '--min-free-mb', str(MIN_FREE_MB)]
    guarded += [f'{os.path.basename(p)}::src/run.py::{os.path.join(p, "packet.pdf")}::--out::{a.out}::--resume::--no-validate' for p in packets]
    if run(tee, 'pipeline, one packet at a time', guarded, clean):
        tee.say('A step stopped (often low free memory): close other programs and run this command again; finished packets are skipped. '
                'You will be asked for the seed again; link_pool and add_gold are safe to run twice.')
        raise Stop('the pipeline did not finish')
    check = [os.path.join('tools', 'guarded_run.py'), '--report', os.path.join(a.out, 'validate_report.json'), '--min-free-mb', str(MIN_FREE_MB),
             f'validate::src/run.py::--validate-only::{a.out}']
    if run(tee, 'official FHIR validator', check, clean):
        tee.say('The validator did not finish (usually low free memory). The scores below are still run. To validate later, close programs and run: '
                f'.venv\\Scripts\\python.exe tools\\guarded_run.py --report {os.path.join(a.out, "validate_report.json")} --min-free-mb {MIN_FREE_MB} '
                f'validate::src/run.py::--validate-only::{a.out}')
    for label, args in (('Stage 1 score (tools/ood/score.py)', [os.path.join('tools', 'ood', 'score.py'), '--packets', a.packets]),
                        ('extraction score (tools/ood/score_facts.py)', [os.path.join('tools', 'ood', 'score_facts.py'), '--packets', a.packets, '--facts', a.out])):
        run(tee, label, args, clean)
    tee.say(f'--- done. code {code}. This text is also in {os.path.join(a.out, "sealed_score_2.8.txt")}')


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
