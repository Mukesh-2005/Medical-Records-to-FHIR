"""Phase 4, item 3, LAST ROUND (simulation only; nothing under src/ is changed): the changes N, H, L, S, R, W, F of docs/phase4_item3_model_reader_round2_design.md.

The first round's tool (model_reader_sim.py) scores this round too, unchanged; only the sentence filter, the added context cues and the procedure-name rule are replaced here.
COUNTS ONLY on screen; texts go to files outside the repository.

    python tools/ood/model_reader_r2.py prep    <private dir>    the request for the worker (sentences of every variant, whole notes and trap pages)
    python tools/ood/model_reader_r2.py worker  <private dir>    the full model load; refuses under 1,750 MB free, stops itself under 600 MB
    python tools/ood/model_reader_r2.py notes   <private dir>    P, C, R, F: the design ("all"), and shown: the first round ("none") and each change alone
    python tools/ood/model_reader_r2.py traps   <private dir>    T, F
    python tools/ood/model_reader_r2.py sets    <private dir>    V, Q, K, and the folders that build_marks_p4 (D) and build_accepted_p4 (A) read"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import model_reader_sim as S
import context_check
import memprobe
import paths
from extractor import blocks as B
from extractor import context_cues, mentions, prose

ALL = frozenset('NHLSRW')
VARIANTS = [('all', ALL), ('none', frozenset())] + [(c, frozenset(c)) for c in 'NHLSRW']
REQUEST, OUTPUT = 'model_request_r2.json', 'model_out_r2.json'
START_FREE_MB, FLOOR_MB = 1750, 600
changes = ALL                                  # the variant being measured

# ---- S: tied to a patient (the word list is final: section 2 of the design)
PERSON = re.compile(r"\b(?:[Pp]atient|PATIENT|[Pp]t|[Hh]e|[Ss]he|[Hh]is|[Hh]er|[Hh]im|Mr|Mrs|Ms)\b|\b\d{1,3}[- ]years?[- ]old\b|\b\d{1,3}\s*y/?o\b"
                    r"|\b[Tt]his\s+(?:[\w\-]+\s+){0,2}(?:man|woman|gentleman|lady|boy|girl|male|female|infant|child)\b")
FINDING = re.compile(r'(?i)(?<![A-Za-z])(?:diagnosed with|diagnosis of|history of|hx of|h/o|known case of|suffers from|admitted with|admitted for|treated for|presents with|presented with|complains of'
                     r'|complained of|c/o|positive for|negative|no(?![.:])|denies|denied|without|evidence of|consistent with|suggestive of|concerning for|shows|showed|reveals|revealed|demonstrates|demonstrated)(?![A-Za-z])')
# ---- N and H: cues for this reader's own facts only
NEGATIVE = re.compile(r'(?i)(?:^|[.;:,])\s*negative\b(?!\s+for\b)')
PRIOR = re.compile(r'(?i)\b(?:prior|previous)\s+(?!to\b)(?:[\w\-]+\s+){0,2}$')


def tied(sentence):
    flat = ' '.join(sentence.split())
    return bool(PERSON.search(flat) or FINDING.search(flat))


def goes_on(line, following, width):
    """L: does `line` continue on the next one? It fills the page's text width, has no closing punctuation, and the next line carries on (lowercase or digit) or a comma asks for more."""
    end = line.rstrip()[-1:]
    if not end or len(line) < 0.8 * width or end in '.:;!?':
        return False
    return end == ',' or bool(re.match(r'\s*[a-z0-9]', following))


def _groups(text, breaks):
    """-> [(start, end, bulleted)]: the runs of lines read as one piece of prose."""
    raw, offset, lines = text.split('\n'), 0, []
    width = max(map(len, raw), default=0)
    for line in raw:
        start, kind, bullet = offset, prose.line_kind(line, offset, breaks), False
        if kind == 'list' and 'R' in changes:
            marker = B.BULLET.match(line) or prose.LIST_LETTER.match(line)
            if prose.line_kind(line[marker.end():], offset + marker.end(), breaks) is None:
                start, kind, bullet = offset + marker.end(), None, True
        lines.append((line, start, offset + len(line), kind, bullet))
        offset += len(line) + 1
    out, current = [], None
    for i, (line, start, end, kind, bullet) in enumerate(lines):
        if kind is not None:
            joined = False
        else:
            joined = current is not None and not bullet and (goes_on(lines[i - 1][0], line, width) if 'L' in changes or current[2] else True)
        if current and not joined:
            out.append(tuple(current))
            current = None
        if kind is None:
            current = [current[0], end, current[2]] if joined else [start, end, bullet]
    if current:
        out.append(tuple(current))
    return out


def running_sentences(text, breaks=(), why=None):
    out = []
    for g_a, g_b, bullet in _groups(text, breaks):
        before = False                                                     # is the sentence directly before it, in the same paragraph, tied by itself?
        for a, b in prose.sentences_of(text, g_a, g_b):
            sentence = text[a:b]
            words, own = re.findall(r'[A-Za-z]+', sentence), tied(sentence)
            stop = bool(re.search(r'[.!?]$', sentence))
            last = 'L' not in changes and not text[b:].strip() and len(words) >= prose.LAST_LINE_WORDS and not bullet
            short = 'R' in changes and 3 <= len(words) < prose.MIN_WORDS and own and stop and not bullet
            if len(words) < prose.MIN_WORDS and not short:
                reason = 'under 6 words'
            elif sum(w[0].islower() for w in words) < prose.LOWER_SHARE * len(words):
                reason = 'capitals, not prose'
            elif not (stop or last):
                reason = 'no sentence stop'
            elif bullet and not own:
                reason = 'bulleted, not tied to a patient'
            elif 'S' in changes and not (own or before):
                reason = 'not tied to a patient'
            else:
                reason = None
                out.append((a, b))
            if reason and why is not None:
                why['sentence: ' + reason] += 1
            before = own
    return out


def inside_procedure(sentence, start, end, names):
    """W: does sentence[start:end] lie inside a longer printed name that is whole in the procedure list and not in the condition list?"""
    words = [(m.group().lower(), m.start(), m.end()) for m in re.finditer(r'[A-Za-z0-9]+', sentence)]
    here = [i for i, (_, a, b) in enumerate(words) if a < end and start < b]
    if not here:
        return False
    first, last = here[0], here[-1]
    for i in range(max(0, last - mentions.MAX_NAME_TOKENS + 1), first + 1):
        for j in range(last, min(len(words), i + mentions.MAX_NAME_TOKENS)):
            if (i, j) != (first, last):
                lists = names.which(' '.join(w for w, _, _ in words[i:j + 1]))
                if 'procedure' in lists and 'condition' not in lists:
                    return True
    return False


def own_cue(text, start, end):
    """N and H, for a fact the existing check left affirmed -> its context."""
    lo, _ = context_cues._clause(text, start, end)
    head = text[lo:start]
    bullet = B.BULLET.match(head)
    if 'N' in changes and NEGATIVE.search(head[bullet.end():] if bullet else head):
        return 'uncertain'
    if 'H' in changes and PRIOR.search(text[max(lo, start - 80):start]):
        return 'historical'
    return 'affirmed'


# ------------------------------------------------------------------ the first round's tool, with this round's parts put in
_marks_of = context_check.marks_of


def marks_of(pages):
    out = _marks_of(pages)
    for p in pages:
        for start, end, i in p['targets']:
            if out.get(i, 'affirmed') == 'affirmed':
                out[i] = own_cue(p['text'], start, end)
    return out


def item_id(prefix, a, b):
    return f'{prefix}:s:{a}:{b}'


def disease_spans(output, prefix, spans, base=0):
    found = [dict(start=a + s, end=a + e) for a, b in spans for s, e, label in output['entities'][item_id(prefix, a, b)]
             if label == 'DISEASE' and not ('W' in changes and (s, e) in output['inside'].get(item_id(prefix, a, b), ()))]
    out = []
    for m in sorted(found, key=lambda m: (m['start'], -(m['end'] - m['start']))):
        if not (out and m['start'] < out[-1]['end']):
            out.append(m)
    return out


def load_output(private, name=OUTPUT):
    out = json.load(open(os.path.join(private, OUTPUT), encoding='utf-8'))
    text = {i['id']: i['text'] for i in json.load(open(os.path.join(private, REQUEST), encoding='utf-8'))['items']}
    names = mentions.Names()
    out['inside'] = {k: {(s, e) for s, e, label in ents if label == 'DISEASE' and inside_procedure(text[k], s, e, names)} for k, ents in out['entities'].items() if ':s:' in k}
    return out


def install(run=None, after=None):
    S.running_sentences, S.disease_spans, S.load_output = running_sentences, disease_spans, load_output
    context_check.marks_of = marks_of
    S.RUN, S.AFTER = run or paths.get('runs', 'pipeline_runs_50'), after or paths.get('runs', 'p4_model_sim_r2')


def prep(private):
    global changes
    items = {}
    notes = [r['text'] for r in S.read_notes()]
    traps = [t['text'] for t in json.load(open(os.path.join(private, 'traps.json'), encoding='utf-8'))]
    for label, texts in (('note', notes), ('trap', traps)):
        for i, text in enumerate(texts):
            items[f'{label}:{i}:whole'] = text
            for _, changes in VARIANTS:
                for a, b in running_sentences(text):
                    items[item_id(f'{label}:{i}', a, b)] = text[a:b]
    changes = ALL
    for kind in ['dev', 'own_clean'] + S.OTHER_SETS:
        for packet, pages, quarantined in S.packet_pages(kind):
            for p in pages:
                if p['doc_id'] is None or p['page'] in quarantined or str(p.get('fate', '')).startswith(('dropped', 'quarantined')):
                    continue
                for a, b in running_sentences(p['text'], p.get('breaks', ())):
                    items[item_id(f'page:{kind}:{packet}:{p["page"]}', a, b)] = p['text'][a:b]
    json.dump(dict(items=[dict(id=k, text=v) for k, v in items.items()]), open(os.path.join(private, REQUEST), 'w', encoding='utf-8'))
    print(f'request: {len(items)} items written outside the repository')


def worker(private):
    free = memprobe.free_mb()
    if free < START_FREE_MB:
        sys.exit(f'NOT STARTED: {free} MB free, {START_FREE_MB} MB needed')
    python = os.path.join(paths.get('envs'), 'ner_compare_spacy', 'Scripts', 'python.exe')
    done = subprocess.run([python, '-I', os.path.join(HERE, 'model_reader_worker.py'), os.path.join(private, REQUEST), os.path.join(private, OUTPUT), '--full'],
                          env=dict(os.environ, NER_STOP_FLOOR_MB=str(FLOOR_MB), HTTP_PROXY='http://127.0.0.1:9', HTTPS_PROXY='http://127.0.0.1:9'))
    sys.exit(done.returncode)


def variants(command, private):
    global changes
    for label, changes in VARIANTS:
        print(f'\n===== {label}' + (' (THE DESIGN: the marks are read here)' if label == 'all' else ' (the first round; shown)' if label == 'none' else ' alone (shown)'))
        command(private)
    changes = ALL


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['prep', 'worker', 'notes', 'traps', 'sets'])
    ap.add_argument('private')
    a = ap.parse_args()
    install()
    {'prep': prep, 'worker': worker, 'notes': lambda p: variants(S.notes_command, p), 'traps': lambda p: variants(S.traps_command, p), 'sets': S.sets_command}[a.command](a.private)
