"""I139: make a copy of a finished run folder whose context marks (and the medspaCy section lists in extract_pages.json) come from a re-marking (tools/ood/context_runs.py
--rerun), so that tools/replay_post.py can run everything after Stage 3 on them. No OCR, nothing else changes. COUNTS ONLY.

    python tools/ood/remark_run.py <run folder> <re-marked folder> <new folder> [<set> ...]
<re-marked folder> holds <set>/<packet fingerprint>/{facts.json, extract_pages.json}; facts are matched by (page, span_start, span_end, kind); a fact with no match keeps its mark."""
import json
import os
import shutil
import sys


def J(p):
    return json.load(open(p, encoding='utf-8'))


def main(run, marked, out, kinds):
    changed = total = 0
    for kind in kinds:
        for fp in sorted(os.listdir(os.path.join(run, kind))):
            src, new, rem = (os.path.join(x, kind, fp) for x in (run, out, marked))
            if not os.path.isdir(src):
                continue
            shutil.copytree(src, new, dirs_exist_ok=True)
            by = {(r['page'], r['span_start'], r['span_end'], r['kind']): r['context'] for r in J(os.path.join(rem, 'facts.json'))}
            for name, pick in (('facts.json', lambda d: d), ('quarantine.json', lambda d: d['facts'])):
                data = J(os.path.join(new, name))
                for r in pick(data):
                    total += 1
                    c = by.get((r['page'], r['span_start'], r['span_end'], r['kind']))
                    if c and c != r['context']:
                        r['context'] = c
                        changed += 1
                json.dump(data, open(os.path.join(new, name), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            shutil.copyfile(os.path.join(rem, 'extract_pages.json'), os.path.join(new, 'extract_pages.json'))
    print(f'facts looked at: {total}; context marks changed: {changed}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:] or ['dev', 'own_clean', 'spliced', 'fax', 'whit'])
