"""Phase 4, item 2: the judging of newly accepted facts and the date split, on invented rows."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import date_split_p4 as DS
import newly_accepted_p4 as NA


def test_judge_needs_a_row_and_the_same_date():
    row = dict(date='2021-03-04')
    assert NA.judge(dict(date='2021-03-04'), row) == 'right'
    assert NA.judge(dict(date='2021-03-05'), row) == 'date differs from the key'
    assert NA.judge(dict(date=None), row) == 'date missing where the key has one'
    assert NA.judge(dict(date='2021-03-04'), dict(date=None)) == 'date given where the key has none'
    assert NA.judge(dict(date=None), dict(date=None)) == 'right'
    assert NA.judge(dict(date='2021-03-04'), None).startswith('the key cannot judge')
    assert NA.judge(dict(date='2021-03-04'), row, foreign=True) == 'on a page of another patient'


def test_printed_in_own_document_reads_ambiguous_forms_but_not_other_documents():
    pages = {1: 'Collected 2021-03-04\nSodium 140', 2: 'Seen 03/04/2021', 3: 'Elsewhere 2020-01-01'}
    assert DS.printed_in_own_document('2021-03-04', pages, [1])
    assert DS.printed_in_own_document('2021-03-04', pages, [2])                # an ambiguous numeric form is printed in the document
    assert not DS.printed_in_own_document('2020-01-01', pages, [1, 2])         # it is on a page of another document
    assert not DS.printed_in_own_document('1999-09-09', pages, [1, 2, 3])


def test_redated_finds_accepted_facts_whose_date_changed():
    import redated_accepted_p4 as RA
    def f(page, date, status='accepted', start=0):
        return dict(kind='lab', page=page, span_start=start, span_end=start + 3, status=status, date=date)
    old = [f(1, None), f(2, '2021-01-01'), f(3, None, 'review'), f(4, None)]
    new = [f(1, '2021-03-04'), f(2, '2021-01-01'), f(3, '2021-03-04'), f(4, None, 'review')]
    assert [x['page'] for x in RA.redated(old, new)] == [1]          # accepted both times and the date changed; a review fact, a same date and a fact that left acceptance do not count
