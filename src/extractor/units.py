"""Units: is a printed token a unit, and which UCUM code is it? (Step 2.5b.)

Signal: a measurement prints its unit right after the number, and units follow UCUM: a code from the UCUM table, or a metric prefix plus a
base unit, joined by "/" or ".", with an optional exponent. Printed forms that differ from UCUM (mmHg, bpm, lbs, K/uL ...) are mapped by
vocab/units.json. At another hospital the same holds: any lab or vital system prints UCUM-style or common printed units.
Not recognised -> None (the row is not taken: no guessing from shape).
"""
import json
import os
import re
import paths

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TABLE = os.environ.get('UCUM_TABLE', os.path.join(paths.get('athena_tables'), 'ucum_units.json'))


class Units:
    def __init__(self, table_path=None):
        vocab = json.load(open(os.path.join(HERE, 'vocab', 'units.json'), encoding='utf-8'))
        table = json.load(open(table_path or DEFAULT_TABLE, encoding='utf-8'))['units']
        self.codes = set(table)
        self.lower = {}
        for c in self.codes:
            self.lower.setdefault(c.lower(), set()).add(c)
        self.codes |= set(vocab['extra_codes'])
        self.aliases = vocab['aliases']
        self.alias_lower = {k.lower(): v for k, v in self.aliases.items()}
        prefixes = vocab['prefixes']
        bases = set(vocab['extra_atoms'])
        bases |= {c for c in self.codes if re.fullmatch(r'[A-Za-z]{1,4}|\[[A-Za-z_]+\]', c)}
        self.atoms = set(bases)
        for p in prefixes:
            for b in bases:
                if re.fullmatch(r'[A-Za-z]+', b):
                    self.atoms.add(p + b)
                elif b.startswith('[') :
                    self.atoms.add(p + b)
        self.atoms |= set(bases)
        self.pool = sorted(c for c in self.codes | set(self.aliases.values()) if '/' in c and len(c) >= 4)

    @staticmethod
    def clean(token):
        t = token.strip().strip(';,')
        if t.startswith('(') and t.endswith(')'):
            t = t[1:-1]
        t = t.replace('µ', 'u').replace('μ', 'u').replace('²', '2').replace('³', '3')
        if t.count('[') != t.count(']'):
            t = t.strip('[]')
        return t.rstrip('.,;:')

    def _part(self, part):
        m = re.fullmatch(r'(10\*\d+|10\^\d+|[A-Za-z\[\]_]+?)(\d)?', part)
        if not m:
            return False
        core = m.group(1).replace('^', '*')
        return core in self.atoms or bool(re.fullmatch(r'10\*\d+', core))

    def normalize(self, printed):
        """-> (ucum code, how) with how in 'table', 'alias', 'composite', or (None, None)."""
        t = self.clean(printed)
        if not t:
            return None, None
        if t in self.aliases:
            return self.aliases[t], 'alias'
        if t in self.codes:
            return t, 'table'
        if t.lower() in self.alias_lower:
            return self.alias_lower[t.lower()], 'alias'
        if t.lower() in self.lower and len(self.lower[t.lower()]) == 1:
            return next(iter(self.lower[t.lower()])), 'table'
        fixed = self._repair(t)                     # an OCR slip in a ratio unit is more likely than a rare unit: repair first
        if fixed[0]:
            return fixed
        parts = [p for p in re.split(r'[/.]', t.replace('^', '*')) if p != '']
        if '/' in t and len(parts) >= 2 and all(self._part(p) or re.fullmatch(r'\{[^}]*\}', p) for p in parts):
            return t.replace('^', '*'), 'composite'
        return None, None

    def _repair(self, t):
        """A ratio unit (it has a "/") one character away from a known unit: an OCR slip such as an extra letter. Lower confidence."""
        if '/' not in t or len(t) < 4:
            return None, None
        near = [k for k in self.pool if abs(len(k) - len(t)) <= 1 and _one_edit(t, k)]
        near.sort(key=lambda k: (len(k) != len(t), -len(k)))        # a one-letter misreading beats a dropped letter
        return (near[0], 'repaired') if near else (None, None)


def _one_edit(a, b):
    if a == b:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long = (a, b) if len(a) < len(b) else (b, a)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))
