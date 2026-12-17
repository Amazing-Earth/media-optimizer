"""A subtitle file the user gave to the app. It is compared with the speech like one from a site."""

from __future__ import annotations

from pathlib import Path

from .base import Candidate, UnusableFile


class OwnFile:
    id, name, automatic, ready, warning = "file", "your own file", False, True, ""

    def search(self, query):
        return iter(())

    def cached(self, c: Candidate) -> bool:
        return True  # nothing is downloaded

    def download(self, c: Candidate) -> Path:
        path = Path(c.file_id)
        if not path.is_file():
            raise UnusableFile("the app no longer has this file; add it again")
        return path
