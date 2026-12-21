"""Phase 2 Step 2.5c: medicine mentions with a strength: name, strength, dose form, route, frequency.

Signals (each holds on a packet from any hospital, because prescribing text is written the same way everywhere):
  1. A number followed by a dose-strength unit (mg, mcg, units, mEq, mg/mL ... from vocab/medicines.json). A ratio unit that is not in the list
     (mg/dL, g/L ...) is a lab unit and is refused: the unit must not be followed by a letter, a digit or "/".
  2. The words right before the strength, up to four, are the name: letters only, no stop words, no number, nothing across a comma, colon or slash.
  3. A second cue after the strength on the same line: a dose form (tablet, capsule, cream...), a route (oral, IV, PO...) or a frequency (daily, BID,
     every 8 hours...). A strength with no such cue is not taken, since "Albumin 4 g" is a lab value, not a medicine. A percent strength needs a dose form.
Two-drug (or more) products, step "reader fix": parts "name strength" joined by "/" or "+" on one line are ONE medicine with several
components: the usual way a combination product is written ("A 250 MG / B 125 MG Oral Tablet"). The same cue rule applies to the whole.
A chain that looks cut off (a "/" or "+" before the first name or after the last part) is not read as a product; the guard below then
sends whatever is read of it to review.
An amount (a number with a volume or count unit: "0.3 ML", "2 tablets") before a name says how much is given: it is never part of the
name. It stays in the quoted words and is kept as `amount`.
Not done here (later sub-steps): a medicine named without a strength, section headings (2.5d), negation and history marks (2.5f).
The word lists carry a `source:` field; nothing was taken from any evaluation packet.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
VOCAB = json.load(open(os.path.join(HERE, 'vocab', 'medicines.json'), encoding='utf-8'))


def _alt(words):
    return '|'.join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))


UNITS = _alt(VOCAB['strength_units'])
STRENGTH = re.compile(r'(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s?(' + UNITS + r')(?![A-Za-z0-9/])', re.I)
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
STOP = set(VOCAB['stop_words'])
FORMS = set(VOCAB['dose_forms'])
MODIFIERS = set(VOCAB['form_modifiers']) | set(VOCAB['routes'])
ROUTES = re.compile(r'(?<![A-Za-z])(' + _alt(VOCAB['routes']) + r')(?![A-Za-z])', re.I)
FREQUENCY = re.compile(r'(?<![A-Za-z0-9])(' + _alt(VOCAB['frequency']) + '|' + '|'.join(VOCAB['frequency_patterns']) + r')(?![A-Za-z0-9])', re.I)
MAX_NAME_WORDS = 4
AMOUNT_UNITS = set(VOCAB['amount_units'])
AMOUNT = re.compile(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?[ \t]?(?:' + _alt(VOCAB['amount_units']) + r')[ \t]*$', re.I)
# the guard against coding one half of a two-drug product: what may stand between a drug name and the "/" that joins it to the next one
PART_STRENGTH = re.compile(r'(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s?(' + UNITS + r')(?![A-Za-z0-9])', re.I)     # "/" may follow: "250 MG/B"
PARENTHESES = r'\(([^()\n]{0,30})\)'                                                                 # a brand name between a name and its strength
LINK = re.compile(r"[ \t]*([/+])[ \t]*([A-Za-z][A-Za-z'\-]*(?:[ \t]+[A-Za-z][A-Za-z'\-]*){0,3})[ \t]*(?:" + PARENTHESES + r'[ \t]*)?')
NOT_IN_A_NAME = STOP | FORMS | MODIFIERS | {'day', 'hour', 'dose', 'daily'}
CUT_OFF = re.compile(r'(?:[ \t]|(?<![A-Za-z])(?:' + _alt(VOCAB['dose_forms'] + VOCAB['form_modifiers'] + VOCAB['routes']) + r')(?![A-Za-z]))*[/+][ \t]*'
                     r'(?!(?:' + _alt(VOCAB['routes']) + r')(?![A-Za-z]))[A-Za-z]{4,}', re.I)
BETWEEN = re.compile(r'(?:[\s\d.,\[\]\-]|\([^()\n]{0,30}\)|(?<![A-Za-z])(?:' + _alt(VOCAB['strength_units'] + VOCAB['dose_forms'] + VOCAB['form_modifiers']
                     + VOCAB['routes']) + r')(?![A-Za-z]))*[/+]\s*', re.I)
NEXT_DOSED = re.compile(r"(?:[A-Za-z][A-Za-z'\-]*\s+){1,4}?(?:\([^()\n]{0,30}\)\s*)?\d+(?:\.\d+)?\s?(?:" + UNITS + r')(?![A-Za-z0-9/])', re.I)


def _names_a_drug(words, is_drug):
    """One of the leading runs of `words` (at least four letters in the first) is a drug name."""
    if not words or len(words[0]) < 4:
        return False
    return any(is_drug(' '.join(re.findall(r'[a-z0-9]+', ' '.join(words[:n]).lower()))) for n in range(1, len(words) + 1))


def joined_to_another_drug(text, start, end, is_drug):
    """The drug name text[start:end] is one of two joined by "/" or "+", the usual ways to write a two-drug product ("A 250 mg / B 125 mg").
    After the name: only strength and form words, then "/" or "+", then a drug name or words with a strength. Before it: "/" or "+" after a
    strength or a drug name. Deliberately generous: a wrong alarm costs a review, a miss codes half a product."""
    slash = BETWEEN.match(text, end)
    if slash:
        rest = text[slash.end():slash.end() + 80]
        lead = re.match(r"(?:[A-Za-z][A-Za-z'\-]*[ \t]*){1,4}", rest)
        if NEXT_DOSED.match(rest) or lead and _names_a_drug(lead.group().split(), is_drug):
            return True
    before = text[:start].rstrip()
    if before.endswith(('/', '+')):
        chunk = before[:-1].rstrip().split('\n')[-1][-60:]
        words = WORD.findall(chunk)
        if STRENGTH.search(chunk) or any(_names_a_drug(words[i:i + 2], is_drug) for i in range(len(words))):
            return True
    return False


def _name_before(line, end, breaks=()):
    """(name, start, form words printed before the strength) of the words directly before `end`, or (None, None, None)."""
    words = [m for m in WORD.finditer(line[:end])]
    taken = []
    for m in reversed(words):
        gap = line[m.end():taken[-1].start()] if taken else line[m.end():end]
        later = taken[-1].start() if taken else end
        if gap.strip(' \t') != '' or len(taken) >= MAX_NAME_WORDS or later in breaks:        # a table-column gap ends the name
            break
        if m.group().lower() in STOP:
            break
        if m.group().lower() in AMOUNT_UNITS and AMOUNT.search(line[:m.end()]):        # "0.3 ML Zedrine": an amount, not the name
            break
        taken.append(m)
    taken.reverse()
    popped = []
    while taken and (taken[-1].group().lower() in FORMS or taken[-1].group().lower() in MODIFIERS):    # "Atorvastatin tablets 40 mg": the form belongs to the form
        popped.append(taken.pop())
    if not taken or not any(len(t.group()) >= 4 for t in taken):
        return None, None, None
    pre = line[popped[-1].start():popped[0].end()] if popped and any(w.group().lower() in FORMS for w in popped) else None
    return line[taken[0].start():taken[-1].end()], taken[0].start(), pre


def _amount(line, name_start, breaks):
    """(where the medicine's words start, the amount) when an amount stands right before the name; else (name_start, None)."""
    found = None if name_start in breaks else AMOUNT.search(line[:name_start])
    return (found.start(), found.group().strip()) if found else (name_start, None)


def _after(line, start, stop):
    """Cues after the strength: (dose_form, route, frequency, end of the last cue used)."""
    rest = line[start:stop]
    end = start
    run, pos, form = [], 0, None
    for m in WORD.finditer(rest):                                   # a run of form words right after the strength: "extended release oral tablet"
        if rest[pos:m.start()].strip(' \t-/') != '':
            break
        w = m.group().lower()
        if w not in FORMS and w not in MODIFIERS:
            break
        run.append(m)
        pos = m.end()
    while run and run[-1].group().lower() not in FORMS:
        run.pop()
    if run:
        form = rest[run[0].start():run[-1].end()]
        end = start + run[-1].end()
    route = ROUTES.search(rest)
    freq = FREQUENCY.search(rest)
    if route:
        end = max(end, start + route.end())
    if freq:
        end = max(end, start + freq.end())
    return form, route.group(1) if route else None, freq.group(1) if freq else None, end


JOINERS = re.compile(r'^\s*(?:/|\+|and)?\s*$', re.I)


def _is_name(words):
    parts = words.lower().split()
    return len(parts[0]) >= 4 and not any(w in NOT_IN_A_NAME for w in parts)


def _product(line, chain, links, breaks):
    """The one medicine that a chain of joined "name strength" parts writes, or None when it cannot be read whole."""
    head = line[:chain[0].start()]
    bracket = re.search(PARENTHESES + r'\s*$', head)
    name, name_start, pre = _name_before(line, bracket.start() if bracket else chain[0].start(), set(breaks))
    if not name:
        return None
    name_start, amount = _amount(line, name_start, breaks)
    if line[:name_start].rstrip().endswith(('/', '+')) or CUT_OFF.match(line, chain[-1].end()):
        return None
    form, route, freq, end = _after(line, chain[-1].end(), len(line))
    form = form or pre
    if not (form or route or freq):
        return None
    if any(m.group(2) == '%' for m in chain) and not (form and form.split()[-1].lower() in VOCAB['percent_forms']):
        return None
    names = [name] + [link.group(2) for link in links]
    separator = links[0].group(1)
    brands = [bracket.group(1)] if bracket else []
    brands += [link.group(3) for link in links if link.group(3)]
    return dict(kind='medication', name=f' {separator} '.join(names),
                components=[dict(name=n, strength_value=m.group(1), strength_unit=m.group(2)) for n, m in zip(names, chain)],
                brand=brands[0] if brands else None, separator=separator, strength=' / '.join(line[m.start():m.end()] for m in chain),
                strength_value=None, strength_unit=None, dose_form=form, route=route, frequency=freq, start=name_start,
                end=max(end, chain[-1].end()), date=None, cues=sum(x is not None for x in (form, route, freq)), **({'amount': amount} if amount else {}))


def products_on_line(line, breaks=()):
    strengths, out, i = list(PART_STRENGTH.finditer(line)), [], 0
    while i < len(strengths) - 1:
        links, j = [], i
        while j + 1 < len(strengths):
            link = LINK.fullmatch(line[strengths[j].end():strengths[j + 1].start()])
            if not link or not _is_name(link.group(2)):
                break
            links.append(link)
            j += 1
        if links:
            product = _product(line, strengths[i:j + 1], links, breaks)
            if product:
                out.append(product)
        i = j + 1
    return out


def rows_on_line(line, breaks=()):
    products = products_on_line(line, breaks)
    found = []                                                      # (match, name, start of its words, form words printed before the strength, amount)
    for m in STRENGTH.finditer(line):
        if any(p['start'] <= m.start() < p['end'] for p in products):    # that strength belongs to a two-drug product
            continue
        name, name_start, pre = _name_before(line, m.start(), set(breaks))
        if name and not (found and name_start < found[-1][0].end()):
            start, amount = _amount(line, name_start, breaks)
            if found and start < found[-1][0].end():                # that number belongs to the medicine before
                start, amount = name_start, None
            found.append((m, name, start, pre, amount))
    out = []
    for i, (m, name, name_start, pre, amount) in enumerate(found):
        stop = found[i + 1][2] if i + 1 < len(found) else len(line)
        stop = min([stop] + [p['start'] for p in products if p['start'] >= m.end()])
        form, route, freq, end = _after(line, m.end(), stop)
        form = form or pre
        if not (form or route or freq) and i + 1 < len(found) and JOINERS.match(line[m.end():found[i + 1][2]]):
            nxt = _after(line, found[i + 1][0].end(), found[i + 2][2] if i + 2 < len(found) else len(line))      # a combination product shares its cues
            form, route, freq = nxt[0] or found[i + 1][3], nxt[1], nxt[2]
            end = m.end()
        unit = m.group(2)
        if unit == '%' and not (form and form.split()[-1].lower() in VOCAB['percent_forms']):
            continue
        cues = sum(x is not None for x in (form, route, freq))
        if not cues:
            continue
        out.append(dict(kind='medication', name=name, strength=line[m.start():m.end()], strength_value=m.group(1), strength_unit=unit,
                        dose_form=form, route=route, frequency=freq, start=name_start, end=max(end, m.end()), date=None, cues=cues,
                        **({'amount': amount} if amount else {})))
    return sorted(out + products, key=lambda r: r['start'])
