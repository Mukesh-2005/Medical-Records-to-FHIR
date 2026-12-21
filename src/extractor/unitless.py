"""Step 2.7c row fix: a number with no unit after a test name is never dropped silently, and never accepted.

The row reader (rows.py) needs  <name> <number> <unit>.  A result that prints no unit (INR 1.0, pH 6.5, specific gravity 1.020), or a
unit the reader does not know, used to leave no trace. Now such a line becomes a lab fact that waits in review, with the reason, when
ALL of these hold (signals general to any lab report):
  * the number is not a date part, not the second end of a range, not inside a row already read;
  * what follows the number on the line is nothing, a flag (H, L, ...) or a reference range ("Ref: 0.8 to 1.2", "(0.8-1.2)", "<0.04"),
    never ordinary words: "Sodium 128 was normal" is a sentence, not a result;
  * and one of:  (a) the name is a test that the official LOINC list prints without a unit (ratios, INR, specific gravity, pH;
    tools/build_unitless_labs.py), (b) the row prints a reference range, (c) the name is an analyte of a LOINC lab test ("Sodium",
    "Hemoglobin") AND a flag follows the number, (d) the name is a vital sign of the FHIR profile ("Respiratory rate 14").
    A name alone, with a bare number and nothing after it, is not enough: "Age 51" and "Unit 36" end like that, so do many test lines.
  * A number followed by a token that looks like a unit (it has "/" or "%": "mmoI/L", "g/dl") but is not one the unit table knows is read
    the same way when the name is an analyte of a LOINC lab test (OCR garbles units far more often than it invents them).
The fact gets the mark 'no_unit_printed' or 'unit_not_recognised'; Stage 7 sends every fact with a mark to review.
"""
import json
import os
import re
import paths

from extractor import lab_print

DEFAULT_TABLE = os.environ.get('UNITLESS_TABLE', os.path.join(paths.get('athena_tables'), 'unitless_labs.json'))
NUMBER = re.compile(r'([<>]?)([+-]?\d+(?:\.\d+)?)')
LOOKS_LIKE_UNIT = re.compile(r'(?=[^\d]*[A-Za-z])[A-Za-z0-9µμ^*.\[\]{}%]*[/%][A-Za-z0-9µμ^*.\[\]{}/%]*')   # has letters, and a "/" or a "%"
_TABLE = []


class Table:
    def __init__(self, unitless=(), analytes=()):
        self.unitless, self.analytes = set(unitless), set(analytes)


def default():
    if not _TABLE:
        if not os.path.isfile(DEFAULT_TABLE):
            raise FileNotFoundError(f'no unit-less test list at {DEFAULT_TABLE}: run tools/build_unitless_labs.py')
        with open(DEFAULT_TABLE, encoding='utf-8') as f:
            data = json.load(f)
        _TABLE.append(Table(data['unitless'], data['analytes']))
    return _TABLE[0]


def normalise(name):
    """The same key as s4_code.normalise for a lab name: lower case, letters and digits, "%" and "#" kept."""
    return ' '.join(re.findall(r'[^\W_]+|[%#]', name.lower()))


def name_class(name, table):
    """'unitless' / 'analyte' / None: the name, or the end of it ("Bloods: Creatinine" ends in "Creatinine"), in the official lists."""
    words = normalise(name).split()
    for n in range(len(words)):
        key = ' '.join(words[n:])
        if key in table.unitless:
            return 'unitless'
        if key in table.analytes:
            return 'analyte'
    return None


def tail_kind(tail):
    """What follows a number: 'empty', 'range' (a reference range, with brackets or a word before it), 'loose' (bare "0.8-1.2" or a
    flag), or None (words: a sentence)."""
    flag = lab_print.FLAG.match(tail)
    rest_at = flag.end() if flag else 0
    rest = tail[rest_at:]
    if not rest.strip(' \t|,;:.'):
        return 'loose' if flag else 'empty'
    found = lab_print.RANGE.match(tail, rest_at)
    if found:
        return 'range' if (found['open'] or found['word']) else 'loose'
    return None


def bare_rows(line, tokens, dates, taken, name_from, table, make_name, is_vital=lambda name: False):
    """Rows for the numbers of `line` that the row reader did not take. tokens: [(text, start, end)]; dates: find_dates(line); taken: the
    (start, end) of the rows already read; name_from: the first token that may belong to a name (only used for the first number).
    make_name(tokens) -> (name, start, end) or None, the row reader's own name rule. -> [spec dicts of rows_on_line]."""
    out, begin = [], name_from
    for i, (text, start, end) in enumerate(tokens):
        if i < begin or any(a <= start < b for a, b in taken) or any(d[1] <= start < d[2] for d in dates):
            continue
        first = max(begin, max([k + 1 for k, t in enumerate(tokens[:i]) if any(a <= t[1] < b for a, b in taken)], default=0))
        m = NUMBER.fullmatch(text)
        before = tokens[i - 1][0] if i else ''
        if not m or before in ('-', '–', '—', 'to', '/'):
            continue
        named = make_name(tokens[first:i])
        if not named:
            continue
        name, name_start, _ = named
        cls = name_class(name, table)
        tail = line[end:]
        after = tokens[i + 1] if i + 1 < len(tokens) else None
        used, unit_printed, how, mark = i, '', 'no unit', 'no_unit_printed'
        kind = tail_kind(tail)
        if kind is None and after and cls and LOOKS_LIKE_UNIT.fullmatch(after[0]):
            unit_printed, how, mark, end, used = after[0], 'unit not recognised', 'unit_not_recognised', after[2], i + 1
        elif kind is None or not (cls == 'unitless' or kind == 'range' or (cls == 'analyte' and kind == 'loose') or is_vital(name)):
            continue
        basis = 'unit not recognised' if mark == 'unit_not_recognised' else (
            'official unit-less test' if cls == 'unitless' else 'reference range printed' if kind == 'range' else 'vital sign name' if is_vital(name) else 'known test name and a flag')
        out.append(dict(kind='lab', name=name, value=m.group(2), comparator=m.group(1), unit=unit_printed, unit_repaired=False, unit_ucum=None,
                        unit_printed=unit_printed, start=name_start, end=end, how=how, value_token=i, basis=basis, unit_mark=mark))
        begin = used + 1
    return out
