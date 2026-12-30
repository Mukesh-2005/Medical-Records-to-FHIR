"""Free-sentence comparison, candidate C: scispaCy en_ner_bc5cdr_md (labels DISEASE and CHEMICAL). Runs in the environment data/envs\\ner_compare, NOT the project's .venv. Writes offsets and labels only.

    data/envs\\ner_compare\\Scripts\\python.exe tools/ood/ner_run_scispacy.py <records.jsonl> <traps.json> <out.json>

Per note: the entities (start, end, label) and the seconds spaCy took (model loading apart). Peak working set and lowest machine free memory are recorded; the run stops itself under 400 MB free."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import memprobe


def main():
    records, traps, out = sys.argv[1:4]
    watch = memprobe.Watch(int(os.environ.get('NER_STOP_FLOOR_MB', '400')), stop_report=out + '.stopped.txt').start()
    t0 = time.perf_counter()
    import spacy
    nlp = spacy.load('en_ner_bc5cdr_md')
    load = time.perf_counter() - t0
    nlp.max_length = max(nlp.max_length, 200000)

    def run(text):
        s = time.perf_counter()
        doc = nlp(text)
        return [dict(start=e.start_char, end=e.end_char, label=e.label_) for e in doc.ents], time.perf_counter() - s

    notes = []
    for line in open(records, encoding='utf-8'):
        if line.strip():
            r = json.loads(line)
            watch.progress = f'note {len(notes) + 1}'
            ents, sec = run(r['text'])
            notes.append(dict(filename=r.get('filename', ''), ents=ents, seconds=sec))
    trap_out = []
    for t in json.load(open(traps, encoding='utf-8')):
        watch.progress = f'trap page {len(trap_out) + 1}'
        ents, _ = run(t['text'])
        trap_out.append(dict(family=t['family'], existing=t['existing'], ents=ents))
    watch.stop()
    json.dump(dict(candidate='C', package=f'spacy {spacy.__version__} en_ner_bc5cdr_md {nlp.meta.get("version")}', load_seconds=load, peak_mb=memprobe.peak_mb(), lowest_free_mb=watch.lowest, notes=notes, traps=trap_out),
              open(out, 'w', encoding='utf-8'))
    print(f'notes {len(notes)}, traps {len(trap_out)}, load {load:.1f}s, peak {memprobe.peak_mb()} MB, lowest free {watch.lowest} MB')


if __name__ == '__main__':
    main()
