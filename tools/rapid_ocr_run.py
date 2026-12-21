"""Second OCR reader (RapidOCR) over the 44 mixed bundles. Runs fully offline on this PC. Safe to stop and run again.

Test first:   python tools\\rapid_ocr_run.py --test 2          (2 pages, written to a separate test folder)
Full run:     python tools\\rapid_ocr_run.py
Stop:         Ctrl+C. Running the same command again carries on from the last saved page.

Reads:  bundles/manifest.json, bundles/mixed/<name>.fax.pdf   (never the clean PDFs or the answer keys)
Writes: stage1_out/rapid_cache/<name>.rapid.json (+ .partial.json while a bundle is unfinished), progress.json, run.log
Nothing else is touched. The Tesseract results in stage1_out/ocr_cache are left as they are."""
import argparse, ctypes, json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, 'bundles')
DPI = 200                      # same as the 24-page sample test
SAVE_EVERY = 1                 # a page takes ~17 s, so save after every page
STOP_AFTER_ERRORS = 5          # stop early instead of wasting a night if every page fails
BELOW_NORMAL = 0x00004000
ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def free_gb():
    class M(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                    ('ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile', 'ullTotalVirtual', 'ullAvailVirtual', 'ullAvailExtendedVirtual')]
    try:
        m = M(); m.dwLength = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return m.ullAvailPhys / 2 ** 30
    except Exception:
        return None


def windows_setup():
    """Low priority (so the laptop stays usable), no sleep, and clicking in the window no longer pauses the program."""
    old_mode = None
    try:
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p; k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        k.SetPriorityClass(k.GetCurrentProcess(), BELOW_NORMAL)
        k.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        k.GetStdHandle.restype = ctypes.c_void_p; k.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_void_p]; k.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        h = k.GetStdHandle(-10); mode = ctypes.c_ulong()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            old_mode = (h, mode.value); k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)    # QuickEdit off
    except Exception:
        pass
    return old_mode


def windows_restore(old_mode):
    try:
        k = ctypes.windll.kernel32; k.SetThreadExecutionState(ES_CONTINUOUS)
        if old_mode: k.SetConsoleMode(old_mode[0], old_mode[1])
    except Exception:
        pass


def lines_in_order(res):
    """RapidOCR returns boxes in no guaranteed order: group boxes on the same height into one line, left to right."""
    items = sorted((l['box'][1], l['box'][0], l['box'][3] - l['box'][1], l['text']) for l in res)
    rows = []
    for y, x, h, t in items:
        if rows and abs(y - rows[-1][0]) < 0.6 * max(h, 8): rows[-1][1].append((x, t))
        else: rows.append((y, [(x, t)]))
    return '\n'.join(' '.join(t for _, t in sorted(r[1])) for r in rows)


def read_page(engine, doc, i, pymupdf, np):
    t0 = time.time()
    pm = doc[i].get_pixmap(dpi=DPI, colorspace=pymupdf.csRGB)
    img = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, 3).copy()
    res, _ = engine(img)
    lines = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        lines.append(dict(box=[int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))], text=text, score=round(float(score), 4)))    # box = left, top, right, bottom
    return dict(page=i + 1, width=pm.width, height=pm.height, text=lines_in_order(lines), n_lines=len(lines),
                mean_score=round(sum(l['score'] for l in lines) / len(lines), 4) if lines else 0.0, lines=lines, seconds=round(time.time() - t0, 2), error=None)


def save(path, obj):
    with open(path + '.tmp', 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False)
    os.replace(path + '.tmp', path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--test', type=int, default=0, help='read only this many pages of the first bundle, into a separate test folder')
    ap.add_argument('--only', nargs='*', help='only these bundle names')
    a = ap.parse_args()
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    out_dir = os.path.join(ROOT, 'stage1_out', 'rapid_cache_test' if a.test else 'rapid_cache'); os.makedirs(out_dir, exist_ok=True)

    def log(msg):
        line = time.strftime('%d-%m %H:%M:%S ') + msg; print(line, flush=True)
        with open(os.path.join(out_dir, 'run.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')

    M = json.load(open(os.path.join(B, 'manifest.json'), encoding='utf-8'))
    pages_of = {b['name']: b['pages'] for b in M['bundles']}
    names = []
    for r in ('1', '2', '3'):
        names += [n for n in M['rounds'][r]['test_mixed'] if n not in names]
    names += [b['name'] for b in M['bundles'] if b['kind'] == 'mixed' and b['name'] not in names]
    if a.only: names = [n for n in names if n in a.only]
    if a.test: names = names[:1]

    try:
        import numpy as np
        import pymupdf
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
    except Exception as e:
        log(f'COULD NOT START RapidOCR: {type(e).__name__}: {e}')
        log('If this mentions "Application Control", Windows blocked a file. Do not change security settings to get around it. Stop here and report it.')
        sys.exit(2)

    old_mode = windows_setup()
    gb = free_gb()
    log(f'start: {len(names)} bundle(s)' + (f', test of {a.test} page(s)' if a.test else f', {sum(pages_of[n] for n in names)} pages') + (f' | free memory {gb:.1f} GB' if gb is not None else ''))
    if gb is not None and gb < 1.0: log('WARNING: under 1 GB of memory is free. Close the browser and other apps if you can.')

    total = a.test or sum(pages_of[n] for n in names)
    done = 0; new_pages = 0; new_seconds = 0.0; errors_in_a_row = 0
    try:
        for name in names:
            final = os.path.join(out_dir, name + '.rapid.json'); part = os.path.join(out_dir, name + '.partial.json')
            if os.path.exists(final):
                done += pages_of[name]; log(f'skip {name} (already finished)'); continue
            doc = pymupdf.open(os.path.join(B, 'mixed', name + '.fax.pdf'))
            n = doc.page_count if not a.test else min(a.test, doc.page_count)
            recs = {}
            if os.path.exists(part):
                try: recs = {r['page']: r for r in json.load(open(part, encoding='utf-8'))['pages'] if not r['error']}   # failed pages are tried again
                except Exception: recs = {}
                if recs: log(f'resume {name}: {len(recs)} page(s) already saved')
            done += len([p for p in recs if p <= n])
            for i in range(n):
                if i + 1 in recs: continue
                try:
                    r = read_page(engine, doc, i, pymupdf, np); errors_in_a_row = 0
                except KeyboardInterrupt: raise
                except Exception as e:
                    r = dict(page=i + 1, text='', lines=[], n_lines=0, mean_score=0.0, seconds=0.0, error=f'{type(e).__name__}: {e}'[:200]); errors_in_a_row += 1
                    log(f'  ERROR {name} page {i + 1}: {r["error"]}')
                recs[i + 1] = r; done += 1; new_pages += 1; new_seconds += r['seconds']
                if new_pages % SAVE_EVERY == 0: save(part, dict(bundle=name, pages=[recs[p] for p in sorted(recs)]))
                avg = new_seconds / new_pages if new_pages else 0
                log(f'  {name} page {i + 1}/{n}: {r["seconds"]:.0f}s, {r["n_lines"]} lines | total {done}/{total} | about {avg * max(total - done, 0) / 3600:.1f} h left')
                if errors_in_a_row >= STOP_AFTER_ERRORS:
                    log(f'STOPPED: {STOP_AFTER_ERRORS} pages failed in a row. Saved pages are kept.'); sys.exit(3)
            pages = [recs[p] for p in sorted(recs) if p <= n]; bad = sum(1 for p in pages if p['error'])
            if bad: log(f'{name}: {bad} page(s) failed; the bundle stays unfinished and those pages are tried again next run'); continue
            save(final, dict(bundle=name, kind='mixed', n_pages=len(pages), complete=(len(pages) == doc.page_count), settings=dict(engine='rapidocr-onnxruntime', dpi=DPI), pages=pages))
            if os.path.exists(part): os.remove(part)
            finished = sum(1 for x in names if os.path.exists(os.path.join(out_dir, x + '.rapid.json')))
            save(os.path.join(out_dir, 'progress.json'), dict(bundles_finished=finished, bundles_total=len(names), pages_done=done, pages_total=total, updated=time.strftime('%Y-%m-%d %H:%M:%S')))
            log(f'DONE {name}  ({finished}/{len(names)} bundles)')
        left = [x for x in names if not os.path.exists(os.path.join(out_dir, x + '.rapid.json'))]
        log('ALL DONE.' if not left else f'FINISHED THIS PASS, but {len(left)} bundle(s) are incomplete. Run the same command again.')
    except KeyboardInterrupt:
        log('stopped by you (Ctrl+C). Saved pages are kept; run the same command again to continue.')
    finally:
        windows_restore(old_mode)


if __name__ == '__main__':
    main()
