"""Phase 4 item 1, change 1: tools/ood/build_accepted_p4.py matches facts by what they are (kind, page, span), not by id. Invented run folders only."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(HERE, 'tools', 'ood', 'build_accepted_p4.py')


def fact(i, kind, page, a, b, status, marks=()):
    return dict(fact_id=f'p-{i:05d}', kind=kind, page=page, span_start=a, span_end=b, status=status, marks=list(marks))


def write(folder, facts):
    os.makedirs(folder)
    for name, data in (('facts.json', facts), ('quarantine.json', dict(pages=[], facts=[])), ('identity.json', dict(verdict={})), ('run.json', {})):
        json.dump(data, open(os.path.join(folder, name), 'w'))


def test_ids_may_shift_and_nothing_is_newly_accepted(tmp_path):
    old, new = str(tmp_path / 'old'), str(tmp_path / 'new')
    write(os.path.join(old, 'dev', 'a'), [fact(1, 'lab_result', 1, 0, 5, 'accepted'), fact(2, 'condition', 1, 10, 20, 'review')])
    write(os.path.join(new, 'dev', 'a'), [fact(1, 'lab_result', 1, 0, 5, 'accepted'), fact(2, 'condition', 1, 6, 9, 'review', ['observation_finding']), fact(3, 'condition', 1, 10, 20, 'review')])
    out = subprocess.run([sys.executable, TOOL, old, new, '--set', 'dev'], capture_output=True, text=True).stdout
    assert 'accepted before 1; accepted after 1' in out.replace('accepted after 1; accepted before 1', 'accepted before 1; accepted after 1') or ('accepted after 1' in out and 'accepted before 1' in out)
    assert 'accepted before, not accepted after 0' in out and 'newly accepted' not in out
    assert 'new fact condition 1' in out and 'new facts marked observation_finding 1' in out
