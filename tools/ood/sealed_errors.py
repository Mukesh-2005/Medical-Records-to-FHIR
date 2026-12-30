"""The FHIR validator's errors of a finished run: the kind of error and the FHIR field, counted. The OWNER runs this on a sealed set.

    python tools/ood/sealed_errors.py --set <folder> [--out <results folder>]

A validator message can quote a value of the record. So only words of the list below are printed (validator and FHIR words); every other word
becomes "...", and a quoted value is shown only as its shape: letters as "a", digits as "9", whatever their number."""
import argparse
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sealed_key as K

WORDS = set("""a all allowed an and any are array as at attribute be because been but by can cannot canonical cardinality characters circular code codes codesystem coding
constraint contain contained contains content could date dates datetime decimal definition defined display does duplicate element elements empty entry error expected extension
extensions failed find for format found from fullurl greater has have identifier if in incorrect instance integer invalid is it items known least length less level line match
matches matching max maximum min minimum minimum missing more most multiple must narrative no none not nor null number object of on one only or pattern possible primitive
problem profile property quantity range reference references regex relative repeat required resolve resolved resource resources rule rules same schema seconds should
since slice so specified string structure system target than that the there this time timezone to too type types uri url urn uuid unable unique unit unknown unrecognised
unrecognized unsupported uses valid validate validated validation value values valueset version was were when where whitespace which with within without xhtml year zone
accepted allergyintolerance bundle composition condition device documentreference fhir immunization medicationstatement observation organization patient procedure
provenance""".split())
TOKEN = re.compile(r"'[^']*'|\"[^\"]*\"|\b[a-z]{2,4}-\d{1,3}\b|[A-Za-z]+|\d+|[^\sA-Za-z\d]")


def shape(value):
    return re.sub(r'\d+', '9', re.sub(r'[^\W\d_]+', 'a', value))[:40]


def safe(message):
    out = []
    for t in TOKEN.findall(message):
        if t[0] in '\'"' and len(t) > 1:
            out.append(f'<value like {shape(t[1:-1])}>')
        elif re.fullmatch(r'[a-z]{2,4}-\d{1,3}', t) or t.lower() in WORDS:
            out.append(t)
        elif t[0].isalpha():
            out += ['...'] * (not out or out[-1] != '...')
        elif t[0].isdigit():
            out.append('9')
        elif t in '.,:;()=<>/':
            out.append(t)
    return ' '.join(out)[:400]


def field(where):
    """Bundle.entry[3].resource/*Condition/<id>*/.code -> Condition.code"""
    where = re.sub(r'\[\d+\]', '', where)
    where = re.sub(r'^Bundle\.entry\.resource/\*([A-Za-z]+)/[^*]*\*/', r'\1', where)
    return where if re.fullmatch(r'[A-Za-z.:()]+(?:, ?[A-Za-z.:()]+)*', where) else '(field not shown)'


def errors(out):
    files = sorted(glob.glob(os.path.join(glob.escape(out), 'ours', '*', 'validation.json')))
    if not files:
        raise K.Stop('no validator result was found: run the validate step first')
    count = collections.Counter()
    for path in files:
        with open(path, encoding='utf-8') as f:
            result = json.load(f)
        if not result.get('ran'):
            raise K.Stop('the validator did not finish')
        for part, r in result['files'].items():
            for i in r['issues']:
                if i['severity'] in ('error', 'fatal'):
                    count[part if part in ('accepted', 'review') else '?', field(i['where']), safe(i['message'])] += 1
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--set', required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    found = errors(K.results_folder(a.set, a.out))
    print(f'validator errors: {sum(found.values())}, kinds: {len(found)}')
    for (part, where, text), n in found.most_common():
        print(f'\n{n} x in the {part} bundle\n   field: {where}\n   error: {text}')


if __name__ == '__main__':
    try:
        main()
    except K.Stop as e:
        sys.exit(f'STOPPED: {e}')
    except Exception as e:
        sys.exit(f'STOPPED: {type(e).__name__} (message withheld so that nothing from the set is printed)')
