"""How much memory a process holds, and stopping one (Windows first; POSIX
fallbacks). Used by the section runners (generator/sectioned.py,
knoxbuild/sections.py), knoxbuild and tools/generate_metro.py.

Only the standard library: tools/generate_metro.py loads this file by path
from a plain Python.

A process started as a virtual environment's python.exe is a small launcher
that runs the real interpreter as its child, so the memory a job holds is the
sum over its process tree (tree_working_set), never the started process alone.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_VM_READ = 0x0010


def _k32():
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    return k32


def _win_counters(pid: int | None = None):
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    k32 = _k32()
    if pid is None:
        handle, close = k32.GetCurrentProcess(), False
    else:
        handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION | _PROCESS_VM_READ,
                                 False, int(pid))
        if not handle:
            handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        close = True
        if not handle:
            return None
    try:
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if not fn(handle, ctypes.byref(pmc), pmc.cb):
            return None
        return pmc
    finally:
        if close:
            k32.CloseHandle(handle)


def working_set(pid: int) -> int:
    """Bytes in one process's working set now (0 if it is gone). A job's
    memory is tree_working_set(pid)."""
    if sys.platform == "win32":
        pmc = _win_counters(pid)
        return int(pmc.WorkingSetSize) if pmc else 0
    try:
        with open(f"/proc/{int(pid)}/statm") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


# ---- process trees ------------------------------------------------------------------

def _win_parents() -> dict:
    """{pid: parent pid} of every process now (a Toolhelp snapshot)."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k32 = _k32()
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    parents = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return parents


def _win_started(pid: int) -> int | None:
    """A process's creation time (100 ns ticks), None if it cannot be read."""
    import ctypes
    from ctypes import wintypes

    k32 = _k32()
    handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        fn = k32.GetProcessTimes
        fn.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        if not fn(handle, *(ctypes.byref(t) for t in times)):
            return None
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    finally:
        k32.CloseHandle(handle)


def _posix_parents() -> dict:
    parents = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return parents
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat") as fh:
                stat = fh.read()
            parents[int(name)] = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
    return parents


def process_tree(pid: int) -> list[int]:
    """The process and every process it started (and they started), still
    running. A child must have started after its parent: Windows reuses the
    ids of processes that are gone, so a stranger whose dead parent's id is
    now one of ours is not taken for our child."""
    root = int(pid)
    win = sys.platform == "win32"
    parents = _win_parents() if win else _posix_parents()
    if root not in parents:
        return []
    children: dict = {}
    for child, parent in parents.items():
        if child != parent:
            children.setdefault(parent, []).append(child)
    started = {}

    def when(p):
        if p not in started:
            started[p] = _win_started(p) if win else 0
        return started[p]

    tree, todo = [root], [root]
    seen = {root}
    while todo:
        parent = todo.pop()
        for child in children.get(parent, ()):
            if child in seen:
                continue
            if win:
                a, b = when(parent), when(child)
                if a is not None and b is not None and b < a:
                    continue
            seen.add(child)
            tree.append(child)
            todo.append(child)
    return tree


def tree_working_set(pid: int) -> int:
    """Bytes in the working sets of a process and all its descendants (0 if
    it is gone)."""
    return sum(working_set(p) for p in process_tree(pid))


# ---- this process -----------------------------------------------------------------------

def peak_bytes() -> int:
    """This process's peak working set (peak RSS)."""
    if sys.platform == "win32":
        pmc = _win_counters(None)
        return int(pmc.PeakWorkingSetSize) if pmc else 0
    import resource
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024


def peak_private() -> int:
    """This process's peak private (committed) bytes."""
    if sys.platform == "win32":
        pmc = _win_counters(None)
        return int(pmc.PeakPagefileUsage) if pmc else 0
    return peak_bytes()


def peak_report() -> str:
    return (f"peak working set {peak_bytes() / 2**30:.2f} GB, "
            f"peak private {peak_private() / 2**30:.2f} GB")


def kill_tree(pid: int) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True)
        return
    for p in reversed(process_tree(pid) or [int(pid)]):
        try:
            os.kill(p, 9)
        except OSError:
            pass
