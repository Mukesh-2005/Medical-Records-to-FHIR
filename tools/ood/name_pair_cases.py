"""I140: invented MULTI-PAGE name cases, written before any change. The question (owner, 2026-12-22): Fix 2 writes the fullest printed name only if every word of it is also
printed on another agreeing page. When pages share one header layout ("Patient Name: Ann Lee  Policy Holder: Self" on each), a label word that the reader leaves on the name
("Ann Lee Policy") is printed by every page, so the pages confirm each other. Made-up names only (CLAUDE.md rule 1).
Each case: (id, [one page body per page], allowed, kind). allowed = the set of Patient.name results that count as right: a text, or None for "no name written".
kind: 'doubt' (a three-word name followed by a one-word colon label, which cannot be told from a two-word name followed by a two-word label: no name is allowed),
'label' (a two-word label after the name, same layout on every page: the written name must NOT contain a label word; "no name" is allowed),
'must' (a real name, 2 or 3 or more words, repeated on pages with the same layout: it MUST be written, exactly this text),
'mixed' (a label layout on some pages and another layout on others), 'label_must' (a real three-word name followed by a two-word label: the name alone, or no name, are right;
never with the label word).
Every page carries a birth date line, because a name only counts beside a birth date or an ID."""
DOB = 'DOB: 1975-01-02\n'


def pages(line, n=2, dob=DOB):
    return [f'Clinic page {i + 1}\n{line}\n{dob}' for i in range(n)]


CASES = [
    # the same two-word label on 2 and on 3 pages
    ('l01 Policy Holder x2', pages('Patient Name: Ann Lee  Policy Holder: Self', 2), {'Ann Lee', None}, 'label'),
    ('l02 Policy Holder x3', pages('Patient Name: Ann Lee  Policy Holder: Self', 3), {'Ann Lee', None}, 'label'),
    ('l03 Ward Name x2', pages('Patient Name: Omar Nasser Ward Name: Cardiology', 2), {'Omar Nasser', None}, 'label'),
    ('l04 Ward Name x3', pages('Patient Name: Omar Nasser Ward Name: Cardiology', 3), {'Omar Nasser', None}, 'label'),
    ('l05 Blood Group x2', pages('Patient Name: Lena Ortiz Blood Group: O+', 2), {'Lena Ortiz', None}, 'label'),
    ('l06 Blood Group x3', pages('Patient Name: Lena Ortiz Blood Group: O+', 3), {'Lena Ortiz', None}, 'label'),
    ('l07 Primary Care x2', pages('Patient Name: Noor Haddad Primary Care: Dr. Vale', 2), {'Noor Haddad', None}, 'label'),
    ('l08 Bed Type x3', pages('Patient Name: Tomas Rey Bed Type: ICU', 3), {'Tomas Rey', None}, 'label'),
    ('l09 with a middle initial x2', pages('Patient Name: Omar T. Nasser Policy Holder: Self', 2), {'Omar T. Nasser', 'Omar Nasser', None}, 'label'),
    ('l10 label and ID on the line x3', pages('Patient Name: Ann Lee Policy Holder: Self MRN: 55123', 3), {'Ann Lee', None}, 'label'),
    ('l11 Name: not Patient Name: x2', pages('Name: Ann Lee  Policy Holder: Self', 2), {'Ann Lee', None}, 'label'),
    ('l12 bar between name and label x2', pages('Patient Name: Ann Lee | Policy Holder: Self', 2), {'Ann Lee', None}, 'label'),
    # real names that must still be written (2, 3 and more words; same layout on every page)
    ('m01 three words x2', pages('Patient Name: Mary Ann Carter', 2), {'Mary Ann Carter'}, 'must'),
    ('m02 three words x3', pages('Patient Name: Mary Ann Carter', 3), {'Mary Ann Carter'}, 'must'),
    ('m03 three words with an MRN on the line', pages('Name: Jean Luc Picard MRN: 20417', 3), {'Jean Luc Picard'}, 'must'),
    # m04 was first listed as 'must'. It is not decidable: "Mary Ann Carter Ward:" (3-word name, 1-word label) has the same shape as "Omar Nasser Ward Name:" (2-word name, 2-word label),
    # so under "when in doubt, no name" it is a 'doubt' case: the name or no name are both right (owner rule, 2026-12-22; reclassified after the first run, FAILURES I140).
    ('m04 three words, one-word label after', pages('Patient Name: Mary Ann Carter Ward: 5', 2), {'Mary Ann Carter', None}, 'doubt'),
    ('m05 three words, number label after', pages('Patient Name: Mary Ann Carter Policy No: BHP-1', 3), {'Mary Ann Carter'}, 'must'),
    ('m06 two words x2', pages('Patient Name: Ann Lee', 2), {'Ann Lee'}, 'must'),
    ('m07 hyphenated, three words', pages('Patient Name: Anne-Marie Lopez Garcia', 3), {'Anne-Marie Lopez Garcia'}, 'must'),
    ('m08 particles', pages('Patient Name: Maria de la Cruz', 2), {'Maria de la Cruz'}, 'must'),
    ('m09 four words', pages('Patient Name: Mary Ann Beth Carter', 3), {'Mary Ann Beth Carter'}, 'must'),
    ('m10 comma form, three words', pages('Patient Name: CARTER, MARY ANN', 2), {'CARTER, MARY ANN'}, 'must'),
    # a three-word name followed by a two-word label
    ('t01 three-word name, Policy Holder x2', pages('Patient Name: Mary Ann Carter  Policy Holder: Self', 2), {'Mary Ann Carter', None}, 'label_must'),
    ('t02 three-word name, Ward Name x3', pages('Patient Name: Jean Luc Picard Ward Name: Cardiology', 3), {'Jean Luc Picard', None}, 'label_must'),
    ('t03 three-word name, Blood Group x3', pages('Patient Name: Mary Ann Carter Blood Group: O+', 3), {'Mary Ann Carter', None}, 'label_must'),
    # a label layout on some pages, a plain name on the others
    ('x01 label on 2 pages, plain on the third', pages('Patient Name: Ann Lee  Policy Holder: Self', 2) + pages('Name: Ann Lee', 1), {'Ann Lee', None}, 'mixed'),
    ('x02 label on one page, plain on another', pages('Patient Name: Ann Lee  Policy Holder: Self', 1) + pages('Name: Ann Lee', 1), {'Ann Lee', None}, 'mixed'),
]
