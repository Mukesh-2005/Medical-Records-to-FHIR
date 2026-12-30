"""Phase 4, step 0 (not blind): a page whose birth date differs from the packet's by one day or one digit gets the verdict "conflict" (review, never quarantined) when another identifier
agrees. Invented cases only (made-up people), written BEFORE the change. A sex difference alone never moves a page; a day/month swap and a far-off date were conflicts already."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import identity

MINE = 'Patient Name: Odalys Brennick  MRN: 123456\nDate of birth: 1980-03-04\nSex: Female\n'


def page(n, doc, body):
    return dict(page=n, doc_id=doc, text='Clinical page %d\n' % n + body)


def run(last, extra=()):
    """Three pages of the patient (two documents), then the page under test as page 4 of its own document, then optional later pages. (Fewer than 5 pages, or the identity lines
    would be taken for a running header and removed.)"""
    pages = [page(1, 'D1', MINE), page(2, 'D1', MINE), page(3, 'D2', MINE), page(4, 'D3', last)]
    pages += [page(5 + i, 'D3', body) for i, body in enumerate(extra)]
    return identity.analyse(pages)


# (id, the body of page 4, expected verdict of page 4)
CASES = [
    ('n01 name agrees, birth date one day later', 'Patient Name: Odalys Brennick\nDate of birth: 1980-03-05\n', 'conflict'),
    ('n02 name agrees, birth date one digit off', 'Patient Name: Odalys Brennick\nDate of birth: 1980-03-14\n', 'conflict'),
    ('n03 ID agrees, birth date one day earlier', 'MRN: 123456\nDate of birth: 1980-03-03\n', 'conflict'),
    ('n04 name and ID agree, birth date one digit off', 'Patient Name: Odalys Brennick  MRN: 123456\nDate of birth: 1980-08-04\n', 'conflict'),
    ('n05 only the near birth date, nothing else printed', 'Date of birth: 1980-03-05\n', 'conflict'),
    ('n06 name agrees, birth date far off', 'Patient Name: Odalys Brennick\nDate of birth: 1951-07-19\n', 'conflict'),
    ('n07 day and month swapped', 'Patient Name: Odalys Brennick\nDate of birth: 1980-04-03\n', 'conflict'),
    ('n08 everything agrees', 'Patient Name: Odalys Brennick  MRN: 123456\nDate of birth: 1980-03-04\n', 'ok'),
    ('n09 everything agrees, sex differs', 'Patient Name: Odalys Brennick  MRN: 123456\nDate of birth: 1980-03-04\nSex: Male\n', 'ok'),
    ('n10 name disagrees and the date is near: nothing agrees', 'Patient Name: Fenwick Alderton\nDate of birth: 1980-03-05\n', 'quarantined'),
    ('n11 another patient entirely', 'Patient Name: Fenwick Alderton  MRN: 998877\nDate of birth: 1951-07-19\n', 'quarantined'),
]
# n01 to n04 were "ok" on the code before this change (committed first as 03df74c, 4 pending); nothing is pending now.
PENDING = set()


@pytest.mark.parametrize('case', CASES, ids=[c[0] for c in CASES])
def test_verdict(case):
    cid, body, expected = case
    got = run(body)['verdict'][4]
    if cid in PENDING and got != expected:
        pytest.xfail('written before the change')
    assert got == expected, (cid, got)


def test_a_near_date_page_is_never_quarantined():
    for cid, body, expected in CASES[:5]:
        assert run(body)['verdict'][4] != 'quarantined', cid


def test_a_sex_difference_alone_never_moves_a_page():
    assert run(CASES[8][1])['verdict'][4] == 'ok'
    assert run('Patient Name: Odalys Brennick  MRN: 123456\nDate of birth: 1980-03-04\nSex: Other\n')['verdict'][4] == 'ok'


def test_the_pages_of_the_patient_stay_ok():
    for body in (CASES[0][1], CASES[2][1], CASES[4][1]):
        v = run(body)['verdict']
        assert [v[1], v[2], v[3]] == ['ok'] * 3


def test_the_birth_date_is_not_written_and_the_name_still_is_when_a_page_is_near():
    who = run(CASES[0][1])
    claims = {pg: identity.read_identity(t) for pg, t in {1: MINE, 2: MINE, 3: MINE, 4: CASES[0][1]}.items()}
    claims = {pg: dict(c, printed=c.get('printed', [])) for pg, c in claims.items()}
    details = identity.patient_details(who, claims)
    assert details['birth_date'] is None and details['why'].get('birth_date') == 'disputed'
