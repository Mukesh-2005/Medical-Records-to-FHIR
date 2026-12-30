"""Peak memory of this process and free memory of the machine, with the standard library only (Windows: psapi and kernel32 through ctypes). Used by the free-sentence comparison runners, which run in
another environment than the project's. `peak_mb()` is the peak working set of this process in MB; `free_mb()` the machine's available physical memory in MB; `Watch` samples the free memory in a thread,
records the lowest value, and stops the process (exit 17) when it falls under `floor_mb`."""
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes


class _Counters(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD), ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t), ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]


class _Status(ctypes.Structure):
    _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD), ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong), ('ullTotalVirtual', ctypes.c_ulonglong),
                ('ullAvailVirtual', ctypes.c_ulonglong), ('sullAvailExtendedVirtual', ctypes.c_ulonglong)]


def peak_mb():
    c = _Counters()
    c.cb = ctypes.sizeof(c)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD]
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return round(c.PeakWorkingSetSize / 1048576, 1) if ok else None


def free_mb():
    s = _Status()
    s.dwLength = ctypes.sizeof(s)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return round(s.ullAvailPhys / 1048576, 1)


class Watch:
    def __init__(self, floor_mb=400, every=0.25, stop_report=None):
        self.floor, self.every, self.lowest, self._stop = floor_mb, every, free_mb(), False
        self.stop_report, self.progress = stop_report, ''
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop:
            f = free_mb()
            self.lowest = min(self.lowest, f)
            if f < self.floor:
                msg = f'STOPPED: free memory {f} MB is under {self.floor} MB; peak working set of this process {peak_mb()} MB; progress: {self.progress}'
                sys.stderr.write(msg + '\n')
                sys.stderr.flush()
                if self.stop_report:
                    with open(self.stop_report, 'w', encoding='utf-8') as fh:
                        fh.write(msg)
                os._exit(17)
            time.sleep(self.every)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop = True
