"""Phase 4, round 7: the sheet for the hand labels (docs/phase4_round7_marks.md section 3, rule 4). Measuring only.

    python tools/ood/label_sheet_p4.py <out folder outside the repository>

Lists every accepted lab of run 49 that neither the key nor the planted-page rule can judge, once per different (page lines, name, value, unit), with the lines of the CLEAN page around it. No
candidate check is called. The sheet holds page words: it is written outside the repository and only counts are printed."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import blind_spot_p4 as BS
import judge_p4 as J

ABOVE, BELOW = 9, 1


def key_of_fact(kind, packet, f):
    return f'{kind}|{packet}|{f["fact_id"]}'


def page_lines(kind, p, f, clean_text):
    """The lines around the fact on the clean page: the page itself for a text set; for fax the clean PDF's line that holds the value."""
    if kind != 'fax':
        lines = p['pages'][f['page']]['text'].split('\n')
        n = p['pages'][f['page']]['text'][:f['span_start']].count('\n')
    else:
        lines = clean_text[f['page']]
        value = str(f['value'].get('value'))
        name = BS.squash(f['value'].get('name'))
        import difflib
        hits = [i for i, l in enumerate(lines) if value in l]
        n = max(hits or range(len(lines)), key=lambda i: difflib.SequenceMatcher(None, name, BS.squash(lines[i])).ratio())
    return lines[max(0, n - ABOVE):n + BELOW + 1], lines[n]


def clean_text_of(pdf, pages):
    import pymupdf
    out = {}
    with pymupdf.open(pdf) as doc:
        for n in pages:
            words = sorted((w for w in doc[n - 1].get_text('words')), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
            lines, cur, yc = [], [], None
            for w in words:
                y = (w[1] + w[3]) / 2
                if yc is None or abs(y - yc) <= 0.45 * (w[3] - w[1]):
                    cur.append(w)
                    yc = y if yc is None else yc
                else:
                    lines.append(cur)
                    cur, yc = [w], y
            if cur:
                lines.append(cur)
            out[n] = [' | '.join(w[4] for w in sorted(l, key=lambda w: w[0])) for l in lines]
    return out


def to_label():
    """-> [dict(id, sets, name, value, unit, line, lines, facts=[fact keys])], one per different clean line and reading."""
    groups = {}
    for kind in BS.KINDS:
        for p in BS.packets(kind):
            keyrows, foreign = BS.key_of(kind, p)
            acc = [f for f in p['facts'] if f['status'] == 'accepted' and f['kind'] == 'lab' and f['page'] not in foreign]
            need = [f for f in acc if keyrows is None or J.key_class(f, keyrows.get(f['page'], [])) is None]
            clean = {}
            if kind == 'fax' and need:
                clean = clean_text_of(str(p['run']['source']).replace('.fax.pdf', '.clean.pdf'), sorted({f['page'] for f in need}))
            packet = os.path.basename(p['folder'])
            for f in need:
                lines, line = page_lines(kind, p, f, clean)
                v = f['value']
                g = (' '.join(line.replace('|', ' ').split()), str(v.get('value')))
                entry = groups.setdefault(g, dict(sets=set(), name=v.get('name'), value=v.get('value'), unit=v.get('unit'), line=line, lines=lines, facts=[]))
                entry['sets'].add(kind)
                entry['facts'].append(key_of_fact(kind, packet, f))
    out = []
    for i, e in enumerate(groups.values(), 1):
        out.append(dict(id=i, sets=sorted(e['sets']), name=e['name'], value=e['value'], unit=e['unit'], line=e['line'], lines=e['lines'], facts=e['facts']))
    return out


if __name__ == '__main__':
    out = os.path.abspath(sys.argv[1])
    if os.path.commonpath([out, ROOT]) == ROOT:
        sys.exit('STOPPED: the sheet must lie outside the repository')
    os.makedirs(out, exist_ok=True)
    rows = to_label()
    json.dump(rows, open(os.path.join(out, 'to_label.json'), 'w', encoding='utf-8'), indent=1)
    print(len(rows), 'different rows to label;', sum(len(r['facts']) for r in rows), 'facts')
