"""Connections to the user's own servers.

Addresses and folder mappings are settings; keys are in the credential store. Messages to the
servers are sent from one background thread, so a server that is off never delays or fails a
conversion. Several finished files of one movie or series become one request.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets as random_secrets
import threading
import time
from collections import Counter
from collections.abc import Callable
from itertools import islice

import httpx

from . import metadata, pathmap, secrets
from .db import Database
from .providers import arr, mediaserver
from .providers.http import ServiceError, clean_url
from .watcher import Watcher

NAMES = {**{k: a.name for k, a in arr.APPS.items()}, **mediaserver.NAMES}
TICK_SECONDS = 5.0
GATHER_SECONDS = 30.0  # wait for more finished files before telling a server
RETRY_SECONDS = (60.0, 300.0, 1800.0)
SYNC_EVERY_SECONDS = 12 * 3600.0
PLAYING_EVERY_SECONDS = 20.0
LOOK_AT_FILES = 3000  # of one folder, to find where it is on this computer


class Integrations:
    def __init__(self, db: Database, watcher: Watcher, transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.monotonic, hold: Callable[[str | None], None] | None = None):
        self.db, self.watcher, self.transport, self._clock = db, watcher, transport, clock
        self._todo: dict[tuple, tuple[float, int]] = {}  # (app, what) -> (due, failures)
        self._next_sync: dict[str, float] = {}
        self._hold = hold or (lambda reason: None)  # pauses conversions while there is a reason
        self._next_playing = float("-inf")
        self._lock = threading.Lock()
        self._config_lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="integrations")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            try:
                self.tick()
            except Exception as e:
                self.db.event("error", "integrations", str(e)[:500])

    # ---- configuration ---------------------------------------------------
    def config(self, app: str) -> dict:
        r = self.db.one("SELECT value FROM settings WHERE key=?", (f"integration_{app}",))
        return {"url": None, "mappings": [], **(json.loads(r["value"]) if r else {})}

    def _update(self, app: str, **changes) -> None:
        with self._config_lock:
            self.db.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (f"integration_{app}", json.dumps({**self.config(app), **changes})))

    def key(self, app: str) -> str | None:
        return secrets.get_secret(NAMES[app], "api-key")

    def connected(self, app: str) -> bool:
        return bool(self.config(app)["url"] and self.key(app))

    def status(self, app: str) -> dict:
        c, error, key_set, hook_set = self.config(app), None, False, False
        try:
            key_set = bool(self.key(app))
            hook_set = bool(secrets.get_secret(NAMES[app], "webhook"))
        except secrets.SecretStoreError as e:
            error = str(e)
        return {"app": app, "name": NAMES[app], "url": c["url"], "key_set": key_set, "mappings": c["mappings"],
                "version": c.get("version"), "last_ok": c.get("last_ok"), "last_error": error or c.get("last_error"),
                "names": self.db.one("SELECT COUNT(*) n FROM arr_items WHERE app=?", (app,))["n"],
                "webhook_set": hook_set, "webhook_last": c.get("webhook_last")}

    def save(self, app: str, url: str, key: str | None) -> None:
        url = clean_url(url)
        if not key and (url != self.config(app)["url"] or not self.key(app)):
            raise ServiceError("Changing the server address requires re-entering the key for security")
        if key:
            secrets.set_secret(NAMES[app], "api-key", key)
        self._update(app, url=url, version=None, last_ok=None, last_error=None)

    def remove(self, app: str) -> None:
        for name in ("api-key", "webhook"):
            secrets.delete_secret(NAMES[app], name)
        self.db.execute("DELETE FROM settings WHERE key=?", (f"integration_{app}",))
        self.db.execute("DELETE FROM arr_items WHERE app=?", (app,))
        with self._lock:
            self._todo = {k: v for k, v in self._todo.items() if k[0] != app}
            self._next_sync.pop(app, None)

    def set_mapping(self, app: str, remote: str, local: str) -> None:
        """Record where a folder of the other server is on this computer."""
        with self._config_lock:
            rest = [m for m in self.config(app)["mappings"] if m["remote"] != remote]
            same = next((m["remote"] for m in rest if pathmap.contains(m["local"], local)
                         and pathmap.contains(local, m["local"])), None)
            if same:
                raise ServiceError(f"{local} is already {same} in {NAMES[app]}. Two of its folders cannot be the same "
                                   "folder here")
            self._update(app, mappings=[*rest, {"remote": remote, "local": local}])
        if app in arr.APPS:
            self._next_sync[app] = float("-inf")

    def match_folders(self, app: str) -> bool:
        """Find where Plex's folders are on this computer by the files in them: same name, same size, same folders
        above. Folders that were matched before, or have the same name here, are left alone. True if one was added."""
        if app not in mediaserver.SERVERS:
            return False
        client, added = self.client(app), []
        libs = [x["root_path"] for x in self.db.query("SELECT root_path FROM libraries")]
        known = {m["remote"] for m in self.config(app)["mappings"]}
        todo = [r for r in client.root_folders()
                if r not in known and not any(pathmap.contains(x, r) or pathmap.contains(r, x) for x in libs)]
        names = {pathmap.last_name(x).casefold() for x in libs}
        todo.sort(key=lambda r: pathmap.last_name(r).casefold() not in names)
        for remote in todo:
            local = next((p for m in added if (p := pathmap.sibling(remote, m["remote"], m["local"]))
                          and os.path.isdir(p)), None) or self._find_folder(client, remote)
            if local:
                added.append({"remote": remote, "local": local})
        if added:
            with self._config_lock:
                now = self.config(app)["mappings"]
                taken = {m["remote"] for m in now}
                self._update(app, mappings=[*now, *(m for m in added if m["remote"] not in taken)])
            for m in added:
                self.db.event("info", "integrations", f"{NAMES[app]}'s folder {m['remote']} is {m['local']} here")
        return bool(added)

    def _find_folder(self, client: mediaserver.MediaServer, remote: str) -> str | None:
        votes: Counter[str] = Counter()
        for file, size in islice(client.files(remote), LOOK_AT_FILES):
            for m in self.db.query("SELECT path FROM media_files WHERE size_bytes=? AND missing=0", (size,)):
                if root := pathmap.match_root(file, remote, m["path"]):
                    votes[root] += 1
            if votes and max(votes.values()) >= 3:
                break
        return votes.most_common(1)[0][0] if votes else None

    def _try_match(self, app: str) -> bool:
        """The same, where not finding anything is no problem."""
        try:
            return self.match_folders(app)
        except (ServiceError, secrets.SecretStoreError):
            return False

    # ---- requests --------------------------------------------------------
    def client(self, app: str) -> arr.ArrClient | mediaserver.MediaServer:
        url, key = self.config(app)["url"], self.key(app)
        if not url or not key:
            raise ServiceError(f"{NAMES[app]} is not set up")
        if app in mediaserver.SERVERS:
            return mediaserver.SERVERS[app](url, key, self.transport)
        return arr.ArrClient(app, url, key, self.transport)

    def _recorded(self, app: str, action):
        try:
            result = action()
        except (ServiceError, secrets.SecretStoreError) as e:
            if self.config(app)["url"]:
                self._update(app, last_error=str(e))
            raise
        self._update(app, last_ok=time.time(), last_error=None)
        return result

    def test(self, app: str) -> None:
        self._update(app, version=self._recorded(app, lambda: self.client(app).version()))
        self._try_match(app)

    def folders(self, app: str) -> list[dict]:
        """The server's media folders, where each is on this computer, and the library that covers it."""
        self._try_match(app)
        mappings = self.config(app)["mappings"]
        libs = self.db.query("SELECT name, root_path FROM libraries")
        out = []
        for remote in self._recorded(app, lambda: self.client(app).root_folders()):
            local = pathmap.to_local(remote, mappings)
            if local == remote and not os.path.isdir(local) and not any(m["remote"] == remote for m in mappings):
                local = None  # a path on the server, not on this computer
            lib = next((x["name"] for x in libs if local and pathmap.contains(x["root_path"], local)), None)
            out.append({"remote": remote, "local": local, "library": lib})
        return out

    def sync_names(self, app: str) -> int:
        """Read titles and episode numbers. Returns how many files got a better name."""
        roots = [x["root_path"] for x in self.db.query("SELECT root_path FROM libraries")]
        mappings = self.config(app)["mappings"]
        rows = self._recorded(app, lambda: self.client(app).items(
            mappings, lambda folder: any(pathmap.contains(r, folder) for r in roots)))
        metadata.save(self.db, app, rows, replace_all=True)
        return metadata.apply(self.db)

    # ---- incoming messages -----------------------------------------------
    def new_webhook_password(self, app: str) -> str:
        password = random_secrets.token_urlsafe(24)
        secrets.set_secret(NAMES[app], "webhook", password)
        return password

    def webhook_allowed(self, app: str, password: str) -> bool:
        expected = secrets.get_secret(NAMES[app], "webhook")
        return bool(expected) and hmac.compare_digest(expected.encode(), password.encode())

    def webhook(self, app: str, body: dict) -> dict:
        mappings = self.config(app)["mappings"]
        note = arr.read_webhook(app, body, mappings)
        self._update(app, webhook_last={"event": note.event[:40], "at": time.time()})
        if note.items:
            metadata.save(self.db, app, note.items)
        accepted = []
        for remote in note.files:
            local = pathmap.to_local(remote, mappings)
            problem = "its folder is not matched to a folder on this computer" if not local \
                else self.watcher.announce(local)
            if problem:
                self.db.event("warning", "integrations", f"{NAMES[app]} imported {remote}, but {problem}")
            else:
                accepted.append(os.path.basename(local))
        return {"event": note.event, "accepted": accepted}

    # ---- outgoing messages -----------------------------------------------
    def replaced(self, path: str) -> None:
        """A video was replaced: ask the servers that list it to look again."""
        for app, remote_id in metadata.owners(self.db, path):
            if self.connected(app):
                self._plan((app, remote_id))
        for app in mediaserver.SERVERS:
            if self.connected(app):
                self._plan((app, os.path.dirname(path)))

    def added(self, path: str) -> None:
        """A subtitle was put next to a video: ask Plex and Jellyfin to look again."""
        for app in mediaserver.SERVERS:
            if self.connected(app):
                self._plan((app, os.path.dirname(path)))

    def refresh_now(self, path: str) -> list[str]:
        """Ask the connected media servers to look at the folder of this video. Returns the names of those asked."""
        asked = []
        for app in mediaserver.SERVERS:
            if self.connected(app):
                if not self._recorded(app, lambda a=app: self._send((a, os.path.dirname(path)))):
                    raise ServiceError(f"{NAMES[app]} has no library with this folder")
                asked.append(NAMES[app])
        return asked

    def _plan(self, what: tuple) -> None:
        with self._lock:
            self._todo.setdefault(what, (self._clock() + GATHER_SECONDS, 0))

    def _send(self, what: tuple) -> bool:
        app, target = what
        client = self.client(app)
        if app in arr.APPS:
            client.rescan(target)
            return True
        def refresh() -> bool:
            return any([client.refresh(p) for p in pathmap.all_remote(target, self.config(app)["mappings"])])
        return refresh() or (self._try_match(app) and refresh())

    def _check_playing(self) -> None:
        r = self.db.one("SELECT value FROM settings WHERE key='pause_while_streaming'")
        reasons = []
        for app in mediaserver.SERVERS if r and json.loads(r["value"]) else ():
            try:
                if self.connected(app) and (n := self._recorded(app, self.client(app).playing)):
                    reasons.append(f"{n} video{'s' if n > 1 else ''} playing on {NAMES[app]}")
            except (ServiceError, secrets.SecretStoreError):
                pass  # cannot tell, so do not block conversions; the error is shown on the Settings page
        self._hold(" and ".join(reasons) or None)

    def tick(self) -> None:
        now = self._clock()
        if now >= self._next_playing:
            self._next_playing = now + PLAYING_EVERY_SECONDS
            self._check_playing()
        with self._lock:
            due = [(k, n) for k, (at, n) in self._todo.items() if at <= now]
            for k, _ in due:
                del self._todo[k]
        for what, failures in due:
            name = NAMES[what[0]]
            try:
                if self._recorded(what[0], lambda w=what: self._send(w)):
                    self.db.event("info", "integrations", f"{name} was asked to look at a changed folder")
                else:
                    self.db.event("warning", "integrations", f"no {name} library covers {what[1]}; check the folders "
                                                             "on the Settings page")
            except (ServiceError, secrets.SecretStoreError) as e:
                if failures < len(RETRY_SECONDS):
                    with self._lock:
                        self._todo.setdefault(what, (now + RETRY_SECONDS[failures], failures + 1))
                else:
                    self.db.event("warning", "integrations", f"{name} could not be told about a changed folder: {e}")
        for app in arr.APPS:
            if self._stop.is_set():
                return
            if now >= self._next_sync.get(app, float("-inf")) and self.connected(app):
                self._next_sync[app] = now + SYNC_EVERY_SECONDS
                try:
                    self.sync_names(app)
                except (ServiceError, secrets.SecretStoreError) as e:
                    self._next_sync[app] = now + RETRY_SECONDS[-1]
                    self.db.event("warning", "integrations", f"titles from {NAMES[app]} were not read: {e}")
