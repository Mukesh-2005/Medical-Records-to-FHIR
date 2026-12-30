"""Phase 3 item 2: the status of a condition, only where the page prints one for THAT mention (docs/POLICY.md section 9; docs/phase3_remaining_design.md section 2).

A status is written to `fact.value['status']` (one HL7 condition-clinical code) and nothing else about the fact changes: not its context mark, its date, its code,
its merge. A heading ("Medical history"), "since <year>", "Chronic" and a history-of cue are NOT statuses. A history-of mention with a printed status gets it;
without one it gets none. "since <year>" fills `value['onset']` (a partial date) and never a status.

What counts, an English closed list (a limit, stated in POLICY.md):
  - a status word right after the mention on the same printed line: after the mention, an optional kind in brackets ("(disorder)"), separators, an optional
    "Status:" label, and, only when a table caption above says "status", one date. Active/Current/Ongoing -> active; Inactive -> inactive; Resolved/Cured/Healed -> resolved;
    Remission/In remission -> remission; Recurrence/Recurrent -> recurrence; Relapse -> relapse;
  - an end phrase before the mention: "Resolved pneumonia" (resolved, cured or healed only; "Active ulcer" is an adjective).
The word must end its cell: a lower-case word after it ("Current medication"), "?" or "not/partially" before it make it no status. Only affirmed and history-of mentions
are read: a negated, family or uncertain mention never gets one. The next line is never used (it is another row, or a label of another thing)."""
import re

WORDS = (('in remission', 'remission'), ('remission', 'remission'), ('inactive', 'inactive'), ('active', 'active'), ('current', 'active'), ('ongoing', 'active'),
         ('resolved', 'resolved'), ('cured', 'resolved'), ('healed', 'resolved'), ('recurrence', 'recurrence'), ('recurrent', 'recurrence'), ('relapse', 'relapse'))
BEFORE = {'resolved', 'cured', 'healed'}                      # "resolved X": an end phrase; "active X" is an adjective
READ_CONTEXTS = ('affirmed', 'historical')
SEP = r'[\s|,;:\-\u2013\u2014\u00b7\u2022.()\[\]/]*'
KIND = re.compile(r'\(\s*(?:disorder|finding|situation|disease|event|morphologic abnormality|symptom|observable entity)\s*\)', re.I)
LABEL = re.compile(r'(?:clinical\s+)?status\b\s*[:=\-\u2013]?\s*', re.I)
WORD = re.compile(r'(?<![A-Za-z])(' + '|'.join(w for w, _ in WORDS) + r')(?![A-Za-z])', re.I)
DATE = re.compile(r'(?:\d{4}-\d{2}-\d{2}|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}|\d{1,2}/\d{1,2}/\d{4})')
CAPTION = re.compile(r'(?<![A-Za-z])status(?![A-Za-z])', re.I)
CONTINUES = re.compile(r'(?:in|on|since|as of|from|at)\s+(?:\d|[A-Z][a-z]{2})', re.I)     # "Resolved in 2015", "Active since 2010"
SINCE = re.compile(r'since\s+((?:19|20)\d\d)(?!\d)', re.I)
NOT_BEFORE = {'not', 'partially', 'never', 'no', 'un', 'to', 'be'}


def _code(word):
    return dict(WORDS)[word.lower()]


def _ends_a_cell(rest):
    """After the status word: nothing, a number or date, a capitalised word (the next name), or a "since/in <date>" phrase; not "?" and not a lower-case word."""
    if rest.lstrip().startswith('?'):
        return False
    rest = re.sub('^' + SEP, '', rest)
    return not rest or rest[0].isdigit() or rest[0].isupper() or rest[0] in '[' or bool(CONTINUES.match(rest))


def read_line(head, tail, captioned=False, context='affirmed'):
    """(status code or None, onset year or None) for a mention. head, tail: the printed line before and after the mention; captioned: a table caption above says
    'status'."""
    if context not in READ_CONTEXTS:
        return None, None
    t = tail.lstrip(' \t|')
    t = t[KIND.match(t).end():] if KIND.match(t) else t                # "(disorder)" before the separators: they would eat its bracket
    t = re.sub('^' + SEP, '', t)
    labelled = False
    m = LABEL.match(t)
    if m:
        t, labelled = t[m.end():], True
        t = re.sub('^' + SEP, '', t)
    if captioned and not labelled:
        d = DATE.match(t)
        if d and WORD.match(re.sub('^' + SEP, '', t[d.end():])):
            t = re.sub('^' + SEP, '', t[d.end():])
    onset = None
    m = WORD.match(t)
    status = None
    if m and _ends_a_cell(t[m.end():]):
        status = _code(m.group(1))
        t = re.sub('^' + SEP, '', t[m.end():])
    s = SINCE.match(t)
    if s:
        onset = s.group(1)
    if status is None:
        words = re.findall(r'[A-Za-z]+', head)
        if words and words[-1].lower() in BEFORE and re.search(r'(?<![A-Za-z])' + words[-1] + SEP + r'$', head, re.I):
            before = words[-2].lower() if len(words) > 1 else ''
            if before not in NOT_BEFORE:
                status = _code(words[-1])
    return status, onset


def read_at(text, start, end, context='affirmed'):
    """The same for a mention at text[start:end] of a page text (lines split by newline)."""
    line_start = text.rfind('\n', 0, start) + 1
    line_end = text.find('\n', end)
    line_end = len(text) if line_end < 0 else line_end
    above = text[:line_start].split('\n')[-4:-1] if line_start else []
    return read_line(text[line_start:start], text[end:line_end], any(CAPTION.search(x) for x in above), context)


def read(facts, extract_pages):
    """Set value['status'] and value['onset'] on every condition mention that has them; remove an old one first. Returns the facts. Nothing else changes."""
    texts = {p['page']: p['text'] for p in extract_pages}
    for f in facts:
        if f.kind != 'condition':
            continue
        f.value.pop('status', None)
        f.value.pop('onset', None)
        text = texts.get(f.page)
        if text is None or text[f.span_start:f.span_end] != f.source_text:
            continue
        status, onset = read_at(text, f.span_start, f.span_end, f.context)
        if status:
            f.value['status'] = status
        if onset:
            f.value['onset'] = onset
    return facts
