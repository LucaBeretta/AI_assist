"""Read-only list of the programs running on this computer, for Mission Control and the Developer agent.

Safe to import: nothing starts until ``ProcessSampler.sample`` is called. No third-party
dependencies. Each row holds only a program's file name, process ID, parent ID, CPU share,
memory and thread count: never command lines, folders, user names or environment variables.
CPU needs two samples; the first one reports it as unknown (None), never as 0%.
"""

import ctypes
import os
import platform
import re
import subprocess
import threading
import time

MAX_PROCESSES = 4000
MAX_NAME = 96


def _clean_name(name, pid, path=True):
    # Control characters go first, so a name made only of them becomes "pid N", not a blank.
    name = "".join(c for c in str(name or "") if c.isprintable()).strip()
    if path:  # Linux's names are not paths: its kernel threads are called "kworker/0:1H" and the like.
        name = os.path.basename(name.replace("\\", "/")).strip()
    return name[:MAX_NAME] or f"pid {pid}"


def app_name(name):
    """The name programs are grouped under: 'chrome.exe' and 'Chrome.exe' are one app, 'chrome'."""
    return re.sub(r"\.exe$", "", name, flags=re.IGNORECASE)


# ---------- per-platform readers: {pid: {name, ppid, cpu_seconds, memory_bytes, threads, started}} ----------

def _read_linux():
    ticks = os.sysconf("SC_CLK_TCK")
    page = os.sysconf("SC_PAGE_SIZE")
    rows = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", encoding="utf-8", errors="replace") as handle:
                raw = handle.read()
        except OSError:
            continue  # The process ended or is private.
        start, end = raw.find("("), raw.rfind(")")
        fields = raw[end + 2:].split()
        if start < 0 or end < 0 or len(fields) < 22:
            continue
        pid = int(entry)
        rows[pid] = {"name": _clean_name(raw[start + 1:end], pid, path=False), "ppid": int(fields[1]),
                     "cpu_seconds": (int(fields[11]) + int(fields[12])) / ticks,
                     "memory_bytes": int(fields[21]) * page, "threads": int(fields[17]),
                     "started": int(fields[19])}
    return rows


_PS_TIME = re.compile(r"^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$")


def _ps_seconds(value):
    match = _PS_TIME.match(value.strip())
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    return int(days or 0) * 86400 + int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds)


def _read_ps(run=None):
    """macOS and other Unix systems: one quick ps call (rss is in KiB).

    The name is ucomm, the kernel's name for the program file (on macOS its first 16 bytes, which can
    end inside a character: that half is dropped). comm would be the program's first argument, which
    programs rewrite, for example with user or database names. The C locale keeps lstart's date in
    five words whatever the person's language."""
    run = run or (lambda: subprocess.run(
        ["ps", "-axo", "pid=,ppid=,rss=,time=,lstart=,ucomm="], capture_output=True, encoding="utf-8",
        errors="surrogateescape", env={**os.environ, "LC_ALL": "C"}, timeout=10, check=True).stdout)
    try:
        output = run()
    except subprocess.SubprocessError as error:  # ps failed or hung (TimeoutExpired is one too)
        raise OSError(f"Could not list running programs: {error}") from error
    rows = {}
    for line in output.splitlines():
        parts = line.split(None, 9)
        if len(parts) < 10 or not parts[0].isdigit():
            continue
        pid, ppid, rss, cputime = parts[:4]
        started, name = " ".join(parts[4:9]), parts[9]
        seconds = _ps_seconds(cputime)
        rows[int(pid)] = {"name": _clean_name(name, pid), "ppid": int(ppid) if ppid.isdigit() else 0,
                          "cpu_seconds": seconds, "memory_bytes": int(rss) * 1024 if rss.isdigit() else None,
                          "threads": None, "started": started}
    return rows


def _read_windows():
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]

    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        raise OSError("Windows did not list the running programs.")
    entries = []
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more and len(entries) < MAX_PROCESSES:
            entries.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.cntThreads, entry.szExeFile))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    def as_int(filetime):
        return (filetime.dwHighDateTime << 32) | filetime.dwLowDateTime

    rows = {}
    for pid, ppid, threads, exe in entries:
        row = {"name": _clean_name(exe, pid), "ppid": ppid, "cpu_seconds": None,
               "memory_bytes": None, "threads": threads, "started": None}
        handle = kernel32.OpenProcess(0x1000, False, pid) if pid else None  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                created, ended, kernel, user = (wintypes.FILETIME() for _ in range(4))
                if kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(ended),
                                            ctypes.byref(kernel), ctypes.byref(user)):
                    row["cpu_seconds"] = (as_int(kernel) + as_int(user)) / 1e7
                    row["started"] = as_int(created)
                counters = Counters()
                counters.cb = ctypes.sizeof(Counters)
                if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                    row["memory_bytes"] = counters.WorkingSetSize
            finally:
                kernel32.CloseHandle(handle)
        rows[pid] = row
    return rows


def read_processes():
    system = platform.system()
    if system == "Windows":
        return _read_windows()
    if system == "Linux":
        return _read_linux()
    return _read_ps()


# ---------- sampling: CPU share between two readings ----------

class ProcessSampler:
    """Thread-safe. CPU share is measured since the previous call, as a share of the whole computer."""

    def __init__(self, reader=read_processes, clock=time.monotonic, cores=None, sleep=time.sleep):
        self.reader, self.clock, self.sleep = reader, clock, sleep
        self.cores = max(1, cores or os.cpu_count() or 1)
        self._lock = threading.Lock()
        self._previous = None  # (time, {pid: (started, cpu_seconds)})

    def sample(self):
        with self._lock:
            rows = self.reader()
            now = self.clock()
            before = self._previous
            elapsed = now - before[0] if before else 0
            result = []
            for pid, row in list(rows.items())[:MAX_PROCESSES]:
                cpu = None
                old = before[1].get(pid) if before else None
                if (elapsed > 0 and old and old[0] == row.get("started") and old[1] is not None
                        and row.get("cpu_seconds") is not None and row["cpu_seconds"] >= old[1]):
                    cpu = round(min(100.0, 100 * (row["cpu_seconds"] - old[1]) / (elapsed * self.cores)), 1)
                result.append({"pid": pid, "ppid": row.get("ppid") or 0, "name": row["name"], "cpu": cpu,
                               "memory_bytes": row.get("memory_bytes"), "threads": row.get("threads")})
            self._previous = (now, {pid: (row.get("started"), row.get("cpu_seconds")) for pid, row in rows.items()})
            return {"time": time.time(), "cores": self.cores, "measured": bool(before), "processes": result}

    def sample_twice(self, wait=0.5):
        """A reading with CPU share now, for one-off questions: CPU is measured over at least ``wait``
        seconds, so a reading taken moments before cannot turn it into 0% or 100%."""
        with self._lock:
            since = None if self._previous is None else self.clock() - self._previous[0]
        if since is None or since > 10:
            self.sample()
            since = 0
        if since < wait:
            self.sleep(wait - since)
        return self.sample()


# ---------- summaries ----------

def group_by_app(processes):
    groups = {}
    for row in processes:
        key = app_name(row["name"])
        group = groups.setdefault(key.lower(), {"name": key, "count": 0, "cpu": None, "memory_bytes": 0,
                                                "threads": 0, "pids": []})
        group["count"] += 1
        group["pids"].append(row["pid"])
        if row.get("cpu") is not None:
            group["cpu"] = round((group["cpu"] or 0) + row["cpu"], 1)
        group["memory_bytes"] += row.get("memory_bytes") or 0
        group["threads"] += row.get("threads") or 0
    return list(groups.values())


def _matching_apps(snapshot, by, limit, query):
    """Every app whose name or a process ID contains ``query``, the busiest first. ``by`` and ``limit``
    are checked here for both callers; the callers apply the limit."""
    if by not in ("memory", "cpu"):
        raise ValueError("Sort by memory or cpu.")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Choose between 1 and 50 apps.")
    query = str(query or "").strip().lower()
    groups = group_by_app(snapshot["processes"])
    if query:
        groups = [g for g in groups if query in g["name"].lower() or query in map(str, g["pids"])]
    key = "memory_bytes" if by == "memory" else "cpu"
    groups.sort(key=lambda g: (g[key] or 0, g["memory_bytes"]), reverse=True)
    return groups


def top_apps(snapshot, by="memory", limit=10, query=""):
    return _matching_apps(snapshot, by, limit, query)[:limit]


def _size(value):
    if not value:
        return None
    return f"{value / 2 ** 30:.1f} GB" if value >= 2 ** 30 else f"{value / 2 ** 20:.0f} MB"


def summary(snapshot, by="memory", limit=10, query=""):
    """The top apps with CPU and memory, grouped by program, as plain values for the Developer's model:
    one row per app under ``columns``, and how many apps there are beyond the rows."""
    query = "".join(c for c in str(query or "") if c.isprintable()).strip()
    apps = _matching_apps(snapshot, by, limit, query)
    result = {"processes_running": len(snapshot["processes"]), "sorted_by": by}
    if query:
        result["name_filter"] = query
    rows = [[group["name"], group["count"], group["cpu"], _size(group["memory_bytes"])] for group in apps[:limit]]
    result.update({"apps_running": len(apps), "apps_listed": len(rows),
                   "note": "cpu_percent is a share of the whole computer. null means it could not be read (unknown, not 0).",
                   "columns": ["name", "processes", "cpu_percent", "memory"], "apps": rows})
    return result


_default = None
_default_lock = threading.Lock()


def default_sampler():
    """Mission Control's shared sampler, so CPU shares are measured between its consecutive readings.
    The Developer agent's list_processes uses a sampler of its own."""
    global _default
    with _default_lock:
        if _default is None:
            _default = ProcessSampler()
        return _default
