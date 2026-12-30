"""Phase 2 Step 2.5e: the page's blocks, found by the shape of their heading lines (medspaCy's default headings missed most of them).

Signals (hold at any hospital, because they are how printed documents are laid out):
  * a heading is a whole line of at most 8 words with no digit that ends in ":" or is printed mostly in capitals; a bulleted line is an item, not a heading;
  * a block runs from its heading to the next heading, to an empty line after its content, or to the end of the page (never across pages);
  * a heading that is not a known section name still ends the block before it ("unlabelled"), so a label cannot leak onto a later list;
  * the category is the whole heading text against standard section names (vocab/sections.json), allowing only general qualifier words around the name.
A block never creates a fact. It is evidence: it can support a mention, or contradict it (the fact then goes to review).
"""
import json
import os
import re

from extractor import switches

HERE = os.path.dirname(os.path.abspath(__file__))
VOCAB = json.load(open(os.path.join(HERE, 'vocab', 'sections.json'), encoding='utf-8'))
QUALIFIERS = set(VOCAB['qualifiers'])
RECORD_STATE = set(VOCAB['qualifiers_record_state'])     # R1 (Phase 4 item 1, change 2): ten hand-chosen words, see the note beside them in sections.json
BULLET = re.compile(r'^\s*(?:[-*•·‣◦▪■□☐☒�»>]+|\(?\d{1,3}[.)])\s+')
MAX_HEADING_WORDS = 8


def words_of(text):
    return re.findall(r'[a-z0-9]+', text.lower())


def category(heading):
    """The section category of a heading text, or None."""
    text = re.sub(r'\([^)]*\)', ' ', heading)
    words = words_of(text)
    if not words or len(words) > MAX_HEADING_WORDS:
        return None
    joined = ' ' + ' '.join(words) + ' '
    allowed = QUALIFIERS | RECORD_STATE if switches.on('r1') else QUALIFIERS
    for name, phrases in VOCAB['categories']:
        for phrase in sorted(phrases, key=len, reverse=True):
            if phrase == 'conditions' and f' {phrase} of ' in joined and switches.on('f2'):      # F2: "conditions of admission" is a legal text, not a list of conditions
                continue
            if f' {phrase} ' in joined and all(w in allowed for w in joined.replace(f' {phrase} ', ' ', 1).split()):
                return name
    return None


def looks_like_heading(line):
    s = line.strip()
    if not s or BULLET.match(line) or len(s.split()) > MAX_HEADING_WORDS or any(c.isdigit() for c in s):
        return False
    if s.endswith(':'):
        return True
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.8


def find_blocks(text, is_item=None):
    """[dict(start, end, category or None, title)] in page-text offsets. `is_item(line_text)` true: the line is a list item, not a heading
    (a condition or medicine printed in capitals)."""
    blocks, offset, current, content = [], 0, None, False
    for line in text.split('\n'):
        stripped = line.strip().rstrip(':').strip()
        if looks_like_heading(line) and (category(stripped) or not (is_item and is_item(stripped))):
            if current:
                current['end'] = offset
            current = dict(start=offset, end=len(text), category=category(stripped), title=stripped)
            blocks.append(current)
            content = False
        elif not line.strip():
            if current and content:
                current['end'] = offset
                current = None
        else:
            content = True
        offset += len(line) + 1
    return blocks


def section_at(blocks, offset):
    """The category of the block that holds `offset`, or None (no block, or an unlabelled one)."""
    for b in blocks:
        if b['start'] <= offset < b['end'] or b['start'] == offset:
            return b['category']
    return None
