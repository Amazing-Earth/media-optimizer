"""Conversion workers: run the full safe pipeline for each queued job (spec §12).

Each worker is a thread that claims one job at a time. HandBrakeCLI runs as a
child process at reduced priority; its stdout progress lines are parsed live.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import converted, jobs, profiles, replace, scanner, subtracks, tracks
from .db import Database
from .engines import dynamic_hdr, handbrake, verify
from .engines.ffprobe import ProbeError, probe
from .providers.opensubtitles import OpenSubtitles
from .providers.subsource import SubSource
from .subtitles import my_languages

POLL_SECONDS = 2.0
STOP_SECONDS = 20  # how long a stop waits for running jobs to end
_WARNINGS = "\nWarnings: "  # separates the warnings line from the rest of a job message


class Cancelled(Exception):
    pass


class NoSpace(RuntimeError):
    """The temporary folder is too full for this file."""


def _remove(path: Path, seconds: float = 10) -> None:
    """Delete a file. Another program, such as a virus scanner, may hold it for a moment."""
    end = time.monotonic() + seconds
    while True:
        try:
            return path.unlink(missing_ok=True)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.25)


class WorkerPool:
    def __init__(self, db: Database, data_dir: Path, handbrake_path: str | None = None,
                 ffprobe_path: str | None = None, ffmpeg_path: str | None = None):
        self.db = db
        self.data_dir = Path(data_dir)
        self.work_dir = self.data_dir / "work"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.hb_override, self.ffprobe_path, self.ffmpeg_path = handbrake_path, ffprobe_path, ffmpeg_path
        self.replacer = replace.Replacer(self.data_dir / "journal")
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self.paused = threading.Event()
        self.held: str | None = None  # why conversions wait, e.g. someone is watching a video
        self._encoders: dict[int, subprocess.Popen] = {}
        self._wanted = {"cpu": 0, "gpu": 0}
        self._running = False
        self._procs: dict[int, subprocess.Popen] = {}
        self._cancel: set[int] = set()
        self.checking: set[int] = set()  # jobs that are comparing subtitles with the speech
        self._skip: set[int] = set()  # of those, the ones that should go on without
        self._lock = threading.Lock()
        self.hb: handbrake.HandBrakeInfo | None = None
        self.provider = OpenSubtitles(db, self.data_dir / "cache" / "opensubtitles")
        self.subsource = SubSource(db, self.data_dir / "cache" / "subsource")
        self.plex_subtitles = None  # set when the connections are there
        self.on_added: Callable[[str], None] = lambda path: None  # a subtitle was saved next to a video
        self._media_locks: dict[int, threading.Lock] = {}
        self.on_replaced: Callable[[str], None] = lambda path: None

    def subtitle_order(self) -> list[tuple]:
        """Every place to find subtitles in the user's order, with whether it is switched on."""
        known = {s.id: s for s in (self.plex_subtitles, self.provider, self.subsource) if s}
        saved = [x for x in self.setting("subtitle_sources", []) if x["id"] in known]
        rest = [{"id": k, "enabled": True} for k in known if k not in {x["id"] for x in saved}]
        return [(known[x["id"]], bool(x["enabled"])) for x in saved + rest]

    def subtitle_sources(self, automatic: bool = False) -> list:
        """Those that can be used now. ``automatic``: only the ones that conversions may use by themselves."""
        return [s for s, on in self.subtitle_order() if on and s.ready and (s.automatic or not automatic)]

    def media_lock(self, media_id: int) -> threading.Lock:
        """Held while a video is read for subtitle sync or replaced, so the two never overlap."""
        with self._lock:
            return self._media_locks.setdefault(media_id, threading.Lock())

    # ---- settings ------------------------------------------------------
    def setting(self, key: str, default):
        r = self.db.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    # ---- lifecycle -----------------------------------------------------
    def startup_recovery(self) -> None:
        for a in self.replacer.recover_all():
            self.db.event("warning", "recovery", f"Interrupted replacement {a}")
            job = self.db.one("SELECT status FROM jobs WHERE id=?", (a.get("job_id"),))
            if job and job["status"] != "completed":
                status = "completed" if a["action"] == "rolled forward" else "review_required"
                jobs.set_status(self.db, a["job_id"], status, f"recovered after restart: {a['action']}")
        n = jobs.recover_after_restart(self.db)
        if n:
            self.db.event("warning", "queue", f"{n} interrupted job(s) re-queued; encoding restarts from the beginning")

    def start(self) -> None:
        self.hb = handbrake.detect(self.hb_override, self.data_dir)
        self.startup_recovery()
        self._running = True
        self.apply_worker_counts()

    def apply_worker_counts(self) -> None:
        """Start or retire workers to match the settings. A busy worker finishes its job first."""
        if not self._running:
            return
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            alive = {t.name for t in self._threads}
            for kind in ("cpu", "gpu"):
                self._wanted[kind] = int(self.setting(f"{kind}_workers", 1))
                for i in range(self._wanted[kind]):
                    name = f"worker-{kind}-{i}"
                    if name not in alive:
                        t = threading.Thread(target=self._loop, args=(kind, i), daemon=True, name=name)
                        self._threads.append(t)
                        t.start()

    def hold(self, reason: str | None) -> None:
        """Suspend running encodes and start no new ones until called with None."""
        with self._lock:
            changed = bool(reason) != bool(self.held)
            self.held = reason
            if changed:
                for p in self._encoders.values():
                    _suspend(p, bool(reason))
        if changed:
            self.db.event("info", "worker", f"Conversions wait: {reason}" if reason else "Conversions continue")

    def stop(self) -> None:
        """End running conversions. Their jobs keep their status, so the next start queues them again."""
        self._stop.set()
        with self._lock:
            procs, threads = list(self._procs.values()), list(self._threads)
        for p in procs:
            _suspend(p, False)
            _terminate(p)
        end = time.monotonic() + STOP_SECONDS
        for t in threads:
            t.join(timeout=max(0, end - time.monotonic()))

    def cancel(self, job_id: int) -> bool:
        j = self.db.one("SELECT status FROM jobs WHERE id=?", (job_id,))
        if not j:
            return False
        if j["status"] in ("queued", "review_required"):
            out = self.db.one("SELECT output_path FROM jobs WHERE id=?", (job_id,))
            if out and out["output_path"]:
                Path(out["output_path"]).unlink(missing_ok=True)
            jobs.set_status(self.db, job_id, "cancelled", "cancelled by user")
            return True
        if j["status"] == "replacing":
            return False  # never interrupt a replacement midway
        with self._lock:
            self._cancel.add(job_id)
            p = self._procs.get(job_id)
            if p:
                _suspend(p, False)
                _terminate(p)
        return True

    def skip_check(self, job_id: int) -> bool:
        """End the subtitle check of a running job, so that it starts converting. What was finished is kept."""
        with self._lock:
            if job_id not in self.checking:
                return False
            self._skip.add(job_id)
            p = self._procs.get(job_id)
            if p:
                _terminate(p)
        self.db.execute("UPDATE jobs SET check_subtitles=0 WHERE id=?", (job_id,))  # also if it has to start again
        return True

    # ---- loop ----------------------------------------------------------
    def _hw_ok(self, kind: str):
        verified = self.setting("verified_hw_encoders", [])

        def ok(job: dict) -> bool:
            enc, wtype = profiles.choose_encoder(profiles.get(job["profile"], self.db), job["hardware"], verified,
                                                 self.hb.encoders if self.hb else [])
            return wtype == kind
        return ok

    def _loop(self, kind: str, i: int) -> None:
        while not self._stop.is_set():
            with self._lock:
                if i >= self._wanted[kind]:
                    self._threads.remove(threading.current_thread())
                    return
            if self.paused.is_set() or self.held or not self.hb or not self._in_schedule():
                time.sleep(POLL_SECONDS)
                continue
            job = jobs.claim_next(self.db, kind, self._hw_ok(kind))
            if not job:
                time.sleep(POLL_SECONDS)
                continue
            try:
                self.run_job(job)
            except Cancelled:
                jobs.set_status(self.db, job["id"], "cancelled", "cancelled by user")
            except NoSpace as e:  # the rest of a batch would fail in the same way
                jobs.set_status(self.db, job["id"], "queued", str(e))
                self.paused.set()
                self.db.event("warning", "worker", f"Processing paused: {e}")
            except Exception as e:  # any failure leaves the original untouched
                if self._stop.is_set() and self._interrupted(job["id"]):
                    continue
                jobs.set_status(self.db, job["id"], "failed", str(e)[:1000])
                self.db.event("error", "worker", f"Job {job['id']} failed: {e}")
            finally:
                self._cleanup_output(job["id"])
                shutil.rmtree(self.work_dir / f"job-{job['id']}-subs", ignore_errors=True)
                with self._lock:
                    self._cancel.discard(job["id"])
                    self._procs.pop(job["id"], None)
                    self._encoders.pop(job["id"], None)

    def _interrupted(self, jid: int) -> bool:
        j = self.db.one("SELECT status FROM jobs WHERE id=?", (jid,))
        return bool(j) and j["status"] in ("preparing", "converting", "verifying")

    def _cleanup_output(self, jid: int) -> None:
        j = self.db.one("SELECT status, output_path FROM jobs WHERE id=?", (jid,))
        if j and j["output_path"] and j["status"] in ("failed", "cancelled", "rejected"):
            try:
                _remove(Path(j["output_path"]))
            except OSError as e:  # must not end the worker
                self.db.event("warning", "worker", f"Job {jid}: could not delete {j['output_path']}: {e}")

    def _in_schedule(self) -> bool:
        win = self.setting("processing_window", None)  # e.g. {"start": "23:00", "end": "07:00"}
        if not win:
            return True
        now = time.strftime("%H:%M")
        s, e = win["start"], win["end"]
        return (s <= now < e) if s <= e else (now >= s or now < e)

    # ---- pipeline ------------------------------------------------------
    def run_job(self, job: dict) -> None:
        jid = job["id"]
        media = self.db.one("SELECT * FROM media_files WHERE id=?", (job["media_id"],))
        lib = self.db.one("SELECT * FROM libraries WHERE id=?", (media["library_id"],))
        prof = profiles.get(job["profile"], self.db)
        src = media["path"]
        log = lambda t: jobs.append_log(self.db, jid, f"[{time.strftime('%H:%M:%S')}] {t}\n")  # noqa: E731

        # 1-2. analyse + record original
        jobs.begin_step(self.db, jid, "prepare")
        if not os.path.exists(src):
            raise RuntimeError("source file no longer exists")
        st = os.stat(src)
        if st.st_size != job["source_size"] or st.st_mtime_ns != job["source_mtime_ns"]:
            raise RuntimeError("source changed since it was queued; rescan the library")
        try:
            src_info, _ = probe(src, self.ffprobe_path)
        except ProbeError as e:
            raise RuntimeError(f"source analysis failed: {e}") from e
        log(f"Source: {src_info.video_codec} {src_info.width}x{src_info.height} {src_info.hdr or 'SDR'}, "
            f"{len(src_info.audio)} audio, {len(src_info.subtitles)} subtitle, {src_info.chapter_count} chapters")

        mine = my_languages(self.db)
        choice = tracks.subtitle_choice(json.loads(job["subtitle_tracks"]) if job["subtitle_tracks"] else None,
                                        lib["subtitle_tracks"], mine, len(src_info.subtitles))
        first: list[int] = []
        if prof.get("keep_subtitles", True):
            first, _ = tracks.decide_subtitles(prof, src_info.subtitles, choice)
            problem = tracks.conflict({**prof, "subtitle_indexes": first}, src_info.hdr, src_info.subtitles)
        else:
            problem = tracks.conflict(prof, src_info.hdr, src_info.subtitles)
        if problem:  # say so now, not after hours of encoding
            raise RuntimeError(problem)

        verified = self.setting("verified_hw_encoders", [])
        enc, _ = profiles.choose_encoder(prof, job["hardware"], verified, self.hb.encoders)
        dyn = dynamic_hdr.plan(prof, enc, src_info, dynamic_hdr.read(src, self.ffprobe_path)
                               if src_info.hdr else dynamic_hdr.Dynamic())
        if dyn.found:
            log(f"The original has {dyn.found}. " + (f"It will be lost: {dyn.reason}" if dyn.reason else "It is kept"))
        if dyn.how == "inject" and dyn.found.dv_profile is not None:
            prof = {**prof, "crop_mode": "none"}  # its instructions say where the picture is

        # 3. temporary storage
        tmp_root = Path(lib["temp_path"] or self.work_dir)
        tmp_root.mkdir(parents=True, exist_ok=True)
        if not replace.free_space_ok(str(tmp_root), st.st_size * (2 if dyn.how == "inject" else 1)):
            raise NoSpace(f"waiting for free space in {tmp_root}. Approve finished conversions or free up space, "
                          "then press Resume processing")
        beside = lib["protection_mode"] in ("manual_approval", "separate_output")
        if beside and not replace.free_space_ok(os.path.dirname(src), st.st_size):
            raise NoSpace(f"waiting for free space in {os.path.dirname(src)}. Make room on that drive, for example by "
                          "approving finished conversions, then press Resume processing")
        out = tmp_root / f"job-{jid}{'.mp4' if prof.get('container') == 'av_mp4' else '.mkv'}"
        _remove(out)

        # Compare the subtitles with the speech before the long encode.
        synced: list[subtracks.Outcome] = []
        subs_tmp = self.work_dir / f"job-{jid}-subs"
        asked = job["check_subtitles"]
        subs_lib = lib if asked is None else {**lib, "add_synced_subtitles": asked, "download_subtitles": asked}
        subs_on = subs_lib["add_synced_subtitles"] or subs_lib["download_subtitles"] \
            or bool(subtracks.wanted_files(self.db, media["id"]))
        can_add = prof.get("keep_subtitles", True) and out.suffix == ".mkv"
        if subs_on and can_add:
            jobs.set_status(self.db, jid, "preparing", "comparing subtitles with the speech")
            jobs.begin_step(self.db, jid, "subtitles")
            synced = self._check_subtitles(jid, media, subs_lib, src_info, subs_tmp, mine, first)
            self._check_cancelled(jid)
            for o in synced:
                log(f"Subtitle {o.text()}")

        before, kept, rescued = [], [], []
        if prof.get("keep_subtitles", True):
            before = tracks.choose_subtitles(prof, src_info.subtitles)
            kept, rescued = tracks.decide_subtitles(prof, src_info.subtitles, choice,
                                                    [o.language for o in synced if o.file and not o.forced])
            if kept != before:
                prof = {**prof, "subtitle_indexes": kept}

        # 4-5. convert
        jobs.begin_step(self.db, jid, "convert")
        decoder = handbrake.choose_decoder(prof, enc, verified, self.setting("hw_decoding", {}),
                                           "HDR10+" if dyn.found.plus else src_info.hdr)
        if dyn.how == "encoder" or dyn.found.dv_profile not in (None, 8):
            # Only HandBrake's own decoder passes the data on. Two layers in one video were not tested with a card.
            decoder = None
        extraction = dynamic_hdr.Extraction(src, dyn.found, tmp_root / f"job-{jid}-hdr", self.ffmpeg_path) \
            if dyn.how == "inject" else None

        def convert(decoder: str | None) -> None:
            cmd = handbrake.build_command(self.hb.path, src, str(out), prof, enc, src_info, decoder,
                                          dynamic_hdr=not dyn.found or dyn.how == "encoder")
            jobs.set_status(self.db, jid, "converting", f"encoding with {enc}, "
                            f"decoding on the {'graphics card' if decoder else 'processor'}",
                            command=json.dumps(cmd), engine_version=f"HandBrake {self.hb.version}",
                            output_path=str(out))
            log("Command: " + " ".join(cmd))
            self._encode(jid, cmd, log)
        show = self._shows(jid)
        try:
            try:
                convert(decoder)
            except RuntimeError as e:
                self._check_cancelled(jid)
                if not decoder:
                    raise
                log(f"Decoding on the graphics card failed ({e}); trying again with the processor")
                _remove(out)
                convert(None)
            if not out.exists() or out.stat().st_size == 0:
                raise RuntimeError("HandBrake reported success but produced no output")
            if extraction:
                self._put_back(jid, extraction, out, show, log)
        finally:
            if extraction:
                extraction.stop()
                shutil.rmtree(extraction.folder, ignore_errors=True)
        tag = converted.tag_value(prof["name"])
        tagged = False
        added = [o for o in synced if o.file]
        if added:
            doing = "Adding the corrected subtitles to the new file"
            jobs.set_status(self.db, jid, "converting", doing, progress=0, eta_s=None)
            try:
                subtracks.add_to_video(self.ffmpeg_path, self.ffprobe_path, out, added,
                                       lambda p: self._register(jid, p), tag,
                                       lambda part, left: show(part, left, doing))
                tagged = True
                log(f"Added {len(added)} synced subtitle track(s)")
            except Exception as e:  # the converted file itself is still fine
                self._check_cancelled(jid)
                log(f"Could not add the synced subtitles: {e}")
                if kept != before:  # it would be left without the tracks they were to replace
                    raise RuntimeError(f"the new subtitles could not be added: {e}") from e
                for o in added:
                    o.file, o.result = None, "failed"
                    o.note = "synced copy could not be added to the file (see the job log)"
                added = []
        if not tagged:
            jobs.set_status(self.db, jid, "converting", "Marking the new file as converted", progress=0, eta_s=None)
            try:
                subtracks.add_to_video(self.ffmpeg_path, self.ffprobe_path, out, [],
                                       lambda p: self._register(jid, p), tag,
                                       lambda part, left: show(part, left, "Marking the new file as converted"))
            except Exception as e:  # the app's own record still knows
                self._check_cancelled(jid)
                log(f"Could not mark the file as converted: {e}")
        shutil.rmtree(subs_tmp, ignore_errors=True)

        # 6-9. verify
        jobs.begin_step(self.db, jid, "verify")
        jobs.set_status(self.db, jid, "verifying", "Comparing the new file with the original", progress=0, eta_s=None)
        res = verify.verify_output(tracks.expected(prof, src_info), st.st_size, str(out), prof,
                                   profiles.min_savings(prof, lib),
                                   self.ffprobe_path, self.ffmpeg_path,
                                   decode_mode=self.setting("decode_check", "full"), source_path=src,
                                   added_subtitles=[o.language for o in added],
                                   register=lambda p: self._register(jid, p), progress=show, dynamic=dyn)
        self._check_cancelled(jid)
        log("Verification: " + res.summary())
        out_size = out.stat().st_size
        if not res.ok:
            failed = [c for c in res.checks if not c[1]]
            only_size = all(n in ("output smaller", "savings above threshold") for n, _, _ in failed)
            out.unlink(missing_ok=True)
            jobs.set_status(self.db, jid, "rejected" if only_size else "failed",
                            "rejected: " + "; ".join(f"{n} ({d})" for n, _, d in failed), output_size=out_size)
            return

        # 10. original unchanged?
        st2 = os.stat(src)
        if st2.st_size != st.st_size or st2.st_mtime_ns != st.st_mtime_ns:
            out.unlink(missing_ok=True)
            raise RuntimeError("source changed during conversion; replacement cancelled")

        mode = lib["protection_mode"]
        saved = st.st_size - out_size
        check = ""
        if asked and not can_add:
            check = "\nSubtitle check: skipped, because this profile makes files that no subtitles can be added to."
        elif subs_on and (asked or synced):
            check = f"\nSubtitle check: {subtracks.summary(src, src_info, synced)}"
        if prof.get("keep_subtitles", True) and (changes := subtracks.track_changes(src_info, kept, rescued, added)):
            check += f"\nSubtitle tracks: {changes}"
        if dyn.how:
            check += f"\nHDR: {dyn.expected} kept"
        warn = check
        warn += "\nSubtitles: " + "; ".join(o.text() for o in synced) if synced else ""
        warn += _WARNINGS + "; ".join(res.warnings) if res.warnings else ""
        if mode == "dry_run":
            jobs.set_status(self.db, jid, "completed",
                            f"dry run: verified, would save {saved} bytes; original untouched; "
                            f"output kept at {out}{warn}",
                            output_size=out_size)
            return
        if mode == "manual_approval":
            jobs.begin_step(self.db, jid, "save")
            jobs.set_status(self.db, jid, "verifying", "Saving the new file next to the original",
                            progress=0, eta_s=None)
            try:
                dest = replace.place_separate_output(src, str(out), converted.suffix(self.db), show)
            except (OSError, replace.ReplaceError) as e:  # approving still works from the working folder
                log(f"Could not save the converted file next to the original: {e}")
                warn += f"\nThe converted file could not be saved next to the original: {e}"
            else:
                self.db.execute("UPDATE jobs SET output_path=? WHERE id=?", (dest, jid))
                log(f"Saved as {dest}")
                with contextlib.suppress(OSError):
                    _remove(out)
            self._check_cancelled(jid)
            jobs.set_status(self.db, jid, "review_required",
                            f"verified; saves {saved} bytes; awaiting approval{warn}", output_size=out_size)
            return
        if mode == "separate_output":
            jobs.begin_step(self.db, jid, "save")
            dest = replace.place_separate_output(src, str(out), converted.suffix(self.db), show)
            with contextlib.suppress(OSError):
                _remove(out)
            self._record(media["id"], prof["name"])
            jobs.set_status(self.db, jid, "completed", f"saved alongside original as {dest}{warn}",
                            output_size=out_size)
            return
        self.db.execute("UPDATE jobs SET output_size=?, message=? WHERE id=?", (out_size, f"verified{warn}", jid))
        self.finish_replacement(jid, mode)

    def _put_back(self, jid: int, data: dynamic_hdr.Extraction, out: Path, show: Callable, log: Callable) -> None:
        names = " and ".join(x for x, f in (("Dolby Vision", data.rpu), ("HDR10+", data.plus)) if f)
        doing = f"Putting {names} into the new file"
        jobs.set_status(self.db, jid, "converting", doing, progress=0, eta_s=None)
        try:
            data.wait(lambda: self._check_cancelled(jid))
            if not replace.free_space_ok(str(out.parent), 3 * out.stat().st_size):
                raise RuntimeError(f"not enough free space in {out.parent}")
            n = dynamic_hdr.inject(out, data, self.ffmpeg_path, self.ffprobe_path,
                                   lambda p: self._register(jid, p), lambda part: show(part, None, doing))
        except Exception as e:
            self._check_cancelled(jid)
            raise RuntimeError(f"{names} could not be kept: {e}. Try the processor, or switch this off in Settings "
                               "to convert without") from e
        log(f"Put {names} into all {n} frames")

    def finish_replacement(self, jid: int, mode: str | None = None) -> dict:
        """Steps 11-16: verified copy, recoverable swap, refresh, record."""
        job = self.db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        media = self.db.one("SELECT * FROM media_files WHERE id=?", (job["media_id"],))
        lib = self.db.one("SELECT * FROM libraries WHERE id=?", (media["library_id"],))
        if not mode:
            mode = lib["protection_mode"]
            if mode == "manual_approval":
                mode = "auto_recovery" if self.setting("keep_originals", False) else "auto_replace"
        if not job["output_path"] or not os.path.exists(job["output_path"]):
            raise RuntimeError("converted output is missing; re-run the job")
        if os.path.getsize(job["output_path"]) != job["output_size"]:
            raise RuntimeError(f"the converted file changed after it was checked: {job['output_path']}")
        notes = (job["message"] or "").partition("\n")[2]  # the subtitle and warnings lines
        jobs.begin_step(self.db, jid, "save")
        jobs.set_status(self.db, jid, "replacing", "Replacing the original", progress=0, eta_s=None)
        try:
            with self.media_lock(media["id"]):
                r = self.replacer.replace(jid, media["path"], job["output_path"], mode,
                                          job["source_size"], job["source_mtime_ns"],
                                          lib["recovery_path"], lib["root_path"],
                                          self._shows(jid, can_stop=False))
        except replace.SourceChanged as e:
            jobs.set_status(self.db, jid, "failed", f"{e}; the converted file is still at {job['output_path']}")
            raise
        except Exception as e:
            jobs.set_status(self.db, jid, "failed", f"replacement failed, original restored: {e}; "
                                                    f"the converted file is still at {job['output_path']}")
            raise
        if r["final"] != media["path"]:
            self.db.execute("UPDATE media_files SET path=?, rel_path=? WHERE id=?",
                            (r["final"], os.path.relpath(r["final"], lib["root_path"]), media["id"]))
        scanner.rescan_one(self.db, r["final"], self.ffprobe_path)
        self.db.execute(
            "UPDATE media_files SET optimized_profile=?, status='completed', est_size_bytes=NULL WHERE id=?",
            (job["profile"], media["id"]))
        self._record(media["id"], profiles.name_of(job["profile"], self.db))
        msg = f"replaced; {job['source_size'] - job['output_size']} bytes saved"
        if media["nlink"] > 1:
            msg += " (original was hardlinked: space is freed once the other link, e.g. a seeding torrent, is removed)"
        if r.get("recovery_copy"):
            msg += f"; original kept at {r['recovery_copy']}"
        elif r.get("not_deleted"):
            msg += f"; the original is in use and is deleted at the next start of the app: {r['not_deleted']}"
        elif mode == "auto_replace":
            msg += "; original deleted"
        jobs.set_status(self.db, jid, "completed", msg + (f"\n{notes}" if notes else ""))
        self.db.event("info", "worker", f"Job {jid}: {msg}")
        try:
            self.on_replaced(r["final"])
        except Exception as e:  # the file is safely in place; only the message to other servers failed
            self.db.event("warning", "integrations", f"after job {jid}: {e}")
        return r

    def _record(self, media_id: int, profile_name: str) -> None:
        self.db.execute("UPDATE media_files SET converted_at=?, converted_with=? WHERE id=?",
                        (time.strftime("%Y-%m-%d"), profile_name, media_id))

    def _shows(self, jid: int, can_stop: bool = True) -> replace.Progress:
        """Puts how far a step is on the Queue page, at most once a second. Cancelling works here too,
        except while the original is being replaced."""
        last = [0.0, ""]

        def show(part: float, left: int | None, text: str) -> None:
            if can_stop:
                self._check_cancelled(jid)
            label = text.partition(":")[0]
            if label == last[1] and time.monotonic() - last[0] < 1:
                return
            last[:] = [time.monotonic(), label]
            self.db.execute("UPDATE jobs SET progress=?, eta_s=?, message=? WHERE id=?",
                            (round(100 * part, 2), left, text, jid))
        return show

    def _check_subtitles(self, jid: int, media: dict, lib: dict, info, tmp: Path, languages: list[str],
                         kept: list[int]) -> list[subtracks.Outcome]:
        def check() -> None:
            self._check_cancelled(jid)
            if jid in self._skip:
                raise subtracks.Skipped()
        with self._lock:
            self.checking.add(jid)
        try:
            return subtracks.prepare(self, media, lib, info, tmp, lambda p: self._register(jid, p), check,
                                     languages, kept, self._shows(jid))
        finally:
            with self._lock:
                self.checking.discard(jid)
                self._skip.discard(jid)
            self.db.execute("UPDATE jobs SET progress=0, eta_s=NULL WHERE id=?", (jid,))

    def _register(self, jid: int, proc: subprocess.Popen | None) -> None:
        """Track a job's helper process so cancelling or stopping ends it."""
        with self._lock:
            if proc:
                self._procs[jid] = proc
            else:
                self._procs.pop(jid, None)
            stop = proc and (jid in self._cancel or jid in self._skip or self._stop.is_set())
        if stop:
            _terminate(proc)

    def _check_cancelled(self, jid: int) -> None:
        if jid in self._cancel:
            raise Cancelled()
        if self._stop.is_set():
            raise RuntimeError("the app was stopped")

    def _encode(self, jid: int, cmd: list[str], log) -> None:
        kwargs: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x00004000 | 0x08000000  # BELOW_NORMAL_PRIORITY | CREATE_NO_WINDOW
        else:
            kwargs["preexec_fn"] = lambda: os.nice(10)
        proc = subprocess.Popen(cmd, **kwargs)
        with self._lock:
            self._procs[jid] = self._encoders[jid] = proc
            if self.held:
                _suspend(proc, True)
        err_tail: list[str] = []

        def drain_stderr():
            for raw in iter(proc.stderr.readline, b""):
                err_tail.append(raw.decode(errors="replace"))
                del err_tail[:-200]
        t = threading.Thread(target=drain_stderr, daemon=True)
        t.start()

        buf = b""
        last = 0.0
        while True:
            chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk
            *lines, buf = buf.replace(b"\r", b"\n").split(b"\n")
            for line in lines:
                p = handbrake.parse_progress(line.decode(errors="replace"))
                if p and time.time() - last > 1:
                    last = time.time()
                    overall = ((p.task - 1) + p.percent / 100) / p.tasks * 100
                    self.db.execute("UPDATE jobs SET progress=?, fps=?, eta_s=? WHERE id=?",
                                    (round(overall, 2), p.fps, p.eta_s, jid))
        rc = proc.wait()
        with self._lock:
            self._encoders.pop(jid, None)
        t.join(timeout=5)
        log("HandBrake log (tail):\n" + "".join(err_tail[-40:]))
        if jid in self._cancel:
            raise Cancelled()
        if rc != 0:
            raise RuntimeError(f"HandBrakeCLI exited with code {rc}: {''.join(err_tail[-3:]).strip()[:500]}")


def _suspend(p: subprocess.Popen, on: bool) -> None:
    """Freeze or continue a process. It keeps its memory and progress."""
    if p.poll() is not None:
        return
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        ntdll = ctypes.WinDLL("ntdll")
        f = ntdll.NtSuspendProcess if on else ntdll.NtResumeProcess
        f.argtypes = [wintypes.HANDLE]
        f(int(p._handle))
    else:
        p.send_signal(signal.SIGSTOP if on else signal.SIGCONT)


def _terminate(p: subprocess.Popen) -> None:
    try:
        p.terminate()
        p.wait(timeout=10)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass

