"""Phase 4, item 3 (DESIGN simulation; nothing under src/ is changed): the optional language-model problem reader of docs/phase4_item3_model_reader_design.md, simulated on SAVED text.
The pass marks (section 8 of that document) were committed before this tool was run. COUNTS ONLY in what is printed; texts and words go to files outside the repository.

    python tools/ood/model_reader_sim.py prep   <private dir>         write the request (sentences and whole texts) for the worker; the structure filter's counts
    (the worker, in the model environment:  tools/ood/model_reader_worker.py <request> <out>)
    python tools/ood/model_reader_sim.py notes  <private dir>         P, C, R and F on the 96 practice notes (the existing check = medspaCy ConText + safety net)
    python tools/ood/model_reader_sim.py traps  <private dir>         T on the 840 trap pages
    python tools/ood/model_reader_sim.py sets   <private dir>         D, A, V, Q, K on dev, own clean, spliced, fax and the regression chart (run 49_m1 plus the model facts)

The structure filter `running_sentences` is section 3 of the design."""
import argparse
import collections
import glob
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'tools'))
from extractor import blocks as B
from extractor import mentions
from extractor.prose import line_kind, running_sentences, sentences_of

TRAIN = 'data/eval/free_text_train/train.jsonl'
RUN = 'data/runs/pipeline_runs_49_m1'
AFTER = 'data/runs/p4_model_sim'
SETS = [('dev', 'data/eval/dev_ood/packets', 'gold_facts_v2.json'), ('own_clean', 'data/data/own_packets/own_clean', 'gold_facts.json')]
OTHER_SETS = ['spliced', 'fax', 'whit']
HISTORY = re.compile(r'(?i)\b(?:history|h/o|hx|past|previous|previously|prior|former|remote|childhood|status post|s/p)\b')
RELATIVE = re.compile(r'(?i)\b(?:mother|father|sister|brother|daughter|son|parent|parents|family|maternal|paternal|grandmother|grandfather|aunt|uncle|cousin|sibling|siblings|brothers|sisters)\b')


def read_notes():
    return [json.loads(l) for l in open(TRAIN, encoding='utf-8') if l.strip()]


def packet_pages(kind):
    """-> [(packet folder name, [extract page dicts], set of quarantined pages)] of a run 49 set."""
    out = []
    for folder in sorted(glob.glob(os.path.join(RUN, kind, '*'))):
        if not os.path.isfile(os.path.join(folder, 'extract_pages.json')):
            continue
        pages = json.load(open(os.path.join(folder, 'extract_pages.json'), encoding='utf-8'))
        q = {p['page'] for p in json.load(open(os.path.join(folder, 'quarantine.json'), encoding='utf-8')).get('pages', [])}
        out.append((os.path.basename(folder), pages, q))
    return out


def prep(private):
    os.makedirs(private, exist_ok=True)
    items, C, why = [], collections.Counter(), collections.Counter()
    for i, r in enumerate(read_notes()):
        items.append(dict(id=f'note:{i}:whole', text=r['text']))
        spans = running_sentences(r['text'], (), why)
        C['notes'] += 1
        C['note sentences'] += len(spans)
        for k, (a, b) in enumerate(spans):
            items.append(dict(id=f'note:{i}:s:{a}', text=r['text'][a:b]))
    traps = json.load(open(os.path.join(private, 'traps.json'), encoding='utf-8'))
    trap_why = collections.Counter()
    for i, t in enumerate(traps):
        items.append(dict(id=f'trap:{i}:whole', text=t['text']))
        spans = running_sentences(t['text'], (), trap_why)
        C['trap pages'] += 1
        C['trap pages with a running sentence'] += bool(spans)
        C['trap sentences'] += len(spans)
        for a, b in spans:
            items.append(dict(id=f'trap:{i}:s:{a}', text=t['text'][a:b]))
    set_why = collections.Counter()
    for kind in ['dev', 'own_clean'] + OTHER_SETS:
        for packet, pages, quarantined in packet_pages(kind):
            for p in pages:
                if p['doc_id'] is None or p['page'] in quarantined or str(p.get('fate', '')).startswith(('dropped', 'quarantined')):
                    C[kind + ': pages not read'] += 1
                    continue
                spans = running_sentences(p['text'], p.get('breaks', ()), set_why)
                C[kind + ': pages read'] += 1
                C[kind + ': running sentences'] += len(spans)
                for a, b in spans:
                    items.append(dict(id=f'page:{kind}:{packet}:{p["page"]}:s:{a}', text=p['text'][a:b]))
    json.dump(dict(items=items), open(os.path.join(private, 'model_request.json'), 'w', encoding='utf-8'))
    print(f'request: {len(items)} items written outside the repository')
    for k, v in sorted(C.items()):
        print(f'  {k}: {v}')
    for label, w in (('practice notes', why), ('trap pages', trap_why), ('dev, own, spliced, fax, the regression chart pages', set_why)):
        print(f'  why lines and sentences were left out, {label}: ' + '; '.join(f'{k} {v}' for k, v in sorted(w.items(), key=lambda kv: -kv[1])))



# ------------------------------------------------------------------ the design, applied to model output
def disease_spans(output, prefix, spans, base=0):
    """Model entities (DISEASE only) of the sentences `spans` of one text, as page offsets; overlapping ones count once (the longer kept)."""
    found = []
    for a, b in spans:
        for s, e, label in output['entities'].get(f'{prefix}:s:{a}', []):
            if label == 'DISEASE':
                found.append(dict(start=a + s, end=a + e))
    out = []
    for m in sorted(found, key=lambda m: (m['start'], -(m['end'] - m['start']))):
        if out and m['start'] < out[-1]['end']:
            continue
        out.append(m)
    return out


def apply_design(model, existing):
    """Design section 6: a model span that overlaps any fact already on the page is not added."""
    return [m for m in model if not any(m['start'] < e and s < m['end'] for s, e in existing)]


def whole_name(text, names):
    """Design section 5: the printed words, as a whole, are a name of the condition list."""
    return 'condition' in names.which(' '.join(B.words_of(mentions.TAG.sub('', text))))


def existing_specs(text, names):
    specs, _, _ = mentions.find(text, names, B.find_blocks(text, names.is_item))
    return specs


def pct(a, b):
    return f'{100 * a / b:.1f}% ({a}/{b})' if b else 'n/a (0)'


def worker_line(out):
    return (f"worker: parts loaded {out['loaded']}, excluded {out['excluded']}; load {out['load_seconds']:.1f}s, reading {out['seconds']:.1f}s for {out['items']} items; peak working set {out['peak_mb']} MB; "
            f"machine free memory at the start {out['start_free_mb']} MB, lowest {out['lowest_free_mb']} MB")


def load_output(private, name='model_out.json'):
    return json.load(open(os.path.join(private, name), encoding='utf-8'))


def gold_categories(rec, bounds):
    """-> per gold problem index: set of 'negated', 'family', 'historical' (design section 8, mark C)."""
    import free_text_score as FS
    text, ents = rec['text'], rec['entity']
    negs = [e for e in ents if e['type'] == 'negation']
    fam = [e for e in ents if e['type'] == 'subject' and RELATIVE.search(e['text'])]
    hist = [e for e in ents if e['type'] == 'temporal' and HISTORY.search(e['text'])]
    out = {}
    for i, g in enumerate([e for e in ents if e['type'] == 'problem']):
        cats = set()
        for name, cues in (('negated', negs), ('family', fam), ('historical', hist)):
            if FS.negated(g, cues, text, bounds, 'cue'):
                cats.add(name)
        out[i] = cats
    return out


def notes_command(private):
    import context_check
    import free_text_score as FS
    out = load_output(private)
    full = json.load(open(os.path.join(private, 'pred_C.json'), encoding='utf-8'))
    names = mentions.Names()
    recs = FS.read_records(TRAIN)
    print(worker_line(out))
    same = sum(sorted(map(tuple, out['entities'][f'note:{i}:whole'])) == sorted((e['start'], e['end'], e['label']) for e in n['ents']) for i, n in enumerate(full['notes']))
    print(f'F fidelity, practice notes: the excluded load gives the same entity list as the full load on {same} of {len(full["notes"])} notes')
    pages, plan = [], []
    for i, r in enumerate(recs):
        spans = running_sentences(r['text'])
        existing = existing_specs(r['text'], names)
        model = apply_design(disease_spans(out, f'note:{i}', spans), [(s['start'], s['end']) for s in existing])
        plan.append((r, existing, model))
        pages.append(dict(page=i, text=r['text'], targets=[[m['start'], m['end'], f'n{i}_{k}'] for k, m in enumerate(model)]))
    marks = context_check.marks_of(pages)
    C = collections.Counter()
    shown = collections.Counter()
    for i, (r, existing, model) in enumerate(plan):
        for k, m in enumerate(model):
            m['context'] = marks.get(f'n{i}_{k}', 'affirmed')
        golds = [e for e in r['entity'] if e['type'] == 'problem']
        bounds = mentions.sentence_bounds(r['text'])
        neg = {j for j, g in enumerate(golds) if FS.negated(g, [e for e in r['entity'] if e['type'] == 'negation'], r['text'], bounds, 'cue')}
        cats = gold_categories(r, bounds)
        pairs, _ = FS.match(golds, model)                                  # the model facts alone
        union = [dict(start=s['start'], end=s['end']) for s in existing if s['kind'] == 'condition'] + [dict(start=m['start'], end=m['end']) for m in model]
        pairs_u, _ = FS.match(golds, union)                                # the reader ON: today's condition facts plus the model's
        C['model facts'] += len(model)
        C['model facts matching a gold problem'] += len(set(pairs.values()))
        C['ON facts'] += len(union)
        C['ON facts matching'] += len(set(pairs_u.values()))
        C['gold problems'] += len(golds)
        for j, g in enumerate(golds):
            aff = j not in neg
            C['gold affirmed' if aff else 'gold negated'] += 1
            C['model found affirmed' if aff else 'model found negated'] += j in pairs
            C['ON found affirmed' if aff else 'ON found negated'] += j in pairs_u
            if j in pairs:
                m = model[pairs[j]]
                for c in cats[j]:
                    C['found ' + c] += 1
                    C['found ' + c + ' output affirmed'] += m['context'] == 'affirmed'
                if cats[j]:
                    C['found any'] += 1
                    C['found any output affirmed'] += m['context'] == 'affirmed'
                    shown[m['context']] += 1
                C['found negated(cue) output as ' + m['context']] += j in neg
            for c in cats[j]:
                C['gold is ' + c] += 1
            C['kinds ' + ('+'.join(sorted(cats[j])) if cats[j] else 'plain')] += 1
        C['model facts marked ' + '/'.join(['affirmed'])] += 0
        for m in model:
            C['model fact context ' + m['context']] += 1
    print('P  precision of the model facts (overlap match, one to one):', pct(C['model facts matching a gold problem'], C['model facts']))
    print('P  precision of the reader ON (today\'s condition facts plus the model\'s):', pct(C['ON facts matching'], C['ON facts']))
    print('R  affirmed problems found by the reader ON:', pct(C['ON found affirmed'], C['gold affirmed']), '| negated problems found:', pct(C['ON found negated'], C['gold negated']))
    print('   affirmed found by the model facts alone:', pct(C['model found affirmed'], C['gold affirmed']), '| negated:', pct(C['model found negated'], C['gold negated']))
    print('C  model facts on a negated, family or historical gold problem that come out affirmed:', pct(C['found any output affirmed'], C['found any']))
    for c in ('negated', 'family', 'historical'):
        print(f'   {c}: {pct(C["found " + c + " output affirmed"], C["found " + c])} of the model facts on such a gold problem (gold problems of this kind: {C["gold is " + c]})')
    print('   all gold problems that are negated (cue): found by a model fact and output affirmed:', pct(C['found negated(cue) output as affirmed'], C['gold negated']), '| found at all:', pct(C['model found negated'], C['gold negated']))
    print('   context of every model fact:', {k[len('model fact context '):]: v for k, v in C.items() if k.startswith('model fact context ')})
    print('   gold problems by kind:', {k[6:]: v for k, v in C.items() if k.startswith('kinds ')})
    print('R  exact value of the reader-ON affirmed recall:', f"{100 * C['ON found affirmed'] / C['gold affirmed']:.3f}%", f"(a pass at 55.0% needs {-(-55 * C['gold affirmed'] // 100)} facts)")


def traps_command(private):
    out = load_output(private)
    traps = json.load(open(os.path.join(private, 'traps.json'), encoding='utf-8'))
    names = mentions.Names()
    groups = collections.defaultdict(lambda: collections.Counter())
    by_family = collections.defaultdict(lambda: collections.Counter())
    for i, t in enumerate(traps):
        group = 'existing family (today\'s rule already makes facts)' if t['existing'] else 'negation or family lines' if t['family'] == 'negation or family' else 'trap families (no mention is right)'
        existing = existing_specs(t['text'], names)
        model = apply_design(disease_spans(out, f'trap:{i}', running_sentences(t['text'])), [(s['start'], s['end']) for s in existing])
        by_family[t['family']]['pages'] += 1
        by_family[t['family']]['only the model finds a fact'] += bool(model and not existing)
        for g in (group, 'ALL'):
            groups[g]['pages'] += 1
            groups[g]['OFF pages with a fact'] += bool(existing)
            groups[g]['OFF facts'] += len(existing)
            groups[g]['ON pages with a fact'] += bool(existing or model)
            groups[g]['ON facts'] += len(existing) + len(model)
            groups[g]['model facts'] += len(model)
            groups[g]['pages where only the model finds a fact'] += bool(model and not existing)
    print(worker_line(out))
    full = json.load(open(os.path.join(private, 'pred_C.json'), encoding='utf-8'))
    same = sum(sorted(map(tuple, out['entities'][f'trap:{i}:whole'])) == sorted((e['start'], e['end'], e['label']) for e in t['ents']) for i, t in enumerate(full['traps']))
    print(f'F fidelity, trap pages: the excluded load gives the same entity list as the full load on {same} of {len(full["traps"])} pages')
    print('   trap pages where only the model finds a fact, by trap family: ' + '; '.join(f'{f} {c["only the model finds a fact"]} of {c["pages"]}' for f, c in sorted(by_family.items(), key=lambda kv: -kv[1]['only the model finds a fact']) if c['only the model finds a fact']))
    for g, c in sorted(groups.items()):
        print(f'T  {g}: {c["pages"]} pages; reader OFF {c["OFF pages with a fact"]} pages with a fact ({c["OFF facts"]} facts); reader ON {c["ON pages with a fact"]} pages with a fact ({c["ON facts"]} facts); '
              f'{c["pages where only the model finds a fact"]} pages where only the model finds a fact; model facts {c["model facts"]}')



def sets_command(private):
    """D, A, V, Q, K: for every packet of the run-49 sets, the model facts of the design are added to a COPY of the run folder (data/runs/p4_model_sim); the existing facts are not touched."""
    import dataclasses
    import context_check
    import s3_extract
    import s7_review
    import records
    out = load_output(private)
    names = mentions.Names()
    print(worker_line(out))
    s7_review.MARK_REASONS['model_found'] = 'a language model found this mention; a person checks every one'
    C = collections.Counter()
    for kind in ['dev', 'own_clean'] + OTHER_SETS:
        for packet, pages, quarantined in packet_pages(kind):
            src = os.path.join(RUN, kind, packet)
            dst = os.path.join(AFTER, kind, packet)
            os.makedirs(dst, exist_ok=True)
            for f in ('run.json', 'quarantine.json', 'identity.json', 'extract_pages.json', 'ocr_pages.json', 'pages.json', 'documents.json'):
                if os.path.exists(os.path.join(src, f)):
                    shutil.copy(os.path.join(src, f), os.path.join(dst, f))
            facts = json.load(open(os.path.join(src, 'facts.json'), encoding='utf-8'))
            by_page = collections.defaultdict(list)
            for f in facts:
                by_page[f['page']].append((f['span_start'], f['span_end']))
            made, request = [], []
            for p in pages:
                if p['doc_id'] is None or p['page'] in quarantined or str(p.get('fate', '')).startswith(('dropped', 'quarantined')):
                    continue
                spans = running_sentences(p['text'], p.get('breaks', ()))
                model = apply_design(disease_spans(out, f'page:{kind}:{packet}:{p["page"]}', spans), by_page[p['page']])
                for m in model:
                    made.append((p, m))
            targets = collections.defaultdict(list)
            for n, (p, m) in enumerate(made):
                targets[p['page']].append([m['start'], m['end'], f'{packet}-m{n + 1:05d}'])
            request = [dict(page=p['page'], text=p['text'], targets=targets[p['page']]) for p in pages if targets[p['page']]]
            marks = context_check.marks_of(request) if request else {}
            new = []
            for n, (p, m) in enumerate(made):
                text = p['text'][m['start']:m['end']]
                in_list = whole_name(text, names)
                new.append(records.Fact(fact_id=f'{packet}-m{n + 1:05d}', kind='condition', packet_id=packet, doc_id=p['doc_id'], page=p['page'], span_start=m['start'], span_end=m['end'],
                                        source_text=text, value=dict(name=text, in_name_list=in_list), context=marks.get(f'{packet}-m{n + 1:05d}', 'affirmed'),
                                        section=B.section_at(p.get('blocks', []), m['start']), marks=['model_found', 'kind_below_precision'], text_source=p['text_source'],
                                        extraction_method='mention: language model (DISEASE)', extraction_confidence=0.60))
            kept, rejected = s3_extract.check_quotes(packet, new, pages)
            pg = json.load(open(os.path.join(src, 'pages.json'), encoding='utf-8')) if os.path.exists(os.path.join(src, 'pages.json')) else []
            pg = pg['pages'] if isinstance(pg, dict) else pg
            s7_review.triage(packet, kept, pg, pages)
            C[kind + ': packets'] += 1
            C[kind + ': model facts'] += len(new)
            C[kind + ': quote check passed'] += len(kept)
            C[kind + ': in review with the mark'] += sum(f.status == 'review' and 'model_found' in f.marks for f in kept)
            C[kind + ': whole name in the condition list'] += sum(f.value['in_name_list'] for f in kept)
            C[kind + ': context ' + 'affirmed'] += sum(f.context == 'affirmed' for f in kept)
            C[kind + ': context other than affirmed'] += sum(f.context != 'affirmed' for f in kept)
            json.dump(facts + [dataclasses.asdict(f) for f in kept], open(os.path.join(dst, 'facts.json'), 'w', encoding='utf-8'))
    for k, v in sorted(C.items()):
        print(f'  {k}: {v}')
    for kind in ['dev', 'own_clean'] + OTHER_SETS:
        n = C[kind + ': model facts']
        print(f'V Q  {kind}: {C[kind + ": in review with the mark"]} of {n} model facts are in review with the mark; {C[kind + ": quote check passed"]} of {n} pass the quote check; '
              f'{C[kind + ": whole name in the condition list"]} would be given a code')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['prep', 'notes', 'traps', 'sets'])
    ap.add_argument('private')
    a = ap.parse_args()
    {'prep': prep, 'notes': notes_command, 'traps': traps_command, 'sets': sets_command}[a.command](a.private)
