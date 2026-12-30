"""Phase 4, item 2, BUILD 2: D1 (a lab or vital row with no date on its line and none within 12 lines takes the date that heads its block, however far up) and D3 (a condition or allergy
line with several dates: the date nearest BEFORE the name, else the first), each with its own switch (CHANGE4_D1, CHANGE4_D3; '0' off, '1' on). Invented pages only. Written BEFORE the code.

D1 order: own line, then a date within 12 lines above (today's rule), then NEW: the nearest date above going up through the block (no empty line, no section heading), then the date carried from an
earlier page of the document (marked date_inferred). A block date is a date the page prints: it is not marked date_inferred."""
import copy
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(1, os.path.join(HERE, 'tools'))
import replay_post
import s3_extract
from extractor import blocks, mentions, rows
from extractor.units import DEFAULT_TABLE, Units

needs_table = pytest.mark.skipif(not os.path.exists(DEFAULT_TABLE), reason='the UCUM table is built outside the repo (tools/build_ucum_table.py)')
FILL = 'Specimen received and checked'
ROW = 'Sodium 140 mmol/L'
NAMES = mentions.Names(lists=dict(condition=['asthma', 'gout', 'hepatitis b'], procedure=['knee arthroscopy'], substance=['latex', 'penicillin'], vaccine=[], ingredient=['penicillin']))


def page_text(*lines):
    return '\n'.join(lines)


def read(text, block_dates, carry=None):
    out, last = rows.extract_page(text, Units(), carry, block_dates=block_dates)
    return [(r['name'], r['date'], r['date_inferred']) for r in out], last


# ------------------------------------------------------------------ D1: the reader
@needs_table
def test_d1_a_date_that_heads_the_block_counts_beyond_12_lines():
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    assert read(text, False)[0][0][1] is None
    assert read(text, True)[0][0][1:] == ('2021-03-04', False)


@needs_table
def test_d1_todays_rule_comes_first_and_the_own_line_beats_both():
    near = page_text('Collected 2021-03-04', *[FILL] * 15, 'Reported 2021-03-09', *[FILL] * 3, ROW)
    assert read(near, False)[0][0][1] == read(near, True)[0][0][1] == '2021-03-09'
    own = page_text('Collected 2021-03-04', *[FILL] * 15, ROW + ' 2021-05-05')
    assert read(own, True)[0][0][1] == '2021-05-05'


@needs_table
def test_d1_the_nearest_dated_line_counts_and_its_last_date_on_it():
    text = page_text('Collected 2021-03-04', *[FILL] * 14, 'Collected 2021-03-04 reported 2021-03-06', *[FILL] * 13, ROW)
    assert read(text, True)[0][0][1] == '2021-03-06'


@needs_table
def test_d1_an_empty_line_or_a_section_heading_ends_the_block():
    empty = page_text('Collected 2021-03-04', *[FILL] * 8, '', *[FILL] * 8, ROW)
    assert read(empty, True)[0][0][1] is None
    heading = page_text('Collected 2021-03-04', 'MEDICATIONS', *[FILL] * 15, ROW)
    assert blocks.category('MEDICATIONS') == 'medications'
    assert read(heading, True)[0][0][1] is None


@needs_table
def test_d1_a_block_date_beats_the_carried_date_and_is_not_marked_inferred_but_the_carry_stays_the_last_resort():
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    assert read(text, True, carry='2020-01-01')[0][0][1:] == ('2021-03-04', False)
    no_block = page_text(*[FILL] * 15, ROW)
    assert read(no_block, True, carry='2020-01-01')[0][0][1:] == ('2020-01-01', True)
    assert read(no_block, False, carry='2020-01-01')[0][0][1:] == ('2020-01-01', True)


@needs_table
def test_d1_the_page_still_passes_on_its_last_printed_date_and_off_changes_nothing():
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    assert read(text, True)[1] == read(text, False)[1] == '2021-03-04'
    near = page_text('Collected 2021-03-04', FILL, ROW)
    assert read(near, True) == read(near, False)


# ------------------------------------------------------------------ D1: the real stage and the replay
def stage3(env, text, carry_page=None, monkeypatch=None, fallback='0'):
    monkeypatch.setenv('CHANGE4_D1', env)
    monkeypatch.setenv('CHANGE4_D1F', fallback)
    s3_extract._NAMES[:] = [NAMES]
    pages = ([dict(page=1, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0, text=carry_page, breaks=[], geometry=None)] if carry_page else [])
    pages.append(dict(page=len(pages) + 1, doc_id='D1', fate='in document', text_source='text_layer', skew=0.0, text=text, breaks=[], geometry=None))
    return s3_extract.run('pk', pages, [dict(doc_id='D1')]), pages


def lab_facts(facts):
    return [(f.page, f.date, tuple(f.marks), f.extraction_confidence) for f in facts if f.kind in ('lab', 'vital')]


@needs_table
def test_d1_stage3_uses_it_for_labs_with_the_switch_and_only_then(monkeypatch):
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    (on, _), (off, _) = stage3('1', text, monkeypatch=monkeypatch), stage3('0', text, monkeypatch=monkeypatch)
    assert lab_facts(on) == [(1, '2021-03-04', (), 0.9)] and lab_facts(off)[0][1] is None            # second design: dated and firm, as a date on the line


@needs_table
def test_d1_a_block_date_removes_the_inferred_mark_and_raises_the_confidence(monkeypatch):
    first = 'Collected 2020-02-02\n' + ROW
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    (on, _), (off, _) = stage3('1', text, first, monkeypatch), stage3('0', text, first, monkeypatch)
    assert lab_facts(off)[1] == (2, '2020-02-02', ('date_inferred',), 0.75)
    assert lab_facts(on)[1] == (2, '2021-03-04', (), 0.9)


@needs_table
def test_d1_the_replay_gives_what_a_real_run_with_the_switch_gives(monkeypatch):
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW, 'Potassium 4.1 mmol/L', '', 'Chloride 101 mmol/L')
    first = 'Collected 2020-02-02\n' + ROW
    (real_on, _), (real_off, pages) = stage3('1', text, first, monkeypatch), stage3('0', text, first, monkeypatch)
    monkeypatch.setenv('CHANGE4_D1', '1')
    replay_post.REDATE.clear()
    replayed = replay_post.redate(copy.deepcopy(real_off), copy.deepcopy(pages))
    assert lab_facts(replayed) == lab_facts(real_on)
    assert replay_post.REDATE['facts that take the block date'] >= 2 and not replay_post.REDATE['facts whose saved date the reader does not give back (left as saved)']


@needs_table
def test_d1_the_replay_with_the_switch_off_changes_nothing_and_leaves_what_it_cannot_reproduce(monkeypatch):
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    (real_off, pages), = [stage3('0', text, monkeypatch=monkeypatch)]
    monkeypatch.setenv('CHANGE4_D1', '0')
    assert lab_facts(replay_post.redate(copy.deepcopy(real_off), copy.deepcopy(pages))) == lab_facts(real_off)
    monkeypatch.setenv('CHANGE4_D1', '1')
    tampered = copy.deepcopy(real_off)
    next(f for f in tampered if f.kind == 'lab').date = '1999-09-09'                    # a saved date the reader does not give back is left as saved and counted
    replay_post.REDATE.clear()
    assert lab_facts(replay_post.redate(tampered, copy.deepcopy(pages)))[0][1] == '1999-09-09'
    assert replay_post.REDATE['facts whose saved date the reader does not give back (left as saved)'] == 1


# ------------------------------------------------------------------ D3
def read_mentions(text, monkeypatch, env):
    monkeypatch.setenv('CHANGE4_D3', env)
    found, _, _ = mentions.find(text, NAMES, blocks.find_blocks(text, NAMES.is_item), (), ())
    return [(r['kind'], r['name'], r['date']) for r in found]


def test_d3_the_date_nearest_before_the_name_with_several_dates_on_a_line(monkeypatch):
    line = 'Jul 11, 2005 asthma Resolved Dec 27, 2023\n'
    assert read_mentions('PROBLEM LIST\n' + line, monkeypatch, '0') == [('condition', 'asthma', '2005-07-11')]       # the first date: the same here
    line = 'Dec 27, 2023 resolved Jul 11, 2005 asthma diagnosed 2010-01-02\n'
    assert read_mentions('PROBLEM LIST\n' + line, monkeypatch, '0') == [('condition', 'asthma', '2023-12-27')]
    assert read_mentions('PROBLEM LIST\n' + line, monkeypatch, '1') == [('condition', 'asthma', '2005-07-11')]       # the date nearest before the name


def test_d3_with_no_date_before_the_name_the_first_date_stays(monkeypatch):
    line = 'Asthma diagnosed 2010-01-02, resolved 2012-03-04\n'
    for env in ('0', '1'):
        assert read_mentions('PROBLEM LIST\n' + line, monkeypatch, env) == [('condition', 'Asthma', '2010-01-02')]


def test_d3_one_date_or_no_date_is_untouched(monkeypatch):
    for env in ('0', '1'):
        assert read_mentions('PROBLEM LIST\nAsthma since 2010-01-02\n', monkeypatch, env) == [('condition', 'Asthma', '2010-01-02')]
        assert read_mentions('PROBLEM LIST\nAsthma\n', monkeypatch, env) == [('condition', 'Asthma', None)]


def test_d3_allergies_too_but_procedures_are_left_alone(monkeypatch):
    allergy = 'ALLERGIES\n2010-01-01 2004-05-06 latex rash\n'
    assert read_mentions(allergy, monkeypatch, '0')[0][2] == '2010-01-01'
    assert read_mentions(allergy, monkeypatch, '1')[0][2] == '2004-05-06'
    text = 'PAST SURGICAL HISTORY\n2005-07-11 resolved 2007-01-01 knee arthroscopy\n'
    assert read_mentions(text, monkeypatch, '1') == read_mentions(text, monkeypatch, '0') == [('procedure', 'knee arthroscopy', '2005-07-11')]


# ------------------------------------------------------------------ D1, second design and the fallback
@needs_table
def test_d1_a_measurement_line_and_a_date_the_reader_skips_give_no_date():
    own = page_text('Pain score 10 /10 April 1, 2006', 'RESULTS', *[FILL] * 14, ROW)
    assert read(own, True)[0][0][1] is None
    other = page_text('Specimen collected: 01/29/2026 16:14 Lab ID CL1', *[FILL] * 3, 'Specimen collected: 06/03/2026 22:14 Lab ID CL2', *[FILL] * 12, ROW)
    assert read(other, True)[0][0][1] is None                                    # never the older specimen's date
    head = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    assert read(head, True)[0][0][1] == '2021-03-04'
    assert rows.own_number('Pain score 10 /10 April 1, 2006') and not rows.own_number('Specimen collected: 01/29/2026 16:14 Lab ID CL37898098')


def test_the_heading_mark_is_never_a_date_for_merging_and_always_review():
    import policy
    import s7_review
    from records import Fact
    def lab(n, marks):
        return Fact(fact_id=f'F{n}', kind='lab', packet_id='p', doc_id='D1', page=n, span_start=0, span_end=3, source_text='abc', value=dict(name='sodium', value='140', unit='mmol/L', unit_ucum='mmol/L', comparator=''),
                    status='accepted', context='affirmed', date='2021-03-04', marks=list(marks), extraction_method='hand-made', extraction_confidence=0.75)
    a, b = lab(1, ['date_from_heading']), lab(2, ['date_from_heading'])
    assert policy.read_date(a) is None and not policy.same_date(a, b) and not policy.same_date(a, lab(2, []))
    assert 'date_from_heading' in s7_review.MARK_REASONS


@needs_table
def test_d1f_the_fallback_marks_the_date_and_keeps_it_unsure_and_the_switches_are_independent(monkeypatch):
    text = page_text('Collected 2021-03-04', *[FILL] * 15, ROW)
    fb, _ = stage3('0', text, monkeypatch=monkeypatch, fallback='1')
    assert lab_facts(fb) == [(1, '2021-03-04', ('date_from_heading',), 0.75)]
    both_off, _ = stage3('0', text, monkeypatch=monkeypatch)
    assert lab_facts(both_off)[0][1] is None
    from extractor import switches
    assert not switches.on('d1f')                                                        # the fallback is off by default
