"""Speed and peak memory of a batch, recorded with the machine that ran it."""

from __future__ import annotations

import os
import platform
import sys
from collections.abc import Collection


def peak_memory() -> int:
    """Return the most physical memory, in bytes, that this process has held."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = (
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("others", ctypes.c_size_t * 7),
            )

        counters = Counters(cb=ctypes.sizeof(Counters))
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        query = kernel32.K32GetProcessMemoryInfo
        query.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
        process = kernel32.GetCurrentProcess()
        if not query(process, ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.PeakWorkingSetSize

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024  # KiB elsewhere


def performance(manifest: dict, seconds: float, traces: Collection[int]) -> dict:
    """Describe how fast this process played a batch, and in how much memory."""
    totals = manifest["totals"]
    return {
        "config": manifest["config"],
        "start": manifest["start"],
        "games": totals["attempts"],
        "commands": totals["commands"],
        "seconds": seconds,
        "games_per_second": totals["attempts"] / seconds,
        "commands_per_second": totals["commands"] / seconds,
        "peak_memory_bytes": peak_memory(),
        "machine": {
            "system": platform.platform(),
            "processor": platform.processor() or platform.machine(),
            "logical_cpus": os.cpu_count(),
        },
        "log": {
            "events_in_memory": "last command",
            "trace": "digest",
            "full_traces": sorted(set(traces)),
        },
    }
