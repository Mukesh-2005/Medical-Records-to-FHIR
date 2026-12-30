"""Lab and vital-sign rows (Step 2.5b): a name, then a number, then a unit that follows UCUM.

Signals (all independent of any hospital's layout):
  * a measurement prints  <name words> <number> <unit>  on one printed line (the lines are tilt-corrected, see lines.py);
  * the unit must be recognised (units.py): no unit, no row. Dates, phone numbers, ids and page counts have no unit, so they are not taken;
  * a bare dose unit (mg, mL, units ...) after a number is a medicine strength, not a result (2.5c reads those);
    a bare time unit (min, h, d ...) is a duration, not a result;
  * a number directly after "-" or "to" is the second end of a reference range, not a result;
  * an abnormal flag may stand between the number and its unit ((H), L, High, *): read as the flag, never a reason to drop the row;
  * a blood pressure prints as two numbers joined by "/" followed by a pressure unit and becomes two vital signs;
  * vital or lab: the name contains a vital-sign name of the FHIR Vital Signs profile (vocab/vital_names.json), else lab.
The date is a date printed on the same line, else the latest date printed on an earlier line of the page (within DATE_REACH lines).
"""
import json
import os
import re

from extractor import unitless

HERE = os.path.dirname(os.path.abspath(__file__))
VOCAB = json.load(open(os.path.join(HERE, 'vocab', 'vital_names.json'), encoding='utf-8'))
VITAL = re.compile(r'(?<![a-z0-9])(' + '|'.join(sorted((re.escape(n) for n in VOCAB['names']), key=len, reverse=True)) + r')(?![a-z0-9])')
BP_WORDS = re.compile(r'(?<![a-z0-9])(' + '|'.join(re.escape(n) for n in VOCAB['blood_pressure_words']) + r')(?![a-z0-9])')
BARE_DOSE, BARE_TIME = set(VOCAB['bare_dose_units']), set(VOCAB['bare_time_units'])
DATE_REACH = 12

NUMBER = re.compile(r'([<>]?)([+-]?\d+(?:\.\d+)?)')
GLUED = re.compile(r'([<>]?[+-]?\d+(?:\.\d+)?)([%A-Za-z/µμ°][A-Za-z0-9/%^*²µμ°\[\].]*)')
RANGE = re.compile(r'\d+(?:\.\d+)?[-–—]\d+(?:\.\d+)?')
FLAGS = {'h', 'l', 'hh', 'll', 'a', 'aa', 'n', 'high', 'low', 'abnormal', 'critical', 'normal', 'final', 'f', 'h*', 'l*'}
FLAG_WORDS = r'HH|LL|H|L|HIGH|LOW|High|Low|ABNORMAL|Abnormal|CRITICAL|Critical|\*'
BETWEEN = re.compile(r'\((?:' + FLAG_WORDS + r')\)|(?:' + FLAG_WORDS + r')')                  # a flag as its own word
STUCK = re.compile(r'([<>]?[+-]?\d+(?:\.\d+)?)(\((?:' + FLAG_WORDS + r')\)|HH|LL|H|L|\*)')      # ... or stuck to the number: "88*", "10.2(L)"
MONTHS = {m: i for i, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(), 1)}

DATE_PATTERNS = (
    (re.compile(r'(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)'), lambda m: (m[1], m[2], m[3])),
    (re.compile(r'(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)'), lambda m: ((m[3], m[1], m[2]) if int(m[2]) > 12 else (m[3], m[2], m[1]) if int(m[1]) > 12 else None)),
    (re.compile(r'(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2}), (\d{4})\b'), lambda m: (m[3], f'{MONTHS[m[1][:3].lower()]:02d}', m[2])),
    (re.compile(r'(?i)\b(\d{1,2}) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{4})\b'), lambda m: (m[3], f'{MONTHS[m[2][:3].lower()]:02d}', m[1])),
)


BIRTH = re.compile(r'(?i)(birth|dob|d\.o\.b|born|irth)\W{0,12}[^\n]{0,24}$')


def find_dates(text):
    """[(iso date, start, end)] for the dates printed in `text` (ISO, month names, and numeric day/month forms that are not ambiguous)."""
    found = []
    for pattern, build in DATE_PATTERNS:
        for m in pattern.finditer(text):
            parts = build(m)
            if parts:
                y, mo, d = int(parts[0]), int(parts[1]), int(parts[2])
                if 1 <= mo <= 12 and 1 <= d <= 31 and not BIRTH.search(text[max(0, m.start() - 30): m.start()]):
                    found.append((f'{y:04d}-{mo:02d}-{d:02d}', m.start(), m.end()))
    return sorted(found, key=lambda f: f[1])


def _droppable(token):
    t = token.strip('()[]|,;:')
    return (not t or not re.search(r'[A-Za-z]', t) and not t.startswith('[')) or t.lower() in FLAGS or bool(RANGE.fullmatch(t))


def _name(tokens, dates):
    """(name, start, end) from the tokens before a value, or None. Leading codes, dates and bullets are dropped."""
    kept = [t for t in tokens if not _droppable(t[0]) and not any(d[1] <= t[1] < d[2] for d in dates)]
    while kept and not re.search(r'[A-Za-z]{2}', kept[0][0]):
        kept.pop(0)
    if not kept or len(kept) > 14:
        return None
    name = ' '.join(t[0] for t in kept).strip(' :-–—|')
    return (name, kept[0][1], kept[-1][2]) if re.search(r'[A-Za-z]{2}', name) else None


def _name_of(dates):
    return lambda tokens: _name(tokens, dates)


def _is_result_unit(units, printed):
    """(UCUM code, how) when `printed` is a unit that can follow a result, else None."""
    code, how = units.normalize(printed)
    if code is None:
        return None
    seen = {units.clean(printed).lower(), code.lower()}
    if seen & BARE_DOSE or seen & BARE_TIME:
        return None
    if not re.search(r'[A-Za-z]', code) and code != '%':                 # "1" (unity) is not a result unit
        return None
    if len(code) == 1 and code not in ('L', 'l', 'g', '%'):             # one letter alone is far more often a word or a flag
        return None
    return code, how


def _unit_after_flag(units, token):
    """The unit that follows a flag. "/min" after "L" is the rest of "L /min", so a unit never starts with "/" here."""
    return None if not token or token.startswith('/') else _is_result_unit(units, token)


def rows_on_line(line, units, bare=None):
    """Specs of the rows on one line: dict(kind, name, value, comparator, unit, unit_printed, start, end, how).
    bare: the unit-less test lists (unitless.Table), None for the default, False to read only rows with a recognised unit."""
    tokens = [(m.group(), m.start(), m.end()) for m in re.finditer(r'\S+', line)]
    dates = find_dates(line)
    found, name_from, i = [], 0, 0
    while i < len(tokens):
        text = tokens[i][0]
        after = tokens[i + 1][0] if i + 1 < len(tokens) else ''
        before = tokens[i - 1][0] if i > 0 else ''
        third = tokens[i + 2][0] if i + 2 < len(tokens) else ''
        spec, used = None, 1
        if before in ('-', '–', '—', 'to') or any(d[1] <= tokens[i][1] < d[2] for d in dates):
            i += 1
            continue
        bp = re.fullmatch(r'(\d{2,3})/(\d{2,3})', text)
        stuck = STUCK.fullmatch(text)
        flagged = _unit_after_flag(units, third) if BETWEEN.fullmatch(after) else None
        glued_flag = _unit_after_flag(units, after) if stuck else None
        if flagged and NUMBER.fullmatch(text):                                      # "10.2 (L) g/dL": tried first, so "4.5 L g/dL" is not litres
            m = NUMBER.fullmatch(text)
            spec, used = dict(value=m.group(2), comparator=m.group(1), unit=flagged, unit_printed=third, flag_printed=after.strip('()')), 3
        elif flagged and bp and flagged[0] == 'mm[Hg]':
            spec, used = dict(bp=(bp.group(1), bp.group(2)), unit=flagged, unit_printed=third, flag_printed=after.strip('()')), 3
        elif glued_flag:
            m = NUMBER.fullmatch(stuck.group(1))
            spec, used = dict(value=m.group(2), comparator=m.group(1), unit=glued_flag, unit_printed=after, flag_printed=stuck.group(2).strip('()')), 2
        elif bp:
            unit = _is_result_unit(units, after)
            if unit and unit[0] == 'mm[Hg]':
                spec, used = dict(bp=(bp.group(1), bp.group(2)), unit=unit, unit_printed=after), 2
        elif NUMBER.fullmatch(text):
            unit = _is_result_unit(units, after) if after else None
            if unit:
                m = NUMBER.fullmatch(text)
                spec, used = dict(value=m.group(2), comparator=m.group(1), unit=unit, unit_printed=after), 2
        else:
            g = GLUED.fullmatch(text)
            if g:
                unit = _is_result_unit(units, g.group(2))
                m = NUMBER.fullmatch(g.group(1))
                if unit and m:
                    spec = dict(value=m.group(2), comparator=m.group(1), unit=unit, unit_printed=g.group(2))
        if spec is None:
            i += 1
            continue
        named = _name(tokens[name_from:i], dates)
        if named:
            name, start, _ = named
            end = tokens[i + used - 1][2]
            code, how = spec['unit']
            if 'bp' in spec:
                for part, value in zip(('Systolic', 'Diastolic'), spec['bp']):
                    found.append(dict(kind='vital', name=f'{part} blood pressure', value=value, comparator='', unit=spec['unit_printed'], unit_ucum=code, unit_repaired=(how == 'repaired'),
                                      unit_printed=spec['unit_printed'], value_token=i,
                                      start=start, end=end, how=how, printed_name=name))
            else:
                lowered = name.lower()
                kind = 'vital' if VITAL.search(lowered) else 'lab'
                found.append(dict(kind=kind, name=name, value=spec['value'], comparator=spec['comparator'], unit=spec['unit_printed'], unit_repaired=(how == 'repaired'),
                                  unit_ucum=code, unit_printed=spec['unit_printed'],
                                  start=start, end=end, how=how, value_token=i, **({'flag_printed': spec['flag_printed']} if 'flag_printed' in spec else {})))
        name_from = i + used
        i += used
    if bare is not False:                                  # a number with no unit, or an unknown one: read for review, never dropped
        found += [dict(spec, kind='vital' if VITAL.search(spec['name'].lower()) else 'lab') for spec in
                  unitless.bare_rows(line, tokens, dates, [(f['start'], f['end']) for f in found], 0, bare or unitless.default(), _name_of(dates), lambda name: bool(VITAL.search(name.lower())))]
        found.sort(key=lambda f: f['start'])
    for f in found:
        inside = [d for d in dates if d[1] >= f['end'] or d[2] <= f['start']]
        f['date'] = inside[0][0] if inside else None
    return found


TIME = re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)')
ANY_DATE_TOKEN = re.compile(r'(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}(?!\d)')       # a numeric date in any order: read or not
OWN_NUMBER = re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?![\w])')


def own_number(line):
    """Does the line hold a number of its own besides its dates (in any form), times and ids? Then it is a measurement line."""
    rest = line
    for a, b in sorted([(a, b) for _, a, b in find_dates(line)] + [m.span() for m in ANY_DATE_TOKEN.finditer(line)] + [m.span() for m in TIME.finditer(line)], reverse=True):
        rest = rest[:a] + ' ' * (b - a) + rest[b:]
    return bool(OWN_NUMBER.search(rest))


def block_date(lines, number):
    """Phase 4 item 2 (D1, second design): the date that heads the block of line `number`. Walk up: an empty line or a standard section heading ends the block (None). The FIRST line that prints a date in
    any form decides and the walk never goes past it: a line that holds a number of its own (a measurement line) or whose date the reader skips (another specimen) gives None, else its last readable date.
    Signal: a date belongs to what its line carries; a date printed once at the head of a table covers the table until the next date of any kind."""
    import date_scope                                          # late: date_scope reads this module
    for k in range(number - 1, -1, -1):
        if not lines[k].strip() or date_scope._section_heading(lines[k]):
            return None
        readable = [d for d, _, _ in find_dates(lines[k])]
        if readable or ANY_DATE_TOKEN.search(lines[k]):
            return None if own_number(lines[k]) or not readable else readable[-1]
    return None


def extract_page(text, units, carry=None, reader=None, breaks=(), block_dates=False, heading_mark=False):
    """-> (rows, last date printed on the page). Rows: dict(spec plus start/end as offsets in the page text, date).
    A row with no date on its line or on the lines above it takes, with `block_dates` (D1, labs and vital signs), the date that heads its block, however far up; else `carry`, the last date of the
    document's earlier pages (a continued report prints its collection date once)."""
    out, offset, last_dates = [], 0, []
    all_lines = text.split('\n')
    for number, line in enumerate(all_lines):
        for spec in (reader(line, [b - offset for b in breaks if offset <= b < offset + len(line)]) if reader else rows_on_line(line, units)):
            spec = dict(spec, start=offset + spec['start'], end=offset + spec['end'])
            spec['date_inferred'] = spec['date_from_heading'] = False
            if not spec['date']:
                spec['date'] = next((d for n, d in reversed(last_dates) if number - n <= DATE_REACH), None)
                if not spec['date'] and block_dates:
                    spec['date'] = block_date(all_lines, number)                 # a date the page prints, but above the table: marked date_from_heading
                    spec['date_from_heading'] = bool(spec['date']) and heading_mark
                if not spec['date'] and carry:                       # taken from an earlier page of the document: marked, never silent
                    spec['date'], spec['date_inferred'] = carry, True
            out.append(spec)
        for iso, _, _ in find_dates(line):
            last_dates.append((number, iso))
        offset += len(line) + 1
    return out, (last_dates[-1][1] if last_dates else carry)
