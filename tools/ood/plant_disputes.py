"""Phase 3 item 1, mark C5: planted disputes, built from SAVED page text (no PDF, no OCR). COUNTS ONLY; no page text is printed.

    python tools/ood/plant_disputes.py <run folder of own_clean> <new folder>

For each packet of the own clean set, two copies are made under <new folder> (kinds `sex` and `dob`; the other files of the run are copied as they are):
  sex  one sex value on one page that is not quarantined is changed to the other sex, keeping the length of the text (so no fact span moves);
  dob  one birth date on one ok page (not the first one) is changed (the last two digits of its year), keeping the length of the text.
Then replay them: tools/replay_post.py <new folder> <replayed folder> --set sex dob, and score with  plant_disputes.py --score <replayed folder> <new folder> .
A packet with no suitable page (a sex or a birth date printed on only one page) is skipped and counted."""
import argparse
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import identity as I
import name_modes as M

COPY = ('run.json', 'pages.json', 'documents.json', 'content.json', 'facts.json', 'quarantine.json', 'rejected_facts.json', 'ocr_pages.json')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def other_sex(value):
    """The same number of characters, read as the other sex (or as X)."""
    if value.lower() == 'female':
        return ('MALE' if value.isupper() else 'Male') + '  '
    if value.lower() == 'male':
        return 'F' + ' ' * (len(value) - 1)
    return {'M': 'F', 'F': 'M'}.get(value, 'X' + ' ' * (len(value) - 1))


def change_sex(lines, i):
    """Line i with its sex value changed (same length), or None."""
    for pattern in (I.SEX_AFTER_LABEL, I.SEX_AFTER_AGE, I.SEX_BEFORE_AGE):
        for m in pattern.finditer(lines[i]):
            value = m.group(1)
            if I._sex_value(value):
                new = lines[i][:m.start(1)] + other_sex(value) + lines[i][m.end(1):]
                return new if I.read_sexes([new], 0) and I.read_sexes([new], 0) != I.read_sexes([lines[i]], 0) else None
    return None


def change_dob(lines, i):
    """Line i with the first four-digit year after a birth label changed in its last two digits (same length), or None."""
    for m in I.BIRTH.finditer(lines[i]):
        y = re.search(r'(?<!\d)(?:19|20)(\d)(\d)(?!\d)', lines[i][m.end():])
        if y:
            a, b = (int(y.group(1)) + 1) % 10, (int(y.group(2)) + 3) % 10
            at = m.end() + y.start()
            return lines[i][:at + 2] + str(a) + str(b) + lines[i][at + 4:]
    return None


def plant(rows, res, kind):
    """(page, new text) or None. The LAST suitable page is changed, never the only page that prints the field."""
    pages = sorted(pg for pg, v in res['verdict'].items() if v == 'ok' and (res['sexes'].get(pg) if kind == 'sex' else res['births'].get(pg)))
    if len(pages) < 2:
        return None
    text = {r['page']: r['text'] for r in rows}
    for pg in reversed(pages):
        lines = text[pg].split('\n')
        for i in range(len(lines)):
            new = (change_sex if kind == 'sex' else change_dob)(lines, i)
            if new is not None:
                return pg, '\n'.join(lines[:i] + [new] + lines[i + 1:])
    return None


def build(old, out):
    count = {}
    for name in sorted(os.listdir(old)):
        run = os.path.join(old, name)
        if not os.path.isfile(os.path.join(run, 'extract_pages.json')):
            continue
        rows = M.rows_of(run)
        res = I.analyse(rows)
        for kind in ('sex', 'dob'):
            got = plant(rows, res, kind)
            if got is None:
                count[kind + ': skipped, no suitable page'] = count.get(kind + ': skipped, no suitable page', 0) + 1
                continue
            dest = os.path.join(out, kind, name)
            os.makedirs(dest, exist_ok=True)
            for f in COPY:
                if os.path.exists(os.path.join(run, f)):
                    shutil.copyfile(os.path.join(run, f), os.path.join(dest, f))
            pages = load(os.path.join(run, 'extract_pages.json'))
            for p in pages:
                if p['page'] == got[0]:
                    assert len(p['text']) == len(got[1])
                    p['text'] = got[1]
            with open(os.path.join(dest, 'extract_pages.json'), 'w', encoding='utf-8') as f:
                json.dump(pages, f)
            with open(os.path.join(dest, 'planted.json'), 'w', encoding='utf-8') as f:
                json.dump(dict(kind=kind, page=got[0]), f)
            count[kind + ': planted'] = count.get(kind + ': planted', 0) + 1
    return count


def patient(bundle):
    return next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Patient')


def score(new, planted):
    C = {}
    add = lambda k, n=1: C.__setitem__(k, C.get(k, 0) + n)
    for kind, field, issue in (('sex', 'gender', 'sex'), ('dob', 'birthDate', 'birth date')):
        folder = os.path.join(new, kind)
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            run = os.path.join(folder, name)
            pg = load(os.path.join(planted, kind, name, 'planted.json'))['page']
            verdict = load(os.path.join(run, 'identity.json'))['verdict'][str(pg)]
            review = load(os.path.join(run, 'review_bundle.json'))
            accepted = load(os.path.join(run, 'bundle.json'))
            rows = [r for r in csv_rows(os.path.join(run, 'conflicts.csv')) if r['type'] == issue]
            issues = [e for e in review['entry'] if e['resource']['resourceType'] == 'DetectedIssue' and e['resource']['code']['text'].endswith(': ' + issue)]
            add(f'{kind}: packets planted')
            add(f'{kind}: field NOT written in either bundle', field not in patient(accepted) and field not in patient(review))
            add(f'{kind}: a conflict row for it', bool(rows))
            add(f'{kind}: a DetectedIssue for it in the review bundle', bool(issues))
            add(f'{kind}: the planted page is {verdict}')
    for k in sorted(C):
        print(f'{k}: {C[k]}')


def csv_rows(path):
    import csv
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder')
    ap.add_argument('new', nargs='?')
    ap.add_argument('--score', action='store_true')
    a = ap.parse_args()
    if a.score:
        score(a.folder, a.new)
    else:
        for k, v in sorted(build(a.folder, a.new).items()):
            print(f'{k}: {v}')
