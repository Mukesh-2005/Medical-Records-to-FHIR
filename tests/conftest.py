"""Test collection that works without any data: test files that need a table built from a vocabulary download (not part of this repository)
are left out, and the report header says which ones and why. Everything else runs from a plain clone."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import paths                                    # noqa: E402

NEEDS = {                                       # test file -> (paths.json entry, file inside it)
    'test_unitless_rows.py': ('athena_tables', 'ucum_units.json'),
    'test_wrapped_and_flagged_rows.py': ('athena_tables', 'ucum_units.json'),
    'test_free_text_score.py': ('athena_tables', 'clinical_names.json'),
}
collect_ignore = []
_why = []
for _name, (_entry, _file) in NEEDS.items():
    _path = os.path.join(paths.get(_entry), _file)
    if not os.path.exists(_path):
        collect_ignore.append(_name)
        _why.append(f'{_name}: needs {_entry}/{_file} (built by the tools/build_*.py programs from a vocabulary download)')


def _chain(e):
    while e is not None:
        yield e
        e = e.__cause__ or e.__context__


def _missing(e):
    """Why a test could not run, when the only reason is a table or folder that is not part of this repository; else None."""
    tables = os.path.normcase(os.path.abspath(paths.get('athena_tables')))
    for x in _chain(e):
        name = getattr(x, 'filename', None)
        if isinstance(x, FileNotFoundError) and name and os.path.normcase(os.path.abspath(str(name))).startswith(tables) and not os.path.exists(name):
            return 'needs ' + os.path.basename(str(name)) + ', a table built from a vocabulary download'
        if 'the name lists were not found' in str(x) and not os.path.exists(os.path.join(tables, 'clinical_names.json')):
            return 'needs clinical_names.json, a table built from a vocabulary download'
        if 'must be outside the repository' in str(x) and os.path.abspath(paths.get('sealed_test')).startswith(ROOT):
            return 'needs a paths.json whose folders are outside the repository'
    return None


def _skip_if_missing(outcome):
    if outcome.excinfo is not None:
        why = _missing(outcome.excinfo[1])
        if why:
            outcome.force_exception(pytest.skip.Exception(why))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    _skip_if_missing((yield))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    _skip_if_missing((yield))


def pytest_report_header(config):
    return [f'left out, data not present: {w}' for w in _why]
