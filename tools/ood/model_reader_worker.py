"""Phase 4, item 3 (design simulation): the worker of the optional language-model problem reader. It runs in the model environment, NOT the project's .venv:

    data/envs\\ner_compare_spacy\\Scripts\\python.exe -I tools/ood/model_reader_worker.py <request.json> <out.json> [--full]

Request: {"items": [{"id": str, "text": str}, ...]}. Output: {"entities": {id: [[start, end, label], ...]}, "seconds": ..., "load_seconds": ..., "peak_mb": ..., "lowest_free_mb": ..., "start_free_mb": ...,
"loaded": [parts], "excluded": [parts]}. Offsets are relative to the item's text. The design (docs/phase4_item3_model_reader_design.md, section 7) loads only the parts the name finder needs: tok2vec and ner;
`--full` loads every part, for the fidelity check. The run stops itself under NER_STOP_FLOOR_MB (default 400) free memory and writes `<out>.stopped.txt`. The text of the request stays in the file
named by the caller (outside the repository): this worker prints counts only."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import memprobe

EXCLUDE = ['tagger', 'attribute_ruler', 'lemmatizer', 'parser']


def main():
    request, out = sys.argv[1:3]
    full = '--full' in sys.argv
    start_free = memprobe.free_mb()
    watch = memprobe.Watch(int(os.environ.get('NER_STOP_FLOOR_MB', '400')), stop_report=out + '.stopped.txt').start()
    t0 = time.perf_counter()
    import spacy
    nlp = spacy.load('en_ner_bc5cdr_md', exclude=[] if full else EXCLUDE)
    load = time.perf_counter() - t0
    nlp.max_length = max(nlp.max_length, 200000)
    items = json.load(open(request, encoding='utf-8'))['items']
    ents, t1 = {}, time.perf_counter()
    for n, item in enumerate(items):
        watch.progress = f'item {n + 1} of {len(items)}'
        ents[item['id']] = [[e.start_char, e.end_char, e.label_] for e in nlp(item['text']).ents]
    seconds = time.perf_counter() - t1
    watch.stop()
    json.dump(dict(entities=ents, seconds=seconds, load_seconds=load, peak_mb=memprobe.peak_mb(), lowest_free_mb=watch.lowest, start_free_mb=start_free,
                   loaded=nlp.pipe_names, excluded=[] if full else EXCLUDE, items=len(items), spacy=spacy.__version__, model=nlp.meta.get('version')), open(out, 'w', encoding='utf-8'))
    print(f"items {len(items)}, load {load:.1f}s, run {seconds:.1f}s, peak {memprobe.peak_mb()} MB, free at start {start_free} MB, lowest free {watch.lowest} MB, parts {nlp.pipe_names}")


if __name__ == '__main__':
    main()
