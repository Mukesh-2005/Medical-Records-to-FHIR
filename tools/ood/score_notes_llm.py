"""Test B of docs/compare_llm_rule.md: problems in the sentences of 20 practice notes. Three readers on the same notes: our rules today, the
scispaCy reader as designed (from the saved output of the item 3 simulation) and the old LLM prompt (from the paid run). COUNTS ONLY.

    python tools/ood/score_notes_llm.py [--llm <notes_llm.json>]        # without --llm: the two readers that need no API"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(ROOT, 'src'))
sys.path.insert(1, os.path.join(ROOT, 'tools'))
sys.path.insert(1, os.path.join(ROOT, 'tools', 'compare_llm'))
import context_check
import free_text_score as FS
import model_reader_sim as S
import paths
import run_old_stage3 as C
from extractor import mentions

MARK_GAIN, MARK_PRECISION = 10.0, 85.0


def listed_spans(text, strings):
    """Every place where a listed condition is printed word for word -> (spans without overlaps, how many strings are printed nowhere)."""
    found, unprinted = [], 0
    for name in dict.fromkeys(s.strip() for s in strings if str(s).strip()):
        places = context_check.places(text, name)
        unprinted += not places
        found += [dict(start=a, end=b) for a, b in places]
    out = []
    for m in sorted(found, key=lambda m: (m['start'], -(m['end'] - m['start']))):
        if not out or m['start'] >= out[-1]['end']:
            out.append(m)
    return out, unprinted


def count(text, entity, rule_specs, model):
    """One note: the gold problems against rules plus the model's added facts, and the added facts alone."""
    golds = [e for e in entity if e['type'] == 'problem']
    bounds = mentions.sentence_bounds(text)
    negations = [e for e in entity if e['type'] == 'negation']
    negated = {i for i, g in enumerate(golds) if FS.negated(g, negations, text, bounds, 'cue')}
    rule = [dict(start=s['start'], end=s['end']) for s in rule_specs if s['kind'] == 'condition']
    added = S.apply_design(model, [(s['start'], s['end']) for s in rule_specs])
    on, _ = FS.match(golds, rule + added)
    alone, _ = FS.match(golds, added)
    rules_only, _ = FS.match(golds, rule)
    affirmed = [i for i in range(len(golds)) if i not in negated]
    return dict(affirmed=len(affirmed), found=sum(i in on for i in affirmed), found_alone=sum(i in alone for i in affirmed), found_rules=sum(i in rules_only for i in affirmed),
                added=len(added), added_right=len(set(alone.values())), rule=len(rule), rule_right=len(set(rules_only.values())),
                on=len(rule) + len(added), on_right=len(set(on.values()))), added, {g: golds[g] for g in negated}


def pct(a, b):
    return 100 * a / b if b else 0.0


def left_affirmed(rows):
    """rows: [(note index, text, added spans, negated gold)] -> (negated problems the model lists, how many the context check leaves affirmed)."""
    pages = [dict(page=i, text=text, targets=[[m['start'], m['end'], f'n{i}_{k}'] for k, m in enumerate(added)]) for i, text, added, _ in rows if added]
    marks = context_check.marks_of(pages) if pages else {}
    listed = affirmed = 0
    for i, _, added, negated in rows:
        for k, m in enumerate(added):
            if any(m['start'] < g['end'] and g['start'] < m['end'] for g in negated.values()):
                listed += 1
                affirmed += marks.get(f'n{i}_{k}', 'affirmed') == 'affirmed'
    return listed, affirmed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--llm')
    a = ap.parse_args()
    records = FS.read_records(paths.get('notes_train', 'train.jsonl'))
    chosen = C.sample_indices(len(records))
    with open(paths.get('notes_private', 'model_out.json'), encoding='utf-8') as f:
        saved = json.load(f)
    llm = None
    if a.llm:
        with open(a.llm, encoding='utf-8') as f:
            llm = json.load(f)
    names = mentions.Names()
    readers = ['scispaCy'] + (['LLM'] if llm else [])
    totals = {r: {} for r in readers}
    contexts = {r: [] for r in readers}
    unprinted = 0
    for i in chosen:
        text, entity = records[i]['text'], records[i]['entity']
        specs = S.existing_specs(text, names)
        models = dict(scispaCy=S.disease_spans(saved, f'note:{i}', S.running_sentences(text)))
        if llm:
            models['LLM'], missing = listed_spans(text, llm['conditions'].get(str(i), []))
            unprinted += missing
        for reader in readers:
            c, added, negated = count(text, entity, specs, models[reader])
            for k, v in c.items():
                totals[reader][k] = totals[reader].get(k, 0) + v
            contexts[reader].append((i, text, added, negated))
    base = totals['scispaCy']
    print(f'20 notes (seed {C.SEED}); affirmed gold problems {base["affirmed"]}')
    print(f'our rules today   found {base["found_rules"]:4d} = {pct(base["found_rules"], base["affirmed"]):5.1f}%   precision {base["rule_right"]}/{base["rule"]} = {pct(base["rule_right"], base["rule"]):5.1f}%')
    for reader in readers:
        t = totals[reader]
        listed, affirmed = left_affirmed(contexts[reader])
        print(f'{reader:8s} step      found {t["found"]:4d} = {pct(t["found"], t["affirmed"]):5.1f}%   precision of the step {t["on_right"]}/{t["on"]} = {pct(t["on_right"], t["on"]):5.1f}%; '
              f'its own added facts {t["added_right"]}/{t["added"]} = {pct(t["added_right"], t["added"]):5.1f}%; its facts alone find {pct(t["found_alone"], t["affirmed"]):5.1f}%; '
              f'negated problems it lists {listed}, left as affirmed {affirmed}')
    if llm:
        t = totals['LLM']
        gain = pct(t['found'], t['affirmed']) - pct(base['found'], base['affirmed'])
        own = pct(t['added_right'], t['added'])
        print(f'LLM conditions printed nowhere (dropped): {unprinted}; counted as wrong its own precision would be {pct(t["added_right"], t["added"] + unprinted):.1f}%; notes with a failed reply: {len(llm.get("failed", []))}')
        print(f'VERDICT test B: {gain:+.1f} points of affirmed problems against scispaCy (needs +{MARK_GAIN:.0f}), own precision {own:.1f}% (needs {MARK_PRECISION:.0f}%): '
              + ('THE LLM WINS' if gain >= MARK_GAIN - 1e-9 and own >= MARK_PRECISION - 1e-9 else 'THE LLM DOES NOT WIN'))


if __name__ == '__main__':
    main()
