"""Counts only: what differs between two run folders of the same packets (an old run and its replay with new code). Nothing is changed.

    python tools/ood/compare_runs.py <old run folder> <new run folder> [--set dev ...]

Per packet: facts.json (by fact id; which fields differ), pages.json, documents.json, content.json, quarantine.json, identity.json (the old fields only),
conflicts.csv, review_queue.csv, and both bundles (with the volatile parts taken out: Provenance time and agent, and the tags named in --ignore-tags).
Prints how many packets and files differ and which fields, never any text of a page."""
import argparse
import collections
import csv
import json
import os
import sys

IGNORED_TAG_SYSTEMS = ('urn:frs:identity-check', 'urn:frs:identity-limit')
OLD_TAG_CODES = ('patient-identity-not-checked',)
VOLATILE_FACT_FIELDS = ('processed_at',)


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def cleaned_bundle(b):
    """The bundle without Provenance.recorded, the agent (it holds the code hash), the Patient's placeholder note and the identity tags."""
    b = json.loads(json.dumps(b))
    b['meta']['tag'] = [t for t in b['meta']['tag'] if t.get('system') not in IGNORED_TAG_SYSTEMS and t.get('code') not in OLD_TAG_CODES]
    for e in b['entry']:
        r = e['resource']
        if r['resourceType'] == 'Provenance':
            r.pop('recorded', None)
            r.pop('agent', None)
            if r.get('activity', {}).get('text', '').startswith(('not read from a page', 'a placeholder')):
                r['activity'] = 'patient placeholder'
        for key in ('recorded',):
            r.pop(key, None)
    return b


def item1_clean(old, new):
    """(old, new) bundles with what Phase 3 item 1 adds taken out of the NEW one: the Patient and its Provenance, the sex DetectedIssue (K6) and its Provenance, page
    DocumentReferences that did not exist before (the Patient's sources) and their Provenance, and the conflict-count tag. Both then lose the volatile parts."""
    old_ids = {e['resource']['id'] for e in old['entry']}
    gone = set()
    for e in new['entry']:
        r = e['resource']
        if r['resourceType'] == 'Patient' or (r['resourceType'] == 'DetectedIssue' and r.get('code', {}).get('text', '').endswith(': sex')) \
                or (r['resourceType'] == 'DocumentReference' and r['id'] not in old_ids):
            gone.add('urn:uuid:' + r['id'])
    new = json.loads(json.dumps(new))
    new['entry'] = [e for e in new['entry'] if e['resource']['resourceType'] != 'Provenance' or not any(t['reference'] in gone for t in e['resource']['target'])
                    if e['fullUrl'] not in gone]
    out = []
    for b in (old, new):
        b = json.loads(json.dumps(b))
        b['meta']['tag'] = [t for t in b['meta']['tag'] if not (t.get('system') == 'urn:frs:waiting-for-review' and t.get('code') == 'conflict')]
        b['entry'] = [e for e in b['entry'] if e['resource']['resourceType'] != 'Patient' and not (e['resource']['resourceType'] == 'Provenance' and any(
            t['reference'].endswith(':patient') or t['reference'] in gone for t in e['resource']['target']))]
        b = cleaned_bundle(b)
        b['entry'] = sorted(b['entry'], key=lambda e: e['fullUrl'])               # the order of the entries may differ (a page is made when first read from)
        out.append(b)
    return out


def item2_clean(old, new):
    """(old, new) with what Phase 3 item 2 adds taken out of the NEW one: a Condition's clinicalStatus and onsetDateTime, the past-mention Conditions (review bundle), the
    K5 DetectedIssues, the page DocumentReferences that did not exist before, the Provenance of all of these, and the two bundle tags whose counts the past mentions move."""
    old_ids = {e['resource']['id'] for e in old['entry']}
    new = json.loads(json.dumps(new))
    gone = set()
    for e in new['entry']:
        r = e['resource']
        if r['resourceType'] == 'Condition':
            r.pop('clinicalStatus', None)
            r.pop('onsetDateTime', None)
            if any(t.get('code') == 'past-mention' for t in r['meta']['tag']):
                gone.add(e['fullUrl'])
        elif (r['resourceType'] == 'DetectedIssue' and r.get('code', {}).get('text', '').endswith(': condition status')) \
                or (r['resourceType'] == 'DocumentReference' and r['id'] not in old_ids):
            gone.add(e['fullUrl'])
    new['entry'] = [e for e in new['entry'] if e['fullUrl'] not in gone
                    and not (e['resource']['resourceType'] == 'Provenance' and any(t['reference'] in gone for t in e['resource']['target']))]
    out = []
    for b in (old, new):
        b = json.loads(json.dumps(b))
        b['meta']['tag'] = [t for t in b['meta']['tag'] if not (t.get('system') == 'urn:frs:waiting-for-review' and t.get('code') in ('conflict', 'condition'))
                            and not (t.get('system') == 'urn:frs:bundle-note' and t.get('code') == 'not-affirmed-left-out')]
        b = cleaned_bundle(b)
        b['entry'] = sorted(b['entry'], key=lambda e: e['fullUrl'])
        out.append(b)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--set', action='append')
    ap.add_argument('--item1', action='store_true', help='the new run holds Patient details and K6 rows: take those out of the comparison')
    ap.add_argument('--item2', action='store_true', help='the new run holds condition statuses, past-mention Conditions and K5 rows: take those out of the comparison')
    a = ap.parse_args()
    C = collections.Counter()
    fields = collections.Counter()
    for kind in sorted(os.listdir(a.old)):
        if a.set and kind not in a.set:
            continue
        if not os.path.isdir(os.path.join(a.old, kind)):
            continue
        for name in sorted(os.listdir(os.path.join(a.old, kind))):
            o, n = os.path.join(a.old, kind, name), os.path.join(a.new, kind, name)
            if not os.path.isfile(os.path.join(o, 'facts.json')):
                continue
            C['packets'] += 1
            if not os.path.isfile(os.path.join(n, 'facts.json')):
                C['packets missing in the new run'] += 1
                continue
            of, nf = {f['fact_id']: f for f in load(os.path.join(o, 'facts.json'))}, {f['fact_id']: f for f in load(os.path.join(n, 'facts.json'))}
            C['facts'] += len(of)
            C['facts only in one run'] += len(set(of) ^ set(nf))
            for i in set(of) & set(nf):
                if a.item2:                                                       # what item 2 adds: value['status'], value['onset'], a historical condition's target
                    nf[i] = dict(nf[i], value={k: v for k, v in nf[i]['value'].items() if k not in ('status', 'onset')})
                    if of[i]['kind'] == 'condition' and of[i]['context'] == 'historical':
                        C['historical condition facts whose fhir_target changed'] += of[i].get('fhir_target') != nf[i].get('fhir_target')
                        nf[i]['fhir_target'] = of[i].get('fhir_target')
                for k in set(of[i]) | set(nf[i]):
                    if k not in VOLATILE_FACT_FIELDS and of[i].get(k) != nf[i].get(k):
                        C['facts with a changed field'] += 1
                        fields['facts.json:' + k] += 1
                        break
            for fn in ('pages.json', 'documents.json', 'content.json', 'quarantine.json'):
                if os.path.isfile(os.path.join(o, fn)):
                    same = load(os.path.join(o, fn)) == load(os.path.join(n, fn))
                    C['files differing: ' + fn] += not same
            oi, ni = load(os.path.join(o, 'identity.json')), load(os.path.join(n, 'identity.json'))
            C['files differing: identity.json (old fields)'] += any(oi.get(k) != ni.get(k) for k in oi)
            C['identity.json with the new fields (check, summary, limit)'] += all(k in ni for k in ('check', 'summary', 'limit'))
            for fn in ('conflicts.csv', 'review_queue.csv'):
                if os.path.isfile(os.path.join(o, fn)):
                    rows = lambda path: sorted(tuple(sorted((k, v) for k, v in r.items() if k not in VOLATILE_FACT_FIELDS)) for r in csv.DictReader(open(path, encoding='utf-8', newline=''))
                                               if not (a.item1 and r.get('type') == 'sex') and not (a.item2 and r.get('type') == 'condition status'))
                    C['files differing: ' + fn] += rows(os.path.join(o, fn)) != rows(os.path.join(n, fn))
            for fn in ('bundle.json', 'review_bundle.json'):
                if os.path.isfile(os.path.join(o, fn)):
                    C['bundles'] += 1
                    if a.item2:
                        x, y = item2_clean(load(os.path.join(o, fn)), load(os.path.join(n, fn)))
                        C['bundles differing beyond the item 2 additions: ' + fn] += x != y
                    elif a.item1:
                        x, y = item1_clean(load(os.path.join(o, fn)), load(os.path.join(n, fn)))
                        C['bundles differing beyond the item 1 additions: ' + fn] += x != y
                    else:
                        C['bundles differing beyond the identity tags: ' + fn] += cleaned_bundle(load(os.path.join(o, fn))) != cleaned_bundle(load(os.path.join(n, fn)))
                    tags = load(os.path.join(n, fn))['meta']['tag']
                    C['bundles with the check tag'] += sum(t.get('system') == 'urn:frs:identity-check' for t in tags) == 1
                    C['bundles with the limit tag'] += sum(t.get('system') == 'urn:frs:identity-limit' for t in tags) == 1
                    C['bundles with the old tag'] += any(t.get('code') in OLD_TAG_CODES for t in tags)
    for k in sorted(C):
        print(f'{k}: {C[k]}')
    for k, v in fields.most_common():
        print(f'  field {k}: {v}')


if __name__ == '__main__':
    main()
