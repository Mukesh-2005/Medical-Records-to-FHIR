"""The count of missed facts of the second sealed set, on the INVENTED set of test_sealed_set2.py."""
import json
import re

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'ood'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import set2_missed as X
from test_sealed_set2 import PAGES, change, ran, small          # noqa: F401 (fixtures)
from test_sealed_tools import SECRET


def numbers(text, label):
    return [int(n) for n in re.search(rf'^{re.escape(label)} +([\d ]+)$', text, re.M).group(1).split()]


def test_missed_facts_add_up_and_nothing_private_is_shown(ran):
    folder, out, d = ran
    (out / 'result.txt').write_text('done')
    before = {p: p.stat().st_mtime_ns for p in out.rglob('*')}
    text = X.report(str(folder), str(out))
    assert numbers(text, 'total') == [66, 46, 6, 6] and numbers(text, 'lab_result') == [66, 46, 6, 6]
    assert numbers(text, 'page 11') == [6, 6, 6, 6] and numbers(text, 'scanned') == [12, 0, 0, 0] and numbers(text, 'not scanned') == [54, 46, 6, 6]
    assert f"page {PAGES} was not sent: held as another patient's. In the key it is another patient's page, not scanned, with 0 facts" in text
    assert '6  both are in the text, not listed under that name' in text
    assert SECRET not in text and 'ase' not in re.sub(r'set aside|these|nurse|base', '', text).replace('phase', '')
    assert before == {p: p.stat().st_mtime_ns for p in out.rglob('*')}


def test_a_page_set_aside_as_blank_is_named_and_its_facts_are_counted(ran):
    folder, out, d = ran
    (out / 'result.txt').write_text('done')
    pages = json.loads((d / 'extract_pages.json').read_text(encoding='utf-8'))
    pages[10].update(doc_id=None, fate='set aside: blank')
    (d / 'extract_pages.json').write_text(json.dumps(pages), encoding='utf-8')
    text = X.report(str(folder), str(out))
    assert re.search(r'page 11 was not sent: set aside as blank \(\d+ letters and digits were read on it\)\. In the key it is the packet patient\'s page, not scanned, with 6 facts', text)
    assert '6  page not sent to the LLM' in text


def test_it_runs_only_on_a_finished_unchanged_set(ran):
    folder, out, _ = ran
    with pytest.raises(X.K.Stop, match='no result yet'):
        X.report(str(folder), str(out))
    (out / 'result.txt').write_text('done')
    change(out / 'key_locked.json', stamp='x')
    with pytest.raises(X.K.Stop, match='was changed'):
        X.report(str(folder), str(out))


def test_where_a_fact_was_lost():
    page = dict(page=1, text='Sodium 140 mmol/L\nPotassium see note')
    listed = [dict(kind='lab_result', name='Sodium', value='14')]
    at = lambda name, value, sent={1}: X.WHERE.index(X.where(X.SD.key('lab_result', name, value), [name], page, listed, sent))
    assert [at('Sodium', '140', set()), at('Potassium', '4.1'), at('Chloride', '140'), at('Sodium', '140')] == [0, 1, 2, 3]
