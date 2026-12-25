"""Files whose full path is longer than Windows' old 260-character limit.

Without the system setting "long paths", Windows refuses such paths unless they start with ``\\\\?\\``.
``enable()`` makes this program add that prefix by itself, so the scanner, the checks and the replacement work
on them. FFmpeg and FFprobe cope on their own. HandBrake does not: ``for_tool()`` gives it a short path through
a temporary drive letter for the folder.
"""
from __future__ import annotations

import builtins
import contextlib
import io
import os
import string
import sys
import threading
from collections.abc import Iterator

LIMIT = 240  # MAX_PATH is 260, and a folder may only use 248; leave room for a file name added later
PREFIX = "\\\\?\\"
_UNC = PREFIX + "UNC\\"
_enabled = False
_letters = threading.Lock()


def _text(path):
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    return path if isinstance(path, str) else None


def needs_prefix(path) -> bool:
    text = _text(path)
    return sys.platform == "win32" and text is not None and len(text) >= LIMIT and not text.startswith(PREFIX)


def native(path):
    """The same path in the form Windows accepts at any length. Short paths and other values are returned as they
    are."""
    if not needs_prefix(path):
        return path
    full = os.path.abspath(_text(path))  # also turns / into \ and removes . and .., which the prefix would not do
    return _UNC + full[2:] if full.startswith("\\\\") else PREFIX + full


def plain(path):
    """The path without the prefix, as people write it."""
    if isinstance(path, str) and path.startswith(PREFIX):
        return "\\\\" + path[len(_UNC):] if path.startswith(_UNC) else path[len(PREFIX):]
    return path


class _Entry:
    """os.DirEntry, with the plain path, so the prefix never reaches the database or the page."""

    __slots__ = ("_e",)

    def __init__(self, entry):
        self._e = entry

    @property
    def path(self):
        return plain(self._e.path)

    def __getattr__(self, name):
        return getattr(self._e, name)

    def __fspath__(self):
        return self.path


class _Scan:
    def __init__(self, it):
        self._it = it

    def __iter__(self):
        return self

    def __next__(self):
        return _Entry(next(self._it))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._it.close()

    def close(self):
        self._it.close()


def _wrap(fn, places=(0,)):
    def call(*args, **kwargs):
        if any(i < len(args) and needs_prefix(args[i]) for i in places):
            args = tuple(native(a) if i in places else a for i, a in enumerate(args))
        for key in ("path", "src", "dst", "file"):
            if needs_prefix(kwargs.get(key)):
                kwargs[key] = native(kwargs[key])
        return fn(*args, **kwargs)
    call.__wrapped__ = fn
    return call


def enable() -> None:
    """Add the prefix to long paths in this program's own file operations. Only on Windows, once."""
    global _enabled
    if sys.platform != "win32" or _enabled:
        return
    _enabled = True
    for name in ("stat", "lstat", "listdir", "remove", "unlink", "rmdir", "mkdir", "utime", "chmod", "open",
                 "startfile", "truncate"):
        if hasattr(os, name):
            setattr(os, name, _wrap(getattr(os, name)))
    for name in ("rename", "replace", "link", "symlink"):
        setattr(os, name, _wrap(getattr(os, name), (0, 1)))
    # Python 3.12 answers these directly, without os.stat.
    for name in ("exists", "lexists", "isfile", "isdir", "islink", "isjunction"):
        if hasattr(os.path, name):
            setattr(os.path, name, _wrap(getattr(os.path, name)))
    import shutil
    shutil.disk_usage = _wrap(shutil.disk_usage)
    import _winapi
    if hasattr(_winapi, "CopyFile2"):  # shutil.copy2
        _winapi.CopyFile2 = _wrap(_winapi.CopyFile2, (0, 1))
    real_scandir = os.scandir

    def scandir(path="."):
        it = real_scandir(native(path) if needs_prefix(path) else path)
        return _Scan(it) if needs_prefix(path) else it
    os.scandir = scandir
    builtins.open = io.open = _wrap(io.open)


@contextlib.contextmanager
def for_tool(path: str) -> Iterator[str]:
    """A path short enough for a program that only knows the old limit, such as HandBrake.

    Long paths get a temporary drive letter for their folder (like ``subst``), only for this program and as long
    as the block runs."""
    if not needs_prefix(path):
        yield path
        return
    import ctypes  # Windows only, like the rest of this branch

    k = ctypes.windll.kernel32
    raw, remove, exact = 1, 2, 4  # DDD_RAW_TARGET_PATH, DDD_REMOVE_DEFINITION, DDD_EXACT_MATCH_ON_REMOVE
    full = os.path.abspath(path)
    folder, name = os.path.split(full)
    target = "\\??\\UNC\\" + folder[2:] if folder.startswith("\\\\") else "\\??\\" + folder
    with _letters:
        used = k.GetLogicalDrives()
        free = [c for i, c in enumerate(string.ascii_uppercase) if i > 3 and not used >> i & 1]
        if not free:
            raise OSError(f"the path is too long ({len(full)} characters) and no drive letter is free to shorten it")
        drive = free[-1] + ":"
        if not k.DefineDosDeviceW(raw, drive, target):
            raise OSError(f"the path is too long ({len(full)} characters) and could not be shortened")
    try:
        yield f"{drive}\\{name}"
    finally:
        k.DefineDosDeviceW(raw | remove | exact, drive, target)
