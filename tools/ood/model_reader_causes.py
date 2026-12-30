"""Phase 4, round 5, part 6 (READ-ONLY): group the 26 model facts that come out `affirmed` on a negated, family or historical gold problem, and the 161 trap pages where only the model finds a fact, by FIRST cause.
Nothing is changed and no second design is made. COUNTS ONLY on screen; the words go to a private file outside the repository.

    python tools/ood/model_reader_causes.py context <private dir>
    python tools/ood/model_reader_causes.py traps   <private dir>"""
import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, HERE)
import free_text_score as FS
import model_reader_sim as S
from extractor import blocks as B
from extractor import mentions

NEGATION_WORDS = re.compile(r'(?i)^(?:no|denies|denied|without|not|negative|never|none|absent|free of|no evidence(?: of)?|without evidence of|did not show any)$')


def cue_features(text, cue, span):
    """What lies between a gold cue entity and the span (the cue is before the span, as the cue mode demands)."""
    between = text[cue['end']:span['start']]
    return dict(words=len(re.findall(r'[A-Za-z0-9]+', between)), comma=',' in between, joiner=bool(re.search(r'(?i)\b(?:and|or|nor)\b', between)),
                colon=':' in between, newline='\n' in between, cue_text=re.sub(r'\W+', ' ', cue['text'].lower()).strip())


def first_cause(kinds, feats):
    if 'negated' in kinds:
        f = feats['negated']
        if not NEGATION_WORDS.match(f['cue_text']):
            return 'negated: the cue wording is not a plain negation word (' + ('"no evidence ..." / "free of" / other phrase)' if f['cue_text'].split() and len(f['cue_text'].split()) > 1 else 'other single word)')
        if f['words'] > 6:
            return 'negated: the cue is more than 6 words before the name'
        if f['comma'] or f['joiner']:
            return 'negated: one cue before a list ("no X, Y or Z"): the name is a later item'
        if f['colon'] or f['newline']:
            return 'negated: a colon or a line break lies between the cue and the name'
        return 'negated: plain cue close before the name (the marker did not link it)'
    if 'family' in kinds:
        return 'family: relative named before the problem, not linked'
    return 'historical: history word named before the problem, not linked'


def context_command(private):
    import context_check
    recs = FS.read_records(S.TRAIN)
    out = S.load_output(private)
    names = mentions.Names()
    pages, plan = [], []
    for i, r in enumerate(recs):
        spans = S.running_sentences(r['text'])
        existing = S.existing_specs(r['text'], names)
        model = S.apply_design(S.disease_spans(out, f'note:{i}', spans), [(s['start'], s['end']) for s in existing])
        plan.append((r, model))
        pages.append(dict(page=i, text=r['text'], targets=[[m['start'], m['end'], f'n{i}_{k}'] for k, m in enumerate(model)]))
    marks = context_check.marks_of(pages)
    C, keep = collections.Counter(), []
    for i, (r, model) in enumerate(plan):
        for k, m in enumerate(model):
            m['context'] = marks.get(f'n{i}_{k}', 'affirmed')
        golds = [e for e in r['entity'] if e['type'] == 'problem']
        bounds = mentions.sentence_bounds(r['text'])
        cues = dict(negated=[e for e in r['entity'] if e['type'] == 'negation'], family=[e for e in r['entity'] if e['type'] == 'subject' and S.RELATIVE.search(e['text'])],
                    historical=[e for e in r['entity'] if e['type'] == 'temporal' and S.HISTORY.search(e['text'])])
        pairs, _ = FS.match(golds, model)
        for j, pi in pairs.items():
            g, m = golds[j], model[pi]
            kinds = [c for c in ('negated', 'family', 'historical') if FS.negated(g, cues[c], r['text'], bounds, 'cue')]
            if not kinds or m['context'] != 'affirmed':
                continue
            feats = {}
            for c in kinds:
                near = [e for e in cues[c] if FS.negated(g, [e], r['text'], bounds, 'cue')]
                cue = max(near, key=lambda e: e['end'])
                feats[c] = cue_features(r['text'], cue, g)
                feats[c]['cue_text'] = feats[c]['cue_text']
            cause = first_cause(kinds, feats)
            same_span = (g['start'], g['end']) == (m['start'], m['end'])
            C[cause] += 1
            C['model span equals the gold span' if same_span else 'model span differs from the gold span'] += 1
            C['gold categories: ' + '+'.join(kinds)] += 1
            keep.append(dict(note=i, kinds=kinds, cause=cause, span=r['text'][m['start']:m['end']], cue=[feats[c]['cue_text'] for c in kinds], between=feats))
    print(f'wrong-context model facts (affirmed on a negated, family or historical gold problem): {len(keep)}')
    for k, v in sorted(C.items(), key=lambda kv: -kv[1]):
        print(f'  {v:3d}  {k}')
    json.dump(keep, open(os.path.join(private, 'wrong_context_26.json'), 'w', encoding='utf-8'))
    cue_words = collections.Counter(w for e in keep for w in e['cue'])
    print('  cue wordings (counts only):', dict(cue_words.most_common(8)))


def traps_command(private):
    out = S.load_output(private)
    traps = json.load(open(os.path.join(private, 'traps.json'), encoding='utf-8'))
    names = mentions.Names()
    C, rows = collections.Counter(), []
    for i, t in enumerate(traps):
        existing = S.existing_specs(t['text'], names)
        spans = S.running_sentences(t['text'])
        model = S.apply_design(S.disease_spans(out, f'trap:{i}', spans), [(s['start'], s['end']) for s in existing])
        if not (model and not existing):
            continue
        m = model[0]
        sent = next((a, b) for a, b in spans if a <= m['start'] and m['end'] <= b)
        text = t['text'][sent[0]:sent[1]]
        words = re.findall(r'[A-Za-z]+', text)
        span_text = t['text'][m['start']:m['end']]
        in_list = names.which(' '.join(B.words_of(span_text)))
        feats = dict(family=t['family'], sentence_words=len(words), span_words=len(span_text.split()), whole_name=bool(in_list & {'condition'}), lines=text.count('\n') + 1,
                     page_lines=t['text'].count('\n') + 1, page_sentences=len(spans), ends_with_stop=text.rstrip()[-1:] in '.!?')
        # first cause, in this order (all read from the structure of the sentence the model fact sits in)
        sentence_lines = [l for l in text.split('\n') if l.strip()]
        stops = sum(l.rstrip()[-1:] in '.!?' for l in sentence_lines)
        if feats['lines'] > 1 and not feats['ends_with_stop']:
            cause = 'a run of lines without a sentence stop, joined into one "sentence" and kept by the last-text exception (rule 8: last text of the page, 10 words or more)'
        elif feats['lines'] > 1 and stops < feats['lines'] and feats['ends_with_stop']:
            cause = 'a run of lines joined into one sentence that ends in a stop only on its last line (list or form lines)'
        elif feats['lines'] == 1 and not feats['ends_with_stop']:
            cause = 'one line with no stop, last text of the page (rule 8 exception)'
        elif feats['lines'] == 1 and feats['sentence_words'] <= 12 and feats['page_sentences'] <= 1:
            cause = 'a short ordinary sentence that names a condition outside any record (a stop, lower-case words): nothing in its shape says it is not a record'
        else:
            cause = 'ordinary prose that names a condition outside any record (several sentences or lines with stops): nothing in its shape says it is not a record'
        C[cause] += 1
        C['family: ' + t['family']] += 1
        C['model span is a whole name of the condition list' if feats['whole_name'] else 'model span is not a whole list name'] += 1
        C['span of one word' if feats['span_words'] == 1 else 'span of more than one word'] += 1
        rows.append(dict(feats, cause=cause, text=text[:200], span=span_text))
    print(f'trap pages where only the model finds a fact: {len(rows)}')
    for k, v in sorted(C.items(), key=lambda kv: -kv[1]):
        print(f'  {v:3d}  {k}')
    json.dump(rows, open(os.path.join(private, 'trap_only_model.json'), 'w', encoding='utf-8'))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('command', choices=['context', 'traps'])
    ap.add_argument('private')
    a = ap.parse_args()
    {'context': context_command, 'traps': traps_command}[a.command](a.private)
