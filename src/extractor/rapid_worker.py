"""RapidOCR over some pages of one PDF, in a process of its own so that its memory is given back (CHANGE9_RAPID; docs/phase4_rapid_rows_design.md).

    python -I rapid_worker.py PDF OUT.json 3,4,9

OUT.json is saved after every page, and pages already in it are not read again. Offline; the engine's default settings; 200 dpi, colour.
It stops itself when the computer has too little free memory (exit 9). If Windows blocks the engine it ends with exit 2: nothing is worked around."""
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes

DPI = 200
SETTINGS = dict(engine='rapidocr-onnxruntime', dpi=DPI)
MIN_FREE_MB = 300
LOW_MEMORY, NO_START = 9, 2


class _Memory(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('load', wintypes.DWORD)] + [(n, ctypes.c_ulonglong) for n in ('total', 'free', 'a', 'b', 'c', 'd', 'e')]


def free_mb():
    m = _Memory()
    m.size = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.free >> 20


def _watch(lowest):
    while True:
        lowest[0] = min(lowest[0], free_mb())
        if lowest[0] < MIN_FREE_MB:
            print(f'stopped: only {lowest[0]} MB of memory free', file=sys.stderr, flush=True)
            os._exit(LOW_MEMORY)
        time.sleep(0.1)


def _save(path, pages):
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(dict(settings=SETTINGS, pages=[pages[n] for n in sorted(pages)]), f, ensure_ascii=False)
    os.replace(path + '.tmp', path)


def main(pdf, out, wanted):
    threading.Thread(target=_watch, args=([10 ** 6],), daemon=True).start()
    try:
        import numpy as np
        import pymupdf
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
    except Exception as e:
        print(f'RapidOCR could not start: {type(e).__name__}: {e}', file=sys.stderr)
        return NO_START
    pages = {}
    if os.path.exists(out):
        with open(out, encoding='utf-8') as f:
            pages = {p['page']: p for p in json.load(f)['pages']}
    with pymupdf.open(pdf) as doc:
        for n in wanted:
            if n in pages:
                continue
            started = time.time()
            shot = doc[n - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csRGB)
            found, _ = engine(np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3).copy())
            lines = []
            for corners, text, score in found or []:
                xs, ys = [c[0] for c in corners], [c[1] for c in corners]
                lines.append(dict(box=[int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))], text=text, score=round(float(score), 4)))
            pages[n] = dict(page=n, lines=lines, seconds=round(time.time() - started, 2))
            _save(out, pages)
    return 0


if __name__ == '__main__':
    code = main(sys.argv[1], sys.argv[2], [int(n) for n in sys.argv[3].split(',')])
    sys.stdout.flush()
    os._exit(code)                                    # the watching thread must not turn a finished run into a stopped one
