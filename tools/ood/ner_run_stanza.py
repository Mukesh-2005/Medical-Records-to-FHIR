"""Free-sentence comparison, candidate B: Stanza clinical NER (package mimic, ner i2b2). Runs in the environment data/envs\\ner_compare, NOT the project's .venv. Writes offsets and labels only (no text).

    data/envs\\ner_compare\\Scripts\\python.exe tools/ood/ner_run_stanza.py <records.jsonl> <traps.json> <out.json> [--offline]

Per note: the entities (start, end, label) and the seconds the pipeline took (model loading apart). The peak working set of the process and the lowest free memory of the machine are recorded; the run stops itself
when the machine's free memory falls under 400 MB. Stanza never downloads here (download_method=None, the models are in MODEL_DIR); to prove the offline run, start it with the proxy variables pointing at a closed port."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import memprobe

MODEL_DIR = r'data/envs\ner_compare\stanza_resources'


def main():
    records, traps, out = sys.argv[1:4]
    watch = memprobe.Watch(int(os.environ.get('NER_STOP_FLOOR_MB', '400')), stop_report=out + '.stopped.txt').start()
    t0 = time.perf_counter()
    import stanza
    nlp = stanza.Pipeline('en', package='mimic', processors={'tokenize': 'mimic', 'ner': 'i2b2'}, model_dir=MODEL_DIR, download_method=None, use_gpu=False, verbose=False)      # tokenizer and NER only
    load = time.perf_counter() - t0

    def run(text):
        s = time.perf_counter()
        doc = nlp(text)
        return [dict(start=e.start_char, end=e.end_char, label=e.type) for e in doc.entities], time.perf_counter() - s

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
        ents, sec = run(t['text'])
        trap_out.append(dict(family=t['family'], existing=t['existing'], ents=ents))
    watch.stop()
    json.dump(dict(candidate='B', package=f'stanza {stanza.__version__} mimic / ner i2b2', load_seconds=load, peak_mb=memprobe.peak_mb(), lowest_free_mb=watch.lowest, notes=notes, traps=trap_out),
              open(out, 'w', encoding='utf-8'))
    print(f'notes {len(notes)}, traps {len(trap_out)}, load {load:.1f}s, peak {memprobe.peak_mb()} MB, lowest free {watch.lowest} MB')


if __name__ == '__main__':
    main()
