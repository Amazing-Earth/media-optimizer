"""Best-effort title / season / episode extraction from Radarr/Sonarr-style paths.

Radarr/Sonarr metadata (when connected) overrides these guesses; this keeps
the app useful with no integrations configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePath

_SXXEYY = re.compile(r"[Ss](\d{1,2})[ ._-]?[Ee](\d{1,3})")
_NXNN = re.compile(r"\b(\d{1,2})x(\d{2,3})\b")
_YEAR = re.compile(r"[\(\[ ._-]((?:19|20)\d{2})[\)\] ._-]")
_SEASON_DIR = re.compile(r"^(?:season|series|s)[ ._-]?(\d{1,2})$", re.I)
_JUNK = re.compile(r"[._]+")


@dataclass
class ParsedName:
    title: str
    year: int | None = None
    series: str | None = None
    season: int | None = None
    episode: int | None = None


def _clean(s: str) -> str:
    s = _JUNK.sub(" ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" -[]()")


def parse(rel_path: str, kind: str) -> ParsedName:
    p = PurePath(rel_path.replace("\\", "/"))
    stem = p.stem
    parts = list(p.parts[:-1])

    if kind == "tv":
        m = _SXXEYY.search(stem) or _NXNN.search(stem)
        season = int(m.group(1)) if m else None
        episode = int(m.group(2)) if m else None
        series = None
        # Prefer "Series/Season 01/file" folder layout.
        if parts:
            top = parts[0]
            series = _clean(_YEAR.sub(" ", f" {top} ")) or _clean(top)
            if season is None and len(parts) > 1:
                sm = _SEASON_DIR.match(parts[1].strip())
                if sm:
                    season = int(sm.group(1))
        if not series:
            series = _clean(stem[: m.start()]) if m else _clean(stem)
        title = _clean(stem[m.end():]) if m else _clean(stem)
        return ParsedName(title=title or stem, series=series, season=season, episode=episode)

    # Movies: "Title (Year)/Title (Year) [quality].mkv"
    source = parts[0] if parts else stem
    ym = _YEAR.search(f" {source} ") or _YEAR.search(f" {stem} ")
    year = int(ym.group(1)) if ym else None
    title = source
    if ym:
        idx = f" {title} ".find(ym.group(0))
        if idx > 0:
            title = f" {title} "[:idx]
    return ParsedName(title=_clean(title) or stem, year=year)
