"""Phase 4 item 1, change 2: the heading scorer, on INVENTED csv files written to a temporary folder. (The owner's blind file is never read by Claude: CLAUDE.md rule 3d.)"""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import score_headings as S

INVENTED = [('Problem list', 'conditions'), ('Final diagnoses', 'conditions'), ('Diagnosis on file:', 'conditions'), ('PROCEDURES PERFORMED', 'procedures'),
            ('Procedures documented:', 'procedures'), ('Past surgical history', 'procedures'), ('Procedure consent form', 'neither'), ('Our services:', 'neither'),
            ('Discharge medications', 'neither'), ('Insurance and billing', 'neither'), ('Allergies recorded', 'neither')]


def write(tmp_path, rows, header='heading,kind'):
    p = tmp_path / 'h.csv'
    p.write_text(header + '\n' + '\n'.join(f'"{h}",{k}' for h, k in rows) + '\n', encoding='utf-8')
    return str(p)


def test_prediction_by_category_and_shape(monkeypatch):
    monkeypatch.setenv('CHANGE2_R1', '1')
    assert S.predicted('Final diagnoses') == ('conditions', 'problems')
    assert S.predicted('PROCEDURES PERFORMED') == ('procedures', 'procedures')
    assert S.predicted('Discharge medications') == ('neither', 'medications')
    assert S.predicted('Procedure consent form') == ('neither', 'no category')
    assert S.predicted('Problem list 2021')[1] == 'not a heading by shape'
    assert S.predicted('Problems in a long heading that runs on past eight words total')[1] == 'not a heading by shape'
    monkeypatch.setenv('CHANGE2_R1', '0')
    assert S.predicted('Final diagnoses') == ('neither', 'no category')


def test_counts_with_r1_off_and_on(tmp_path, monkeypatch):
    rows, bad = S.read_rows(write(tmp_path, INVENTED))
    assert (len(rows), bad) == (11, 0)
    monkeypatch.setenv('CHANGE2_R1', '0')
    off = S.score(rows)
    monkeypatch.setenv('CHANGE2_R1', '1')
    on = S.score(rows)
    right = lambda s, k: s['confusion'][(k, k)]
    assert (right(off, 'conditions'), right(on, 'conditions')) == (1, 3)         # 'Problem list' alone; with R1 'Final diagnoses' and 'Diagnosis on file:' too
    assert (right(off, 'procedures'), right(on, 'procedures')) == (1, 3)         # 'Past surgical history' alone (PROCEDURES PERFORMED needs R1)
    assert on['confusion'][('neither', 'conditions')] + on['confusion'][('neither', 'procedures')] == 0
    assert on['by_kind']['neither'] == 5


def test_a_false_open_and_a_wrong_kind_are_counted(tmp_path, monkeypatch):
    monkeypatch.setenv('CHANGE2_R1', '1')
    rows, _ = S.read_rows(write(tmp_path, [('Procedures performed', 'conditions'), ('Final diagnoses', 'neither'), ('Plan', 'neither')]))
    s = S.score(rows)
    assert s['confusion'][('conditions', 'procedures')] == 1 and s['confusion'][('neither', 'conditions')] == 1
    assert len(s['misses']) == 2


def test_bad_rows_are_skipped_and_counted_and_a_missing_column_stops(tmp_path):
    p = tmp_path / 'x.csv'
    p.write_text('heading,kind\n"Problem list",conditions\n"",neither\n"Plan",maybe\n"Plan",NEITHER\n', encoding='utf-8-sig')
    rows, bad = S.read_rows(str(p))
    assert (len(rows), bad) == (2, 2)
    p.write_text('title,kind\nx,neither\n', encoding='utf-8')
    with pytest.raises(SystemExit):
        S.read_rows(str(p))


def test_command_line_prints_counts_only_and_not_the_headings(tmp_path):
    p = write(tmp_path, INVENTED)
    out = subprocess.run([sys.executable, os.path.join(HERE, 'tools', 'ood', 'score_headings.py'), p], capture_output=True, text=True, timeout=60).stdout
    assert 'R1 off:' in out and 'R1 on:' in out and 'R1 own gain: right-kind headings +4; neither headings newly opened +0' in out
    assert 'Final diagnoses' not in out and 'Our services' not in out
    miss = write(tmp_path, [('Zebra roster', 'conditions'), ('Problem list', 'conditions')])         # one invented miss
    tool = os.path.join(HERE, 'tools', 'ood', 'score_headings.py')
    plain = subprocess.run([sys.executable, tool, miss, '--r1', 'on'], capture_output=True, text=True, timeout=60).stdout
    shown = subprocess.run([sys.executable, tool, miss, '--r1', 'on', '--show-misses'], capture_output=True, text=True, timeout=60).stdout
    assert 'Zebra roster' not in plain and "miss R1 on: true conditions, opened neither: 'Zebra roster'" in shown


def test_cause_names_the_reason_for_each_kind_of_miss(monkeypatch):
    monkeypatch.setenv('CHANGE2_R1', '1')
    assert S.cause('Final diagnoses') == 'category problems'
    assert S.cause('Zebra roster') == 'no section word of the vocabulary in it'     # a heading is read as if its colon were printed
    assert S.cause('Procedures 2021:').startswith('shape: holds a digit')
    assert S.cause('Zebra roster of the animals in the big old zoo:').startswith('shape: more than 8 words')
    assert S.cause('Quarterly notes:') == 'no section word of the vocabulary in it'
    why = S.cause('Diagnoses zebra:')
    assert why.startswith('section word "diagnoses"') and why.endswith('not qualifiers: zebra')
    monkeypatch.setenv('CHANGE2_R1', '0')
    assert 'final' in S.cause('Final diagnoses:') and 'not qualifiers' in S.cause('Final diagnoses:')
