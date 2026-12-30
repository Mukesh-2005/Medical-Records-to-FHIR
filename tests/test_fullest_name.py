"""I138: the fullest printed form of the patient's name is used only when every word of it is printed on another agreeing page (invented names only)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import identity


def prints(*pairs):
    return [(identity.name_key(text), text, page) for page, text in pairs]


def test_a_run_on_word_printed_on_one_page_only_is_never_chosen():
    chosen = identity._fullest_corroborated(prints((1, 'Omar T. Nasser'), (4, 'Omar T. Nasser Policy')))
    assert chosen[1] == 'Omar T. Nasser'


def test_the_fullest_form_is_kept_when_another_page_prints_all_its_words():
    chosen = identity._fullest_corroborated(prints((1, 'Omar Tariq Nasser'), (2, 'Omar T. Nasser'), (3, 'OMAR TARIQ NASSER')))
    assert chosen[1] in ('Omar Tariq Nasser', 'OMAR TARIQ NASSER')


def test_one_page_alone_cannot_confirm_itself():
    assert identity._fullest_corroborated(prints((1, 'Omar T. Nasser'))) is None


def test_a_middle_name_only_one_page_prints_loses_to_the_shorter_form():
    chosen = identity._fullest_corroborated(prints((1, 'Lena Marie Ortiz'), (2, 'Lena Ortiz')))
    assert chosen[1] == 'Lena Ortiz'


def test_a_number_label_takes_the_word_before_it_whatever_that_word_is():
    for line, name in (('Omar T. Nasser Policy No: 9', 'Omar T. Nasser'), ('Lena Ortiz Claim Number: 7', 'Lena Ortiz'), ('Noor Haddad Group No.: 1', 'Noor Haddad'),
                       ('Ann Lee ID: 55', 'Ann Lee')):
        assert identity._cut_at_next_label(line) == name
