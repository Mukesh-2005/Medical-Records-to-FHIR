"""CLAUDE.md rule 6: pipeline code never imports from tools/ood/ (the evaluation tools, which hold outside datasets' phrases).

Checked: everything in src/, and everything in tools/ outside tools/ood/ (src/ reuses it). A file fails if it imports a module that
lives in tools/ood/, imports "ood", or names an "ood" folder in a string (the way a path would be added by hand).
"""
import ast
import os
import re
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OOD = os.path.join(ROOT, 'tools', 'ood')
RX_FOLDER = re.compile(r'(^|[\\/.])ood([\\/.]|$)')


def ood_modules():
    return {f[:-3] for f in os.listdir(OOD) if f.endswith('.py')} | {'ood'}


def violations(source, banned):
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [part for a in node.names for part in a.name.split('.')]
        elif isinstance(node, ast.ImportFrom):
            names = (node.module or '').split('.') + [a.name for a in node.names]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            names = ['ood'] if RX_FOLDER.search(node.value) else []
        else:
            continue
        found += [(node.lineno, n) for n in names if n in banned]
    return found


def pipeline_files():
    for base in (os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools')):
        for folder, subfolders, files in os.walk(base):
            subfolders[:] = [d for d in subfolders if d != '__pycache__' and os.path.join(folder, d) != OOD]
            yield from (os.path.join(folder, f) for f in files if f.endswith('.py'))


def test_pipeline_code_never_imports_the_evaluation_tools():
    banned = ood_modules()
    files = list(pipeline_files())
    assert any(os.sep + 'src' + os.sep in f for f in files), 'src/ was not scanned'
    bad = []
    for path in files:
        with open(path, encoding='utf-8') as f:
            bad += [(os.path.relpath(path, ROOT), line, name) for line, name in violations(f.read(), banned)]
    assert not bad, bad


def test_the_check_catches_each_way_of_breaking_the_rule():
    banned = ood_modules()
    for source in ('import type_map', 'from ood import score', 'import tools.ood.score as s', 'from tools.ood import type_map',
                   'import sys\nsys.path.insert(0, "tools/ood")', 'import os\np = os.path.join("tools", "ood")',
                   'import importlib\nimportlib.import_module("tools.ood.score")'):
        assert violations(source, banned), source
    for source in ('import pipeline', 'x = "a good food"', 'def score(a):\n    return a', '"""Never import from tools/ood/."""'):
        assert not violations(source, banned), source


if __name__ == '__main__':
    test_pipeline_code_never_imports_the_evaluation_tools()
    test_the_check_catches_each_way_of_breaking_the_rule()
    print('ok')
