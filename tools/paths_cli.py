"""Print one path from paths.json, for .cmd files:   for /f "delims=" %%i in ('.venv\Scripts\python.exe tools\paths_cli.py runs') do set RUNS=%%i
With no argument it prints every entry (name = path)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
import paths

if len(sys.argv) > 1:
    print(paths.get(*sys.argv[1:]))
else:
    for k, v in sorted(paths.all_paths().items()):
        print(f'{k} = {v}')
