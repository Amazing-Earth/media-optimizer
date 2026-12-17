"""How busy this computer is now, for the live graphs: Windows performance counters and the NVIDIA driver.

Nothing runs from a few minutes after the last question. Every reading can be missing (None), for example
without an NVIDIA card.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections import deque
from collections.abc import Callable

MIN_GAP = 0.9  # seconds; several open pages share one reading
STALE = 5.0  # after a longer break the speeds would be averages over the break, so measure again
PRIME = 0.3
SPAN = 60.0  # seconds the graphs show
EVERY = 2.0
KEEP = 180.0  # seconds to go on measuring after a page last asked

_COUNTERS = {
    "cpu": (r"\Processor Information(_Total)\% Processor Utility", r"\Processor(_Total)\% Processor Time"),
    "read": (r"\PhysicalDisk(_Total)\Disk Read Bytes/sec",),
    "write": (r"\PhysicalDisk(_Total)\Disk Write Bytes/sec",),
    "share_read": (r"\SMB Client Shares(*)\Read Bytes/sec",),
    "share_write": (r"\SMB Client Shares(*)\Write Bytes/sec",),
    "in": (r"\Network Interface(*)\Bytes Received/sec",),
    "out": (r"\Network Interface(*)\Bytes Sent/sec",),
}


class Counters:
    """Windows performance counters, by their English names so that they work in every language."""

    def __init__(self):
        import win32pdh
        self._pdh = win32pdh
        self._query = win32pdh.OpenQuery()
        self._handles: dict[str, tuple[object, bool]] = {}
        for key, names in _COUNTERS.items():
            for name in names:
                try:
                    self._handles[key] = (win32pdh.AddEnglishCounter(self._query, name), "*" in name)
                    break
                except win32pdh.error:
                    continue

    def collect(self) -> None:
        self._pdh.CollectQueryData(self._query)

    def read(self) -> dict[str, float | dict[str, float]]:
        out = {}
        for key, (handle, many) in self._handles.items():
            try:
                if many:
                    out[key] = self._pdh.GetFormattedCounterArray(handle, self._pdh.PDH_FMT_DOUBLE)
                else:
                    out[key] = self._pdh.GetFormattedCounterValue(handle, self._pdh.PDH_FMT_DOUBLE)[1]
            except self._pdh.error:  # no such device now, or only one measurement so far
                continue
        return out


class Nvidia:
    """The first NVIDIA card, through the library that comes with its driver."""

    class _Rates(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    class _Memory(ctypes.Structure):
        _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

    def __init__(self):
        self._lib = ctypes.CDLL("nvml.dll" if sys.platform == "win32" else "libnvidia-ml.so.1")
        self._card = ctypes.c_void_p()
        self._must(self._lib.nvmlInit_v2())
        self._must(self._lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._card)))
        name = ctypes.create_string_buffer(96)
        self._must(self._lib.nvmlDeviceGetName(self._card, name, 96))
        self.name = name.value.decode(errors="replace")

    @staticmethod
    def _must(code: int) -> None:
        if code:
            raise OSError(f"NVIDIA driver error {code}")

    def read(self) -> dict:
        rates, memory, value, period = self._Rates(), self._Memory(), ctypes.c_uint(), ctypes.c_uint()

        def number(code: int, result: Callable[[], int]) -> int | None:
            return None if code else result()
        lib, card = self._lib, self._card
        out = {"name": self.name,
               "percent": number(lib.nvmlDeviceGetUtilizationRates(card, ctypes.byref(rates)), lambda: rates.gpu)}
        for key, call in (("encoder", lib.nvmlDeviceGetEncoderUtilization),
                          ("decoder", lib.nvmlDeviceGetDecoderUtilization)):
            out[key] = number(call(card, ctypes.byref(value), ctypes.byref(period)), lambda: value.value)
        out["temperature"] = number(lib.nvmlDeviceGetTemperature(card, 0, ctypes.byref(value)), lambda: value.value)
        known = not lib.nvmlDeviceGetMemoryInfo(card, ctypes.byref(memory))
        return {**out, "memory_used": memory.used if known else None, "memory_total": memory.total if known else None}


def memory() -> dict | None:
    if sys.platform != "win32":
        return None

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "free", "page", "page_free", "virtual", "virtual_free", "ext")]
    s = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        return None
    return {"used": s.total - s.free, "total": s.total}


class Monitor:
    def __init__(self, counters: Callable = Counters, gpu: Callable = Nvidia):
        self._make = {"counters": counters, "gpu": gpu}
        self._parts: dict[str, object | None] = {}
        self._lock = threading.Lock()
        self._at = 0.0  # when the last reading was taken
        self._last: dict = {}
        self._history: deque[tuple[float, dict]] = deque(maxlen=int(SPAN / EVERY) + 2)
        self._history_lock = threading.Lock()
        self._measuring = False
        self._asked = 0.0  # when a page last asked

    def history(self) -> list[dict]:
        """The last minute, oldest first, each with its age in seconds. Measuring goes on for a while after the
        last question, so a page that was out of sight comes back to a graph without a gap."""
        with self._history_lock:
            self._asked = time.monotonic()
            start = not self._measuring
            self._measuring = True
        if start:
            self._measure()  # so there is something to show at once
            threading.Thread(target=self._keep_measuring, daemon=True, name="load").start()
        now = time.monotonic()
        with self._history_lock:
            return [{"ago": round(now - at, 2), **r} for at, r in self._history if now - at <= SPAN + EVERY]

    def _measure(self) -> None:
        reading = self.read()
        with self._history_lock:
            if not self._history or self._history[-1][1] is not reading:
                self._history.append((self._at, reading))

    def _keep_measuring(self) -> None:
        while True:
            time.sleep(EVERY)
            with self._history_lock:
                if time.monotonic() - self._asked > KEEP:
                    self._measuring = False
                    return
            self._measure()

    def _part(self, name: str):
        if name not in self._parts:
            try:
                self._parts[name] = self._make[name]()
            except Exception:  # not Windows, or no NVIDIA driver
                self._parts[name] = None
        return self._parts[name]

    def read(self) -> dict:
        with self._lock:
            age = time.monotonic() - self._at
            if self._last and age < MIN_GAP:
                return self._last
            values = self._counters(first=not self._last or age > STALE)
            gpu = self._part("gpu")
            try:
                card = gpu and gpu.read()
            except Exception:
                card = None
            self._last = {**values, "memory": memory(), "gpu": card}
            self._at = time.monotonic()
            return self._last

    def _counters(self, first: bool) -> dict:
        c = self._part("counters")
        got: dict = {}
        if c:
            try:
                c.collect()
                if first:  # speeds need two measurements
                    time.sleep(PRIME)
                    c.collect()
                got = c.read()
            except Exception:
                got = {}

        def shares(key: str) -> float:
            return sum(v for k, v in got.get(key, {}).items() if k != "_Total")
        # Windows repeats the traffic of one connection for virtual adapters, so only the busiest one counts.
        into, out = got.get("in", {}), got.get("out", {})
        busiest = max(into, key=lambda k: into[k] + out.get(k, 0), default=None)
        return {
            "cpu": {"percent": min(100.0, round(got["cpu"], 1))} if "cpu" in got else None,
            "disk": {"read": round(got["read"]), "write": round(got["write"]),
                     "share_read": round(shares("share_read")), "share_write": round(shares("share_write"))}
            if "read" in got and "write" in got else None,
            "network": {"in": round(into[busiest]), "out": round(out.get(busiest, 0))} if busiest else None,
        }
