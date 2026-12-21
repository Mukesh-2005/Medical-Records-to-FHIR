"""docgen.docs_nursing - HANDWRITTEN-STYLE nursing progress notes (brief P3.1 lists "handwritten nursing notes").
What is REAL (from the patient's Synthea record): admission/discharge times, principal diagnosis + code, allergies, history conditions,
medications given (RxNorm), procedures (SNOMED), latest vital-sign values, discharge-med count.
What is INJECTED on purpose (flagged source='renderer_generated'; Synthea has no nursing notes): the free-text wording, the symptom
"c/o CP", negations ("denies SOB"), a family-history line (experiencer = someone else), one misspelled drug, brand-name drug use,
abbreviations (CP, SOB, HTN, MI, CXR, ECG, d/c). These feed the Stage-4 terminology stress set and the ConText (negation) test.
Layouts: L1 header on every page, L2 header only on page 1 (headerless continuation), L3 compact header. Time/date formats follow the style pack.
"""
import os, sys, re, random, hashlib, json, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from common import *
from styles import D
from pager import Doc, HEX
from docs_lab import HEADER_TOP, safe

TITLE = {'L1': 'NURSING PROGRESS NOTES', 'L2': 'Nursing Notes - Shift Record', 'L3': 'RN CHART NOTES'}
INK = {'L1': '#1a2f8a', 'L2': '#262626', 'L3': '#5a1a1a'}
HSIZE = {'Hand1': 12.5, 'Hand2': 10.5, 'Hand3': 13.5}
RULE_COL = {'L1': '#9bb7e0', 'L2': '#c9c9c9', 'L3': '#d9b8b8'}
NURSES = ['M. Alvarez', 'J. Okeke', 'T. Nguyen', 'R. Brennan', 'S. Kowalski', 'D. Haddad', 'L. Petrov', 'A. Mbeki']
HIST_ABBR = [('hypertension', 'HTN'), ('diabetes', 'DM'), ('myocardial infarction', 'MI'), ('heart failure', 'CHF'), ('chronic obstructive', 'COPD'), ('coronary', 'CAD'), ('hyperlipidemia', 'HLD')]
PROC_ABBR = [('electrocardiograph', 'ECG'), ('x-ray of chest', 'CXR'), ('chest x-ray', 'CXR'), ('echocardiograph', 'echo'), ('oxygen', 'O2 by mask')]
DX_ABBR = [('ST segment elevation myocardial infarction', 'STEMI'), ('myocardial infarction', 'MI'), ('congestive heart failure', 'CHF'), ('heart failure', 'CHF')]


def tfmt(st, dt):
    if st['key'] == 'L1': return dt.strftime('%H:%M')
    if st['key'] == 'L2': return dt.strftime('%I:%M %p').lstrip('0')
    return dt.strftime('%H%M')


def misspell(w, rng):
    """swap two inner letters (a typical handwriting/typing error); keeps first and last letter"""
    if len(w) < 6: return w
    i = rng.randrange(2, len(w) - 2); return w[:i] + w[i + 1] + w[i] + w[i + 2:]


def short_name(display):
    printed, dose, route, freq, brand = med_words(display, False)
    name = printed.split(dose)[0].strip() if dose and dose in printed else printed
    name = re.sub(r'\s*/\s*', '/', name).strip()
    return name, dose, route, brand


def build_nursing(P, st, outdir, ep=None):
    ep = ep or get_episode(P)
    if not ep: return None
    key = st['key']; hand = st['fonts']['hand']; hsize = HSIZE[hand]; ink = HEX(INK[key])
    rng = random.Random(int(hashlib.md5((P.id + key + 'nursing').encode()).hexdigest()[:8], 16))
    org = st['orgs']; dd = lambda iso: D(st, 'intake', iso)
    mrn = make_id(st['ids']['mrn_hosp'], P.id, 'hosp', key)
    nurse = rng.choice(NURSES)
    t0 = datetime.datetime.fromisoformat(((ep['er'] or ep['imp'])['period']['start']))
    t_end = datetime.datetime.fromisoformat(ep['imp']['period']['end'])
    reason = ep['reason']; low = reason.lower()
    cardiac = any(k in low for k in ('myocardial', 'heart', 'coronary', 'cardiac'))
    hist_txt = ' '.join(h['display'].lower() for h in ep['history']) + ' ' + low
    entries = []    # each: dict(dt, tokens[(text, fact|None)], signed)
    T = lambda text, **f: (text, dict(f) if f else None)
    # ---------------- entry 1: arrival / admission assessment
    tk = [T('Pt arrived via ER.')]
    if cardiac: tk += [T('c/o CP', type='symptom', expansion='chest pain', source='renderer_generated'), T('.')]
    dx = ep['dx'][0] if ep['dx'] else None
    if dx:
        ab = next((a for k, a in DX_ABBR if k in dx['display'].lower()), None)
        tk += [T('Admit dx:'), T(ab or dx['printed'], type='condition', system='SNOMED', code=dx['code'], fhir_display=dx['display'], resource_id=dx['id'], abbreviation=bool(ab), expansion=dx['printed'], context='current'), T('.')]
    vit = {v['code']: v for v in latest_vitals(P, ep)}
    vparts = []
    for code, lab in (('85354-9', 'BP'), ('8867-4', 'HR'), ('9279-1', 'RR')):
        v = vit.get(code)
        if v: vparts.append(T(f"{lab} {v['value']}", type='vital', system='LOINC', code=code, value=v['value'], unit=v['unit'], resource_id=v['id'],
                              note=f"value from the latest routine visit on {v['date']}; the hour of measurement is invented", source='record_value_invented_time'))
    if vparts:
        tk += [T('VS:')]
        for i, p in enumerate(vparts): tk += [p, T(',' if i < len(vparts) - 1 else '.')]
    al = ep['allergies']
    if al:
        tk += [T('Allergies:')]
        for i, a in enumerate(dict.fromkeys(x['printed'] for x in al)):
            aa = next(x for x in al if x['printed'] == a); tk += [T(a, type='allergy', system='SNOMED', code=aa['code'], fhir_display=aa['display'], resource_id=aa['id']), T(',' if i < len(set(x['printed'] for x in al)) - 1 else '.')]
    else: tk += [T('NKDA', type='allergy', none_recorded=True, expansion='no known drug allergies'), T('.')]
    hh = 0
    for h in ep['history']:
        ab = next((a for k, a in HIST_ABBR if k in h['display'].lower()), None)
        if ab and hh < 2: tk += [T(f'Hx {ab}', type='condition', system='SNOMED', code=h['code'], fhir_display=h['display'], resource_id=h['id'], abbreviation=True, expansion=h['printed'], context='historical'), T('.')]; hh += 1
    entries.append(dict(dt=t0, tokens=tk))
    # ---------------- entry 2: medications given
    tk = []; gi = ep['given'][:3]
    for i, m in enumerate(gi):
        name, dose, route, brand = short_name(m['display'])
        shown, flag = name, {}
        if i == 0 and brand: shown, flag = brand, dict(brand_used=True, generic=name)
        elif i == 1 and len(name) > 6: shown, flag = misspell(name, rng), dict(misspelled=True, intended=name)
        tk += [T(shown, type='medication', system='RxNorm', code=m['code'], fhir_display=m['display'], resource_id=m['id'], source='record_code_invented_wording', **flag), T(f'{dose} {route} given.')]
    if tk: entries.append(dict(dt=t0 + datetime.timedelta(minutes=25 + rng.randrange(0, 15)), tokens=tk))
    # ---------------- entry 3: tests done + negations + family history
    tk = []
    for p in ep['procs'][:6]:
        ab = next((a for k, a in PROC_ABBR if k in p['display'].lower()), None)
        if ab and not any(f and f.get('abbr') == ab for _, f in tk): tk += [T(ab, type='procedure', system='SNOMED', code=p['code'], fhir_display=p['display'], resource_id=p['id'], abbr=ab, abbreviation=True), T('done.')]
    if not any(k in hist_txt for k in ('heart failure', 'chronic obstructive')): tk += [T('Denies SOB', type='negated_finding', expansion='shortness of breath', expected='NOT a patient condition (negated)', source='renderer_generated'), T(',')]
    tk += [T('no N/V', type='negated_finding', expansion='nausea / vomiting', expected='NOT a patient condition (negated)', source='renderer_generated'), T('.')]
    tk += [T('Fam hx: father w/ MI', type='family_history', expansion='father had myocardial infarction', expected='NOT a patient condition (experiencer = father)', source='renderer_generated'), T('.')]
    entries.append(dict(dt=t0 + datetime.timedelta(hours=2, minutes=rng.randrange(5, 40)), tokens=tk))
    # ---------------- entry 4: discharge
    nd = len(ep['dc_meds'])
    tk = [T("Pt d/c'd home.")]
    if nd: tk += [T(f'Reviewed {nd} d/c meds', type='discharge_med_count', value=nd, source='derived_from_record'), T('w/ pt.')]
    entries.append(dict(dt=t_end, tokens=tk))

    # ---------------- layout the handwriting lines (fact phrases never split across lines)
    Wd, Ht = letter; L, R = 40, Wd - 40; LEAD = 19.5; COLX = L + (66 if key != 'L2' else 74); TEXTW = R - COLX - 8
    lines = []
    for e in entries:
        words = []
        for text, f in e['tokens']:
            if f is None and text in (',', '.'):
                if words: words[-1] = (words[-1][0] + text, words[-1][1])
                else: words.append((text, None))
            elif f is None: words += [(w, None) for w in text.split()]
            else: f['printed'] = text; words.append((text, f))
        cur, curf = '', []
        first = True; rows = []
        for w, f in words:
            trial = (cur + ' ' + w).strip()
            if cur and stringWidth(trial, hand, hsize) > TEXTW: rows.append((cur, curf)); cur, curf = w, ([f] if f else [])
            else: cur = trial; curf = curf + ([f] if f else [])
        if cur: rows.append((cur, curf))
        sig = f'{nurse}, RN'
        rows.append(('~SIG~' + sig, [dict(type='signature_nurse', printed=sig, source='renderer_generated')]))
        for i, (txt, fs) in enumerate(rows):
            lines.append(dict(text=txt, facts=fs, lead=(e['dt'] if i == 0 else None)))
        lines.append(dict(text='', facts=[], lead=None))     # blank ruled line between entries
    # ---------------- paginate
    doc = Doc(st, HEADER_TOP[st['header']])
    BOT = 62
    def cap(first): return int((Ht - (doc.first_top if first else doc.cont_top) - 14 - BOT) // LEAD)
    pages, i = [], 0
    while i < len(lines):
        n = cap(not pages); pages.append(lines[i:i + n]); i += n
    while pages and not any(l['text'] for l in pages[-1]): pages.pop()
    total = len(pages)
    pdf = os.path.join(outdir, 'nursing_notes_' + safe(mrn) + '.pdf'); os.makedirs(outdir, exist_ok=True)
    c = canvas.Canvas(pdf, pagesize=letter); c.setTitle(TITLE[key])
    info = dict(org=org['hospital'], addr=f"Inpatient Nursing Unit  -  {org['hosp_addr'].split('|')[-1].strip()}", title=TITLE[key], right=f'MRN {mrn}',
                patient_line=f"{P.last}, {P.first}    {st['words']['dob']} {dd(P.dob)}")
    facts = []
    def hw(x, y, text, size=None, scale=1.0):
        c.saveState(); c.translate(x + rng.uniform(-0.9, 0.9), y + rng.uniform(-0.8, 0.8)); c.rotate(rng.uniform(-0.9, 0.9)); c.setFont(hand, (size or hsize) * scale); c.setFillColor(ink); c.drawString(0, 0, text); c.restoreState()
    for pn, rows in enumerate(pages, 1):
        doc._header(c, info, pn, 'first' if pn == 1 else 'continuation')
        top = Ht - (doc.first_top if pn == 1 else doc.cont_top) - 8
        # ruled paper + margin line
        c.setStrokeColor(HEX(RULE_COL[key])); c.setLineWidth(0.5)
        for r in range(len(rows) + 1): c.line(L, top - (r + 1) * LEAD + 4, R, top - (r + 1) * LEAD + 4)
        c.setStrokeColor(HEX('#c06060' if key != 'L2' else '#888888')); c.setLineWidth(0.8); c.line(COLX - 6, top + 4, COLX - 6, top - (len(rows) + 1) * LEAD + 4)
        for r, ln in enumerate(rows):
            y = top - (r + 1) * LEAD + 8
            if ln['lead'] is not None:
                ds, ts = dd(ln['lead'].date().isoformat()), tfmt(st, ln['lead'])
                hw(L + 2, y + 6, ds, hsize - 3.2); hw(L + 2, y - 6, ts, hsize - 0.5)
                facts += [dict(type='entry_date', printed=ds, iso=ln['lead'].date().isoformat(), page=pn), dict(type='entry_time', printed=ts, iso=ln['lead'].isoformat(), page=pn)]
            if ln['text'].startswith('~SIG~'): hw(COLX + 60, y, ln['text'][5:], hsize + 2, 1.0)
            elif ln['text']: hw(COLX, y, ln['text'])
            for f in ln['facts']:
                f = dict(f); f['page'] = pn; facts.append(f)
        doc._footer(c, f"{P.last}, {P.first}   MRN {mrn}   {TITLE[key]}", pn, total); c.showPage()
    c.save()
    truth = dict(pdf=os.path.basename(pdf), document_type='nursing_note', layout=key, total_pages=total, source_file=os.path.basename(P.path),
                 patient=dict(fhir_id=P.id, fhir_name=P.fhir_name, birth_date=P.dob, gender=P.sex), printed_name=f'{P.last}, {P.first}', mrn=mrn,
                 page_info=[dict(page=i + 1, role='first' if i == 0 else 'continuation', marker=st['marker'].format(x=i + 1, y=total),
                                 title_words_on_page=(i == 0 or st['cont'] in ('full', 'compact'))) for i in range(total)],
                 notes=dict(handwriting=f'{hand} font, jittered per line', injected='free-text wording, symptom, negations, family history, one misspelled drug, brand use, abbreviations - all flagged renderer_generated or in the fact flags',
                            vitals='values are the patient latest routine-visit vitals (Synthea records no vitals during the stay); hour of measurement invented', nurse='invented', no_fax_cover='nursing notes travel loose in the chart'),
                 facts=facts)
    json.dump(truth, open(pdf[:-4] + '.truth.json', 'w', encoding='utf-8'), indent=1)
    return pdf, truth
