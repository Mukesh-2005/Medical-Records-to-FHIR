"""The scorers' --gold option (default unchanged) and the sealed re-score tool (tools/ood/sealed_rescore.py). Small made-up folders only."""
import hashlib
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools', 'ood')]
import score_facts as SF
import score_policy as SP
import sealed_rescore as SR


@pytest.fixture(autouse=True)
def default_key():
    """Every test starts and ends on the recorded key."""
    SF.GOLD, SP.GOLD = 'gold_facts.json', 'gold_facts.json'
    yield
    SF.GOLD, SP.GOLD = 'gold_facts.json', 'gold_facts.json'


def packet(tmp_path):
    folder = tmp_path / 'packet_01'
    folder.mkdir()
    json.dump({'facts': [{'name': 'old'}]}, open(folder / 'gold_facts.json', 'w'))
    json.dump({'facts': [{'name': 'new'}]}, open(folder / 'gold_facts_v2.json', 'w'))
    return str(folder)


def test_score_facts_reads_the_recorded_key_unless_told_otherwise(tmp_path):
    folder = packet(tmp_path)
    assert SF.GOLD == 'gold_facts.json'
    assert SF.gold_of(folder)['facts'][0]['name'] == 'old'
    SF.set_gold('gold_facts_v2.json')
    assert SF.gold_of(folder)['facts'][0]['name'] == 'new'


@pytest.mark.parametrize('bad', ['..\\gold_facts.json', 'sub/gold_facts.json', 'gold_facts', '/etc/passwd.txt'])
def test_the_gold_option_takes_only_a_json_file_name(bad):
    with pytest.raises(SF.Stop):
        SF.set_gold(bad)
    assert SF.GOLD == 'gold_facts.json'


def test_every_scorer_defaults_to_the_recorded_key(tmp_path, monkeypatch):
    import context_false_marks
    import score_codes
    for module in (score_codes, context_false_marks):
        source = open(module.__file__, encoding='utf-8').read()
        assert "'--gold', default=SF.GOLD" in source
    folder = tmp_path / 'dev_ood'
    p = folder / 'packets' / 'packet_01'
    p.mkdir(parents=True)
    json.dump({'pages': []}, open(p / 'answer_key.json', 'w'))
    for name, who in (('gold_facts.json', 'old'), ('gold_facts_v2.json', 'new')):
        json.dump({'facts': [{'kind': 'condition', 'name': who, 'pages': [1], 'value': None, 'unit': None, 'date': None}]}, open(p / name, 'w'))
    monkeypatch.setattr(SP.paths, 'get', lambda *parts: os.path.join(str(tmp_path), *parts))
    names = lambda rows: sorted(n for page in rows.values() for r in page for n in r['names'])
    assert names(SP.key_rows('dev', 'packet_01')[0]) == ['old']
    assert names(SP.key_rows('dev', 'packet_01', 'gold_facts_v2.json')[0]) == ['new']
    SP.GOLD = 'gold_facts_v2.json'
    assert names(SP.key_rows('dev', 'packet_01')[0]) == ['new']


def test_the_old_builder_is_kept_byte_for_byte():
    assert SR.frozen_ok()
    text = open(os.path.join(ROOT, 'tools', 'ood', 'gold_build_v1.py'), 'rb').read().replace(b'\r\n', b'\n')
    assert hashlib.sha256(text).hexdigest() == SR.FROZEN_SHA


def test_the_headline_is_read_from_the_score_table():
    table = 'all kinds       2542   53.0%\naverage of the per-kind "found" recalls: 47.8%  (7 kinds)\nprecision, all kinds (a lower bound: x): 1346/1828 = 73.6%\n'
    assert SR.headline(table) == ('53.0%', '73.6%', '1,346 of 1,828')
    assert (SR.headline(table)[0], SR.headline(table)[1]) == SR.RECORDED
    with pytest.raises(SR.Stop):
        SR.headline('nothing here')


def test_the_sealed_rescore_refuses_folders_outside_the_sealed_folder(tmp_path):
    assert not SR.under_sealed(str(tmp_path))
    assert SR.under_sealed(SR.SEALED + '\\packets')
    assert not SR.under_sealed(SR.SEALED + '_other')


def test_the_sealed_rescore_stops_when_there_are_no_packets(tmp_path, monkeypatch):
    """No packets are needed to see the order: a folder without an answer key stops before anything is built or scored."""
    with pytest.raises(SR.Stop):
        SR.rescore(str(tmp_path), str(tmp_path), str(tmp_path), str(tmp_path), None, tee=type('T', (), {'say': lambda self, t='': None})())


def test_the_rescore_tool_uses_no_seed_and_no_pipeline():
    source = open(os.path.join(ROOT, 'tools', 'ood', 'sealed_rescore.py'), encoding='utf-8').read()
    code = source.split('"""', 2)[2]
    assert 'getpass' not in code and 'run.py' not in code and 'validate' not in code.lower().replace('validator', '')
    launcher = open(os.path.join(ROOT, 'scripts', 'run_sealed_rescore.cmd')).read()
    assert 'sealed_rescore.py' in launcher and 'seed' in launcher.lower()


def test_the_key_counts_script_prints_counts_and_no_row_content(tmp_path):
    import sealed_key_counts as KC
    folder = tmp_path / 'packet_01'
    folder.mkdir()
    json.dump({}, open(folder / 'answer_key.json', 'w'))
    secret = 'SECRET NAME 1975-08-22'
    row = lambda kind, date: {'kind': kind, 'name': secret, 'value': '9', 'date': date}
    json.dump({'facts': [row('lab_result', None), row('lab_result', '2020-01-01')], 'unfound': [row('condition', None)]}, open(folder / 'gold_facts.json', 'w'))
    json.dump({'facts': [row('lab_result', '2020-01-01')], 'date_unclear': [row('vital_sign', None)], 'printed_not_in_source': [row('procedure', '2020-02-02')],
               'not_printed': [row('vital_sign', None)], 'foreign': [row('lab_result', None)]}, open(folder / 'gold_facts_v2.json', 'w'))
    n, C = KC.counts(str(tmp_path))
    assert n == 1
    assert (C['old rows', 'lab_result'], C['old rows with no date', 'lab_result'], C['old unfound', 'condition']) == (2, 1, 1)
    assert (C['new rows', 'lab_result'], C['new rows with no date', 'lab_result'], C['new unclear date', 'vital_sign'], C['new unmatched date', 'procedure']) == (1, 0, 1, 1)
    text = '\n'.join(KC.report(n, C))
    assert 'SECRET' not in text and '1975' not in text and '2020' not in text
    assert not KC.under_sealed(str(tmp_path))
