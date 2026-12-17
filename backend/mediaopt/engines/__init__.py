"""Adapters for the independent external engines (HandBrakeCLI, FFprobe, FFmpeg).

These programs are invoked as separate executables through their documented
command-line interfaces. No engine code is linked, copied or modified.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Programs installed by winget for all users. The service may start before Windows knows the new PATH.
_WINGET_LINKS = r"C:\Program Files\WinGet\Links"
_WINDOWS_HINTS = {
    "HandBrakeCLI": [
        r"C:\Program Files\HandBrake\HandBrakeCLI.exe",
        r"C:\Program Files\HandBrakeCLI\HandBrakeCLI.exe",
    ],
    "ffprobe": [r"C:\ffmpeg\bin\ffprobe.exe", r"C:\Program Files\ffmpeg\bin\ffprobe.exe"],
    "ffmpeg": [r"C:\ffmpeg\bin\ffmpeg.exe", r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"],
    "mkvmerge": [r"C:\Program Files\MKVToolNix\mkvmerge.exe"],
}


def find_executable(name: str, override: str | None = None, data_dir: Path | None = None) -> str | None:
    """Locate an engine: explicit override, the installer's tools folder, our managed tools dir, PATH,
    then common install dirs."""
    if override:
        return override if Path(override).exists() or shutil.which(override) else None
    exe = name + (".exe" if sys.platform == "win32" else "")
    if getattr(sys, "frozen", False):
        # _internal (_MEIPASS) comes with the program, tools is filled by the installer.
        for bundled in (Path(getattr(sys, "_MEIPASS", "")) / exe, Path(sys.executable).parent / "tools" / exe):
            if bundled.exists():
                return str(bundled)
    if data_dir is not None:
        managed = data_dir / "tools" / exe
        if managed.exists():
            return str(managed)
    found = shutil.which(name)
    if found:
        return found
    if sys.platform == "win32":
        for hint in [*_WINDOWS_HINTS.get(name, []), os.path.join(_WINGET_LINKS, exe)]:
            if os.path.exists(hint):
                return hint
    return None
