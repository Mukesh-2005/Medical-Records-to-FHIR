"""Phase 4, item 2, round 3, item 3: T1 (CHANGE6_T1) in the real tools/stage1_pages.py, on invented page records (marks MT6 of docs/phase4_item2_blank_pages_design.md)."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools'))
import stage1_pages as S

HEADER = 'Riverside Medical Center - Patient Record\nConfidential health information page'


def rec(text, ink, source='text_layer', conf=None):
    return dict(text=text, text_source=source, inked_block_ratio=ink, ocr_mean_conf=conf)


def packet(n=6, own=None, ink=0.0005):
    """n pages, each with the header; page 1 has `own` text of its own (None: only the header) and image ink `ink`; the others are full pages."""
    recs = [rec(HEADER + ('\n' + own if own else ''), ink)]
    recs += [rec(HEADER + '\nSodium 140 mmol/L measured on this page of the record, with a long body of text.', 0.2) for _ in range(n - 1)]
    return recs


def verdicts(recs, monkeypatch, t1):
    monkeypatch.setenv('CHANGE6_T1', t1)
    chrome = S.packet_chrome(recs)
    return [S.detect_blank(r, chrome)['is_blank'] for r in recs]


def test_a_header_only_page_is_blank_with_t1_and_not_today(monkeypatch):
    recs = packet()
    assert verdicts(recs, monkeypatch, '0')[0] is False and verdicts(recs, monkeypatch, '1')[0] is True
    assert verdicts(recs, monkeypatch, '1')[1:] == [False] * 5                      # the full pages stay content


def test_a_page_with_ten_characters_of_its_own_is_not_blank(monkeypatch):
    assert verdicts(packet(own='Sodium 140 mmol/L'), monkeypatch, '1')[0] is False


def test_four_pages_or_no_repeated_line_behave_as_today(monkeypatch):
    short = packet(n=4)
    assert verdicts(short, monkeypatch, '1') == verdicts(short, monkeypatch, '0')
    plain = [rec('x' * 40 + str(i) * 30, 0.0005) for i in range(6)]
    assert verdicts(plain, monkeypatch, '1') == verdicts(plain, monkeypatch, '0')


def test_an_inked_page_with_only_a_header_is_not_blank(monkeypatch):
    assert verdicts(packet(ink=0.05), monkeypatch, '1')[0] is False                  # the image test still says content


def test_the_switch_is_on_by_default_and_off_equals_today(monkeypatch):
    recs = packet()
    monkeypatch.delenv('CHANGE6_T1', raising=False)
    assert S.packet_chrome(recs)                                                       # on by default (the owner's decision, MT4 recorded as missed)
    monkeypatch.setenv('CHANGE6_T1', '0')
    assert S.packet_chrome(recs) == set()
    assert [S.detect_blank(r)['is_blank'] for r in recs] == [S.detect_blank(r, S.packet_chrome(recs))['is_blank'] for r in recs]
