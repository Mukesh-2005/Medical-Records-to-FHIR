"""The sealed-set tools on an INVENTED set: no sealed or blind folder is opened, no API is called."""
import csv
import glob
import hashlib
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for folder in ('tools/compare_llm', 'tools/ood', 'src'):
    sys.path.insert(0, os.path.join(ROOT, folder))
import paths
import run_sealed_llm as L
import sealed_compare as S
import sealed_key as K

OLD = os.path.join(os.path.expanduser('~'), 'Downloads', 'project-3-fhir-pipeline-main')
needs_old = pytest.mark.skipif(not os.path.isfile(os.path.join(OLD, 'stage3_entity_extraction.py')), reason='the old project is not on this machine')
SECRET = 'Zorbinium'                                             # an invented name that no output may show
SYL = ['bal', 'cor', 'dun', 'fep', 'gim', 'hol']


def lab(n):
    return f'{SYL[n % 6]}{SYL[n // 6 % 6]}{SYL[n // 36 % 6]}ase'.capitalize()


def build(folder, pages=30, per_page=6):
    """One packet: page n holds per_page labs; the last page is another patient's."""
    import pymupdf
    parts = folder / 'packet_01' / 'parts'
    parts.mkdir(parents=True)
    facts, listed, n = [], [], 0
    for p in range(1, pages + 1):
        lines = ['Patient: Ada Quillon', f'{SECRET} test report']
        for _ in range(per_page):
            lines.append(f'{lab(n)} {n + 1}.5 mg/dL')
            if p < pages:
                facts.append(['lab', lab(n), f'{n + 1}.5', 'mg/dL', '2026-03-15', p, '', ''])
            n += 1
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), '\n'.join(lines))
            doc.save(parts / f'{p:02d}_x{"_scan" if p in (2, 3) else ""}.pdf')
        listed.append([p, f'type {p % 4}', 'other' if p == pages else 'own', *(['yes' if p in (2, 3) else 'no'] * 3)])
    write(folder, facts, listed)
    K.join(str(folder))
    return facts, listed


def write(folder, facts, listed):
    for name, head, rows in (('facts.csv', K.FACT_COLUMNS, facts), ('pages.csv', K.PAGE_COLUMNS, listed)):
        with open(folder / 'packet_01' / name, 'w', encoding='utf-8-sig', newline='') as f:
            csv.writer(f).writerows([head] + rows)


@pytest.fixture(scope='module')
def made(tmp_path_factory):
    folder = tmp_path_factory.mktemp('sealed_like') / 'set'
    folder.mkdir()
    return folder, *build(folder)


@pytest.fixture
def key(made):
    folder, facts, listed = made
    facts, listed = [list(r) for r in facts], [list(r) for r in listed]
    yield folder, facts, listed
    write(made[0], made[1], made[2])


def test_a_good_key_passes_and_scan_parts_have_no_text_layer(made, capsys):
    import pymupdf
    assert K.check(str(made[0])) and 'FORMAT OK' in capsys.readouterr().out
    with pymupdf.open(made[0] / 'packet_01' / 'packet.pdf') as doc:
        assert len(doc) == 30 and not doc[1].get_text().strip() and SECRET in doc[0].get_text()


@pytest.mark.parametrize('row,column,value,kind_of_mistake', [
    (0, 0, 'laboratory', 'column kind'), (0, 1, '', 'column name'), (0, 2, '', 'column value'), (0, 2, SECRET + ' 4 mg', 'one number alone'),
    (0, 2, '4-May', 'one number alone'), (0, 4, SECRET, 'column date'), (0, 5, '31', 'column page'), (0, 5, '30', 'another patient'), (0, 5, '²', 'column page')])
def test_a_mistake_names_the_row_and_column_and_never_the_contents(key, capsys, row, column, value, kind_of_mistake):
    folder, facts, listed = key
    facts[row][column] = value
    facts[row][6] = SECRET
    write(folder, facts, listed)
    assert not K.check(str(folder))
    out = capsys.readouterr().out
    assert kind_of_mistake in out and 'facts.csv row 2' in out and SECRET not in out and facts[1][1] not in out


def test_two_rows_for_a_blood_pressure_words_as_a_result_and_a_strength_in_a_name(key, capsys):
    folder, facts, listed = key
    facts += [['vital', 'Systolic Blood Pressure', '128', 'mmHg', '', 1, '', ''], ['lab', 'Culture', 'no growth', '', '', 1, '', ''],
              ['medication', 'Dunfepine 20 mg tablet', '', '', 'Mar 15, 2026', 1, 'Dunfep; Fepine', '']]
    write(folder, facts, listed)
    assert K.check(str(folder))
    facts += [['vital', 'Blood pressure', '128/82', 'mmHg', '', 1, '', ''], ['medication', '20 mg', '', '', '', 1, '', '']]
    write(folder, facts, listed)
    assert not K.check(str(folder)) and '2 format mistakes' in capsys.readouterr().out


def test_missing_things_and_bad_page_rows_are_reported(key, capsys):
    folder, facts, listed = key
    write(folder, facts[:100], [r[:3] + ['no', 'no', 'no'] for r in listed])
    assert not K.check(str(folder))
    out = capsys.readouterr().out
    assert '150 distinct facts; 50 more to go' in out and '2 scanned pages' in out and '0 format mistakes, 4 things' in out
    write(folder, facts, listed[:-1] + [listed[0]])
    assert not K.check(str(folder))
    out = capsys.readouterr().out
    assert 'already in an earlier row' in out and '1 pages of packet.pdf have no row' in out
    (folder / 'packet_01' / 'facts.csv').write_text('kind;name\n', encoding='utf-8')
    assert not K.check(str(folder)) and 'row 1 must be exactly' in capsys.readouterr().out


def test_a_sealed_set_keeps_its_results_under_the_sealed_folder():
    sealed = paths.get('sealed_test')                            # only the names are compared; nothing is opened
    assert K.results_folder(os.path.join(sealed, 'x')) == os.path.abspath(os.path.join(sealed, 'x_results'))
    for args in ((sealed,), (os.path.join(sealed, 'x'), paths.get('runs', 'x')), (os.path.join(ROOT, 'x'),)):
        with pytest.raises(K.Stop):
            K.results_folder(*args)
    with pytest.raises(L.Stop, match='invented replies'):
        L.main(['--set', os.path.join(sealed, 'x'), '--old', OLD, '--mock', 'none.json'])


def test_the_rule_both_ways_and_at_its_edges():
    for ours, llm, want in (((50, 70), (40, 75), 'OUR'), ((50, 69.9), (40, 75), 'NO CLEAR'), ((49.9, 75), (40, 75), 'NO CLEAR'), ((40, 85), (45, 75), 'OUR'),
                            ((39.9, 85), (45, 75), 'NO CLEAR'), ((40, 75), (50, 70), 'THE LLM'), ((50, 60), (50, 70), 'THE LLM'), ((30, 90), (60, 50), 'NO CLEAR')):
        assert S.verdict(ours, llm).startswith(want), (ours, llm)
    rule, _ = S.rule_text()
    assert 'at least 10 points more' in rule and 'at most 5 points lower' in rule and 'at least 10 points higher' in rule and 'at most 5 points less' in rule


def test_the_key_is_cleaned_and_a_bad_one_is_refused_without_showing_it(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', '  "sk-invented-1" \t')
    assert L.take_key() == 'sk-invented-1' and 'ANTHROPIC_API_KEY' not in os.environ
    monkeypatch.setattr(L.getpass, 'getpass', lambda text: ' sk-invented-2\n')
    assert L.take_key() == 'sk-invented-2'
    for bad in ('', '   ', 'sk invented'):
        with pytest.raises(L.Stop) as e:
            L.clean_key(bad)
        assert 'invented' not in str(e.value)


class Api:
    """The API's shape with invented replies; counts what is sent."""

    def __init__(self, reply, check_error=None, stop_after=None):
        self.messages, self.models, self.sent, self.checked = self, self, 0, 0
        self.reply, self.check_error, self.stop_after, self.texts = reply, check_error, stop_after, []

    def retrieve(self, model):
        self.checked += 1
        if self.check_error:
            raise self.check_error

    def create(self, model, max_tokens, messages):
        assert (model, max_tokens) == ('claude-sonnet-5', 6000)
        if self.stop_after is not None and self.sent >= self.stop_after:
            error = RuntimeError(SECRET)
            error.status_code = 429
            raise error
        self.sent += 1
        self.texts.append(messages[0]['content'])
        return types.SimpleNamespace(content=[types.SimpleNamespace(text=self.reply)], stop_reason='end_turn', usage=types.SimpleNamespace(input_tokens=1000, output_tokens=100))


@pytest.fixture
def ours(made, tmp_path):
    """Our side of the set, as if run 50's version had read it: the first 60 labs right, 20 wrong ones."""
    folder, facts, _ = made
    with open(folder / 'packet_01' / 'packet.pdf', 'rb') as f:
        fp = hashlib.sha256(f.read()).hexdigest()[:12]
    target = tmp_path / 'ours' / fp
    target.mkdir(parents=True)
    pages = [dict(page=p, doc_id='D1', fate='in document', text=f'{SECRET} page {p}') for p in range(1, 31)]
    found = [dict(kind='lab', value=dict(name=r[1], value=r[2] if n < 60 else '0.1', unit=r[3]), page=r[5], context='negated' if n == 79 else 'affirmed',
                  source_text='x') for n, r in enumerate(facts[:80])]
    found.append(dict(kind='condition', value=dict(name='Asthma'), page=30, context='affirmed', source_text='x', status='accepted'))
    for name, data in (('extract_pages.json', pages), ('documents.json', [dict(doc_id='D1', type='lab_report')]), ('facts.json', found),
                       ('run.json', dict(fingerprint=L.RUN_50, failures=[], pages=30, facts_rejected=0))):
        (target / name).write_text(json.dumps(data), encoding='utf-8')
    return folder, tmp_path, target


@needs_old
def test_all_pages_are_sent_a_stop_never_pays_twice_and_nothing_private_is_shown(made, ours, capsys, monkeypatch):
    monkeypatch.setattr(L.mentions, 'Names', lambda: types.SimpleNamespace(which=lambda n: set(), vaccine_first=set(), vaccine_words=set()))
    folder, out, target = ours
    args = ['--set', str(folder), '--old', OLD, '--out', str(out)]
    reply = json.dumps(dict(labs=[f'{r[1]}: {r[2]} mg/dL' for r in made[1][:90]] + [f'{SECRET}: 9 mg/dL']))
    api = Api(reply)
    L.main(args, api=api, ask=lambda text: 'no')
    assert api.checked == 1 and api.sent == 0
    with pytest.raises(L.Stop, match='did not accept the key'):
        error = RuntimeError(SECRET)
        error.status_code = 401
        L.main(args, api=Api(reply, check_error=error), ask=lambda text: 'yes')
    first = Api(reply, stop_after=10)
    with pytest.raises(L.Stop, match='saved replies are kept'):
        L.main(args, api=first, ask=lambda text: 'yes')
    with pytest.raises(K.Stop, match='has not finished'):
        S.report(str(folder), str(out))
    second = Api(reply)
    L.main(args, api=second, ask=lambda text: ' YES ')
    assert (first.sent, second.sent) == (10, 20) and any('page 30' in t for t in second.texts)      # the other patient's page is sent too
    text = S.report(str(folder), str(out))
    shown = capsys.readouterr()
    assert SECRET not in text + shown.out + shown.err and 'ESTIMATED COST' in shown.out and 'running total' in shown.out
    assert 'NOT KNOWN (never locked)' in text and 'RESULT BY THE RULE: THE LLM IS BETTER' in text and 'at least 10 points more' in text
    line = {l.split('  ')[0].strip(): l.split()[-5:] for l in reversed(text.splitlines()) if l.startswith(('our pipeline ', 'LLM  '))}
    assert line['our pipeline'][:3] == ['174', '80', '60'] and line['LLM'][:3] == ['174', '91', '90']
    assert 'our pipeline: 1 listed, 1 of them accepted' in text and 'LLM: 91 listed' in text and 'NOT DECIDING: the old scoring' in text
    old = text[text.index('old scoring, everything counted'):].splitlines()
    assert old[1].split()[2:5] == ['174', '81', '60'] and old[2].split()[1:4] == ['174', '91', '90']
    assert not any('sk-' in open(p, encoding='utf-8').read() for p in glob.glob(str(out / '**' / '*.*'), recursive=True))
    pages = json.loads((target / 'extract_pages.json').read_text(encoding='utf-8'))
    pages[0]['text'] += '.'
    (target / 'extract_pages.json').write_text(json.dumps(pages), encoding='utf-8')
    with pytest.raises(K.Stop, match='same page text'):
        S.report(str(folder), str(out))


@needs_old
def test_the_cap_a_strange_reply_and_another_pipeline_version(ours, monkeypatch, capsys):
    monkeypatch.setattr(L.mentions, 'Names', lambda: types.SimpleNamespace(which=lambda n: set(), vaccine_first=set(), vaccine_words=set()))
    folder, out, target = ours
    args = ['--set', str(folder), '--old', OLD, '--out', str(out)]
    L.main(args, api=Api(f'["{SECRET}"]'), ask=lambda text: 'yes')
    shown = capsys.readouterr().out
    assert 'could not be read 30' in shown and SECRET not in shown
    monkeypatch.setattr(L, 'CAP', 0.01)
    with pytest.raises(L.Stop, match='over the cap'):
        L.main(args, api=Api('{}'), ask=lambda text: 'yes')
    run = json.loads((target / 'run.json').read_text())
    (target / 'run.json').write_text(json.dumps(dict(run, fingerprint='x')))
    with pytest.raises(L.Stop, match='version of run 50'):
        L.main(args, api=Api('{}'), ask=lambda text: 'yes')


def fact(name, kind='condition', page=1, context='affirmed', value=None):
    return dict(kind=kind, name=name, page=page, context=context, value=value)


def test_the_deciding_score_negated_facts_and_other_patients_pages():
    own = {1: dict(patient='own'), 2: dict(patient='other')}
    gold = [dict(fact('Gout'), alt_names=['Gouty arthritis']), fact('Anemia'), dict(fact('Fever', context='negated'), alt_names=['Pyrexia'], marks=['negated']),
            dict(fact('No known drug allergies', 'allergy', context='negated'), marks=['negated'])]
    s = lambda *facts: S.decide(gold, facts, own)
    assert s(fact('Gouty arthritis'), fact('gout')) == (2, 1, 1)
    assert s(fact('Fever', context='negated'), fact('Pyrexia', context='negated')) == (2, 0, 0)       # correctly marked: not counted
    assert s(fact('Denies fever'), fact('No fever'), fact('Fever (denied)'), fact('No known drug allergies', 'allergy')) == (2, 0, 0)     # the LLM's way
    assert s(fact('Fever')) == (2, 1, 0)                                                              # listed as current: wrong
    assert s(fact('Gout', context='negated')) == (2, 1, 0)                                            # the patient has it: wrongly marked
    assert s(fact('Cough', context='negated')) == (2, 1, 0)                                           # the key does not say so
    assert s(fact('Asthma', page=2), fact('Gout', page=2)) == (2, 0, 0) and s(fact('Asthma', page=0)) == (2, 1, 0)
    assert s(fact('Asthma', context='family')) == (2, 1, 0)


def test_family_illnesses_are_treated_like_negated_facts():
    row = lambda name, *marks, **k: dict(fact(name, context='family' if 'family' in marks else 'negated'), marks=sorted(marks), **k)
    gold = [fact('Gout'), row('Family history of diabetes', 'family'), row('Breast cancer', 'family', alt_names=['Mammary carcinoma']),
            row('Chills', 'negated'), row('Fever', 'negated'), row('Glaucoma', 'negated', 'family')]
    s = lambda *facts: S.decide(gold, facts, {})
    for name in ('Family history of diabetes', 'Mother: diabetes', 'FHx: diabetes', 'Diabetes (mother)', 'Diabetes in maternal grandmother and aunt', "Father's diabetes",
                 'Family history: mother - diabetes', 'Father had diabetes at age 50', 'Mother: history of diabetes', 'Diabetes - family history',
                 'Sister: mammary carcinoma', 'Mother: diabetes and breast cancer', 'Denies fever, chills', 'Denies fever, and chills', 'No family history of glaucoma'):
        assert s(fact(name)) == (1, 0, 0), name
    assert s(fact('Diabetes', context='family'), fact('Glaucoma', context='negated')) == (1, 0, 0)     # our pipeline's marks
    for wrong in (fact('Diabetes'), fact('Breast cancer'), fact('Mother: gout'), fact('Diabetes', context='negated'), fact('No family history of diabetes'),
                  fact('Fever', context='family'), fact('Denies fever, cough')):
        assert s(wrong) == (1, 1, 0), wrong
    assert s(fact('Gout'), fact('Mother: diabetes')) == (1, 1, 1)


def test_ordinary_names_carry_no_mark():
    for name in ('Nodule', 'Non toxic goiter', 'Familial hypercholesterolemia', 'Diabetes mellitus without complication', 'Family history', 'Fatherhood counseling',
                 'Notalgia', 'Gout, unspecified', 'Fracture of hip'):
        assert K.own_marks(name, 'condition') == (name, set()), name
    assert K.own_marks('Culture: negative', 'lab_result')[1] == set() and K.own_marks('NKDA', 'allergy')[1] == {'negated'}


def test_a_negated_row_in_the_key(key, capsys):
    folder, facts, listed = key
    write(folder, facts[:149] + [['condition', 'Fever', '', '', '', 1, '', 'yes']], listed)
    assert not K.check(str(folder)) and '1 more to go' in capsys.readouterr().out                     # a negated row is not one of the 150 facts
    write(folder, facts + [['condition', 'Fever', '', '', '', 1, '', 'Yes']], listed)
    assert K.check(str(folder))
    write(folder, facts + [['condition', 'Fever', '', '', '', 1, '', SECRET], ['lab', 'Culture', 'none', '', '', 1, '', 'yes']], listed)
    assert not K.check(str(folder))
    out = capsys.readouterr().out
    assert out.count('column negated') == 2 and SECRET not in out


def test_family_rows_in_the_key(key, capsys):
    folder, facts, listed = key
    family = [['condition', 'Diabetes', '', '', '', 1, '', '', 'yes'], ['condition', 'No family history of glaucoma', '', '', '', 1, '', 'yes', 'yes']]
    write(folder, facts[:149] + family, listed)
    assert not K.check(str(folder)) and '1 more to go' in capsys.readouterr().out                     # they are not among the 150 facts
    write(folder, facts + family, listed)
    assert K.check(str(folder))
    write(folder, facts + [['condition', f'Mother: {SECRET}', '', '', '', 1, ''], ['condition', f'No {SECRET}', '', '', '', 1, ''],
                           ['vital', 'Heart rate', '70', '', '', 1, '', '', 'yes']], listed)
    capsys.readouterr()
    assert not K.check(str(folder))
    out = capsys.readouterr().out
    assert out.count('the name itself says so') == 2 and 'column family: only for facts' in out and SECRET not in out


def test_the_scorer_is_the_frozen_one():
    assert S.is_frozen(), 'the scorer of the sealed comparison is frozen (docs/stage_plan.md)'


def test_a_changed_key_shows_after_the_lock(key, tmp_path):
    folder, facts, listed = key
    out = str(tmp_path / 'r')
    assert K.check(str(folder), out, lock=True) and K.is_locked_as_now(str(folder), out)
    facts[0][2] = '7.7'
    write(folder, facts, listed)
    assert K.is_locked_as_now(str(folder), out) is False
    with pytest.raises(K.Stop, match='changed after'):
        K.check(str(folder), out, lock=True)


def test_the_first_sealed_set_still_belongs_to_run_50():
    """The pipeline itself moved on after that set was run once (FAILURES I191); its saved results are read only with the version they were made with."""
    assert L.RUN_50 == '3fea5513db81814f'
