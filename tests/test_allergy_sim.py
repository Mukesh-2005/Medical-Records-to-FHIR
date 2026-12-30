"""Phase 4, allergies: the rules of tools/ood/allergy_sim_p4.py on invented facts and text."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import allergy_sim_p4 as S
from records import Fact


class FakeNames:
    def __init__(self, drugs):
        self.drugs = drugs

    def which(self, key):
        return {'ingredient'} if key in self.drugs else {'substance'}


def fact(n, name, page, date=None, context='affirmed', marks=()):
    return Fact(fact_id=f'f{n}', kind='allergy', packet_id='p', doc_id='D1', page=page, span_start=n, span_end=n + 1, source_text=name, value=dict(name=name),
                date=date, context=context, marks=list(marks))


def test_generic_phrase_is_only_generic_words():
    assert S.generic_phrase('allergic disposition') and S.generic_phrase('allergy')
    assert not S.generic_phrase('allergic to penicillin') and not S.generic_phrase('peanut allergy') and not S.generic_phrase('')


def test_where_reads_a_label_on_the_line_before_a_block():
    text = 'ENCOUNTERS\nAllergies: Allergic disposition\n'
    start = text.index('Allergic')
    assert S.where(text, start, S.B.find_blocks(text)) == 'allergies'
    assert S.where('ENCOUNTERS\nVisit: Allergic disposition\n', 'ENCOUNTERS\nVisit: Allergic disposition\n'.index('Allergic'), S.B.find_blocks('ENCOUNTERS\nVisit: Allergic disposition\n')) != 'allergies'


def test_m1_merges_across_dates_and_pages_but_not_across_names_or_contexts():
    a, b, c = fact(1, 'Penicillin', 1, '2020-01-01'), fact(2, 'Penicillin', 1), fact(3, 'Penicillin', 4, '2021-05-05')
    other, family = fact(4, 'Latex', 1), fact(5, 'Penicillin', 2, context='family')
    known = {'D1'}
    assert len(S.group([a, b, c, other, family], known, S.mergeable_base, True)) == 5
    merged = S.group([a, b, c, other, family], known, S.mergeable_m1, False)
    assert sorted(len(g) for g in merged) == [1, 1, 3]


def test_statements_drug_qualified_before_unqualified_and_with_the_date_on_its_line():
    text = 'Allergies: NKDA 2020-03-04\nNo known allergies\nNo known drug allergies\n'
    found = [(k, d) for _, _, k, d in S.statements(text)]
    assert found == [('drug', '2020-03-04'), ('any', None), ('drug', None)]


def test_n1_covers_a_drug_by_a_drug_statement_not_a_food_and_respects_the_date():
    names = FakeNames({'cefdinir'})
    assert S.covered('drug', None, fact(1, 'Cefdinir', 1), names)
    assert not S.covered('drug', None, fact(2, 'Animal dander', 1), names)
    assert S.covered('any', None, fact(3, 'Animal dander', 1), names)
    assert not S.covered('any', '2019-01-01', fact(4, 'Latex', 1, '2021-01-01'), names)
    assert S.covered('any', '2022-01-01', fact(5, 'Latex', 1, '2021-01-01'), names)
    assert not S.covered('any', None, fact(6, 'Latex', 1, context='negated'), names)
