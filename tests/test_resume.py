"""--resume skips only a packet whose last run ended cleanly with the same version."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import pytest

import run
from records import write_json


def packet(folder, **record):
    os.makedirs(folder, exist_ok=True)
    for name in run.OUTPUTS:
        if name != 'validation.json':
            open(os.path.join(folder, name), 'w', encoding='utf-8').close()
    write_json(os.path.join(folder, 'run.json'), dict(dict(packet_id='p', fingerprint='v1', failures=[], bundle=True), **record))
    return str(folder)


def test_only_a_clean_run_of_this_version_is_skipped(tmp_path):
    assert run.finished(packet(tmp_path / 'a'), 'v1')
    assert run.finished(packet(tmp_path / 'a'), 'v2') is None                                  # other code, tables or model
    assert run.finished(packet(tmp_path / 'b', failures=[dict(stage='4')]), 'v1') is None
    assert run.finished(packet(tmp_path / 'c', bundle=False), 'v1') is None
    os.remove(os.path.join(packet(tmp_path / 'd'), 'facts.json'))
    assert run.finished(str(tmp_path / 'd'), 'v1') is None
    half = packet(tmp_path / 'e')
    with open(os.path.join(half, 'run.json'), 'w', encoding='utf-8') as f:
        f.write(json.dumps(dict(packet_id='p', fingerprint='v1'))[:12])                        # cut off while being written
    assert run.finished(half, 'v1') is None
    assert run.finished(str(tmp_path / 'nothing'), 'v1') is None


def test_the_version_changes_with_the_code_and_not_between_two_calls():
    assert run.fingerprint() == run.fingerprint() and len(run.fingerprint()) == 16


def test_a_written_file_replaces_the_old_one_whole(tmp_path):
    path = str(tmp_path / 'x.json')
    write_json(path, [1])
    write_json(path, [2])
    assert json.load(open(path, encoding='utf-8')) == [2] and not os.path.exists(path + '.part')


def test_resume_runs_only_what_is_unfinished_and_validates_everything_once(tmp_path, monkeypatch, capsys):
    """main() end to end, with the pipeline, the model and the validator replaced by stand-ins."""
    import types

    import fhir_check
    inputs, out = tmp_path / 'in', tmp_path / 'out'
    for n in (1, 2):
        os.makedirs(inputs / f'packet_{n}')
        (inputs / f'packet_{n}' / 'packet.pdf').write_bytes(b'made up %d' % n)
    ran = []

    def fake_packet(pdf, out_dir, model, info, llm=None):
        ran.append(os.path.basename(os.path.dirname(pdf)))
        record = dict(packet_id=run.packet_id_of(pdf), pages=1, documents=1, blank=0, dropped=0, review_queue=0, readers_failed=0, seconds=0, **info)
        packet(os.path.join(out_dir, record['packet_id']), **record)
        return dict(record, failures=[], bundle=True)

    validated = []
    monkeypatch.setitem(sys.modules, 'pipeline', types.SimpleNamespace(load_model=lambda name: dict(built='now')))
    monkeypatch.setattr(run, 'run_packet', fake_packet)
    monkeypatch.setattr(fhir_check, 'validate', lambda bundles, work: validated.append(len(bundles)) or {
        p: dict(ran=True, valid=True, errors=0, warnings=0, information=0, issues=[]) for p in bundles})
    for name in ('TMP', 'TEMP', 'TMPDIR'):
        monkeypatch.setenv(name, str(tmp_path))
    call = lambda *args: monkeypatch.setattr(sys, 'argv', ['run.py', *args]) or run.main()

    assert call(str(inputs), '--out', str(out), '--resume', '--no-validate') == 0 and ran == ['packet_1', 'packet_2'] and not validated
    second = str(out / run.packet_id_of(str(inputs / 'packet_2' / 'packet.pdf')))
    os.remove(os.path.join(second, 'run.json'))                                      # as if the run had stopped during packet 2
    open(os.path.join(second, 'ocr_pages.json'), 'w').write('{"pag')                  # with its OCR cache half written
    assert call(str(inputs), '--out', str(out), '--resume', '--no-validate') == 0 and ran == ['packet_1', 'packet_2', 'packet_2']
    assert not os.path.exists(os.path.join(second, 'ocr_pages.json'))
    assert call('--validate-only', str(out)) == 0 and validated == [4]                          # two bundles per packet
    assert 'already finished with this version, skipped' in capsys.readouterr().out


def test_two_runs_of_one_packet_are_never_validated_together(tmp_path):
    for name in ('ours', 'combined'):
        (tmp_path / name / 'abc').mkdir(parents=True)
        (tmp_path / name / 'abc' / 'run.json').write_text(json.dumps(dict(packet_id='abc')), encoding='utf-8')
    with pytest.raises(run.Refused, match='one after the other'):
        run.validate_only([str(tmp_path / 'ours'), str(tmp_path / 'combined')])
