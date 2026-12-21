"""Pick the Tier-1 contract patients (read-only). Family = principal diagnosis of the stay the RENDERER will use (get_episode),
so what we count is what gets printed. The 15 patients already rendered are kept; the rest come from the variety pools.
Writes tools/contract_selection.json  (key, family, round, source folder)."""
import os, sys, json, glob, collections
sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, 'docgen'))
from common import Pat, get_episode, SRCS
from variety_scan import family
from make_set import PATIENTS as IN_HAND
C = json.load(open(os.path.join(HERE, 'coverage_contract.json'), encoding='utf-8'))
MAP = {'heart_attack': 'heart attack', 'heart_failure': 'heart failure', 'injury': 'injury', 'colon_cancer': 'colon cancer', 'lung_cancer': 'lung cancer', 'heart_valve_disease': 'heart valve disease'}
T1 = [f for f in C['families'] if f['tier'] == 1]

def classify(key):
    P = Pat(key); ep = get_episode(P)
    if not ep or not ep['dx']: return None
    n = len(ep['procs']) + len(P.link('MedicationRequest', *ep['ids'])) + len(P.link('Observation', *ep['ids']))
    if n < 3: return None
    return family(ep['dx'][0]['display']), ep['dx'][0]['display'], n

keys = []
for d in SRCS:
    for f in sorted(glob.glob(os.path.join(d, '*.json'))):
        b = os.path.basename(f)
        if b.startswith(('hospital', 'practitioner')): continue
        keys.append((b.split('_')[0], d))
seen, cand = set(), collections.defaultdict(list)
for k, d in keys:
    if k in seen: continue
    seen.add(k)
    try: r = classify(k)
    except AssertionError: continue
    if r: cand[r[0]].append((k, r[1], r[2], d))
print('in-hand families:', collections.Counter(next((c[1] for c in cand[f] if c[0] == k), None) and f for k in IN_HAND for f in cand if any(c[0] == k for c in cand[f])))
sel = []; rounds = collections.Counter()
for fm in T1:
    lab = MAP[fm['name']]; pool = cand[lab]
    have = [c for c in pool if c[0] in IN_HAND]; rest = [c for c in pool if c[0] not in IN_HAND]
    take = have + rest[:max(0, fm['quota'] - len(have))]
    for i, c in enumerate(take): sel.append(dict(key=c[0], family=fm['name'], principal=c[1], round=i % 3 + 1, in_hand=c[0] in IN_HAND, source=os.path.basename(os.path.dirname(c[3]))))
    print(f"{fm['name']:20} quota {fm['quota']:2} pool {len(pool):3} in-hand {len(have)} new {len(take)-len(have)}")
extra = [k for k in IN_HAND if not any(s['key'] == k for s in sel)]
print('in-hand patients NOT used by the quotas (stay classed as another family):', extra)
json.dump(sel, open(os.path.join(HERE, 'contract_selection.json'), 'w', encoding='utf-8'), indent=1)
print('selected', len(sel), '| new to render', sum(not s['in_hand'] for s in sel), '| per round', dict(collections.Counter(s['round'] for s in sel)))
