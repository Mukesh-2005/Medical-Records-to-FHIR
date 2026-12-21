"""Phase 2 Step 2.4: add `pool_doc` (which pool document each packet document and page came from) to existing answer keys.

    python tools/ood/link_pool.py --packets <packets folder> --pool <pool folder> --seed <n> --n <patient packets> [--source_b-only 1]

The packets are NOT rebuilt or changed. The builder is run again with the same seed in a temporary folder next to the packets
folder, and only if every rebuilt key equals the existing key (apart from the new field) is `pool_doc` copied into the existing
keys. If any key differs, nothing is written. Prints counts only. Safe to run twice.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


class Stop(Exception):
    """An error whose message is safe to print."""


def strip_link(key):
    key = json.loads(json.dumps(key))
    for e in key['pages'] + key['documents']:
        e.pop('pool_doc', None)
    return key


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--pool', required=True)
    ap.add_argument('--seed', type=int, default=None, help='or the environment variable OOD_SEED (the builder then reads it too; it is never on a command line)')
    ap.add_argument('--n', type=int, required=True)
    ap.add_argument('--source_b-only', type=int, default=1)
    a = ap.parse_args()

    folders = sorted(d for d in glob.glob(os.path.join(a.packets, 'packet_*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    if len(folders) != a.n + a.source_b_only:
        raise Stop(f'found {len(folders)} packets, expected {a.n + a.source_b_only}')
    with tempfile.TemporaryDirectory(prefix='link_work_', dir=os.path.dirname(os.path.abspath(a.packets))) as temp:
        out = os.path.join(temp, 'rebuilt')
        seed = ['--seed', str(a.seed)] if a.seed is not None else []                  # without --seed the builder reads OOD_SEED from the environment
        run = subprocess.run([sys.executable, os.path.join(HERE, 'assemble_packets.py'), '--pool', a.pool, *seed, '--out', out,
                              '--n', str(a.n), '--source_b-only', str(a.source_b_only)], capture_output=True, text=True)
        if run.returncode:
            raise Stop('the packet builder failed on the rebuild; nothing was changed')
        keys = {}
        for folder in folders:
            name = os.path.basename(folder)
            old = json.load(open(os.path.join(folder, 'answer_key.json'), encoding='utf-8'))
            new = json.load(open(os.path.join(out, name, 'answer_key.json'), encoding='utf-8'))
            if strip_link(old) != strip_link(new):
                raise Stop(f'the rebuilt answer key of one packet differs from the existing one ({sum(1 for _ in keys)} checked before it); nothing was changed')
            keys[folder] = new
    for folder, new in keys.items():
        with open(os.path.join(folder, 'answer_key.json'), 'w', encoding='utf-8') as f:
            json.dump(new, f, indent=1)
    print(f'{len(keys)} answer keys now carry pool_doc (rebuilt keys were identical to the existing ones)')


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
