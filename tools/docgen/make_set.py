"""docgen.make_set - render ONE patient's full document set in ONE layout (all six types) into layout_sets/<layout>/<patient>/.
Run:  python make_set.py                (all 15 patients x 3 layouts)     or   python make_set.py L2 <synthea name>
"""
import os, sys, json, time, shutil, traceback, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from styles import style
import docs_lab, docs_discharge, docs_radiology, docs_intake, docs_insurance, docs_cover, docs_nursing

def _keys():
    """Synthea patient keys (the name part of the files Synthea writes, such as Name123), one per line in the file named by SYNTHEA_PATIENTS.
    All of them are rendered."""
    path = os.environ.get('SYNTHEA_PATIENTS')
    if not path:
        raise SystemExit('set SYNTHEA_PATIENTS to a text file with one Synthea patient key per line ')
    return [l.strip() for l in open(path, encoding='utf-8') if l.strip()]

LAYOUTS = ['L1', 'L2', 'L3']


def make_set(P, layout, root=OUTROOT, clean=True):
    st = style(layout)
    out = os.path.join(root, layout, P.key)
    if clean and os.path.isdir(out): shutil.rmtree(out)
    os.makedirs(out, exist_ok=True)
    ep = get_episode(P)
    res = collections.OrderedDict(); truths = []
    def add(key, r):
        for item in (r if isinstance(r, list) else [r]):
            if item: truths.append(item[1]); res.setdefault(key, []).append(item[1]['total_pages'])
    add('lab', docs_lab.build_labs(P, st, out))
    add('discharge', docs_discharge.build_discharge(P, st, out, ep))
    add('radiology', docs_radiology.build_radiology(P, st, out, ep))
    add('intake', docs_intake.build_intake(P, st, out, ep))
    add('insurance', docs_insurance.build_insurance(P, st, out, ep))
    add('nursing', docs_nursing.build_nursing(P, st, out, ep))
    groups = collections.OrderedDict()
    for t in truths: groups.setdefault(t['document_type'], []).append(t)
    for dtype, g in groups.items():
        if dtype == 'nursing_note': continue      # handwritten chart pages travel loose: no fax cover
        r = docs_cover.build_cover(P, st, out, g, ep); res.setdefault('cover', []).append(1)
    return out, res


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[2] == 'contract':   # the contract patients not yet rendered
        sel = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'contract_selection.json'), encoding='utf-8'))
        pats = [x['key'] for x in sel if not x['in_hand']]
    else: pats = [sys.argv[2]] if len(sys.argv) > 2 else _keys()
    lays = [sys.argv[1]] if len(sys.argv) > 1 and sys.argv[1] in LAYOUTS else LAYOUTS
    summary, fails = {}, []
    t0 = time.time()
    for key in pats:
        P = Pat(key)
        for lay in lays:
            try:
                out, res = make_set(P, lay)
                summary[(key, lay)] = res
            except Exception as e:
                fails.append((key, lay, type(e).__name__, str(e)[:90])); traceback.print_exc(limit=3)
        print(key, {l: {k: sum(v) for k, v in summary[(key, l)].items()} for l in lays if (key, l) in summary}, flush=True)
    print('seconds', round(time.time() - t0, 1), '| sets', len(summary), '| failures', fails)
    json.dump({f'{k[0]}|{k[1]}': v for k, v in summary.items()}, open(os.path.join(OUTROOT, 'smoke_test_summary_contract.json' if len(sys.argv) > 2 and sys.argv[2] == 'contract' else 'smoke_test_summary.json'), 'w'), indent=1)
