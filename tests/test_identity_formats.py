"""Phase 4, reading more patient identity formats: invented cases, committed before the simulation and before the owner's seed. Invented names only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'ood'))
import identity_formats_p4 as F
import identity_formats_test as T
from identity_formats_p4 import I


@pytest.fixture(autouse=True)
def todays_reader_is_put_back():
    yield
    F.uninstall()


@pytest.mark.parametrize('line, value', [
    ('D.O.B.: 04-OCT-1956 Reported: 11-FEB-2020', '1956-10-04'), ('DOB: Oct-04-1956', '1956-10-04'), ('DOB: 04OCT1956', '1956-10-04'), ('DOB 4.Oct.1956', '1956-10-04'),
    ('Date of birth: 1956/10/04', '1956-10-04'), ('Date of birth: 1956.10.04', '1956-10-04'), ('DOB: 19561004', '1956-10-04'), ('DOB: 1956-10-04', '1956-10-04')])
def test_birth_dates_in_added_forms(line, value):
    assert F.read_identity(line)['dobs'] == [{value}]


def test_two_digit_years_and_spaced_dates_keep_both_readings():
    assert F.read_identity('DOB: 04/10/56')['weak'] == [{'1956-04-10', '1956-10-04'}] and F.read_identity('DOB: 04/10/56')['dobs'] == []
    assert F.read_identity('DOB: 04 / 10 / 1956')['either'] == [{'1956-04-10', '1956-10-04'}]


@pytest.mark.parametrize('line', ['DOB: 1938-09-1O', 'DOB: l2 - 05 - 1967', 'DOB: 19561304', 'DOB: 31-FEB-1956', 'DOB: 04-MAYOR-1956'])
def test_a_misread_or_impossible_date_is_not_read(line):
    assert F.read_identity(line)['dobs'] == [] and F.read_identity(line)['weak'] == []


@pytest.mark.parametrize('line, value', [
    ('MRN: H-1234567', 'h1234567'), ('Chart #: ID 123456789', '123456789'), ('Medical Record No.: AB 123456', 'ab123456'), ('MR#: 12-34-56', '123456'), ('Hospital Number: 123 456 789', '123456789'),
    ('Med Rec No: XY/77.88.99', 'xy778899'), ('Med Rec No: XY/77.88', None), ('MRN: 1234567', '1234567')])
def test_record_numbers_in_added_forms(line, value):
    assert [v for _, v in F.read_identity(line)['ids']] == ([value] if value else [])


@pytest.mark.parametrize('label', ['MRN', 'MRN:', 'MRN #:', 'Chart No:', 'Patient ID:', 'Medical Record No.:'])
@pytest.mark.parametrize('number', ['MRN12345678', 'mrn12345678', 'MRN-1234567', 'MRN 1234567', 'MRN.1234567', 'MRN/1234567', 'MRN#1234567', 'MR1234567', 'ID1234567', 'PID1234567', 'CH1234567'])
def test_a_label_inside_its_own_number_does_not_change_what_is_read_today(label, number):
    """I182: "MRN MRN12345678" came back as 12345678."""
    for text in (f'{label} {number}', f'Quill, Ada {label} {number} Page 1 of 2', f'MRN / DOB\n{number} / 1956-10-04'):
        was = {v for _, v in I.read_identity(text)['ids']}
        assert was <= {str(v) for _, v in F.read_identity(text)['ids']}


@pytest.mark.parametrize('text, value', [('Chart #: MRN12345678', 'mrn12345678'), ('Chart #: ID12345678', 'id12345678'), ('MR#: MR-1234567', 'mr1234567'), ('Chart #: MRN-1234567', '1234567')])
def test_a_label_inside_its_own_number_after_an_added_label(text, value):
    assert [str(v) for _, v in F.read_identity(text)['ids']] == [value]


# ---- the owner's cases of 2026-12-25
@pytest.mark.parametrize('label', ['Visit Date:', 'Exam Date:', 'Printed:', 'Print Date:', 'Date of Visit:'])
@pytest.mark.parametrize('date', ['03/04/2020', '2020-04-03', '03-APR-2020', '3 Apr 2020'])
def test_visit_exam_and_print_dates_are_never_a_birth_date(label, date):
    c = F.read_identity(f'MRN: 1234567\nDOB:  {label} {date}\n')
    assert c['dobs'] == [] and c['weak'] == []
    c = F.read_identity(f'MRN: 1234567\nDOB: 04-OCT-1956 {label} {date}\n')
    assert c['dobs'] == [{'1956-10-04'}]


@pytest.mark.parametrize('line', ['Dr. Ada Quill MRN: 1234567', 'Ada Quill, MD MRN: 1234567', 'Ada Quill RN Chart #: 1234567', 'Nurse Ada Quill MRN: 1234567', 'Attending: Ada Quill MRN: 1234567',
                                  'Signed by Ada Quill MRN: 1234567', 'Ordered By: Dr. Ada Quill\nMRN: 1234567', 'Provider: Ada Quill\nMRN: 1234567'])
def test_doctor_and_staff_names_are_never_the_patient(line):
    assert F.read_identity(line)['names'] == []


def test_a_name_directly_before_a_record_number_is_read():
    assert len(F.read_identity('Quill, Ada MRN H-1234567 Page 1 of 2')['names']) == 1
    assert F.read_identity('Seen by the team of Ada Quill MRN H-1234567')['names'] == []


@pytest.mark.parametrize('line', ['Account No: 1234567', 'Claim No: H-1234567', 'Claim Record No: 1234567', 'Visit #: 1234567', 'Phone: 555-123-4567', 'MRN: 555-123-4567', 'MRN: Visit No: 1234567',
                                  'Patient No: (555) 123-4567', 'MRN: 04-10-1956', 'MRN: 1234'])
def test_other_numbers_are_never_a_record_number(line):
    assert F.read_identity(line)['ids'] == []


def packet(test_page, own='Patient Name: Ada Quill\nDate of Birth: 1956-10-04\nMRN: 1234567\n'):
    F.install()
    pages = [dict(page=i, doc_id=f'D{i}', text=f'Page {i}\n{own}') for i in range(1, 5)] + [dict(page=5, doc_id='D5', text=test_page)]
    return I.analyse(pages)['verdict'][5]


@pytest.mark.parametrize('text, verdict', [
    ('DOB: 04 / 10 / 1956\n', 'ok'), ('DOB: 10 / 04 / 1956\n', 'ok'),                                # either reading matches: not a conflict
    ('DOB: 07 / 11 / 1971\n', 'quarantined'),                                                          # neither matches, nothing else agrees
    ('Patient: Ada Quill\nDOB: 07 / 11 / 1971\n', 'conflict'),                                    # neither matches, the name agrees
    ('Patient: Ada Quill\nDOB: 07/11/71\n', 'ok'),                                                # a two-digit year never disagrees
    ('MRN: H-7654321\n', 'none'),                                                                      # another hospital's number: another shape
    ('MRN: 76-54-321\n', 'quarantined'), ('MRN: 12-34-568\n', 'conflict'),                             # the same shape: another number; one digit apart
    ('Patient Name: Boro Zant\nDOB: 04-JAN-1971\n', 'quarantined'), ('Zant, Boro MRN H-7654321\n', 'quarantined'),
    ('DOB: 10/04/1956\n', 'conflict')])                                                                # today's form keeps rule K1
def test_verdicts(text, verdict):
    assert packet(text) == verdict


def test_reading_more_never_loses_the_packets_own_patient():
    F.install()
    own = 'Patient Name: Ada Quill\nDate of Birth: 1956-10-04\n'
    pages = [dict(page=i, doc_id=f'D{i}', text=f'Page {i}\n{own}') for i in range(1, 4)] + [dict(page=3 + i, doc_id=f'E{i}', text=f'Chart #: {"QRST"[:i]}-{10000 * i + i}\n') for i in range(1, 5)]
    assert I.analyse(pages)['reference'] == 'majority'


def test_the_invented_test_runs_and_todays_reader_is_put_back():
    before = I.read_identity
    result, _ = T.run('unit', 20)
    assert len(result) == 6 and I.read_identity is before
