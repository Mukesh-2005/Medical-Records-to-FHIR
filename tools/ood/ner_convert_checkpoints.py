"""Free-sentence comparison, candidate B setup: re-save the legacy-format Stanza checkpoints in the current torch format. Runs in data/envs\\ner_compare.

Stanza 1.15 loads its model files with torch.load(weights_only=True); the current torch refuses a checkpoint written in the pre-1.6 (non-zip) format. For each .pt file of the environment's model folder: try the
safe load; when torch refuses it, load it ONCE with weights_only=False (the file comes from the official stanfordnlp repository on Hugging Face, downloaded over https by stanza itself, and is the file stanza
would load anyway), save the same object in the current format beside it, keep the original as <name>.legacy, and put the new file in its place. Prints counts only.

    data/envs\\ner_compare\\Scripts\\python.exe tools/ood/ner_convert_checkpoints.py <model folder>"""
import os
import sys

import torch


def main(folder):
    done = skipped = failed = 0
    for root, _, files in os.walk(folder):
        for name in files:
            if not name.endswith('.pt'):
                continue
            path = os.path.join(root, name)
            try:
                torch.load(path, map_location='cpu', weights_only=True)
                skipped += 1
                continue
            except Exception:
                pass
            try:
                obj = torch.load(path, map_location='cpu', weights_only=False)
                tmp = path + '.new'
                torch.save(obj, tmp)
                torch.load(tmp, map_location='cpu', weights_only=True)              # the new file must pass the safe load
                os.replace(path, path + '.legacy')
                os.replace(tmp, path)
                done += 1
            except Exception as e:
                failed += 1
                print('FAILED', os.path.relpath(path, folder), type(e).__name__, str(e)[:120])
    print(f'converted {done}, already loadable {skipped}, failed {failed}')


if __name__ == '__main__':
    main(sys.argv[1])
