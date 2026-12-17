"""Let the user pick a folder in the browser: drives, folder names and likely media folders.

Only names are read here, never files. Likely folders are searched on local drives only, because a network
drive can be slow or asleep.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from . import paths

_TV = re.compile(r"\b(tv|television|series|shows?|anime)\b", re.I)
_MOVIES = re.compile(r"\b(movies?|films?)\b", re.I)
_CONTAINERS = {"media", "plex", "jellyfin", "videos", "library", "data", "share", "shares"}
_HIDDEN = {*paths.DEFAULT_IGNORED_DIRS, "windows", "program files", "program files (x86)", "programdata", "recovery",
           "perflogs", "$winreagent", "config.msi", "msocache", "documents and settings"}
_NETWORK = 4  # GetDriveType
DRIVES_FILE = "drives.txt"  # written by tray.py before the service takes over


def guess_kind(name: str) -> str | None:
    """"TV Movies" is ambiguous, so it has no guess."""
    tv, movies = bool(_TV.search(name)), bool(_MOVIES.search(name))
    return None if tv == movies else "tv" if tv else "movies"


def mapped_drives(data_dir: Path) -> dict[str, str]:
    """{"M": r"\\\\server\\share"}: the drives of the person who ran setup, which wrote them down.

    The Windows service has its own account and cannot see them.
    """
    try:
        lines = (data_dir / DRIVES_FILE).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    pairs = (line.strip().split("=", 1) for line in lines if "=" in line)
    return {k.upper(): v.rstrip("\\") for k, v in pairs if re.fullmatch("[A-Za-z]", k) and v.startswith("\\\\")}


def my_drives() -> dict[str, str]:
    """The same for the person running the app, asked from Windows. Other computers are not contacted."""
    if sys.platform != "win32":
        return {}
    import ctypes
    import winreg
    found = {}
    for letter in (d[0] for d in os.listdrives() if ctypes.windll.kernel32.GetDriveTypeW(d) == _NETWORK):
        buffer = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.mpr.WNetGetConnectionW(f"{letter}:", buffer, ctypes.byref(ctypes.c_ulong(1024))) == 0:
            found[letter.upper()] = buffer.value
    try:  # drives that are set up but not connected right now
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Network") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                letter = winreg.EnumKey(k, i)
                with winreg.OpenKey(k, letter) as drive:
                    found.setdefault(letter.upper(), winreg.QueryValueEx(drive, "RemotePath")[0])
    except OSError:
        pass
    return {k: v.rstrip("\\") for k, v in found.items() if re.fullmatch("[A-Z]", k) and v.startswith("\\\\")}


def save_drives(data_dir: Path, drives: dict[str, str]) -> None:
    (data_dir / DRIVES_FILE).write_text("".join(f"{k}={v}\n" for k, v in sorted(drives.items())), encoding="utf-8")


def network_path(path: str, drives: dict[str, str]) -> str:
    """The same folder by its network address, if it is on one of these drives."""
    m = re.match(r"([A-Za-z]):(?=$|[\\/])", path)
    share = drives.get(m.group(1).upper()) if m else None
    return share + path[2:].replace("/", "\\").rstrip("\\") if share else path


def roots() -> list[dict]:
    """Drives, without touching them, so that one that is asleep or away does not hold up the page."""
    if sys.platform != "win32":
        return [{"path": p, "name": p, "network": False} for p in ("/", "/mnt", "/media", "/srv") if os.path.isdir(p)]
    import ctypes
    kind = ctypes.windll.kernel32.GetDriveTypeW
    return [{"path": d, "name": d.rstrip("\\"), "network": kind(d) == _NETWORK} for d in os.listdrives()]


def children(path: str) -> list[dict]:
    """The folders inside ``path``. Raises OSError if it cannot be opened."""
    out = []
    with os.scandir(path) as entries:
        for e in entries:
            if e.name.lower() in _HIDDEN or e.name.startswith((".", "$")):
                continue
            try:
                if e.is_dir():
                    out.append({"path": e.path, "name": e.name, "kind": guess_kind(e.name)})
            except OSError:
                pass
    return sorted(out, key=lambda f: f["name"].lower())


def suggestions() -> list[dict]:
    """Folders named like a movie or TV library: at the top of a local drive, or inside "Media" and the like."""
    found = []
    for root in roots():
        if root["network"]:
            continue
        try:
            top = children(root["path"])
        except OSError:
            continue
        for f in top:
            inner = []
            if f["name"].lower() in _CONTAINERS:
                try:
                    inner = [x for x in children(f["path"]) if x["kind"]]
                except OSError:
                    pass
            found += inner or ([f] if f["kind"] else [])
    return found[:12]


def listing(path: str | None, drives: dict[str, str] | None = None) -> dict:
    """``drives``: drives to open by their network address."""
    drives = drives or {}
    if not path:
        found = roots()
        have = {r["path"][0].upper() for r in found}
        found += [{"path": share, "name": f"{letter}: ({share})", "network": True}
                  for letter, share in sorted(drives.items()) if letter not in have]
        return {"path": None, "parent": None, "folders": [{**r, "kind": None} for r in found], "parts": []}
    here = str(Path(network_path(path.strip().strip('"'), drives)))
    if "\0" in here or ".." in Path(here).parts:
        raise ValueError("enter the folder itself, without ..")
    if not os.path.isabs(here):
        raise ValueError("enter the whole path, such as D:\\Movies")
    folders = children(here)
    parts = [f for f in folders if f["kind"]]
    parent = str(Path(here).parent)
    return {"path": here, "name": Path(here).name or here, "kind": guess_kind(Path(here).name),
            "parent": None if parent == here else parent, "folders": folders,
            # "Media" with "Movies" and "TV Shows" inside is two libraries, not one.
            "parts": parts if {f["kind"] for f in parts} == {"tv", "movies"} else []}
