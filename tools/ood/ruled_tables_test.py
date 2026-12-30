"""Drawn ruled tables and drawn pages with dark heading bars, through the whole pipeline (marks T4 and T5 of docs/phase4_ruled_lines_design.md).

Run by the owner's seed:  python tools/ood/ruled_tables_test.py --seed N            (second try, CHANGE8_ROWS)
                          python tools/ood/ruled_tables_test.py --seed N --rapid    (third try, CHANGE9_RAPID: marks R4 and R5 of docs/phase4_rapid_rows_design.md)
The seed decides the values, test names, fonts, sizes, row heights, shading, scan noise and tilt. Nothing is drawn from any packet.
Each set of pages is saved as a picture-only PDF and run through src/run.py once, with CHANGE8_ROWS on. "Without the fix" = the facts of the normal
reading, which the switch does not change (mark T3); "with" = those and the added rows. Per drawn row, by the place of the value on the page:
  correct  at least one lab or vital fact stands on the row, and every one has exactly the drawn value
  wrong    a fact on the row has another value (a lab fact on no drawn row counts as one more wrong value)
  missed   no fact on the row
T4: at least 90% correct with the fix, all styles together, and no more wrong values than without it. T5: the pages with dark bars and no table get
no added row."""
import argparse
import functools
import json
import os
import random
import re
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')]

STYLES = ('thin', 'thick', 'dotted', 'faxed')
PAGES, ROWS, BAR_PAGES = 5, 12, 10                        # per style: 60 values, 240 in all
W, H = 1275, 1650                          # a letter page at 150 dpi
NAMES = ('Sodium', 'Potassium', 'Chloride', 'Bicarbonate', 'Urea', 'Creatinine', 'Glucose', 'Calcium', 'Magnesium', 'Phosphate', 'Albumin',
         'Total protein', 'Bilirubin', 'Base excess', 'Anion gap', 'Lactate', 'Ferritin', 'Transferrin', 'Haemoglobin', 'Platelet count',
         'White cell count', 'Sodium change', 'Osmolar gap', 'Fluid balance')
UNITS = ('mmol/L', 'g/dL', 'U/L', 'mg/dL', 'umol/L', 'ng/mL', 'g/L', 'fL', 'pg', '%')
FONTS = ('arial.ttf', 'times.ttf', 'cour.ttf', 'calibri.ttf', 'verdana.ttf')
SHAPES = ('d.d', '-d.d', 'ddd', '-dd', 'd.dd', 'ddd.d')          # one-decimal, negative, whole, negative whole, two decimals, long
HEADINGS = ('ASSESSMENT', 'PLAN', 'EXAMINATION', 'INVESTIGATIONS', 'PRESENTING COMPLAINT', 'REPORTED BY', 'MANAGEMENT', 'PROGRESS')
SENTENCES = ('Seen on the ward this morning and comfortable at rest.', 'Sodium was {a} mmol/L yesterday and will be repeated in {b} days.',
             'Pulse {a} and regular, temperature {b}.1 at the last round.', 'Creatinine {a} umol/L', 'Potassium {b}.7 mmol/L', 'Glucose {b}.1 mmol/L before breakfast',
             'Walked {a} metres with one helper.', 'Continue the present treatment and review in {b} weeks.', 'No new concerns were raised by the family.')


def draw_value(rng, shape):
    """A value of this shape that holds a 1 or a 7 and does not start with 0 before other digits."""
    while True:
        text = ''.join(rng.choice('0123456789') if c == 'd' else c for c in shape)
        if ('1' in text or '7' in text) and not re.match(r'-?0\d', text):
            return text


def _font(name, size):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


def _rule(draw, a, b, width, dotted):
    if not dotted:
        draw.line([a, b], fill=0, width=width)
        return
    across = a[1] == b[1]
    for at in range(a[0] if across else a[1], b[0] if across else b[1], 6):
        x, y = (at, a[1]) if across else (a[0], at)
        draw.rectangle([x, y, x + 1, y + 1], fill=0)


def draw_page(rng, style):
    """-> (grey picture, rows). A row: name, value, top, bottom, name_right (all in pixels of the 150 dpi page)."""
    img = Image.new('L', (W, H), 255)
    draw = ImageDraw.Draw(img)
    font = _font(rng.choice(FONTS), rng.randint(19, 24))
    width = {'thin': 1, 'thick': 4, 'dotted': 2, 'faxed': 2}[style]
    height = rng.randint(46, 62)
    left, top = rng.randint(80, 120), rng.randint(180, 260)
    columns = [left, left + 420, left + 610, left + 790, left + 1040]
    bottom = top + height * (ROWS + 1)
    if rng.random() < 0.5:
        draw.rectangle([left, top, columns[-1], top + height], fill=215)
    for i, head in enumerate(('Test', 'Result', 'Units', 'Range')):
        draw.text((columns[i] + 12, top + height // 2), head, font=font, fill=0, anchor='lm')
    rows = []
    for n, name in enumerate(rng.sample(NAMES, ROWS), start=1):
        y = top + height * n
        value = draw_value(rng, SHAPES[(n - 1) % len(SHAPES)])
        low = rng.randint(2, 60)
        for i, cell in enumerate((name, value, rng.choice(UNITS), f'{low}.0 - {low + rng.randint(3, 40)}.0')):
            draw.text((columns[i] + 12, y + height // 2), cell, font=font, fill=0, anchor='lm')
        rows.append(dict(name=name, value=value, top=y, bottom=y + height, name_right=columns[1]))
    for n in range(ROWS + 3):
        if n <= ROWS + 1:
            _rule(draw, (left, top + height * n), (columns[-1], top + height * n), width, style == 'dotted')
    for x in columns:
        _rule(draw, (x, top), (x, bottom), width, style == 'dotted')
    if style == 'faxed':
        img = faxed(img, rng)
    return img, rows


def faxed(img, rng):
    """A poor fax: a coarser scan, a slight tilt, specks, and black and white only."""
    small = img.resize((W * 2 // 3, H * 2 // 3), Image.BILINEAR).resize((W, H), Image.BILINEAR)
    turned = small.rotate(rng.uniform(-0.6, 0.6), resample=Image.BILINEAR, fillcolor=255)
    a = np.asarray(turned).copy()
    noise = np.random.default_rng(rng.randrange(2 ** 32)).random(a.shape)
    a[noise < 0.002] = 0
    a[noise > 0.998] = 255
    return Image.fromarray(np.where(a < 170, 0, 255).astype(np.uint8))


def draw_bar_page(rng, fax):
    """A page of plain text under dark heading bars, white print on the bars, and no table."""
    img = Image.new('L', (W, H), 255)
    draw = ImageDraw.Draw(img)
    name, size = rng.choice(FONTS), rng.randint(19, 24)
    font, tall = _font(name, size), size + 22
    left, right, dark = rng.randint(60, 120), W - rng.randint(60, 120), rng.randint(0, 110)
    y = rng.randint(50, 90)
    draw.rectangle([left - 30, y, right + 30, y + tall + 20], fill=dark)
    draw.text((left, y + tall // 2 + 10), 'Progress record (continued)', font=font, fill=255, anchor='lm')
    draw.text((right, y + tall // 2 + 10), f'No: {rng.randint(100000, 999999)} | {rng.randint(1, 28)}-{rng.randint(10000, 99999)}', font=font, fill=255, anchor='rm')
    y += tall + 50
    for heading in rng.sample(HEADINGS, rng.randint(3, 5)):
        draw.rectangle([left, y, right, y + tall], fill=dark)
        draw.text((left + 14, y + tall // 2), heading, font=font, fill=255, anchor='lm')
        y += tall + 14
        for text in rng.sample(SENTENCES, rng.randint(2, 5)):
            draw.text((left, y), text.format(a=rng.randint(60, 180), b=rng.randint(3, 9)), font=font, fill=0)
            y += size + 14
        y += 16
    return faxed(img, rng) if fax else img


def score(rows, facts):
    """One page. rows: its drawn rows; facts: [(value, box in pixels of the enlarged picture or None, was it added)]. -> {'off': Counter-like, 'on': ...}."""
    out = {}
    for mode in ('off', 'on'):
        count, placed = dict(correct=0, wrong=0, missed=0), 0
        use = [(value, box) for value, box, added in facts if mode == 'on' or not added]
        for row in rows:
            here = [value for value, box in use if box and row['top'] * 2 <= (box[1] + box[3]) / 2 < row['bottom'] * 2]
            placed += len(here)
            count['missed' if not here else 'correct' if all(v == row['value'] for v in here) else 'wrong'] += 1
        count['wrong'] += len(use) - placed
        out[mode] = count
    return out


def pipeline(pdf, out, switch='CHANGE8_ROWS'):
    """Run the whole pipeline on one PDF, the switch on. -> {page: [(value, box, added)]} of its lab and vital facts."""
    from extractor import rapid_rows, ruled_rows
    env = dict(os.environ, CHANGE7_J2='0', **{switch: '1'})
    done = subprocess.run([sys.executable, os.path.join(ROOT, 'src', 'run.py'), pdf, '--out', out, '--no-validate'], env=env, capture_output=True, text=True)
    folder = next((os.path.join(out, d) for d in os.listdir(out) if os.path.isfile(os.path.join(out, d, 'run.json'))), None) if os.path.isdir(out) else None
    read = lambda name: json.load(open(os.path.join(folder, name), encoding='utf-8'))
    if done.returncode or folder is None or read('run.json')['failures']:
        raise SystemExit(f'the pipeline failed on {os.path.basename(pdf)}: exit {done.returncode} {done.stderr[-300:]}')
    words = {p['page']: p['words'] for p in read('ocr_pages.json')['pages']}
    facts = {}
    for f in read('facts.json'):
        if f['kind'] in ('lab', 'vital'):
            added = f['text_source'] in (ruled_rows.SOURCE, rapid_rows.SOURCE)
            box = f['value']['box'] if added else ruled_rows.value_box(SimpleNamespace(**f), words[f['page']])
            facts.setdefault(f['page'], []).append((str(f['value'].get('value')), box, added))
    return facts


def run(seed, folder, pipeline=pipeline):
    os.makedirs(folder, exist_ok=True)

    def through(name, pictures):
        pdf = os.path.join(folder, f'{name}.pdf')
        pictures[0].save(pdf, save_all=True, append_images=pictures[1:], resolution=150)
        return pipeline(pdf, os.path.join(folder, name))

    totals = {}
    for style in STYLES:
        rng = random.Random(f'{seed}-{style}')
        pages = [draw_page(rng, style) for _ in range(PAGES)]
        facts = through(style, [picture for picture, _ in pages])
        totals[style] = {mode: dict(correct=0, wrong=0, missed=0) for mode in ('off', 'on')}
        for n, (_, rows) in enumerate(pages, 1):
            for mode, count in score(rows, facts.get(n, [])).items():
                for k, v in count.items():
                    totals[style][mode][k] += v
    rng = random.Random(f'{seed}-bars')
    bars = through('bars', [draw_bar_page(rng, fax=n % 2 == 1) for n in range(BAR_PAGES)])
    return totals, sum(added for page in bars.values() for _, _, added in page)


def report(seed, totals, bar_rows):
    """-> (lines of text, T4 met, T5 met)."""
    out = [f'seed {seed}: {PAGES} pages of {ROWS} rows per style', 'style      off: correct wrong missed   on: correct wrong missed']
    sums = {mode: dict(correct=0, wrong=0, missed=0) for mode in ('off', 'on')}
    for style, c in totals.items():
        out.append(f"{style:8s} {c['off']['correct']:14d} {c['off']['wrong']:5d} {c['off']['missed']:6d}   {c['on']['correct']:11d} {c['on']['wrong']:5d} {c['on']['missed']:6d}")
        for mode in sums:
            for k in sums[mode]:
                sums[mode][k] += c[mode][k]
    n = len(totals) * PAGES * ROWS
    share = sums['on']['correct'] / n
    t4, t5 = share >= 0.9 and sums['on']['wrong'] <= sums['off']['wrong'], bar_rows == 0
    out.append(f"all: correct {sums['off']['correct']} -> {sums['on']['correct']} of {n} ({100 * share:.1f}%), wrong {sums['off']['wrong']} -> {sums['on']['wrong']}")
    out.append(f'pages with dark bars and no table: {bar_rows} rows added on {BAR_PAGES} pages')
    out.append(f"T4 at least 90% correct and no more wrong values: {'met' if t4 else 'MISSED'}; T5 no row added under dark bars: {'met' if t5 else 'MISSED'}")
    return out, t4, t5


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    import paths
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, required=True)
    ap.add_argument('--rapid', action='store_true')
    a = ap.parse_args()
    seed = a.seed
    folder = paths.get('runs', 'p4_rapid' if a.rapid else 'p4_rows', 'drawn', f'seed_{seed}')
    if os.path.exists(folder):
        raise SystemExit('this seed has been run already')
    lines, _, _ = report(seed, *run(seed, folder, functools.partial(pipeline, switch='CHANGE9_RAPID') if a.rapid else pipeline))
    with open(os.path.join(folder, 'result.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
