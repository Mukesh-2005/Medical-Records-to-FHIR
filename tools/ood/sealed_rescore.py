"""The ONE sealed re-score with the fixed answer key (docs/gold_builder_design.md). The OWNER runs this; Claude never does and never opens
the sealed folder. Scoring tools only: no pipeline, no validator, no seed, nothing is extracted again.

    scripts\\run_sealed_rescore.cmd          (or: .venv\\Scripts\\python.exe tools\\ood\\sealed_rescore.py)

It reads the answer keys, the pool and the pipeline outputs that the sealed score of 2026-12-15 left in the sealed_test folder named in
paths.json (<sealed_test>\\packets, <sealed_test>\\pool, <sealed_test>\\runs_28). It writes only gold_facts_v2.json beside each answer key and
sealed_rescore.txt in the runs folder. Everything it prints is counts: no page text, no fact names.

How the OLD key is the one the original sealed score used:
  - the stored file gold_facts.json in every sealed packet folder IS that key (written by add_gold.py on 2026-12-15, never overwritten since:
    add_gold.py refuses to write that name when it exists). It is the key the old score is run against here.
  - cross-check: tools/ood/gold_build_v1.py is the old builder kept byte for byte (sha256 below; it is gold_build.py as committed in 73d7b28 on
    2026-12-12, before the sealed score, and in 59f6968). It rebuilds every packet's key in memory and the result must equal the stored file. On
    the dev packets it rebuilds all 6 stored keys exactly.
Steps (it stops with a message at the first one that fails; nothing later runs):
  1. src/ and tools/ have no uncommitted changes; the frozen builder file is unchanged.
  2. every sealed packet has its answer key (with pool_doc), the stored old key and the pipeline output of the sealed score.
  3. the frozen old builder rebuilds the stored old keys exactly.
  4. tools/ood/score_facts.py with the OLD key on the existing outputs must repeat the recorded sealed figures: found 53.0% (all kinds) and
     precision 73.6% (1,346 of 1,828). If not, it stops: the new key is not scored.
  5. the new key is built (tools/ood/gold_build.py) into gold_facts_v2.json beside the old one (an existing v2 file must equal a fresh build).
  6. score_facts.py again with --gold gold_facts_v2.json on the same outputs. Both tables are printed.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(1, HERE)
import paths

SEALED = paths.get('sealed_test')
FROZEN_SHA = 'df04b74a6ab7dd8d1f192ecbb2efce66df704c7e5e09382a5c91c2c8306a32e2'      # gold_build_v1.py with line ends normalised to LF
OLD, NEW = 'gold_facts.json', 'gold_facts_v2.json'
RECORDED = ('53.0%', '73.6%')                                                            # sealed, all kinds: found, precision (FAILURES I93)


class Stop(Exception):
    """An error whose message is safe to print (no seed, page text or names)."""


def under_sealed(path):
    p = os.path.abspath(path).lower().rstrip('\\')
    return p == SEALED.lower() or p.startswith(SEALED.lower() + '\\')


class Tee:
    def __init__(self, path):
        self.file = open(path, 'a', encoding='utf-8')

    def say(self, text=''):
        print(text, flush=True)
        self.file.write(text + '\n')
        self.file.flush()


def headline(text):
    """(found share, precision share, precision counts) of the 'all kinds' lines of score_facts' table, as printed."""
    found = re.search(r'^all kinds\s+\d+\s+([\d.]+%)', text, re.M)
    prec = re.search(r'^precision, all kinds.*?: (\d+)/(\d+) = ([\d.]+%)', text, re.M)
    if not found or not prec:
        raise Stop('the extraction score did not print its all-kinds lines')
    return found.group(1), prec.group(3), f'{int(prec.group(1)):,} of {int(prec.group(2)):,}'


def frozen_ok():
    path = os.path.join(HERE, 'gold_build_v1.py')
    return hashlib.sha256(open(path, 'rb').read().replace(b'\r\n', b'\n')).hexdigest() == FROZEN_SHA


def score(tee, label, packets, runs, gold):
    tee.say(f'--- {label}')
    env = {k: v for k, v in os.environ.items() if k != 'OOD_SEED'}
    env['PYTHONIOENCODING'] = 'utf-8'
    args = [sys.executable, os.path.join(HERE, 'score_facts.py'), '--packets', packets, '--facts', runs]
    if gold != OLD:
        args += ['--gold', gold]
    p = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    for line in p.stdout.splitlines():
        tee.say(line)
    if p.returncode:
        raise Stop(f'the extraction score stopped: {p.stderr.strip()[-200:]}')
    return headline(p.stdout)


def rescore(packets, pool, raw, runs, out, expect=RECORDED, tee=None):
    """The steps above on any packets folder. Returns ((found, precision) with the old key, the same with the new key)."""
    import gold_build as NEW_BUILDER
    import gold_build_v1 as OLD_BUILDER
    import score_facts as SF
    tee = tee or Tee(out)
    if not frozen_ok():
        raise Stop('tools/ood/gold_build_v1.py (the old builder) is not the file that was frozen')
    folders = sorted(d for d in glob.glob(os.path.join(packets, 'packet_*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if not folders:
        raise Stop('no packets with an answer key were found')
    keys = {}
    for d in folders:
        key = json.load(open(os.path.join(d, 'answer_key.json'), encoding='utf-8'))
        if not os.path.isfile(os.path.join(d, OLD)):
            raise Stop(f'a packet has no stored old key ({OLD})')
        if any('pool_doc' not in doc for doc in key['documents']):
            raise Stop('an answer key has no pool_doc (the sealed score links it; nothing is changed here)')
        try:
            SF.run_folder(d, runs)
        except SF.Stop as e:
            raise Stop(str(e))
        keys[d] = key
    tee.say(f'{len(folders)} packets; old key = the stored {OLD}; new key = {NEW}')
    caches, same = {}, 0
    for d in folders:
        stored_bytes = open(os.path.join(d, OLD), 'rb').read()
        rebuilt = OLD_BUILDER.build_packet_gold(keys[d], pool, raw, caches)
        if json.loads(json.dumps(rebuilt)) != json.loads(stored_bytes.decode('utf-8')):
            raise Stop(f'the frozen old builder does not rebuild the stored old key of {os.path.basename(d)}; nothing was scored')
        same += 1
    tee.say(f'old key check: the frozen old builder rebuilds the stored old key exactly for {same} of {len(folders)} packets')
    old = score(tee, f'extraction score, OLD key ({OLD}), the existing outputs', packets, runs, OLD)
    tee.say(f'old key headline: found {old[0]}, precision {old[1]} ({old[2]}); recorded: found {expect[0]}, precision {expect[1]}')
    if (old[0], old[1]) != tuple(expect):
        raise Stop('the old key does not repeat the recorded figures; the new key was not scored')
    caches, built = {}, 0
    for d in folders:
        fresh = NEW_BUILDER.build_packet_gold(keys[d], pool, raw, caches)
        path = os.path.join(d, NEW)
        if os.path.exists(path):
            if json.loads(json.dumps(fresh)) != json.load(open(path, encoding='utf-8')):
                raise Stop(f'{NEW} of {os.path.basename(d)} exists and differs from a fresh build; nothing was changed')
        else:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(fresh, f, indent=1)
            built += 1
    tee.say(f'new key: {built} written, {len(folders) - built} already there and equal to a fresh build')
    new = score(tee, f'extraction score, NEW key ({NEW}), the same outputs', packets, runs, NEW)
    tee.say(f'new key headline: found {new[0]}, precision {new[1]} ({new[2]})')
    tee.say(f'--- summary (fixed key, not blind): all kinds, found / precision: old key {old[0]} / {old[1]}, new key {new[0]} / {new[1]}')
    return old, new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', default=SEALED + '\\packets')
    ap.add_argument('--pool', default=SEALED + '\\pool')
    ap.add_argument('--raw', default=paths.get('external_raw'))
    ap.add_argument('--runs', default=SEALED + '\\runs_28')
    a = ap.parse_args()
    for name in ('packets', 'pool', 'runs'):
        if not under_sealed(getattr(a, name)):
            raise Stop(f'--{name} must be under the sealed_test folder named in paths.json')
    git = lambda *x: subprocess.run(['git', '-C', ROOT, *x], capture_output=True, text=True).stdout.strip()
    if git('status', '--porcelain', '--', 'src', 'tools'):
        raise Stop('src/ or tools/ has uncommitted changes; the committed code is not what would run')
    tee = Tee(os.path.join(a.runs, 'sealed_rescore.txt'))
    tee.say(f'code {git("log", "-1", "--format=%h", "--", "src", "tools")}; no pipeline, validator or seed is used')
    rescore(a.packets, a.pool, a.raw, a.runs, None, RECORDED, tee)
    tee.say(f'--- done. This text is also in {os.path.join(a.runs, "sealed_rescore.txt")}')


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so no file name or page text is printed)')
