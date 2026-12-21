"""docgen.pager - a small page-flow engine.  Text, headings, key/value grids and tables flow across pages; every fact registered
while writing is stamped with the page it landed on (needed for page-level provenance).

Continuation pages come in three kinds (style['cont']): 'compact' (small org + 'continued'), 'none' (NO title words, only a faint
patient line - the hard "headerless" case), 'full' (the whole letterhead again).
"""
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib.utils import simpleSplit
from reportlab.lib import colors
from common import FN

HEX = colors.HexColor


class Doc:
    W, H = letter
    BOTTOM = 70

    def __init__(self, st, first_top):
        self.st = st; self.L = st['ml']; self.R = self.W - st['mr']
        self.fam = st['fonts']; self.size = st['size']; self.lead = st['lead']
        self.col = {k: HEX(v) for k, v in st['colors'].items()}
        self.pages = [[]]; self.roles = ['first']; self.facts = []
        self.first_top = first_top
        self.cont_top = {'compact': 80, 'none': 52, 'full': first_top}[st['cont']]
        self.y = self.H - first_top
        self.repeat = None

    # ---- basics
    @property
    def pg(self): return len(self.pages)

    def op(self, *a): self.pages[-1].append(a)
    def text(self, x, y, s, fam, size, color=None, bold=False, italic=False, align='l'):
        self.op('text', x, y, FN(fam, bold, italic), size, s, color or colors.black, align)
    def line(self, x1, y1, x2, y2, w=0.5, color=None): self.op('line', x1, y1, x2, y2, w, color or self.col['rule'])
    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.6): self.op('rect', x, y, w, h, fill, stroke, lw)
    def space(self, h): self.y -= h

    def new_page(self):
        self.pages.append([]); self.roles.append('continuation'); self.y = self.H - self.cont_top
        if self.repeat: self.repeat()

    def ensure(self, h):
        if self.y - h < self.BOTTOM: self.new_page()

    def fact(self, facts):
        for f in facts or []: self.facts.append({**f, 'page': self.pg})

    def wrap(self, s, fam, size, width, bold=False): return simpleSplit(s, FN(fam, bold), size, width)

    # ---- blocks
    def heading(self, t):
        st = self.st; kind = st.get('heading', 'caps_rule')
        self.ensure(64); self.y -= 8
        self.text(self.L, self.y, t.upper() if kind == 'caps_rule' else t, self.fam['head'], self.size + (1.5 if kind != 'bold_only' else 0.5), self.col['primary'], bold=True)
        if kind != 'bold_only': self.line(self.L, self.y - 4, self.R, self.y - 4, 0.6)
        self.y -= 17

    def para(self, text, size=None, fam=None, lead=None, indent=0, bullet=None, gap=4, facts=None, color=None, bold=False, italic=False):
        size = size or self.size; fam = fam or self.fam['body']; lead = lead or self.lead
        width = self.R - self.L - indent - (12 if bullet else 0)
        lines = simpleSplit(text, FN(fam, bold, italic), size, width)
        keep = len(lines) * lead < (self.H - self.cont_top - self.BOTTOM) * 0.6
        if keep: self.ensure(len(lines) * lead)
        else: self.ensure(lead * 3)
        self.fact(facts)
        for i, ln in enumerate(lines):
            if not keep: self.ensure(lead)
            if bullet and i == 0: self.text(self.L + indent, self.y, bullet, fam, size, color)
            self.text(self.L + indent + (12 if bullet else 0), self.y, ln, fam, size, color, bold, italic); self.y -= lead
        self.y -= gap

    def kv(self, rows, boxed=True, label_w=92, col2_x=None, size=None):
        """rows: list of [(label, value), (label, value)] - a two-column identification block."""
        size = size or self.size; lead = size + 4.5; col2_x = col2_x or (self.L + (self.R - self.L) * 0.52)
        top = self.y + size
        self.ensure(len(rows) * lead + 12)
        top = self.y + size + 3
        from reportlab.pdfbase.pdfmetrics import stringWidth
        lw = [max([stringWidth(p[k][0] + ':', FN(self.fam['body'], True), size) for p in rows if len(p) > k] + [0]) + 12 for k in (0, 1)]
        for pairs in rows:
            for k, (lab, val) in enumerate(pairs):
                x = self.L + 6 if k == 0 else col2_x
                self.text(x, self.y, lab + ':', self.fam['body'], size, self.col['primary'], bold=True)
                self.text(x + max(lw[k], 60), self.y, val, self.fam['body'], size)
            self.y -= lead
        if boxed: self.rect(self.L, self.y + lead - size - 3 + 1, self.R - self.L, top - (self.y + lead - size - 3 + 1), None, self.col['rule'], 0.8)
        else: self.line(self.L, self.y + 4, self.R, self.y + 4, 0.6)
        self.y -= 8

    def table(self, cols, rows, size=None, fam=None, header=True, pad=2.6, stripe=True):
        """cols: [(title, width, align)]; rows: [dict(cells=[...], bold=False, colors={idx: color}, facts=[...])]"""
        st = self.st; size = size or self.size - 0.4; fam = fam or self.fam['body']; lead = size + 3.4
        xs = [self.L]
        for _, w, _ in cols: xs.append(xs[-1] + w)
        kind = st['table_rules']

        def draw_header():
            self.ensure(lead + 10)
            self.rect(self.L, self.y - 5, xs[-1] - self.L, lead + 3, self.col['zebra'] if kind != 'none' else None, None)
            for (t, w, al), x in zip(cols, xs):
                self._cell(x, w, t, fam, size, al, bold=True, color=self.col['primary'])
            self.y -= lead + 5
        if header: draw_header()
        prev_repeat = self.repeat
        if header and st['repeat_header']: self.repeat = draw_header
        for ri, row in enumerate(rows):
            wrapped = [simpleSplit(c, FN(fam, row.get('bold', False)), size, w - 8) or [''] for c, (_, w, _) in zip(row['cells'], cols)]
            h = max(len(w) for w in wrapped) * lead + pad * 2
            if self.y - h < self.BOTTOM: self.new_page()          # (repeat header is drawn by new_page when style asks for it)
            if stripe and kind == 'zebra' and ri % 2 == 1: self.rect(self.L, self.y - h + lead - pad + 1, xs[-1] - self.L, h, self.col['zebra'], None)
            for ci, ((t, w, al), x) in enumerate(zip(cols, xs)):
                yy = self.y - pad + 1
                for ln in wrapped[ci]:
                    self._cell(x, w, ln, fam, size, al, bold=row.get('bold', False), color=(row.get('colors') or {}).get(ci), y=yy); yy -= lead
            if kind == 'rules': self.line(self.L, self.y - h + lead - pad + 1, xs[-1], self.y - h + lead - pad + 1, 0.3, HEX('#cccccc'))
            self.fact(row.get('facts')); self.y -= h
        self.repeat = prev_repeat
        self.y -= 6

    def _cell(self, x, w, s, fam, size, align, bold=False, color=None, y=None):
        y = self.y if y is None else y
        if align == 'r': self.text(x + w - 5, y, s, fam, size, color, bold, align='r')
        elif align == 'c': self.text(x + w / 2, y, s, fam, size, color, bold, align='c')
        else: self.text(x + 4, y, s, fam, size, color, bold)

    # ---- output
    def save(self, path, header_info, footer_left, title):
        st = self.st; total = len(self.pages)
        c = canvas.Canvas(path, pagesize=letter); c.setTitle(title)
        for pn, ops in enumerate(self.pages, 1):
            self._header(c, header_info, pn, self.roles[pn - 1])
            for o in ops: self._draw(c, o)
            self._footer(c, footer_left, pn, total)
            c.showPage()
        c.save()
        return total

    def _draw(self, c, o):
        if o[0] == 'text':
            _, x, y, f, s, t, col, al = o; c.setFont(f, s); c.setFillColor(col)
            {'l': c.drawString, 'r': c.drawRightString, 'c': c.drawCentredString}[al](x, y, t)
        elif o[0] == 'line':
            _, x1, y1, x2, y2, w, col = o; c.setLineWidth(w); c.setStrokeColor(col); c.line(x1, y1, x2, y2)
        elif o[0] == 'rect':
            _, x, y, w, h, fill, stroke, lw = o
            if fill is not None: c.setFillColor(fill)
            if stroke is not None: c.setStrokeColor(stroke); c.setLineWidth(lw)
            c.rect(x, y, w, h, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)

    def _header(self, c, info, pn, role):
        st, H, W, L, R = self.st, self.H, self.W, self.L, self.R
        pri, acc = self.col['primary'], self.col['accent']
        full = (role == 'first') or st['cont'] == 'full'
        body, head = self.fam['body'], self.fam['head']
        if full:
            title = info['title'] + ('' if role == 'first' else '  (cont.)')
            if st['header'] == 'banner':
                c.setFillColor(pri); c.rect(0, H - 70, W, 70, stroke=0, fill=1)
                c.setFillColor(HEX(st['colors']['band_text'])); c.setFont(FN(head, True), 19); c.drawString(L, H - 38, info['org'])
                c.setFont(FN(body), 8.3); c.drawString(L, H - 54, info['addr'])
                c.setFont(FN(head, True), 10.5); c.drawRightString(R, H - 38, title); c.setFont(FN(body), 8.5); c.drawRightString(R, H - 54, info.get('right', ''))
            elif st['header'] == 'boxed':
                c.setFillColor(pri); c.setFont(FN(head, True), 19); c.drawCentredString(W / 2, H - 52, info['org'])
                c.setFillColor(colors.black); c.setFont(FN(body), 8.5); c.drawCentredString(W / 2, H - 66, info['addr'])
                c.setStrokeColor(pri); c.setLineWidth(2); c.line(L, H - 74, R, H - 74); c.setLineWidth(0.5); c.line(L, H - 77, R, H - 77)
                c.setFillColor(colors.black); c.setFont(FN(head, True), 13.5); c.drawCentredString(W / 2, H - 98, title)
            else:
                c.setFillColor(pri); c.setFont(FN(head, True), 15); c.drawString(L, H - 44, info['org'])
                c.setFillColor(colors.black); c.setFont(FN(body), 8); c.drawString(L, H - 57, info['addr'])
                c.setFillColor(acc); c.setFont(FN(head, True), 11.5); c.drawRightString(R, H - 44, title)
                c.setFillColor(colors.black); c.setFont(FN(body), 8); c.drawRightString(R, H - 57, info.get('right', ''))
                c.setStrokeColor(acc); c.setLineWidth(1.6); c.line(L, H - 66, R, H - 66)
        elif st['cont'] == 'compact':
            c.setFillColor(pri); c.setFont(FN(head, True), 11); c.drawString(L, H - 42, info['org'].upper())
            c.setFillColor(colors.black); c.setFont(FN(body), 9); c.drawRightString(R, H - 42, info['title'] + ' (continued)')
            c.setStrokeColor(pri); c.setLineWidth(1); c.line(L, H - 48, R, H - 48)
            c.setFont(FN(body), 8.8); c.drawString(L, H - 63, info['patient_line'])
        else:   # 'none': no organisation, no title - only a faint patient line
            c.setFillColor(HEX('#777777')); c.setFont(FN(body), 7.6); c.drawString(L, H - 32, info['patient_line'])

    def _footer(self, c, left, pn, total):
        st, W, L, R = self.st, self.W, self.L, self.R
        c.setStrokeColor(HEX('#999999')); c.setLineWidth(0.5); c.line(L, 56, R, 56)
        c.setFillColor(HEX('#555555')); c.setFont(FN(self.fam['body']), 7.8); c.drawString(L, 44, left)
        marker = st['marker'].format(x=pn, y=total)
        c.drawRightString(R, 44, marker)
        c.setFont(FN(self.fam['body'], italic=True), 7.2); c.drawString(L, 33, 'CONFIDENTIAL - protected health information. Synthetic data for testing only.')
