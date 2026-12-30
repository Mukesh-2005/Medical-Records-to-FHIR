"""Phase 2 Step 2.5d: sections and ConText for one packet, run by the trial environment's Python (never imported by the main pipeline).

Why a separate process: medspaCy 1.3.1 needs spaCy below 3.8 and numpy below 2, while the project's .venv has numpy 2 (onnxruntime, opencv, pandas and others need it).
Input (stdin, JSON): {"pages": [{"page": n, "text": str, "targets": [[start, end, id], ...]}]}
Output (stdout, JSON): {"pages": {n: {"sections": [{"category", "title", "start", "end", "body_start", "body_end"}]}},
                        "targets": {id: {"section": category or None, "negated", "historical", "hypothetical", "family", "uncertain": bool}},
                        "seconds": float, "peak_mb": float, "versions": {...}}
Rules: medspaCy's own default section headings and its default ConText rules (general clinical vocabulary; nothing taken from any packet).
Marking only: nothing is added or removed; the caller attaches the marks to facts it already has.
Phase 3 item 2 (context_cues.py): a clause also ends at a sentence stop inside a line; a few standard cues medspaCy lacks are added; a cue that is
part of a mention's own name, "history and physical", or a relative outside a relationship structure does not count. Section headings ("Family
History") still mark what stands under them.
"""
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # run with -I: the script's folder is not on the path by itself
import context_cues

# the standard trigger families medspaCy's defaults lack (category, direction). Cues that FOLLOW a mention ("... ruled out", "... denied") are
# read by context_cues.NEGATION_AFTER: medspaCy's forward rule for "ruled out" shadows a backward one with the same words.
MORE_CUES = [(w, 'HISTORICAL', 'FORWARD') for w in ('previously', 'status post', 's/p')] + \
            [(w, 'POSSIBLE_EXISTENCE', 'FORWARD') for w in ('suspected', 'probable')] + \
            [(w, 'HISTORICAL', 'FORWARD') for w in ('previous episode', 'previous episodes')]
FLAG_OF = dict(negated='NEGATED_EXISTENCE', historical='HISTORICAL', family='FAMILY', hypothetical='HYPOTHETICAL', uncertain='POSSIBLE_EXISTENCE')
FLAG_OF_SECTION = dict(family_history='family', past_medical_history='historical')
# I139. medspaCy's sectionizer recognises a heading only with its colon ("DISCHARGE MEDICATIONS:"). Typeset reports print many headings as a line of their own with no colon,
# and a history or family section then ran on to the end of the page and marked every mention below it historical or family. A line that holds nothing but a standard clinical
# heading ends such a section, with or without the colon. The headings are medspaCy's own default section list (read from the library at run time, the history and family headings
# left out because they start a section instead of ending one) and the section titles of HL7 C-CDA R2.1; no word was taken from a test page. Only a whole line counts: the
# words "medications were reviewed" inside a sentence, or a longer line that merely starts with a heading, do not.
SECTION_FLAGGED = ('past_medical_history', 'family_history')
CCDA_TITLES = ('plan of treatment', 'plan of care', 'assessment and plan', 'allergies and intolerances', 'medications administered', 'hospital discharge instructions',
               'hospital discharge medications', 'hospital discharge diagnosis', 'procedures', 'results', 'immunizations', 'reason for visit', 'reason for referral',
               'review of systems', 'vital signs')


def heading_key(line):
    return ' '.join(line.strip().rstrip(':').split()).lower()


def heading_table(sectionizer):
    table = {heading_key(r.literal) for r in sectionizer.rules if r.category not in SECTION_FLAGGED and r.literal}
    return table | set(CCDA_TITLES)


def heading_starts(text, table):
    """Offsets of the lines that hold nothing but a standard clinical heading."""
    out, offset = [], 0
    for line in text.split('\n'):
        if line.strip() and heading_key(line) in table:
            out.append(offset + len(line) - len(line.lstrip()))
        offset += len(line) + 1
    return out


def peak_mb():
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD), ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                    ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t), ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaNonPagedPoolUsage', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    kernel, psapi = ctypes.WinDLL('kernel32'), ctypes.WinDLL('psapi')
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return round(c.PeakWorkingSetSize / 2 ** 20, 1)


def line_ends(text):
    """Offsets of the first character of every printed line that starts a new sentence.
    Signal: medspaCy ends a sentence at a full stop, so the lines of a table or list (which end without one) run together and a word in one row
    (a heading, a status) then reaches every row below it. A printed line that does not fill the page's text width ends where it ends; only a
    line that reaches near the full width and has no closing punctuation is a wrapped line of prose and continues. True for any typeset page."""
    lines = text.split('\n')
    width = max((len(x) for x in lines), default=0)
    out, offset = [], 0
    for i, line in enumerate(lines):
        nxt = offset + len(line) + 1
        wrapped = len(line) >= 0.8 * width and line.rstrip()[-1:] not in ('.', ':', ';', '!', '?', '')
        if i + 1 < len(lines) and not wrapped:
            out.append(nxt)
        offset = nxt
    return out


def flags(entity, doc, text, spans, heads=()):
    """The entity's marks, counting only the cues that pass context_cues.keep_cue; a mark that came from the section heading stays."""
    modifiers = list(entity._.modifiers)
    out = {}
    section = entity._.section
    ended = bool(section is not None and entity._.section_category in SECTION_FLAGGED and any(doc[section.title_end - 1].idx < h <= entity.start_char for h in heads))
    for flag, category in FLAG_OF.items():
        mine = [m for m in modifiers if m.category == category]
        kept = [m for m in mine if context_cues.keep_cue(category, doc[m.modifier_span[0]:m.modifier_span[1]].start_char,
                                                         doc[m.modifier_span[0]:m.modifier_span[1]].end_char, text, spans)]
        from_section = False if ended else FLAG_OF_SECTION.get(entity._.section_category) == flag or (not mine and bool(getattr(entity._, 'is_' + flag)))
        out[flag] = bool(kept) or from_section
    sentence = entity.sent
    if context_cues.past(text, entity.start_char, entity.end_char, sentence.start_char, sentence.end_char, spans):
        out['historical'] = True
    line_end = text.find('\n', entity.end_char)
    after = context_cues.NEGATION_AFTER.match(text[entity.end_char:len(text) if line_end < 0 else line_end])
    if after and not context_cues.overlaps(entity.end_char + after.start(), entity.end_char + after.end(), spans):
        out['negated'] = True
    return out


def main():
    t0 = time.time()
    request = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    from loguru import logger
    logger.remove()                                   # PyRuSH logs every sentence boundary at DEBUG level
    import medspacy
    import spacy
    from medspacy.context import ConTextRule
    nlp = spacy.blank('en')
    nlp.max_length = 2_000_000
    for name in ('medspacy_pyrush', 'medspacy_context', 'medspacy_sectionizer'):
        nlp.add_pipe(name)
    pyrush, context, sectionizer = (nlp.get_pipe(n) for n in ('medspacy_pyrush', 'medspacy_context', 'medspacy_sectionizer'))
    table = heading_table(sectionizer)
    context.add([ConTextRule(literal=w, category=c, direction=d) for w, c, d in MORE_CUES])
    pages, targets = {}, {}
    for page in request['pages']:
        doc = nlp.make_doc(page['text'])
        doc = pyrush(doc)
        starts = set(line_ends(page['text'])) | set(context_cues.clause_starts(page['text']))
        for token in doc:
            if token.idx in starts and token.i:
                token.is_sent_start = True
        ents = []
        for start, end, ident in page['targets']:
            span = doc.char_span(start, end, label='TARGET', alignment_mode='expand')
            if span is not None and not any(e.start < span.end and span.start < e.end for e in ents):
                ents.append(span)
        doc.ents = ents
        doc = context(doc)
        doc = sectionizer(doc)
        sections = []
        for s in doc._.sections:
            if s.category is None:
                continue
            title = doc[s.title_start:s.title_end]
            sections.append(dict(category=s.category, title=title.text, start=title.start_char, end=title.end_char,
                                 body_start=doc[s.body_start:s.body_end].start_char if s.body_end > s.body_start else title.end_char,
                                 body_end=doc[s.body_start:s.body_end].end_char if s.body_end > s.body_start else title.end_char))
        heads = heading_starts(page['text'], table)
        for sec in sections:                                                  # the section as diagnostics show it ends at the heading, too
            if sec['category'] in SECTION_FLAGGED:
                cut = next((h for h in heads if sec['end'] < h < sec['body_end']), None)
                if cut is not None:
                    sec['body_end'] = cut
        pages[str(page['page'])] = dict(sections=sections)
        spans = [(start, end) for start, end, _ in page['targets']]
        for start, end, ident in page['targets']:
            e = next((x for x in doc.ents if x.start_char <= start < x.end_char or start <= x.start_char < end), None)
            if e is None:
                continue
            targets[str(ident)] = dict(section=e._.section_category, **flags(e, doc, page['text'], spans, heads))
    sys.stdout.write(json.dumps(dict(pages=pages, targets=targets, seconds=round(time.time() - t0, 2), peak_mb=peak_mb(),
                                     versions=dict(spacy=spacy.__version__, medspacy=getattr(medspacy, '__version__', '1.3.1')))))


if __name__ == '__main__':
    main()
