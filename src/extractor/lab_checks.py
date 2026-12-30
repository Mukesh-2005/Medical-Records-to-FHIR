"""Phase 4, round 7: checks that move a lab to review. Each has its own switch and can only hold a fact back, never accept one.

Built by the owner's decision AFTER the results were seen (docs/phase4_round7_results.md): together they miss the round 7 marks. Definitions:
docs/phase4_round7_marks.md. None uses a page type, a name list of any packet or a hospital's wording.

B (CHANGE7_B): the quoted line holds a number that neither the name, the value, the unit nor the printed range accounts for, so the row reader
may have taken the wrong number. Signal: the line itself; it holds for any result row anywhere.
G (CHANGE7_G): the value stands in a table column whose header cell says something specific (not "result", "value", "unit" and the like) that neither
the name nor the unit keeps, so the number means something the fact does not say. Signal: the table's own header row, in any hospital's table.
L (CHANGE7_L): the fact lies in a running sentence (extractor/prose.py), or the medicine reader reads a medicine on its line, so the number is not a
result row. Signal: the shape of the line and the strength after a drug name; no page type, so it holds whatever the document is called."""
import re

from extractor import medicines, mentions, prose, switches

LEFT_OVER = 'the line holds a number that was not read as the value or the range: a person checks which number is the result'
HEADING_LOST = 'the column of this value has a heading that the fact does not keep: a person checks what the number is'
NOT_A_ROW = 'the number was read from a sentence or a medicine line, not from a result row: a person checks whether it is a result'
NUMBER = re.compile(r'(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?(?![A-Za-z0-9])')


def leftover_numbers(f):
    text = f.source_text
    for part in (f.value.get('name'), f.value.get('ref_printed'), f.value.get('unit_printed'), f.value.get('value')):
        if part:
            text = text.replace(str(part), ' ', 1)
    return NUMBER.findall(text)


GENERIC_HEADS = {'result', 'results', 'value', 'values', 'unit', 'units', 'flag', 'flags', 'range', 'ranges', 'reference', 'ref', 'normal', 'test', 'tests', 'name', 'component', 'observation', 'analyte', 'date',
                 'status', 'comment', 'comments', 'description', 'note', 'notes', 'interpretation', 'abnormal', 'lab', 'measurement', 'parameter', 'item', 'code', 'time', 'specimen', 'method', 'and', 'of', 'the', 'low', 'high', 'interval', 'intervals'}


def heading_of(lines, offsets, breaks, line_no, row_cells, value_cell):
    """The header cell above a table row for the column of the value. The header is the NEAREST line above that has at least two cells and no digit (rows with digits are skipped);
    it counts only when it has as many cells as the row. A blank line, or a prose line of 8 words or more, ends the search."""
    for i in range(line_no - 1, max(-1, line_no - 60), -1):
        if not lines[i].strip() or len(re.findall(r'[A-Za-z]+', lines[i])) >= 8 and not re.search(r'\S {3,}\S|\|', lines[i]):
            return None
        if re.search(r'\d', lines[i]):
            continue
        cells = [lines[i][a - offsets[i]:b - offsets[i]].strip(' |\t') for a, b in mentions._cells(lines[i], offsets[i], breaks)]
        if len(cells) < 2:
            continue
        return cells[value_cell] if len(cells) == len(row_cells) else ('unaligned', cells)
    return None


def lost_heading(text, breaks, span_start, span_end, value):
    """True if the column of the value is headed by a specific word that neither the name nor the unit keeps. `value`: the fact's value dict."""
    lines = text.split('\n')
    offsets, o = [], 0
    for line in lines:
        offsets.append(o)
        o += len(line) + 1
    line_no = max(i for i, off in enumerate(offsets) if off <= span_start)
    cells = list(mentions._cells(lines[line_no], offsets[line_no], breaks))
    if len(cells) < 2:
        return False
    value_at = text.find(str(value.get('value')), span_start, span_end + 1)
    idx = next((i for i, (a, b) in enumerate(cells) if a <= value_at < b), None)
    if idx is None:
        return False
    head = heading_of(lines, offsets, breaks, line_no, cells, idx)
    if head is None or isinstance(head, tuple):
        return False
    specific = set(re.findall(r'[a-z]{3,}', head.lower())) - GENERIC_HEADS
    name = re.sub(r'[^a-z0-9]', '', (value.get('name') or '').lower())
    return bool(specific - {w for w in specific if w in name or w in (value.get('unit') or '').lower()})


def not_a_result_row(f, page):
    text, breaks = page['text'], page.get('breaks', ())
    if any(a <= f.span_start and f.span_end <= b for a, b in prose.running_sentences(text, breaks)):
        return True
    start = text.rfind('\n', 0, f.span_start) + 1
    end = text.find('\n', f.span_start)
    line = text[start:len(text) if end < 0 else end]
    return bool(medicines.rows_on_line(line, {b - start for b in breaks if start <= b < start + len(line)}))


def doubts(f, page):
    """-> the reasons the checks that are on give against a lab fact; `page` is the record the fact quotes."""
    out = []
    if switches.on('b') and leftover_numbers(f):
        out.append(LEFT_OVER)
    if switches.on('g') and lost_heading(page['text'], page.get('breaks', ()), f.span_start, f.span_end, f.value):
        out.append(HEADING_LOST)
    if switches.on('l') and not_a_result_row(f, page):
        out.append(NOT_A_ROW)
    return out
