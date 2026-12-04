"""Memory and processor facts used to keep the language model light on older PCs."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass

GIB = 1024 ** 3
MODEL_MIN_TOTAL_RAM = 6 * GIB    # below this the language model is never used
MODEL_MIN_FREE_RAM = 3 * GIB // 2  # the model is not started with less free memory
MAX_MODEL_THREADS = 4


@dataclass(frozen=True)
class Memory:
    """Physical memory in bytes."""

    total: int
    available: int


def memory() -> Memory:
    """Total and currently available physical memory (0, 0 if unknown)."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        status = Status()
        status.dwLength = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return Memory(int(status.ullTotalPhys), int(status.ullAvailPhys))
        return Memory(0, 0)
    try:
        page = os.sysconf("SC_PAGE_SIZE")
        return Memory(page * os.sysconf("SC_PHYS_PAGES"), page * os.sysconf("SC_AVPHYS_PAGES"))
    except (ValueError, OSError, AttributeError):
        return Memory(0, 0)


def cpu_cores() -> int:
    """Logical processors."""
    return os.cpu_count() or 1


def model_threads(setting: int, cores: int | None = None) -> int:
    """Threads for the language model: the setting, or all cores but one (at most 4)."""
    cores = cores or cpu_cores()
    if setting > 0:
        return max(1, min(setting, cores, MAX_MODEL_THREADS))
    return max(1, min(cores - 1, MAX_MODEL_THREADS))
