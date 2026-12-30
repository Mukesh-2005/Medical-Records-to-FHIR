"""Phase 4, reading more patient identity formats: the INVENTED test (docs/phase4_identity_formats_design.md, section 4, with the owner's added cases of 2026-12-25).

    python tools/ood/identity_formats_test.py --seed <the owner's seed> [--pages 300]

Every name, date and number is made up by the program from the seed. Counts only. Committed before the owner gives the seed; run once with it.
Families: birth dates and record numbers in varied formats and layouts; traps (event dates, staff names, other numbers); packets with one page of the right or of another patient."""
import argparse
import collections
import datetime
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import identity_formats_p4 as F
from identity_formats_p4 import I

MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
BIRTH_LABELS = ['DOB:', 'D.O.B.:', 'Date of Birth:', 'Birth Date:', 'Birthdate:', 'DOB', 'Date of birth', 'Born:']
NUMBER_LABELS = ['MRN:', 'MRN #:', 'MRN', 'Medical Record No.:', 'Medical Record Number:', 'Medical Record #:', 'Med Rec No:', 'MR#:', 'MR No.:', 'Chart #:', 'Chart No:', 'Chart Number:',
                 'Patient #:', 'Patient ID:', 'Patient No.:', 'Record #:', 'Hospital Number:', 'Hospital No.:', 'Unit Number:', 'Patient Identifier:']
EVENTS = ['Exam Date:', 'Visit Date:', 'Printed:', 'Print Date:', 'Date of Visit:', 'Date of Service:', 'Reported:', 'Collected:', 'Admission Date:', 'Date printed:', 'Seen on']
OTHER_NUMBERS = ['Account No:', 'Account #:', 'Claim No:', 'Claim Number:', 'Visit No:', 'Visit #:', 'Encounter #:', 'Order #:', 'Policy No:', 'Phone:', 'Tel:', 'Claim Record No:', 'Accession No.:']
STAFF = ['Dr. {n}', '{n}, MD', '{n} RN', 'Nurse {n}', 'Attending {n}', 'Attending Physician: {n}', 'Ordered by: {n}', 'Signed by {n}', 'Provider: {n}', 'Radiologist {n}', 'Nurse: {n}']
FILLER_TEXT = ['Seen in clinic for follow up.', 'No new complaints today.', 'Continue the present plan.', 'Return if the cough gets worse.']
NOISE = {'0': 'O', '1': 'l', '5': 'S', 'a': 'o', 'e': 'c', 'i': 'l', 'n': 'm', ':': '.', 'r': 'n'}
# formats with a readable four-digit year that can only be read one way
FULL = {
    'yyyy-mm-dd': lambda d: d.isoformat(), 'yyyy/mm/dd': lambda d: d.strftime('%Y/%m/%d'), 'yyyy.mm.dd': lambda d: d.strftime('%Y.%m.%d'),
    'dd-MON-yyyy': lambda d: f'{d.day:02d}-{MON[d.month - 1].upper()}-{d.year}', 'dd-Mon-yyyy': lambda d: f'{d.day:02d}-{MON[d.month - 1]}-{d.year}',
    'dd/Mon/yyyy': lambda d: f'{d.day:02d}/{MON[d.month - 1]}/{d.year}', 'd.Mon.yyyy': lambda d: f'{d.day}.{MON[d.month - 1]}.{d.year}',
    'ddMONyyyy': lambda d: f'{d.day:02d}{MON[d.month - 1].upper()}{d.year}', 'Mon-dd-yyyy': lambda d: f'{MON[d.month - 1]}-{d.day:02d}-{d.year}',
    'd Mon yyyy': lambda d: f'{d.day} {MON[d.month - 1]} {d.year}', 'Month d, yyyy': lambda d: f'{LONG[d.month - 1]} {d.day}, {d.year}', 'dd Month yyyy': lambda d: f'{d.day:02d} {LONG[d.month - 1]} {d.year}',
    'yyyymmdd': lambda d: d.strftime('%Y%m%d')}
SPACED = {'dd / mm / yyyy': lambda d: f'{d.day:02d} / {d.month:02d} / {d.year}', 'mm - dd - yyyy': lambda d: f'{d.month:02d} - {d.day:02d} - {d.year}'}
SHORT = {'dd/mm/yy': lambda d: f'{d.day:02d}/{d.month:02d}/{d.year % 100:02d}', 'mm/dd/yy': lambda d: f'{d.month:02d}/{d.day:02d}/{d.year % 100:02d}',
         'dd-MON-yy': lambda d: f'{d.day:02d}-{MON[d.month - 1].upper()}-{d.year % 100:02d}'}
KNOWN_TWO_WAYS = {'dd/mm/yyyy': lambda d: f'{d.day:02d}/{d.month:02d}/{d.year}', 'mm/dd/yyyy': lambda d: f'{d.month:02d}/{d.day:02d}/{d.year}'}


def name(r):
    part = lambda: ''.join(r.choice('bdfgklmnprstvz') + r.choice('aeiou') for _ in range(r.randint(2, 3))) + r.choice('nrlsk')
    return part().capitalize(), part().capitalize()


def show_name(r, who):
    given, family = who['name']
    return r.choice([f'{given} {family}', f'{family}, {given}', f'{family}, {given}'.upper()])


def number(r, shape=None):
    """-> (as printed, normalised, shape): `shape` = (letters, separator, group sizes)."""
    if shape is None:
        letters = ''.join(r.choice('ABCDEFGHJKLMNPRSTVWXYZ') for _ in range(r.choice([0, 0, 1, 1, 2, 3, 4])))
        groups = r.choice([[n] for n in range(5, 11)] + [[2, 2, 2], [3, 3, 3], [4, 4], [3, 4], [2, 3, 3]])
        if letters in F.NOT_A_PREFIX:
            letters = 'QX'
        shape = (letters, r.choice(['-', '-', '/', '.', '', ' ']) if letters else '', groups, r.choice(['-', ' ', '.']) if not letters else '-')
    letters, lead, groups, sep = shape
    while True:
        parts = [''.join(r.choice('0123456789') for _ in range(g)) for g in groups]
        if letters and lead == ' ' and len(parts) > 1:
            sep = ' '
        printed = letters + lead + sep.join(parts)
        if not (len(parts) == 3 and all(len(p) == 2 for p in parts) and any(F._valid(2000, int(a), int(b)) for a, b in ((parts[0], parts[1]), (parts[1], parts[0]), (parts[1], parts[2])))):
            return printed, (letters + ''.join(parts)).lower(), (letters, lead, groups, sep)


OWN_LABEL = ['MRN', 'MR', 'ID', 'PID', 'PT', 'CH', 'REC', 'NO']


def own_label_number(r):
    """A number that carries a label word inside it ("MRN12345678", "MRN-1234567"): the form the first run's test lacked (I182)."""
    return number(r, (r.choice(OWN_LABEL[:1] * 4 + OWN_LABEL), r.choice(['', '', '', '-', ' ', '.', '/']), [r.choice([6, 7, 8, 9])], '-'))


def birth(r, two_ways=None):
    while True:
        d = datetime.date(1925, 1, 1) + datetime.timedelta(days=r.randint(0, 29000))
        if two_ways is None or two_ways == (d.day <= 12 and d.day != d.month):
            return d


def event(r):
    return datetime.date(2015, 1, 1) + datetime.timedelta(days=r.randint(0, 3600))


def person(r, two_ways=None):
    printed, norm, shape = number(r)
    return dict(name=name(r), born=birth(r, two_ways), number=printed, norm=norm, shape=shape)


def noisy(r, text):
    """One character misread, as a scan does; no digit becomes another digit."""
    places = [i for i, c in enumerate(text) if c in NOISE]
    if not places:
        return text
    i = r.choice(places)
    return text[:i] + NOISE[text[i]] + text[i + 1:]


def page(r, who, date_text, layout=None):
    """One page of a patient -> (text, layout)."""
    label, num, nm = r.choice(BIRTH_LABELS), f"{r.choice(NUMBER_LABELS)} {r.choice(['', '', '', 'ID '])}{who['number']}", show_name(r, who)
    layout = layout or r.choice(['lines', 'two fields', 'caption row', 'footer'])
    ev = lambda: f"{r.choice(EVENTS)} {r.choice(list(FULL.values()))(event(r))}"
    if layout == 'lines':
        out = [f'Patient Name: {nm}', f'{label} {date_text}', num, ev()]
    elif layout == 'two fields':
        out = [f"Patient Name: {nm}   {r.choice(OTHER_NUMBERS[:7])} {r.randint(10**5, 10**7)}", f'{label} {date_text}   {ev()}', f"{num}   Ordered By: Dr. {' '.join(name(r))}"]
    elif layout == 'caption row':
        out = ['MRN / DOB', f"{who['number']} / {date_text}"]
    else:
        out = [ev(), f'{label} {date_text}', f'{nm} {num} Page 1 of 2']
    return '\n'.join(['CLINICAL NOTE'] + out + r.sample(FILLER_TEXT, 2)), layout


def reading(seed, n):
    """Dates and numbers read, by format."""
    r, C = random.Random(f'{seed}-read'), collections.defaultdict(collections.Counter)
    for i in range(n):
        for kind, table in (('one reading', FULL), ('two readings, new form', SPACED), ('two-digit year', SHORT)):
            fmt = r.choice(sorted(table))
            who = person(r)
            text, layout = page(r, who, table[fmt](who['born']))
            noise = i % 5 == 4
            c = F.read_identity(noisy(r, text) if noise else text)
            true, tag = who['born'].isoformat(), 'with noise' if noise else 'clean'
            dates = c['dobs'] + c['weak']
            row = C[tag, 'birth date']
            row['all'] += 1
            row['right'] += bool(dates) and all(true in s for s in dates)
            row['wrong'] += any(true not in s for s in dates)
            C['by format, ' + tag, fmt].update(all=1, right=int(bool(dates) and all(true in s for s in dates)))
            ids = {v for _, v in c['ids']}
            row = C[tag, 'record number']
            row['all'] += 1
            row['right'] += ids == {who['norm']}
            row['wrong'] += bool(ids - {who['norm']})
            C['by layout, ' + tag, layout].update(all=1, right=int(ids == {who['norm']}))
    return C


def own_labels(seed, n):
    """Numbers that carry a label inside them: what today's reader reads must come back with the same value; what it does not read may be read with or without the letters."""
    r, C = random.Random(f'{seed}-own-label'), collections.defaultdict(collections.Counter)
    for _ in range(n):
        printed, norm, shape = own_label_number(r)
        for label in r.sample(NUMBER_LABELS, 4):
            who = dict(person(r), number=printed)
            text = r.choice([f"{label} {printed}\nDOB: {who['born'].isoformat()}\n", f"{who['name'][0]} {who['name'][1]} {label} {printed} Page 1 of 2\n", f"MRN / DOB\n{printed} / {who['born'].isoformat()}\n"])
            was, now = {v for _, v in I.read_identity(text)['ids']}, {str(v) for _, v in F.read_identity(text)['ids']}
            row = C["read by today's reader" if was else 'not read today']
            row['all'] += 1
            row['another value'] += bool(was - now) or bool(now - {norm, norm[len(shape[0]):]})
            row['not read'] += not now
    return C


def traps(seed, n):
    """Lines that must give no identity value: how many values were taken."""
    r, C = random.Random(f'{seed}-traps'), collections.defaultdict(collections.Counter)

    def put(family, bad):
        C[family].update(all=1, taken=int(bool(bad)))

    for _ in range(n):
        d, fmt = event(r), FULL[r.choice(sorted(FULL))]
        gap = r.choice(['', 'not recorded', '____'])
        c = F.read_identity(f'MRN: 1234567\nDOB: {gap}  {r.choice(EVENTS)} {fmt(d)}\n')
        put('event date after an empty birth label', c['dobs'] or c['weak'])
        b = birth(r)
        c = F.read_identity(f"MRN   {r.choice(['Exam Date', 'Visit Date', 'Print Date'])}   Date of Birth\n1234567   {d.isoformat()}   {b.isoformat()}\n")
        put('event date beside the birth date in a caption row', any(b.isoformat() not in s for s in c['dobs']))
        c = F.read_identity(f"{r.choice(['Mother', 'Father', 'Spouse', 'Guardian'])} DOB: {fmt(b)}\n")
        put("a relative's birth date", c['dobs'] or c['weak'])
        staff = r.choice(STAFF).format(n=' '.join(name(r)))
        c = F.read_identity(r.choice([f'{staff} MRN: 1234567\n', f'{staff}\nMRN: 1234567\nDOB: {fmt(b)}\n', f'{staff} Chart #: H-1234567\n']))
        put('staff name', c['names'])
        label = r.choice(OTHER_NUMBERS)
        value = r.choice([number(r)[0], f'{r.randint(200, 999)}-{r.randint(200, 999)}-{r.randint(1000, 9999)}', f'({r.randint(200, 999)}) {r.randint(200, 999)}-{r.randint(1000, 9999)}'])
        c = F.read_identity(f'DOB: {fmt(b)}\n{label} {value}\n')
        put('account, claim, visit or phone number', c['ids'])
        c = F.read_identity(f"{r.choice(NUMBER_LABELS)} {r.choice(['', 'not given '])}{r.choice(OTHER_NUMBERS)} {value}\nDOB: {fmt(b)}\n")
        put('another number after an empty record label', c['ids'])
        c = F.read_identity(f'{r.choice(NUMBER_LABELS)} {d.strftime(r.choice(["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y"]))}\n')
        put('a date after a record label', c['ids'])
        c = F.read_identity(f'{r.choice(NUMBER_LABELS)} {r.randint(1, 9999)}\n')
        put('a number under five digits', c['ids'])
        c = F.read_identity(f'{r.choice(NUMBER_LABELS)} {r.randint(200, 999)}-{r.randint(200, 999)}-{r.randint(1000, 9999)}\n')
        put('a phone number after a record label', c['ids'])
    return C


def verdict_of(r, who, test_page):
    """The verdict on the test page with the new reader. When it is held back and today's reader holds the same page back too, ', today too' is added: that is not this change's doing."""
    header = r.random() < 0.5                          # half the packets repeat one header line on every page, half name their patient differently from page to page
    F.install()
    now = _verdict(who, test_page, header)
    F.uninstall()
    before = _verdict(who, test_page, header)
    return now + (', today too' if now in HELD and before in HELD else '')


HELD = ('conflict', 'quarantined')


def _verdict(who, test_page, header):
    """A packet: four pages of `who` as today's reader reads them, and the test page as a document of its own."""
    (given, family), born, num = who['name'], who['born'].isoformat(), who['number']
    own = [f'Patient Name: {given} {family}\nDate of Birth: {born}\nMRN: {num}\n', f'Patient: {family}, {given}\nDOB: {born}\nPatient ID: {num}\n',
           f'Name: {given} {family}\nBirth date: {born}\nChart No: {num}\n', f'{given} {family} DOB {born}\nMedical record no: {num}\n']
    pages = [dict(page=i + 1, doc_id=f'D{i}', text=f'Page {i + 1} of the record\n{own[0 if header else i]}{FILLER_TEXT[i]}\n') for i in range(4)] + [dict(page=5, doc_id='D9', text=test_page)]
    return I.analyse(pages)['verdict'][5]


def packets(seed, n):
    r, C = random.Random(f'{seed}-packets'), collections.defaultdict(collections.Counter)
    try:
        for i in range(n):
            for family, table, two in (('right: one reading', FULL, None), ('right: day and month can be swapped, new form', dict(SPACED, **SHORT), True), ('right: two-digit year', SHORT, None)):
                who = person(r, two)
                text, _ = page(r, who, table[r.choice(sorted(table))](who['born']))
                C[family + (', with noise' if i % 5 == 4 else '')][verdict_of(r, who, noisy(r, text) if i % 5 == 4 else text)] += 1
            who = person(r)
            there = dict(who)                                                      # the same person at another hospital: a number of another shape
            while there['shape'][0] == who['shape'][0] and sum(there['shape'][2]) == sum(who['shape'][2]):
                there['number'], there['norm'], there['shape'] = number(r)
            C['right: same patient, another hospital\'s number'][verdict_of(r, who, page(r, there, FULL[r.choice(sorted(FULL))](who['born']))[0])] += 1
            C['right: only another hospital\'s number on the page'][verdict_of(r, who, f"CLINICAL NOTE\nChart #: {there['number']}\n{FILLER_TEXT[0]}\n")] += 1
            C['right: other dates, staff and numbers only'][verdict_of(r, who, '\n'.join(['CLINICAL NOTE', f"{r.choice(EVENTS)} {FULL[r.choice(sorted(FULL))](event(r))}",
                r.choice(STAFF).format(n=' '.join(name(r))), f'{r.choice(OTHER_NUMBERS)} {number(r)[0]}', FILLER_TEXT[1]]))] += 1
            who = person(r)                                                        # numbers that carry their own label (I182): the right patient, and another one of the same hospital
            who['number'], who['norm'], who['shape'] = own_label_number(r)
            C['right: a label inside the number'][verdict_of(r, who, page(r, who, FULL[r.choice(sorted(FULL))](who['born']))[0])] += 1
            other = person(r)
            other['number'], other['norm'], other['shape'] = number(r, who['shape'])
            C['WRONG patient, a label inside the number'][verdict_of(r, who, page(r, other, FULL[r.choice(sorted(FULL))](other['born']))[0])] += 1
            who = person(r, True)
            C['right: today\'s form dd/mm/yyyy, order not shown (rule K1)'][verdict_of(r, who, f"CLINICAL NOTE\nDOB: {KNOWN_TWO_WAYS[r.choice(sorted(KNOWN_TWO_WAYS))](who['born'])}\n")] += 1
            who, other = person(r), person(r)
            while abs((other['born'] - who['born']).days) < 400 or other['born'].isoformat()[4:] == who['born'].isoformat()[4:]:
                other = person(r)
            if i % 2:                                                                # half of them: the same hospital, so a number of the same shape
                other['number'], other['norm'], other['shape'] = number(r, who['shape'])
            table = dict(FULL, **SPACED) if i % 3 else SHORT
            text, _ = page(r, other, table[r.choice(sorted(table))](other['born']))
            C['WRONG patient' + (', two-digit year' if table is SHORT else '')][verdict_of(r, who, text)] += 1
    finally:
        F.uninstall()
    return C


def run(seed, n):
    read, trap, pack, inside = reading(seed, n), traps(seed, n), packets(seed, n), own_labels(seed, n)
    pct = lambda a, b: f'{a} of {b} ({100 * a / b:.1f}%)' if b else '0 of 0'
    print('Reading:')
    for key in sorted(read, key=str):
        c = read[key]
        print(f'   {key[0]}, {key[1]}: right {pct(c["right"], c["all"])}' + (f'; wrong value {pct(c["wrong"], c["all"])}' if not key[0].startswith('by') else ''))
    print('Traps, a value taken as the patient\'s identity:')
    for k, c in sorted(trap.items()):
        print(f'   {k}: {c["taken"]} of {c["all"]}')
    print('Numbers that carry a label inside them:')
    for k, c in sorted(inside.items()):
        print(f'   {k}: {c["all"]}, come back with another value {c["another value"]}, not read {c["not read"]}')
    print('Packets, the verdict on the test page:')
    for k, c in sorted(pack.items()):
        print(f'   {k}: {dict(c)}')
    right = {k: c for k, c in pack.items() if k.startswith('right')}
    held = sum(c[v] for c in right.values() for v in HELD)
    already = sum(c[v + ', today too'] for c in right.values() for v in HELD)
    clean = [read['clean', k] for k in ('birth date', 'record number')]
    wrong = sum(c['ok'] for k, c in pack.items() if k.startswith('WRONG'))
    result = {
        'birth dates and numbers read, pages without noise, at least 95%': all(c['right'] >= 0.95 * c['all'] for c in clean),
        'read with a wrong value, at most 1%': all(c['wrong'] <= 0.01 * c['all'] for c in clean),
        'a label inside the number: 0 come back with another value, and 0 of those read today are lost': not sum(c['another value'] for c in inside.values()) and not inside["read by today's reader"]['not read'],
        'trap values taken: 0': not sum(c['taken'] for c in trap.values()),
        'right-patient pages held back by this change (conflict or quarantined, and not so with today\'s reader): 0': held == 0,
        'other patient\'s pages that come out ok: 0': wrong == 0}
    print('Marks:')
    for k, ok in result.items():
        print(f'   {"MET   " if ok else "MISSED"} {k}')
    print(f'   right-patient pages held back in all: {held + already} of {sum(sum(c.values()) for c in right.values())}')
    print(f'   (held back by this change {held}; held back by today\'s reader too {already}; other patient\'s pages ok {wrong})')
    return result, dict(read=read, trap=trap, pack=pack)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', required=True)
    ap.add_argument('--pages', type=int, default=300)
    a = ap.parse_args()
    run(a.seed, a.pages)
