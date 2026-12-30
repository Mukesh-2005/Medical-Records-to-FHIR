"""Stage 3: find clinical facts. Step 2.5a: the plumbing only; the extractor itself (`run`) still returns no facts.

It reads the plain page text, not the type-specific readers' output, so that it works on a document type it has never seen.
The text it reads is `extract_pages` (see read_for_extract), NOT pages.json: Stage 1 and its outputs stay as they are, and a fact quotes
the text of its own page record, whichever reader made it. Every Fact must satisfy
    extract_page[page]['text'][span_start:span_end] == source_text   and   fact.text_source == extract_page[page]['text_source'];
check_quotes rejects (and counts) every fact that does not.
"""
import collections
import os
import re
import statistics

from extractor import blocks, lab_print, lines, medicines, mentions, rows, switches, wrap
from extractor.units import Units
from records import CONTEXTS, KINDS, Fact, is_read


TEXT_FOR_EXTRACT = os.environ.get('EXTRACT_TEXT', 'layer')        # 'layer' = the PDF's own text where a page has one, OCR for every other page; 'ocr' = OCR everywhere (Step 2.5g; default switched by the owner on 2026-12-11)


def read_for_extract(pdf, ocr, fates, text=None):
    """One record per page: page, doc_id, fate, text_source ('ocr' or 'text_layer'), skew (degrees), text. This text is for Stage 3 only;
    Stage 1 keeps its own page text (pages.json) and stays on OCR.
    text='ocr': the OCR words regrouped into printed lines after correcting the page's tilt (extractor/lines.py), so a table row stays on one
    line on a tilted scan.
    text='layer' (Step 2.5g): a page that qualifies (tools/text_layer.uses_text_layer: enough visible words, no large picture, ordinary
    characters) is read from the PDF's own text, as one printed line per text line; every other page uses OCR as above. A page is never read
    half from each, and each page record says which text its facts refer to (text_source)."""
    text = TEXT_FOR_EXTRACT if text is None else text
    layer = {}
    if text == 'layer' and pdf:
        import pymupdf
        import text_layer
        with pymupdf.open(pdf) as doc:
            for p in ocr:
                page = doc[p['page'] - 1]
                words = text_layer.visible_words(page)
                if text_layer.uses_text_layer(page, words):
                    rec = text_layer.layer_page(page, words)
                    rows_of = collections.defaultdict(list)
                    for w in rec['words']:
                        rows_of[w[-1]].append(w)
                    printed = [rows_of[n] for n in sorted(rows_of)]
                    tall = statistics.median(w[3] for w in rec['words']) if rec['words'] else 0
                    layer[p['page']] = (rec['text'], lines.column_breaks(printed, tall) if printed else [],
                                        dict(words=wrap.geometry(printed), tall=tall, rules=wrap.drawn_rules(page, rec['width'] / page.rect.width)))
    out = []
    for p in ocr:
        geo = None
        if p['page'] in layer:
            (body, breaks, geo), skew, source = layer[p['page']], 0.0, 'text_layer'
        else:
            body, skew, breaks = lines.page_text_and_breaks(p['words']) if p.get('words') else (p['text'], 0.0, [])
            if p.get('words'):
                printed, _ = lines.text_lines(p['words'], skew)
                geo = dict(words=wrap.geometry(printed, skew), tall=statistics.median(w[3] for w in p['words']), rules=[])
            source = p['source']
        out.append(dict(page=p['page'], doc_id=fates[p['page']][0], fate=fates[p['page']][1], text_source=source, skew=round(skew, 3), text=body, breaks=breaks,
                        geometry=geo))                       # word positions for Stage 3 only: run() takes them out again
        if source == 'ocr' and p.get('words'):               # for the flags and limits read from a scan; run() takes it out too
            out[-1]['word_conf'] = lines.word_confidences(printed)
    return out


def check_quotes(packet_id, facts, extract_pages):
    """-> (facts that quote their source exactly, rejected: [dict(fact=Fact, reasons=[...])]). A rejected fact is never passed on."""
    by_page = {p['page']: p for p in extract_pages}
    kept, rejected = [], []
    for f in facts:
        why, page = [], by_page.get(f.page)
        if f.packet_id != packet_id:
            why.append('wrong packet')
        if page is None:
            why.append('no such page')
        else:
            if page['doc_id'] != f.doc_id:
                why.append('page belongs to another document')
            if f.text_source != page['text_source']:
                why.append('text source differs from the page record')
            if not (0 <= f.span_start < f.span_end <= len(page['text'])):
                why.append('span outside the page text')
            elif page['text'][f.span_start:f.span_end] != f.source_text:
                why.append('the quoted text is not at that place on the page')
        if f.kind not in KINDS or f.context not in CONTEXTS:
            why.append('unknown kind or context')
        (rejected if why else kept).append(dict(fact=f, reasons=why) if why else f)
    return kept, rejected


_UNITS = []
_NAMES = []

# Step 2.5e: one switch per kind of mention. A kind that misses a precision line or a wrong-without-warning line of the pass mark is switched
# off here and reported; a recall miss alone does not switch it off (owner, 2026-12-12). EXTRACT_KINDS="condition,allergy" overrides.
# Rule since I58 (owner, 2026-12-12, after the first results): a kind that misses a wrong-without-warning line is switched off here; a kind that
# misses a precision line stays on but every fact of it goes to review (REVIEW_ONLY), so none enters the bundle as fact.
SWITCHES = dict(condition=True, procedure=True, allergy=True, immunisation=True, prose_medication=True)
# FINAL judgement of Step 2.5, applied once (I61; own fax with the fixed harness). Precision lines missed: condition own fax 37.8% (70), own clean 43.9 (80);
# procedure own fax 54.9 (70), own clean 58.8 (80); allergy own fax 66.7 (70), own clean 66.7 (80); prose medication dev 0 of 8 (30);
# vital signs own fax 74.7 (85). Passed: immunisation, lab, medication with a strength (the 2.5c rows: dev 124 of 140, own 93.9, own fax 86.2).
REVIEW_ONLY = {'condition', 'procedure', 'allergy', 'medication_prose', 'vital'}     # as in records.KINDS; medication is split by rule_kind


def rule_kind(f):
    """The kind a fact is judged as by the switch and review rules."""
    if f.kind != 'medication':
        return f.kind
    return 'medication_prose' if f.extraction_method.startswith('mention:') else 'medication_strength'


def kinds_on():
    chosen = os.environ.get('EXTRACT_KINDS')
    if chosen is None:
        return {k for k, on in SWITCHES.items() if on}
    return {k.strip() for k in chosen.split(',') if k.strip()}


def load_names():
    """The vocabulary lists, or None when they have not been built (then no mention is looked for, and the run says so)."""
    if not _NAMES:
        _NAMES.append(mentions.Names() if os.path.exists(mentions.DEFAULT_LISTS) else None)
    return _NAMES[0]


def run(packet_id, extract_pages, documents):
    """-> list of records.Fact. Step 2.5b: lab and vital-sign rows. Step 2.5c: medicines with a strength. Step 2.5e: conditions, procedures,
    allergies, immunizations and drug names without a strength (mentions.py). Pages Stage 1 set aside or dropped are not read.
    Each page record gets its blocks ('blocks') and the number of drug names left unclassified ('unclassified_mentions')."""
    if not _UNITS:
        _UNITS.append(Units())
    facts, carry, carry_med, carry_head = [], {}, {}, {}
    doc_of = {p['page']: p['doc_id'] for p in extract_pages}
    for page in extract_pages:
        geo, sure = page.pop('geometry', None), page.pop('word_conf', None)
        if page['doc_id'] is None or not is_read(page['fate']):
            continue
        chain = page['doc_id']
        # A suspected copy with no neighbour in its document (sent again elsewhere) inherits the document's table headings but passes none on. Any
        # other flagged page is read exactly as an unflagged one: a flag may be wrong, and it must only change where the facts wait.
        if page['fate'] != 'in document' and page['doc_id'] not in (doc_of.get(page['page'] - 1), doc_of.get(page['page'] + 1)):
            chain = f"copy {page['page']}"
            for store in (carry, carry_med, carry_head):
                if page['doc_id'] in store:
                    store[chain] = store[page['doc_id']]
        names, first = load_names(), len(facts)
        page['blocks'] = blocks.find_blocks(page['text'], names.is_item if names else None)
        found, carry[chain] = rows.extract_page(page['text'], _UNITS[0], carry.get(chain), block_dates=switches.on('d1') or switches.on('d1f'), heading_mark=switches.on('d1f'))
        found = whole_names(found, page['text'], geo, _UNITS[0])
        above = carry_head.get(chain, (False, False))
        carry_head[chain] = tuple(a or b for a, b in zip(above, lab_print.headings(page['text'].split('\n'))))
        for r in lab_print.add(found, page['text'], above, sure):                       # Step 2.7c: printed flag and range
            marks = (['unit_repaired'] if r['unit_repaired'] else []) + (['date_inferred'] if r['date_inferred'] else []) + (['date_from_heading'] if r.get('date_from_heading') else []) + r.get('name_marks', []) + ([r['unit_mark']] if 'unit_mark' in r else [])
            if {'flag_confidence', 'limit_confidence'} & set(r.get('lab_print', {})):
                marks.append('read_from_scan')              # a visible mark only: s7_review decides on the confidence
            facts.append(Fact(
                fact_id=f'{packet_id}-{len(facts) + 1:05d}', kind=r['kind'], packet_id=packet_id, doc_id=page['doc_id'], page=page['page'],
                span_start=r.get('quote_start', r['start']), span_end=r.get('quote_end', r['end']),
                source_text=page['text'][r.get('quote_start', r['start']):r.get('quote_end', r['end'])],
                value=dict(name=r['name'], value=r['value'], comparator=r['comparator'], unit=r['unit'], unit_ucum=r['unit_ucum'], unit_printed=r['unit_printed'],
                           unit_confidence=0.0 if 'unit_mark' in r else 0.6 if r['unit_repaired'] else 0.9, **r.get('lab_print', {})),
                date=r['date'], text_source=page['text_source'], extraction_method=f"row pattern ({r['how']}: {r['basis']})" if 'unit_mark' in r else f"row pattern ({r['how']} unit)", marks=marks,
                extraction_confidence=0.75 if r['date_inferred'] or r.get('date_from_heading') else {'table': 0.9, 'alias': 0.9, 'composite': 0.85, 'repaired': 0.8, 'no unit': 0.6, 'unit not recognised': 0.6}[r['how']]))
        meds, carry_med[chain] = rows.extract_page(page['text'], None, carry_med.get(chain), reader=medicines.rows_on_line, breaks=page.get('breaks', ()))
        for r in meds:
            marks = ['date_inferred'] if r['date_inferred'] else []
            facts.append(Fact(
                fact_id=f'{packet_id}-{len(facts) + 1:05d}', kind='medication', packet_id=packet_id, doc_id=page['doc_id'], page=page['page'],
                span_start=r['start'], span_end=r['end'], source_text=page['text'][r['start']:r['end']],
                value=dict(name=r['name'], strength=r['strength'], strength_value=r['strength_value'], strength_unit=r['strength_unit'],
                           dose_form=r['dose_form'], route=r['route'], frequency=r['frequency'],
                           **{k: r[k] for k in ('components', 'brand', 'separator', 'amount') if k in r}),  # only where the line has them
                date=r['date'], text_source=page['text_source'], extraction_method=f"medicine pattern ({r['cues']} cue{'s' if r['cues'] > 1 else ''})", marks=marks,
                extraction_confidence=0.75 if r['date_inferred'] or r['cues'] < 2 and not r['dose_form'] else 0.85))
        on_page = facts[first:]
        for f in on_page:
            f.section = blocks.section_at(page['blocks'], f.span_start)
        if not names:
            continue
        facts.extend(mention_facts(packet_id, page, names, on_page, len(facts)))
    close_facts(facts, {p['page']: p['text'] for p in extract_pages}, load_names())
    return facts


def mention_facts(packet_id, page, names, on_page, number, flags_on=True):
    """The mention facts of one page (Step 2.5e): conditions, procedures, allergies, immunizations and drug names without a strength, as Facts.
    `on_page`: the page's row and medicine facts (the extractor leaves them where they are; a medicine inside an allergy wording or an allergy
    section gets its flag when `flags_on`). `number`: how many facts the packet already holds, so that fact ids go on counting. Sets
    page['unclassified_mentions']. Used by `run` and, for a changed name list, by tools/replay_post.restage3 (which passes flags_on=False: the saved
    medicines already carry their flags)."""
    specs, page['unclassified_mentions'], flags = mentions.find(
        page['text'], names, page['blocks'], page.get('breaks', ()), taken=[(f.span_start, f.span_end, f.kind) for f in on_page])
    if flags_on:
        for n, mark in flags.items():
            on_page[n].marks.append(mark)
    on = kinds_on()
    out = []
    for r in specs:
        if ('prose_medication' if r['kind'] == 'medication' else r['kind']) not in on:
            continue
        out.append(Fact(
            fact_id=f'{packet_id}-{number + len(out) + 1:05d}', kind=r['kind'], packet_id=packet_id, doc_id=page['doc_id'], page=page['page'],
            span_start=r['start'], span_end=r['end'], source_text=page['text'][r['start']:r['end']], value=dict(name=r['name']),
            date=r['date'], context=r['context'], section=blocks.section_at(page['blocks'], r['start']), text_source=page['text_source'],
            extraction_method=f"mention: {r['evidence']}{', printed tag' if r['tagged'] else ''}", marks=r['marks'], extraction_confidence=r['confidence']))
    return out


def close_facts(facts, texts, names):
    """The marks Stage 3 puts on a list of facts once they are all found: a medicine joined to another drug's by "/", and a kind below its precision line."""
    mark_two_drug_products(facts, texts, names)
    for f in facts:
        if rule_kind(f) in REVIEW_ONLY:
            f.marks.append('kind_below_precision')


def whole_names(found, text, geo, units):
    """The lab and vital rows of a page, with names that run over several lines of a table cell joined (extractor/wrap.py), plus the rows
    whose value stands between the name's lines in a bordered cell. A joined row's quote covers every line used."""
    if not geo or not geo['words']:
        return found
    lines_ = text.split('\n')
    starts = [0]
    for line in lines_:
        starts.append(starts[-1] + len(line) + 1)
    words = [line.split(' ') for line in lines_]
    g, tall = geo['words'], geo['tall']
    if [len(w) for w in words] != [len(x) for x in g]:                  # the positions do not belong to this text: change nothing
        return found
    at_char = lambda i, k: starts[i] + sum(len(w) + 1 for w in words[i][:k])
    line_of = lambda offset: text.count('\n', 0, offset)

    def word_of(i, offset):
        return text[starts[i]:offset].count(' ')

    def join(row, i, parts, mark):
        pieces = sorted([(j, ' '.join(words[j][a:b])) for j, a, b in parts] + ([(i, row['name_on_line'])] if row['name_on_line'] else []))
        row['name'] = ' '.join(t for _, t in pieces)
        row['quote_start'] = min([row['start']] + [at_char(j, a) for j, a, _ in parts])
        row['quote_end'] = max([row['end']] + [at_char(j, b - 1) + len(words[j][b - 1]) for j, _, b in parts])
        row['name_marks'] = mark
        if row['kind'] == 'lab' or not row['name'].endswith('blood pressure'):
            row['kind'] = 'vital' if rows.VITAL.search(row['name'].lower()) else 'lab'

    by_line = collections.defaultdict(list)
    for row in found:
        by_line[line_of(row['start'])].append(row)
    lefts = [g[i][r['value_token']][0] for i, rs in by_line.items() for r in rs[:1]]
    def own_row(j, i, name, value_left, value_right):
        """Line j holds a result or a number in the value column, is a heading or a date line, or is a column header above row i."""
        if j in by_line or wrap.is_heading(lines_[j], name) or any(start <= 2 for _, start, _ in rows.find_dates(lines_[j])):
            return True
        there = [w for w, (x0, x1, _) in zip(words[j], g[j]) if x0 < value_right + tall and x1 > value_left - tall]
        return bool(there) and j < i or any(re.fullmatch(r'[<>]?\d+(?:[.,]\d+)?\*?', w) for w in there)

    for i, rs in by_line.items():
        row = rs[0]
        if len(rs) != 1 or 'printed_name' in row:                        # several results on one line, or a blood pressure pair
            continue
        value_word = row['value_token']
        if not wrap.is_table_row(g, i, value_word, tall, lefts):
            continue
        left = g[i][word_of(i, row['start'])][0]
        value_left, value_right = g[i][value_word][0], g[i][value_word][1]
        row['name_on_line'] = row['name']
        cell = wrap.cell_lines(g, geo['rules'], i, left, value_left, value_right, tall)
        if cell is not None:
            if cell:
                join(row, i, cell, [])
        else:
            parts, doubt = wrap.neighbour_lines(g, i, left, value_left, tall, lambda j: own_row(j, i, row['name'], value_left, value_right))
            above = [x for x in parts if x[0] < i]
            if above and not (row['name'][:1].islower() or wrap.unfinished(' '.join(words[above[-1][0]][above[-1][1]:above[-1][2]]))
                              or row['name'].count(']') > row['name'].count('[')):
                parts, doubt = [x for x in parts if x[0] > i], True              # nothing in the words says the line above belongs
            j = i + 1        # "... by Automated" / "count", "... in" / "Serum": the words themselves show the line below continues the name
            if (not any(x[0] > i for x in parts) and j < len(words) and (words[j][0][:1].islower() or wrap.unfinished(row['name'])) and row['name'][:1].isupper()
                    and abs(g[j][0][0] - left) <= tall and not own_row(j, i, row['name'], value_left, value_right)):
                parts, doubt = parts + [(j, 0, wrap._first_chunk(g[j], value_left, tall))], False
            if parts:
                join(row, i, parts, ['name_wrapped'] + (['name_maybe_cut'] if doubt else []))
            elif doubt:
                row['name_marks'] = ['name_maybe_cut']
    # a value centred beside a two-line name has no name on its own line: only a bordered cell can say which words are its name
    for i, line in enumerate(lines_):
        if i in by_line or not geo['rules'] or not line or not line[0].isdigit() and line[0] not in '<>':
            continue
        specs = rows.rows_on_line('zz ' + line, units, bare=False)                   # a stand-in name, so that the value and unit are recognised
        if len(specs) != 1 or specs[0]['name'] != 'zz':
            continue
        spec = specs[0]
        value_word = spec['value_token'] - 1
        neighbours = [j for j in (i - 1, i + 1) if 0 <= j < len(lines_) and g[j]]
        if not neighbours:
            continue
        left = min(g[j][0][0] for j in neighbours)
        cell = wrap.cell_lines(g, geo['rules'], i, left, g[i][value_word][0], g[i][value_word][1], tall)
        if not cell or not any(re.search(r'[A-Za-z]{2}', words[j][a]) for j, a, _ in cell):
            continue
        row = dict(spec, start=starts[i], end=starts[i] + spec['end'] - 3, value_token=value_word, name_on_line='', date=None, date_inferred=False)
        join(row, i, cell, [])
        above = [d for d, _, _ in rows.find_dates(text[:starts[i]])]
        row['date'] = above[-1] if above else None
        found.append(row)
    for row in found:
        sentence = re.search(r'(?i)\b(was|is|were)$', row['name'])      # words of a sentence, not a test name: where it starts is unknown
        if (wrap.unfinished(row['name']) or sentence) and 'name_maybe_cut' not in row.get('name_marks', []):
            row['name_marks'] = row.get('name_marks', []) + ['name_maybe_cut']
    return sorted(found, key=lambda r: r['start'])


def mark_two_drug_products(facts, texts, names):
    """A medicine whose name is joined to another drug's by "/" is half of a product: marked, so that it is never accepted or coded."""
    ingredients = names.lists.get('ingredient', set()) if names else set()
    for f in facts:
        if f.kind != 'medication':
            continue
        text, name = texts[f.page], f.value.get('name') or ''
        at = text.find(name, f.span_start, f.span_end) if name and not f.value.get('components') else -1      # a product: its whole span
        start, end = (at, at + len(name)) if at >= 0 else (f.span_start, f.span_end)
        if medicines.joined_to_another_drug(text, start, end, ingredients.__contains__):
            f.marks.append('combination')


def mark_context(facts, extract_pages):
    """Step 2.5d: ConText marks (marking only), see extractor/context.py. -> (facts, info). The section of a fact comes from the page's blocks."""
    from extractor import context
    return context.mark(facts, extract_pages)
