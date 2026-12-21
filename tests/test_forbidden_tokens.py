"""The forbidden-names test, public version.

`tests/forbidden_token_hashes.txt` lists salted SHA-256 hashes of names that must never appear anywhere in this repository (one hash per line, `#` starts a
comment). In this public release the list is EMPTY, on purpose: the names are not published, and a hash of a full name does not hide it from anyone who can
guess the name. The scan test therefore SKIPS with a message; the real check is a plaintext scan the author runs privately before every release.

How a hash is made (so that a list can be filled in): take a phrase of 1 to 6 words, lower-case it, keep letters and digits, join the words with single
spaces, and compute sha256 of SALT + that text. The scan reads every text file, splits it into the same kind of words, and tests every window of 1 to 6 words.
The machinery is tested below with a made-up phrase.
"""
import hashlib
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HASH_FILE = os.path.join(ROOT, 'tests', 'forbidden_token_hashes.txt')
SALT = 'fhir-forbidden-v1:'
MAX_WORDS = 6
FOLDERS = ('src', 'tools', 'tests', 'docs', 'scripts')
TEXT_EXT = {'.py', '.md', '.txt', '.json', '.csv', '.cmd', '.sql'}


def words_of(text):
    return re.findall(r'[a-z0-9]+', text.lower())


def digest(words):
    return hashlib.sha256((SALT + ' '.join(words)).encode('utf-8')).hexdigest()


def load_hashes(path=HASH_FILE):
    out = set()
    if os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            line = line.strip()
            if line and not line.startswith('#'):
                out.add(line.split()[0].lower())
    return out


def scan_text(text, hashes):
    ws = words_of(text)
    return any(digest(ws[i:i + n]) in hashes for i in range(len(ws)) for n in range(1, MAX_WORDS + 1))


def scan(root, hashes):
    """Relative paths of the files whose text (or whose name) holds a forbidden phrase."""
    bad = []
    for folder in FOLDERS:
        for base, _, names in os.walk(os.path.join(root, folder)):
            for name in names:
                path = os.path.join(base, name)
                rel = os.path.relpath(path, root).replace('\\', '/')
                if rel.endswith(('test_forbidden_tokens.py', 'forbidden_token_hashes.txt')) or '__pycache__' in rel:
                    continue
                if os.path.splitext(name)[1].lower() not in TEXT_EXT or os.path.getsize(path) > 5_000_000:
                    continue
                if scan_text(rel, hashes) or scan_text(open(path, encoding='utf-8', errors='replace').read(), hashes):
                    bad.append(rel)
    return sorted(bad)


def test_the_scan_finds_a_planted_phrase(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'a.py').write_text('x = "Jane   Q.  Example"\n', encoding='utf-8')
    (tmp_path / 'src' / 'b.py').write_text('y = "ordinary text"\n', encoding='utf-8')
    hashes = {digest(['jane', 'q', 'example'])}
    assert scan(str(tmp_path), hashes) == ['src/a.py']          # case, spacing and punctuation do not matter


def test_the_scan_is_quiet_when_nothing_matches(tmp_path):
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'a.md').write_text('nothing to see here', encoding='utf-8')
    assert scan(str(tmp_path), {digest(['jane', 'q', 'example'])}) == []


def test_the_repository_holds_no_forbidden_phrase():
    hashes = load_hashes()
    if not hashes:
        pytest.skip('no forbidden-name hashes are configured (the public release ships an empty list; the author runs a private plaintext scan)')
    assert scan(ROOT, hashes) == []
