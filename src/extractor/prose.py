"""Which parts of a page are running sentences (docs/phase4_item3_model_reader_design.md section 3; moved unchanged from the simulation tool).
Signal: the line's own shape (table gap, bullet, heading, form legend) and, for the joined lines, word count, capitals and a sentence stop."""
import re

from extractor import blocks as B
from extractor import mentions

MIN_WORDS, LAST_LINE_WORDS, LOWER_SHARE = 6, 10, 0.5
STOP = re.compile(r'[.!?](?=\s+[A-Z]|\s*$)')
ABBREVIATION = re.compile(r'(?i)(?:^|[^A-Za-z])(?:dr|mr|mrs|ms|st|vs|no|etc|approx|sig|pt)\.$')
LEGEND = re.compile(r'_{3,}|\[\s*\]|\(\s*\)|[☐□☒]')
LIST_LETTER = re.compile(r'^\s*[A-Za-z]\)\s')

def line_kind(line, offset, breaks):
    """Why a line is not prose, or None (design section 3, rules 2 to 5)."""
    s = line.strip()
    if not s:
        return 'blank'
    if len(list(mentions._cells(line, offset, breaks))) > 1 or re.search(r'\S {3,}\S', s):       # a column gap: a page break offset, "|", a tab, or three spaces inside the line
        return 'table'
    if B.BULLET.match(line) or LIST_LETTER.match(line):
        return 'list'
    if B.looks_like_heading(line):
        return 'heading'
    if LEGEND.search(line):
        return 'legend'
    label = mentions.LABEL.match(B.BULLET.sub('', s))
    if label:
        rest = s[label.end():]
        if len(re.findall(r'[A-Za-z]+', rest)) < 4 and not re.search(r'[.!?]', rest):
            return 'legend'
    return None


def sentences_of(text, a, b):
    """Sentence spans inside text[a:b] (joined wrapped lines): a stop `.` `!` `?` followed by a space and a capital, or the end; a stop after a short abbreviation does not end one."""
    out, start = [], a
    for m in STOP.finditer(text, a, b):
        if ABBREVIATION.search(text[start:m.end()]):
            continue
        out.append((start, m.end()))
        start = m.end()
    if start < b:
        out.append((start, b))
    return [(s + len(text[s:e]) - len(text[s:e].lstrip()), e - (len(text[s:e]) - len(text[s:e].rstrip()))) for s, e in out]


def running_sentences(text, breaks=(), why=None):
    """-> [(start, end)] page spans of the running sentences of a page (design section 3). `why`: a Counter that receives the reason of every dropped line or sentence."""
    lines, offset = [], 0
    for line in text.split('\n'):
        lines.append((offset, offset + len(line), line_kind(line, offset, breaks)))
        offset += len(line) + 1
    groups, current = [], None
    for a, b, kind in lines:
        if kind is None:
            current = [a, b] if current is None else [current[0], b]
        else:
            if why is not None and kind != 'blank':
                why['line: ' + kind] += 1
            if current:
                groups.append(tuple(current))
            current = None
    if current:
        groups.append(tuple(current))
    out = []
    for g_a, g_b in groups:
        for a, b in sentences_of(text, g_a, g_b):
            words = re.findall(r'[A-Za-z]+', text[a:b])
            ends = bool(re.search(r'[.!?]$', text[a:b]))
            last = not text[b:].strip()
            if len(words) < MIN_WORDS:
                reason = 'sentence: under 6 words'
            elif sum(w[0].islower() for w in words) < LOWER_SHARE * len(words):
                reason = 'sentence: capitals, not prose'
            elif not (ends or (last and len(words) >= LAST_LINE_WORDS)):
                reason = 'sentence: no sentence stop'
            else:
                out.append((a, b))
                continue
            if why is not None:
                why[reason] += 1
    return out
