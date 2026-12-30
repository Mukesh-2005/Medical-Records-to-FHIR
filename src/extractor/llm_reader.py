"""The LLM reader, asking and reading replies (docs/llm_reader_design.md). It returns what the model listed for a page, or why the page failed.

Off unless src/run.py is started with --llm or --llm-saved. One page is one request; the prompt, model and settings are those of both comparisons
(llm_prompt.json), so their saved replies fit. Every reply is saved as it arrives and never paid twice. No request is sent that could pass the cap.
Page text goes to an outside company: invented or synthetic records only. The key, page text and replies are never printed."""
import getpass
import hashlib
import json
import os
import re

from records import read_json, write_json

PROMPT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'llm_prompt.json')
SET = read_json(PROMPT_FILE)
MODEL = SET['model']
PROMPT_ID = hashlib.sha256(json.dumps(SET, sort_keys=True).encode('utf-8')).hexdigest()[:12]
PRICE_IN, PRICE_OUT = 2.00 / 1_000_000, 10.00 / 1_000_000        # USD per token (price list of 2026-12)
PER_PAGE = 0.0088                                                 # what a page cost on the first sealed set
CAP = 1.00
BOUNDARY = re.compile(r'(?<=[.!?;:])\s+|\n+')

UNREADABLE = "the LLM's reply could not be read"
NOT_SAVED = 'no saved reply for this page'
AT_CAP = 'not asked: the cost cap was reached'
LOST = 'an earlier request got no reply and may have been billed: delete its .pending file to ask again'


class Failed(Exception):
    """One page gives no readable reply. The message is safe to show."""


def clean_key(text):
    key = (text or '').strip().strip('"\'').strip()
    return key if key and key.isascii() and not any(c.isspace() for c in key) else None


def take_key(ask=getpass.getpass):
    """The key of this window (then taken out of the environment) or typed hidden; None when there is none."""
    key = os.environ.pop('ANTHROPIC_API_KEY', '')
    if not key.strip():
        try:
            key = ask('Paste the API key (nothing is shown) and press Enter; only Enter = no key: ')
        except (EOFError, OSError):
            key = ''
    return clean_key(key)


def key_works(api):
    """A free call that sends nothing of any page. -> None, or why not."""
    try:
        api.models.retrieve(MODEL)
    except Exception as e:
        status = getattr(e, 'status_code', None)
        return {401: 'the API did not accept the key', 403: 'the key may not use this model', 404: 'the model is no longer offered'}.get(status, f'the free check failed ({type(e).__name__})')
    return None


def chunks(text):
    """The page in pieces of at most `chunk_chars`, cut between sentences, each repeating the end of the one before."""
    size, overlap = SET['chunk_chars'], min(SET['chunk_overlap'], SET['chunk_chars'] // 4)
    if len(text) <= size:
        return [text] if text.strip() else []
    out, current, length = [], [], 0
    for sentence in (s.strip() for s in BOUNDARY.split(text) if s and s.strip()):
        if len(sentence) > size:                                   # a table row longer than a piece is cut hard
            if current:
                out.append(' '.join(current))
                current, length = [], 0
            out.extend(sentence[i:i + size] for i in range(0, len(sentence), size))
            continue
        if length + len(sentence) + 1 > size:
            out.append(' '.join(current))
            tail, kept = [], 0
            for before in reversed(current):
                if kept + len(before) + 1 > overlap:
                    break
                tail.insert(0, before)
                kept += len(before) + 1
            current, length = tail, kept
        current.append(sentence)
        length += len(sentence) + 1
    return out + ([' '.join(current)] if current else [])


def prompts(number, kind, text):
    """The requests for one page."""
    parts = chunks(f'\n--- Page {number} ---\n{text}\n'.strip())
    template = SET['report_prompt' if kind in SET['report_types'] else 'prompt']
    scope = lambda n: f'excerpt {n} of {len(parts)} from a longer document' if len(parts) > 1 else 'document'
    return [template.replace('@@SCOPE@@', scope(n)).replace('@@TEXT@@', part) for n, part in enumerate(parts, 1)]


def key_of(prompt, max_tokens):
    return hashlib.sha256(json.dumps([MODEL, max_tokens, prompt]).encode('utf-8')).hexdigest()[:20]


def _item(x):
    if isinstance(x, dict):
        return ' '.join(str(v) for v in x.values() if v is not None)
    if isinstance(x, (str, int, float)):
        return str(x)
    raise ValueError


def parse(text):
    """The five lists of a reply, or None when it is not what was asked for. A reply without facts gives five empty lists, which is not None."""
    text = re.sub(r'\s*```$', '', re.sub(r'^```(?:json)?\s*', '', text.strip())).strip()
    found = re.search(r'\{[\s\S]*\}', text)
    for body in (text, found.group() if found else ''):
        try:
            said = json.loads(body)
            break
        except ValueError:
            said = None
    if not isinstance(said, dict) or not set(SET['lists']) & set(said):
        return None
    out = {}
    for name in SET['lists']:
        items = said.get(name) or []
        if not isinstance(items, list):
            return None
        try:
            out[name] = [_item(x) for x in items]
        except ValueError:
            return None
    return out


class Reader:
    """`folder`: the saved replies. `api` None: saved replies only, nothing can be sent."""

    def __init__(self, folder, api=None, cap=CAP, say=None):
        self.folder, self.api, self.cap, self.say = folder, api, cap, say or (lambda text: None)
        self.paid = self.reused = 0
        self.down = None                                          # why nothing more is sent
        if api is not None:
            os.makedirs(folder, exist_ok=True)

    def spent(self):
        """What the replies in the folder cost; a request without a reply counts as its worst case."""
        names = os.listdir(self.folder) if os.path.isdir(self.folder) else []
        return sum(read_json(os.path.join(self.folder, n))['cost'] for n in names if n.endswith(('.json', '.pending')))

    def _ask(self, prompt, max_tokens):
        path = os.path.join(self.folder, key_of(prompt, max_tokens))
        if os.path.exists(path + '.json'):
            self.reused += 1
            try:
                saved = read_json(path + '.json')
                return next((t.strip() for t in saved['texts'] if t.strip()), '')
            except (ValueError, KeyError, TypeError, AttributeError):
                raise Failed('the saved reply is damaged') from None
        if self.api is None:
            raise Failed(NOT_SAVED)
        if os.path.exists(path + '.pending'):
            raise Failed(LOST)
        if self.down:
            raise Failed(self.down)
        worst = len(prompt) / 2.5 * PRICE_IN + max_tokens * PRICE_OUT
        if self.spent() + worst > self.cap:
            self.down = AT_CAP
            raise Failed(AT_CAP)
        write_json(path + '.pending', dict(cost=worst))
        try:
            response = self.api.messages.create(model=MODEL, max_tokens=max_tokens, messages=[dict(role='user', content=prompt)])
        except Exception as e:
            status = getattr(e, 'status_code', None)
            why = f'the service gave no reply ({type(e).__name__}{f", HTTP {status}" if status else ""})'
            if status and 400 <= status < 500:                    # refused before any work: not billed
                os.remove(path + '.pending')
            if status not in (400, 413, 422):                     # not a fault of this one page: stop sending
                self.down = 'not asked: ' + why
            raise Failed(why) from None
        used = response.usage
        texts = [b.text for b in response.content if isinstance(getattr(b, 'text', None), str)]
        write_json(path + '.json', dict(cost=used.input_tokens * PRICE_IN + used.output_tokens * PRICE_OUT, input_tokens=used.input_tokens, output_tokens=used.output_tokens,
                                        stop_reason=response.stop_reason, model=MODEL, max_tokens=max_tokens, texts=texts))
        os.remove(path + '.pending')
        self.paid += 1
        return next((t.strip() for t in texts if t.strip()), '')

    def _piece(self, prompt):
        for turn, max_tokens in enumerate(SET['max_tokens']):      # an unreadable reply is asked for once more, with the larger limit
            try:
                said = parse(self._ask(prompt, max_tokens))
            except Failed as e:
                raise Failed(UNREADABLE if turn and str(e) == NOT_SAVED else f'{UNREADABLE}; second try: {e}' if turn else str(e)) from None
            if said is not None:
                return said
        raise Failed(UNREADABLE)

    def read(self, number, kind, text):
        """-> ({list name: [what the model wrote]}, None or why the page failed). What readable pieces of a failed page gave is still returned."""
        merged, seen, why = {name: [] for name in SET['lists']}, set(), None
        for prompt in prompts(number, kind, text):
            try:
                said = self._piece(prompt)
            except Failed as e:
                why = why or str(e)
                continue
            for name, items in said.items():
                for item in items:
                    same = (name, re.sub(r'\s+', ' ', item).strip().lower())
                    if same[1] and same not in seen:
                        seen.add(same)
                        merged[name].append(item)
        return merged, why
