"""Application settings and the data directory.

User data (database, logs, journal, recovery copies) always lives outside the
source tree so that development builds, upgrades and reinstalls never touch it.

Resolution order for the data directory:
1. ``MEDIAOPT_DATA_DIR`` environment variable.
2. Windows: ``%PROGRAMDATA%\\MediaOptimizer`` for the installed program, whichever way it
   runs; ``%LOCALAPPDATA%\\MediaOptimizer`` when run from the source tree.
3. Linux/other: ``$XDG_DATA_HOME/mediaoptimizer`` or ``~/.local/share/mediaoptimizer``.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "MediaOptimizer"  # working name, see docs/DECISIONS.md


def default_data_dir() -> Path:
    env = os.environ.get("MEDIAOPT_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        installed = getattr(sys, "frozen", False) or os.environ.get("MEDIAOPT_SERVICE") == "1"
        if installed and os.environ.get("PROGRAMDATA"):
            return Path(os.environ["PROGRAMDATA"]) / APP_NAME
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME.lower()


@dataclass
class Settings:
    data_dir: Path = field(default_factory=default_data_dir)
    # Network exposure is off by default (spec §31): bind to localhost only.
    host: str = field(default_factory=lambda: os.environ.get("MEDIAOPT_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("MEDIAOPT_PORT", "7979")))
    handbrake_path: str | None = field(default_factory=lambda: os.environ.get("MEDIAOPT_HANDBRAKE"))
    ffprobe_path: str | None = field(default_factory=lambda: os.environ.get("MEDIAOPT_FFPROBE"))
    ffmpeg_path: str | None = field(default_factory=lambda: os.environ.get("MEDIAOPT_FFMPEG"))
    # Workers are started by the app unless disabled (tests disable them).
    start_workers: bool = field(
        default_factory=lambda: os.environ.get("MEDIAOPT_NO_WORKERS") != "1"
    )

    @property
    def web_dir(self) -> Path:
        """The built web pages: inside the packaged program, or in the source tree."""
        if os.environ.get("MEDIAOPT_WEB_DIR"):
            return Path(os.environ["MEDIAOPT_WEB_DIR"])
        if getattr(sys, "frozen", False):
            return Path(sys._MEIPASS) / "web"
        return Path(__file__).resolve().parents[2] / "frontend" / "dist"

    @property
    def is_service(self) -> bool:
        return os.environ.get("MEDIAOPT_SERVICE") == "1"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mediaopt.db"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def journal_dir(self) -> Path:
        return self.data_dir / "journal"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.logs_dir, self.journal_dir):
            d.mkdir(parents=True, exist_ok=True)
