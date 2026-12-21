"""Does a fact's date belong to the fact? (owner, 2026-12-19; docs/POLICY.md, "Which dates count".)

A date counts for merging only if (a) it is printed on the fact's own line, or (b) it heads the same table or block as the fact: walking up
from the fact to the nearest line that prints a date, no empty line, no standard section heading and no other date lies between. No line
count is used. A fact whose date fails both keeps its date and gets the mark `date_unheaded`; for merging it counts as undated, but it still
never merges with a mention that prints a different date (src/policy.py).

Signals: the printed layout only (an empty line, another date, a heading that is a standard section name from extractor/vocab/sections.json:
family, social, allergies, immunizations, medications, procedures, problems, results). Any other heading-shaped line (a column header, a panel
title) does not break the block: by layout alone it cannot be told from a section heading (FAILURES I122), so only the fixed list of section
names is used. Documents are laid out this way at any hospital; the list is English, so another language would break less and merge more,
which the date guard and the review of every merged record limit.
"""
from extractor.blocks import category, looks_like_heading
from extractor.rows import find_dates


def _section_heading(line):
    return looks_like_heading(line) and category(line.strip().rstrip(':').strip()) is not None


def line_number(lines, offset):
    start = 0
    for number, line in enumerate(lines):
        if start <= offset <= start + len(line):
            return number
        start += len(line) + 1
    return None


def basis(date, offset, lines):
    """'line' (on the fact's own line), 'table' (heads the same table or block), or None. offset: the fact's start in the page text."""
    n = line_number(lines, offset)
    if n is None:
        return None
    if date in [iso for iso, _, _ in find_dates(lines[n])]:
        return 'line'
    for k in range(n - 1, -1, -1):
        found = [iso for iso, _, _ in find_dates(lines[k])]
        if found:
            return 'table' if date in found and len(set(found)) == 1 else None          # the nearest dated line: this date, or another one
        if not lines[k].strip() or _section_heading(lines[k]):
            return None
    return None
