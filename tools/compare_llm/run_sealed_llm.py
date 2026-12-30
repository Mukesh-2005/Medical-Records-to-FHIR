"""The LLM side of the sealed comparison: the same old Stage 3 prompt, model and settings as the first comparison (run_old_stage3.py), on the
page text OUR pipeline saved for the set, for ALL pages with text. THE PAID RUN: the OWNER runs it; Claude never does on a sealed set.

    python tools/compare_llm/run_sealed_llm.py --set <folder> --old <old project folder> [--dry-run] [--mock <invented replies.json>]

It shows the estimated cost, checks the key with a free call, and asks for "yes" before the first paid request. It stops by itself before
$1.00. Every reply is saved as it arrives, so a second start never pays for it again. The key is typed hidden (or taken from
ANTHROPIC_API_KEY), spaces around it are removed, and it is never printed or saved. Counts only: no page text and no reply is printed."""
import argparse
import getpass
import hashlib
import json
import os
import shutil
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'src')]
import paths
import run_old_stage3 as C
from extractor import mentions
from records import inside

CAP = 1.00
MODEL = 'claude-sonnet-5'                                       # the model named in the old file; checked again at every request
OLD_FILE = '5a5053272304eeefb6857ad9d56270b68dd536ae2621a0098cdfc6bede76cbc8'     # sha256 of the old Stage 3 file of the first comparison
RUN_50 = '3fea5513db81814f'                                     # version fingerprint of run 50, the pipeline of the sealed test
FIRST_RUN_OUTPUT = 403                                          # tokens written per page in the first comparison


class Stop(Exception):
    """An error whose message is safe to print."""


def clean_key(text):
    key = (text or '').strip().strip('"\'').strip()
    if not key:
        raise Stop('no API key was given')
    if not key.isascii() or any(c.isspace() for c in key):
        raise Stop('the API key has a space or a strange character inside it: copy it again')
    return key


def take_key():
    """From this window's ANTHROPIC_API_KEY (then taken out of the environment), else typed hidden."""
    return clean_key(os.environ.pop('ANTHROPIC_API_KEY', '').strip() or getpass.getpass('Paste the API key (nothing is shown) and press Enter: '))


def check_key(api):
    """A free call: asks the API about the model. Costs nothing and sends nothing of the set."""
    try:
        api.models.retrieve(MODEL)
    except Exception as e:
        status = getattr(e, 'status_code', None)
        why = {401: 'the API did not accept the key', 403: 'the key may not use this model', 404: 'the model of the first comparison is no longer offered'}
        raise Stop(f'{why.get(status, "the free check of the key failed (" + type(e).__name__ + ")")}. Nothing was paid.') from None


class OneModel(C.Store):
    def create(self, model, max_tokens, messages):
        if model != MODEL:
            raise C.Halt('the old file asked for another model than the first comparison')
        return super().create(model=model, max_tokens=max_tokens, messages=messages)


def load_old(folder):
    path = os.path.join(folder, 'stage3_entity_extraction.py')
    if not os.path.isfile(path):
        raise Stop('the old project was not found')
    with open(path, 'rb') as f:
        if hashlib.sha256(f.read()).hexdigest() != OLD_FILE:
            raise Stop('the old Stage 3 file is not the one of the first comparison, so the prompt could differ')
    before = os.environ.get('ANTHROPIC_API_KEY')
    os.environ['ANTHROPIC_API_KEY'] = 'not-set'                  # the old file makes a client when it is loaded; it never gets the real key
    try:
        old = C.load_old(folder)
    finally:
        os.environ.pop('ANTHROPIC_API_KEY')
        if before is not None:
            os.environ['ANTHROPIC_API_KEY'] = before
    old.print = lambda *a, **k: None                             # its messages can hold the start of a reply
    return old


def saved_pages(set_folder, ours):
    """-> [(packet number, fingerprint, the page records our pipeline read, [(page, document type, text)])]. ALL pages with text are sent."""
    out = []
    folders = sorted(d.path for d in os.scandir(set_folder) if d.is_dir() and os.path.isfile(os.path.join(d.path, 'packet.pdf')))
    if not folders:
        raise Stop('no packet.pdf was found in the set')
    for n, folder in enumerate(folders, 1):
        with open(os.path.join(folder, 'packet.pdf'), 'rb') as f:
            fingerprint = hashlib.sha256(f.read()).hexdigest()[:12]
        run = os.path.join(ours, fingerprint)
        if not os.path.isfile(os.path.join(run, 'run.json')):
            raise Stop(f'our pipeline has not finished packet {n}: run it first')
        load = lambda name: json.load(open(os.path.join(run, name), encoding='utf-8'))
        record, pages = load('run.json'), load('extract_pages.json')
        if record['fingerprint'] != RUN_50:
            raise Stop(f'packet {n} was not run with the pipeline version of run 50')
        if record['failures'] or len(pages) != record['pages']:
            raise Stop(f'our run of packet {n} has a failed stage or missing pages')
        out.append((n, fingerprint, pages, C.pages_to_send(pages, set(), load('documents.json'))))
    return out


def costs(old, packets):
    calls = chars = 0
    for _, _, _, send in packets:
        c, k, _ = C.estimate(old, send)
        calls, chars = calls + c, chars + k
    price = lambda per_token, out: chars / per_token * C.PRICE_IN + calls * out * C.PRICE_OUT
    return calls, dict(expected=price(C.CHARS_PER_TOKEN['expected'], FIRST_RUN_OUTPUT), careful=price(C.CHARS_PER_TOKEN['high'], C.OUTPUT_PER_CALL['expected']))


def extract(old, packets, names, store, out):
    facts, failed = {}, 0
    for n, fingerprint, pages, send in packets:
        facts[fingerprint] = []
        for number, kind, raw in send:
            store.unit = f'packet {n} page {number}'
            try:
                entities, _, bad = old.extract_entities(raw, kind)
                found = C.facts_of(old, number, raw, entities, names)
                facts[fingerprint] += [dict(f, read_on=number) for f in found]      # the page it was read from, also when its words are not found there
            except Exception:                                    # a reply of a shape the old code cannot read: the page gives no fact
                bad = 1
            failed += bool(bad)
    for n, fingerprint, pages, _ in packets:
        target = os.path.join(out, 'llm', fingerprint)
        os.makedirs(target, exist_ok=True)
        for i, f in enumerate(facts[fingerprint], 1):
            f['fact_id'] = f'llm-{i:05d}'
        for name, data in (('facts.json', facts[fingerprint]), ('run.json', dict(facts_rejected=0)), ('extract_pages.json', pages)):
            with open(os.path.join(target, name), 'w', encoding='utf-8') as f:
                json.dump(data, f)
    return failed


def main(argv=None, api=None, ask=input):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--set', required=True)
    ap.add_argument('--out')
    ap.add_argument('--old', required=True)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--mock')
    a = ap.parse_args(argv)
    folder = os.path.abspath(a.set)
    out = os.path.abspath(a.out or folder + '_results')
    sealed = paths.get('sealed_test')
    if inside(folder, sealed) and (not inside(out, sealed) or a.mock):
        raise Stop('a sealed set keeps its results under the sealed folder and is never run with invented replies')
    if inside(out, ROOT):
        raise Stop('the results must be outside the repository')
    old = load_old(a.old)
    packets = saved_pages(folder, os.path.join(out, 'ours'))
    names = mentions.Names() if os.path.exists(mentions.DEFAULT_LISTS) else None
    if names is None:
        raise Stop('the name lists were not found')
    calls, cost = costs(old, packets)
    print(f'packets {len(packets)}, pages {sum(len(p) for _, _, p, _ in packets)}, pages with text to send {sum(len(s) for *_, s in packets)}, requests {calls}')
    print(f'ESTIMATED COST: about ${cost["expected"]:.2f}; if the replies are long ${cost["careful"]:.2f}. It stops by itself before ${CAP:.2f}.')
    if cost['expected'] > CAP:
        raise Stop('the estimate is over the cap, so the run could not finish. Nothing was paid.')
    if cost['careful'] > CAP:
        print('   With long replies this set could reach the cap before it finishes; then nothing can be scored.')
    if a.dry_run:
        return
    replies = os.path.join(out, 'replies')
    if a.mock:
        with open(a.mock, encoding='utf-8') as f:
            api = C.Mock(json.load(f))
    else:
        if api is None:
            from anthropic import Anthropic
            api = Anthropic(api_key=take_key(), max_retries=0)
        check_key(api)
        print('The key works (checked with a free call).')
        already = C.Store(replies, cap=CAP).spent()
        print(f'Already spent on this set: ${already:.2f}. Saved replies are used again and not paid again.')
        if ask('Start the paid run? Type yes and press Enter: ').strip().lower() != 'yes':
            print('Not started. Nothing was paid.')
            return
    store = OneModel(replies, api, cap=CAP)
    old.client = store
    done = os.path.join(out, 'llm_done.json')
    if os.path.exists(done):
        os.remove(done)
    shutil.rmtree(os.path.join(out, 'llm'), ignore_errors=True)   # rebuilt from the saved replies
    try:
        failed = extract(old, packets, names, store, out)
    except C.Halt as e:
        raise Stop(f'{e}\nSpent ${store.spent():.3f}. The saved replies are kept; start the same command again to go on. Nothing can be scored yet.') from None
    finally:
        store.write_usage(os.path.join(out, 'tokens.csv'))
    with open(done, 'w', encoding='utf-8') as f:
        json.dump(dict(model=MODEL, failed_pages=failed, cost=store.spent(), mock=bool(a.mock)), f)
    print(f'\nLLM FINISHED: paid requests {store.calls}, saved replies used {store.reused}, pages whose reply could not be read {failed}, spent in all ${store.spent():.3f}'
          + (' (MOCK: not real money)' if a.mock else ''))


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        sys.exit(f'STOPPED: {e}')
    except KeyboardInterrupt:
        sys.exit('STOPPED by you. The saved replies are kept.')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set or the key is printed)')
