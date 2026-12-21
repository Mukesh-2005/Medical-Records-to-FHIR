"""Write the step list of a full rerun (one step per packet) into <runs>/<name>/steps.txt, every folder taken from paths.json.
    python tools/make_steps.py pipeline_runs_32
Sets: dev, own_clean, spliced, the regression chart, and the fax versions of the own clean bundles (for the copy count; not validated).
The whit step is left out when its file is missing."""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import paths


def main(name):
    out = paths.get('runs', name)
    os.makedirs(out, exist_ok=True)
    steps = []
    for label, folder, sub in (('dev', paths.get('dev_ood', 'packets'), 'dev'), ('own', paths.get('own_packets', 'own_clean'), 'own_clean'),
                               ('spliced', paths.get('own_packets', 'own_spliced'), 'spliced')):
        for pdf in sorted(glob.glob(os.path.join(folder, 'packet_*', 'packet.pdf'))):
            n = os.path.basename(os.path.dirname(pdf))
            steps.append(f'{label}_{n}::src/run.py::{pdf}::--out::{os.path.join(out, sub)}::--resume::--no-validate')
    if os.path.isfile(paths.get('regression_pdf')):
        steps.append(f'regression_chart::src/run.py::{paths.get("regression_pdf")}::--out::{os.path.join(out, "whit")}::--resume::--no-validate')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for key in sorted(glob.glob(os.path.join(paths.get('own_packets', 'own_clean'), 'packet_*', 'answer_key.json'))):
        with open(key, encoding='utf-8') as f:
            pdf = os.path.join(root, 'bundles', 'mixed', json.load(f)['source_bundle'] + '.fax.pdf')
        if os.path.isfile(pdf):
            n = os.path.basename(os.path.dirname(key))
            steps.append(f'fax_{n}::src/run.py::{pdf}::--out::{os.path.join(out, "fax")}::--resume::--no-validate')
    with open(os.path.join(out, 'steps.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(steps) + '\n')
    print(len(steps), 'steps written to', os.path.join(out, 'steps.txt'))


if __name__ == '__main__':
    main(sys.argv[1])
