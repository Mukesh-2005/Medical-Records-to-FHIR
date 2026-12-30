"""Phase 3 item 1: score the FHIR Patient details (name, birth date, gender) against the SOURCE record. COUNTS ONLY: no value is printed.

    score_patient.py <set: dev|own_clean|spliced|fax|whit> <run folder of that set>

Per field: printed = packets whose ok pages print the field (identity.analyse on the saved page text; for sex also a crude independent regex count);
written = packets whose bundle.json AND review_bundle.json carry the field (they must carry the same); wrong = written and not equal to the truth
(name: names_agree with the true given + family; birth date: equal; gender: equal). With the spliced set: values read from planted foreign pages (C6).
Packets whose reference is unresolved or none: any field written is counted (C7, must be 0). Regression chart: only how many fields are written."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import identity as I
import name_modes as M
import patient_truth as T

PRINTED_SEX = re.compile(r'(?i)\b(?:sex|gender)\b[^\n]{0,40}?\b(?:male|female|[MF])\b')
SETS = {'dev': ('dev', lambda: T.dev_packets(os.path.join(T.os.path.dirname(T.ROOT), 'eval', 'dev_ood', 'packets'))),
        'own_clean': ('own_clean', lambda: T.own_packets(os.path.join(os.path.dirname(T.ROOT), 'data', 'own_packets', 'own_clean'))),
        'spliced': ('spliced', lambda: T.own_packets(os.path.join(os.path.dirname(T.ROOT), 'data', 'own_packets', 'own_spliced'))),
        'fax': ('fax', T.own_by_fingerprint), 'whit': ('whit', lambda: {})}


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def patient_of(bundle):
    return next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Patient')


def planted_pages(kind, name):
    if kind != 'spliced':
        return set()
    for d in ('packet_%02d',):
        pass
    return set()


def main(kind, runs, planted=None):
    truth = SETS[kind][1]()
    C = {}
    count = lambda k, n=1: C.__setitem__(k, C.get(k, 0) + n)
    for name in sorted(os.listdir(runs)):
        run = os.path.join(runs, name)
        if not os.path.isfile(os.path.join(run, 'bundle.json')):
            continue
        count('packets')
        rows = M.rows_of(run)
        res = I.analyse(rows)
        det = res['details']
        ident = load(os.path.join(run, 'identity.json'))
        a, b = patient_of(load(os.path.join(run, 'bundle.json'))), patient_of(load(os.path.join(run, 'review_bundle.json')))
        count('both bundles carry the same Patient', a == b)
        t = truth.get(name)
        ok_pages = {pg for pg, v in res['verdict'].items() if v == 'ok'}
        crude = any(PRINTED_SEX.search(r['text']) for r in rows if r['page'] in ok_pages)
        written = {'name': bool(a.get('name')), 'birth_date': 'birthDate' in a, 'gender': 'gender' in a}
        if res['reference'] not in ('majority', 'running header'):
            count('packets whose patient could not be told')
            count('  of which with any field written (C7, must be 0)', sum(written.values()) > 0)
        for field, label in (('name', 'name'), ('birth_date', 'birth date'), ('gender', 'gender')):
            why = det['why'].get(field, '')
            printed = not why.startswith('no ok page') and not why.startswith("the packet's patient")
            count(f'{label}: printed on an ok page', printed)
            if field == 'gender':
                count('gender: printed on an ok page (crude regex, independent)', crude)
            count(f'{label}: disputed', why == 'disputed')
            count(f'{label}: written', written[field])
            if written[field] and t:
                if field == 'name':
                    k, tk = I.name_key(a['name'][0]['text']), I.name_key(' '.join([t['given'][0], t['family']]))
                    right = bool(k and tk and I.names_agree(k, tk))
                    # I138: names_agree is lenient (two shared words are enough), so a name with an extra word run on to it still counted as right. Strict: every word
                    # the pipeline wrote must be a word of the true name (same word within one OCR slip) or an initial of one.
                    mine, true_words = I._name_words(a['name'][0]['text']), I._name_words(' '.join(t['given'] + [t['family']]))
                    extra = [w for w in mine if not any(I._close(w, u) or (len(w) == 1 and u[0] == w) for u in true_words)]
                    count('name: written with a word the true name lacks (strict C1, must be 0)', bool(extra))
                elif field == 'birth_date':
                    right = a['birthDate'] == t['birth_date']
                else:
                    right = a['gender'] == t['gender']
                count(f'{label}: WRONG (C1, must be 0)', not right)
            if written[field] and not t:
                count(f'{label}: written, no truth for this packet')
            if written[field] and planted is not None:
                sources = set(ident['patient']['written'].get(field, []))
                count(f'{label}: read from a planted foreign page (C6, must be 0)', bool(sources & planted.get(name, set())))
        count('K6 conflicts (sex) found', any(c for c in [bool(ident.get('patient')) and 'sex' in [d['field'] for d in ident['patient']['disputes']]]))
    for k in sorted(C):
        print(f'{k}: {C[k]}')


if __name__ == '__main__':
    kind, runs = sys.argv[1], sys.argv[2]
    planted = None
    if kind == 'spliced':
        base = os.path.join(os.path.dirname(T.ROOT), 'data', 'own_packets', 'own_spliced')
        import hashlib
        planted = {}
        for n in sorted(x for x in os.listdir(base) if x.startswith('packet_')):
            fp = hashlib.sha256(open(os.path.join(base, n, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
            planted[fp] = set(load(os.path.join(base, n, 'planted.json'))['planted_pages'])
    main(kind, runs, planted)
