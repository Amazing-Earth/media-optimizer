"""Freezing helper programs where they are, and time limits that do not count the time they were frozen.

A frozen program keeps its memory and its progress and carries on from the same point. Windows counts how often
a program was suspended, so each one is frozen at most once here and continued once.
"""
from __future__ import annotations

import signal
import subprocess
import sys
import threading
import time
import weakref
from collections.abc import Callable

_lock = threading.Lock()
_frozen: weakref.WeakSet = weakref.WeakSet()


def _native(p: subprocess.Popen, on: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        ntdll = ctypes.WinDLL("ntdll")
        f = ntdll.NtSuspendProcess if on else ntdll.NtResumeProcess
        f.argtypes = [wintypes.HANDLE]
        f(int(p._handle))
    else:
        p.send_signal(signal.SIGSTOP if on else signal.SIGCONT)


def set_frozen(p, on: bool) -> None:
    """Freeze or continue ``p``. Nothing happens when it already is so or has ended."""
    with _lock:
        if p.poll() is not None:
            _frozen.discard(p)
            return
        if on == (p in _frozen):
            return
        _native(p, on)
        if on:
            _frozen.add(p)
        else:
            _frozen.discard(p)


def is_frozen(p) -> bool:
    with _lock:
        return p in _frozen


class Deadline:
    """Calls ``late`` once ``p`` has run for ``seconds``, leaving out the time it was frozen."""

    def __init__(self, p, seconds: float, late: Callable[[], None], tick: float = 1.0):
        self._p, self._left, self._late, self._tick = p, seconds, late, tick
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="deadline")
        self._thread.start()

    def _run(self) -> None:
        last = time.monotonic()
        while not self._done.wait(min(self._tick, max(self._left, 0.01))):
            now = time.monotonic()
            if not is_frozen(self._p):
                self._left -= now - last
            last = now
            if self._left <= 0:
                self._done.set()
                self._late()
                return

    def cancel(self) -> None:
        self._done.set()
