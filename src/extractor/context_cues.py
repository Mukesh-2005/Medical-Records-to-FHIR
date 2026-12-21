"""Phase 3 item 2: the clause and cue rules around medspaCy's ConText (docs/phase3_design.md, item 2; FAILURES I99). Standard library only:
imported by the pipeline (extractor/context.py) and by the worker that runs in the medspaCy environment (extractor/context_worker.py).

Signals, all general conventions of clinical English and of printed text, no phrase from any packet:
  - a clause ends at the end of a printed line that is not wrapped prose, at ";" and at a full stop followed by a capital (not after a title or
    an abbreviation such as "Dr."), so a negation cannot run on into the next sentence;
  - a word inside a mention's own name is part of the name, not a cue ("... preservative free", "... without contrast");
  - "history and physical" is the name of an examination, not a statement about the past;
  - a family member word ("mother", "uncle") is a family cue for what follows it in the sentence (ConText's family rule); the words "child" and
    "family" name visits and services as often as people, so they count only in a relationship structure: "well child visit" is not family;
  - pseudo-negations hold a negation word and do not negate (NegEx [PSEU]: "no change", "no increase", "not only" ...);
  - "resolved", "previous episode" and "was treated for ... in <an earlier year>" mark a past condition, not a current or a denied one;
  - safety net: a negation or family cue in the same clause that the marker did not link to the mention makes it "uncertain" (never accepted as
    affirmed). The net never invents a negated or family mark."""
import datetime
import re

ABBREVIATIONS = {'dr', 'mr', 'mrs', 'ms', 'st', 'vs', 'no', 'e.g', 'i.e', 'approx', 'prof', 'sr', 'jr'}
STOP = re.compile(r'(?:([A-Za-z./]*)\.|;)[ \t]+(?=[A-Z])|;[ \t]+')
CONTRAST = re.compile(r'(?i)\b(?:but|however|although|except)\b')

RELATIVE = (r'(?:mother|father|sibling|brother|sister|parent|grandmother|grandfather|grandparent|aunt|uncle|cousin|son|daughter|child|children'
            r'|mom|dad|husband|wife|spouse)s?')
# the relative must be followed by a word that relates a condition to them, or stand in a "family history" phrase
FAMILY_STRUCTURE = re.compile(
    rf"(?i)(?:\bfam(?:ily|\.)?\s*(?:history|hx)\b|\bfhx\b|\b(?:maternal|paternal)\b"
    rf"|\b{RELATIVE}(?:['’]s\b|\s*(?::|-|–|w/|\()|\s+(?:also\s+)?(?:had|has|have|having|with|died|diagnosed|history|hx)\b))")

NEGATION_BEFORE = re.compile(r'(?i)\b(?:no(?!\.)|not|denies|denied|without|negative for|free of|absence of|no evidence of|no history of|ruled out)\b')
NEGATION_AFTER = re.compile(r'(?i)^[\s:,\-–]*(?:(?:is|was|are|were|has been|have been)\s+)?(?:denied|ruled out|not seen|not present|absent|negative)\b')
HISTORY_AND_PHYSICAL = re.compile(r'(?i)^\s*(?:and|&)\s+physical\b')
# NegEx's pseudo-negations (its trigger list, tag [PSEU]): the "no ... change / increase" family and "not only". A mention after one is not denied.
PSEUDO = re.compile(r'(?i)\b(?:no\s+(?:(?:significant\s+interval|significant|interval|suspicious|definite)\s+)?change|no\s+increase|not\s+only)\b')
# "no further" is NOT in NegEx's list: it does not mark anything negated, but the safety net still holds the mention back ("no further X" may mean
# that X has stopped).
NO_FURTHER = re.compile(r'(?i)\bno\s+further\b')
# words that name a person in the family by themselves. "child" counts only after a possessive; "family" / "fam" need FAMILY_STRUCTURE.
MEMBER = re.compile(r'(?i)^(?:(?:mother|father|sibling|brother|sister|parent|grandmother|grandfather|grandparent|grandson|granddaughter'
                    r'|grandchild|grandchildren|aunt|uncle|cousin|son|daughter|mom|dad|husband|wife|spouse)(?:[\'’]?s)?)$')
CHILD = re.compile(r'(?i)^child(?:ren)?(?:[\'’]?s)?$')
POSSESSIVE_BEFORE = re.compile(r'(?i)\b(?:her|his|their)\s+$')
# "resolved" said of a mention in a sentence or a note: the condition is over (historical). A linking word or mark must tie it to the mention
# ("now resolved", "has resolved", "X: resolved", "X (resolved)") or the sentence must end after it ("X resolved."). A bare word in a table's
# status column is left alone. "not / partially resolved" do not match: only these words may stand between.
_TIME = r'(?:\s+(?:\w+\s+){1,2}ago|\s+in\s+(?:19|20)\d\d)?'
_LINK = r'(?:has|have|had|is|was|are|were|now|since|which|it|completely|fully|been)'
RESOLVED_AFTER = re.compile(rf'(?i)^{_TIME}(?:\s*[,:(\-–]\s*(?:{_LINK}\s+){{0,4}}resolved\b|\s+(?:{_LINK}\s+){{1,4}}resolved\b|\s+resolved\s*[.;])')
RESOLVED_BEFORE = re.compile(r'(?i)(?:^\s*|[.;:,]\s*|\b(?:a|an|the|with|of|her|his|has)\s+)resolved\s+$')
TREATED = re.compile(r'(?i)\btreated\s+for\b')
STILL_TREATED = re.compile(r'(?i)\b(?:is|are|being|currently|now)\s+(?:\w+\s+)?$')
IN_YEAR = re.compile(r'(?i)\bin\s+((?:19|20)\d\d)\b')


def clause_starts(text):
    """Offsets where a new clause starts inside a line: after "; " and after ". " before a capital letter."""
    out = []
    for m in STOP.finditer(text):
        word = (m.group(1) or '').lower().strip('.')
        if m.group(1) is not None and (word in ABBREVIATIONS or len(word) == 1):       # "Dr. Smith", an initial
            continue
        out.append(m.end())
    return out


def overlaps(start, end, spans):
    return any(start < e and s < end for s, e in spans)


def inside(pattern, text, at):
    """Is position `at` inside a match of the pattern on its line?"""
    lo = text.rfind('\n', 0, at) + 1
    return any(m.start() <= at < m.end() for m in pattern.finditer(text, lo, min(len(text), at + 40)))


def past(text, start, end, lo, hi, spans, year=None):
    """Is the mention at text[start:end], in the sentence text[lo:hi], said to be over? "resolved" next to it, or "treated for" before it and
    "in <a year before this one>" shortly after it ("is / being treated for" does not count)."""
    if RESOLVED_AFTER.match(text[end:hi]) or RESOLVED_BEFORE.search(text[lo:start]):
        return True
    treated = None
    for treated in TREATED.finditer(text, lo, start):
        pass
    if treated is None or STILL_TREATED.search(text[lo:treated.start()]):
        return False
    m = IN_YEAR.search(text, end, hi)
    between = text[end:m.start()] if m else ''
    return bool(m) and len(between.split()) <= 6 and not re.search(r'(?i)\b(?:since|diagnosed)\b', between) \
        and int(m.group(1)) < (year or datetime.date.today().year)


def family_structure(text, start, end):
    """Is the cue at text[start:end] part of a relationship structure? Looked at from a little before the cue to a little after it."""
    lo = max(text.rfind('\n', 0, start) + 1, start - 30)
    for m in FAMILY_STRUCTURE.finditer(text, lo, min(len(text), end + 20)):
        if m.start() < end and start < m.end():
            return True
    return False


def keep_cue(category, start, end, text, target_spans):
    """Does this cue of the marker count? category is medspaCy's ('NEGATED_EXISTENCE', 'HISTORICAL', 'FAMILY', ...)."""
    if overlaps(start, end, target_spans):
        return False                                                       # a word of a mention's own name
    if category == 'HISTORICAL' and HISTORY_AND_PHYSICAL.match(text[end:end + 20]):
        return False
    cue = text[start:end].strip()
    if category == 'FAMILY' and not (MEMBER.match(cue) or CHILD.match(cue) and POSSESSIVE_BEFORE.search(text[max(0, start - 8):start])
                                     or family_structure(text, start, end)):
        return False
    if category == 'NEGATED_EXISTENCE' and (inside(PSEUDO, text, start) or inside(NO_FURTHER, text, start) or 'resolved' in cue.lower()):
        return False
    return True


def _clause(text, start, end):
    """(offset, offset) of the clause around text[start:end]: the printed line, cut at sentence stops, semicolons and contrast words."""
    lo = text.rfind('\n', 0, start) + 1
    hi = text.find('\n', end)
    hi = len(text) if hi < 0 else hi
    cuts = [c for c in clause_starts(text[lo:hi])] + [m.end() for m in CONTRAST.finditer(text[lo:hi])]
    for c in cuts:
        at = lo + c
        if at <= start:
            lo = max(lo, at)
        elif at >= end:
            hi = min(hi, at)
    return lo, hi


def unlinked_cue(text, start, end, spans):
    """A negation or family cue in the mention's clause (before it, or a "denied / ruled out / absent" right after it) that is not part of any
    mention's name. True means: do not accept the mention as affirmed."""
    head = text[start:end]
    if NEGATION_BEFORE.match(head) or FAMILY_STRUCTURE.match(head):
        return True                                                        # the mention's own name begins with the cue ("no known ...", "family history of ...")
    lo, hi = _clause(text, start, end)
    for pattern in (NEGATION_BEFORE, FAMILY_STRUCTURE):
        for m in pattern.finditer(text, lo, start):
            if not overlaps(m.start(), m.end(), spans) and not inside(PSEUDO, text, m.start()):
                return True
    after = NEGATION_AFTER.match(text[end:hi])
    return bool(after) and not overlaps(end + after.start(), end + after.end(), spans)
