"""Open a file for the person at this computer: in Explorer, or in their video player."""

from __future__ import annotations

import os
import subprocess
import sys

from . import paths
from .config import Settings


def available(settings: Settings) -> bool:
    """The service has no desktop, and a browser on another computer would not see the window."""
    return sys.platform == "win32" and not settings.is_service and settings.host in ("127.0.0.1", "localhost", "::1")


def show(path: str, play: bool) -> None:
    path = os.path.normpath(path)
    subtitle = not play and path.lower().endswith((".srt", ".ass", ".ssa", ".vtt", ".sub"))
    if not (paths.is_video(path) or subtitle) or '"' in path:  # never start a program
        raise ValueError("not a video or subtitle file")
    # Explorer does the opening, so that a player does not end together with this app. It needs its own quoting.
    explorer = os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "explorer.exe")
    subprocess.Popen(f'"{explorer}" "{path}"' if play else f'"{explorer}" /select,"{path}"')
