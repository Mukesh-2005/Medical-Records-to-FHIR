"""The text-layer rule (tools/text_layer.py) on small PDFs made for these tests; no packet is read and OCR is not run."""
import io
import os
import sys

import pymupdf
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import text_layer as TL

LINE = 'alpha bravo charlie delta echo'


def page(lines=5, picture=None, pixels=(600, 800), invisible=False, rotate=0):
    doc = pymupdf.open()
    p = doc.new_page(width=600, height=800)
    for n in range(lines):
        p.insert_text((50, 100 + 20 * n), LINE, fontsize=11, render_mode=3 if invisible else 0)
    if picture:
        data = io.BytesIO()
        Image.new('L', pixels, 128).save(data, format='PNG')
        p.insert_image(pymupdf.Rect(picture), stream=data.getvalue(), keep_proportion=False)
    p.set_rotation(rotate)
    return doc[0]


def test_a_digital_page_uses_its_text_layer():
    p = page()
    assert TL.uses_text_layer(p)
    record = TL.layer_page(p)
    assert record['text'].split('\n') == [LINE] * 5 and record['n_words'] == 25 and record['source'] == 'text_layer'
    assert record['width'] == 2500 and all(0 <= w[0] < record['width'] and 0 <= w[1] < record['height'] for w in record['words'])


def test_too_few_visible_words_means_ocr():
    assert not TL.uses_text_layer(page(lines=3))                       # 15 words
    assert not TL.uses_text_layer(page(invisible=True))                # a scanner's hidden text


def test_a_large_real_picture_means_ocr_but_a_logo_or_placeholder_does_not():
    assert not TL.uses_text_layer(page(picture=(0, 0, 600, 800)))
    assert not TL.uses_text_layer(page(picture=(50, 300, 550, 500)))                   # 21% of the page
    assert TL.uses_text_layer(page(picture=(450, 20, 570, 90)))                        # a logo
    assert TL.uses_text_layer(page(picture=(0, 0, 600, 800), pixels=(1, 1)))           # an empty placeholder


def test_a_rotated_page_keeps_its_words_on_the_page():
    record = TL.layer_page(page(rotate=90))
    assert record['width'] > record['height']
    assert all(0 <= w[0] <= record['width'] and 0 <= w[1] <= record['height'] for w in record['words'])


def test_ocr_pages_are_marked_and_digital_pages_replaced(tmp_path):
    doc = pymupdf.open()
    digital = doc.new_page(width=600, height=800)
    for n in range(5):
        digital.insert_text((50, 100 + 20 * n), LINE, fontsize=11)
    doc.new_page(width=600, height=800)
    path = str(tmp_path / 'two.pdf')
    doc.save(path)
    out = TL.apply(path, [dict(page=1, text='ocr one'), dict(page=2, text='ocr two')])
    assert [p['source'] for p in out] == ['text_layer', 'ocr'] and out[1]['text'] == 'ocr two'
