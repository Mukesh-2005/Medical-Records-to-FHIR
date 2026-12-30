"""Round 7 simulator (checks B, G, J2, N, K, L) on INVENTED names, lines and rows."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'ood'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import check_sim_p7 as C

VOCABULARY = {'urea', 'nitrogen', 'hemoglobin', 'a1c', 'total', 'bilirubin'}


def test_a_garbled_word_is_unknown_and_punctuation_and_case_do_not_matter():
    assert C.unknown_word('Urea ritrogen', VOCABULARY)
    assert C.unknown_word('Hemoglobin Aic', VOCABULARY)
    assert not C.unknown_word('Hemoglobin A1c', VOCABULARY)
    assert not C.unknown_word('BILIRUBIN, Total (2)', VOCABULARY)          # "2" has no letter: not a word


def fact(line, name, value, unit):
    return dict(source_text=line, span_start=0, span_end=len(line), value=dict(name=name, value=value, unit=unit, unit_printed=unit))


def confidences(line, low):
    out, at = [], 0
    for word in line.split(' '):
        out.append([at, at + len(word), 40.0 if word == low else 95.0])
        at += len(word) + 1
    return out


def test_low_confidence_counts_name_value_and_unit_but_not_the_range():
    line = 'Sodium 140 mmol/L 135 - 145'
    f = fact(line, 'Sodium', '140', 'mmol/L')
    for word in ('Sodium', '140', 'mmol/L'):
        assert C.low_confidence(confidences(line, word), f), word
    assert not C.low_confidence(confidences(line, '145'), f)
    assert not C.low_confidence(confidences(line, None), f)


def test_a_medicine_line_and_a_sentence_are_not_result_rows():
    assert C.medicine_line('lisinopril 10 MG oral tablet', 0)
    assert not C.medicine_line('Sodium 140 mmol/L 135 - 145', 0)


def test_the_hand_label_never_overrides_a_wrong_value_but_names_what_is_not_a_result():
    assert C.truth_class('own_clean', False, None, None, 'RIGHT') == 'RIGHT'
    assert C.truth_class('own_clean', False, None, None, 'LOST_HEADING') == 'NAME'
    assert C.truth_class('own_clean', False, ('VALUE', {}), None, None) == 'VALUE'
    assert C.truth_class('fax', False, None, ('VALUE', ''), 'RIGHT') == 'VALUE'
    assert C.truth_class('fax', False, None, ('RIGHT', ''), 'LOST_HEADING') == 'NAME'
    assert C.truth_class('fax', False, None, ('VALUE', ''), 'SENTENCE') == 'SENTENCE'
    assert C.truth_class('spliced', True, None, None, None) == 'FOREIGN'


def row(cls, scanned=False, dated=True, unknown=False, incomplete=False, **held):
    return dict(cls=cls, scanned=scanned, dated=dated, date_unknown=unknown, incomplete=incomplete, held={c: held.get(c, False) for c in C.CHECKS})


def test_strict_counts_a_date_the_source_does_not_have_and_the_fallback_empties_a_scanned_set():
    rows = [row('RIGHT'), row('RIGHT', unknown=True), row('RIGHT', dated=False), row('NOT_A_RESULT', L=True)]
    e = C.evaluate(rows, ('L',))
    assert (e['kept'], e['pct_right'], e['lost'], e['undated'], e['date_unknown']) == (3, 100.0, 0, 1, 1)
    assert round(e['pct_strict'], 2) == 66.67 and round(e['pct_dated'], 2) == 33.33
    f = C.evaluate([row('RIGHT', scanned=True), row('VALUE', scanned=True)], (), fallback=True)
    assert f['kept'] == 0 and f['pct_right'] is None and f['lost'] == 1
    assert C.verdict('fax', f) == dict(right=True, wrong=True, lost=False)


def test_the_smallest_set_is_chosen_and_none_is_returned_when_a_wrong_fact_cannot_be_held():
    good = [row('RIGHT') for _ in range(20)]
    data = dict(own_clean=good + [row('NOT_A_RESULT', B=True, L=True)], dev=good, whit=good, fax=good)
    assert C.choose(data)[0] in (('B',), ('L',))
    data['dev'] = good + [row('NOT_A_RESULT')]
    assert C.choose(data)[0] is None
