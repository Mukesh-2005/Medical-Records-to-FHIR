"""Where the folders outside the repository are (read from paths.json in the repository root; nothing else in the code names a drive).

    import paths
    paths.get('athena_tables')            # the absolute path of that entry
    paths.get('runs', 'pipeline_runs_31') # joined onto the entry
    paths.ROOT                            # the repository folder (found from this file, never stored)

A future move of the data changes only paths.json. Environment variable FHIR_PATHS names another config file (used by tests)."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.environ.get('FHIR_PATHS') or os.path.join(ROOT, 'paths.json')


def _load():
    with open(CONFIG, encoding='utf-8') as f:
        cfg = json.load(f)
    base = cfg['base']
    out = {}
    for key, value in cfg['paths'].items():
        out[key] = os.path.abspath(value if os.path.isabs(value) else os.path.join(base, value))
    return out


_PATHS = _load()


def get(key, *more):
    """The absolute path of one entry (a KeyError names a missing one), optionally with sub-folders joined on."""
    return os.path.join(_PATHS[key], *more) if more else _PATHS[key]


def all_paths():
    return dict(_PATHS, project=ROOT)
