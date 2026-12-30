"""Phase 4, round 3, item 3: the helpers of tools/ood/d1_hand_sheet.py on invented text and rows."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import d1_hand_sheet as H


def test_where_printed_finds_the_first_dated_line_above_and_stops_at_a_blank():
    text = 'Collected 2021-03-04\nTest Result\nSodium 140 mmol/L'
    assert H.where_printed(text, 2) == (2, 'Collected 2021-03-04')
    assert H.where_printed('Collected 2021-03-04\n\nSodium 140 mmol/L', 2) is None
    assert H.where_printed('Specimen collected: 06/03/2026 22:14\nSodium 140 mmol/L', 1)[0] == 1          # a date form the reader skips still counts as a printed date


def test_merge_shows_an_own_clean_and_spliced_repeat_once():
    mk = lambda s, src, page: dict(set=s, source=src, packet='p' + str(page), pdf=f'D:\\x\\{s}\\{src}.pdf', page=page, name='Sodium', value='140 mmol/L', date='2021-03-04', where=f'page {page}')
    rows = H.merge([mk('own_clean', 'A', 4), mk('own_clean', 'B', 9)], [mk('spliced', 'A', 6), mk('spliced', 'C', 2)])
    assert [r['set'] for r in rows] == ['own clean + spliced', 'own clean', 'spliced only']
    assert rows[0]['page'] == '4 / 6' and 'spliced: page 6' in rows[0]['where']
    assert 'own clean: D:' in rows[0]['pdf'] and 'spliced: D:' in rows[0]['pdf']
