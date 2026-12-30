"""Phase 4, allergies (DESIGN ONLY): simulate W1, M1 and N1 of docs/phase4_item2_allergies_design.md on SAVED facts and page text. Nothing in src/ is changed. COUNTS ONLY.

    python tools/ood/allergy_sim_p4.py <dev|own_clean> <run folder of that set>

W1  the bare generic phrase ("allergic disposition": only generic allergy words, no allergen) is an allergy only under an allergies block or label: facts of that kind elsewhere are removed.
M1  allergy mentions merge when they are the same thing, with the same context and stopped state: the date is not tested and the same page is no obstacle.
N1  a "no known allergies" statement (read from the page text; never a fact) conflicts with an affirmed allergy fact of the packet that it covers (unqualified: any; drug-qualified: a drug name).
The marks are in the design, section 3, and were committed before this tool was run (e67c470)."""
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'src'))
sys.path.insert(0, HERE)
import allergy_causes_p4 as AC
import date_causes_p4 as D
import fact_rules as R
import match_facts as MF
import policy
from extractor import blocks as B
from extractor import mentions, rows
from records import Fact

GENERIC_WORDS = {'allergic', 'allergy', 'allergies', 'disposition', 'reaction', 'status', 'history', 'intolerance', 'hypersensitivity', 'finding', 'state', 'to', 'of', 'a'}
DRUG = re.compile(r'(?i)\b(?:nkda|no\s+known\s+(?:drug|medication|medicine)\s+allerg\w*|denies\s+(?:any\s+)?(?:known\s+)?(?:drug|medication)\s+allerg\w*)')
ANY = re.compile(r'(?i)\b(?:no\s+known\s+allerg\w*|nka\b|no\s+allergies\b|allerg\w*\s*[:\-]\s*(?:none|nil|negative)\b|denies\s+(?:any\s+)?(?:known\s+)?allerg\w*)')


def generic_phrase(key):
    words = key.split()
    return bool(words) and all(w in GENERIC_WORDS for w in words)


def where(text, start, blocks):
    """The section the pipeline reads for a name at `start`: the label on its line when there is one ("Allergies: ..."), else the block."""
    line = text[text.rfind('\n', 0, start) + 1:start]
    label = mentions.LABEL.match(B.BULLET.sub('', line.lstrip(' |')))
    return (B.category(label.group()[:-1]) if label else None) or B.section_at(blocks, start)


def statements(text):
    """[(start, end, 'drug' | 'any', iso date on the line or None)]: the drug-qualified statements first, so that no unqualified match is read inside one."""
    out, taken = [], []
    for kind, pattern in (('drug', DRUG), ('any', ANY)):
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            ls, le = text.rfind('\n', 0, m.start()) + 1, text.find('\n', m.end())
            dates = rows.find_dates(text[ls:le if le >= 0 else len(text)])
            out.append((m.start(), m.end(), kind, dates[0][0] if dates else None))
    return sorted(out)


def covered(statement_kind, statement_date, fact, names):
    """Does the statement say the opposite of this affirmed allergy fact?"""
    if fact.context != 'affirmed' or fact.kind != 'allergy':
        return False
    if statement_date and fact.date and fact.date > statement_date:                 # the allergy came later
        return False
    if statement_kind == 'any':
        return True
    return bool(names.which(R.name_key(fact.value.get('name') or fact.source_text)) & {'ingredient'})


def mergeable_m1(a, b):
    return a.kind == b.kind == 'allergy' and a.context == b.context and ('stopped' in a.marks) == ('stopped' in b.marks) and policy.same_thing(a, b)


def mergeable_base(a, b):
    return policy.mergeable(a, b)


def group(facts, known, rule, one_row_per_page):
    """policy.run's grouping for one kind: a mention joins the first group on none of whose members' pages it lies (unless that rule is off) and mergeable with every member."""
    usable = sorted((f for f in facts if policy._usable(f, known)), key=lambda f: (f.page, f.span_start, f.fact_id))
    groups = []
    for f in usable:
        if policy.IDENTITY_MARKS & set(f.marks):
            continue
        for g in groups:
            if (not one_row_per_page or f.page not in {m.page for m in g}) and all(rule(f, m) for m in g):
                g.append(f)
                break
        else:
            groups.append([f])
    return groups


def main(kind, runs):
    import glob
    import hashlib
    names = mentions.Names()
    C = collections.Counter()
    raised = []
    packets, _ = D.SETS[kind]
    for P in AC.load(kind, runs):
        folder = P['folder']
        fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
        run = os.path.join(runs, fp)
        rowsj = D.J(os.path.join(run, 'facts.json'))
        facts = [Fact(**r) for r in rowsj if r['kind'] == 'allergy']
        verdict = D.J(os.path.join(run, 'identity.json')).get('documents') or {}
        known = {d['doc_id'] for d in D.J(os.path.join(run, 'documents.json')) if verdict.get(d['doc_id']) != 'quarantined'}
        pages = {p['page']: p['text'] for p in D.J(os.path.join(run, 'extract_pages.json'))}
        # --- self-check: the base grouping against the run's own merge_id
        base = group(facts, known, mergeable_base, True)
        saved = collections.defaultdict(set)
        for f in facts:
            if not policy.IDENTITY_MARKS & set(f.marks) and policy._usable(f, known):           # policy.run skips an identity-marked fact: it joins no group
                saved[f.merge_id or f.fact_id].add(f.fact_id)
        mine = {frozenset(f.fact_id for f in g) for g in base}
        theirs = {frozenset(s) for k, s in saved.items()}
        C['self-check: groups that differ from the run'] += len(mine ^ theirs)
        # --- W1
        main_gold, partner, used = AC.pair(P)
        before_found = len(partner)
        doc_blocks = {p: B.find_blocks(t, names.is_item) for p, t in pages.items()}
        kept, removed = [], []
        for f in facts:
            key = R.name_key(f.value.get('name') or f.source_text)
            if 'allergy phrase' in (f.extraction_method or '') and generic_phrase(key) and where(pages.get(f.page, ''), f.span_start, doc_blocks.get(f.page, [])) != 'allergies':
                removed.append(f)
            else:
                kept.append(f)
        C['W1 allergy facts'] += len(facts)
        C['W1 facts removed'] += len(removed)
        dropped_pages = [(MF._key(d['name'], 'allergy'), set(d['pages'])) for d in P['dropped'] if d.get('reason') == 'encounter']
        enc = lambda f: any(MF._key(f.value.get('name') or f.source_text, 'allergy') == n and f.page in pg for n, pg in dropped_pages)
        C['W1 facts the key dropped as encounter'] += sum(enc(f) for f in facts)
        C['W1 of those removed'] += sum(enc(f) for f in removed)
        C['W1 removed facts that are not key-dropped'] += sum(not enc(f) for f in removed)
        gone = {id(f) for f in removed}
        ext_after = [e for e, f in zip(P['ext'], [f for f in facts]) if id(f) not in gone] if len(P['ext']) == len(facts) else None
        if ext_after is not None:
            P2 = dict(P, ext=ext_after)
            _, partner2, _ = AC.pair(P2)
            C['W1 gold rows found before'] += before_found
            C['W1 gold rows found after'] += len(partner2)
            C['W1 gold rows lost'] += len(set(partner) - set(partner2))
        else:
            C['W1 ext/facts order mismatch packets'] += 1
        # --- M1 (on the facts that W1 leaves, and on all facts)
        for tag, fs in (('all facts', facts), ('after W1', kept)):
            b = group(fs, known, mergeable_base, True)
            m = group(fs, known, mergeable_m1, False)
            C[f'M1 {tag}: entries today'] += len(b)
            C[f'M1 {tag}: entries with M1'] += len(m)
            lower = {(R.name_key(f.value.get('name') or f.source_text), f.context, 'stopped' in f.marks) for f in fs if policy._usable(f, known) and not policy.IDENTITY_MARKS & set(f.marks)}
            C[f'M1 {tag}: different (name, context, stopped) groups'] += len(lower)
            if tag == 'all facts':
                for g in m:
                    C['M1 entries that merge two names'] += len({R.name_key(f.value.get('name') or f.source_text) for f in g}) > 1
                    C['M1 entries that merge two contexts'] += len({f.context for f in g}) > 1
                    C['M1 entries with two different read dates (dates_differ)'] += len({policy.read_date(f) for f in g if policy.read_date(f)}) > 1
                    C['M1 entries with one read date among dated members'] += len({policy.read_date(f) for f in g if policy.read_date(f)}) == 1
        # --- N1
        hits = []
        for p, t in sorted(pages.items()):
            for s, e, k, d in statements(t):
                C['N1 statements (pages counted once per statement)'] += 1
                hits.append((p, k, d))
        usable_aff = [f for f in facts if policy._usable(f, known) and f.context == 'affirmed' and not policy.IDENTITY_MARKS & set(f.marks)]
        sides = [(p, k, f) for p, k, d in hits for f in usable_aff if covered(k, d, f, names)]
        C['N1 packets with a statement'] += bool(hits)
        C['N1 packets with a conflict raised'] += bool(sides)
        if sides:
            raised.append((os.path.basename(folder), sorted({p for p, _, _ in sides}), sorted({f.page for _, _, f in sides}), sorted({k for _, k, _ in sides})))
    print(f'=== allergy designs simulated on {kind} (saved facts and page text of the run given; NOT blind; src unchanged); counts only')
    print(f'self-check: groups of the base grouping that differ from the run\'s own merge_id: {C["self-check: groups that differ from the run"]}')
    print(f'W1: allergy facts {C["W1 allergy facts"]}; removed {C["W1 facts removed"]}; of the {C["W1 facts the key dropped as encounter"]} the key dropped as "encounter", removed {C["W1 of those removed"]}; '
          f'removed facts the key did not drop as encounter {C["W1 removed facts that are not key-dropped"]}; gold rows found before {C["W1 gold rows found before"]}, after {C["W1 gold rows found after"]}, lost {C["W1 gold rows lost"]}'
          + (f' (order mismatch in {C["W1 ext/facts order mismatch packets"]} packets)' if C['W1 ext/facts order mismatch packets'] else ''))
    for tag in ('all facts', 'after W1'):
        print(f'M1 ({tag}): entries today {C[f"M1 {tag}: entries today"]} -> with M1 {C[f"M1 {tag}: entries with M1"]}; different (name, context, stopped) groups {C[f"M1 {tag}: different (name, context, stopped) groups"]}')
    print(f'M1: entries that merge two names {C["M1 entries that merge two names"]}; two contexts {C["M1 entries that merge two contexts"]}; entries with two different read dates (dates_differ) '
          f'{C["M1 entries with two different read dates (dates_differ)"]}; entries with one read date {C["M1 entries with one read date among dated members"]}')
    print(f'N1: statements {C["N1 statements (pages counted once per statement)"]}; packets with a statement {C["N1 packets with a statement"]}; packets with a conflict raised {C["N1 packets with a conflict raised"]}')
    for r in raised:
        print(f'   raised in {r[0]}: statement pages {r[1]}, allergy fact pages {r[2]}, statement kinds {r[3]}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in D.SETS:
        sys.exit(__doc__)
    main(*sys.argv[1:])
