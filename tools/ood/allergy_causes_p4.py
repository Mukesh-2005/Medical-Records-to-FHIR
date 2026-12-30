"""Phase 4, allergies (DIAGNOSIS ONLY, nothing in src/ is changed): why the pipeline misses gold allergies and why some allergy facts it emits are wrong. COUNTS ONLY.

    python tools/ood/allergy_causes_p4.py <dev|own_clean> <run folder of that set>

Gold rows: kind allergy, context not negated or family (as the recall scorer, match_facts.py, counts them). Found: an allergy fact of the same normalised name on one of the gold row's
pages, matched one to one. Every emitted allergy fact counts, whatever its review status (wrong-patient pages are set aside, a duplicate page counts as its original).
FIRST cause of a missed row, in pipeline order:
  a  its page was quarantined, or no page of it was read
  b  the name's words are not in the text we read
  c  an allergy fact of the same name sits on another page than the key's
  d  the name was read as another kind of fact on that page
  e  an allergy fact on that page has a longer or shorter name that contains it (or it contains)
  f  the name is printed but is not in the substance or ingredient list the reader needs (the reader only makes an allergy of a substance, or of an allergy phrase)
  g  the name is a known substance and printed, but no allergy cue, label or heading is near it (the reader's own rule in mentions.py)
Wrong facts: every emitted allergy fact that no gold row used, by its relation to the key: the key DROPPED the row (allergy_dropped, with the key's reason), the same name is a gold row
on another page, the name is a gold row but already matched, the context is not affirmed (negated, family, uncertain), or the name is not in the key at all; and by the evidence."""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import date_causes_p4 as D
import fact_rules as R
import match_facts as MF
from extractor import mentions

J = D.J


def norm(text):
    return ' ' + R.name_key(text) + ' '


def load(kind, runs):
    """Yields one dict per packet: gold, dropped (key rows it dropped), ext (allergy facts), other (facts of other kinds), pages, verdict."""
    import glob
    import hashlib
    packets, gold_name = D.SETS[kind]
    for folder in sorted(glob.glob(os.path.join(packets, '*'))):
        if not os.path.isfile(os.path.join(folder, 'answer_key.json')):
            continue
        key, goldfile = J(os.path.join(folder, 'answer_key.json')), J(os.path.join(folder, gold_name))
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        pages = {p['page']: p['text'] for p in J(os.path.join(run, 'extract_pages.json'))}
        ident = J(os.path.join(run, 'identity.json'))
        verdict = {int(p): (v.get('verdict') if isinstance(v, dict) else v) for p, v in (ident.get('pages') or {}).items()} if isinstance(ident.get('pages'), dict) else \
            {int(v['page']): v.get('verdict') for v in ident.get('pages', []) if isinstance(v, dict) and 'page' in v}
        dup = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
        wrong = set(key.get('wrong_patient_pages', []))
        ext, other = [], []
        for f in J(os.path.join(run, 'facts.json')):
            if f['page'] in wrong:
                continue
            v = f.get('value') or {}
            e = dict(kind=f['kind'], name=v.get('name') or f['source_text'], page=dup.get(f['page'], f['page']), raw_page=f['page'], context=f.get('context', 'affirmed'),
                     method=(f.get('extraction_method') or '').replace(', printed tag', ''), marks=f.get('marks', []), status=f.get('status'), date=f.get('date'))
            (ext if f['kind'] == 'allergy' else other).append(e)
        gold = [g for g in goldfile['facts'] if g['kind'] == 'allergy']
        yield dict(gold=gold, dropped=goldfile.get('allergy_dropped') or [], ext=ext, other=other, pages=pages, verdict=verdict, folder=folder)


def pair(P):
    """One-to-one, as match_facts: -> {gold id: ext index}, set of used ext indexes, and the gold rows that are negated or family (kept out of recall)."""
    main = [g for g in P['gold'] if g.get('context') not in MF.SPECIAL]
    used, partner = set(), {}
    for g in main:
        names = MF._names(g)
        for i, e in enumerate(P['ext']):
            if i not in used and MF._same(g, e, names):
                used.add(i)
                partner[g['id']] = i
                break
    return main, partner, used


def miss_cause(g, P, names_list):
    pages = [p for p in g['pages']]
    read = [p for p in pages if p in P['pages']]
    if not read:
        return 'a  no page of it was read'
    if all(P['verdict'].get(p) == 'quarantined' for p in read):
        return 'a  its page was quarantined'
    keys = {k for k in MF._names(g) if k}
    text = ' '.join(norm(P['pages'][p]) for p in read)
    if not any(' ' + k + ' ' in text for k in keys):
        return 'b  the name is not in the text we read'
    if any(MF._key(e['name'], 'allergy') in keys and e['page'] not in g['pages'] for e in P['ext']):
        return 'c  an allergy fact of that name is on another page than the key lists'
    if any(e['page'] in g['pages'] and e['kind'] != 'allergy' and MF._key(e['name'], e['kind']) in keys for e in P['other']):
        return 'd  read as another kind of fact'
    if any(e['page'] in g['pages'] and any(k in MF._key(e['name'], 'allergy') or MF._key(e['name'], 'allergy') in k for k in keys) for e in P['ext']):
        return 'e  an allergy fact of a longer or shorter name sits there'
    listed = [names_list.which(k) for k in keys]
    if not any(w & {'ingredient', 'substance'} or ' allergy' in ' ' + k for w, k in zip(listed, keys)) and not any(mentions.ALLERGY_PHRASE.search(k) for k in keys):
        return 'f  the name is not in the substance or ingredient list and is no allergy phrase'
    return 'g  a known substance, printed, with no allergy cue, label or heading near it'


def wrong_relation(e, P, gold_used_ids, partner_names):
    keyname = MF._key(e['name'], 'allergy')
    if e['context'] not in ('affirmed',):
        return 'context is ' + e['context']
    for d in P['dropped']:
        if MF._key(d['name'], 'allergy') == keyname and e['page'] in d['pages']:
            return 'the key DROPPED it: ' + d.get('reason', '?')
    rows = [g for g in P['gold'] if keyname in MF._names(g)]
    if rows and not any(e['page'] in g['pages'] for g in rows):
        return 'a gold allergy of that name, on another page than the key lists'
    if rows:
        return 'a gold allergy of that name on this page, already matched (a repeat on the page)'
    return 'a name that is not a gold allergy and was not dropped by the key'


def main(kind, runs):
    names_list = mentions.Names()
    C, misses, wrongs, ev = collections.Counter(), collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
    docs = collections.defaultdict(set)
    n = 0
    for P in load(kind, runs):
        n += 1
        main_gold, partner, used = pair(P)
        C['gold allergies (affirmed)'] += len(main_gold)
        C['found'] += len(partner)
        C['allergy facts emitted'] += len(P['ext'])
        for g in main_gold:
            if g['id'] not in partner:
                c = miss_cause(g, P, names_list)
                misses[c] += 1
                docs[c].add((P['folder'], g.get('doc')))
        for i, e in enumerate(P['ext']):
            if i in used:
                continue
            rel = wrong_relation(e, P, set(), None)
            wrongs[rel] += 1
            ev[rel][e['method'] or '?'] += 1
            docs[rel].add((P['folder'], e['page']))
        C['dropped by the key'] += len(P['dropped'])
    print(f'=== allergy diagnosis, {kind} (run folder given), counts only; packets {n}')
    print(f'gold allergies {C["gold allergies (affirmed)"]}; found {C["found"]}; missed {C["gold allergies (affirmed)"] - C["found"]}; allergy facts emitted {C["allergy facts emitted"]}; not used by any gold row {sum(wrongs.values())}; key dropped rows {C["dropped by the key"]}')
    print('-- MISSED gold allergies, by first cause (rows; documents)')
    for k, v in sorted(misses.items()):
        print(f'   {v:4d}  {k}   documents {len(docs[k])}')
    print('-- allergy facts that no gold row used ("wrong"), by relation to the key (facts; pages or documents; evidence)')
    for k, v in wrongs.most_common():
        print(f'   {v:4d}  {k}   pages {len(docs[k])}   evidence {dict(ev[k])}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
