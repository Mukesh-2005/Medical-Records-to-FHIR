"""Phase 4 item 1, change 2: are the immunisation facts that R1 newly accepts right? Name AND date against the key. COUNTS ONLY (no name is printed).

    python tools/ood/score_immunisation_p4.py <set: own_clean|spliced|fax> <run folder with the change> <run folder without it (both rules off)>

Newly accepted = a mention fact of kind immunisation that is accepted in the first run and exists, not accepted (or not at all), in the second (matched by kind, page, span, method).
Right = a key row of kind immunization on the same page (a duplicate page counts as its original) with the same name (match_facts._same) AND the same date. Reported strictly
(each key row is used once; a second fact on the same row is a 'repeat') and loosely (repeats counted as right). Precision = right / newly accepted.
A packet's key is own_clean/<packet>/gold_facts.json. A spliced packet is an own_clean packet with foreign pages put in (at the end or in the middle, planted.json lists them):
the later pages move up, so a spliced page is first moved back to its own_clean number (page minus the planted pages before it); a fact on a planted page is wrong. A fax is the same packet."""
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import match_facts as MF


def J(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def ident(f):
    return (f['kind'], f['page'], f['span_start'], f['span_end'], f['extraction_method'])


def newly_accepted(new_facts, off_facts):
    was = {ident(f): f for f in off_facts}
    return [f for f in new_facts if f['kind'] == 'immunisation' and str(f['extraction_method']).startswith('mention:') and f['status'] == 'accepted'
            and (ident(f) not in was or was[ident(f)]['status'] != 'accepted')]


def shift_pages(facts, planted):
    """Spliced run -> own_clean page numbers. A fact on a planted (foreign) page gets the page -page, which score() is told to count as wrong."""
    planted = set(planted)
    return [dict(f, page=-f['page'] if f['page'] in planted else f['page'] - sum(q < f['page'] for q in planted)) for f in facts]


def score(gold, facts, duplicate_of=None, wrong=()):
    """gold: key facts (dicts). facts: pipeline facts (dicts). -> Counter."""
    duplicate_of = duplicate_of or {}
    rows = [g for g in gold if g['kind'] == 'immunization']
    names = {g['id']: MF._names(g) for g in rows}
    used = set()
    C = collections.Counter()
    for f in facts:
        v = f.get('value') or {}
        e = dict(kind='immunization', name=v.get('name') or f['source_text'], page=duplicate_of.get(f['page'], f['page']), date=f.get('date'))
        C['newly accepted'] += 1
        if e['page'] in wrong:
            C['wrong: on a wrong-patient page'] += 1
            continue
        same = [g for g in rows if MF._same(g, e, names[g['id']])]
        if not same:
            C['wrong: no key row with this name on this page'] += 1
            continue
        hit = [g for g in same if g.get('date') == e['date']]
        if not hit:
            C['wrong: the name is in the key, the date is not'] += 1
            continue
        fresh = [g for g in hit if g['id'] not in used]
        if fresh:
            used.add(fresh[0]['id'])
            C['right'] += 1
        else:
            C['repeat of a key row already used'] += 1
    return C


def packet_key(run, kind):
    """-> (key file folder under own_clean) for a run folder."""
    source = str(J(os.path.join(run, 'run.json'))['source']).replace('\\', '/')
    clean = os.path.join(os.path.dirname(os.path.dirname(HERE)), '..', 'data', 'own_packets', 'own_clean')
    clean = os.path.normpath(clean)
    if kind != 'fax':
        return os.path.join(clean, source.split('/')[-2])
    bundle = source.split('/')[-1].replace('.fax.pdf', '')
    for k in glob.glob(os.path.join(clean, 'packet_*', 'answer_key.json')):
        if J(k)['source_bundle'] == bundle:
            return os.path.dirname(k)
    raise SystemExit('STOPPED: no own_clean packet for a fax run')


def main(kind, new, off):
    T = collections.Counter()
    for run in sorted(glob.glob(os.path.join(new, '*', ''))):
        name = os.path.basename(os.path.normpath(run))
        if not os.path.isfile(os.path.join(run, 'facts.json')):
            continue
        mine = newly_accepted(J(os.path.join(run, 'facts.json')), J(os.path.join(off, name, 'facts.json')))
        folder = packet_key(run, kind)
        key = J(os.path.join(folder, 'answer_key.json'))
        gold = J(os.path.join(folder, 'gold_facts.json'))['facts']
        wrong = set(key.get('wrong_patient_pages', []))
        if kind == 'spliced':
            planted = J(os.path.join(os.path.dirname(os.path.dirname(folder)), 'own_spliced', os.path.basename(folder), 'planted.json'))['planted_pages']
            mine = shift_pages(mine, planted)
            wrong |= {-q for q in planted}
        dup = {p['page']: p['duplicate_of'] for p in key.get('pages', []) if p.get('role') == 'duplicate'}
        T.update(score(gold, mine, dup, wrong))
        T['packets'] += 1
    n = T['newly accepted']
    right, rep = T['right'], T['repeat of a key row already used']
    for k, v in sorted(T.items()):
        print(f'{k}: {v}')
    if n:
        print(f'precision, strict (a repeat of a key row is not right): {right} of {n} = {100 * right / n:.1f}%')
        print(f'precision, loose (a repeat counts as right): {right + rep} of {n} = {100 * (right + rep) / n:.1f}%')
    else:
        print('no newly accepted immunisation facts')


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in ('own_clean', 'spliced', 'fax'):
        sys.exit(__doc__)
    main(*sys.argv[1:])
