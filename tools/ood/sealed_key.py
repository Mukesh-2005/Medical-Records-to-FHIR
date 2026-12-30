"""The owner's answer key of a sealed set: empty forms, joining the parts into packet.pdf, and the FORMAT check. The OWNER runs this on the
sealed set; Claude never does (Claude tests it on invented sets only). docs/sealed_set_guide.md

    python tools/ood/sealed_key.py new   --set <folder>     # makes <folder>/packet_01 with a parts folder and two empty forms
    python tools/ood/sealed_key.py join  --set <folder>     # parts/*.pdf in name order -> packet.pdf; a part named ..._scan.pdf becomes pictures
    python tools/ood/sealed_key.py check --set <folder>     # format mistakes only

A mistake is printed as file, row number, column and the kind of mistake. No name, value or page text is ever printed."""
import argparse
import csv
import glob
import hashlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'src')]
import fact_rules as R
import paths
from records import inside

FACT_COLUMNS = ['kind', 'name', 'value', 'unit', 'date', 'page', 'other_names', 'negated', 'family']
PAGE_COLUMNS = ['page', 'document_type', 'patient', 'scanned', 'ruled_table', 'sentences']
KINDS = {'condition': 'condition', 'medication': 'medication', 'allergy': 'allergy', 'procedure': 'procedure', 'immunization': 'immunization',
         'lab': 'lab_result', 'vital': 'vital_sign'}
NEEDS = {'pages': 30, 'document types': 4, 'distinct facts': 150, 'scanned pages': 2, 'pages with a ruled table': 2,
         'pages with notes in sentences': 2, "pages of another patient's document": 1}


# A name that itself says "no" or "family": the LLM has no other way to mark such a fact. Used the same way for both methods and for the key.
_REL = (r"(?:(?:maternal|paternal|biological|half|older|younger)[\s-]+)*(?:mother|father|mom|dad|parents?|brothers?|sisters?|siblings?|sons?|daughters?|"
        r"grand(?:mother|father|parent)s?|aunts?|uncles?|cousins?|relatives?|family)")
_FH = r'(?:family\s+(?:medical\s+)?(?:history|hx)|fhx|fh(?=\s*(?::|of\b)))'
SAYS = {'negated': (re.compile(r'^\s*(?:no\s+(?:evidence|signs?|history|hx)\s+of|no|denies|denied|negative\s+for|without|absence\s+of)\s+(?=\w)', re.I),
                    re.compile(r'\s*[-:,(]\s*(?:denied|denies|absent|none|negative|ruled\s+out)\s*\)?\s*$', re.I)),
        'family': (re.compile(rf"^\s*(?:{_FH}\s*(?:of\b|for\b|[:,(-])?|{_REL}(?:'s\b|\s*[:,(-]|\s+(?:has|had|have|with|died\s+(?:of|from))\b))\s*(?:(?:a\s+)?(?:history|hx)\s+of\s+)?(?=\w)", re.I),
                   re.compile(rf"\s*(?:[-:,(]|\bin\b)\s*(?:(?:his|her|the|patient's)\s+)?(?:{_FH}|{_REL}(?:\s*(?:,|/|&|\band\b)\s*{_REL})*)\s*\)?\s*$", re.I))}
AGE = re.compile(r'\s*[,(]?\s*(?:diagnosed\s+)?(?:at\s+)?age\s+\d+\s*\)?\s*$', re.I)
NO_ALLERGY = re.compile(r'^\s*(?:nkda|nka)\s*$', re.I)


def own_marks(name, kind):
    """-> (the name without its own "no" and "family", the marks it carried). A lab or vital sign is left alone: "negative" is a result there."""
    name, marks = str(name), set()
    if kind in R.NUMERIC:
        return name, marks
    if NO_ALLERGY.match(name):
        return name, {'negated'}
    while True:
        for mark, patterns in SAYS.items():
            bare = name
            for pattern in patterns:
                bare = pattern.sub('', bare)
            if 'family' in marks | {mark}:
                bare = AGE.sub('', bare) if bare != name or 'family' in marks else bare
            if bare != name and R.name_key(bare, kind):
                name = bare
                marks.add(mark)
                break
        else:
            return name, marks


class Stop(Exception):
    """An error whose message is safe to print."""


def results_folder(set_folder, out=None):
    """Where everything about this set is written; a sealed set never leaves the sealed folder."""
    folder, out = os.path.abspath(set_folder), os.path.abspath(out or os.path.abspath(set_folder) + '_results')
    if inside(folder, paths.get('sealed_test')) and not inside(out, paths.get('sealed_test')):
        raise Stop('the set is under the sealed folder, so its results must be too: put the set in a folder of its own below it')
    if inside(folder, ROOT) or inside(out, ROOT):
        raise Stop('the set and its results must be outside the repository')
    return out


def packets_of(set_folder):
    found = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(glob.escape(set_folder), '*', 'packet.pdf')))
    if not found:
        raise Stop('no packet.pdf was found: it must be in a folder inside the set, such as packet_01')
    return found


def rows_of(path, columns):
    """-> ([(row number as Excel shows it, {column: text})], mistakes)"""
    label = os.path.basename(path)
    if not os.path.isfile(path):
        return [], [f'{label}: the file is missing']
    with open(path, 'rb') as f:
        raw = f.read()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252', errors='replace')
    lines = list(csv.reader(io.StringIO(text, newline='')))
    header = [c.strip().lower() for c in lines[0]] if lines else []
    while header and not header[-1]:
        header.pop()
    if header != columns:
        return [], [f'{label}: row 1 must be exactly: {",".join(columns)}  (save as "CSV UTF-8 (Comma delimited)")']
    out, wrong = [], []
    for n, line in enumerate(lines[1:], 2):
        cells = [c.strip() for c in line]
        if not any(cells):
            continue
        if any(cells[len(columns):]):
            wrong.append(f'{label} row {n}: more cells than columns')
        cells += [''] * (len(columns) - len(cells))
        out.append((n, dict(zip(columns, cells))))
    return out, wrong


def read_key(folder, page_count):
    """-> (gold facts in the scorer's shape, pages {number: row}, mistakes)"""
    pages, facts = {}, []
    rows, wrong = rows_of(os.path.join(folder, 'pages.csv'), PAGE_COLUMNS)
    bad = lambda n, column, what: wrong.append(f'{label} row {n}, column {column}: {what}')
    label = 'pages.csv'
    listed = bool(rows)
    for n, r in rows:
        number = int(r['page']) if r['page'].isascii() and r['page'].isdigit() else 0
        if not 1 <= number <= page_count:
            bad(n, 'page', 'not a page number of packet.pdf')
        elif number in pages:
            bad(n, 'page', 'this page is already in an earlier row')
        if not r['document_type']:
            bad(n, 'document_type', 'empty')
        r['patient'] = r['patient'].lower()
        if r['patient'] not in ('own', 'other'):
            bad(n, 'patient', 'must be own or other')
        for column in ('scanned', 'ruled_table', 'sentences'):
            r[column] = r[column].lower()
            if r[column] not in ('yes', 'no'):
                bad(n, column, 'must be yes or no')
        pages.setdefault(number, r)
    if listed:
        missing = sum(n not in pages for n in range(1, page_count + 1))
        if missing:
            wrong.append(f'pages.csv: {missing} pages of packet.pdf have no row')
    rows, more = rows_of(os.path.join(folder, 'facts.csv'), FACT_COLUMNS)
    wrong += more
    label = 'facts.csv'
    for n, r in rows:
        kind = KINDS.get(r['kind'].lower())
        if not kind:
            bad(n, 'kind', 'must be one of ' + ', '.join(KINDS))
            continue
        marks = set()
        for column in ('negated', 'family'):
            r[column] = r[column].lower()
            if r[column] not in ('', 'yes', 'no'):
                bad(n, column, 'must be yes, no or empty')
            elif r[column] == 'yes' and kind in R.NUMERIC:
                bad(n, column, 'only for facts that are not a lab or vital sign')
            elif r[column] == 'yes':
                marks.add(column)
            elif column in own_marks(r['name'], kind)[1]:
                bad(n, column, 'the name itself says so, so write yes here')
        others = [o.strip() for o in r['other_names'].split(';') if o.strip()]
        for column, names in (('name', [r['name']]), ('other_names', others)):
            for name in names:
                if not name:
                    bad(n, column, 'empty')
                elif not R.name_key(name, kind):
                    bad(n, column, 'no name is left once the strength and brackets are taken away')
        if kind in R.NUMERIC:
            if not r['value']:
                bad(n, 'value', 'a lab or vital sign needs its result')
            elif R.number(r['value']) is None and (kind == 'vital_sign' or re.search(r'\d', r['value'])):
                bad(n, 'value', 'must be one number alone (no unit, no date, no second number; a blood pressure is two rows)')
        elif r['value']:
            bad(n, 'value', 'only a lab or vital sign has a value')
        if r['date'] and not R.iso_date(r['date']):
            bad(n, 'date', 'write it as 2026-03-15, 03/15/2026 or Mar 15, 2026, or leave it empty')
        number = int(r['page']) if r['page'].isascii() and r['page'].isdigit() else 0
        if not 1 <= number <= page_count:
            bad(n, 'page', 'not a page number of packet.pdf')
        elif pages.get(number, {}).get('patient') == 'other':
            bad(n, 'page', "this page belongs to another patient, so its facts must not be in the key")
        facts.append(dict(id=str(n), kind=kind, name=r['name'], alt_names=others, value=r['value'] or None, unit=r['unit'] or None,
                          date=R.iso_date(r['date']), pages=[number], context='family' if 'family' in marks else 'negated' if marks else 'affirmed', marks=sorted(marks)))
    return facts, pages, wrong


def page_count(pdf):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(pdf) as doc:
        return len(doc)


def read_set(set_folder):
    """-> [(packet folder, facts, pages, mistakes)]"""
    return [(folder, *read_key(folder, page_count(os.path.join(folder, 'packet.pdf')))) for folder in packets_of(set_folder)]


def shortfalls(packets):
    import score_distinct as SD
    have = dict.fromkeys(NEEDS, 0)
    types = set()
    for _, facts, pages, _ in packets:
        have['pages'] += len(pages)
        types |= {re.sub(r'\W+', ' ', p['document_type'].lower()).strip() for p in pages.values()} - {''}
        have['distinct facts'] += len({SD.key(f['kind'], f['name'], f['value']) for f in facts if f['context'] == 'affirmed'})
        for need, column, answer in (('scanned pages', 'scanned', 'yes'), ('pages with a ruled table', 'ruled_table', 'yes'),
                                     ('pages with notes in sentences', 'sentences', 'yes'), ("pages of another patient's document", 'patient', 'other')):
            have[need] += sum(p[column] == answer for p in pages.values())
    have['document types'] = len(types)
    return [f'the set needs at least {least} {need}; {least - have[need]} more to go' for need, least in NEEDS.items() if have[need] < least]


def key_stamp(set_folder):
    h = hashlib.sha256()
    for folder in packets_of(set_folder):
        for name in ('packet.pdf', 'facts.csv', 'pages.csv'):
            with open(os.path.join(folder, name), 'rb') as f:
                h.update(name.encode() + hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def stamp_file(out):
    return os.path.join(out, 'key_locked.json')


def is_locked_as_now(set_folder, out):
    """True: the PDF and the key are the ones that were locked; False: changed since; None: never locked."""
    if not os.path.isfile(stamp_file(out)):
        return None
    with open(stamp_file(out), encoding='utf-8') as f:
        return json.load(f)['stamp'] == key_stamp(set_folder)


def check(set_folder, out=None, lock=False):
    """Prints the mistakes; True if there is none. lock: remember the files, so that a later change of the PDF or the key shows."""
    out = results_folder(set_folder, out)
    packets = read_set(set_folder)
    total = 0
    for n, (_, _, _, wrong) in enumerate(packets, 1):
        for line in wrong:
            print(f'packet {n}: {line}')
        total += len(wrong)
    short = shortfalls(packets) if not total else []
    for line in short:
        print(line)
    if total or short:
        print(f'\nNOT READY: {total} format mistakes, {len(short)} things missing from the set' + (' (what the set needs is checked once the format is right)' if total else ''))
        return False
    print('\nFORMAT OK, and the set has everything it needs. This check cannot tell whether a fact is TRUE: compare the key with the pages yourself.')
    if lock:
        locked = is_locked_as_now(set_folder, out)
        if locked is False:
            raise Stop('the PDF or the answer key changed after our pipeline was started on them. Nothing was run. Put the first files back')
        if locked is None:
            os.makedirs(out, exist_ok=True)
            with open(stamp_file(out), 'w', encoding='utf-8') as f:
                json.dump(dict(stamp=key_stamp(set_folder)), f)
    return True


def new(set_folder):
    results_folder(set_folder)
    folder = os.path.join(set_folder, 'packet_01')
    os.makedirs(os.path.join(folder, 'parts'), exist_ok=True)
    for name, columns in (('facts.csv', FACT_COLUMNS), ('pages.csv', PAGE_COLUMNS)):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            print(f'{name} is already there: left as it is')
            continue
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            csv.writer(f).writerow(columns)
        print(f'{name}: empty form made')
    print(f'Put the documents, one PDF each, in {os.path.join(folder, "parts")}')


def as_picture(page):
    """A page as a fax-like picture: grey, 200 dots per inch, slightly turned, strongly compressed. No text layer is left."""
    from PIL import Image
    import pymupdf
    pix = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY, alpha=False)
    image = Image.frombytes('L', (pix.width, pix.height), pix.samples).rotate(0.6, resample=Image.BICUBIC, fillcolor=255)
    data = io.BytesIO()
    image.save(data, 'JPEG', quality=55)
    return data.getvalue()


def join(set_folder):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    out = results_folder(set_folder)
    if os.path.isfile(stamp_file(out)):
        raise Stop('this set is locked: our pipeline was already started on it')
    folders = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(glob.escape(set_folder), '*', 'parts')))
    if not folders:
        raise Stop('no parts folder was found')
    for n, folder in enumerate(folders, 1):
        parts = sorted(glob.glob(os.path.join(glob.escape(folder), 'parts', '*.pdf')), key=lambda p: os.path.basename(p).lower())
        if not parts:
            raise Stop(f'packet {n}: the parts folder holds no PDF')
        with pymupdf.open() as doc:
            for k, part in enumerate(parts, 1):
                first, scan = len(doc) + 1, os.path.splitext(part)[0].lower().endswith('_scan')
                with pymupdf.open(part) as source:
                    if scan:
                        for page in source:
                            doc.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, stream=as_picture(page))
                    else:
                        doc.insert_pdf(source)
                print(f'packet {n}, part {k}: pages {first} to {len(doc)}{" (made into scans)" if scan else ""}')
            doc.save(os.path.join(folder, 'packet.pdf'), garbage=3, deflate=True)
    print('packet.pdf is written. Use these page numbers in facts.csv and pages.csv.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['new', 'join', 'check', 'lock'])
    ap.add_argument('--set', required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    if a.step in ('new', 'join'):
        return dict(new=new, join=join)[a.step](a.set)
    return None if check(a.set, a.out, lock=a.step == 'lock') else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
