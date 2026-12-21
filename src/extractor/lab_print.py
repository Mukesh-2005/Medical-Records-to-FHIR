"""Step 2.7c: the printed abnormal flag and reference range of a lab row the row reader has already found.

Only what is printed is read; a flag is never worked out from the range. Signals, each general and not tied to any hospital:
  * flag: H, L, HH, LL (the HL7 abnormal-flag codes), the words High, Low, Abnormal, Critical, or "*" ("outside range", direction
    unknown). Looked for right after the unit, in brackets, or after the range. Before the value only when the page has a flag column heading.
    A flag is followed by the end of the line, punctuation, or a range, so that "Low risk" and "High-density" are not flags.
  * range: two numbers joined by a dash or "to" (the usual way to print two limits), or <n / >n (standard notation for one limit), right
    after the unit or the flag. It needs one of: brackets, the word "ref", "reference", "normal", "range" or "interval" before it, or a range
    heading higher on the page. Dates, "129/77" and numbers with thousands separators are refused.
A continued report may print its column headings once, so a heading seen on an earlier page of the same document still counts.
Nothing is read from inside a unit or a test name: the search starts after the unit.
Two things are noted for the consistency check (s7_review): ref_reversed (the printed lower limit is above the upper one: no limit is stored)
and ref_bands (a second range is printed on the row, as age or sex bands are: which one applies is unknown).
On a scanned page (Phase 3 item 5) a flag and a limit also carry flag_confidence and limit_confidence: the OCR engine's own confidence (0 to
100) in the least sure word they were read from.
"""
import re

NUM = r'\d+(?:\.\d+)?'
WORDS = r'HH|LL|H|L|HIGH|LOW|High|Low|ABNORMAL|Abnormal|CRITICAL|Critical'
FOLLOWS = r'(?=\s*(?:$|[,;.|\]\[(<>≤≥]|\d|(?i:ref|reference|normal|range)\b))'
SPECKS = r'[\s,.;:~·°|_\'’‘\-]*'                                               # marks a scan leaves between two columns
FLAG = re.compile(SPECKS + r'(?P<open>\()?\s*(?P<flag>(?:' + WORDS + r')(?![A-Za-z0-9/\-])|\*)(?(open)\s*\))' + FOLLOWS)
RANGE = re.compile(r'[\s,;|]*(?P<open>[(\[])?\s*(?P<word>(?i:(?:(?:ref(?:erence)?|normal)\b\.?\s*(?:range|interval|values?)?|range\b|interval\b))\s*[:=]?\s*)?'
                   r'(?P<range>(?P<low>' + NUM + r')\s*(?:-|–|—|to(?![a-z]))\s*(?P<high>' + NUM + r')|(?P<side>[<>≤≥]=?)\s*(?P<limit>' + NUM + r'))'
                   r'(?![\d/\-]|[.,]\d)')
BEFORE_VALUE = re.compile(r'(?<!\S)(?P<flag>HH|LL|H|L|\*)\s*$')
ANOTHER_RANGE = re.compile(r'(?<![\d/\-.,])(?:' + NUM + r'\s*(?:-|–|—|to(?![a-z]))\s*' + NUM + r'|[<>≤≥]=?\s*' + NUM + r')(?![\d/\-]|[.,]\d)')
RANGE_HEADING = re.compile(r'(?i)\b(?:reference|ref\.? range|normal (?:range|values?)|interval)\b')
FLAG_HEADING = re.compile(r'(?i)\b(?:flag|abn|abnormal|interpretation)\b')
LAST = re.compile(r'\d[^A-Za-z]*\s(?P<flag>HH|LL|H|L)\s*$')          # the flag column of a row whose range a scan garbled
CODES = {'h': 'H', 'l': 'L', 'hh': 'HH', 'll': 'LL', 'high': 'H', 'low': 'L', 'abnormal': 'abnormal', '*': 'abnormal', 'critical': 'critical'}


def headings(lines_above):
    """(a range column heading, a flag column heading) among the lines above a row. A heading line holds no number."""
    words = [line for line in lines_above if not re.search(r'\d', line)]
    return any(RANGE_HEADING.search(w) for w in words), any(FLAG_HEADING.search(w) for w in words)


def read(before, tail, range_heading=False, flag_heading=False, where=None):
    """-> the value keys to add to a lab row: flag, flag_printed, ref_low, ref_high, ref_printed (only those printed).
    before: the row's text up to the value. tail: the text after the unit, up to the next row on the line.
    where: when given, filled with where each thing was read: flag (part, start, end) and limits [(part, start, end)], part = tail or before."""
    out = {}
    where = {} if where is None else where
    flag = FLAG.match(tail)
    at = flag.end() if flag else 0
    found = RANGE.match(tail, at)
    if found and (found['open'] or found['word'] or range_heading):
        if found['side'] is None:
            if float(found['low']) < float(found['high']):
                out.update(ref_low=found['low'], ref_high=found['high'], ref_printed=found['range'])
                where['limits'] = [('tail', *found.span('low')), ('tail', *found.span('high'))]
            elif float(found['low']) > float(found['high']):
                out['ref_reversed'] = found['range']
        else:
            out['ref_low' if found['side'][0] in '>≥' else 'ref_high'] = found['limit']
            out['ref_printed'] = found['range']
            where['limits'] = [('tail', *found.span('limit'))]
        if 'ref_printed' in out and ANOTHER_RANGE.search(tail, found.end()):
            out['ref_bands'] = True
        if 'ref_printed' in out and not flag:
            rest = found.end()
            if found['open']:
                closing = re.compile(r'[^()\[\]\n]{0,20}[)\]]').match(tail, rest)     # a unit may stand inside the brackets
                rest = closing.end() if closing else rest
            flag = FLAG.match(tail, rest)
    part = 'tail'
    if not flag and flag_heading:
        flag = LAST.search(tail)
        if not flag:
            flag, part = BEFORE_VALUE.search(before), 'before'
    if flag:
        out.update(flag=CODES[flag['flag'].lower()], flag_printed=flag['flag'])
        where['flag'] = (part, *flag.span('flag'))
    return out


def confidence(word_conf, start, end):
    """The lowest confidence of the words that hold text[start:end]."""
    return min((c for a, b, c in word_conf if a < end and b > start), default=None)


def add(rows, text, carried=(False, False), word_conf=None):
    """Puts flag and range on the lab rows of one page. rows: the row reader's rows, with offsets in `text`.
    carried: the headings() result of the document's earlier pages. word_conf: [start, end, confidence] of the words of a scanned page."""
    for i, row in enumerate(rows):
        if row['kind'] != 'lab':
            continue
        line_start = text.rfind('\n', 0, row['start']) + 1
        line_end = text.find('\n', row['end'])
        line_end = len(text) if line_end < 0 else line_end
        next_start = min([r['start'] for r in rows[i + 1:] if row['end'] <= r['start'] < line_end
                          and not re.match(r'(?i)(ref|reference|normal|range)\b', r['name'])] or [line_end])
        quoted = text[row['start']:row['end']]
        at = quoted.rfind(row['value'], 0, len(quoted) - len(row['unit_printed']))
        before = quoted[:at].rstrip('<>') if at >= 0 else ''
        above = headings(text[:line_start].split('\n'))
        glued = re.search(r'[<>≤≥]=?$', row['unit_printed'])                     # overlapping columns: "mL/min> 60" is one word
        tail = (glued.group() if glued else '') + text[row['end']:next_start]
        where = {}
        row['lab_print'] = read(before, tail, above[0] or carried[0], above[1] or carried[1], where)
        if row.get('flag_printed'):                                               # the flag between the value and the unit
            row['lab_print'].update(flag=CODES[row['flag_printed'].lower()], flag_printed=row['flag_printed'])
            k = quoted.find(row['flag_printed'], max(at, 0) + len(row['value']))
            where['flag'] = ('before', k, k + len(row['flag_printed'])) if k >= 0 else None
        if word_conf:
            base = dict(before=row['start'], tail=row['end'] - len(glued.group() if glued else ''))     # where each part starts in the page text
            sure = lambda spot: confidence(word_conf, base[spot[0]] + spot[1], base[spot[0]] + spot[2])
            if where.get('flag'):
                row['lab_print']['flag_confidence'] = sure(where['flag'])
            if where.get('limits'):
                row['lab_print']['limit_confidence'] = min((c for c in map(sure, where['limits']) if c is not None), default=None)
    return rows
