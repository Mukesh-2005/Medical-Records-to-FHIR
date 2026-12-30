"""The steps of the second sealed set on INVENTED run files: no sealed or blind folder, no API, no validator."""
import hashlib
import json
import os
import re
import shutil
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for folder in ('tools/compare_llm', 'tools/ood', 'src', 'tests'):
    sys.path.insert(0, os.path.join(ROOT, folder))
import s3_extract
import sealed_key as K
import sealed_set2 as T
from extractor import llm_facts, llm_reader as L
from test_sealed_tools import SECRET, build

PAGES = 12
METHOD = llm_facts.METHOD


@pytest.fixture(scope='module')
def small(tmp_path_factory):
    folder = tmp_path_factory.mktemp('small') / 'set'
    facts, listed = build(folder, pages=PAGES)
    return folder, facts, listed


@pytest.fixture
def ran(small, tmp_path, monkeypatch):
    """Both runs finished: the rules list 30 labs and have 20 right, all accepted; the LLM finds 60 of the 66."""
    folder, facts, _ = small
    monkeypatch.setattr(T, 'FROZEN', str(tmp_path / 'frozen.json'))
    monkeypatch.setattr(T, 'version', lambda: 'v1')
    monkeypatch.setattr(s3_extract, 'load_names', lambda: types.SimpleNamespace(which=lambda n: set(), vaccine_first=set(), vaccine_words=set()))
    (tmp_path / 'frozen.json').write_text(json.dumps(dict(pipeline='v1', files=T.stamps())))
    fp = hashlib.sha256((folder / 'packet_01' / 'packet.pdf').read_bytes()).hexdigest()[:12]
    out = tmp_path / 'results'
    text = {p: f'{SECRET} page {p}\n' + '\n'.join(f'{r[1]} {r[2]} mg/dL' for r in facts if r[5] == p) + '\nJunkase 0.1 mg/dL' for p in range(1, PAGES + 1)}
    pages = [dict(page=p, doc_id='D1', fate='in document', text_source='text_layer', text=text[p]) for p in text]
    def one(name, value, page, method, status):
        quote = f'{name} {value} mg/dL'
        start = text[page].index(quote)
        return dict(kind='lab', value=dict(name=name, value=value, unit='mg/dL'), page=page, context='affirmed', source_text=quote, span_start=start, span_end=start + len(quote),
                    status=status, extraction_method=method, marks=[])
    rules = [one(r[1], r[2], r[5], 'row', 'accepted') for r in facts[:20]] + [one('Junkase', '0.1', 1, 'row', 'accepted')]
    llm = [one(r[1], r[2], r[5], METHOD, 'review') for r in facts[20:60]]
    done = dict(ran=True, errors=0)
    for name, found, version, more in (('ours', rules, 'v1', {}), ('combined', rules + llm, 'v1-llm', dict(llm=dict(failed_pages={})))):
        d = out / name / fp
        d.mkdir(parents=True)
        for file, data in (('facts.json', found), ('extract_pages.json', pages), ('documents.json', [dict(doc_id='D1', type='lab_report')]), ('quarantine.json', dict(pages=[], facts=[])),
                           ('identity.json', dict(verdict={str(PAGES): 'quarantined'})), ('bundle.json', {}), ('validation.json', done),
                           ('run.json', dict(fingerprint=version, failures=[], pages=PAGES, facts_rejected=0, **more))):
            (d / file).write_text(json.dumps(data), encoding='utf-8')
        (d / 'review_queue.csv').write_text('fact_id,page\n', encoding='utf-8')
    replies = out / 'combined' / 'llm_replies'
    replies.mkdir()
    for p in range(1, PAGES):
        reply = json.dumps(dict(labs=[f'{r[1]}: {r[2]} mg/dL' for r in facts[:60] if r[5] == p]))
        (replies / f'{L.key_of(L.prompts(p, "lab_report", text[p])[0], 6000)}.json').write_text(json.dumps(dict(cost=0.01, texts=[reply])))
    assert T.M.check(str(folder), str(out), lock=True)
    return folder, out, out / 'combined' / fp


def change(path, **new):
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), **new}), encoding='utf-8')


def marks(text):
    return dict(re.findall(r'^(S\d+) +(met|MISSED|NOT TESTED)', text, re.M))


def test_the_score_shows_every_mark_and_no_name(ran):
    folder, out, _ = ran
    text = T.report(str(folder), str(out))
    row = {l[:10].strip(): l.split()[-5:] for l in text.splitlines()[:8]}
    assert row['rules only'][:3] == ['66', '21', '20'] and row['COMBINED ('][:3] == ['66', '61', '60'] and row['LLM alone,'][:3] == ['66', '60', '60']
    assert marks(text) == dict({f'S{n}': 'met' for n in range(1, 11)}, S4='NOT TESTED') and 'no mark missed' in text
    assert 'by the scorer: 20 of 21 = 95.2%' in text and 'at most 1 of the 21' in text and '66 of the 66 facts (100%)' in text
    assert SECRET not in text and 'Junkase' not in text and (out / 'result.txt').exists()


def test_the_set_is_never_run_again_after_a_score(ran):
    folder, out, _ = ran
    for step in ('ours', 'combined', 'validate'):
        T.ready(str(folder), step, str(out))
    T.report(str(folder), str(out))
    for step in ('ours', 'combined'):
        with pytest.raises(K.Stop, match='never run again'):
            T.ready(str(folder), step, str(out))


def test_every_kind_of_miss_is_seen(ran):
    folder, out, d = ran
    facts = json.loads((d / 'facts.json').read_text(encoding='utf-8'))
    facts[-1]['status'] = 'accepted'
    facts[-2]['span_start'] += 1
    facts[0]['page'] = PAGES
    (d / 'facts.json').write_text(json.dumps(facts), encoding='utf-8')
    change(d / 'validation.json', errors=4)
    for f in (out / 'combined' / 'llm_replies').iterdir():
        change(f, cost=0.06)
    got = marks(T.report(str(folder), str(out)))
    assert {k for k, v in got.items() if v == 'MISSED'} == {'S5', 'S6', 'S7', 'S9', 'S10'}


def test_an_unreadable_page_is_a_result_but_an_unanswered_one_is_not(ran):
    folder, out, d = ran
    reply = next(f for f in (out / 'combined' / 'llm_replies').iterdir())
    page = next(p for p in range(1, PAGES) if L.key_of(L.prompts(p, 'lab_report', json.loads((d / 'extract_pages.json').read_text(encoding='utf-8'))[p - 1]['text'])[0], 6000) == reply.stem)
    change(reply, texts=['sorry'])
    assert marks(T.report(str(folder), str(out)))['S8'] == 'MISSED'                        # nothing says that the page failed
    (out / 'result.txt').unlink()
    change(d / 'run.json', llm=dict(failed_pages={str(page): L.UNREADABLE}), failures=[dict(stage=T.LLM_STAGE)])
    (d / 'review_queue.csv').write_text(f'fact_id,page\nFAILED PAGE,{page}\n', encoding='utf-8')
    assert marks(T.report(str(folder), str(out)))['S8'] == 'met'
    for why in (L.AT_CAP, L.LOST, 'not asked: the service gave no reply (X)', f'{L.UNREADABLE}; second try: {L.AT_CAP}'):
        change(d / 'run.json', llm=dict(failed_pages={str(page): why}))
        with pytest.raises(K.Stop, match='were not answered'):
            T.report(str(folder), str(out))


def test_nothing_is_scored_on_another_version_a_changed_key_or_an_unfinished_run(ran, small, monkeypatch):
    folder, out, d = ran
    change(d / 'run.json', fingerprint='v1')
    with pytest.raises(K.Stop, match='frozen version'):
        T.report(str(folder), str(out))
    change(d / 'run.json', fingerprint='v1-llm', failures=[dict(stage='5 build FHIR')])
    with pytest.raises(K.Stop, match='failed stage'):
        T.report(str(folder), str(out))
    change(d / 'run.json', failures=[])
    change(d / 'validation.json', ran=False)
    with pytest.raises(K.Stop, match='validate step'):
        T.report(str(folder), str(out))
    monkeypatch.setattr(T, 'version', lambda: 'v2')
    with pytest.raises(K.Stop, match='not the frozen version'):
        T.ready(str(folder), 'combined', str(out))
    monkeypatch.setattr(T, 'version', lambda: 'v1')
    change(out / 'key_locked.json', stamp='x')
    with pytest.raises(K.Stop, match='changed after'):
        T.ready(str(folder), 'combined', str(out))
    os.remove(T.FROZEN)
    with pytest.raises(K.Stop, match='not frozen yet'):
        T.ready(str(folder), 'ours', str(out))


def test_the_hand_check_line():
    assert [T.by_hand(n, 0) for n in (1, 19, 20, 24, 40)] == [0, 0, 1, 1, 2]


def test_the_names_are_never_shown_here(ran):
    folder, out, _ = ran
    with pytest.raises(K.Stop, match='your own window'):
        T.wrong(str(folder), str(out))
