"""The OLD project's Stage 3 (LLM extraction) on 20 practice notes, then on the text our pipeline saved for one dev packet. Measuring only.
Rule: docs/compare_llm_rule.md (with amendment 1). One cost stop covers both; the notes run first.

    python tools/compare_llm/run_old_stage3.py --old <old project folder> --dry-run     # calls, tokens, cost. No API.
    python tools/compare_llm/run_old_stage3.py --old <old project folder> --run         # THE PAID RUN. The owner runs it.
    add --mock <file.json> to --run: invented replies instead of the API (a test of the plumbing)

The old file is read and compiled from its own folder (never written there) and run as it is. Every reply is saved as it arrives under
<runs>/compare_llm/replies; a saved reply is used again and never paid again. The run stops by itself before a request that could take the
total over the cap. The key is read from the environment by the SDK; it is never read, printed or stored by this script.
Output: <runs>/compare_llm/notes_llm.json (the listed conditions, for tools/ood/score_notes_llm.py), <runs>/compare_llm/llm/<packet fingerprint>/ in the shape
of a pipeline run (for the unchanged scorers), and tokens.csv (tokens and cost of every note and page). No note or page text is printed."""
import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import sys
import types

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import paths
from extractor import mentions, rows

PRICE_IN, PRICE_OUT = 2.00 / 1_000_000, 10.00 / 1_000_000      # claude-sonnet-5, USD per token (price list of 2026-12; check the console)
CAP = 1.50
SEED, NOTES = 20261225, 20
CHARS_PER_TOKEN = dict(low=4.0, expected=3.2, high=2.5)
OUTPUT_PER_CALL = dict(low=500, expected=1500)                 # includes the thinking the model does when none is asked for
LIST_KEY = {'conditions': 'condition', 'medications': 'medication', 'allergies': 'allergy', 'labs': 'lab', 'procedures': 'procedure'}


class Halt(BaseException):
    """Stops the run. Not an Exception, so the old code's "except Exception" cannot swallow it."""


def load_old(folder, name='stage3_entity_extraction'):
    path = os.path.join(folder, name + '.py')
    with open(path, encoding='utf-8') as f:
        source = f.read()
    module = types.ModuleType('old_' + name)
    module.__file__ = path
    exec(compile(source, path, 'exec'), module.__dict__)
    return module


def page_text(number, text):
    return f'\n--- Page {number} ---\n{text}\n'.strip()


def pages_to_send(extract_pages, quarantined, documents):
    """-> [(page number, document type, raw text)]: one page is one document; other patients' pages and pages with no text are left out."""
    kind = {d['doc_id']: d.get('type') or 'unknown' for d in documents}
    return [(p['page'], kind.get(p['doc_id'], 'unknown'), page_text(p['page'], p['text']))
            for p in extract_pages if p['page'] not in quarantined and p['text'].strip()]


def sample_indices(total):
    """The 20 notes of the sentence test (the seed of the rule)."""
    return sorted(random.Random(SEED).sample(range(total), NOTES))


def read_notes():
    with open(paths.get('notes_train', 'train.jsonl'), encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def key_of(prompt, max_tokens, model):
    return hashlib.sha256(json.dumps([model, max_tokens, prompt]).encode('utf-8')).hexdigest()[:20]


class Store:
    """The old code's `client`: answers from the saved replies, else asks the API once, within the cap."""

    def __init__(self, folder, api=None, cap=CAP):
        os.makedirs(folder, exist_ok=True)
        self.folder, self.api, self.cap = folder, api, cap
        self.messages = self
        self.calls = self.reused = 0
        self.unit, self.usage = '-', {}

    def spent(self):
        total = 0.0
        for name in os.listdir(self.folder):
            if name.endswith(('.json', '.pending')):
                with open(os.path.join(self.folder, name), encoding='utf-8') as f:
                    total += json.load(f)['cost']
        return total

    def note(self, record, paid):
        """Counts one reply for the current note or page and prints the running cost."""
        row = self.usage.setdefault(self.unit, dict(requests=0, input_tokens=0, output_tokens=0, cost=0.0))
        row['requests'] += 1
        for k in ('input_tokens', 'output_tokens', 'cost'):
            row[k] += record[k]
        print(f'      {self.unit}: {"reply" if paid else "saved reply"}, in {record["input_tokens"]} out {record["output_tokens"]} tokens, ${record["cost"]:.4f}; running total ${self.spent():.3f} of ${self.cap:.2f}', flush=True)

    def write_usage(self, path):
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['unit', 'requests', 'input_tokens', 'output_tokens', 'cost_usd'])
            for unit, r in self.usage.items():
                w.writerow([unit, r['requests'], r['input_tokens'], r['output_tokens'], f'{r["cost"]:.6f}'])

    def create(self, model, max_tokens, messages):
        prompt = messages[0]['content']
        key = key_of(prompt, max_tokens, model)
        done, pending = os.path.join(self.folder, key + '.json'), os.path.join(self.folder, key + '.pending')
        if os.path.exists(done):
            self.reused += 1
            with open(done, encoding='utf-8') as f:
                record = json.load(f)
            self.note(record, paid=False)
            return reply(record)
        if os.path.exists(pending):
            raise Halt(f'a request was sent earlier and its reply was lost ({key}.pending). It may have been billed, so it is not sent again. '
                       'Check the console; to send it again, delete that file yourself.')
        worst = len(prompt) / CHARS_PER_TOKEN['high'] * PRICE_IN + max_tokens * PRICE_OUT
        spent = self.spent()
        if spent + worst > self.cap:
            raise Halt(f'cost cap: ${spent:.3f} spent and the next request could cost up to ${worst:.3f}; the cap is ${self.cap:.2f}')
        with open(pending, 'w', encoding='utf-8') as f:
            json.dump(dict(cost=worst), f)
        try:
            response = self.api.messages.create(model=model, max_tokens=max_tokens, messages=messages)
        except Exception as e:
            status = getattr(e, 'status_code', None)
            if status and 400 <= status < 500:                      # refused before any work: not billed
                os.remove(pending)
                raise Halt(f'the API refused the request (HTTP {status}, {type(e).__name__}); nothing was billed for it')
            raise Halt(f'the request failed ({type(e).__name__}); it may have been billed, so {key}.pending stays')
        usage = response.usage
        record = dict(cost=usage.input_tokens * PRICE_IN + usage.output_tokens * PRICE_OUT, input_tokens=usage.input_tokens,
                      output_tokens=usage.output_tokens, stop_reason=response.stop_reason, model=model, max_tokens=max_tokens,
                      texts=[b.text for b in response.content if hasattr(b, 'text')])
        with open(done, 'w', encoding='utf-8') as f:
            json.dump(record, f)
        os.remove(pending)
        self.calls += 1
        self.note(record, paid=True)
        return reply(record)


def reply(record):
    return types.SimpleNamespace(content=[types.SimpleNamespace(text=t) for t in record['texts']], stop_reason=record['stop_reason'])


class Mock:
    """Invented replies: {"*": {...lists...}} or {"<page number>": {...}}. Used by --mock and the tests; costs nothing real."""

    def __init__(self, replies):
        self.replies, self.messages = replies, self

    def create(self, model, max_tokens, messages):
        page = re.search(r'--- Page (\d+) ---', messages[0]['content'])
        body = self.replies.get(page.group(1) if page else '', self.replies.get('*', {}))
        return types.SimpleNamespace(content=[types.SimpleNamespace(text=json.dumps(body))], stop_reason='end_turn',
                                     usage=types.SimpleNamespace(input_tokens=10, output_tokens=10))


def squash(text):
    return re.sub(r'\s+', ' ', str(text)).strip().lower()


NUMBER = re.compile(r'^\s*([<>]?\s*-?\d[\d,]*(?:\.\d+)?)\s*(.*)$')
PRESSURE = re.compile(r'^\s*(\d{2,3})\s*/\s*(\d{2,3})(?!\d)\s*(.*)$')


def lab_parts(item):
    """"name: value unit" -> [(name, value, unit)], split at the first colon as the old Stage 5 does. A pressure pair is two facts."""
    name, _, result = squash_case(item).partition(':')
    name, result = name.strip(), result.strip()
    pair = PRESSURE.match(result)
    if pair and ('bp' in name.lower() or 'blood pressure' in name.lower()):
        return [('Systolic Blood Pressure', pair.group(1), pair.group(3).strip()), ('Diastolic Blood Pressure', pair.group(2), pair.group(3).strip())]
    number = NUMBER.match(result)
    if not number:
        return [(name, result or None, None)]
    return [(name, number.group(1).replace(' ', ''), number.group(2).strip() or None)]


def squash_case(text):
    return re.sub(r'\s+', ' ', str(text)).strip()


def is_vaccine(name, names):
    words = re.sub(r'[^a-z0-9]+', ' ', name.lower()).split()
    if not names or not words:
        return False
    return 'vaccine' in names.which(' '.join(words)) or (words[0] in names.vaccine_first and set(words) <= names.vaccine_words)


def kind_of(list_name, name, names):
    kind = LIST_KEY[list_name]
    if kind == 'lab':
        return 'vital' if rows.VITAL.search(name.lower()) else 'lab'
    if kind in ('medication', 'procedure') and is_vaccine(name, names):
        return 'immunization'
    return kind


def printed_on(name, value, text):
    page = squash(text)
    return squash(name) in page and (value is None or squash(value) in page)


def facts_of(old, number, raw, entities, names):
    """The old Stage 3's entities of one page -> facts in the shape of a pipeline run, with the old page and date rules."""
    sources = old.attach_sources(entities, raw, [number])
    document_date, _ = old.find_document_date(raw)
    out = []
    for list_name in LIST_KEY:
        for item, source in zip(entities.get(list_name, []), sources.get(list_name, [])):
            text = old.fact_text(item)
            own = source.get('fact_date') if list_name in ('labs', 'medications') else None
            date = own or document_date
            if list_name == 'procedures':
                written = re.search(r'(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)', text)
                date = old.to_iso(written.group(3), written.group(1), written.group(2)) if written else document_date
            for name, value, unit in (lab_parts(text) if list_name == 'labs' else [(squash_case(text), None, None)]):
                if name:
                    out.append(dict(kind=kind_of(list_name, name, names), value=dict(name=name, value=value, unit=unit), date=date, page=source['page'] or 0,
                                    context='affirmed', source_text=text, text_source='llm', extraction_method='llm', status='review',
                                    printed=bool(source['page']) and printed_on(name, value, raw)))
    return out


def estimate(old, send):
    calls = chars = 0
    for _, kind, raw in send:
        chunks = old.chunk_text(raw)
        for i, chunk in enumerate(chunks, 1):
            calls += 1
            chars += len(old.build_prompt(chunk, kind, i, len(chunks)))
    out = {}
    for level, per_token in CHARS_PER_TOKEN.items():
        tokens_in = chars / per_token
        tokens_out = calls * OUTPUT_PER_CALL[level] if level in OUTPUT_PER_CALL else calls * (old.MAX_OUTPUT_TOKENS + old.RETRY_OUTPUT_TOKENS)
        if level == 'high':
            tokens_in *= 2                                          # every call cut off once and sent again
        out[level] = (int(tokens_in), int(tokens_out), tokens_in * PRICE_IN + tokens_out * PRICE_OUT)
    return calls, chars, out


def show_estimate(old, parts):
    total = dict.fromkeys(CHARS_PER_TOKEN, 0.0)
    for label, send in parts:
        calls, chars, levels = estimate(old, send)
        print(f'{label}: {len(send)} sent, {calls} requests, {chars} prompt characters')
        for level, (tin, tout, cost) in levels.items():
            total[level] += cost
            print(f'   {level:8s} input {tin:7d} tokens, output {tout:7d} tokens: ${cost:.2f}')
    print('both together: ' + ', '.join(f'{level} ${cost:.2f}' for level, cost in total.items()))
    print(f'   the run stops by itself before the total could pass ${CAP:.2f}; input ${PRICE_IN * 1e6:.2f} and output ${PRICE_OUT * 1e6:.2f} per million tokens')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old', required=True)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--mock')
    ap.add_argument('--packet', default='packet_02')
    ap.add_argument('--saved', default='pipeline_runs_49_m1')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    if a.dry_run == a.run:
        sys.exit('give --dry-run or --run')
    pdf = paths.get('dev_ood', 'packets', a.packet, 'packet.pdf')
    with open(pdf, 'rb') as f:
        fingerprint = hashlib.sha256(f.read()).hexdigest()[:12]
    saved = paths.get('runs', a.saved, 'dev', fingerprint)
    load = lambda n: json.load(open(os.path.join(saved, n), encoding='utf-8'))
    extract_pages, documents = load('extract_pages.json'), load('documents.json')
    quarantined = {p['page'] for p in load('quarantine.json')['pages']}
    send = pages_to_send(extract_pages, quarantined, documents)
    records = read_notes()
    chosen = sample_indices(len(records))
    notes = [(i, 'unknown', page_text(1, records[i]['text'])) for i in chosen]
    os.environ.setdefault('ANTHROPIC_API_KEY', 'not-set') if a.dry_run or a.mock else None
    old = load_old(a.old)
    print(f'packet: {len(send)} of {len(extract_pages)} pages (quarantined {len(quarantined)}); notes: {len(notes)} of {len(records)} (seed {SEED})')
    show_estimate(old, [('notes (first)', notes), ('packet', send)])
    if a.dry_run:
        return
    out = a.out or paths.get('runs', 'compare_llm_mock' if a.mock else 'compare_llm')
    if a.mock:
        with open(a.mock, encoding='utf-8') as f:
            api = Mock(json.load(f))
    else:
        if not os.environ.get('ANTHROPIC_API_KEY'):
            sys.exit('STOPPED: ANTHROPIC_API_KEY is not set in this window')
        from anthropic import Anthropic
        api = Anthropic(max_retries=0)
    names = mentions.Names() if os.path.exists(mentions.DEFAULT_LISTS) else None
    if names is None:
        sys.exit('STOPPED: the name lists were not found')
    store = Store(os.path.join(out, 'replies'), api)
    old.client = store
    notes_file = os.path.join(out, 'notes_llm.json')
    if os.path.exists(notes_file):                                  # a result of an earlier try is never scored as this one
        os.remove(notes_file)
    for folder in ('llm', 'llm_printed_only'):
        shutil.rmtree(os.path.join(out, folder), ignore_errors=True)
    facts, failed, listed, bad_notes = [], [], {}, []
    try:
        for n, (index, kind, raw) in enumerate(notes, 1):
            store.unit = f'note {index}'
            entities, _, bad = old.extract_entities(raw, kind)
            bad_notes += [index] * bool(bad)
            listed[index] = [old.fact_text(c) for c in entities.get('conditions', [])]
            print(f'   note {n} of {len(notes)} done', flush=True)
        with open(notes_file, 'w', encoding='utf-8') as f:
            json.dump(dict(seed=SEED, conditions=listed, failed=bad_notes), f)
        for n, (number, kind, raw) in enumerate(send, 1):
            store.unit = f'page {number}'
            entities, _, bad = old.extract_entities(raw, kind)
            failed += [number] * bool(bad)
            facts += facts_of(old, number, raw, entities, names)
            print(f'   page {n} of {len(send)} done', flush=True)
    except Halt as e:
        sys.exit(f'STOPPED: {e}\nSpent ${store.spent():.3f}. Saved replies are kept. ' + ('The notes are complete and can be scored; the packet is not.' if os.path.exists(notes_file) else 'Nothing is scored.'))
    finally:
        store.write_usage(os.path.join(out, 'tokens.csv'))
    for i, f in enumerate(facts, 1):
        f['fact_id'] = f'llm-{i:05d}'
    for folder, kept in (('llm', facts), ('llm_printed_only', [f for f in facts if f['printed']])):
        target = os.path.join(out, folder, fingerprint)
        os.makedirs(target, exist_ok=True)
        for name, data in (('facts.json', kept), ('run.json', dict(facts_rejected=0)), ('extract_pages.json', extract_pages)):
            with open(os.path.join(target, name), 'w', encoding='utf-8') as f:
                json.dump(data, f)
    print(f'notes with a failed reply {bad_notes or "none"}; packet facts {len(facts)}; not printed word for word on their page {sum(not f["printed"] for f in facts)}; '
          f'with no page {sum(f["page"] == 0 for f in facts)}; pages with a failed reply {failed or "none"}')
    print(f'requests paid now {store.calls}, taken from saved replies {store.reused}; spent in all ${store.spent():.3f}{" (MOCK: not real money)" if a.mock else ""}')


if __name__ == '__main__':
    main()
