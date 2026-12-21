"""Phase 3 item 3: which pages look like a copy of another page? Under the never-delete rule (docs/phase3_design.md, item 3).

A flag never removes anything: the page stays in its document, in pages.json and in extraction; its facts go to review ("suspected copy of page N").

Signals (a re-faxed or re-scanned page repeats its content including every value; two pages of one template differ in values; chrome repeats on
every page and says nothing about copying), all of which must hold after the chrome is masked:
  - the same page type;
  - the same multiset of numbers and dates (on a scan at least 95% of them, to allow misread digits);
  - text similarity of at least 0.95;
  - the two pages do not print different patient identities (item 1).
Chrome = lines printed on at least 80% of the pages, page numbers, and the date and time of a print or transmission stamp.
The limits are the ones fixed in the design before the build.
"""
import collections
import difflib
import os
import re
import sys

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import identity

SIMILARITY = 0.95
SCAN_NUMBERS = 0.95
MIN_TEXT = 30                                        # a page with less than this much text cannot be compared

PAGE_NUMBER = re.compile(r'(?i)\b(?:page|pg\.?|p\.)\s*\d+(?:\s*(?:of|/)\s*\d+)?\b|^\s*\d+\s+of\s+\d+\s*$')
STAMP_LINE = re.compile(r'(?i)\b(?:printed|print date|print time|generated|faxed|transmitted)\b')
STAMP = re.compile(r'(?i)\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b|\b\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?|\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b|\b[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4}\b')
NUMBER = re.compile(r'\d+(?:[.,:/\-]\d+)*')


def unstamped(text):
    """The page text without page numbers, and without the dates and times of a print or transmission stamp line."""
    out = []
    for line in text.split('\n'):
        line = PAGE_NUMBER.sub(' ', line)
        if STAMP_LINE.search(line):
            line = STAMP.sub(' ', line)
        out.append(line)
    return '\n'.join(out)


def masked(texts):
    """{page: text} -> {page: text without chrome}. The chrome lines are found after page numbers and stamps are out, so that a running
    footer that differs only in its page number is still one line."""
    plain = {p: unstamped(t) for p, t in texts.items()}
    chrome = identity.chrome_lines(list(plain.values()))
    return {p: identity.strip_chrome(t, chrome) for p, t in plain.items()}


def _words(text):
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text.lower()).split())


def same_numbers(a, b, scanned):
    x, y = collections.Counter(NUMBER.findall(a)), collections.Counter(NUMBER.findall(b))
    if not scanned:
        return x == y
    most = max(sum(x.values()), sum(y.values()))
    return not most or sum((x & y).values()) >= SCAN_NUMBERS * most


def similar(a, b):
    if min(len(a), len(b)) < MIN_TEXT or 2 * min(len(a), len(b)) < SIMILARITY * (len(a) + len(b)):
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.quick_ratio() >= SIMILARITY and m.ratio() >= SIMILARITY


def different_patients(a, b):
    """Do the two pages print patient identifiers that disagree? (A page that prints none disagrees with nothing.)"""
    x, y = identity.read_identity(a), identity.read_identity(b)
    ref = dict(dobs=set().union(*y['dobs']) if y['dobs'] else set(), ids=set(y['ids']), names=y['names'])
    return bool(identity.compare(x, ref)[1])


def find(records):
    """records: [dict(page, text, ptype, from_layer)] of the pages that are not blank. -> [(page, page)] of pages that look like copies."""
    text = masked({r['page']: r['text'] for r in records})
    words = {p: _words(t) for p, t in text.items()}
    pairs = []
    for i, a in enumerate(records):
        for b in records[i + 1:]:
            p, q = a['page'], b['page']
            if a['ptype'] != b['ptype']:
                continue
            if not same_numbers(text[p], text[q], scanned=not (a.get('from_layer') and b.get('from_layer'))):
                continue
            if similar(words[p], words[q]) and not different_patients(text[p], text[q]):
                pairs.append((p, q))
    return pairs
