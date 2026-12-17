"""Radarr and Sonarr (API v3).

Field names were taken from the official API descriptions (``openapi.json``) and webhook
source files in the Radarr and Sonarr repositories, read 2026-12-15. Both are GPL-3.0; no
code was copied.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from .. import metadata, pathmap
from .http import ServiceError, call


@dataclass(frozen=True)
class App:
    key: str
    name: str
    kind: str  # library type
    command: str
    id_field: str


APPS = {
    "radarr": App("radarr", "Radarr", "movies", "RescanMovie", "movieId"),
    "sonarr": App("sonarr", "Sonarr", "tv", "RescanSeries", "seriesId"),
}


class ArrClient:
    def __init__(self, app: str, url: str, key: str, transport: httpx.BaseTransport | None = None):
        self.app, self.url, self._key, self._transport = APPS[app], url, key, transport

    def _call(self, method: str, path: str, **kw):
        return call(self.app.name, self.url, method, f"/api/v3/{path}", {"X-Api-Key": self._key},
                    self._transport, **kw)

    def _list(self, path: str, **params) -> list[dict]:
        r = self._call("GET", path, params=params)
        if not isinstance(r, list):
            raise ServiceError(f"unexpected answer from {self.app.name}")
        return r

    def version(self) -> str:
        r = self._call("GET", "system/status")
        found = r.get("appName") if isinstance(r, dict) else None
        if found != self.app.name:
            raise ServiceError(f"this address belongs to {found or 'something else'}, not {self.app.name}")
        return str(r.get("version") or "")

    def root_folders(self) -> list[str]:
        return [f["path"] for f in self._list("rootfolder") if f.get("path")]

    def rescan(self, remote_id: int) -> None:
        self._call("POST", "command", json={"name": self.app.command, self.app.id_field: remote_id})

    def items(self, mappings: list[dict], wanted) -> list[dict]:
        """Rows for ``metadata.save``. ``wanted(local_folder)`` limits the work to the user's libraries."""
        out = []
        for x in self._list("movie" if self.app.key == "radarr" else "series"):
            local = pathmap.to_local(x.get("path") or "", mappings)
            if not local or not wanted(local):
                continue
            if self.app.key == "radarr":
                out.append(movie_item(x, local))
                continue
            out.append(series_item(x, local))
            files = {f["id"]: f.get("path") for f in self._list("episodefile", seriesId=x["id"])}
            episodes: dict[int, list[dict]] = {}
            for e in self._list("episode", seriesId=x["id"]):
                episodes.setdefault(e.get("episodeFileId") or 0, []).append(e)
            for file_id, path in files.items():
                where = pathmap.to_local(path or "", mappings)
                if where and episodes.get(file_id):
                    out.append(episode_item(x, where, episodes[file_id]))
        return out


def movie_item(movie: dict, folder: str) -> dict:
    return {"path": metadata.folder_key(folder), "remote_id": movie["id"], "title": movie.get("title"),
            "year": movie.get("year") or None}


def series_item(series: dict, folder: str) -> dict:
    return {"path": metadata.folder_key(folder), "remote_id": series["id"], "series": series.get("title"),
            "year": series.get("year") or None}


def episode_item(series: dict, path: str, episodes: list[dict]) -> dict:
    """A file can hold several episodes; it is listed under the first."""
    first = min(episodes, key=lambda e: (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0))
    return {"path": metadata.file_key(path), "remote_id": series["id"], "series": series.get("title"),
            "title": first.get("title"), "season": first.get("seasonNumber"), "episode": first.get("episodeNumber")}


@dataclass
class Notification:
    event: str
    files: list[str]  # as the sender sees them
    items: list[dict]


def read_webhook(app: str, body: dict, mappings: list[dict]) -> Notification:
    """Understand a webhook message. Imports and upgrades both arrive as ``Download``."""
    def obj(key):
        v = body.get(key)
        return v if isinstance(v, dict) else {}

    event = str(body.get("eventType") or "")
    if event.lower() != "download":
        return Notification(event, [], [])
    many = body.get("episodeFiles")
    files = [obj("movieFile") if app == "radarr" else obj("episodeFile"),
             *(f for f in (many if isinstance(many, list) else []) if isinstance(f, dict))]
    found = list(dict.fromkeys(f["path"] for f in files if isinstance(f.get("path"), str) and f["path"]))

    items = []
    owner = obj("movie" if app == "radarr" else "series")
    folder = owner.get("folderPath" if app == "radarr" else "path")
    local = pathmap.to_local(folder, mappings) if isinstance(folder, str) else None
    if local and isinstance(owner.get("id"), int):
        items.append((movie_item if app == "radarr" else series_item)(owner, local))
        episodes = [e for e in body.get("episodes") or [] if isinstance(e, dict)] if app == "sonarr" else []
        where = pathmap.to_local(found[0], mappings) if len(found) == 1 else None
        if episodes and where:
            items.append(episode_item(owner, where, episodes))
    return Notification(event, found, items)
