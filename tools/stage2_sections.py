"""Stage 2, shared by narrative documents: turn the pages of one document into (header block, headed sections).
Steps: rebuild visual rows; drop running headers/footers; spot headings; keep a section open across page breaks.
Nothing here depends on a layout. Headings are classified by general medical wording supplied by the caller."""
import re, difflib, collections
import numpy as np
import stage2_layout as L

BULLET_WORDS = ('e', 'o', '¢', '©', '®', '°', '•', '»', '«')


def is_bullet(w):
    return not re.search(r'[A-Za-z0-9]', w) or w.strip('“”‘’"\'*.|-_') in BULLET_WORDS or bool(re.fullmatch(r'\d{1,2}[.,)]', w))


def squash(s): return re.sub(r'[^a-z]', '', s.lower())


def about(s, word, floor=0.8):
    """Does the squashed heading contain this word, allowing a few OCR errors?"""
    if word in s: return True
    n = len(word)
    if n < 6: return False
    return any(difflib.SequenceMatcher(None, s[i:i + m], word, autojunk=False).ratio() >= floor for m in (n - 1, n, n + 1) for i in range(0, max(len(s) - m + 1, 0)))


def page_rows(page):
    """Visual rows of one OCR page: x of the first word, whether it starts with a bullet, the cleaned text and cells."""
    words = L.words_of(page); slope = L.skew_slope(words); out = []
    for row in L.rows_of(words, slope=slope):
        ws = L.row_words(row); k = 0
        while k < len(ws) and is_bullet(ws[k]['text']): k += 1
        core = ws[k:]
        while core and not re.search(r'[A-Za-z0-9)%]', core[-1]['text']): core = core[:-1]
        if not core: continue
        ids = {id(w) for w in core}
        cells = [' '.join(w['text'] for w in c if id(w) in ids) for c in row]
        out.append(dict(x=ws[0]['x'], tx=core[0]['x'], bullet=k > 0, numbered=any(re.fullmatch(r'\d{1,2}[.,)]', w['text']) for w in ws[:k]),
                        text=' '.join(w['text'] for w in core), cells=[c for c in cells if c], words=core, v=float(np.mean([w['cy'] - slope * w['cx'] for w in ws])),
                        conf=float(np.mean([w['conf'] for w in core])), low=float(min(w['conf'] for w in core)), fy=float(np.mean([w['cy'] for w in ws])) / page['height'], page=page['page']))
    return out, slope


def strip_furniture(pages):
    """Running headers and footers: lines at the top or bottom of a page that carry page furniture or repeat on another page."""
    mask = lambda t: re.sub(r'\d', '9', squash_all(t))
    squash_all = lambda t: re.sub(r'[^a-z0-9]', '', t.lower())
    edges = [rows[:3] + rows[-3:] for rows in pages]
    out = []
    for n, rows in enumerate(pages):
        keep = []
        for i, r in enumerate(rows):
            top, bottom = i < 3, i >= len(rows) - 3
            drop = False
            if top or bottom:
                t = r['text']
                if bottom and re.search(r'confidential|synthetic|pa[gp]e\s*\S{1,3}\s*[o0]f|(?<![\d/])\d{1,2}\s*/\s*\d{1,2}\s*$', t, re.I): drop = True
                elif n > 0 and top and re.search(r'\bcontinued\b|\(cont|\bdob\b|date of birth|\bmrn\b|patient\s*id', t, re.I): drop = True
                elif any(abs(r['fy'] - o['fy']) < 0.012 and difflib.SequenceMatcher(None, mask(t), mask(o['text']), autojunk=False).ratio() >= 0.7 for m, e in enumerate(edges) if m != n for o in e):
                    drop = n > 0 or bottom                           # repeated text counts as furniture only at the same height on the page: lists that run over a page repeat too
            if not drop: keep.append(r)
        out.append(keep)
    return out


ABBREVIATIONS = ('pmh', 'pmhx', 'psh', 'pshx')                         # standard clinical short headings: past medical / surgical history


def looks_like_heading(r, below):
    """A heading we cannot name: short, all capitals, alone on its line, and the line under it is indented. Whatever follows must not be
    filed under the section before it (a past illness listed as today's diagnosis would be a serious error)."""
    letters = re.sub(r'[^A-Za-z]', '', r['text'])
    return (not r['bullet'] and len(letters) >= 3 and letters.upper() == letters and len(r['cells']) == 1 and len(r['text'].split()) <= 5 and not re.search(r'\d', r['text'])
            and below is not None and below['tx'] > r['tx'] + 15)


def heading_of(r, classify, usual_height=0.0):
    """Category of a heading row, or None when the row is ordinary content."""
    t = r['text']; letters = re.sub(r'[^A-Za-z]', '', t)
    if letters.upper() == letters and letters.lower() in ABBREVIATIONS and len(r['cells']) == 1: return classify(letters.lower())
    if r['bullet'] or len(letters) < 6 or len(t.split()) > 7 or re.search(r'\d', t) or t.rstrip().endswith('.'): return None
    upper = sum(c.isupper() for c in letters) / len(letters)
    if t.lower().startswith('no ') or (upper < 0.7 and len(t.split()) > 4): return None        # "No new medications were prescribed" is content, not a heading
    if upper < 0.7:                                             # mixed capitals: a heading is either in Title Case or set larger than the body text
        title = all(w[0].isupper() for w in (re.sub('[^A-Za-z]', '', x) for x in t.split()) if len(w) >= 4)
        taller = usual_height and np.median([w['h'] for w in r['words']]) >= 1.2 * usual_height
        if not (title or taller): return None
    cat = classify(squash(t))
    if cat and (upper >= 0.7 or len(r['cells']) == 1): return cat
    if upper >= 0.9 and len(r['cells']) == 1 and sum(len(w) >= 4 for w in t.split()) >= 2: return 'other'
    return None


def noisy_heading(r, classify):
    """A heading with fax noise beside it ("RESULTS | ip | elite"): keep only the words read with confidence and look again."""
    lead = []
    for w in r['words']:
        if w['conf'] < 75 or not w['text'].isupper(): break
        lead.append(w)
    rest = r['words'][len(lead):]
    if not lead or not rest or len(lead) > 4 or any(w['conf'] >= 75 and len(re.sub('[^A-Za-z]', '', w['text'])) > 2 for w in rest): return None
    t = ' '.join(w['text'] for w in lead); letters = re.sub('[^A-Za-z]', '', t)
    return classify(squash(t)) if len(letters) >= 6 and letters.upper() == letters and not re.search(r'\d', t) else None


def split(pages, classify, hint=None, mend_headings=False):
    """pages = OCR page records of one document in order -> (header rows of page 1, [dict(cat, heading, rows)]).
    hint(row_text, current_category) may name a section from its CONTENT (a table header, a stock phrase) when the heading itself was not readable."""
    per_page = strip_furniture([page_rows(p)[0] for p in pages])
    header = []; sections = []
    heights = [w['h'] for rows in per_page for r in rows for w in r['words']]; usual = float(np.median(heights)) if heights else 0.0
    for n, rows in enumerate(per_page):
        for i, r in enumerate(rows):
            cat = heading_of(r, classify, usual)
            if not cat and mend_headings: cat = noisy_heading(r, classify)
            if not cat and sections and looks_like_heading(r, rows[i + 1] if i + 1 < len(rows) else None): cat = 'other'
            now = sections[-1]['cat'] if sections else None
            found = hint(' | '.join(r['cells']), now) if hint and not cat else None
            if cat: sections.append(dict(cat=cat, heading=r['text'], rows=[], row=r))
            elif found and found != now: sections.append(dict(cat=found, heading='(not readable)', rows=[r]))
            elif sections: sections[-1]['rows'].append(r)
            elif n == 0: header.append(r)
    return header, sections


def after_gap(rows):
    """Rows that follow an unusually large vertical gap inside one section: a heading may have been lost there. Returns their ids."""
    steps = [b['v'] - a['v'] for a, b in zip(rows, rows[1:]) if a['page'] == b['page']]
    if len(steps) < 2: return set()
    usual = float(np.percentile(steps, 35)); out = set(); lost = False
    for a, b in zip(rows, rows[1:]):
        if a['page'] != b['page']: lost = False
        elif b['v'] - a['v'] > 1.45 * usual: lost = True
        if lost: out.add(id(b))
    return out


def list_items(rows):
    """Rows of a list section -> items. A line without a bullet that is indented past the bullets and runs on from the line above is its continuation."""
    bullets = [r['x'] for r in rows if r['bullet']]; margin = float(np.median(bullets)) if bullets else None
    items = []
    for r in rows:
        runs_on = items and not r['bullet'] and (r['text'][:1].islower() or items[-1]['text'].rstrip().endswith(('/', ',', '-'))) and (margin is None or r['x'] > margin + 15)
        if runs_on:
            items[-1]['text'] += ' ' + r['text']; items[-1]['rows'].append(r)
        else: items.append(dict(text=r['text'], rows=[r], page=r['page']))
    return items
