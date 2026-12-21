"""Phase 2 Step 2.5b: build the unit table from the UCUM rows of an Athena download (read-only), written OUTSIDE the repo.

    python tools/build_ucum_table.py --athena <the athena folder> --out <athena_tables>\\ucum_units.json   (both named in paths.json)

UCUM (Unified Code for Units of Measure, Regenstrief Institute) is the standard way of writing units. The table holds the unit codes
only (code, name). Nothing from Athena is copied into the repository; the extractor reads the table from a path (default
athena_tables\\ucum_units.json (paths.json), or the environment variable UCUM_TABLE). Prints counts only.
"""
import argparse
import csv
import json
import os
import sys

csv.field_size_limit(10 ** 8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--athena', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.abspath(a.out).lower().startswith(repo.lower()):
        sys.exit('STOPPED: the table is derived from Athena and must be written outside the repository')
    units = {}
    with open(os.path.join(a.athena, 'CONCEPT.csv'), encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter='\t'):
            if row['vocabulary_id'] == 'UCUM' and row['concept_code']:
                units[row['concept_code']] = row['concept_name']
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(dict(source='UCUM rows of an Athena download (Regenstrief Institute); codes and names only', units=units), f, indent=0, sort_keys=True)
    print(f'{len(units)} UCUM unit codes written')


if __name__ == '__main__':
    main()
