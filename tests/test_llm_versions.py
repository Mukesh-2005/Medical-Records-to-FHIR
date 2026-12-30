"""The owner's free commands on an INVENTED set (the one of test_sealed_tools.py): no sealed or blind folder, no API."""
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for folder in ('tools/compare_llm', 'tools/ood', 'src', 'tests'):
    sys.path.insert(0, os.path.join(ROOT, folder))
import llm_versions as V
import sealed_errors as E
import sealed_key as K
import sealed_small as M
from test_sealed_tools import OLD, SECRET, L, Api, key, made, needs_old, ours, write      # noqa: F401 (fixtures)

PAGE = 'Problems\nFever (disorder) 03/04/2024 resolved\nHemoglobin 11.2 g/dL\nGlucose\nfasting\n5.4\nBP 128/82 mmHg\nEye exam completed\nMother: gout'


def fact(name, kind='condition', value=None, unit=None, page=1, status='review'):
    return dict(kind=kind, name=name, value=value, unit=unit, page=page, status=status, context='affirmed')


@pytest.mark.parametrize('f,case', [
    (fact('Fever'), 1), (fact('Fever (resolved)'), 1), (fact('Mother: gout'), 1), (fact('Hemoglobin', 'lab_result', '11.2', 'g/dL'), 1),
    (fact('Fasting glucose', 'lab_result', '5.4'), 2), (fact('Systolic Blood Pressure', 'vital_sign', '128'), 2), (fact('Systolic Blood Pressure', 'vital_sign', '129'), 3),
    (fact('Hemoglobin', 'lab_result', '11.3'), 3), (fact('Hemoglobin', 'lab_result', '1.2'), 3), (fact('Hemoglobin', 'lab_result', '11'), 3), (fact('Asthma'), 3),
    (fact('Eye exam', 'lab_result', 'completed'), 4), (fact('Hemoglobin', 'lab_result', 'NOT PROVIDED', 'g/dL'), 4), (fact('Hemoglobin', 'lab_result', '4', 'linked result(s)'), 4)])
def test_the_placement_ladder(f, case):
    assert V.place(f, PAGE) == case


def test_version_a_and_b_and_an_accepted_fact_with_another_number():
    hb = lambda value, status, page=1: fact('Hemoglobin', 'lab_result', value, page=page, status=status)
    rules = [hb('11.2', 'accepted'), hb('9.9', 'accepted', 2), fact('Flu vaccine', 'immunization'), fact('Rash'), fact('Cough', page=3)]
    llm = [hb('11.2', 'review'), hb('7.7', 'review', 2), fact('Fever'), fact('Asthma')]
    out, cases, moved = V.versions(rules, llm, {1: PAGE, 2: 'Hemoglobin 7.7', 3: ''}, {3})
    names = lambda facts: sorted(f'{f["name"]} {f["value"] or ""} {f["status"]}'.replace('  ', ' ') for f in facts)
    assert moved == 1 and dict(cases) == {1: 3, 3: 1}
    assert names(out['A']) == ['Cough review', 'Fever review', 'Flu vaccine review', 'Hemoglobin 11.2 accepted', 'Hemoglobin 11.2 review', 'Hemoglobin 7.7 review', 'Hemoglobin 9.9 review']
    assert set(names(out['B'])) - set(names(out['A'])) == {'Rash review'}      # page 3 failed for the LLM, so A has the rules' fact there
    assert not V.disputed(hb('11.2', 'accepted'), [hb('11.2', 'review'), hb('12.0', 'review')])


@needs_old
def test_both_commands_on_the_invented_set_cost_nothing_and_show_no_name(made, ours, capsys, monkeypatch):
    monkeypatch.setattr(L.mentions, 'Names', lambda: types.SimpleNamespace(which=lambda n: set(), vaccine_first=set(), vaccine_words=set()))
    folder, out, target = ours
    rules = json.loads((target / 'facts.json').read_text(encoding='utf-8'))
    for n, f in enumerate(rules):
        f['status'] = 'accepted' if n < 50 or 60 <= n < 65 or f['page'] == 30 else 'review'
    (target / 'facts.json').write_text(json.dumps(rules), encoding='utf-8')
    pages = [dict(page=p, doc_id='D1', fate='in document', text='\n'.join(f'{r[1]} {r[2]} mg/dL' for r in made[1] if r[5] == p)) for p in range(1, 31)]
    (target / 'extract_pages.json').write_text(json.dumps(pages), encoding='utf-8')
    (target / 'quarantine.json').write_text(json.dumps(dict(pages=[dict(page=30)])), encoding='utf-8')
    with pytest.raises(K.Stop, match='no saved replies'):
        monkeypatch.setattr(sys, 'argv', ['x', 'ab', '--set', str(folder), '--out', str(out), '--old', OLD])
        V.main()
    api = Api(json.dumps(dict(labs=[f'{r[1]}: {r[2]} mg/dL' for r in made[1][:90]] + [f'{SECRET}: 9 mg/dL'])))
    L.main(['--set', str(folder), '--old', OLD, '--out', str(out)], api=api, ask=lambda text: 'yes')
    capsys.readouterr()
    V.main()
    text = capsys.readouterr().out
    assert api.sent == 29 and SECRET not in text and made[1][0][1] not in text      # page 30 has no text here
    assert '90  name and number on one line' in text and 'facts in the key: 174' in text
    line = {l[:1]: l.split()[-4:-2] for l in text.splitlines() if l.startswith(('A: LLM', 'B: every'))}
    assert line == {'A': ['95', '90'], 'B': ['110', '90']}
    monkeypatch.setattr(sys, 'argv', ['x', 'accepted', '--set', str(folder), '--out', str(out)])
    V.main()
    text = capsys.readouterr().out
    assert '55 distinct accepted facts, 50 right = 90.9%' in text and "another patient's pages: 1" in text and '5 have a name that is in the key with another number' in text
    for name in os.listdir(out / 'replies')[:1]:
        os.remove(out / 'replies' / name)
    monkeypatch.setattr(sys, 'argv', ['x', 'ab', '--set', str(folder), '--out', str(out), '--old', OLD])
    with pytest.raises(K.Stop, match='not saved'):
        V.main()


def test_the_errors_command_shows_the_kind_and_the_field_and_no_value(tmp_path):
    folder = tmp_path / 'ours' / 'abc'
    folder.mkdir(parents=True)
    where = f'Bundle.entry[3].resource/*Condition/{SECRET}*/.onsetDateTime'
    issues = [dict(severity='error', where=where, message=f"The date value '{SECRET} 1962-13-04' does not match {SECRET} 5551234"),
              dict(severity='error', where=where.replace('[3]', '[9]'), message=f"The date value '{SECRET} 1962-13-04' does not match {SECRET} 5551234"),
              dict(severity='error', where=f'x {SECRET}', message="Constraint failed: dom-6: 'x'"), dict(severity='warning', where='x', message='x')]
    (folder / 'validation.json').write_text(json.dumps(dict(ran=True, files=dict(accepted=dict(issues=issues), review=dict(issues=[])))), encoding='utf-8')
    found = E.errors(str(tmp_path))
    text = str(found)
    assert SECRET not in text and '1962' not in text and '555' not in text
    assert found['accepted', 'Condition.onsetDateTime', 'The date value <value like a 9-9-9> does not match ... 9'] == 2
    assert any('dom-6' in k[2] and k[1] == '(field not shown)' for k in found)


def test_a_small_set_blocks_only_on_mistakes_pages_and_facts(key, capsys):
    folder, facts, listed = key
    small = [r[:3] + ['no', 'no', 'no'] for r in listed]
    write(folder, facts[:70], small)
    assert not K.check(str(folder)) and M.check(str(folder)) and K.NEEDS['pages'] == 30
    out = capsys.readouterr().out
    assert out.count('NOTE, not a mistake') == 3 and 'FORMAT OK' in out
    write(folder, facts[:59], small)
    assert not M.check(str(folder)) and '1 more to go' in capsys.readouterr().out
    write(folder, [['x'] + facts[0][1:]] + facts[1:70], small)
    assert not M.check(str(folder)) and 'column kind' in capsys.readouterr().out


def test_the_agreement_exception_needs_the_same_page_name_and_number():
    hb = lambda value, page=1, **more: dict(fact('Hemoglobin', 'lab_result', value, page=page), **more)
    placed = [hb('11.2'), fact('Fever'), fact('Pulse', 'vital_sign', '80')]
    assert V.agrees(hb('11.20'), placed) and V.agrees(fact('fever'), placed) and V.agrees(fact('Pulse', 'lab_result', '80'), placed)
    assert not V.agrees(hb('11.3'), placed) and not V.agrees(hb('11.2', page=2), placed) and not V.agrees(fact('Cough'), placed)
    assert not V.agrees(hb('11.2', context='negated'), placed) and not V.agrees(hb(None), placed) and not V.agrees(fact('Fever', 'procedure'), placed)
    gold = [dict(kind='lab_result', name='Hemoglobin', value='11.2', page=1, context='affirmed', marks=[]), dict(kind='condition', name='Fever', value=None, page=1, context='affirmed', marks=[])]
    part = dict(gold=gold, pages={}, placed=placed, rules=[hb('11.2', status='accepted'), hb('9.9', status='accepted'), fact('Fever')])
    text = '\n'.join(V.agree_lines([part]))
    assert 'would be accepted: 1 distinct accepted facts, 1 right' in text and 'would be accepted: 2 distinct accepted facts, 2 right' in text
    assert '\n'.join(V.agree_lines([dict(part, placed=[])])).count('NOT SHOWN') == 2


def test_the_wrong_facts_are_shown_on_the_owners_own_screen_only(made, ours, capsys, monkeypatch):
    folder, out, target = ours
    rules = json.loads((target / 'facts.json').read_text(encoding='utf-8'))
    for n, f in enumerate(rules):
        f['status'] = 'accepted' if n < 50 or 60 <= n < 65 or f['page'] == 30 else 'review'
    (target / 'facts.json').write_text(json.dumps(rules), encoding='utf-8')
    (target / 'extract_pages.json').write_text(json.dumps([dict(page=p, text='x') for p in range(1, 31)]), encoding='utf-8')
    monkeypatch.setattr(sys, 'argv', ['x', 'wrong', '--set', str(folder), '--out', str(out)])
    with pytest.raises(K.Stop, match='your own window'):
        V.main()
    monkeypatch.setattr(sys.stdout, 'isatty', lambda: True, raising=False)
    monkeypatch.setenv('CLAUDECODE', '1')
    assert not V.on_own_screen()
    monkeypatch.delenv('CLAUDECODE')
    monkeypatch.delenv('CLAUDE_CODE_ENTRYPOINT', raising=False)
    capsys.readouterr()
    V.main()
    text = capsys.readouterr().out
    assert text.startswith('5 accepted facts are not right') and text.count('the key has: the same name with') == 5 and '\n5. page ' in text and '\n6. ' not in text
