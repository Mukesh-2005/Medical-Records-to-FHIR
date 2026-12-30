"""Phase 3 item 3, step B0: the counts-only measuring tool for name lines (made-up names only)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'ood'))
import name_line_counts as N


@pytest.fixture(autouse=True)
def reader_before_item_3(monkeypatch):
    """The B0 tool describes the reader as it was before item 3."""
    monkeypatch.setattr(N.I, 'BOUNDARY', False)
    monkeypatch.setattr(N.I, 'SHAPES', False)


def test_the_second_label_is_cut_off_the_name():
    assert N.split_at_second_label('Ann Lee Accession No.: LAB-1') == ('Ann Lee', ['Accession', 'No.'])
    assert N.split_at_second_label('Ann Lee Order #: 55') == ('Ann Lee', ['Order', '#'])
    assert N.split_at_second_label('Ann Lee Admitted: May 9, 2015') == ('Ann Lee', ['Admitted'])
    assert N.split_at_second_label('Ann Lee | DOB: 1975-01-02')[0] == 'Ann Lee'
    assert N.split_at_second_label('Ann Lee') is None


def test_name_shapes_the_reader_cannot_read_today_are_named():
    assert N.blockers('Ann Lee') == {'reads'}
    assert N.blockers('Ann B. Lee') == {'one-letter initial'}
    assert N.blockers('LEE, ANN') == {'comma form'}
    assert N.blockers('Zo\u00eb Lee') >= {'accent'}


def test_canonical_form_reads_where_the_raw_form_does_not():
    for raw in ('Ann B. Lee', 'LEE, ANN', 'LEE, ANN B.'):
        assert N.I._name_after(N.canonical(raw), False, whole_line=True)


def test_a_line_with_two_fields_is_counted_as_not_read_and_a_plain_one_as_read():
    page = 'Patient: Ann Lee Accession No.: LAB-1\nDOB: 1975-01-02\n\nName: Bo Chen\nMRN: 99887766'
    c = N.page_table(page)
    assert c['read'] == 1 and c['label lines (all)'] == 2
    assert any(k.startswith('not read: second field after the name') for k in c)
