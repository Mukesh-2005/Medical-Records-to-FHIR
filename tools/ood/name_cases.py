"""Phase 3 item 3, step B1: invented name lines (made-up names only, CLAUDE.md rule 1), written BEFORE the reader change.
Each case: (label line, expected, kind). expected = (first, last) as the reader keys them (accents folded, lower case, particles and middle initials left out),
or None when the line must NOT be read as a patient name. kind: 'plain' (reads today), 'boundary' (needs the name to end at the next label),
'shape' (needs the wider name shapes), 'both' (needs both), 'trap' (must stay unread).
The harness puts a birth date on the next line (a name only counts beside a birth date or an ID), then asks identity.read_identity."""

CASES = [
    # plain: read today
    ('Patient: Ann Lee', ('ann', 'lee'), 'plain'),
    ('Name: Bo Chen', ('bo', 'chen'), 'plain'),
    ('Patient Name: Carla Mendes', ('carla', 'mendes'), 'plain'),
    ('Patient: Ann Marie Lee', ('ann', 'lee'), 'plain'),
    # boundary: the name ends at the next label
    ('Patient: Ann Lee Accession No.: LAB-1A2B', ('ann', 'lee'), 'boundary'),
    ('Name: Bo Chen Order #: 5521', ('bo', 'chen'), 'boundary'),
    ('Patient Name: Carla Mendes Admitted: May 9, 2015', ('carla', 'mendes'), 'boundary'),
    ('Patient: Dev Rao Lab ID: A12', ('dev', 'rao'), 'boundary'),
    ('Patient: Dev Rao Admission Date: 2015-05-09', ('dev', 'rao'), 'boundary'),
    ('Name: Ann Lee Sex: F', ('ann', 'lee'), 'boundary'),
    ('Patient: Ann Lee | DOB: 1975-01-02 | MRN 12345', ('ann', 'lee'), 'boundary'),
    ('Patient: Ann Lee   Accession: X1', ('ann', 'lee'), 'boundary'),
    ('Patient: Ann Lee Visit #: 77', ('ann', 'lee'), 'boundary'),
    ('Patient Name: Bo Chen Date of Birth: 1975-01-02', ('bo', 'chen'), 'boundary'),
    ('Name: Ann Lee Medical Record No.: 00123', ('ann', 'lee'), 'boundary'),
    # shape: one field on the line, a wider name
    ('Patient: Ann B. Lee', ('ann', 'lee'), 'shape'),
    ('Patient: Ann B Lee', ('ann', 'lee'), 'shape'),
    ('Name: LEE, ANN', ('ann', 'lee'), 'shape'),
    ('Patient: Lee, Ann B.', ('ann', 'lee'), 'shape'),
    ('Patient: Jos\u00e9 N\u00fa\u00f1ez', ('jose', 'nunez'), 'shape'),
    ('Name: Zo\u00eb Brandt', ('zoe', 'brandt'), 'shape'),
    ("Patient: Mary-Jane O'Neil", ('mary-jane', "o'neil"), 'shape'),
    ('Patient: Sean O\u2019Brien', ('sean', "o'brien"), 'shape'),
    ('Patient: Jan van der Berg', ('jan', 'berg'), 'shape'),
    ('Patient: Maria de la Cruz', ('maria', 'cruz'), 'shape'),
    ('Patient: van der Berg, Jan', ('jan', 'berg'), 'shape'),
    ('Patient: TOMAS KELLER', ('tomas', 'keller'), 'shape'),
    ('Patient: KELLER, TOMAS', ('tomas', 'keller'), 'shape'),
    ('Patient: R. Keller', ('r', 'keller'), 'shape'),
    ('Patient: K. S. Tomas', ('k', 'tomas'), 'shape'),
    ('Patient: Keller, R.', ('r', 'keller'), 'shape'),
    ('Name: Anne-Marie Dupont-Roy', ('anne-marie', 'dupont-roy'), 'shape'),
    ('Patient: Sof\u00eda \u00c1lvarez', ('sofia', 'alvarez'), 'shape'),
    ('Patient: \u00dcnal Demir', ('unal', 'demir'), 'shape'),
    # both: a wider name AND another field after it
    ('Patient: Ann B. Lee Accession No.: LAB-1A2B', ('ann', 'lee'), 'both'),
    ('Name: LEE, ANN Order #: 5521', ('ann', 'lee'), 'both'),
    ('Patient: Jos\u00e9 N\u00fa\u00f1ez Admitted: May 9, 2015', ('jose', 'nunez'), 'both'),
    ('Patient Name: R. Keller Lab ID: A12', ('r', 'keller'), 'both'),
    ('Patient: K. S. Tomas | DOB: 1975-01-02', ('k', 'tomas'), 'both'),
    ('Name: Jan van der Berg Sex: M', ('jan', 'berg'), 'both'),
    ('Patient: KELLER, TOMAS B. Accession No.: LAB-9', ('tomas', 'keller'), 'both'),
    ("Patient: Mary-Jane O'Neil Visit #: 3", ('mary-jane', "o'neil"), 'both'),
    ('Patient: Maria de la Cruz Admitted: 2015-05-09', ('maria', 'cruz'), 'both'),
    ('Name: Lee, Ann B. | MRN: 123', ('ann', 'lee'), 'both'),
    ('Patient: Sean O\u2019Brien Sex: M', ('sean', "o'brien"), 'both'),
    ('Patient: TOMAS KELLER Sex: M', ('tomas', 'keller'), 'both'),
    ('Name: Smith, A. Order #: 5', ('a', 'smith'), 'both'),
    # traps: none of these is the patient's name
    ('Patient: See attached', None, 'trap'),
    ('Patient: Consent signed by', None, 'trap'),
    ('Name: Dr. A. Smith', None, 'trap'),
    ('Name: Prof. Tomas Keller', None, 'trap'),
    ('Provider Name: Dr. A. Smith', None, 'trap'),
    ('Attending: Dr. A. Smith', None, 'trap'),
    ('Attending Physician: A. Smith', None, 'trap'),
    ('Drug Name: Metformin Hydrochloride', None, 'trap'),
    ('Patient: Hypertension, Essential', None, 'trap'),
    ('Name: Results, Final', None, 'trap'),
    ('Patient: Essential Hypertension', None, 'trap'),
    ('Name: Diagnosis, Primary', None, 'trap'),
    ('Patient: Name Redacted', None, 'trap'),
    ('Patient: Lee Admitted: 2015', None, 'trap'),
    ('Name: A. B.', None, 'trap'),
    ('Patient Signature: Ann Lee', None, 'trap'),
    ('Next of kin name: Rina Lee', None, 'trap'),
    ('Patient: of record', None, 'trap'),
    ('Patient: I Agree', None, 'trap'),
    ('Name: Lab Results, Final Accession No.: 1', None, 'trap'),
    # I138 (after blind set 4): a name ends at the label that comes before a colon, however the label's first word is spelled. Written before the reader change.
    ('Patient Name: Omar T. Nasser Policy No: BHP-9', ('omar', 'nasser'), 'boundary'),
    ('Name: Lena Ortiz Claim Number: 77', ('lena', 'ortiz'), 'boundary'),
    ('Name: Lena Ortiz Member #: 77', ('lena', 'ortiz'), 'boundary'),
    ('Patient: Noor Haddad Group No.: 12', ('noor', 'haddad'), 'boundary'),
    ('Patient: Tomas Rey Policy: 4', ('tomas', 'rey'), 'boundary'),
    ('Patient: Ann Lee ID: 55', ('ann', 'lee'), 'boundary'),
    ('Patient: Policy No: 44', None, 'trap'),
]

DOB_LINE = 'DOB: 1975-01-02'


def page_for(line):
    return line + '\n' + DOB_LINE + '\n'


def outcome(identity, line, expected):
    """'right', 'missed' (a real name not read) or 'wrong' (a non-name read, or a name read with another key)."""
    names = identity.read_identity(page_for(line))['names']
    if expected is None:
        return 'right' if not names else 'wrong'
    if not names:
        return 'missed'
    return 'right' if len(names) == 1 and names[0][:2] == expected else 'wrong'
