import os
import json, glob, re, collections, sys
sys.stdout.reconfigure(encoding='utf-8')
LOINC = re.compile(r'^\d{1,7}-\d$')
stats = collections.Counter(); bad = collections.Counter(); ex = {}
for f in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'synthea', 'output_batch', 'fhir', '[A-Z]*.json')):
    b = json.load(open(f, encoding='utf-8'))
    for e in b['entry']:
        r = e['resource']
        if r['resourceType'] != 'Observation': continue
        for c in r.get('code', {}).get('coding', []):
            if c.get('system') == 'http://loinc.org':
                stats['loinc-labeled'] += 1
                if not LOINC.match(c['code']):
                    bad[(c['code'], c.get('display'))] += 1
print(dict(stats)); print('not LOINC-shaped:', sum(bad.values()), 'distinct:', len(bad))
for k, v in bad.most_common(8): print(' ', v, k)
