"""Subtitles through the user's own Plex server, which searches OpenSubtitles with its own access.

Experimental. Fetching a subtitle file is in Plex's API reference (developer.plex.tv/pms, read
2026-12-16). Searching is not: the calls are the ones python-plexapi makes (searchSubtitles,
downloadSubtitles, removeSubtitles, setSelectedSubtitleStream).

Plex does not hand over a found subtitle directly. It first adds it to the film, and may switch
it on. So after reading the file we switch back to what was selected before and take the added
copy out again. If that fails, ``warning`` says so.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from .. import pathmap, secrets
from .base import Candidate, ProviderError, Query, UnusableFile, save_srt
from .http import ServiceError

WAIT_S = 30
_TEXT = {"srt", "subrip", "ass", "ssa", "vtt", "webvtt", "mov_text", ""}


def _yes(value) -> bool:
    return str(value).lower() in ("1", "true")


class PlexSubtitles:
    id, name, automatic = "plex", "Plex", False

    def __init__(self, hub, cache_dir: Path, sleep: Callable[[float], None] = time.sleep):
        self.hub, self.cache_dir, self._sleep, self.warning = hub, Path(cache_dir), sleep, ""

    @property
    def ready(self) -> bool:
        try:
            return self.hub.connected("plex")
        except secrets.SecretStoreError:
            return False

    def search(self, q: Query) -> Iterator[Candidate]:
        from ..subtitles import LANG2, parse_language
        try:
            plex = self.hub.client("plex")
            item = self._find(plex, q)
            found = plex.search_subtitles(item, LANG2.get(q.language, q.language))
        except (ServiceError, secrets.SecretStoreError) as e:
            raise ProviderError(str(e)) from None
        for s in found:
            language = parse_language(str(s.get("languageTag") or s.get("languageCode") or ""))
            if not s.get("key") or str(s.get("format") or s.get("codec") or "").lower() not in _TEXT \
                    or language not in (None, q.language):
                continue
            hearing, forced = _yes(s.get("hearingImpaired")), _yes(s.get("forced"))
            if (hearing and not q.hearing_impaired) or (forced and not q.forced):
                continue
            yield Candidate(str(s["key"]), str(s.get("title") or s.get("displayTitle") or "")[:200],
                            _yes(s.get("perfectMatch")), True, int(float(s.get("score") or 0)), 0.0, self.id,
                            q.language, hearing, forced, {"item": item, "tagged": language is not None})

    def _find(self, plex, q: Query) -> dict:
        def remote() -> list[str]:
            return pathmap.all_remote(q.path, self.hub.config("plex")["mappings"])

        def covered() -> bool:
            return any(pathmap.contains(r, p) for r in roots for p in remote())
        roots = plex.root_folders()
        if not covered():
            self.hub.match_folders("plex")
            if not covered():
                raise ProviderError(
                    f"This video is in {os.path.dirname(q.path)} here, but Plex's folders are "
                    f"{', '.join(roots) or 'empty'}. Open Settings, Plex, Folders, and enter where Plex's folder is "
                    "on this computer")
        item = next((x for p in remote() if (x := plex.find_file(p, q.kind == "tv", q.title))), None)
        if not item:
            raise ProviderError(f"Plex does not list {' or '.join(remote())}. Scan that library in Plex, "
                                "then search again")
        return item

    def _file(self, c: Candidate) -> Path:
        return self.cache_dir / (hashlib.sha256(str(c.file_id).encode()).hexdigest()[:32] + ".srt")

    def cached(self, c: Candidate) -> Path | None:
        return f if (f := self._file(c)).is_file() else None

    def download(self, c: Candidate) -> Path:
        self.warning = ""
        if f := self.cached(c):
            return f
        try:
            return self._download(c)
        except (ServiceError, secrets.SecretStoreError) as e:
            raise ProviderError(str(e)) from None

    def _put_back(self, plex, item: dict, selected: int, added: int) -> None:
        """Each step on its own, and then a look at the result: Plex sometimes answers 404 to a step it has done."""
        errors = []
        for step in (lambda: plex.select_subtitle(item, selected), lambda: plex.remove_subtitle(added)):
            try:
                step()
            except ServiceError as e:
                errors.append(str(e))
        if not errors:
            return
        try:
            now = {s["id"]: _yes(s.get("selected")) for s in plex.subtitle_streams(item)}
            stays, changed = added in now, next((i for i, on in now.items() if on), 0) != selected
        except ServiceError as e:
            errors.append(str(e))
            stays = changed = True
        said = f" ({'; '.join(dict.fromkeys(errors))})."
        if stays:
            self.warning = "Plex kept its own copy of this subtitle, and may have switched it on. Check the " \
                           "subtitle choice for this movie in Plex" + said
        elif changed:
            self.warning = "Your subtitle choice for this movie in Plex was not put back. Check it in Plex" + said

    def _download(self, c: Candidate) -> Path:
        plex, item = self.hub.client("plex"), c.extra["item"]
        before = plex.subtitle_streams(item)
        known = {s["id"] for s in before}
        selected = next((s["id"] for s in before if _yes(s.get("selected"))), 0)
        plex.add_subtitle(item, str(c.file_id))
        added = None
        for _ in range(WAIT_S):  # Plex answers before it has the file
            new = [s for s in plex.subtitle_streams(item) if s["id"] not in known and s.get("key")]
            added = next((s for s in new if s.get("sourceKey") == c.file_id), new[0] if len(new) == 1 else None)
            if added:
                break
            self._sleep(1)
        if not added:
            self.warning = "Plex may still add this subtitle to the movie and switch it on. Check the subtitle " \
                           "choice in Plex."
            raise UnusableFile("Plex did not deliver the subtitle in time")
        try:
            data = plex.read_subtitle(int(added["id"]))
        finally:
            self._put_back(plex, item, selected, int(added["id"]))
        if not data or re.match(rb"\s*<(html|!doctype)", data, re.I):
            raise UnusableFile("Plex did not send a text subtitle")
        return save_srt(data, ".srt", c.language, self._file(c))
