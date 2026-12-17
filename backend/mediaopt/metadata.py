"""Titles and episode numbers from Radarr and Sonarr, used instead of guesses from file names.

``arr_items`` holds one row per movie or series folder, and one per episode file (without its
extension, which a conversion may change). Paths are as seen from this computer.
"""

from __future__ import annotations

import os

from .db import Database

FIELDS = ("title", "year", "series", "season", "episode")
_COLS = ("app", "path", "remote_id", *FIELDS)


def folder_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def file_key(path: str) -> str:
    return folder_key(os.path.splitext(path)[0])


def save(db: Database, app: str, items: list[dict], replace_all: bool = False) -> None:
    with db.tx() as c:
        if replace_all:
            c.execute("DELETE FROM arr_items WHERE app=?", (app,))
        c.executemany(f"INSERT OR REPLACE INTO arr_items ({', '.join(_COLS)}) "
                      f"VALUES ({', '.join('?' * len(_COLS))})",
                      [[app, *(i.get(k) for k in _COLS[1:])] for i in items])


def _keys(path: str) -> list[str]:
    """Most specific first: the file itself, then each folder above it."""
    keys, folder = [file_key(path)], folder_key(os.path.dirname(path))
    while folder not in keys:
        keys.append(folder)
        folder = os.path.dirname(folder)
    return keys


def _merge(rows: list[dict]) -> dict:
    out: dict = {}
    for r in rows:
        for f in FIELDS:
            if r[f] is not None:
                out.setdefault(f, r[f])
    return out


def _find(db: Database, path: str) -> list[dict]:
    keys = _keys(path)
    rows = db.query(f"SELECT * FROM arr_items WHERE path IN ({','.join('?' * len(keys))})", keys)
    return sorted(rows, key=lambda r: keys.index(r["path"]))


def lookup(db: Database, path: str) -> dict:
    """Known title, year, series, season and episode for a file; empty when nothing is known."""
    return _merge(_find(db, path))


def owners(db: Database, path: str) -> set[tuple[str, int]]:
    """(app, movie or series id) for a file."""
    return {(r["app"], r["remote_id"]) for r in _find(db, path)}


def apply(db: Database) -> int:
    """Correct the names of files that were scanned earlier. Returns how many changed."""
    items: dict[str, list[dict]] = {}
    for r in db.query("SELECT * FROM arr_items"):
        items.setdefault(r["path"], []).append(r)
    changed = 0
    for m in db.query(f"SELECT id, path, {', '.join(FIELDS)} FROM media_files"):
        known = _merge([r for k in _keys(m["path"]) for r in items.get(k, [])])
        new = {k: v for k, v in known.items() if m[k] != v}
        if new:
            db.execute(f"UPDATE media_files SET {', '.join(f'{k}=?' for k in new)} WHERE id=?",
                       [*new.values(), m["id"]])
            changed += 1
    return changed
