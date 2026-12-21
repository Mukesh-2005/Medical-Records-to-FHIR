"""Phase 3 item 1: whose page is it? Invented names only (CLAUDE.md rule 1)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
import identity


def page(n, doc, text):
    return dict(page=n, doc_id=doc, text='Clinical page %d\n' % n + text)


OWN = 'Patient Name Odalys Brennick MRN 123456\nDate of birth 1980-03-04\n'
OTHER = 'Patient Name Fenwick Alderton MRN 998877\nDate of birth 1951-07-19\n'
FILLER = 'Some clinical text without any identity.\n'


def run(*bodies):
    """One page per body, two pages to a document."""
    return identity.analyse([page(i + 1, 'D%d' % (i // 2), b) for i, b in enumerate(bodies)])


def test_dates_read_both_ways_when_ambiguous():
    d = identity.dates_in('Born 06/05/1966')[0][1]
    assert d == {'1966-06-05', '1966-05-06'}
    assert identity.dates_in('Born Aug 22, 1975')[0][1] == {'1975-08-22'}
    assert identity.dates_in('13 March 1950')[0][1] == {'1950-03-13'}


def test_wrong_name_and_date_is_quarantined_not_deleted():
    res = run(OWN, FILLER, OWN, OTHER, OWN, FILLER)
    assert res['verdict'][4] == 'quarantined' and res['verdict'][1] == 'ok'
    assert set(res['verdict']) == {1, 2, 3, 4, 5, 6}          # no page disappears


def test_one_identifier_agrees_one_disagrees_is_a_conflict_not_a_quarantine():
    mixed = 'Patient Name Odalys Brennick MRN 123456\nDate of birth 1991-01-01\n'
    res = run(OWN, FILLER, OWN, mixed, OWN, FILLER)
    assert res['verdict'][4] == 'conflict'


def test_a_name_in_free_text_is_not_an_identity():
    prose = 'Her mother, Fenwick Alderton, was born 1951-07-19 and had a stroke.\n'
    res = run(OWN, FILLER, OWN, prose, OWN, FILLER)
    assert res['verdict'][4] == 'none'


def test_a_page_without_identity_is_never_quarantined_by_a_later_page():
    res = identity.analyse([page(1, 'D0', OWN), page(2, 'D0', FILLER), page(3, 'D1', 'Lab results\n'),
                            page(4, 'D1', OTHER), page(5, 'D2', OWN), page(6, 'D2', FILLER)])
    assert res['verdict'][3] == 'none' and res['verdict'][4] == 'quarantined'


def test_page_after_a_quarantined_page_of_the_same_document_follows_it():
    res = identity.analyse([page(1, 'D0', OWN), page(2, 'D0', FILLER), page(3, 'D1', OTHER),
                            page(4, 'D1', 'Notes continue\n'), page(5, 'D2', OWN), page(6, 'D2', FILLER)])
    assert res['verdict'][4] == 'quarantined'


def test_no_reference_means_nothing_is_quarantined():
    res = identity.analyse([page(1, 'D0', OWN), page(2, 'D1', OTHER)])
    assert res['reference'] == 'unresolved' and 'quarantined' not in res['verdict'].values()


def test_insurance_id_is_not_compared_with_a_record_number():
    ids = identity.read_identity('Medicare No. 4455 66778 1\nMRN 123456\nDate of birth 1980-03-04\n')['ids']
    assert [v for _, v in ids] == ['123456']


def test_an_identity_line_printed_on_every_page_is_a_running_header_and_names_the_packet():
    pages = [page(i + 1, 'D%d' % (i // 2), 'Odalys Brennick - DOB 1980-03-04\n' + b)
             for i, b in enumerate([OWN, FILLER, OWN, OTHER, FILLER, FILLER])]
    res = identity.analyse(pages)
    assert res['reference'] == 'running header' and res['verdict'][4] == 'quarantined'


def test_a_birth_date_one_day_off_is_a_conflict_for_review_not_a_quarantine():
    off_by_a_day = 'Date of birth 1980-03-05\n'
    res = run(OWN, FILLER, OWN, off_by_a_day, OWN, FILLER)
    assert res['verdict'][4] == 'conflict'


def test_a_caption_row_lines_up_with_the_values_below_it():
    c = identity.read_identity('Birth / Export\n1975-08-22 / 2026-08-23\n')
    assert c['dobs'] == [{'1975-08-22'}]


@pytest.mark.parametrize('line,dobs,names', [
    ('Ada Quill [7] Patient name\n1970-02-03 [8] Birth date SOURCE', [{'1970-02-03'}], 1),
    ('Ada Quill Patient name\n1970-02-03 Date of birth', [{'1970-02-03'}], 1),
    ('Seen 1970-02-03 [8] Birth date', [], 0),                       # the date does not start the line: it may belong to something else
    ('2024-05-06 DOB not recorded', [], 0),                          # no field code and the label does not end the line
    ('Dr. Ada Quill [7] Patient name\n1970-02-03 [8] Birth date', [{'1970-02-03'}], 0)])
def test_a_value_printed_before_its_label_is_read(line, dobs, names):
    got = identity.read_identity(line)
    assert got['dobs'] == dobs and len(got['names']) == names


def test_a_value_after_the_label_still_wins_over_one_before_it():
    got = identity.read_identity('2024-05-06 [1] Date of birth 1970-02-03\nMRN 445566')
    assert got['dobs'] == [{'1970-02-03'}]


@pytest.mark.parametrize('text,names', [
    ('Patient: Ada Quill DOB: 03/02/1970', 1),
    ('Name: Ada Quill\nDOB: 03/02/1970', 1),
    ('Patient name: Ada Quill\nDOB: 03/02/1970', 1),
    ('Patient:\nAda Quill\nDOB: 03/02/1970', 1),
    ('Drug Name: Blue Tablet\nDOB: 03/02/1970', 0),
    ('Provider Name: Ada Quill\nDOB: 03/02/1970', 0),
    ('Signature of patient: Ada Quill\nDOB: 03/02/1970', 0),
    ('Patient: Denies Chest Pain today\nDOB: 03/02/1970', 0),
    ('Patient: Ada Quill', 0)])                                     # a name alone is not identity
def test_plain_patient_and_name_labels(text, names):
    assert len(identity.read_identity(text)['names']) == names
