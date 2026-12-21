"""Test collection that works without any data: test files that need a table built from a vocabulary download (not part of this repository)
are left out, and the report header says which ones and why. Everything else runs from a plain clone."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import paths                                    # noqa: E402

NEEDS = {                                       # test file -> (paths.json entry, file inside it)
    'test_unitless_rows.py': ('athena_tables', 'ucum_units.json'),
    'test_wrapped_and_flagged_rows.py': ('athena_tables', 'ucum_units.json'),
}
collect_ignore = []
_why = []
for _name, (_entry, _file) in NEEDS.items():
    _path = os.path.join(paths.get(_entry), _file)
    if not os.path.exists(_path):
        collect_ignore.append(_name)
        _why.append(f'{_name}: needs {_entry}/{_file} (built by tools/build_ucum_table.py from a vocabulary download)')


def pytest_report_header(config):
    return [f'left out, data not present: {w}' for w in _why]
