"""Which videos have subtitles in the user's language, from what the scans recorded. Reads the database only."""

from __future__ import annotations

from .db import Database

GROUPS = ("picture", "missing", "unchecked", "synced")
SOURCES = {"online": "an online search", "opensubtitles": "OpenSubtitles", "subsource": "SubSource", "plex": "Plex",
           "file": "your own file"}
_ACTIVE = "s.status IN ('queued','syncing','applying')"
_NOW = "s.status IN ('syncing','applying')"
# A request has no file yet. A track without a language tag may be in any language, so it counts.
_FULL = ("s.forced=0 AND (s.language IS NULL OR s.language=:lang) "
         "AND NOT (s.origin IS NOT NULL AND s.size_bytes IS NULL)")


def videos(db: Database, language: str) -> list[dict]:
    """Every video that could be read, each in exactly one group:

    * ``picture``: only picture subtitles in this language,
    * ``missing``: none in this language,
    * ``unchecked``: text that was not compared with the speech yet, or did not pass,
    * ``synced``: text that matches the speech.

    ``state``: ``busy`` (being worked on), ``waiting`` (for its turn), ``tried`` (searched before without success),
    ``attention`` (waits for the user) or ``ready`` (a bulk action would include it).
    """
    rows = db.query(f"""
        SELECT m.id, m.title, m.year, m.series, m.season, m.episode, m.path, l.kind,
          COALESCE(SUM(s.is_text=1 AND {_FULL}), 0) AS text,
          COALESCE(SUM(s.is_text=0 AND {_FULL}), 0) AS picture,
          COALESCE(SUM(s.is_text=1 AND {_FULL} AND s.status IN ('synced','in_sync','rejected','reported')), 0) AS done,
          COALESCE(SUM(s.is_text=1 AND {_FULL} AND s.status='found'), 0) AS new,
          COALESCE(SUM({_ACTIVE} AND (s.language IS NULL OR s.language=:lang)), 0) AS active,
          COALESCE(SUM({_NOW} AND (s.language IS NULL OR s.language=:lang)), 0) AS busy,
          COALESCE(SUM(s.request IS NOT NULL AND s.size_bytes IS NULL AND s.language=:lang AND NOT {_ACTIVE}
                       AND s.status<>'failed'), 0) AS tried
        FROM media_files m JOIN libraries l ON l.id=m.library_id LEFT JOIN subtitles s ON s.media_id=m.id
        WHERE m.missing=0 AND m.probe_json IS NOT NULL AND m.probe_error IS NULL GROUP BY m.id
        ORDER BY COALESCE(m.series, m.title) COLLATE NOCASE, m.season, m.episode, m.id""", {"lang": language})
    for r in rows:
        text, picture, done, new, active, busy, tried = (
            r.pop(k) for k in ("text", "picture", "done", "new", "active", "busy", "tried"))
        r["group"] = "synced" if done else "unchecked" if text else "picture" if picture else "missing"
        if busy:
            r["state"] = "busy"
        elif active:
            r["state"] = "waiting"
        elif r["group"] == "unchecked":
            r["state"] = "ready" if new else "attention"
        else:
            r["state"] = "tried" if tried else "ready"
    return rows


def ready(db: Database, language: str, group: str) -> list[int]:
    return [r["id"] for r in videos(db, language) if (r["group"], r["state"]) == (group, "ready")]


def result(s: dict) -> str:
    """What was done with one checked subtitle: "English synced: shifted +1.8 s, from Plex"."""
    from .subtitles import LANGUAGE_NAMES
    name = LANGUAGE_NAMES.get(s["language"], s["language"]) or "Unknown language"
    where = "inside the video" if s["kind"] == "embedded" else \
        f"from {SOURCES.get(s['origin'], s['origin'])}" if s["origin"] else "file next to the video"
    if s["status"] == "rejected":
        return f"{name} left as it was, {where}"
    if s["status"] == "reported":
        return f"{name} compared in a test run, nothing saved, {where}"
    if s["scale"] is not None and abs(s["scale"] - 1) >= 0.0005:
        return f"{name} synced: speed corrected, {where}"
    if s["status"] == "in_sync" or "already matches" in (s["message"] or ""):
        return f"{name} already matched the speech, {where}"
    moved = f"shifted {s['offset_s']:+.1f} s, " if s["offset_s"] is not None else ""
    return f"{name} synced: {moved}{where}"


def overview(db: Database, language: str, group: str | None, limit: int) -> dict:
    """Counts for every group, and the first videos of one: ``group``, or else the first that has any."""
    rows = videos(db, language)
    of = {g: [r for r in rows if r["group"] == g] for g in GROUPS}
    group = group or next((g for g in GROUPS if of[g]), GROUPS[0])
    if group == "synced":
        shown = {r["id"]: r for r in of[group][:limit]}
        marks = ",".join("?" * len(shown))
        for s in db.query(f"SELECT * FROM subtitles WHERE media_id IN ({marks}) AND is_text=1 AND forced=0 "
                          "AND (language IS NULL OR language=?) AND status IN "
                          "('synced','in_sync','rejected','reported') AND NOT "
                          "(origin IS NOT NULL AND size_bytes IS NULL) ORDER BY id", (*shown, language)):
            shown[s["media_id"]].setdefault("results", []).append(result(s))
    return {"language": language, "total": len(rows), "group": group, "items": of[group][:limit],
            "groups": {g: {"count": len(v), "ready": sum(r["state"] == "ready" for r in v)} for g, v in of.items()}}
