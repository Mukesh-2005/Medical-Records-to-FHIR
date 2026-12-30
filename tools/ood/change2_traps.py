"""Phase 4 item 1, change 2 (cause e): the invented TRAP pages for the new rules, written and committed BEFORE any simulation (marks M3 of docs/phase4_item1_change2_design.md).

    from change2_traps import trap_pages
    pages = trap_pages(names, exclude, seed, per_family)      # [(family, text)]

A trap is a page of text in which a real vocabulary name (condition or procedure, two to five words, sampled by seed from the lists, never a name of the dev or own keys) stands in a
place that is NOT a record of the patient, or in a place that today's rules already refuse. A rule that makes a condition or procedure fact on a trap family where today's code
makes none is a failure. Families whose line is a date, a name and an amount ("2021-03-04 <name> 55.00") are 'existing' traps: today's rule 'item and a date' already turns them into facts, so the
new rules must add none beyond today's. Counts only; names are never printed."""
import random

KINDS = ('condition', 'procedure')
# family -> (kind of trap, templates). {n} {n2} {n3} are names (first letter capitalised), {d} a date, {w} a one-word name.
FAMILIES = {
    'sentence, no cue':        ['The leaflet describes {n} in simple words.', '- The booklet explains {n} in simple words.', 'Our newsletter mentions {n} this month.',
                                'Page 3 of this booklet is about {n}.', '{n} is explained on the next page of this booklet.'],
    'sentence in a paragraph': ['This guide is for visitors. The staff room is on the second floor. A leaflet on {n} is at the desk. Please ask the desk for help.',
                                'Parking is free for visitors.\nThe annual report discusses {n} and its costs in general.\nCall the office before noon.'],
    'title alone':             ['{N}', '{N}\n\nA short guide for families.', '\n{N}\n', 'LEAFLET\n{N}\nPrinted by the clinic office'],
    'name alone, nothing near': ['Reception desk opens at 8.\n\n{n}\n\nParking is behind the building.'],
    'table of contents':       ['Contents\n{N} ........ 12\n{N2} ........ 14\n{N3} ........ 19\n', 'Index\n{n}, 12\n{n2}, 14\n{n3}, 19\n', 'TABLE OF CONTENTS\n1. {N}   5\n2. {N2}   9\n3. {N3}   17\n'],
    'brochure list':           ['Our services\n- {N}\n- {N2}\n- {N3}\n', 'Contents\n{N}\n{N2}\n{N3}\n', 'What we teach\n* {N}\n* {N2}\n'],
    'price or menu list':      ['Price list\n{N} 40.00\n{N2} 55.00\n{N3} 70.00\n', 'Schedule of fees\n{N}    40.00 USD\n{N2}    55.00 USD\n'],
    'two lists side by side':  ['{N}    {N2}\n{N3}    {N}\n', '| {N} | {N2} |\n| {N3} | {N} |\n'],
    'consent or form':         ['Consent form for {n}\nPlease sign below.', 'Information sheet: {n}\nKeep this sheet.'],
    'plain sentence, one word': ['The {w} of the building was painted last week.', 'Please call the {w} office before noon.', 'Meeting notes: the {w} budget was reviewed.',
                                 'Parking is free for visitors at the {w} entrance.', 'Reminder: the {w} form is due on {d}.'],
    'negation or family':      ['No {n}.', 'Patient denies {n}.', 'Mother had {n}.'],
    # added AFTER the first simulation round and BEFORE any heading variant was simulated (docs/phase4_item1_change2_design.md, section 2): a heading that holds a section word
    # but is not a list of this patient's records, over a list of names
    'heading with a section word, not a record list': ['Procedure consent form:\n{N}\n{N2}\n{N3}\n', 'DIAGNOSIS RELATED GROUP CODES:\n{N}\n{N2}\n', 'Problem solving workshop:\n- {N}\n- {N2}\n',
                                                       'PROCEDURE PRICE LIST\n{N}\n{N2}\n{N3}\n', 'Conditions of admission:\n{N}\n{N2}\n', 'Medical history questionnaire:\n{N}\n{N2}\n',
                                                       'Operations manual:\n- {N}\n- {N2}\n'],
}
EXISTING = {'invoice line with a date': ['Invoice {d}: {n} 40.00', '{d} {N} 55.00 USD', '{d}  {N}  COMPLETED  55.00']}      # today's rule (item and a date) already makes facts here: new rules must add none beyond today's


def _cap(n):
    return n[:1].upper() + n[1:]


def sample_names(names, exclude, seed, count):
    """Two to five word names of both lists that are in no key, in a fixed shuffled order; and one-word names for the one-word family."""
    rnd = random.Random(seed)
    pool = {}
    for kind in KINDS:
        multi = sorted(n for n in names.lists[kind] if 2 <= len(n.split()) <= 5 and 6 <= len(n) <= 50 and n not in exclude)
        rnd.shuffle(multi)
        pool[kind] = multi[:count]
    one = sorted(n for n in names.lists['condition'] if ' ' not in n and len(n) >= 5 and n not in exclude)
    rnd.shuffle(one)
    pool['one'] = one[:count]
    return pool


def trap_pages(names, exclude, seed, per_family=20):
    """-> [(family, text, existing)]: per_family pages for every family and every template of it, names drawn in turn from both lists."""
    pool = sample_names(names, exclude, seed, per_family * 6)
    out, i = [], 0
    for table, existing in ((FAMILIES, False), (EXISTING, True)):
        for family, templates in table.items():
            for t in templates:
                for k in range(per_family):
                    kind = KINDS[(k + i) % 2]
                    pick = pool[kind]
                    j = k * 3 + i
                    n, n2, n3 = pick[j % len(pick)], pick[(j + 1) % len(pick)], pick[(j + 2) % len(pick)]
                    w = pool['one'][(k + i) % len(pool['one'])]
                    text = t.format(n=n, n2=n2, n3=n3, N=_cap(n), N2=_cap(n2), N3=_cap(n3), w=w, d='2021-03-04')
                    out.append((family, text + ('\n' if not text.endswith('\n') else ''), existing))
                i += 1
    return out
