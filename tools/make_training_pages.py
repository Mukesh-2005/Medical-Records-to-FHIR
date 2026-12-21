"""Render the full document set (lab, discharge, X-ray, echo, intake, insurance, fax covers) for OTHER Synthea patients,
each into its own folder, then build a labelled page dataset for training page classifiers.

The test patient (<synthea name>) is EXCLUDED so the classifier is never scored on a patient it trained on.
Caveat (goes in FAILURES.md): layouts come from the same 6 renderers, so this tests unseen PATIENTS, not unseen LAYOUTS.

Run (NOT with -I):  python make_training_pages.py
"""
import os, sys, re, glob, json, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pymupdf
import render_lab_report as LR, render_discharge_summary as DS, render_radiology as RD
import render_intake_form as IF, render_insurance as INS, render_fax_cover as FC

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'synthea', 'output_batch', 'fhir')
DST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'training_pages')
def _keys():
    """Synthea patient keys (the name part of the files Synthea writes, such as Name123), one per line in the file named by SYNTHEA_PATIENTS.
    The FIRST line is the test patient, which is left out of the training pages."""
    path = os.environ.get('SYNTHEA_PATIENTS')
    if not path:
        raise SystemExit('set SYNTHEA_PATIENTS to a text file with one Synthea patient key per line (the first is the test patient)')
    return [l.strip() for l in open(path, encoding='utf-8') if l.strip()]


def set_out(d):
    for m in (LR, DS, RD, IF, INS, FC): m.OUT = d
    FC.S_OUT = d


def covers(patient_path, d):
    R, _ = DS.load(patient_path)
    n = R['Patient'][0]['name'][0]
    clean = lambda s: re.sub(r'\d+', '', s).strip()
    pname = f"{clean(n['family']).upper()}, {clean(n['given'][0]).upper()}" + (f" {clean(n['given'][1])[0].upper()}." if len(n['given']) > 1 else '')
    done = []
    for spec in FC.COVERS:
        for tf in sorted(glob.glob(os.path.join(d, spec['glob']))):
            if spec['key'] == 'radiology' and 'echo' in tf: continue
            dt = json.load(open(tf, encoding='utf-8'))
            if spec['key'] == 'radiology':
                echo = glob.glob(os.path.join(d, 'radiology_echo_*.truth.json'))
                if not echo: continue
                e = json.load(open(echo[0], encoding='utf-8'))
                dt = {**dt, 'total_pages': dt['total_pages'] + e['total_pages'], 'pdf': dt['pdf'] + ' + ' + e['pdf']}
            FC.render_cover(spec, pname, dt); done.append(spec['key'])
    return done


def main():
    os.makedirs(DST, exist_ok=True)
    log = {}
    for name in _keys()[1:]:
        t0 = time.time()
        f = glob.glob(os.path.join(SRC, name + '_*.json'))[0]
        d = os.path.join(DST, name); os.makedirs(d, exist_ok=True); set_out(d)
        ok, fail = [], []
        for label, fn in (('lab', lambda: LR.render(f)), ('discharge', lambda: DS.render(f)), ('xray', lambda: RD.render_one(f, 'xray')),
                          ('echo', lambda: RD.render_one(f, 'echo')), ('intake', lambda: IF.render(f)), ('insurance', lambda: INS.render(f))):
            try: fn(); ok.append(label)
            except Exception as e: fail.append(f'{label}: {type(e).__name__} {str(e)[:60]}')
        try: ok += ['cover:' + k for k in covers(f, d)]
        except Exception as e: fail.append(f'covers: {type(e).__name__} {str(e)[:60]}')
        log[name] = dict(ok=ok, fail=fail, seconds=round(time.time() - t0, 1)); print(name, log[name], flush=True)

    # ---- labelled page dataset (text layer + label from each document's truth file) ----
    rows = []
    for tf in sorted(glob.glob(os.path.join(DST, '*', '*.truth.json'))):
        t = json.load(open(tf, encoding='utf-8')); pdf = tf[:-len('.truth.json')] + '.pdf'
        doc = pymupdf.open(pdf)
        for i, p in enumerate(doc, 1):
            rows.append(dict(patient=os.path.basename(os.path.dirname(tf)), pdf=os.path.basename(pdf), page=i, label=t['document_type'], text=p.get_text()))
    json.dump(rows, open(os.path.join(DST, 'dataset.json'), 'w', encoding='utf-8'))
    import collections
    print('pages', len(rows), dict(collections.Counter(r['label'] for r in rows)))
    json.dump(log, open(os.path.join(DST, 'render_log.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
