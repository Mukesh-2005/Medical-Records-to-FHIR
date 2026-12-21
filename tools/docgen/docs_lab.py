"""docgen.docs_lab - lab report (several collection dates -> a longer report) in any layout style."""
import os, sys, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'tools'))
from common import *
from styles import D
from pager import Doc
from reportlab.lib import colors
from render_lab_report import LAB, PRINT_UNIT, PANEL_ORDER, rng as ref_rng, fmt, range_text, flag_for

HEADER_TOP = {'banner': 100, 'boxed': 124, 'plain': 88}
RED = colors.HexColor('#b00020')


def finish(doc, P, st, outdir, stem, dtype, hdr, footer_left, extra=None):
    os.makedirs(outdir, exist_ok=True)
    pdf = os.path.join(outdir, stem + '.pdf')
    total = doc.save(pdf, hdr, footer_left, hdr['title'])
    truth = dict(pdf=os.path.basename(pdf), document_type=dtype, layout=st['key'], total_pages=total, source_file=os.path.basename(P.path),
                 patient=dict(fhir_id=P.id, fhir_name=P.fhir_name, birth_date=P.dob, gender=P.sex),
                 page_info=[dict(page=i + 1, role=doc.roles[i], marker=st['marker'].format(x=i + 1, y=total),
                                 title_words_on_page=(doc.roles[i] == 'first' or st['cont'] in ('full', 'compact'))) for i in range(total)],
                 facts=doc.facts, **(extra or {}))
    json.dump(truth, open(os.path.join(outdir, stem + '.truth.json'), 'w', encoding='utf-8'), indent=1)
    return pdf, truth


def safe(s): return ''.join(ch for ch in s if ch.isalnum())


def build_labs(P, st, outdir):
    """One lab report per block of 5 collection events (up to 2 reports when the patient has enough lab history)."""
    out = []
    for off in (0, 5):
        r = build_lab(P, st, outdir, offset=off)
        if r: out.append(r)
    return out


# SI-unit variant (brief: "unit conversion and harmonisation (mg/dL <-> mmol/L)"). Used on the SECOND lab report of a patient (= a second source system).
# code -> (factor, printed unit, UCUM unit, decimals).  Factors are the standard clinical ones; double-check before relying on them in the report.
SI = {'2345-7': (1 / 18.016, 'mmol/L', 'mmol/L', 2), '2093-3': (1 / 38.67, 'mmol/L', 'mmol/L', 2), '18262-6': (1 / 38.67, 'mmol/L', 'mmol/L', 2), '2085-9': (1 / 38.67, 'mmol/L', 'mmol/L', 2),
      '2571-8': (1 / 88.57, 'mmol/L', 'mmol/L', 2), '2160-0': (88.4, 'umol/L', 'umol/L', 0), '718-7': (10.0, 'g/L', 'g/L', 0), '17861-6': (0.2495, 'mmol/L', 'mmol/L', 2)}


def build_lab(P, st, outdir, offset=0):
    W, org = st['words'], st['orgs']
    events = lab_events(P, offset=offset)
    if not events or (offset and len(events) < 3): return None
    dd = lambda iso: D(st, 'lab', iso)
    name = fmt_name(P.first, P.middle, P.last, st['name']['lab'])
    mrn = make_id(st['ids']['mrn_lab'], P.id, 'lab', st['key'])
    acc = make_id(st['ids']['lab'], P.id, 'lab', st['key'], offset)
    first_enc = next(e for e in P.R['Encounter'] if e['id'] == events[0]['enc'])
    prov = clean_name(next((p['individual'].get('display') for p in first_enc.get('participant', []) if p.get('individual')), 'Staff Physician'))
    doc = Doc(st, HEADER_TOP[st['header']])
    last_date = events[-1]['date'][:10]
    doc.kv([[(W['patient'], name), (W['lab_acc'], acc)], [(W['dob'], dd(P.dob)), ('Reported', dd(last_date))],
            [(W['sex'], P.sex.capitalize()), ('Status', W['lab_status'])], [(W['mrn'], mrn), (W['lab_ordering'], prov)]], boxed=(st['header'] != 'plain'), label_w=88)
    doc.fact([dict(type='patient_name', printed=name), dict(type='birth_date', printed=dd(P.dob), iso=P.dob), dict(type='gender', printed=P.sex.capitalize(), value=P.sex),
              dict(type='mrn', printed=mrn), dict(type='accession', printed=acc), dict(type='ordering_provider', printed=prov)])
    notes = '  '.join(x for x in (W['lab_specimen'], W['lab_note']) if x)
    if notes: doc.para(notes, size=st['size'] - 1.5, italic=True, gap=8)
    cols = [(W['lab_cols'][0], 205, 'l'), (W['lab_cols'][1], 72, 'r'), (W['lab_cols'][2], 70, 'l'), (W['lab_cols'][3], 98, 'l'), (W['lab_cols'][4], 40, 'c')]
    scale = (doc.R - doc.L) / sum(c[1] for c in cols); cols = [(a, b * scale, c) for a, b, c in cols]
    for ev in events:
        d = ev['date']; evacc = make_id(st['ids']['lab'], P.id, ev['enc'])
        doc.ensure(90)
        doc.rect(doc.L, doc.y - 5, doc.R - doc.L, 16, doc.col['accent'], None)
        doc.text(doc.L + 6, doc.y, f"{W['lab_event']}: {dd(d[:10])} {fmt_time(d)}      {W['lab_acc']} {evacc}", doc.fam['body'], st['size'], colors.white, bold=True)
        doc.y -= 24
        doc.fact([dict(type='collection_event', printed=f'{dd(d[:10])} {fmt_time(d)}', iso=d, accession=evacc)])
        panels = collections.OrderedDict((p, []) for p in PANEL_ORDER)
        for o in ev['obs']:
            c = next((x for x in o['code']['coding'] if x['system'] == 'http://loinc.org'), o['code']['coding'][0])
            code = c['code']; known = LAB.get(code)
            pname = known[1] if known else 'OTHER TESTS'
            printed = known[0] if known else (c['display'].split('[')[0].strip() or c['display'])
            v, u = o['valueQuantity']['value'], o['valueQuantity'].get('unit', '')
            lo, hi = ref_rng(code, P.sex); flag = flag_for(v, lo, hi); pu = PRINT_UNIT.get(u, u)
            conv = None
            if offset > 0 and code in SI and u in ('mg/dL', 'g/dL'):
                fac, pu, uc, dec = SI[code]; conv = dict(original_value=v, original_unit=u, factor=fac, to_unit=uc)
                f = (lambda x: None if x is None else x * fac); fm = lambda x: f'{x:.{dec}f}'
                shown, lo_p, hi_p = fm(v * fac), (None if lo is None else fm(lo * fac)), (None if hi is None else fm(hi * fac))
                rng_txt = '' if (lo is None and hi is None) else (f'< {hi_p}' if lo is None else (f'> {lo_p}' if hi is None else f'{lo_p} - {hi_p}'))
            else: shown, rng_txt = fmt(v), range_text(lo, hi)
            row = dict(cells=[printed, shown, pu, rng_txt, flag], bold=bool(flag), colors={4: RED} if flag else {},
                       facts=[dict(type='lab_result', system='LOINC', code=code, loinc_display=c['display'], printed_name=printed, value=v, value_printed=shown, ucum_unit=u, printed_unit=pu, si_conversion=conv,
                                   ref_low=lo, ref_high=hi, ref_printed=rng_txt, flag=flag, collected=d[:10], observation_id=o['id'])])
            panels[pname].append(row)
        for pname, rows in panels.items():
            if not rows: continue
            doc.ensure(70)
            doc.text(doc.L, doc.y, W['panel_names'][pname], doc.fam['head'], st['size'] + 0.5, doc.col['primary'], bold=True); doc.y -= 16
            doc.table(cols, rows)
    doc.ensure(30); doc.para(W['lab_end'], bold=True, size=st['size'] - 1, gap=2)
    hdr = dict(org=org['lab'], addr=org['lab_addr'], title=W['lab_title'], right=f"{W['lab_acc']}: {acc}",
               patient_line=f"{name}    {W['dob']} {dd(P.dob)}    {W['mrn']} {mrn}    {W['lab_acc']} {acc}")
    return finish(doc, P, st, outdir, 'lab_report_' + safe(acc), 'lab_report', hdr, f"{name}   {W['mrn']}: {mrn}   {W['lab_acc']}: {acc}",
                  extra=dict(accession=acc, printed_mrn=mrn, printed_name=name, reference_ranges_note='simplified adult ranges chosen by the renderer; flags derived; unknown tests have none'))
