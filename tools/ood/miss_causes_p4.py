"""Phase 4 item 1 (DIAGNOSIS ONLY, no pipeline change): why the pipeline misses conditions and procedures, and why some it outputs are wrong.

    python tools/ood/miss_causes_p4.py --packets <folder of packets with a key> --runs <run folder, one <fingerprint>/ per packet> --gold gold_facts_v2.json
                                       [--private <file outside the repo that receives the NAMES>] [--label dev]

Prints COUNTS only (no names, no page text). The names go to the --private file, which must lie outside the repository.

Misses are measured as the recall scorer measures them (score_facts.py / match_facts.py): a gold fact is found when facts.json holds a fact of the same kind,
the same name (or an alternative name) on one of its pages. Every emitted fact counts, whatever its review status. The one-to-one matching is repeated here
(the same three passes) and checked against match_facts.match on every packet (the self-check line).

FIRST cause of a missed gold row, in pipeline order (a row with several pages gets the FURTHEST cause over its pages: the one that finally stopped it):
  a  the page was quarantined (identity) or not read (blank, dropped, no document)
  b  the name is not in the text we read (extract_pages.json: the PDF text layer or OCR, whichever the run used)
  c  the name's words are on the page but split: over a line break, a column gap or a bar, or not next to each other
  d  the name is in the text but not in the name list (the Athena clinical_names list for its kind)
  e  the name is known (it is in the list and mentions.candidates() produced it) but a rule blocked it: the rule and its line in mentions.py are
     read by tracing the extractor's own `find` (sys.settrace on the saved page text), not by a second copy of the rules
  f  found, but as another kind, a shorter or longer name, or on another page than the key's
  g  scorer or key problem: the emitted fact has the same name, kind and page but the one-to-one matching gave it to another gold row (a gold row repeated),
     or the key lists a page where the name is not printed
The fidelity check re-runs mentions.find on every read page and compares the specs with the mention facts in facts.json; the count of differences is printed.

Wrong facts (precision): every emitted condition or procedure fact that no gold row used, grouped by its relation to the key and by the rule (evidence) that made it.
"""
import argparse
import collections
import glob
import hashlib
import inspect
import json
import os
import re
import sys
import difflib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'src'))
import fact_rules as R
import match_facts as MF
import score_facts as SF
from extractor import mentions
import records
import s4_code
import patient_truth as PT

J = lambda p: json.load(open(p, encoding='utf-8'))
KINDS = ('condition', 'procedure')
FACT_KIND = SF.FACT_KIND
ORDER = ['a', 'b', 'c', 'd', 'e', 'f', 'g']
TITLE = {'a': 'a  page quarantined or not read', 'b': 'b  name not in the text we read', 'c': 'c  name split or its words not adjacent',
         'd': 'd  name in the text, not in the name list', 'e': 'e  name known, a rule blocked it', 'f': 'f  found, but as another kind / name / page',
         'g': 'g  scorer or key problem'}


# ---------------------------------------------------------------- the source lines of mentions.find that matter
def _lines():
    src, first = inspect.getsourcelines(mentions.find)
    at = {}
    marks = {'loop': 'for c in candidates(', 'taken': "if any(c['start'] < e and s < c['end'] for s, e, _ in taken)", 'notname': "if key in NOT_A_NAME or B.category(key)",
             'noknown': "if 'no known' in before", 'nokind': 'if not kind or (kind, key, offset) in seen', 'append': 'specs.append(dict(kind=kind',
             'procrule': "if 'procedure' in lists and not single and", 'procheading': "elif where == 'procedures' and listed:", 'procline': 'elif item and dated:',
             'condcue': "cue = bool(CUE['condition'].search(before))", 'condheading': "elif where in ('problems', 'family') and listed:",
             'condline': 'elif item and not single and (dated or status):'}
    for i, line in enumerate(src):
        for k, pat in marks.items():
            if pat in line and k not in at:
                at[k] = first + i
    return at


LN = _lines()


def trace_find(text, names, blocks, breaks, taken):
    """-> (specs, {(start, key): dict(last=last line executed for that candidate, snap=its locals at the no-kind test)}). Runs the extractor's own find."""
    code = mentions.find.__code__
    info = {}

    def tracer(frame, event, arg):
        if frame.f_code is not code:
            return None

        def local(frame, event, arg):
            if event == 'line' and LN['loop'] < frame.f_lineno <= LN['append']:
                c = frame.f_locals.get('c')
                if isinstance(c, dict) and 'key' in c and 'start' in c:
                    rec = info.setdefault((c['start'], c['key']), dict(c=dict(start=c['start'], end=c['end'], name_end=c['name_end'], key=c['key'], lists=set(c['lists']))))
                    rec['last'] = frame.f_lineno
                    if frame.f_lineno == LN['nokind']:
                        loc = frame.f_locals
                        rec['snap'] = {k: (set(loc[k]) if k == 'lists' else loc.get(k)) for k in
                                       ('kind', 'lists', 'where', 'listed', 'item', 'single', 'dated', 'status', 'proc_cue', 'cue', 'negated', 'in_label', 'phrase', 'substance', 'vaccine') if k in loc}
            return local
        return local

    import sys as _sys
    old = _sys.gettrace()
    _sys.settrace(tracer)
    try:
        specs, _, _ = mentions.find(text, names, blocks, breaks, taken=taken)
    finally:
        _sys.settrace(old)
    return specs, info


def why_no_kind(snap):
    """-> (the first failing test, the line of mentions.py that holds it), from the extractor's own branch structure (conditions and procedures)."""
    lists, where, listed, item, single = snap['lists'], snap.get('where'), snap.get('listed'), snap.get('item'), snap.get('single')
    dated, status = snap.get('dated'), snap.get('status')
    if lists & {'condition', 'procedure'} and not snap.get('phrase'):
        if 'procedure' in lists:
            if single:
                return 'procedure name of one word: a procedure needs two words or more', LN['procrule']
            if not (snap.get('proc_cue') or where == 'procedures' or 'condition' not in lists):
                return 'procedure and condition name with no procedure cue or Procedures heading', LN['procrule']
            if where == 'procedures' and not listed:
                return 'under a Procedures heading but not a list item (words around the name)', LN['procheading']
            if 'condition' not in lists:
                return 'procedure: no cue, no heading, and not an item line with a date', LN['procline']
        if 'condition' in lists:
            if where in ('problems', 'family') and not listed:
                return 'under a Problems heading but not a list item (words around the name)', LN['condheading']
            if not item:
                return 'condition: no cue, not a list item (words before or after the name)', LN['condline']
            if single:
                return 'condition of one word: no cue, no heading', LN['condline']
            if not (dated or status):
                return 'condition: item line without a date or status', LN['condline']
            return 'condition: other', LN['condline']
        return 'procedure: no cue, no heading, and not an item line with a date', LN['procline']
    if lists & {'condition', 'procedure'}:
        return 'name taken as an allergy phrase', LN['nokind']
    return 'name not in the condition or procedure list', LN['nokind']


def rule_of(rec, spec_found):
    """(rule text, 'file:line') of the candidate that was blocked, or None when it was not blocked."""
    last = rec['last']
    f = 'src/extractor/mentions.py:%d' % last
    if last == LN['taken'] + 1:
        return 'inside a lab or medicine fact already found there, or inside a vaccine entry', f
    if last == LN['notname'] + 1:
        return 'a word in not_a_name, a section word, or a one-word name under 4 letters', f
    if last == LN['noknown'] + 1:
        return '"no known" before the name', f
    if last == LN['nokind'] + 1:
        snap = rec.get('snap', {})
        if snap.get('kind'):
            return 'same kind and name already taken on that line (duplicate)', f
        if not snap:
            return 'no kind', f
        text, line = why_no_kind(snap)
        return text, 'src/extractor/mentions.py:%d' % line
    if last == LN['append']:
        return 'emitted by find', f
    return 'other (line %d)' % last, f


# ---------------------------------------------------------------- matching and text
def toks(text):
    return [(m.group().lower(), m.start(), m.end()) for m in re.finditer(r'[A-Za-z0-9]+', text)]


def variants(g):
    seen, out = set(), []
    for n in [g['name'], *g.get('alt_names', [])]:
        k = R.name_key(n, g['kind'])
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def occurrences(text, key):
    """[(start, end)] of a name's words as consecutive words of the page."""
    words, t = key.split(), toks(text)
    out = []
    for i in range(len(t) - len(words) + 1):
        if all(t[i + j][0] == w for j, w in enumerate(words)):
            out.append((t[i][1], t[i + len(words) - 1][2]))
    return out


def intact(text, span, breaks):
    s, e = span
    piece = text[s:e]
    if '\n' in piece or re.search(r'[|\t]', piece):
        return 'line or bar'
    if any(s < b < e for b in breaks):
        return 'column gap'
    return None


def credits(gold, ext):
    """The three passes of match_facts.match for the two kinds (non-numeric: 'details' = date equal, 'found' = anything). -> credit {gid: level}, used {ext index}."""
    main = [g for g in gold if g['kind'] in KINDS and g.get('context') not in MF.SPECIAL]
    special = [g for g in gold if g['kind'] in KINDS and g.get('context') in MF.SPECIAL]
    names = {g['id']: MF._names(g) for g in gold}
    used, credit, partner = set(), {}, {}
    for level, test in (('details', lambda g, e: MF._details_eq(g, e)), ('found', lambda g, e: True)):
        for g in main:
            if g['id'] in credit:
                continue
            for i, e in enumerate(ext):
                if i not in used and MF._same(g, e, names[g['id']]) and test(g, e):
                    used.add(i)
                    credit[g['id']] = level
                    partner[g['id']] = i
                    break
    special_used = {}
    for g in special:
        for i, e in enumerate(ext):
            if i not in used and MF._same(g, e, names[g['id']]):
                used.add(i)
                special_used[i] = g
                break
    return credit, partner, used, special_used


def near(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def source_names(key):
    """{normalised name: set of FHIR resource types that print it as a display or text} from the SOURCE record of the packet's patient, or None when the
    packet has no single source patient (dev packet 06). Used only to tell a wrong fact from a fact the key does not carry."""
    path = None
    if key.get('source_bundle'):
        truth = PT._load(os.path.join(PT.MIXED, key['source_bundle'] + '.truth.json'))
        for folder in PT.SYNTHEA:
            found = glob.glob(os.path.join(folder, truth['patient_key'] + '_*.json'))
            if found:
                path = found[0]
                break
    else:
        pool = {d['id']: d for d in PT._load(PT.POOL)['documents']}
        persons = [pool[d['pool_doc']]['person'] for d in key['documents'] if d.get('pool_doc') and not d.get('wrong_patient') and pool.get(d['pool_doc'], {}).get('person', '').startswith('m:')]
        if persons:
            who = max(set(persons), key=persons.count)[2:]
            found = glob.glob(os.path.join(PT.BENCHMARK_A, '*_' + who + '.json'))
            path = found[0] if found else None
    if not path:
        return None
    out = collections.defaultdict(set)
    strip = lambda t: ' '.join(re.findall(r'[a-z0-9]+', s4_code.SNOMED_TAG.sub('', str(t)).lower()))

    def walk(o, rt):
        if isinstance(o, dict):
            for k in ('display', 'text'):
                if isinstance(o.get(k), str):
                    out[strip(o[k])].add(rt)
            for v in o.values():
                walk(v, rt)
        elif isinstance(o, list):
            for v in o:
                walk(v, rt)
    for e in PT._load(path)['entry']:
        walk(e['resource'], e['resource']['resourceType'])
    return out


# ---------------------------------------------------------------- one packet
def packet_rows(folder, runs, gold_name, names, packet_no, ix):
    key = J(os.path.join(folder, 'answer_key.json'))
    gold = J(os.path.join(folder, gold_name))
    fp = hashlib.sha256(open(os.path.join(folder, 'packet.pdf'), 'rb').read()).hexdigest()[:12]
    run = os.path.join(runs, fp)
    facts = J(os.path.join(run, 'facts.json'))
    pages = {p['page']: p for p in J(os.path.join(run, 'extract_pages.json'))}
    ident = J(os.path.join(run, 'identity.json'))
    verdict = {int(k): v for k, v in ident.get('verdict', {}).items()}
    ocr = {p['page']: p.get('text', '') for p in J(os.path.join(run, 'ocr_pages.json'))['pages']} if os.path.exists(os.path.join(run, 'ocr_pages.json')) else {}
    duplicate_of = {p['page']: p['duplicate_of'] for p in key['pages'] if p.get('role') == 'duplicate'}
    wrong = set(key.get('wrong_patient_pages', []))
    tagged = SF.tagged_on_page(gold['facts'], run)
    source = source_names(key)
    key['pagesrc'] = {p['page']: p.get('source') for p in key['pages']}
    ext_all, scorer_ext = [], []
    for f in facts:
        kind = FACT_KIND.get(f['kind'])
        if not kind:
            continue
        v = f.get('value') or {}
        e = dict(kind=kind, name=v.get('name') or f['source_text'], value=v.get('value'), unit=v.get('unit'), date=f.get('date'), page=f['page'],
                 context=f.get('context', 'affirmed'), prose=str(f.get('extraction_method', '')).startswith('mention:'),
                 method=f.get('extraction_method', ''), start=f['span_start'], end=f['span_end'], status=f.get('status'), marks=f.get('marks', []))
        scorer_ext.append({k: e[k] for k in ('kind', 'name', 'value', 'unit', 'date', 'page', 'context', 'prose')})
        page = duplicate_of.get(e['page'], e['page'])
        if page in wrong:
            continue
        ext_all.append(dict(e, page=page, raw_page=e['page']))
    ext = [e for e in ext_all if e['kind'] in KINDS]
    credit, partner, used, special_used = credits(gold['facts'], ext)
    # the self-check against the real scorer
    C = MF.match(gold['facts'], scorer_ext, duplicate_of, wrong, tagged)
    mine = collections.Counter(g['kind'] for g in gold['facts'] if g['id'] in credit)
    check = {k: (C['found', k], mine[k]) for k in KINDS}
    # fidelity of the replay of find
    replay_bad, replay_pages, specs_of, info_of = 0, 0, {}, {}
    mention_facts = collections.defaultdict(set)
    taken_of = collections.defaultdict(list)
    held = J(os.path.join(run, 'quarantine.json')).get('facts', [])
    for f in sorted(facts + held, key=lambda f: f['fact_id']):          # facts of quarantined pages are held in quarantine.json, not in facts.json
        if str(f.get('extraction_method', '')).startswith('mention:'):
            mention_facts[f['page']].add((f['span_start'], f['span_end'], f['kind']))
        else:
            taken_of[f['page']].append((f['span_start'], f['span_end'], f['kind']))
    need = set()
    missed = [g for g in gold['facts'] if g['kind'] in KINDS and g.get('context') not in MF.SPECIAL and g['id'] not in credit]
    for g in missed:
        need.update(g['pages'])
    wrong_facts = [e for i, e in enumerate(ext) if i not in used]
    need.update(e['raw_page'] for e in wrong_facts)
    kinds_on = {'allergy', 'condition', 'immunisation', 'procedure', 'prose_medication'}
    for n, p in pages.items():
        if p['doc_id'] is None or not records.is_read(p['fate']):
            continue
        replay_pages += 1
        if n in need:
            specs, info = trace_find(p['text'], names, p['blocks'], p.get('breaks', ()), taken_of[n])
            info_of[n] = info
        else:
            specs, _, _ = mentions.find(p['text'], names, p['blocks'], p.get('breaks', ()), taken=taken_of[n])
        got = {(r['start'], r['end'], r['kind']) for r in specs if ('prose_medication' if r['kind'] == 'medication' else r['kind']) in kinds_on}
        replay_bad += got != mention_facts[n]
        specs_of[n] = specs
    return dict(key=key, gold=gold, fp=fp, run=run, pages=pages, verdict=verdict, ocr=ocr, ext=ext, credit=credit, partner=partner, used=used, special_used=special_used,
                tagged=tagged, check=check, replay_bad=replay_bad, replay_pages=replay_pages, info=info_of, specs=specs_of, missed=missed, wrong=wrong_facts,
                duplicate_of=duplicate_of, no=packet_no, source=source, taken_of=dict(taken_of), mention_old=dict(mention_facts))


def classify_row(g, P, names, ix):
    """-> (cause letter, detail text, (rule, file:line) or None). The furthest cause over the row's pages."""
    best = None
    for pg in g['pages']:
        c = classify_page(g, pg, P, names, ix)
        if best is None or ORDER.index(c[0]) > ORDER.index(best[0]):
            best = c
    return best


def classify_page(g, pg, P, names, ix):
    page = P['pages'].get(pg)
    if page is None or page['doc_id'] is None or not records.is_read(page['fate']):
        return 'a', 'page not read (blank, dropped or in no document)', None
    if P['verdict'].get(pg) == 'quarantined':
        return 'a', 'page quarantined by the identity check', None
    text, breaks = page['text'], page.get('breaks', ())
    vs = variants(g)
    occ = [(k, o) for k in vs for o in occurrences(text, k)]
    whole = [(k, o) for k, o in occ if not intact(text, o, breaks)]
    emitted_here = [e for e in P['ext'] if e['raw_page'] == pg]
    emitted_name_elsewhere = [e for e in P['ext'] if e['kind'] == g['kind'] and R.name_key(e['name'], e['kind']) in vs and e['page'] not in g['pages']]
    if not whole:
        if occ:
            how = collections.Counter(intact(text, o, breaks) for _, o in occ).most_common(1)[0][0]
            return 'c', 'the words are printed in order but split by a ' + how, None
        words = {w for k in vs for w in k.split()}
        pagewords = {t[0] for t in toks(text)}
        for k in vs:
            if set(k.split()) <= pagewords:
                return 'c', 'all the words are on the page but not next to each other', None
        if emitted_name_elsewhere:
            return 'f', 'the name was found on another page than the key lists', None
        # b: sub-causes
        sub = 'words absent from the page text'
        for k in vs:
            miss = [w for w in k.split() if w not in pagewords]
            if miss and all(any(near(w, t) for t in pagewords) for w in miss):
                sub = 'a word is off by a character or two (OCR or text slip)'
        if any(occurrences(P['ocr'].get(pg, ''), k) for k in vs):
            sub = 'present in the OCR text, not in the text read (' + page['text_source'] + ')'
        elsewhere = [n for n, p in P['pages'].items() if n not in g['pages'] and any(occurrences(p['text'], k) for k in vs)]
        if elsewhere and sub.startswith('words absent'):
            return 'g', 'the name is printed on a page the key does not list for it', None
        return 'b', sub + ' [' + page['text_source'] + ']', None
    k, (s, e) = whole[0]
    # an emitted fact on this page that overlaps the name?
    over = [x for x in emitted_here if x['start'] < e and s < x['end']]
    for x in over:
        xk = R.name_key(x['name'], x['kind'])
        if x['kind'] == g['kind'] and xk in vs:
            return 'g', 'the fact is emitted with this name, kind and page, but the matching gave it to another gold row', None
    if over:
        x = over[0]
        xk = R.name_key(x['name'], x['kind'])
        if x['kind'] != g['kind']:
            return 'f', 'found as another kind (%s)' % x['kind'], None
        if set(xk.split()) < set(k.split()):
            return 'f', 'found as a shorter name', None
        if set(xk.split()) > set(k.split()):
            return 'f', 'found as a longer name', None
        return 'f', 'found as a different name', None
    cands = [rec for (st, key), rec in P['info'].get(pg, {}).items() if rec['c']['start'] < e and s < rec['c']['name_end']]
    exact = [r for r in cands if r['c']['key'] == k]
    inlist = bool(names.which(k) & set(KINDS))
    if not exact:
        if not inlist:
            return 'd', 'the printed form is not in the %s list' % g['kind'], ('printed form', k)
        return 'e', 'the name is in the list but no candidate was formed at that place', ('candidates() did not produce the name where it is printed', 'src/extractor/mentions.py:109')
    rec = exact[0]
    if not (rec['c']['lists'] & set(KINDS)):
        return 'e', 'the name is known only as another kind of name (' + ', '.join(sorted(rec['c']['lists'])) + ')', ('name in other lists only', 'src/extractor/mentions.py:%d' % LN['nokind'])
    rule = rule_of(rec, None)
    snap = rec.get('snap')
    if snap and rec['last'] == LN['nokind'] + 1:
        rule = rule + ((('under ' + str(snap['where'])) if snap.get('where') else 'under no heading', 'item line' if snap.get('item') else 'not an item line', 'one word' if snap.get('single') else 'several words',
                        'date' if snap.get('dated') else 'no date', 'status' if snap.get('status') else 'no status', 'cue' if (snap.get('cue') or snap.get('proc_cue')) else 'no cue'),)
    if rule[0] == 'emitted by find':
        return 'e', 'find emitted it but the fact is not in facts.json (dropped after find)', ('dropped after mentions.find: kind switched off or quote check', 'src/s3_extract.py')
    return 'e', rule[0], rule


# ---------------------------------------------------------------- the wrong facts
def classify_wrong(e, P):
    gold, key = P['gold'], P['key']
    k = R.name_key(e['name'], e['kind'])
    rows = [g for g in gold['facts'] if g['kind'] in KINDS or True]
    same_page_same = [g for g in rows if g['kind'] == e['kind'] and e['page'] in g['pages'] and k in {R.name_key(n, g['kind']) for n in [g['name'], *g.get('alt_names', [])]}]
    if same_page_same:
        g = same_page_same[0]
        if g.get('context') in MF.SPECIAL:
            return 'matches a negated or family gold fact (marked %s, the key says %s)' % (e['context'], g['context'])
        return 'repeat of a gold fact already credited (second mention of the same thing)'
    other_kind = [g for g in rows if g['kind'] != e['kind'] and e['page'] in g['pages'] and k in {R.name_key(n, g['kind']) for n in [g['name'], *g.get('alt_names', [])]}]
    if other_kind:
        return 'the key holds this name as another kind (%s)' % other_kind[0]['kind']
    part = [g for g in rows if g['kind'] == e['kind'] and e['page'] in g['pages'] and any(R.partial_name(e['name'], n, e['kind']) for n in [g['name'], *g.get('alt_names', [])])]
    if part:
        return 'a shorter or longer form of a gold name on that page'
    elsewhere = [g for g in rows if g['kind'] == e['kind'] and k in {R.name_key(n, g['kind']) for n in [g['name'], *g.get('alt_names', [])]}]
    if elsewhere:
        return 'the key holds this name on another page'
    for lst in ('mention_dropped', 'unfound', 'foreign', 'allergy_dropped', 'printed_not_in_source'):
        for d in gold.get(lst, []):
            if R.name_key(d.get('name'), d.get('kind')) == k and (e['page'] in d.get('pages', [e['page']]) or d.get('page') == e['page']):
                return 'the key lists it and left it out (' + lst.replace('_', ' ') + ')'
    src = P['source']
    if P['key'].get('pagesrc', {}).get(e['page']) == 'source_b':
        return 'not in the key at all; on a document of the other source (source_b): source record not checked'
    if src is None:
        return 'not in the key at all; no single source patient to check'
    types = src.get(k, set())
    own = {'condition': 'Condition', 'procedure': 'Procedure'}[e['kind']]
    if own in types:
        return 'not in the key at all; the source record holds it as a ' + own + ' (key gap or key rule)'
    if types:
        return 'not in the key at all; the source record prints it only as ' + '/'.join(sorted(types & {'Encounter', 'Claim', 'ExplanationOfBenefit', 'Observation', 'DiagnosticReport', 'CarePlan', 'MedicationRequest', 'Immunization', 'ServiceRequest', 'DocumentReference'}) or sorted(types)[:2])
    return 'not in the key at all; not found in the source record by that name'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--packets', required=True)
    ap.add_argument('--runs', required=True)
    ap.add_argument('--gold', default='gold_facts_v2.json')
    ap.add_argument('--private')
    ap.add_argument('--label', default='')
    ap.add_argument('--athena-raw', action='store_true', help='also look the cause-d names up in the raw Athena CONCEPT.csv and CONCEPT_SYNONYM.csv (streamed; counts only)')
    a = ap.parse_args()
    if a.private:
        pr = os.path.abspath(a.private)
        if os.path.commonpath([pr, ROOT]) == ROOT:
            sys.exit('STOPPED: the private file must lie outside the repository')
    names = mentions.Names()
    ix = s4_code.Index()
    folders = sorted(d for d in glob.glob(os.path.join(a.packets, '*')) if os.path.isfile(os.path.join(d, 'answer_key.json')))
    rows, wrongs, priv = [], [], []
    tot = collections.Counter()
    for n, folder in enumerate(folders, 1):
        P = packet_rows(folder, a.runs, a.gold, names, n, ix)
        tot['replay pages'] += P['replay_pages']
        tot['replay differences'] += P['replay_bad']
        for k, (s, m) in P['check'].items():
            tot['selfcheck scorer found ' + k] += s
            tot['selfcheck mine found ' + k] += m
        for i, e in enumerate(P['ext']):
            tot['emitted ' + e['kind']] += 1
            tot['used ' + e['kind']] += i in P['used']
        gold = [g for g in P['gold']['facts'] if g['kind'] in KINDS and g.get('context') not in MF.SPECIAL]
        for g in gold:
            tag = 'tagged' if g['id'] in P['tagged'] else 'untagged'
            nm = (g['kind'], R.name_key(g['name'], g['kind']))
            rows.append(dict(kind=g['kind'], tag=tag, name=nm, found=g['id'] in P['credit'], packet=n))
            if g['id'] not in P['credit']:
                c, detail, rule = classify_row(g, P, names, ix)
                rows[-1].update(cause=c, detail=detail, rule=rule, altnames=[R.name_key(x, g['kind']) for x in [g['name'], *g.get('alt_names', [])]])
                priv.append((c, detail, g['kind'], tag, nm[1], n))
        for e in P['wrong']:
            rel = classify_wrong(e, P)
            ev = e['method'].replace(', printed tag', '')
            wrongs.append(dict(kind=e['kind'], rel=rel, evidence=ev, tagged='printed tag' in e['method'], name=(e['kind'], R.name_key(e['name'], e['kind'])), context=e['context'], packet=n))
        print(f'  scored {n} of {len(folders)}', flush=True)
    report(a, rows, wrongs, tot, ix, names, priv)


def raw_athena(dn):
    """Counts only: each different cause-d name against the raw Athena files (any vocabulary, any domain, retired or not), best match kept."""
    import csv
    import paths
    strip = lambda t: ' '.join(re.findall(r'[a-z0-9]+', s4_code.SNOMED_TAG.sub('', str(t)).lower()))
    want = collections.defaultdict(set)
    for (kind, nm), alts in dn.items():
        for alt in alts:
            want[strip(alt)].add((kind, nm))
    root = paths.get('athena')
    hits = collections.defaultdict(list)        # (kind, name) -> [(how, vocabulary, domain, class, retired)]
    snomed = {}
    csv.field_size_limit(1 << 24)
    with open(os.path.join(root, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row['vocabulary_id'] == 'SNOMED':
                snomed[row['concept_id']] = (row['domain_id'], row['concept_class_id'], bool(row['invalid_reason']))
            n = strip(row['concept_name'])
            if n in want:
                for key in want[n]:
                    hits[key].append(('official name', row['vocabulary_id'], row['domain_id'], row['concept_class_id'], bool(row['invalid_reason'])))
    with open(os.path.join(root, 'CONCEPT_SYNONYM.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if row.get('language_concept_id') != '4180186':
                continue
            n = strip(row['concept_synonym_name'])
            if n in want and row['concept_id'] in snomed:
                d, c, bad = snomed[row['concept_id']]
                for key in want[n]:
                    hits[key].append(('synonym', 'SNOMED', d, c, bad))
    print('\n   the same names against the raw Athena files (CONCEPT.csv, CONCEPT_SYNONYM.csv, English), best match per name; counts only:')
    res = collections.defaultdict(collections.Counter)
    for key in dn:
        h = hits.get(key, [])
        sn = [x for x in h if x[1] == 'SNOMED']
        pick = (lambda xs: sorted(xs, key=lambda x: (x[4], x[0] != 'official name'))[0])
        if sn:
            how, v, d, c, bad = pick(sn)
            label = f'SNOMED {how}, {"retired, " if bad else "valid, "}domain {d}'
        elif h:
            how, v, d, c, bad = pick(h)
            label = f'{v} {how} only (not SNOMED)'
        else:
            label = 'no match in Athena'
        res[key[0]][label] += 1
    for kind in KINDS:
        print(f'   {kind}: ' + '; '.join(f'{lab} {n}' for lab, n in sorted(res[kind].items(), key=lambda x: -x[1])))


def report(a, rows, wrongs, tot, ix, names, priv):
    run_name = os.path.basename(a.runs.rstrip('/' + chr(92)))
    print(f"\n=== Phase 4 item 1, diagnosis: {a.label or a.packets} (run {run_name}, key {a.gold}); counts only, NOT blind ===")
    print('self-check against match_facts.match (found, scorer vs this tool):', {k: (tot['selfcheck scorer found ' + k], tot['selfcheck mine found ' + k]) for k in KINDS})
    print(f"fidelity: replay of mentions.find on {tot['replay pages']} read pages differs from facts.json on {tot['replay differences']} pages")
    print('\n-- 1b. the key: rows and different names (name = normalised printed name; a name is counted once)')
    for kind in KINDS:
        rs = [r for r in rows if r['kind'] == kind]
        print(f'{kind}: rows {len(rs)}, different names {len({r["name"] for r in rs})}')
        for tag in ('tagged', 'untagged'):
            t = [r for r in rs if r['tag'] == tag]
            print(f'   {tag}: rows {len(t)}, different names {len({r["name"] for r in t})}')
        both = {r['name'] for r in rs if r['tag'] == 'tagged'} & {r['name'] for r in rs if r['tag'] == 'untagged'}
        print(f'   names that are tagged on some rows and untagged on others: {len(both)}')
    print('\n-- recall as the scorer counts it (found = in facts.json), rows and different names')
    for kind in KINDS:
        for tag in ('tagged', 'untagged', 'all'):
            t = [r for r in rows if r['kind'] == kind and (tag == 'all' or r['tag'] == tag)]
            f = [r for r in t if r['found']]
            nm, nf = {r['name'] for r in t}, {r['name'] for r in t if r['found']}
            print(f'{kind:10s} {tag:9s} rows {len(t):5d} found {len(f):5d} missed {len(t) - len(f):5d} | names {len(nm):5d} with a row found {len(nf):5d} names with all rows missed {len(nm - nf):5d}')
    print('\n-- 2. FIRST cause of each missed row (furthest over its pages), rows / different names')
    miss = [r for r in rows if not r['found']]
    for kind in KINDS:
        for tag in ('tagged', 'untagged'):
            t = [r for r in miss if r['kind'] == kind and r['tag'] == tag]
            print(f'{kind} {tag}: missed rows {len(t)}, different names {len({r["name"] for r in t})}')
            for c in ORDER:
                cc = [r for r in t if r['cause'] == c]
                if cc:
                    print(f'    {TITLE[c]:48s} rows {len(cc):4d}   names {len({r["name"] for r in cc}):4d}')
    print('\n-- 6. rows that one cause alone holds back (the most that fixing only that cause could add; later causes may still stop some), by kind and tag')
    print(f"{'cause':50s}" + ''.join(f'{k[:4]+" "+t[:3]:>11s}' for k in KINDS for t in ('tagged', 'untagged')) + f"{'all rows':>10s}{'% of gold':>11s}")
    gold_n = len([r for r in rows])
    for c in ORDER:
        cc = [r for r in miss if r['cause'] == c]
        if cc:
            print(f'{TITLE[c]:50s}' + ''.join(f"{len([r for r in cc if r['kind'] == k and r['tag'] == t]):11d}" for k in KINDS for t in ('tagged', 'untagged')) + f'{len(cc):10d}{100 * len(cc) / gold_n:10.1f}%')
    print('\n   detail of each cause (rows / different names), by kind:')
    for c in ORDER:
        det = collections.defaultdict(list)
        for r in miss:
            if r['cause'] == c:
                det[(r['kind'], r['detail'])].append(r)
        for (kind, d), v in sorted(det.items(), key=lambda x: -len(x[1])):
            print(f'    [{c}] {kind:10s} {d:100s} rows {len(v):4d}  names {len({r["name"] for r in v}):4d}')
    print('\n   cause e: the rule and its line, rows / different names')
    det = collections.defaultdict(list)
    for r in miss:
        if r['cause'] == 'e' and r['rule']:
            det[(r['kind'], r['rule'][1], r['rule'][0])].append(r)
    for (kind, line, rule), v in sorted(det.items(), key=lambda x: -len(x[1])):
        print(f'    {kind:10s} {line:34s} {rule:100s} rows {len(v):4d} names {len({r["name"] for r in v}):4d}')
    # 5. cause d names against the Athena code index
    print('\n   cause e at mentions.py:%d-%d (no kind decided): the line around the name, rows / different names' % (LN['procrule'], LN['condline']))
    det = collections.defaultdict(list)
    for r in miss:
        if r['cause'] == 'e' and r['rule'] and len(r['rule']) > 2:
            det[(r['kind'],) + r['rule'][2]].append(r)
    for sig, v in sorted(det.items(), key=lambda x: -len(x[1])):
        print(f'    {sig[0]:10s} ' + ', '.join(sig[1:]) + f'   rows {len(v):4d} names {len({r["name"] for r in v}):4d}')
    print('\n-- 5. cause d only: different missed names (the PRINTED form) with a match in the local Athena code index (a name counts under its best match over its printed forms)')
    dn = {}
    for r in miss:
        if r['cause'] == 'd' and r['rule']:
            dn.setdefault(r['name'], set()).add(r['rule'][1])        # the form as printed on the page, not the key's own name
    res = collections.Counter()
    for (kind, nm), alts in dn.items():
        best = None
        for alt in alts:
            s = s4_code.normalise(alt)
            rank, found = ix.find((kind,), [s])
            if found:
                best = min(best or 9, rank)
            else:
                rank2, found2 = ix.find(tuple(k for k in ('condition', 'procedure', 'substance', 'lab', 'vaccine', 'drug_ingredient') if k != kind), [s])
                if found2 and best is None:
                    best = 'other'
        res[kind, {1: 'an official name', 2: 'a synonym', 'other': 'a match under another kind only', None: 'no match'}[best]] += 1
    for kind in KINDS:
        print(f'   {kind}: different names under cause d {sum(v for (k, _), v in res.items() if k == kind)}: ' + ', '.join(f'{lab} {res[kind, lab]}' for lab in ('an official name', 'a synonym', 'a match under another kind only', 'no match')))
    if a.athena_raw:
        raw_athena(dn)
    print('\n-- 4. wrong condition and procedure facts we output (precision), by relation to the key, facts / different names')
    for kind in KINDS:
        w = [x for x in wrongs if x['kind'] == kind]
        print(f"{kind}: emitted {tot['emitted ' + kind]}, used by a gold row {tot['used ' + kind]} ({100 * tot['used ' + kind] / max(1, tot['emitted ' + kind]):.1f}%)")
        print(f'{kind}: wrong facts {len(w)} (different names {len({x["name"] for x in w})}); tagged on the page {sum(x["tagged"] for x in w)}')
        det = collections.defaultdict(list)
        for x in w:
            det[x['rel']].append(x)
        for rel, v in sorted(det.items(), key=lambda t: -len(t[1])):
            print(f'    {rel:90s} facts {len(v):4d} names {len({x["name"] for x in v}):4d}')
        print('    by the evidence rule that made the fact:')
        det = collections.defaultdict(list)
        for x in w:
            det[x['evidence']].append(x)
        for ev, v in sorted(det.items(), key=lambda t: -len(t[1])):
            print(f'       {ev:60s} facts {len(v):4d}')
        notin = [x for x in w if x['rel'].startswith('not in the key at all')]
        det = collections.defaultdict(list)
        for x in notin:
            det[(x['evidence'], x['context'])].append(x)
        print('    "not in the key at all", by evidence and context:')
        for (ev, ctx), v in sorted(det.items(), key=lambda t: -len(t[1])):
            print(f'       {ev:50s} {ctx:10s} facts {len(v):4d}')
    if a.private:
        os.makedirs(os.path.dirname(os.path.abspath(a.private)), exist_ok=True)
        with open(a.private, 'w', encoding='utf-8') as f:
            f.write(f'PRIVATE: names of the missed rows ({a.label or a.packets}); never commit\n')
            for c, detail, kind, tag, name, n in sorted(priv):
                f.write(f'{c}\t{kind}\t{tag}\tpacket {n}\t{name}\t{detail}\n')
            f.write('\nWRONG FACTS\n')
            for x in sorted(wrongs, key=lambda x: (x['rel'], x['name'])):
                f.write(f"{x['kind']}\tpacket {x['packet']}\t{x['name'][1]}\t{x['rel']}\t{x['evidence']}\t{x['context']}\n")
        print('\n(names written to the private file; none printed here)')


if __name__ == '__main__':
    main()
