"""docgen.common - read ANY Synthea patient generally (no heart-attack assumptions) + formatting helpers + fonts.

Episode = the patient's inpatient stay (preferably one with a same-day ER visit). Everything a document needs
(diagnoses, procedures, medications, labs, allergies, history, immunizations) is pulled from the patient's own record.
"""
import os
import json, re, os, glob, hashlib, collections, datetime
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = ROOT + '/synthea/output_batch/fhir'
SRCS = [SRC, ROOT + '/synthea/output_variety/fhir', ROOT + '/synthea/output_variety2/fhir']   # patients may live in any batch folder
OUTROOT = ROOT + '/layout_sets'
FD = 'C:/Windows/Fonts/'

# ------------------------------------------------------------------ fonts (Windows TrueType families)
FAMILY_FILES = {
    'Calibri': ('calibri.ttf', 'calibrib.ttf', 'calibrii.ttf', 'calibriz.ttf'),
    'Georgia': ('georgia.ttf', 'georgiab.ttf', 'georgiai.ttf', 'georgiaz.ttf'),
    'Verdana': ('verdana.ttf', 'verdanab.ttf', 'verdanai.ttf', 'verdanaz.ttf'),
    'Tahoma': ('tahoma.ttf', 'tahomabd.ttf', None, None),
    'Consolas': ('consola.ttf', 'consolab.ttf', 'consolai.ttf', 'consolaz.ttf'),
    'TimesNR': ('times.ttf', 'timesbd.ttf', 'timesi.ttf', 'timesbi.ttf'),
    'Trebuchet': ('trebuc.ttf', 'trebucbd.ttf', 'trebucit.ttf', 'trebucbi.ttf'),
    'Arial': ('arial.ttf', 'arialbd.ttf', 'ariali.ttf', 'arialbi.ttf'),
    'Candara': ('Candara.ttf', 'Candarab.ttf', 'Candarai.ttf', 'Candaraz.ttf'),
    'CourierNew': ('cour.ttf', 'courbd.ttf', 'couri.ttf', 'courbi.ttf'),
    'Constantia': ('constan.ttf', 'constanb.ttf', 'constani.ttf', 'constanz.ttf'),
    'Segoe': ('segoeui.ttf', 'segoeuib.ttf', 'segoeuii.ttf', 'segoeuiz.ttf'),
}
HANDS = {'Hand1': 'Inkfree.ttf', 'Hand2': 'segoepr.ttf', 'Hand3': 'BRADHITC.TTF'}
_registered = False


def register_fonts():
    global _registered
    if _registered: return
    for fam, files in FAMILY_FILES.items():
        base = files[0]
        pdfmetrics.registerFont(TTFont(fam, FD + base))
        for suffix, f in zip(('-Bold', '-Italic', '-BoldItalic'), files[1:]):
            pdfmetrics.registerFont(TTFont(fam + suffix, FD + (f or base)))
    for name, f in HANDS.items(): pdfmetrics.registerFont(TTFont(name, FD + f))
    _registered = True


def FN(family, bold=False, italic=False):
    return family + ('-BoldItalic' if bold and italic else '-Bold' if bold else '-Italic' if italic else '')


register_fonts()

# ------------------------------------------------------------------ text cleaning
TAGS = re.compile(r'\s*\((disorder|procedure|finding|situation|morphologic abnormality|substance|organism|observable entity|event|regime/therapy|qualifier value|body structure)\)\s*$')
MON = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def clean_display(s): return TAGS.sub('', s or '').strip()
def clean_name(s): return re.sub(r'\d+', '', s or '').strip()


def fmt_date(iso, kind):
    y, m, d = iso[:4], int(iso[5:7]), int(iso[8:10])
    return {'iso': f'{y}-{m:02d}-{d:02d}', 'us': f'{m:02d}/{d:02d}/{y}', 'dmy': f'{d:02d}-{MON[m - 1]}-{y}', 'long': f'{MONTHS[m - 1]} {d}, {y}',
            'us_short': f'{m}/{d}/{y[2:]}'}[kind]


def fmt_time(iso): return iso[11:16] if len(iso) > 15 else ''


def fmt_name(first, middle, last, kind):
    mi = (middle[0] + '.') if middle else ''
    return {'first_last': f'{first} {last}', 'last_comma_first': f'{last.upper()}, {first.upper()}' + (f' {mi.upper()}' if mi else ''),
            'first_mi_last': f'{first} {mi} {last}'.replace('  ', ' '), 'last_first_title': f'{last}, {first}' + (f' {mi}' if mi else '')}[kind]


def make_id(fmt, *seed):
    h = hashlib.md5('|'.join(map(str, seed)).encode()).hexdigest().upper()
    n = str(int(h[:12], 16))
    return fmt.format(h4=h[:4], h5=h[4:9], h6=h[9:15], n6=n[:6], n7=n[:7], n8=n[:8], n9=n[:9], n10=n[:10])


# ------------------------------------------------------------------ patient
class Pat:
    def __init__(self, key):
        self.key = key
        hits = [h for d in SRCS for h in glob.glob(os.path.join(d, key + '_*.json'))]
        assert len(hits) == 1, f'patient key {key} matches {len(hits)} files'
        self.path = hits[0]
        b = json.load(open(self.path, encoding='utf-8'))
        self.R = collections.defaultdict(list)
        self.byurl = {}
        for e in b['entry']:
            self.R[e['resource']['resourceType']].append(e['resource']); self.byurl[e.get('fullUrl')] = e['resource']
        self.pat = self.R['Patient'][0]
        n = self.pat['name'][0]
        self.first = clean_name(n['given'][0]); self.middle = clean_name(n['given'][1]) if len(n['given']) > 1 else ''; self.last = clean_name(n['family'])
        self.fhir_name = ' '.join(n['given'] + [n['family']])
        self.sex = self.pat['gender']; self.dob = self.pat['birthDate']; self.id = self.pat['id']

    def link(self, kind, *eids):
        return [r for r in self.R[kind] if any(r.get('encounter', {}).get('reference', '').endswith(e) for e in eids if e)]

    def med(self, r):
        m = r.get('medicationCodeableConcept') or self.byurl[r['medicationReference']['reference']]['code']
        return m['coding'][0]['code'], m['coding'][0]['display']

    def age_at(self, iso):
        return int(iso[:4]) - int(self.dob[:4]) - (iso[5:10] < self.dob[5:])

    @property
    def title(self): return 'Mr.' if self.sex == 'male' else 'Ms.'

    @property
    def pron(self): return ('He', 'his', 'him') if self.sex == 'male' else ('She', 'her', 'her')


# ------------------------------------------------------------------ medication wording (Synthea's dosage text is unusable)
ROUTES = [('sublingual', 'SL'), ('ophthalmic', 'ophthalmic'), ('inhal', 'inhaled'), ('prefilled syringe', 'SC'), ('injection', 'IV'), ('injectable', 'IV'),
          ('topical', 'topical'), ('cream', 'topical'), ('gel', 'topical'), ('patch', 'transdermal'), ('nasal', 'nasal'), ('rectal', 'PR'), ('oral', 'PO')]
PRN = ('acetaminophen', 'ibuprofen', 'hydrocodone', 'naproxen', 'albuterol', 'nitroglycerin', 'morphine')
STRENGTH = re.compile(r'(\d[\d.,]*\s*(?:MG|mg|ML|UNT|MCG|mcg|ACTUAT|MEQ)(?:\s*/\s*[\d.]*\s*[A-Za-z]+)?)')


def med_words(display, brand_names=True):
    """-> (printed name, dose, route, frequency, brand). Route/frequency are RENDERER CHOICES (Synthea only says 'Take as needed')."""
    low = display.lower()
    brand = (re.search(r'\[(.+?)\]', display) or [None, None])[1]
    base = re.sub(r'\s*\[.+?\]', '', display)
    base = re.sub(r'^(NDA\d+\s+|\d+\s*HR\s+|\d+(\.\d+)?\s*ML\s+|\d+\s*ACTUAT\s+)+', '', base).strip()
    m = STRENGTH.search(base)
    drug = base[:m.start()].strip() if m else base
    dose = m.group(1).strip() if m else ''
    form = base[m.end():].strip() if m else ''
    form = re.sub(r'\b(Oral|Extended Release|Metered Dose|Prefilled|Injectable|Solution|Tablet|Capsule|Injection|Syringe|Inhaler|Gel|Cream|Ophthalmic)\b', lambda x: x.group(1).lower(), form)
    route = next((r for k, r in ROUTES if k in low), 'PO')
    if any(k in low for k in PRN): freq = 'every 6 hours as needed' if route not in ('inhaled', 'SL') else 'as needed'
    elif route in ('IV', 'SC'): freq = 'once daily' if 'enoxaparin' in low else 'once'
    else: freq = 'once daily'
    drug_p = drug.replace('amLODIPine', 'amlodipine')
    name = (f'{drug_p} ({brand})' if (brand and brand_names) else drug_p).strip()
    printed = f'{name} {dose} {form}'.replace('  ', ' ').strip()
    return printed, dose or '1 dose', route, freq, brand


# ------------------------------------------------------------------ the episode
VAGUE = ('laboratory test', 'diagnostic assessment', 'consultation for treatment', 'emergency room admission', 'hospital admission', 'encounter for',
         'admission to', 'patient referral', 'medication reconciliation', 'review of systems', 'assessment of health and social care needs',
         'assessment using', 'screening', 'depression screening', 'alcohol use', 'follow-up', 'consultation', 'documentation')


def get_episode(P):
    enc = P.R['Encounter']
    cands = []
    for imp in (e for e in enc if e['class']['code'] == 'IMP'):
        d = imp['period']['start'][:10]
        er = next((e for e in enc if e['class']['code'] == 'EMER' and e['period']['start'][:10] == d), None)
        ids = [imp['id']] + ([er['id']] if er else [])
        score = sum(len(P.link(k, *ids)) for k in ('Condition', 'Procedure', 'MedicationRequest'))
        cands.append((er is not None, score, imp, er))
    if not cands: return None
    cands.sort(key=lambda c: (c[0], c[1]), reverse=True)
    _, _, imp, er = cands[0]
    ids = [imp['id']] + ([er['id']] if er else [])
    ep = dict(imp=imp, er=er, ids=ids, adm=imp['period']['start'], dis=imp['period']['end'])
    ep['adm_date'], ep['dis_date'] = ep['adm'][:10], ep['dis'][:10]
    ep['los'] = (datetime.date.fromisoformat(ep['dis_date']) - datetime.date.fromisoformat(ep['adm_date'])).days
    prov = next((p['individual'].get('display') for e in (imp, er) if e for p in e.get('participant', []) if p.get('individual')), 'Staff Physician')
    ep['attending'] = clean_name(prov)
    ep['reason'] = ''
    for e in (er, imp):
        for rc in ((e or {}).get('reasonCode') or []):
            disp = rc.get('coding', [{}])[0].get('display', '')
            if disp and not any(w in disp.lower() for w in ('transfer', 'referral', 'admission', 'review', 'assessment', 'screening')):
                ep['reason'] = clean_display(disp); break
        if ep['reason']: break
    # diagnoses: disorders linked to the stay; principal = the one matching the reason, else the most specific (longest) name
    conds = [c for c in P.link('Condition', *ids) if c['code']['coding'][0]['display'].endswith('(disorder)')]
    seen, dx = set(), []
    for c in conds:
        cc = c['code']['coding'][0]
        if cc['code'] in seen: continue
        seen.add(cc['code']); dx.append(dict(code=cc['code'], display=cc['display'], printed=clean_display(cc['display']), id=c['id']))
    dx.sort(key=lambda d: (d['printed'].lower() != ep['reason'].lower(), -len(d['printed'])))
    if not dx and ep['reason']:
        dx = [dict(code=None, display=ep['reason'], printed=ep['reason'], id=None)]
    if not ep['reason'] and dx: ep['reason'] = dx[0]['printed']
    for i, d in enumerate(dx): d['principal'] = (i == 0)
    ep['dx'] = dx
    # procedures: distinct, non-vague, in order
    pseen, procs = set(), []
    for p in P.link('Procedure', *ids):
        cc = p['code']['coding'][0]; pr = clean_display(cc['display'])
        if any(v in pr.lower() for v in VAGUE) or pr.lower() in pseen: continue
        pseen.add(pr.lower()); procs.append(dict(code=cc['code'], display=cc['display'], printed=pr, id=p['id'], start=(p.get('performedPeriod') or {}).get('start', ep['adm'])))
    ep['procs'] = procs[:15]
    # medications
    given, dc = [], []
    for r in P.link('MedicationRequest', *ids):
        code, disp = P.med(r)
        cat = (r.get('category') or [{}])[0].get('coding', [{}])[0].get('code', '')
        (dc if (r['status'] == 'active' and cat != 'inpatient') else given).append(dict(code=code, display=disp, id=r['id'], status=r['status'], category=cat))
    def uniq(xs):
        s, o = set(), []
        for x in xs:
            if x['code'] not in s: s.add(x['code']); o.append(x)
        return o
    ep['given'], ep['dc_meds'] = uniq(given), uniq(dc)
    ep['labs'] = [o for o in P.link('Observation', *ids) if o.get('valueQuantity') and o['category'][0]['coding'][0]['code'] == 'laboratory']
    ep['allergies'] = [dict(code=a['code']['coding'][0]['code'], display=a['code']['coding'][0]['display'], printed=clean_display(a['code'].get('text') or a['code']['coding'][0]['display']), id=a['id'])
                       for a in P.R['AllergyIntolerance']]
    hist, hs = [], set()
    for c in P.R['Condition']:
        cc = c['code']['coding'][0]
        if cc['display'].endswith('(disorder)') and c.get('onsetDateTime', '9')[:10] < ep['adm_date'] and c['clinicalStatus']['coding'][0]['code'] == 'active' and cc['code'] not in hs:
            hs.add(cc['code']); hist.append(dict(code=cc['code'], display=cc['display'], printed=clean_display(cc['display']), id=c['id'], onset=c.get('onsetDateTime', '')[:10]))
    ep['history'] = hist
    imm = []
    for i in sorted(P.R['Immunization'], key=lambda r: r.get('occurrenceDateTime', '')):
        v = i['vaccineCode']['coding'][0]
        imm.append(dict(code=v['code'], system='CVX', display=v['display'], date=i.get('occurrenceDateTime', '')[:10], id=i['id']))
    ep['immunizations'] = imm[-8:]
    return ep


# ------------------------------------------------------------------ lab events (a lab report can cover several collection dates)
def lab_events(P, max_events=5, min_rows=8, max_rows=44, offset=0):
    from collections import defaultdict
    by = defaultdict(list)
    for o in P.R['Observation']:
        if o.get('valueQuantity') and o['category'][0]['coding'][0]['code'] == 'laboratory':
            by[o['encounter']['reference'].split(':')[-1]].append(o)
    evs = [dict(enc=k, obs=v[:max_rows], date=v[0]['effectiveDateTime']) for k, v in by.items() if len(v) >= min_rows]
    evs.sort(key=lambda e: (-len(e['obs']), e['date']))
    evs = sorted(evs[offset:offset + max_events], key=lambda e: e['date'])
    return evs


# ------------------------------------------------------------------ imaging exams (episode first, then history)
IMG_KINDS = [('chest', 'cxr'), ('echocardiograph', 'echo'), ('angiograph', 'angio'), ('humerus', 'xray_ext'), ('clavicle', 'xray_ext'), ('bitewing', 'dental')]


def imaging_exams(P, ep, max_n=3):
    out = []
    for p in sorted(P.R['Procedure'], key=lambda r: (not any(r.get('encounter', {}).get('reference', '').endswith(i) for i in (ep['ids'] if ep else [])), (r.get('performedPeriod') or {}).get('start', ''))):
        disp = p['code']['coding'][0]['display']; low = disp.lower()
        if 'x-ray' not in low and 'echocardiograph' not in low and 'angiograph' not in low: continue
        kind = next((k for key, k in IMG_KINDS if key in low and ('x-ray' in low or key in ('echocardiograph', 'angiograph'))), None)
        if not kind: continue
        if kind in [o['kind'] for o in out]: continue
        out.append(dict(kind=kind, code=p['code']['coding'][0]['code'], display=disp, printed=clean_display(disp), id=p['id'],
                        start=(p.get('performedPeriod') or {}).get('start', '') or p.get('performedDateTime', ''),
                        enc=p.get('encounter', {}).get('reference', '').split(':')[-1]))
    pri = {'cxr': 0, 'echo': 1, 'angio': 2, 'xray_ext': 3, 'dental': 4}
    out.sort(key=lambda o: pri[o['kind']])
    return out[:max_n]


# ------------------------------------------------------------------ vitals and prior medications
VITAL_ORDER = [('85354-9', 'Blood pressure'), ('8867-4', 'Heart rate'), ('9279-1', 'Respiratory rate'), ('8302-2', 'Height'), ('29463-7', 'Weight'),
               ('39156-5', 'BMI'), ('72514-3', 'Pain score')]


def latest_vitals(P, ep):
    """Most recent value of each vital sign on record up to discharge (Synthea records them at routine visits, not in the ER)."""
    last = {}
    for o in sorted((o for o in P.R['Observation'] if o['category'][0]['coding'][0]['code'] == 'vital-signs' and o.get('effectiveDateTime', '9')[:10] <= ep['dis_date']),
                    key=lambda o: o['effectiveDateTime']):
        last[o['code']['coding'][0]['code']] = o
    out = []
    for code, label in VITAL_ORDER:
        o = last.get(code)
        if not o: continue
        d = o['effectiveDateTime'][:10]
        if code == '85354-9':
            comp = {x['code']['coding'][0]['code']: x['valueQuantity']['value'] for x in o.get('component', [])}
            sys_, dia = comp.get('8480-6'), comp.get('8462-4')
            if sys_ is None or dia is None: continue
            out.append(dict(code=code, label=label, value=f'{round(sys_)}/{round(dia)}', unit='mmHg', date=d, id=o['id'], systolic=sys_, diastolic=dia))
        else:
            vq = o['valueQuantity']; u = vq.get('unit', '')
            out.append(dict(code=code, label=label, value=(f"{vq['value']:.1f}" if code in ('29463-7', '39156-5', '8302-2') else f"{vq['value']:.0f}"),
                            unit={'{score}': '/10', 'kg/m2': 'kg/m2'}.get(u, u), date=d, id=o['id'], raw=vq['value']))
    return out


def prior_meds(P, ep, months=13):
    """Distinct prescriptions in the ~13 months before admission (Synthea marks chronic refills 'completed', so status cannot be used)."""
    cutoff = (datetime.date.fromisoformat(ep['adm_date']) - datetime.timedelta(days=int(months * 30.5))).isoformat()
    out, seen = [], set()
    for r in sorted(P.R['MedicationRequest'], key=lambda r: r['authoredOn']):
        if cutoff <= r['authoredOn'][:10] < ep['adm_date'] and r.get('encounter', {}).get('reference', '').split(':')[-1] not in ep['ids']:
            code, disp = P.med(r)
            if code not in seen: seen.add(code); out.append(dict(code=code, display=disp, id=r['id']))
    return out


# ------------------------------------------------------------------ planted conflicts (brief P3.4: "different DOB, different medication dose", name-spelling variants)
def plant(P):
    """Deterministic per patient. EVERY patient gets a misspelled surname on the insurance document; then exactly one of:
    DOB conflict on the insurance document (even hash) or medication-dose conflict on the intake form (odd hash).
    Authoritative values (used by the conflict policy): registration/intake > discharge summary > other. Truth files record every plant."""
    h = int(hashlib.md5((P.id + 'plant').encode()).hexdigest()[:8], 16)
    last = P.last; i = 2 + h % max(1, len(last) - 4) if len(last) >= 5 else None
    var_last = (last[:i] + last[i + 1:]) if i is not None else last + last[-1]
    d = datetime.date.fromisoformat(P.dob)
    wrong = datetime.date(d.year, d.day, d.month) if (d.day <= 12 and d.day != d.month) else d + datetime.timedelta(days=1)
    return dict(var_last=var_last, kind='dob' if h % 2 == 0 else 'dose', wrong_dob=wrong.isoformat())
