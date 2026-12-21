"""Split the downloaded datasets into a dev pool and a sealed pool.

    python tools/ood/split_pool.py --source <external_raw> --seed <n> --dev-out <dev_ood>\\pool --sealed-out <sealed_test>\\pool   (folders named in paths.json)

Nothing is shared between the two pools:
  benchmark_a   dev = 2 patients x 2 vendor styles, sealed = the other 3 patients x the third style. The mixed
             combinations are left out. So no patient, document or template (category + style) is in both.
  source_b  each document TYPE (taken to be one template) goes wholly to one pool. A surname that would then
             be in both pools is removed from one of them.

Prints counts only: no file name, patient name or content, not even in an error message.
Copied files get neutral names (d0001.pdf), so page counts, patients and categories are not in any file name.
"""
import argparse, collections, json, os, random, re, shutil, sys, traceback

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import type_map as TM

BENCHMARK_A_NAME = re.compile(r'^synthetic_.+?_(?P<pid>[0-9a-f]{8})_(?P<cat>[a-z_]+?)_type_(?P<style>\d+)'
                         r'(?P<scan>_dpi_\d+_photocopy_str(?:_\d+p)?_img)?_ver_\d+\.pdf$')
ROOT_NAME = re.compile(r"^(?P<num>\d+)_(?P<cat>[a-z0-9_]+?)_[A-Z][A-Z0-9_]*_(?P<surname>[A-Z][A-Za-z'\-]*?)"
                       r'(?:_(?:scanned|poor|fax))?\.pdf$')


class Stop(Exception):
    """An error whose message is safe to print (it holds no file name and no content)."""


def pdfs(folder):
    if not os.path.isdir(folder):
        raise Stop('an expected dataset folder is missing under --source')
    out = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith('.pdf'):
            continue
        path = os.path.join(folder, name)
        if os.path.getsize(path) > 1000:         # smaller = a git-lfs placeholder, never downloaded
            out.append((name, path))
    return out


def patient_identity(path):
    """Name and date of birth from the dataset's FHIR file (used later for the running header)."""
    for entry in json.load(open(path, encoding='utf-8'))['entry']:
        r = entry['resource']
        if r['resourceType'] == 'Patient':
            name = r['name'][0]
            clean = lambda s: re.sub(r'\d+', '', s).strip()
            return dict(given=clean(name['given'][0]), family=clean(name['family']), birth_date=r['birthDate'])
    raise Stop('a patient file has no Patient resource')


def read_benchmark_a(source):
    root = os.path.join(source, 'benchmark_a', 'data')
    docs = collections.defaultdict(dict)
    for name, path in pdfs(os.path.join(root, 'pdf')):
        m = BENCHMARK_A_NAME.match(name)
        if m:
            docs[(m['pid'], m['cat'], m['style'])]['scan' if m['scan'] else 'digital'] = path
    if not docs:
        raise Stop('no benchmark_a documents found')
    if any('digital' not in d for d in docs.values()):
        raise Stop('a benchmark_a document has no searchable PDF (needed to find the watermark)')
    people = {}
    folder = os.path.join(root, 'fhir', 'patients')
    for pid in sorted({k[0] for k in docs}):
        found = [f for f in sorted(os.listdir(folder)) if pid in f]
        if len(found) != 1:
            raise Stop('a patient has no single FHIR file')
        people[pid] = patient_identity(os.path.join(folder, found[0]))
    return docs, people


def split_benchmark_a(docs, rng):
    patients = sorted({k[0] for k in docs}); rng.shuffle(patients)
    styles = sorted({k[2] for k in docs}); rng.shuffle(styles)
    if len(patients) < 4 or len(styles) < 2:
        raise Stop('not enough benchmark_a patients or styles to split')
    dev_patients, sealed_patients = set(patients[:2]), set(patients[2:])
    sealed_style, dev_styles = {styles[0]}, set(styles[1:])
    pools = {'dev': [], 'sealed': []}; left_out = 0
    for (pid, cat, style), files in sorted(docs.items()):
        if cat not in TM.BENCHMARK_A:
            raise Stop('a benchmark_a category is missing from type_map.py')
        rec = dict(source='benchmark_a', person='m:' + pid, category=cat, style=style, template=f'm:{cat}:{style}',
                   type=TM.BENCHMARK_A[cat], files=files, key=f'm:{pid}:{cat}:{style}')
        if pid in dev_patients and style in dev_styles:
            pools['dev'].append(rec)
        elif pid in sealed_patients and style in sealed_style:
            pools['sealed'].append(rec)
        else:
            left_out += 1
    return pools, left_out


def read_source_b(source):
    root = os.path.join(source, 'source_b')
    docs = {}
    for name, path in pdfs(os.path.join(root, 'pdfs')):
        m = ROOT_NAME.match(name)
        if not m:
            raise Stop('a source_b file name does not have the expected pattern')
        if m['cat'] not in TM.SOURCE_B:
            raise Stop('a source_b category is missing from type_map.py')
        docs[m['num']] = dict(source='source_b', person='r:' + m['surname'].lower(), category=m['cat'], style=None,
                              template='r:' + m['cat'], type=TM.SOURCE_B[m['cat']], files={'digital': path}, key='r:' + m['num'])
    for name, path in pdfs(os.path.join(root, 'pdfs_scanned')):
        m = ROOT_NAME.match(name)
        if m and m['num'] in docs:
            docs[m['num']]['files']['scan'] = path
    if not docs:
        raise Stop('no source_b documents found')
    return list(docs.values())


def split_source_b(docs, rng):
    by_cat = collections.defaultdict(list)
    for d in docs:
        by_cat[d['category']].append(d)
    cats = sorted(by_cat); rng.shuffle(cats)
    cats.sort(key=lambda c: (TM.SOURCE_B[c] == 'other', -len(by_cat[c])))     # our types first, biggest first
    pools = {'dev': [], 'sealed': []}
    for c in cats:                                                              # each type goes where it is needed most
        t = TM.SOURCE_B[c]
        need = lambda p: (sum(d['type'] == t for d in pools[p]), len(pools[p]), rng.random())
        pools[min(pools, key=need)].extend(by_cat[c])
    removed = 0
    shared = sorted({d['person'] for d in pools['dev']} & {d['person'] for d in pools['sealed']})
    rng.shuffle(shared)
    for person in shared:
        mine = {p: [d for d in pools[p] if d['person'] == person] for p in pools}
        keep = max(pools, key=lambda p: (sum(d['type'] != 'other' for d in mine[p]), -len(pools[p])))
        drop = 'sealed' if keep == 'dev' else 'dev'
        pools[drop] = [d for d in pools[drop] if d['person'] != person]
        removed += len(mine[drop])
    return pools, removed


def write_pool(out, records, people, rng):
    os.makedirs(os.path.join(out, 'docs'), exist_ok=True)
    records = list(records); rng.shuffle(records)
    manifest = []
    for i, r in enumerate(records, 1):
        did = f'd{i:04d}'
        files = {}; pages = {}
        for kind, src in r['files'].items():
            name = f"docs/{did}{'_s' if kind == 'scan' else ''}.pdf"
            shutil.copyfile(src, os.path.join(out, name))
            files[kind] = name
            with pymupdf.open(src) as pdf:
                pages[kind] = pdf.page_count
        manifest.append(dict(id=did, source=r['source'], person=r['person'], category=r['category'], style=r['style'],
                             type=r['type'], pages=pages['digital'], scan_pages=pages.get('scan'), files=files))
    used = {d['person'] for d in manifest}
    identities = {'m:' + pid: who for pid, who in people.items() if 'm:' + pid in used}
    json.dump(dict(documents=manifest, identities=identities), open(os.path.join(out, 'pool.json'), 'w', encoding='utf-8'), indent=1)
    return manifest


def report(name, manifest):
    print(f'\n{name} pool')
    for source in ('benchmark_a', 'source_b'):
        d = [m for m in manifest if m['source'] == source]
        extra = f", styles {len({m['style'] for m in d})}" if source == 'benchmark_a' else ''
        print(f"  {source:9s}: {len(d):3d} documents, {sum(m['pages'] for m in d):4d} pages, "
              f"{len({m['person'] for m in d})} people, {len({m['category'] for m in d})} categories{extra}")
        by = collections.Counter()
        for m in d:
            by[m['type']] += m['pages']
        print('             pages by our type: ' + ', '.join(f'{t} {by[t]}' for t in TM.OUR_TYPES + ('other',) if by[t]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', required=True)
    ap.add_argument('--seed', type=int, required=True)
    ap.add_argument('--dev-out', required=True)
    ap.add_argument('--sealed-out', required=True)
    a = ap.parse_args()

    dev_out, sealed_out = (os.path.normcase(os.path.abspath(p)) for p in (a.dev_out, a.sealed_out))
    if dev_out == sealed_out or dev_out.startswith(sealed_out + os.sep) or sealed_out.startswith(dev_out + os.sep):
        raise Stop('--dev-out and --sealed-out must be two separate folders')
    for p in (dev_out, sealed_out):
        if os.path.isdir(p) and os.listdir(p):
            raise Stop('an output folder is not empty; delete it or choose another (nothing is overwritten)')

    rng = random.Random(a.seed)
    benchmark_a, people = read_benchmark_a(a.source)
    m_pools, m_left = split_benchmark_a(benchmark_a, rng)
    r_pools, r_removed = split_source_b(read_source_b(a.source), rng)
    pools = {p: m_pools[p] + r_pools[p] for p in ('dev', 'sealed')}

    for field, label in (('key', 'documents'), ('person', 'patients'), ('template', 'templates')):
        both = {d[field] for d in pools['dev']} & {d[field] for d in pools['sealed']}
        print(f'{label} in both pools: {len(both)}')
        if both:
            raise Stop('the split is not clean; nothing was written')

    for name, out in (('dev', dev_out), ('sealed', sealed_out)):
        report(name, write_pool(out, pools[name], people, rng))
    print(f'\nleft out to keep the pools apart: {m_left} benchmark_a documents, {r_removed} source_b documents')


if __name__ == '__main__':
    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:      # an ordinary traceback could print a file name
        line = traceback.extract_tb(e.__traceback__)[0].lineno
        sys.exit(f'STOPPED: {type(e).__name__} near line {line} (details withheld so no file name is printed)')
