"""Phase 2 Step 2.5d: attach sections and ConText marks to the facts Stage 3 found (marking only: no fact is added, changed in value, or dropped).

medspaCy runs in its own environment (the medspacy_trial environment under the envs folder in paths.json) as a subprocess, because it needs spaCy below 3.8 and numpy below 2 while .venv has numpy 2.
If that environment is missing, or the subprocess fails, nothing is marked and the reason is recorded; the pipeline carries on.
Safety net (Phase 3 item 2, context_cues.py): a mention still affirmed whose clause holds a negation or family cue the marker did not link to it
is marked "uncertain".
Marks: fact.context = negated / family / historical / uncertain for medications, conditions, procedures, allergies and immunizations (ConText on
the name; "hypothetical" is recorded as uncertain). A context Stage 3 has already set is kept: ConText only marks what is still affirmed.
The headings medspaCy finds are stored on the page ('sections') for diagnostics only; fact.section comes from extractor/blocks.py (Step 2.5e).
"""
import json
import os
import subprocess
import paths
from extractor import context_cues
from records import is_read

DEFAULT_PYTHON = paths.get('medspacy_python')
WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'context_worker.py')
ORDER = ('negated', 'family', 'historical', 'uncertain')            # when several apply, the first one is the mark
MARKED_KINDS = ('medication', 'condition', 'procedure', 'allergy', 'immunisation')
TIMEOUT = 900


def python_path():
    return os.environ.get('MEDSPACY_PYTHON', DEFAULT_PYTHON)


def context_of(t):
    for name in ORDER:
        if t.get(name) or (name == 'uncertain' and t.get('hypothetical')):
            return name
    return 'affirmed'


def run_worker(pages, python=None):
    python = python or python_path()
    if not os.path.exists(python):
        return None, dict(available=False, reason='the medspaCy environment was not found')
    try:
        done = subprocess.run([python, '-I', WORKER], input=json.dumps(dict(pages=pages)).encode('utf-8'), capture_output=True, timeout=TIMEOUT)
    except Exception as e:
        return None, dict(available=False, reason=type(e).__name__)
    if done.returncode != 0:
        return None, dict(available=False, reason=f'the worker exited with code {done.returncode}')
    try:
        return json.loads(done.stdout.decode('utf-8')), dict(available=True)
    except ValueError:
        return None, dict(available=False, reason='the worker output was not JSON')


def mark(facts, extract_pages, python=None):
    """-> (facts, info). Sets fact.context; stores the headings medspaCy found on each extract page ('sections'). When medspaCy is not there,
    every mention fact is marked 'context_unchecked' so that it goes to review."""
    by_page = {}
    for f in facts:
        by_page.setdefault(f.page, []).append(f)
    request = []
    for p in extract_pages:
        if p['doc_id'] is None or not is_read(p['fate']):
            continue
        targets = [[f.span_start, f.span_start + (len(f.value['name']) if f.kind == 'medication' and f.source_text.startswith(f.value['name']) else f.span_end - f.span_start), f.fact_id]
                   for f in by_page.get(p['page'], [])]
        request.append(dict(page=p['page'], text=p['text'], targets=targets))
    result, info = run_worker(request, python)
    if result is None:
        for f in facts:
            if f.extraction_method.startswith('mention:'):
                f.marks.append('context_unchecked')
        return facts, info
    info.update(seconds=result['seconds'], peak_mb=result['peak_mb'], versions=result['versions'])
    sections = {int(k): v['sections'] for k, v in result['pages'].items()}
    for p in extract_pages:
        p['sections'] = sections.get(p['page'], [])
    for f in facts:
        t = result['targets'].get(f.fact_id)
        if t and f.kind in MARKED_KINDS and f.context == 'affirmed':
            f.context = context_of(t)
    safety_net(facts, extract_pages)
    return facts, info


def safety_net(facts, extract_pages):
    """A mention left affirmed although its clause holds a negation or family cue is marked uncertain (never the other way)."""
    text = {p['page']: p['text'] for p in extract_pages}
    spans = {}
    for f in facts:
        if f.kind in MARKED_KINDS:
            spans.setdefault(f.page, []).append((f.span_start, f.span_end))
    for f in facts:
        if f.kind in MARKED_KINDS and f.context == 'affirmed' and f.page in text \
                and context_cues.unlinked_cue(text[f.page], f.span_start, f.span_end, spans[f.page]):
            f.context = 'uncertain'
