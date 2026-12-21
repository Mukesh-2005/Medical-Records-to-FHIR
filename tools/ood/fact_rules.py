"""Phase 2 Step 2.4: the fixed rules for comparing an extracted fact with a true (gold) fact. Fixed before any score (owner-approved
design, 2026-12-10). Used by the gold builder and by the scorer; NOT by any extractor (the naive baseline in tools/ and Step 2.5's
extractor must not import this file or reuse its patterns or lists; tools/ outside tools/ood cannot import tools/ood anyway).

Kinds: condition, medication, allergy, procedure, immunization, lab_result, vital_sign (lab results and vital signs are separate kinds).

Name    equal after: lowercase, punctuation to spaces, spaces collapsed, a trailing bracket tag such as "(disorder)" removed.
        A medicine is first cut before its first strength (a number followed by mg, mcg, ug, g, mL, L, unit(s), IU, mEq or %).
        No fuzzy matching. A looser "partial name" (every word of the shorter name, at least one of 4+ letters, is in the longer)
        is only counted on the side, never as a match.
Value   the number printed on the page, thousands commas removed, a point for the decimal. No tolerance (the gold is what is printed).
        Within 1% but not equal: counted as "close but wrong", never as a match.
Unit    equal after lowercasing, removing spaces, micro sign to u.
Date    compared as ISO dates; three printed styles are read (08/24/2026, Aug 24, 2026, 2026-08-24).
"""
import datetime
import re

KINDS = ('condition', 'medication', 'allergy', 'procedure', 'immunization', 'lab_result', 'vital_sign')
NUMERIC = ('lab_result', 'vital_sign')

STRENGTH = re.compile(r'(?<![\w.])\d+(?:[.,]\d+)?\s*(?:mg|mcg|ug|µg|g|ml|l|units?|iu|meq|%)(?![a-z])', re.I)
_TAG = re.compile(r'\s*\([a-z0-9 /,.\-]+\)\s*$', re.I)


def name_key(name, kind=None):
    s = (name or '').strip().lower()
    s = _TAG.sub('', s)
    if kind == 'medication':
        m = STRENGTH.search(s)
        if m:
            s = s[:m.start()]
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', s)).strip()


def name_tokens(name, kind=None):
    return set(name_key(name, kind).split())


def partial_name(a, b, kind=None):
    ta, tb = name_tokens(a, kind), name_tokens(b, kind)
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return bool(short) and short <= long_ and any(len(t) >= 4 for t in short) and ta != tb


def number(text):
    """The float in a printed number, or None."""
    if text is None:
        return None
    s = str(text).strip().replace('−', '-')
    s = re.sub(r'(?<=\d),(?=\d{3}(?!\d))', '', s)
    s = s.replace(',', '.')
    m = re.fullmatch(r'[<>]?\s*(-?\d+(?:\.\d+)?)', s)
    return float(m.group(1)) if m else None


def close_but_not_equal(a, b):
    x, y = number(a), number(b)
    return x is not None and y is not None and x != y and abs(x - y) <= 0.01 * max(abs(x), abs(y))


def unit_key(unit):
    return re.sub(r'\s+', '', (unit or '').lower().replace('µ', 'u').replace('μ', 'u'))


_STYLES = ('%m/%d/%Y', '%b %d, %Y', '%Y-%m-%d')


def iso_date(text):
    """ISO date of a printed date in one of the three styles (or an ISO timestamp), else None."""
    if not text:
        return None
    s = re.sub(r'\s+', ' ', str(text).strip())
    if re.match(r'\d{4}-\d{2}-\d{2}', s):
        s = s[:10]
    for style in _STYLES:
        try:
            return datetime.datetime.strptime(s, style).date().isoformat()
        except ValueError:
            pass
    return None


def date_forms(iso):
    """Every way the three styles print this date (lowercase), for finding it on a page."""
    d = datetime.date.fromisoformat(iso)
    mon = d.strftime('%b').lower()
    return {d.strftime('%m/%d/%Y'), f'{d.month}/{d.day}/{d.year}', d.isoformat(), f'{mon} {d.day:02d}, {d.year}', f'{mon} {d.day}, {d.year}'}
