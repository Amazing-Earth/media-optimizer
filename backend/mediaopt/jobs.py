"""Persistent conversion queue (spec §11)."""

from __future__ import annotations

import json
import os
import sqlite3
import time

from . import converted, profiles, tracks
from .db import Database
from .subtitles import my_languages

ACTIVE = ("queued", "preparing", "converting", "verifying", "review_required", "replacing")
RUNNING = ("preparing", "converting", "verifying", "replacing")
FINAL = ("completed", "failed", "cancelled", "rejected", "skipped")


class QueueError(ValueError):
    pass


def enqueue(db: Database, media_ids: list[int], profile: str | None = None, priority: int = 0,
            hardware: str | None = None, again: bool = True, codec: str | None = None,
            check_subtitles: bool | None = None, subtitle_tracks: dict | None = None,
            skip_sample: bool = False) -> dict:
    """``codec``: convert to this video format instead of the profile's own.
    ``again``: also queue files that were already converted. Otherwise they are returned under ``converted``.
    ``check_subtitles``: compare and look for text subtitles while converting; None follows the library.
    ``subtitle_tracks``: which existing tracks to keep, see ``tracks.subtitle_choice``; None follows the library."""
    added, skipped, done = [], [], []
    ending, names = converted.suffix(db), profiles.names(db)
    pos = db.one("SELECT COALESCE(MAX(position),0) AS p FROM jobs")["p"]
    mine = my_languages(db)
    with db.tx():  # all at once: one write for a batch of thousands
        for mid in media_ids:
            m = db.one("SELECT m.*, l.profile AS lib_profile, l.hardware AS lib_hw, "
                       "l.subtitle_tracks AS lib_tracks FROM media_files m "
                       "JOIN libraries l ON l.id=m.library_id WHERE m.id=?", (mid,))
            if not m or m["missing"]:
                skipped.append({"media_id": mid, "reason": "not found"})
                continue
            if db.one("SELECT 1 FROM jobs WHERE media_id=? AND replacement_state IN ('deferred','pending')", (mid,)):
                skipped.append({"media_id": mid, "reason": "unresolved replacement; check the recovery log"})
                continue
            if m["keep_as_is"]:
                skipped.append({"media_id": mid, "reason": "marked Don't convert"})
                continue
            prof = profile or m["lib_profile"]
            if codec:
                prof = profiles.get(f"{prof.partition('@')[0]}@{codec}", db)["key"]
            if not profiles.get(prof, db).get("convert", True):
                skipped.append({"media_id": mid, "reason": "profile does not convert"})
                continue
            if not again and m["status"] not in ACTIVE and (was := converted.describe(m, ending)):
                was["with"] = names.get(was["with"], was["with"])
                done.append({"media_id": mid, "name": m["rel_path"], **was})
                continue
            pos += 1
            choice = None
            if subtitle_tracks:
                count = len((json.loads(m["probe_json"] or "null") or {}).get("subtitles") or [])
                choice = tracks.subtitle_choice(subtitle_tracks, m["lib_tracks"], mine, count)
                if subtitle_tracks["mode"] == "auto" and choice["mode"] == m["lib_tracks"]:
                    choice = None  # follows the library
            try:
                cur = db.execute(
                    "INSERT INTO jobs(media_id, profile, status, priority, position, hardware, source_size, "
                    "source_mtime_ns, check_subtitles, subtitle_tracks, skip_sample) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, prof, "queued", priority, pos, hardware or m["lib_hw"], m["size_bytes"], m["mtime_ns"],
                     check_subtitles, json.dumps(choice) if choice else None, int(bool(skip_sample))),
                )
            except sqlite3.IntegrityError:
                skipped.append({"media_id": mid, "reason": "already queued"})
                continue
            db.execute("UPDATE media_files SET status='queued' WHERE id=?", (mid,))
            added.append(cur.lastrowid)
    return {"added": added, "skipped": skipped, "converted": done}


# The graphics card encoded or read the picture: its command names an NVIDIA, Intel or AMD encoder, or a decoder.
USED_GPU = ("j.command LIKE '%nvenc%' OR j.command LIKE '%_qsv%' OR j.command LIKE '%_vce%' "
            "OR j.command LIKE '%--enable-hw-decoding%'")


def list_jobs(db: Database, statuses: tuple[str, ...] | None = None, limit: int = 500) -> list[dict]:
    sql = ("SELECT j.id, j.media_id, j.profile, j.status, j.priority, j.position, j.hardware, j.progress, "
           "j.fps, j.eta_s, j.source_size, j.output_size, j.output_path, j.engine_version, j.message, j.attempts, "
           "j.verified_sha256 IS NOT NULL AS content_verified, j.replacement_state, j.steps, j.created_at, "
           "j.track_problems, j.audio_leave_out, "
           f"({USED_GPU}) AS used_gpu, "
           "j.started_at, j.finished_at, m.path, m.title, m.series, m.season, m.episode, "
           "m.resolution, m.video_codec, "
           "(l.protection_mode='manual_approval' OR j.status='review_required') AS asks_first, "
           "COALESCE(j.check_subtitles, l.add_synced_subtitles OR l.download_subtitles) AS checks_subtitles "
           "FROM jobs j JOIN media_files m ON m.id=j.media_id JOIN libraries l ON l.id=m.library_id")
    params: list = []
    if statuses:
        sql += f" WHERE j.status IN ({','.join('?' * len(statuses))})"
        params += list(statuses)
    sql += " ORDER BY CASE WHEN j.status IN ('preparing','converting','verifying','replacing') THEN 0 ELSE 1 END, " \
           "j.priority DESC, j.position ASC LIMIT ?"
    params.append(limit)
    rows = db.query(sql, params)
    names = {k: profiles.name_of(k, db) for k in {r["profile"] for r in rows}}
    return [{**r, "content_verified": bool(r["content_verified"]), "profile_name": names[r["profile"]],
             "steps": step_times(r["steps"]),
             "track_problems": json.loads(r["track_problems"]) if r["track_problems"] else [],
             "audio_leave_out": json.loads(r["audio_leave_out"]) if r["audio_leave_out"] else []} for r in rows]


def step_times(steps: str | None) -> list[dict]:
    """How long each step took or has taken so far. A step that came back, such as saving after the approval,
    is added up; waiting for the approval is no step and does not count."""
    out: dict[str, dict] = {}
    for name, start, end in json.loads(steps or "[]"):
        if name == PAUSED:
            continue
        s = out.setdefault(name, {"name": name, "seconds": 0.0, "running": False})
        s["seconds"] = round(s["seconds"] + max(0.0, (end or time.time()) - start), 1)
        s["running"] = end is None
    return list(out.values())


PAUSED = "_paused"  # time spent under Pause now, which counts for no step


def pause_steps(db: Database, on: bool) -> None:
    """Pause now stops the clock of each running step; continuing starts it again from there."""
    now = round(time.time(), 1)
    for r in db.query("SELECT id, steps FROM jobs WHERE status IN ('preparing','converting','verifying') "
                      "AND steps IS NOT NULL"):
        steps = json.loads(r["steps"])
        if not steps or steps[-1][2] is not None:
            continue
        if on and steps[-1][0] != PAUSED:
            steps[-1][2] = now
            steps.append([PAUSED, now, None])
        elif not on and steps[-1][0] == PAUSED:
            steps.pop()
            before = [x for x in steps if x[0] != PAUSED]
            if before:
                steps.append([before[-1][0], now, None])
        else:
            continue
        db.execute("UPDATE jobs SET steps=? WHERE id=?", (json.dumps(steps), r["id"]))


def begin_step(db: Database, job_id: int, name: str | None) -> None:
    """Note that a step begins now, which ends the one before. None only ends it."""
    row = db.one("SELECT steps FROM jobs WHERE id=?", (job_id,))
    steps = json.loads(row["steps"] or "[]") if row else []
    now = round(time.time(), 1)
    if steps and steps[-1][0] == PAUSED and steps[-1][2] is None:
        steps.pop()  # under Pause now: the clock of the next step waits for continuing
        if name:
            steps += [[name, now, now], [PAUSED, now, None]]
        db.execute("UPDATE jobs SET steps=? WHERE id=?", (json.dumps(steps), job_id))
        return
    if steps and steps[-1][2] is None:
        if steps[-1][0] == name:
            return
        steps[-1][2] = now
    elif name is None:
        return
    if name:
        steps.append([name, now, None])
    db.execute("UPDATE jobs SET steps=? WHERE id=?", (json.dumps(steps), job_id))


def pending_outputs(db: Database) -> set[str]:
    """Converted files that wait for approval beside their originals. They are not media yet."""
    return {os.path.normcase(r["output_path"]) for r in db.query(
        "SELECT output_path FROM jobs WHERE output_path IS NOT NULL AND status IN "
        f"({','.join('?' * len(ACTIVE))})", ACTIVE)}


def claim_next(db: Database, worker_type: str, worker_hw_ok) -> dict | None:
    """Atomically move the next queued job to 'preparing'."""
    with db.tx() as c:
        rows = c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY priority DESC, position ASC").fetchall()
        for r in rows:
            if worker_hw_ok(dict(r)):
                c.execute("UPDATE jobs SET status='preparing', started_at=datetime('now'), attempts=attempts+1, "
                          "steps=NULL "
                          "WHERE id=?", (r["id"],))
                return dict(c.execute("SELECT * FROM jobs WHERE id=?", (r["id"],)).fetchone())
    return None


def set_status(db: Database, job_id: int, status: str, message: str | None = None, **fields) -> None:
    sets = ["status=?"]
    params: list = [status]
    if status not in RUNNING:
        begin_step(db, job_id, None)
    if status in ("review_required", "completed"):
        fields = {"progress": 100, "eta_s": None, **fields}
    if message is not None:
        sets.append("message=?")
        params.append(message)
    for k, v in fields.items():
        sets.append(f"{k}=?")
        params.append(v)
    if status in FINAL:
        sets.append("finished_at=datetime('now')")
    params.append(job_id)
    db.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", params)
    media_status = {"rejected": "skipped", "cancelled": "eligible"}.get(status, status)
    db.execute("UPDATE media_files SET status=CASE WHEN ?='eligible' AND (converted_at IS NOT NULL OR converted_copy) "
               "THEN 'skipped' ELSE ? END WHERE id=(SELECT media_id FROM jobs WHERE id=?)",
               (media_status, media_status, job_id))


def append_log(db: Database, job_id: int, text: str, max_len: int = 200_000) -> None:
    db.execute("UPDATE jobs SET log = substr(log || ?, -?) WHERE id=?", (text, max_len, job_id))


def move(db: Database, job_id: int, before_job_id: int | None) -> None:
    """Reorder: place job before another (or at the end when None)."""
    with db.tx():
        def queued(key):
            item = db.one("SELECT priority, position FROM jobs WHERE id=? AND status='queued'", (key,))
            if not item:
                raise QueueError("the selected job is no longer queued")
            return item
        queued(job_id)
        if before_job_id == job_id:
            return
        if before_job_id is None:
            last = db.one("SELECT MIN(priority) AS priority, MAX(position)+1 AS p FROM jobs WHERE status='queued'")
            priority, pos = last["priority"], last["p"]
        else:
            target = queued(before_job_id)
            priority = target["priority"]
            prev = db.one("SELECT MAX(position) AS p FROM jobs WHERE status='queued' AND priority=? AND position < ?",
                          (priority, target["position"]))["p"]
            pos = ((prev if prev is not None else target["position"] - 1) + target["position"]) / 2
        db.execute("UPDATE jobs SET priority=?, position=? WHERE id=?", (priority, pos, job_id))


def retry(db: Database, job_id: int, hardware: str | None = None) -> None:
    """``hardware``: "cpu" to convert with the processor this time, whatever the job used."""
    j = db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not j or j["status"] not in ("failed", "cancelled", "rejected", "skipped"):
        raise QueueError("only failed, cancelled, rejected or skipped jobs can be retried")
    if profiles.name_of(j["profile"], db) == "deleted profile":
        raise QueueError("the profile of this job was deleted; add the video to the queue again")
    enq = enqueue(db, [j["media_id"]], j["profile"], j["priority"], hardware or j["hardware"],
                  check_subtitles=j["check_subtitles"],
                  subtitle_tracks=json.loads(j["subtitle_tracks"]) if j["subtitle_tracks"] else None,
                  skip_sample=(j["status"] == "skipped" or bool(j.get("skip_sample")) or hardware is not None))
    if enq["added"] and j.get("audio_leave_out"):
        db.execute("UPDATE jobs SET audio_leave_out=? WHERE id=?", (j["audio_leave_out"], enq["added"][0]))
    if not enq["added"]:
        raise QueueError(enq["skipped"][0]["reason"] if enq["skipped"] else "could not retry")


# Checks of the picture itself, which another encoder and decoder can change. Dolby Vision, HDR, sound and subtitle
# checks fail the same way on the processor.
PICTURE_CHECKS = ("output readable", "duration matches", "video stream present", "10-bit picture", "resolution kept",
                  "nonempty media", "decodes without errors")


def _picture_failed(db: Database, job_id: int) -> bool:
    log = (db.one("SELECT log FROM jobs WHERE id=?", (job_id,)) or {}).get("log") or ""
    return any(f"FAIL {name}" in log for name in PICTURE_CHECKS)


def gpu_failures(db: Database, hidden: list[int]) -> list[dict]:
    """Failed checks of conversions that used the graphics card, newest first, for which nothing newer was queued.

    Trying the processor instead may give a result that passes."""
    newest = [r["id"] for r in db.query("SELECT id FROM jobs WHERE status='failed' ORDER BY id DESC LIMIT 200")]
    rows = [r for r in list_jobs(db, ("failed",), 100000) if r["id"] in set(newest)
            if r["used_gpu"] and (r["message"] or "").startswith("Verification failed") and r["id"] not in hidden
            and _picture_failed(db, r["id"])]
    newer = {r["media_id"]: r["n"] for r in db.query("SELECT media_id, MAX(id) AS n FROM jobs GROUP BY media_id")}
    return sorted((r for r in rows if newer.get(r["media_id"]) == r["id"]), key=lambda r: -r["id"])


def why_not_again(db: Database, job: dict, leave_out: list[int]) -> str | None:
    """Why ``job`` cannot be queued again without these sound tracks, or None. Asked before its result is thrown
    away, so a refusal keeps the finished file."""
    m = db.one("SELECT missing, keep_as_is, probe_json FROM media_files WHERE id=?", (job["media_id"],))
    if not m or m["missing"]:
        return "the original is no longer there"
    if m["keep_as_is"]:
        return "it is marked Don't convert"
    if db.one("SELECT 1 FROM jobs WHERE media_id=? AND id<>? AND replacement_state IN ('deferred','pending')",
              (job["media_id"], job["id"])):
        return "unresolved replacement; check the recovery log"
    if not profiles.get(job["profile"], db).get("convert", True):
        return "its profile does not convert"
    count = len((json.loads(m["probe_json"] or "null") or {}).get("audio") or [])
    gone = {*(json.loads(job["audio_leave_out"]) if job.get("audio_leave_out") else []), *leave_out}
    if not leave_out or any(not 0 <= i < count for i in gone):
        return "unknown sound track"
    if len(gone) >= count:
        return "that would leave the video without sound"
    return None


def again_without(db: Database, job: dict, leave_out: list[int]) -> int:
    """Queue the video again like ``job``, leaving out these sound tracks (positions among the original's).

    The caller has dismissed ``job`` first. Returns the new job's id."""
    media = db.one("SELECT probe_json FROM media_files WHERE id=?", (job["media_id"],))
    count = len((json.loads(media["probe_json"] or "null") or {}).get("audio") or []) if media else 0
    gone = sorted({*(json.loads(job["audio_leave_out"]) if job.get("audio_leave_out") else []), *leave_out})
    if not gone or any(not 0 <= i < count for i in gone):
        raise QueueError("unknown sound track")
    if len(gone) >= count:
        raise QueueError("that would leave the video without sound")
    enq = enqueue(db, [job["media_id"]], job["profile"], job["priority"], job["hardware"],
                  check_subtitles=job["check_subtitles"],
                  subtitle_tracks=json.loads(job["subtitle_tracks"]) if job["subtitle_tracks"] else None,
                  skip_sample=True)
    if not enq["added"]:
        raise QueueError(enq["skipped"][0]["reason"] if enq["skipped"] else "could not queue it again")
    db.execute("UPDATE jobs SET audio_leave_out=? WHERE id=?", (json.dumps(gone), enq["added"][0]))
    return enq["added"][0]


def recover_after_restart(db: Database) -> int:
    """Jobs interrupted mid-encode restart from the beginning (HandBrake cannot resume)."""
    rows = db.query("SELECT id FROM jobs WHERE status IN ('preparing','converting','verifying')")
    for r in rows:
        set_status(db, r["id"], "queued", "restarted after interruption (encoding restarts from the beginning)",
                   progress=0, fps=None, eta_s=None)
    return len(rows)
