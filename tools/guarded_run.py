"""Run packets ONE at a time, each in its own process, watching the free memory of the computer.

    .venv\\Scripts\\python.exe tools\\guarded_run.py --report R.json --min-free-mb 1536 STEP [STEP ...]

A STEP is  label::argument::argument...  : the arguments of one Python program (for example src/run.py of one packet with --resume).
The steps run in the order given. For each, the seconds, the peak memory of the program and everything it starts, and the lowest free
memory are written to the report after the step. When free memory is below the limit, before or during a step, the program started here
(and only it) is stopped, the report says where, and nothing further is run. Run the same command again to go on: with --resume the
finished packets are skipped. The report keeps the measurements of earlier attempts.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MB = 1024 * 1024


def free_mb():
    return psutil.virtual_memory().available // MB


def tree(process):
    try:
        return [process] + process.children(recursive=True)
    except psutil.Error:
        return []


def stop(process):
    for p in reversed(tree(process)):
        try:
            p.kill()
        except psutil.Error:
            pass


def run_step(args, log, limit):
    """-> dict(seconds, peak_mb, lowest_free_mb, exit, stopped)."""
    started, peak, lowest = time.time(), 0, free_mb()
    if lowest < limit:
        return dict(seconds=0, peak_mb=0, lowest_free_mb=lowest, exit=None, stopped=True)
    with open(log, 'a', encoding='utf-8') as out:
        process = psutil.Popen([sys.executable, *args], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        stopped = False
        while process.poll() is None:
            used = 0
            for p in tree(process):
                try:
                    used += p.memory_info().rss
                except psutil.Error:
                    pass
            peak, lowest = max(peak, used // MB), min(lowest, free_mb())
            if lowest < limit:
                stop(process)
                stopped = True
                break
            time.sleep(0.5)
        process.wait()
    return dict(seconds=round(time.time() - started), peak_mb=peak, lowest_free_mb=lowest, exit=process.returncode, stopped=stopped)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--report', required=True)
    ap.add_argument('--min-free-mb', type=int, default=1536)
    ap.add_argument('--steps-file', help='a text file with one STEP per line (used instead of STEPs on the command line)')
    ap.add_argument('steps', nargs='*')
    a = ap.parse_args()
    if a.steps_file:
        with open(a.steps_file, encoding='utf-8') as f:
            a.steps = [line.strip() for line in f if line.strip()]
    if not a.steps:
        ap.error('no steps given')
    done, before = [], []
    if os.path.exists(a.report):                          # keep what earlier attempts measured
        with open(a.report, encoding='utf-8') as f:
            before = json.load(f)['steps']
    for n, step in enumerate(a.steps, 1):
        label, *args = step.split('::')
        result = dict(label=label, **run_step(args, a.report + '.log', a.min_free_mb))
        done.append(result)
        with open(a.report, 'w', encoding='utf-8') as f:
            json.dump(dict(min_free_mb=a.min_free_mb, steps_given=len(a.steps), steps=before + done), f, indent=1)
        print(f"{n}/{len(a.steps)} {label}: {result['seconds']}s, peak {result['peak_mb']} MB, lowest free {result['lowest_free_mb']} MB, exit {result['exit']}", flush=True)
        if result['stopped']:
            print(f"STOPPED: free memory below {a.min_free_mb} MB at step {n} of {len(a.steps)} ({label}); {n - 1} finished", flush=True)
            return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
