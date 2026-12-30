"""Phase 2 Step 2.5e: conditions, procedures, allergies, immunizations and drug names without a strength.

A mention needs two things, and both hold at any hospital:
  1. the printed words are a name in a standard vocabulary (the Athena lists: SNOMED condition / procedure / substance, CVX vaccine, RxNorm
     ingredient; built outside the repo by tools/build_name_lists.py: SNOMED conditions and procedures are chosen by SNOMED's own class, not by OMOP's domain).
     Longest match wins;
  2. a place or a wording that says it is a record of this patient: a clinical cue in the same sentence, a "Label: value" line, a list line with a
     date or status, or a block heading of the matching section (extractor/blocks.py).
A printed SNOMED tag such as "(disorder)" never creates a fact and is never needed: it only adds a little confidence (owner, 2026-12-12), too
little to move a fact out of review. A vaccine may also be a run of CVX words that starts with a CVX first word (long CVX-style names).
Negated, family and stopped mentions are marked, never dropped. A drug name with no cue is not a fact; it is only counted.
"""
import json
import os
import re
import paths

from extractor import blocks as B
from extractor import context_cues
from extractor import medicines
from extractor import switches
from extractor.rows import find_dates

HERE = os.path.dirname(os.path.abspath(__file__))
VOCAB = json.load(open(os.path.join(HERE, 'vocab', 'mentions.json'), encoding='utf-8'))
CUES = VOCAB['cues']
DEFAULT_LISTS = os.environ.get('NAME_LISTS', os.path.join(paths.get('athena_tables'), 'clinical_names.json'))
MAX_NAME_TOKENS = 16
NEAR_WORDS = 6                          # negation, stop and allergy cues reach this many words ahead of the name
TAIL_WORDS = 4                          # a list line: at most this many words follow the name (dates and statuses not counted)
R2_MIN_LETTERS = 5                      # R2: a one-word condition entry (an item line with a date AND a status word) needs a name of at least this many letters


def _alt(words):
    return re.compile(r'(?<![a-z])(?:' + '|'.join(re.escape(w) for w in sorted(set(words), key=len, reverse=True)) + r')(?![a-z])')


CUE = {k: _alt(v) for k, v in CUES.items()}
NEGATED_AFTER = re.compile(r'^\s*[:\-–]\s*(?:' + '|'.join(CUES['negated_after']) + r')(?![a-z])')
TAG = re.compile(r'\s*\((?:' + '|'.join(re.escape(t) for t in VOCAB['semantic_tags']) + r')\)', re.I)
MARKER = re.compile(r'vaccin|toxoid|immuni[sz]')
LABEL = re.compile(r'^[^:]{2,45}?:(?=\s|$)')
NOT_A_NAME = set(VOCAB['not_a_name'])
NOT_A_DRUG = set(VOCAB['everyday_ingredients']) | medicines.FORMS | medicines.MODIFIERS | medicines.STOP
SENTENCE_GOES_ON = re.compile(r'(?<![A-Za-z])(?:was|were|is|are|has|have|had|given|administered|received|vaccinated)(?![A-Za-z])|[;:|]|\.\s+(?=[A-Z])', re.I)
MAX_ENTRY_WORDS = 30                    # a cell longer than this is prose, not one entry of a list
GENERIC_FIRST = {'no', 'not', 'unknown', 'reserved', 'historical', 'human', 'other', 'vaccine', 'immune', 'patient', 'for', 'and'}
LINKS = {'of', 'and', 'with', 'for', 'the', 'or', 'not', 'no'}
ALLERGY_PHRASE = re.compile(r'^(?:allergy to |allergic |intolerance to )|(?: allergy)$')
EXPECTED = {'condition': 'problems', 'procedure': 'procedures', 'allergy': 'allergies', 'immunisation': 'immunizations', 'medication': 'medications'}
CLINICAL_BLOCKS = set(EXPECTED.values()) | {'family'}
STRONG = 0.85
ANY_DATE = re.compile(r'(?<!\d)\d{1,2}/\d{1,2}/\d{2,4}(?!\d)')     # 10/02/2020 may be read two ways: no date value, but still a date on the line
WEAK = 0.75
TAG_BONUS = 0.03


class Names:
    """The vocabulary lists, ready for longest-match lookup."""

    def __init__(self, path=None, lists=None):
        lists = lists or json.load(open(path or DEFAULT_LISTS, encoding='utf-8'))['lists']
        self.lists = {k: set(v) for k, v in lists.items()}
        self.longest = {}
        for names in self.lists.values():
            for name in names:
                first, n = name.split(' ', 1)[0], name.count(' ') + 1
                if n > self.longest.get(first, 0):
                    self.longest[first] = min(n, MAX_NAME_TOKENS)
        self.vaccine_words = {w for n in self.lists.get('vaccine', ()) for w in n.split()}
        self.vaccine_first = {n.split()[0] for n in self.lists.get('vaccine', ())} - GENERIC_FIRST - LINKS

    def which(self, key):
        return {k for k, v in self.lists.items() if key in v}

    def is_item(self, text):
        """The text is, as a whole, a clinical name (so a line in capitals is an item, not a heading)."""
        return bool(self.which(' '.join(B.words_of(TAG.sub('', text)))))


def sentence_bounds(text):
    """Offsets where a sentence or cue scope ends: a printed line that does not fill the page width, closing punctuation, "but"/"however"."""
    lines = text.split('\n')
    width = max((len(x) for x in lines), default=0)
    out, offset = {0, len(text)}, 0
    for line in lines:
        nxt = offset + len(line) + 1
        if not (len(line) >= 0.8 * width and line.rstrip()[-1:] not in ('.', ':', ';', '!', '?', '')):
            out.add(min(nxt, len(text)))
        offset = nxt
    for m in re.finditer(r'[.;!?](?=\s)', text):
        out.add(m.end())
    for m in CUE['scope_end'].finditer(text.lower()):
        out.add(m.start())
    return sorted(out)


def _cells(line, offset, breaks):
    """(start, end) page offsets of the table cells of a line (column gaps and '|')."""
    cuts = sorted({b - offset for b in breaks if offset < b < offset + len(line)} | {m.end() for m in re.finditer(r'[|\t]', line)})
    at = 0
    for c in cuts + [len(line)]:
        if line[at:c].strip(' |\t'):
            yield offset + at, offset + c
        at = c


def _date_of(dates, offset, start, kind):
    """The date of a mention: the first date of its line; D3 (conditions and allergies, a line with several dates): the last date that ends before the name, else the first.
    `dates`: find_dates of the line (offsets in the line); `offset`: where the line starts in the page; `start`: the name's page offset."""
    if len(dates) > 1 and kind in ('condition', 'allergy') and switches.on('d3'):
        before = [d for d, _, end in dates if offset + end <= start]
        if before:
            return before[-1]
    return dates[0][0] if dates else None


def _same_phrase(gap):
    return not re.search(r'[;:!?#|]|\.(?:\s|$)', gap)


def candidates(text, a, b, names):
    """Vocabulary matches inside text[a:b] (one table cell): [dict(start, end, name_end, key, lists, composed, tagged)]."""
    cell = text[a:b]
    tags = [(m.start(), m.end()) for m in TAG.finditer(cell)]
    clean = list(cell)
    for s, e in tags:
        clean[s:e] = ' ' * (e - s)
    for s, e in [(s, e) for _, s, e in find_dates(cell)] + [m.span() for m in ANY_DATE.finditer(cell)]:
        clean[s:e] = '#' * (e - s)
    clean = ''.join(clean)
    tokens = [(m.group().lower(), m.start(), m.end()) for m in re.finditer(r'[A-Za-z0-9]+', clean)]
    out, i = [], 0
    while i < len(tokens):
        word = tokens[i][0]
        limit = min(names.longest.get(word, 0), len(tokens) - i)
        for n in range(1, limit):
            if not _same_phrase(clean[tokens[i + n - 1][2]:tokens[i + n][1]]):
                limit = n
                break
        n, lists = 0, set()
        for size in range(limit, 0, -1):
            lists = names.which(' '.join(t[0] for t in tokens[i:i + size]))
            if lists:
                n = size
                break
        composed = 0
        if word in names.vaccine_first:                                   # "Influenza, seasonal, injectable, preservative free"
            j = i + 1
            while j < len(tokens) and tokens[j][0] in names.vaccine_words and re.fullmatch(r'[\s,\-/()+]*', clean[tokens[j - 1][2]:tokens[j][1]]):
                j += 1
            while j - 1 > i and tokens[j - 1][0] in LINKS:
                j -= 1
            composed = j - i if j - i >= 2 else 0
        size = max(n, composed)
        if not size:
            i += 1
            continue
        start, name_end = tokens[i][1], tokens[i + size - 1][2]
        if composed > n:
            lists = set()
        end, tagged = name_end, False
        for s, e in tags:
            if s <= name_end + 1 and e > name_end and not cell[name_end:s].strip(' )'):
                end, tagged = e, True
        out.append(dict(start=a + start, end=a + end, name_end=a + name_end, key=' '.join(t[0] for t in tokens[i:i + size]),
                        lists=lists, composed=composed >= n and composed >= 2, tagged=tagged))
        i += size
    return out


def entry_end(text, start, name_end, cell_end):
    """Where the name of a vaccine entry ends (I58). Signal: a list line or table cell holds one entry, so a name that starts its cell runs to the
    end of the cell, not to the last word the CVX list happens to use. It stops at a date, at wording that makes the line a sentence ("was given"),
    at ";", ":" or "|", and a status word, a semantic tag or punctuation at the end is not part of it."""
    rest = text[name_end:cell_end]
    cuts = [d[1] for d in find_dates(rest)] + [m.start() for m in (ANY_DATE.search(rest), SENTENCE_GOES_ON.search(rest)) if m]
    rest = rest[:min(cuts)] if cuts else rest
    while True:
        shorter = rest.rstrip(' \t,;:-–—/.')
        for tail in (TAG, CUE['status']):
            found = [m for m in tail.finditer(shorter.lower()) if m.end() == len(shorter)]
            if found:
                shorter = shorter[:found[-1].start()]
        if shorter.endswith('('):
            shorter = shorter[:-1]
        if shorter == rest:
            break
        rest = shorter
    if len(text[start:name_end + len(rest)].split()) > MAX_ENTRY_WORDS:
        return name_end
    return name_end + len(rest)


def _words(s):
    return re.findall(r'[a-z]+', s.lower())


def _rest_of(line_part):
    """The words of a piece of a line once bullets, dates, tags, numbering and status words are taken out."""
    s = B.BULLET.sub('', line_part)
    for _, a, b in reversed(find_dates(s)):
        s = s[:a] + ' ' + s[b:]
    s = ANY_DATE.sub(' ', s)
    s = CUE['status'].sub(' ', TAG.sub(' ', s).lower())
    return re.findall(r'[a-z]{2,}', s)


def find(text, names, blocks, breaks=(), taken=()):
    """-> (specs, unclassified drug mentions, {index in taken: mark}). `taken`: (start, end, kind) of the facts already found on the page."""
    bounds = sentence_bounds(text)
    specs, flags, unclassified, seen = [], {}, 0, set()
    covered = 0                         # the end of the last vaccine entry: what is inside it is part of its name

    def scope(start, end):
        lo = max(x for x in bounds if x <= start)
        hi = min(x for x in bounds if x >= end)
        return text[lo:start].lower(), text[end:hi].lower()

    for n, (start, end, kind) in enumerate(taken):
        if kind == 'medication':
            before, _ = scope(start, end)
            if CUE['allergy'].search(' '.join(before.split()[-NEAR_WORDS:])):
                flags[n] = 'allergy_cue'
            elif B.section_at(blocks, start) in ('allergies', 'family'):
                flags[n] = 'section_conflict'

    offset = 0
    for line in text.split('\n'):
        line_end = offset + len(line)
        if switches.on('f1b') and B.looks_like_heading(line) and line.rstrip().endswith(':'):       # F1b: a heading phrase with nothing after its colon holds no entry
            offset = line_end + 1
            continue
        dates = find_dates(line)
        dated = bool(dates) or bool(ANY_DATE.search(line))
        for a, b in _cells(line, offset, breaks):
            cell = text[a:b]
            label = LABEL.match(B.BULLET.sub('', cell.lstrip(' |')))
            label_end = a + cell.index(':') + 1 if label else None
            label_cat = B.category(label.group()[:-1]) if label else None
            for c in candidates(text, a, b, names):
                if any(c['start'] < e and s < c['end'] for s, e, _ in taken) or c['start'] < covered:
                    continue
                key, lists = c['key'], c['lists']
                single = ' ' not in key
                if key in NOT_A_NAME or B.category(key) or (single and len(key) < 4):
                    continue
                before, after = scope(c['start'], c['end'])
                near = ' '.join(before.split()[-NEAR_WORDS:])
                if 'no known' in before:
                    continue
                block = B.section_at(blocks, c['start'])
                in_label = label_end is not None and c['start'] >= label_end
                where = label_cat if in_label and label_cat else block
                head = text[(label_end if in_label else a):c['start']]
                vaccine = (c['composed'] or 'vaccine' in lists) and not (lists & {'condition', 'procedure'} and not MARKER.search(key)
                                                                      and 'vaccine' not in lists and where != 'immunizations')
                if vaccine and not _rest_of(head):
                    end = entry_end(text, c['start'], c['name_end'], b)
                    if end > c['name_end']:
                        c = dict(c, name_end=end, end=max(end, c['end']))
                item = not _rest_of(head) and len(_rest_of(text[c['end']:b])) <= TAIL_WORDS
                listed = item or in_label
                status = bool(CUE['status'].search((text[offset:c['start']] + ' ' + text[c['end']:line_end]).lower()))       # not a word of the name itself
                family = where == 'family' or bool(CUE['family'].search(before))
                reach = CUE['use'].split(near)[-1]                # "no complaints, taking X": a current-use verb ends the reach of a negation
                negated = bool(CUE['negated'].search(reach)) or bool(NEGATED_AFTER.match(after))
                kind = evidence = None
                confidence = STRONG
                # a pseudo-negation ("no change in X") still shows that the line speaks of X, but does not mark it negated
                denied = bool(CUE['negated'].search(context_cues.NO_FURTHER.sub(' ', context_cues.PSEUDO.sub(' ', reach)))) or bool(NEGATED_AFTER.match(after))
                context = 'negated' if denied else 'family' if family else 'affirmed'
                marks = []

                phrase = 'condition' in lists and bool(ALLERGY_PHRASE.search(key))
                substance = bool(lists & {'ingredient', 'substance'})
                if phrase:
                    kind, evidence = 'allergy', 'allergy phrase'
                elif substance and (CUE['allergy'].search(near) or (in_label and label_cat == 'allergies') or (where == 'allergies' and listed)):
                    kind = 'allergy'
                    evidence = 'cue' if CUE['allergy'].search(near) else 'label' if in_label and label_cat == 'allergies' else 'heading'

                if not kind and (c['composed'] or 'vaccine' in lists):
                    also_clinical = bool(lists & {'condition', 'procedure'}) or bool(names.which(key) & {'condition', 'procedure'})
                    if not (also_clinical and not MARKER.search(key) and 'vaccine' not in lists and where != 'immunizations'):
                        dose = bool(CUE['immunisation'].search(before) or CUE['immunisation'].search(after))
                        if where == 'immunizations' and listed or dose:
                            kind, evidence = 'immunisation', 'heading' if where == 'immunizations' else 'cue'
                            confidence = STRONG if 'vaccine' in lists else 0.80
                        elif dated and not single:
                            kind, evidence, confidence = 'immunisation', 'line with date', WEAK

                if not kind and lists & {'condition', 'procedure'} and not phrase:
                    after_cue = any(after.lstrip().startswith(w) for w in CUES['procedure_after'])
                    proc_cue = bool(CUE['procedure'].search(before)) or after_cue or negated
                    if 'procedure' in lists and not single and (proc_cue or where == 'procedures' or 'condition' not in lists):
                        if proc_cue:
                            kind, evidence = 'procedure', 'cue'
                        elif where == 'procedures' and listed:
                            kind, evidence = 'procedure', 'heading'
                        elif item and dated:
                            kind, evidence, confidence = 'procedure', 'line with date', WEAK
                    if not kind and 'condition' in lists:
                        cue = bool(CUE['condition'].search(before)) or bool(CUE['family'].search(before)) or negated       # "denies X" is a record too: marked, not dropped
                        if cue:
                            kind, evidence = 'condition', 'cue'
                        elif where in ('problems', 'family') and listed:
                            kind, evidence = 'condition', 'heading'
                        elif item and not single and (dated or status):
                            kind, evidence, confidence = 'condition', 'line with date or status', WEAK
                        elif switches.on('r2') and item and single and dated and status and len(key) >= R2_MIN_LETTERS:       # R2 (Phase 4 item 1, change 2)
                            kind, evidence, confidence = 'condition', 'one-word entry with date and status', WEAK

                if not kind and 'ingredient' in lists and key not in NOT_A_DRUG and len(key) >= 4:
                    stopped = bool(CUE['stopped'].search(near)) or bool(CUE['stopped'].search(' '.join(after.split()[:4])))
                    use = (bool(CUE['use'].search(before)) or bool(CUE['use_immediate'].search(' '.join(before.split()[-1:])))
                           or bool(CUE['use_after'].search(' '.join(after.split()[:5]))))
                    if negated or stopped or use:
                        kind, confidence = 'medication', WEAK
                        evidence = 'negation cue' if negated else 'stop cue' if stopped else 'use cue'
                        if stopped and not denied:
                            context, marks = 'family' if family else 'historical', ['stopped']
                    else:
                        unclassified += 1

                if not kind or (kind, key, offset) in seen:
                    continue
                seen.add((kind, key, offset))
                if kind == 'immunisation':
                    covered = c['end']
                if where in CLINICAL_BLOCKS and where != EXPECTED[kind] and where != 'family':
                    marks = marks + ['section_conflict']
                    confidence -= 0.10
                if kind == 'condition' and 'condition_observation' in lists:     # Phase 4 item 1 (A2): a name that only a Clinical Finding filed under Observation holds
                    marks = marks + ['observation_finding']
                if c['tagged']:
                    confidence += TAG_BONUS
                specs.append(dict(kind=kind, start=c['start'], end=c['end'], name=text[c['start']:c['name_end']], date=_date_of(dates, offset, c['start'], kind),
                                  context=context, evidence=evidence, confidence=round(confidence, 2), marks=marks, tagged=c['tagged']))
        offset = line_end + 1
    return specs, unclassified, flags
