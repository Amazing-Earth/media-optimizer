"""Path safety: the app only ever touches folders the user explicitly authorised.

Every path that reaches the filesystem layer is resolved (following symlinks
and junctions) and checked against the library root, so a link inside a
library can never lead the scanner or the replacer outside it (spec §5, §31).
"""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

VIDEO_EXTENSIONS = {
    ".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".mts",
    ".mpg", ".mpeg", ".webm", ".flv", ".vob", ".ogm",
}

# Download clients write these while a file is still incomplete.
INCOMPLETE_MARKERS = (".part", ".!qb", ".!ut", ".crdownload", ".tmp", ".partial", ".download")

# Never descend into these (Windows system folders, trash, our own work dirs).
DEFAULT_IGNORED_DIRS = {
    "$recycle.bin", "system volume information", ".recycle", ".trash", "@eadir",
    ".mediaopt-tmp", ".mediaopt-recovery",
}


class PathOutsideLibrary(ValueError):
    pass


def resolve(p: str | os.PathLike) -> Path:
    return Path(os.path.realpath(os.fspath(p)))


def is_within(child: str | os.PathLike, root: str | os.PathLike) -> bool:
    c, r = resolve(child), resolve(root)
    if os.name == "nt":
        return os.path.normcase(str(c)).startswith(os.path.normcase(str(r)).rstrip("\\/") + os.sep) or (
            os.path.normcase(str(c)) == os.path.normcase(str(r))
        )
    return c == r or r in c.parents


def ensure_within(child: str | os.PathLike, root: str | os.PathLike) -> Path:
    if not is_within(child, root):
        raise PathOutsideLibrary(f"{child} is outside authorised folder {root}")
    return resolve(child)


def is_video(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def looks_incomplete(path: str | os.PathLike) -> bool:
    name = Path(path).name.lower()
    return any(name.endswith(m) or m + "." in name for m in INCOMPLETE_MARKERS)


def matches_ignore(rel_path: str, patterns: list[str]) -> bool:
    rel = rel_path.replace("\\", "/")
    return any(fnmatch.fnmatch(rel.lower(), pat.lower()) for pat in patterns)
