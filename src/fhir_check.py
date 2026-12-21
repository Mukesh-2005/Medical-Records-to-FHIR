"""Validate bundles against FHIR R4 (4.0.1) with the official HL7 validator, installed outside the repository.

Online terminology lookup is OFF (-tx n/a): no code from a record is sent anywhere. So the validator checks structure and rules,
not whether a medical code exists. Several bundles are checked in one start-up, because loading the definitions is slow, but not all of
them: the Java heap is capped, and the bundles go in batches, to keep the validator under its memory limit.
The extensions of our own that the bundles use are defined in fhir_definitions, which the validator loads.
"""
import os
import shutil
import subprocess
import paths

from records import read_json

HOME = paths.get('fhir_validator')                                  # validator_cli.jar, and the definition packages in .fhir\packages
JAR = os.path.join(HOME, 'validator_cli.jar')
FILE_TAG = 'operationoutcome-file'
DEFINITIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fhir_definitions')
HEAP = '1024m'
BATCH = 10                                                    # bundle files in one start of the validator


def validate(bundles, work):
    """bundles = {name: path of a bundle}; work = scratch folder. -> {name: result}."""
    names, results = list(bundles), {}
    for n in range(0, len(names), BATCH):
        results.update(_validate({k: bundles[k] for k in names[n:n + BATCH]}, os.path.join(work, f'batch{n // BATCH + 1}')))
    return results


def _validate(bundles, work):
    os.makedirs(work, exist_ok=True)
    files = []
    for packet_id, path in bundles.items():
        files.append(os.path.join(work, f'{packet_id}.json'))
        shutil.copyfile(path, files[-1])
    outcome = os.path.join(work, 'outcome.json')
    log = os.path.join(work, 'validator.log')
    # preferIPv4Stack: on a network that translates IPv4 into IPv6 the validator otherwise refuses to fetch its definitions
    command = ['java', f'-Xmx{HEAP}', '-Djava.net.preferIPv4Stack=true', '-Dfile.encoding=UTF-8', f'-Duser.home={HOME}',
               f'-Djava.io.tmpdir={work}', '-jar', JAR, *files, '-version', '4.0.1', '-ig', DEFINITIONS, '-tx', 'n/a', '-output', outcome]
    try:
        if not os.path.isfile(JAR):
            raise FileNotFoundError('validator_cli.jar not found')
        with open(log, 'w', encoding='utf-8') as out:
            subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, timeout=3600, cwd=work)
        return read_outcome(read_json(outcome), list(bundles))
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        return {packet_id: dict(ran=False, valid=False, reason=f'{type(e).__name__}: {e}') for packet_id in bundles}


def read_outcome(outcome, packet_ids):
    """The validator writes one OperationOutcome for one file, or a Bundle of them for several."""
    found = [outcome] if outcome['resourceType'] == 'OperationOutcome' else [e['resource'] for e in outcome['entry']]
    results = {}
    for resource in found:
        name = next((x.get('valueString', '') for x in resource.get('extension', []) if x['url'].endswith(FILE_TAG)), '')
        packet_id = next((p for p in packet_ids if p in name), packet_ids[0] if len(packet_ids) == 1 else None)
        issues = [dict(severity=i['severity'], where=', '.join(i.get('expression', [])), message=i.get('details', {}).get('text', i.get('diagnostics', '')))
                  for i in resource.get('issue', [])]
        count = {s: sum(i['severity'] == s for i in issues) for s in ('fatal', 'error', 'warning', 'information')}
        results[packet_id] = dict(ran=True, valid=count['fatal'] + count['error'] == 0, errors=count['fatal'] + count['error'],
                                  warnings=count['warning'], information=count['information'], issues=issues)
    for packet_id in packet_ids:
        results.setdefault(packet_id, dict(ran=False, valid=False, reason='the validator gave no result for this bundle'))
    return results
