"""Phase 4, blank pages: the rules of tools/ood/blank_sim_p4.py on invented page images and text."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'src'))
sys.path.insert(0, os.path.join(HERE, 'tools'))
sys.path.insert(0, os.path.join(HERE, 'tools', 'ood'))
import blank_sim_p4 as B


def page(header=True, body=False, shift=0, n=0):
    a = np.full((320, 240), 255, np.uint8)
    if header:                                                      # a running header: text-like strokes (a solid band would be its own background)
        for x in range(16, 224, 8):
            a[16 + shift:48 + shift, x:x + 3] = 0
    if body:                                                        # content differs from page to page: its rows move with the page number
        top = 96 + 16 * (n % 7)
        for x in range(32, 200, 8):
            a[top:top + 64, x:x + 3] = 0
    return a


def test_inked_blocks_matches_the_pipelines_ratio():
    a = page(body=True)
    assert abs(float(B.inked_blocks(a).mean()) - B.S1.ink_features(a)['inked_block_ratio']) < 1e-9


def test_a_header_only_page_is_content_today_and_blank_outside_the_chrome_mask():
    mats = [B.inked_blocks(page(body=(n % 5 != 0), n=n)) for n in range(10)]
    mask = B.chrome_mask(mats)
    header_only = mats[0]
    assert float(header_only.mean()) > B.S1.BLANK_INKED_BLOCKS
    assert B.ratio_outside(header_only, mask) < B.S1.BLANK_INKED_BLOCKS
    assert B.ratio_outside(mats[1], mask) > 10 * B.S1.BLANK_INKED_BLOCKS            # a page with a body keeps its ink


def test_a_header_that_shifts_one_block_between_pages_is_still_chrome():
    mats = [B.inked_blocks(page(body=True, shift=16 * (n % 2), n=n)) for n in range(10)]
    assert B.ratio_outside(B.inked_blocks(page(body=False, shift=16)), B.chrome_mask(mats)) < B.S1.BLANK_INKED_BLOCKS


def test_no_mask_for_a_short_packet_or_when_pages_differ_in_size():
    mats = [B.inked_blocks(page()) for _ in range(4)]
    assert not B.chrome_mask(mats).any()
    mixed = [B.inked_blocks(page()) for _ in range(5)] + [B.inked_blocks(np.full((160, 240), 255, np.uint8))]
    assert not B.chrome_mask(mixed).any()


def test_the_verdict_needs_both_signals():
    assert B.verdict(0.0, '', 90)
    assert B.verdict(0.0, None, None)
    assert not B.verdict(0.0, 'x' * 30, 90)
    assert B.verdict(0.0, 'x' * 30, 40)                      # OCR noise
    assert not B.verdict(0.2, '', 90)


def test_a_body_printed_the_same_on_most_pages_becomes_part_of_the_mask():
    """The stated risk: a form printed on 80% of the pages is chrome, so a blank copy of it is called blank."""
    mats = [B.inked_blocks(page(body=True, n=0)) for _ in range(10)]
    assert B.ratio_outside(mats[0], B.chrome_mask(mats)) < B.S1.BLANK_INKED_BLOCKS


def test_t1_reads_the_whole_page_image_but_not_the_repeated_text():
    """T1 (marks MT1 to MT5): the image ratio is today's (the header's ink counts); only the text without the repeated lines is read."""
    mats = [B.inked_blocks(page(body=(n % 5 != 0), n=n)) for n in range(10)]
    header_only = float(mats[0].mean())
    assert header_only > B.S1.BLANK_INKED_BLOCKS                                       # an image with a header's ink is not blank for T1 (nor today), whatever the text says
    assert not B.verdict(header_only, '', 90)
    low_ink = 0.002
    assert B.verdict(low_ink, '', 90)                                                  # the header text removed leaves nothing: blank, as today with a faint header
    assert not B.verdict(low_ink, 'a line of the page\'s own', 90)
