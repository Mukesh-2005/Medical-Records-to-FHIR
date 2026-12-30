"""Phase 3 item 1: the true name, birth date and gender of each packet's patient, from the SOURCE record, never from the pipeline. COUNTS and truth only for scoring.

    own clean / own spliced: answer_key.json `source_bundle` -> bundles/mixed/<bundle>.truth.json `patient_key` -> the Synthea Patient resource.
    own fax: the fax PDF's fingerprint -> the bundle whose <bundle>.fax.pdf has it -> the same.
    dev: the answer key's documents of the right patient -> pool.json `person` ("m:<id>") -> the source patient file of benchmark_a.
The regression chart has no truth here (counts only)."""
import glob
import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIXED = os.path.join(ROOT, 'bundles', 'mixed')
SYNTHEA = [os.path.join(ROOT, 'synthea', d, 'fhir') for d in ('output_batch', 'output_variety', 'output_variety2', 'output')]
POOL = os.path.join(os.path.dirname(ROOT), 'eval', 'dev_ood', 'pool', 'pool.json')
BENCHMARK_A = os.path.join(os.path.dirname(ROOT), 'data', 'external_raw', 'benchmark_a', 'data', 'fhir', 'patients')


def _load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _fingerprint(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()[:12]


def _from_resource(patient):
    name = (patient.get('name') or [{}])[0]
    clean = lambda t: re.sub(r'\d+', '', t or '').strip()
    return dict(given=[clean(g) for g in name.get('given', [])], family=clean(name.get('family')), birth_date=patient.get('birthDate'), gender=patient.get('gender'))


def _synthea_patient(patient_key):
    for folder in SYNTHEA:
        for path in glob.glob(os.path.join(folder, f'{patient_key}_*.json')):
            for e in _load(path)['entry']:
                if e['resource']['resourceType'] == 'Patient':
                    return _from_resource(e['resource'])
    raise FileNotFoundError(patient_key)


def own_by_fingerprint():
    """{fingerprint of the clean PDF and of the fax PDF: truth} for every bundle in bundles/mixed."""
    out = {}
    for t in glob.glob(os.path.join(MIXED, '*.truth.json')):
        truth = _load(t)
        who = _synthea_patient(truth['patient_key'])
        for pdf in (truth['clean_pdf'], truth['fax_pdf']):
            if os.path.exists(os.path.join(MIXED, pdf)):
                out[_fingerprint(os.path.join(MIXED, pdf))] = who
    return out


def own_packets(packets):
    """{fingerprint of packet.pdf: truth} for packets/packet_NN/ (clean or spliced: the base patient is the packet's)."""
    out, by_bundle = {}, {}
    for t in glob.glob(os.path.join(MIXED, '*.truth.json')):
        by_bundle[os.path.basename(t)[:-len('.truth.json')]] = _synthea_patient(_load(t)['patient_key'])
    clean = os.path.join(os.path.dirname(packets), 'own_clean')
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        key = _load(os.path.join(clean, name, 'answer_key.json'))['source_bundle']
        out[_fingerprint(os.path.join(packets, name, 'packet.pdf'))] = by_bundle[key]
    return out


def dev_packets(packets):
    pool = {d['id']: d for d in _load(POOL)['documents']}
    files = {os.path.basename(f).rsplit('_', 1)[1][:-5]: f for f in glob.glob(os.path.join(BENCHMARK_A, '*.json'))}
    out = {}
    for name in sorted(n for n in os.listdir(packets) if n.startswith('packet_')):
        key = _load(os.path.join(packets, name, 'answer_key.json'))
        persons = [pool[d['pool_doc']]['person'] for d in key['documents'] if d.get('pool_doc') and not d.get('wrong_patient') and pool.get(d['pool_doc'], {}).get('person', '').startswith('m:')]
        if not persons:
            continue
        person = max(set(persons), key=persons.count)[2:]
        for e in _load(files[person])['entry']:
            if e['resource']['resourceType'] == 'Patient':
                out[_fingerprint(os.path.join(packets, name, 'packet.pdf'))] = _from_resource(e['resource'])
    return out
